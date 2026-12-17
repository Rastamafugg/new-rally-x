#!/usr/bin/env python3
"""Measure maze-car turn/spin pose costs with the project generator and lwtools.

Run from WSL at the repository root:
    python3 scripts/cost_maze_poses.py

Generated assembly, binaries, page streams, and reports are written only to
build/pose-cost. The cartridge demo is not built.
"""

import csv
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "pose-cost"
sys.path.insert(0, str(ROOT / "scripts"))
import compile_scroll_demo as generator  # noqa: E402


DRAW_SLOT_BYTES = 768
ERASER_SLOT_BYTES = 512
PAGE_BYTES = 8192
DRAW_SLOTS_PER_PAGE = 8
ERASER_SLOTS_PER_PAGE = 4
ANIMATION_IDS = (
    "player_car_pose_ring",
    "red_car_pose_ring",
    "red_car_smoke_spin",
)
BODY_ORDER = ("player_car", "red_car")


def read_json(relative_path):
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sprite_pixels(frame):
    """Decode one animation frame using compile_scroll_demo's arcade rules."""
    pixels = generator.SPRITES[frame["sprite_id"]]["pixels"]
    if frame["flip_x"]:
        pixels = [row[::-1] for row in pixels]
    if frame["flip_y"]:
        pixels = pixels[::-1]
    color_index = frame["color"]["index"]
    lookup = generator.PROM["color_lookup"]["entries"][color_index * 4:][:4]
    decoded = [
        [None if lookup[generator.pen(pixel)] == 0
         else generator.ink(lookup[generator.pen(pixel)]) for pixel in row]
        for row in pixels
    ]
    return generator.rotate(decoded)


def aligned_rows(pixels, shift):
    """Build the same packed-pixel rows consumed by maze_sprite()."""
    rows = []
    for row in pixels:
        aligned = [None] * shift + row + [None] * (2 - shift)
        rows.append([
            ((240 if left is None else 0) | (15 if right is None else 0),
             (left or 0) * 16 + (right or 0))
            for left, right in zip(aligned[::2], aligned[1::2])
        ])
    return rows


def save_under_bytes(rows):
    """Count bytes saved by the existing maze_sprite pair-packing algorithm."""
    saved = 0
    for row in rows:
        x = 0
        while x < len(row):
            if row[x][0] == 255:
                x += 1
                continue
            pair = x + 1 < len(row) and row[x + 1][0] != 255
            saved += 1 + pair
            x += 1 + pair
    return saved


def assemble_routine(name, lines):
    asm_path = OUT / "routines" / f"{name}.asm"
    bin_path = asm_path.with_suffix(".bin")
    asm_path.write_text(
        "        org $c000\n" + "\n".join(lines) + "\n", encoding="ascii"
    )
    subprocess.run(
        ["lwasm", "-9", "-fraw", f"-o{bin_path}", str(asm_path)],
        cwd=ROOT,
        check=True,
    )
    result = bin_path.read_bytes()
    if not result:
        raise ValueError(f"{name}: assembler produced an empty routine")
    return result


def source_poses():
    animations = read_json("spec/events-animations.json")["sprite_animations"]
    by_id = {animation["id"]: animation for animation in animations}
    missing = [name for name in ANIMATION_IDS if name not in by_id]
    if missing:
        raise ValueError("Missing source animations: " + ", ".join(missing))
    pose_count = max(len(by_id[name]["frames"]) for name in ANIMATION_IDS)

    records = []
    unique = {}
    for animation_id in ANIMATION_IDS:
        animation = by_id[animation_id]
        for pose_index, frame in enumerate(animation["frames"]):
            if animation["actor"] not in BODY_ORDER:
                raise ValueError(f"Unexpected pose actor in {animation_id}")
            pixels = sprite_pixels(frame)
            key_prefix = (
                animation["actor"], frame["sprite_id"], bool(frame["flip_x"]),
                bool(frame["flip_y"]), frame["color"]["index"],
            )
            for shift in (0, 1):
                key = key_prefix + (shift,)
                if key not in unique:
                    routine_id = (
                        f"{animation['actor']}_pose{pose_index:02d}_"
                        f"sprite{frame['sprite_id']}_x{int(frame['flip_x'])}"
                        f"_y{int(frame['flip_y'])}_shift{shift}"
                    )
                    rows = aligned_rows(pixels, shift)
                    draw_lines, undo_lines = generator.maze_sprite(rows)
                    draw_code = assemble_routine(routine_id + "_draw", draw_lines)
                    undo_code = assemble_routine(routine_id + "_undo", undo_lines)
                    needed = save_under_bytes(rows)
                    if needed > 144:
                        raise ValueError(f"{routine_id}: {needed}-byte save exceeds 144-byte slot")
                    if len(draw_code) > DRAW_SLOT_BYTES:
                        raise ValueError(f"{routine_id}: draw code exceeds its 768-byte ROM slot")
                    if len(undo_code) > ERASER_SLOT_BYTES:
                        raise ValueError(f"{routine_id}: undo code exceeds its 512-byte ROM slot")
                    unique[key] = {
                        "routine_id": routine_id,
                        "actor": animation["actor"],
                        "pose_index": pose_index,
                        "sprite_id": frame["sprite_id"],
                        "flip_x": bool(frame["flip_x"]),
                        "flip_y": bool(frame["flip_y"]),
                        "color_index": frame["color"]["index"],
                        "shift": shift,
                        "save_under_ram_bytes": needed,
                        "draw_code_bytes": len(draw_code),
                        "undo_code_bytes": len(undo_code),
                        "draw_code": draw_code,
                        "undo_code": undo_code,
                    }
                records.append({
                    "animation_id": animation_id,
                    "actor": animation["actor"],
                    "pose_index": pose_index,
                    "duration": frame["duration"]["value"],
                    "duration_unit": frame["duration"]["unit"],
                    "sprite_id": frame["sprite_id"],
                    "flip_x": bool(frame["flip_x"]),
                    "flip_y": bool(frame["flip_y"]),
                    "color_index": frame["color"]["index"],
                    "shift": shift,
                    "routine_id": unique[key]["routine_id"],
                    "save_under_ram_bytes": unique[key]["save_under_ram_bytes"],
                    "draw_code_bytes": unique[key]["draw_code_bytes"],
                    "undo_code_bytes": unique[key]["undo_code_bytes"],
                })

    # Stable pose ordering keeps both body colors and shifts adjacent, matching
    # the project layout's shared eraser slots where masks are identical.
    ordered = []
    for pose_index in range(pose_count):
        for actor in BODY_ORDER:
            for shift in (0, 1):
                matches = [
                    item for item in unique.values()
                    if item["pose_index"] == pose_index
                    and item["actor"] == actor and item["shift"] == shift
                ]
                if matches:
                    ordered.extend(matches)
    if len(ordered) != len(unique):
        raise ValueError("Pose ordering omitted one or more generated routines")
    return records, ordered


def pack_pages(routines):
    pages = []
    for routine in routines:
        undo_code = routine["undo_code"]
        page = next((candidate for candidate in pages
                     if len(candidate["draws"]) < DRAW_SLOTS_PER_PAGE
                     and (undo_code in candidate["erasers"]
                          or len(candidate["erasers"]) < ERASER_SLOTS_PER_PAGE)), None)
        if page is None:
            page = {"draws": [], "erasers": []}
            pages.append(page)
        if undo_code not in page["erasers"]:
            page["erasers"].append(undo_code)
        draw_slot = len(page["draws"])
        eraser_slot = page["erasers"].index(undo_code)
        routine["page"] = len(pages) - 1
        routine["draw_offset"] = draw_slot * DRAW_SLOT_BYTES
        routine["eraser_offset"] = PAGE_BYTES - ERASER_SLOT_BYTES * (ERASER_SLOTS_PER_PAGE - eraser_slot)
        page["draws"].append(routine)

    summaries = []
    for page_index, page in enumerate(pages):
        data = bytearray(PAGE_BYTES)
        for draw_slot, routine in enumerate(page["draws"]):
            offset = draw_slot * DRAW_SLOT_BYTES
            data[offset:offset + len(routine["draw_code"])] = routine["draw_code"]
        for eraser_slot, code in enumerate(page["erasers"]):
            offset = PAGE_BYTES - ERASER_SLOT_BYTES * (ERASER_SLOTS_PER_PAGE - eraser_slot)
            data[offset:offset + len(code)] = code
        packed = generator.pack_page(bytes(data))
        raw_path = OUT / f"page_{page_index:02d}.raw"
        packed_path = OUT / f"page_{page_index:02d}.rle"
        raw_path.write_bytes(data)
        packed_path.write_bytes(packed)
        summaries.append({
            "page": page_index,
            "draw_routines": len(page["draws"]),
            "unique_erasers": len(page["erasers"]),
            "packed_rom_bytes": len(packed),
            "directory_bytes": 4,
            "routine_ids": [item["routine_id"] for item in page["draws"]],
            "raw_file": raw_path.name,
            "packed_file": packed_path.name,
        })
    return summaries


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: row[key] for key in fields} for row in rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "routines").mkdir(exist_ok=True)
    records, routines = source_poses()
    pages = pack_pages(routines)
    for record in records:
        routine = next(item for item in routines if item["routine_id"] == record["routine_id"])
        record.update(
            page=routine["page"],
            draw_offset=routine["draw_offset"],
            eraser_offset=routine["eraser_offset"],
        )

    write_csv(
        OUT / "poses.csv", records,
        ("animation_id", "actor", "pose_index", "duration", "duration_unit",
         "sprite_id", "flip_x", "flip_y", "color_index", "shift", "routine_id",
         "save_under_ram_bytes", "draw_code_bytes", "undo_code_bytes", "page",
         "draw_offset", "eraser_offset"),
    )
    write_csv(
        OUT / "pages.csv", pages,
        ("page", "draw_routines", "unique_erasers", "packed_rom_bytes",
         "directory_bytes", "raw_file", "packed_file"),
    )

    by_animation = []
    for animation_id in ANIMATION_IDS:
        subset = [item for item in records if item["animation_id"] == animation_id]
        by_animation.append({
            "animation_id": animation_id,
            "actor": subset[0]["actor"],
            "pose_records": len(subset),
            "distinct_source_frames": len({item["pose_index"] for item in subset}),
            "max_save_under_ram_bytes": max(item["save_under_ram_bytes"] for item in subset),
            "mean_save_under_ram_bytes": round(
                sum(item["save_under_ram_bytes"] for item in subset) / len(subset), 2
            ),
            "draw_code_bytes_min": min(item["draw_code_bytes"] for item in subset),
            "draw_code_bytes_max": max(item["draw_code_bytes"] for item in subset),
            "undo_code_bytes_min": min(item["undo_code_bytes"] for item in subset),
            "undo_code_bytes_max": max(item["undo_code_bytes"] for item in subset),
            "shared_routine_count": len({item["routine_id"] for item in subset}),
        })

    packed_bytes = sum(page["packed_rom_bytes"] for page in pages)
    directory_bytes = sum(page["directory_bytes"] for page in pages)
    max_ram = max(item["save_under_ram_bytes"] for item in routines)
    assembler_version = subprocess.run(
        ["lwasm", "--version"], cwd=ROOT, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    source_paths = (
        ROOT / "spec" / "events-animations.json",
        ROOT / "assets" / "arcade" / "sprites.json",
        ROOT / "assets" / "arcade" / "proms.json",
        ROOT / "scripts" / "compile_scroll_demo.py",
    )
    report = {
        "tool": "scripts/cost_maze_poses.py",
        "generator": "scripts/compile_scroll_demo.py: maze_sprite, pack_page and arcade pixel decoding rules",
        "assembler": assembler_version,
        "python": platform.python_version(),
        "source_hashes_sha256": {
            str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path)
            for path in source_paths
        },
        "animation_ids": list(ANIMATION_IDS),
        "source_pose_records": len(records),
        "unique_routines": len(routines),
        "page_count": len(pages),
        "runtime_car_save_slot_bytes": 144,
        "runtime_car_save_slots": 6,
        "reserved_car_save_ram_bytes": 144 * 6,
        "max_pose_save_under_ram_bytes": max_ram,
        "minimum_pose_save_under_ram_bytes": min(item["save_under_ram_bytes"] for item in routines),
        "packed_rom_stream_bytes": packed_bytes,
        "stream_directory_bytes_estimate": directory_bytes,
        "packed_rom_with_directory_bytes_estimate": packed_bytes + directory_bytes,
        "page_layout": {
            "page_bytes": PAGE_BYTES,
            "draw_slots_per_page": DRAW_SLOTS_PER_PAGE,
            "draw_slot_bytes": DRAW_SLOT_BYTES,
            "eraser_slots_per_page": ERASER_SLOTS_PER_PAGE,
            "eraser_slot_bytes": ERASER_SLOT_BYTES,
        },
        "animation_summary": by_animation,
        "packed_pages": pages,
        "limitations": [
            "Measures generated car draw and erase routines, save-under RAM, and compressed pose code pages only.",
            "Does not assemble or build the demo, bootstrap, pose-selection dispatch tables, terrain, HUD, or full cartridge.",
            "Packed ROM includes page RLE streams plus an estimated four-byte boot stream-table entry per page; it excludes other boot and cartridge data.",
            "RAM values are per-pose save-under bytes. Runtime reserves six fixed 144-byte car slots, 864 bytes total, regardless of the active pose.",
            "The smoke-spin animation repeats red_car_pose_ring's sprite frames, so identical routines are shared in the measured ROM layout.",
        ],
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Maze turn and spin pose cost",
        "",
        "Measured with the existing `maze_sprite` and `pack_page` generators and lwtools `lwasm`.",
        "",
        "| Measure | Result |",
        "| --- | ---: |",
        f"| Animation frame/alignment records | {len(records)} |",
        f"| Unique assembled draw routines | {len(routines)} |",
        f"| Packed 8 KiB pose pages | {len(pages)} |",
        f"| Packed page streams | {packed_bytes} bytes |",
        f"| Estimated page directory | {directory_bytes} bytes |",
        f"| Packed streams plus directory | {packed_bytes + directory_bytes} bytes |",
        f"| Pose save-under RAM range | {report['minimum_pose_save_under_ram_bytes']}–{max_ram} bytes |",
        "| Reserved car save-under RAM in current runtime | 864 bytes (6 × 144) |",
        "",
        "## Animation coverage",
        "",
        "| Animation | Actor | Records | Max save-under RAM | Draw code bytes | Erase code bytes | Shared routines |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for item in by_animation:
        lines.append(
            f"| {item['animation_id']} | {item['actor']} | {item['pose_records']} "
            f"| {item['max_save_under_ram_bytes']} bytes "
            f"| {item['draw_code_bytes_min']}–{item['draw_code_bytes_max']} "
            f"| {item['undo_code_bytes_min']}–{item['undo_code_bytes_max']} "
            f"| {item['shared_routine_count']} |"
        )
    lines += [
        "",
        "## Packed pages",
        "",
        "| Page | Draw routines | Unique erase routines | Packed ROM |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for page in pages:
        lines.append(
            f"| {page['page']} | {page['draw_routines']} | {page['unique_erasers']} "
            f"| {page['packed_rom_bytes']} bytes |"
        )
    lines += ["", "## Limits", ""]
    lines.extend(f"- {item}" for item in report["limitations"])
    lines += [
        "",
        "Per-frame measurements, routine placement, source hashes, and exact packed page files are in `poses.csv`, `pages.csv`, and `report.json`.",
        "",
    ]
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "output": str(OUT),
        "records": len(records),
        "unique_routines": len(routines),
        "pages": len(pages),
        "packed_rom_bytes": packed_bytes,
        "directory_bytes_estimate": directory_bytes,
        "save_under_ram_bytes": [report["minimum_pose_save_under_ram_bytes"], max_ram],
        "report": str(OUT / "report.md"),
    }, indent=2))


if __name__ == "__main__":
    main()
