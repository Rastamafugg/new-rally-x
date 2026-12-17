#!/usr/bin/env python3
"""Assemble the RAM program and place the bootstrap and streams in GMC ROM."""

import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
from compile_scroll_demo import FULL, OUT, CAPACITY, PICKUP, sprite_layout
ROM = OUT.parent / ("nrallyx-" + OUT.name + ".rom")
BANK_BYTES = 0x4000
READABLE_BYTES = 0x3E00


def assemble(name, *defines):
    if PICKUP:
        defines += ("PICKUP=1",)
    if CAPACITY or PICKUP:
        defines += ("LIVE_RADAR=1",)
    if CAPACITY:
        defines += ("CAPACITY=1",)
    if FULL:
        defines += ("MAZE=1",)
    base = OUT / name
    subprocess.run(
        ["lwasm", "-9", "-fraw", f"-I{OUT}", f"--map={base}.map", f"-o{base}.bin",
         *[f"-D{define}" for define in defines], "src/scroll_demo/main.asm"],
        cwd=ROOT, check=True,
    )
    symbols = {name: int(value, 16) for name, value in re.findall(
        r"^Symbol: (\w+) .* = ([\da-fA-F]+)$", base.with_suffix(".map").read_text(), re.M)}
    return base.with_suffix(".bin").read_bytes(), symbols


def sprite_pages():
    pages = {}
    erasers = {}
    for variant in range(16):
        if FULL:
            page, draw, undo = sprite_layout(variant)
            slots = (("sprite", draw, 768), ("undo", undo, 512))
        else:
            page = 40 + variant//4
            slots = (("sprite", 2048*(variant%4), 2048),)
        data = pages.setdefault(page, bytearray(8192))
        for prefix, offset, limit in slots:
            path = OUT / f"{prefix}_{variant}"
            output = path.with_suffix(".bin")
            subprocess.run(["lwasm","-9","-fraw",f"-o{output}",str(path.with_suffix(".asm"))],check=True)
            code = output.read_bytes()
            if not 0 < len(code) <= limit or offset + limit > len(data):
                raise ValueError(f"{path.name} exceeds its {limit}-byte slot")
            if prefix == "undo" and erasers.setdefault((page,offset),code) != code:
                raise ValueError(f"Car masks differ for variant {variant}")
            data[offset:offset+len(code)] = code
    return [(page, bytes(data)) for page,data in pages.items()]


def main():
    image = bytearray(b"\xff" * (4 * BANK_BYTES))
    segments = []

    def place(bank, offset, name, data):
        end = offset + len(data)
        if not (0 <= bank < 4 and 0 <= offset < end <= READABLE_BYTES):
            raise ValueError(f"{name}: outside the readable area of bank {bank}")
        if any(s["bank"] == bank and offset < s["end"] and end > s["offset"] for s in segments):
            raise ValueError(f"{name}: overlapping placement in bank {bank}")
        start = bank * BANK_BYTES + offset
        image[start:start + len(data)] = data
        segments.append(dict(name=name, bank=bank, offset=offset, end=end, size=len(data)))

    if FULL:
        subprocess.run(["lwasm", "-9", "-fraw", f"--map={OUT/'paint.map'}",
                        f"-o{OUT/'paint.bin'}", str(OUT/'paint.asm')], check=True)
        painters = re.findall(r"^Symbol: ((?:paint|dual)_\d+) .* = ([\da-fA-F]+)$",
                              (OUT/'paint.map').read_text(), re.M)
        (OUT/'painters.inc').write_text(''.join(f'{name} equ ${addr}\n' for name,addr in painters))
    runtime, symbols = assemble("runtime")
    main_bytes = symbols["runtime_end"] - 0x2000
    overlay_bytes = symbols["overlay_end"] - 0xc000
    if not (0 < main_bytes <= 0x2000 and 0 < overlay_bytes <= 0x2000
            and len(runtime) == main_bytes + overlay_bytes):
        raise ValueError("runtime sections must each fit their fixed 8 KiB CPU page")
    static_hud_bytes = (OUT / "hud.bin").stat().st_size // 3
    if static_hud_bytes > symbols["dynamic_save"] - symbols["static_save"]:
        raise ValueError("HUD save-under overlaps the vehicle save area")
    place(0, 0x200, "runtime", runtime)
    ends = [0x200 + len(runtime), 0, 0, 0]
    table = [f"RUNTIME_BYTES equ {main_bytes}", f"OVERLAY_BYTES equ {overlay_bytes}", "stream_table"]
    if FULL:
        paint = (OUT/"paint.bin").read_bytes()
        if len(paint) > 0x1900:
            raise ValueError("Tile paint routines overlap the road graph")
        from compile_scroll_demo import pack_page
        data = paint.ljust(0x1900, b"\0") + (OUT/"roads.bin").read_bytes().ljust(1792, b"\0")
        (OUT/"terrain_3.bin").write_bytes(pack_page(data))
    for page in range(4 if FULL else 8):
        name = f"terrain_{page}"
        stream = (OUT / f"{name}.bin").read_bytes()
        bank = min(range(4), key=ends.__getitem__)
        offset = ends[bank]
        place(bank, offset, name, stream)
        ends[bank] += len(stream)
        table.append(f"        fcb {bank},${(0x30 if FULL else 0x20) + page:02x}")
        table.append(f"        fdb ${0xc000 + offset:04x}")
    # Extra generated code pages use the same checked RLE bootstrap streams.
    from compile_scroll_demo import pack_page
    code_pages = sprite_pages()
    hud_pages = [(58,"hud_pair")] if FULL else [(44,"hud_draw"),(45,"hud_restore")]
    if PICKUP:
        hud_pages.append((59,"hud_collected"))
    for page,name in hud_pages:
        output=OUT/f"{name}.bin"
        defines = [f"-Dhud_page={symbols['hud_page']}"] if FULL else []
        subprocess.run(["lwasm","-9","-fraw",*defines,f"-Dhud_address={symbols['hud_address']}",f"-o{output}",str(OUT/f"{name}.asm")],check=True)
        code=output.read_bytes()
        if len(code)>8192: raise ValueError(f"{name} exceeds its 8 KiB page")
        code_pages.append((page,code.ljust(8192,b"\0")))
    for page,data in code_pages:
        stream=pack_page(data)
        bank=min((b for b in range(4) if ends[b]+len(stream)<=READABLE_BYTES),key=ends.__getitem__)
        offset=ends[bank]
        place(bank,offset,f"code_{page:02x}",stream)
        ends[bank]+=len(stream)
        table += [f"        fcb {bank},${page:02x}", f"        fdb ${0xc000+offset:04x}"]
    (OUT / "boot.inc").write_text("\n".join(table) + "\n")
    boot, _ = assemble("boot", "BOOT=1")
    place(0, 0, "bootstrap", boot)
    if image[:2] != b"DK":
        raise ValueError("missing CoCo cartridge autostart signature")
    budget = {"bank_tail_bytes": [READABLE_BYTES-end for end in ends],
              "runtime_free_bytes": 8192-main_bytes}
    if FULL:
        used = list(range(52)) + [page for page,_ in code_pages] + [56,57,60,61,62,63]
        free = [54,55] if PICKUP else [54,55,59]
        if sorted(used) != [p for p in range(64) if p not in free]:
            raise ValueError("Unexpected maze RAM layout or overlapping pages")
        budget.update(free_pages=free, free_ram_bytes=len(free)*8192,
                      hud_free_bytes=8192-(OUT/"hud_pair.bin").stat().st_size)
    ROM.write_bytes(image)
    digest = hashlib.sha256(image).hexdigest()
    (OUT / "build.json").write_text(json.dumps({
        "rom_bytes": len(image), "sha256": digest, "segments": segments, "symbols": symbols,
        "budget": budget,
    }, indent=2) + "\n")
    print(f"{ROM.relative_to(ROOT)}: {len(image)} bytes, SHA-256 {digest}")
    for bank in range(4):
        print(f"  GMC bank {bank}: {sum(s['size'] for s in segments if s['bank'] == bank)} bytes used")


if __name__ == "__main__":
    main()
