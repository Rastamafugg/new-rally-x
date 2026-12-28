"""Compile the Phase 4 RAM program and package it on a DECB disk."""

import argparse
from itertools import zip_longest
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

from build_phase4_audio import compile_audio
from build_phase4_presentation import generate as generate_presentation


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "scroll_demo"
OUTPUT = ROOT / "build" / "phase4-disk"
FIXTURE_OUTPUT = OUTPUT / "fixture"
IMAGE = ROOT / "build" / "nrallyx-phase4.dsk"
PAGES = (0x30, 0x31, 0x3B, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39,
         0x3A, 0x3C, 0x3D, 0x3E, 0x3F)
PAGE_BYTES = 8192
SECTOR_BYTES = 256
IMAGE_BYTES = 35 * 18 * SECTOR_BYTES
HEADER = struct.Struct(">4sBBHI")
RECORD = struct.Struct(">BBHI")
AUDIO_STUB = b"\x39\0\0\x39\0\0\x39"  # RTS at $A000, $A003 and $A006


def pad(image, alignment):
    return image + bytes(-len(image) % alignment)


def run_length(data, pos):
    end = min(pos + 130, len(data))
    cursor = pos + 1
    while cursor < end and data[cursor] == data[pos]:
        cursor += 1
    return cursor - pos


def encode_rle(data):
    encoded = bytearray()
    pos = 0
    while pos < len(data):
        count = run_length(data, pos)
        if count >= 3:
            encoded.extend((0x80 | (count - 3), data[pos]))
            pos += count
            continue
        start = pos
        while pos < len(data) and pos - start < 128:
            count = run_length(data, pos)
            if count >= 3:
                break
            pos += min(count, 128 - (pos - start))
        encoded.append(pos - start - 1)
        encoded.extend(data[start:pos])
    return bytes(encoded)


def make_payload(pages):
    records = bytearray()
    body = bytearray()
    manifest = {}
    for page in PAGES:
        source = pages[page]
        if len(source) > PAGE_BYTES:
            raise ValueError(f"page {page:02X} exceeds {PAGE_BYTES} bytes")
        data = source.ljust(PAGE_BYTES, b"\0")
        encoded = encode_rle(data)
        rle = len(encoded) < PAGE_BYTES
        stored = encoded if rle else data
        padded = pad(stored, SECTOR_BYTES)
        checksum = zlib.crc32(data)
        records.extend(RECORD.pack(page, rle, len(stored), checksum))
        manifest[f"{page:02X}"] = {
            "source_bytes": len(source),
            "high_water_offset_exclusive": len(source),
            "headroom_bytes": PAGE_BYTES - len(source),
            "stored_bytes": len(stored),
            "sector_offset": 2 + len(body) // SECTOR_BYTES,
            "sectors": len(padded) // SECTOR_BYTES,
            "codec": "rle" if rle else "raw",
            "crc32": f"{checksum:08x}",
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        body.extend(padded)
    directory = records.ljust(2 * SECTOR_BYTES - HEADER.size, b"\0")
    return (HEADER.pack(b"NRXD", 1, len(PAGES), 2 + len(body) // SECTOR_BYTES,
                        zlib.crc32(directory)) + directory + body), manifest


def crc_table():
    # zlib supplies the same reflected IEEE polynomial as the loader.
    base = zlib.crc32(b"\0")
    return b"".join(struct.pack(">I", zlib.crc32(bytes([value])) ^ base)
                    for value in range(256))


def fixture_pages():
    pages = {}
    for index, page in enumerate(PAGES):
        # Two incompressible pages plus short and long runs on the other
        # pages exercise both codec modes and reads across granule boundaries.
        if page == 0x32:
            pages[page] = AUDIO_STUB
        elif index in (2, 7):
            pages[page] = hashlib.shake_256(bytes([page])).digest(PAGE_BYTES)
        else:
            prefix = bytes((0x20, 0xFE)) if page == 0x39 else bytes([page]) * 130
            pages[page] = prefix + bytes(range(256)) + bytes([page]) * (600 + index)
    return pages


def build(pages, output=OUTPUT, image=IMAGE, gameplay=None):
    output = output.resolve()
    image = image.resolve()
    output.mkdir(parents=True, exist_ok=True)
    image.parent.mkdir(parents=True, exist_ok=True)
    payload, manifest = make_payload(pages)
    with TemporaryDirectory(prefix="decb-", dir=image.parent) as temp:
        work = Path(temp)
        (work / "crc32.bin").write_bytes(crc_table())
        loader = work / "NRALLYX.BIN"
        subprocess.run(["lwasm", "--format=decb", f"--includedir={SOURCE}",
                        f"--includedir={work}", f"--output={loader}",
                        str(SOURCE / "disk_loader.asm")], check=True, cwd=work)
        binary = loader.read_bytes()
        size, address = struct.unpack_from(">HH", binary, 1)
        if (size > 4096 or address != 0x2600 or binary[0] != 0
                or len(binary) != size + 10 or binary[-5:] != b"\xff\0\0\x26\0"):
            raise ValueError("loader must be one DECB segment at $2600 (4 KiB maximum)")
        payload_file = work / "NRXPAY.BIN"
        payload_file.write_bytes(payload)
        disk = work / "disk.dsk"
        subprocess.run(["decb", "dskini", "-3", disk], check=True)
        for source in (loader, payload_file):
            subprocess.run(["decb", "copy", "-2", "-b", source,
                            f"{disk},{source.name}"], check=True)
        disk_bytes = disk.read_bytes()
        if len(disk_bytes) != IMAGE_BYTES:
            raise ValueError(f"unexpected DECB image size {len(disk_bytes)}")
        fat_offset = (17 * 18 + 1) * SECTOR_BYTES
        granules = sum(link != 0xff for link in disk_bytes[fat_offset:fat_offset + 68])
        result = {
            "image_bytes": len(disk_bytes),
            "image_sha256": hashlib.sha256(disk_bytes).hexdigest(),
            "loader_bytes": size,
            "loader_headroom_bytes": 4096 - size,
            "payload_bytes": len(payload),
            "granules_used": granules,
            "granules_free": 68 - granules,
            "pages": manifest,
        }
        if gameplay is not None:
            result["gameplay"] = gameplay
            for page, end in gameplay["runtime_high_water"].items():
                stats = manifest[page]
                stats["high_water_offset_exclusive"] = end
                stats["headroom_bytes"] = PAGE_BYTES - end
        disk.replace(image)
        (output / "NRALLYX.BIN").write_bytes(binary)
        (output / "NRXPAY.BIN").write_bytes(payload)
        (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result



def assemble(work, name, source=None, defines=None):
    output = work / f"{name}.bin"
    symbols_file = output.with_suffix(".map")
    command = ["lwasm", "-9", "-fraw", f"-I{work}", f"-I{SOURCE}",
               f"--map={symbols_file}", f"-o{output}"]
    command.extend(f"-D{symbol}={value}" for symbol, value in (defines or {}).items())
    subprocess.run([*command, str(source or work / f"{name}.asm")], cwd=ROOT, check=True)
    symbols = {name: int(value, 16) for name, value in re.findall(
        r"^Symbol: (\w+) .* = ([\da-fA-F]+)$", symbols_file.read_text(), re.M)}
    return output.read_bytes(), symbols


def theme_patch(page, dark, light):
    if len(dark) != len(light):
        raise ValueError(f"Dark and Light page {page:02X} differ in length")
    changes = []
    previous = 0
    for offset, (a, b) in enumerate(zip(dark, light)):
        if a != b:
            changes.append((offset - previous, a ^ b))
            previous = offset
    dictionary = sorted(set(changes))
    if 3 * len(dictionary) >= 128:
        raise ValueError(f"Theme dictionary for page {page:02X} exceeds signed index range")
    indexes = [dictionary.index(change) for change in changes] + [63]
    stream = iter(indexes)
    groups = zip_longest(stream, stream, stream, stream, fillvalue=63)
    encoded = b"".join(((a << 18) | (b << 12) | (c << 6) | d).to_bytes(3, "big")
                       for a, b, c, d in groups)
    return bytes((page, 3 * len(dictionary))) + b"".join(
        struct.pack(">HB", delta, mask) for delta, mask in dictionary) + encoded


def compile_gameplay():
    work = OUTPUT / "compile"
    env = dict(os.environ, MAZE_PHASE4_DISK="1", MAZE_PICKUP="0", MAZE_CAPACITY="0")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "compile_scroll_demo.py")],
                   cwd=ROOT, env=env, check=True)

    paint, symbols = assemble(work, "paint")
    (work / "painters.inc").write_text("".join(
        f"{name} equ ${value:04x}\n" for name, value in symbols.items()
        if re.fullmatch(r"(paint|dual)_\d+|p4_clip_span|p4_clip_column", name)))
    if len(paint) > 0x1900:
        raise ValueError("Painter overlaps the road graph")

    pages = {
        0x30: (work / "tile_map_30.bin").read_bytes(),
        0x31: (work / "tile_map_31.bin").read_bytes(),
        0x33: paint.ljust(0x1900, b"\0") + (work / "roads.bin").read_bytes(),
        0x38: bytes(0x0b00) + (work / "tile_patterns.bin").read_bytes(),
        0x3b: b"",
    }
    labels = {}
    car_sizes = {}
    for page in (0x34, 0x35, 0x3c, 0x3d):
        pages[page], entries = assemble(work, f"disk_cars_{page:02x}")
        car_sizes[f"{page:02X}"] = len(pages[page])
        for name, value in entries.items():
            if name.startswith("p4_draw_"):
                labels[name] = value
                labels[name.replace("draw", "bank")] = page
    for page in (0x3e, 0x3f):
        erasers, entries = assemble(work, f"sprite_page_{page}")
        if len(erasers) > 0x1000:
            raise ValueError(f"Car erasers overlap the owner {page:02X} header")
        labels.update((name, value) for name, value in entries.items() if name.startswith("p4_undo_"))
        pages[page] = (erasers.ljust(0x10f0, b"\0") + bytes([0xa5]) * 16
                       + bytes(6 * 144) + (b"\xff\0\0" * 6).ljust(0x90, b"\0")
                       + bytes([0x5a]) * 16)
    (work / "sprite_labels.inc").write_text("".join(
        f"{name} equ ${value:04x}\n" for name, value in labels.items()))

    profile = dict(MAZE=1, ROUND1=1, PHASE4=1, PHASE4_DISK=1)
    binary, symbols = assemble(work, "disk_runtime", SOURCE / "main.asm", profile)
    main_end = symbols["runtime_end"] - 0x2000
    overlay_size = symbols["overlay_end"] - 0xc000
    game_size = symbols["game_end"] - 0xc000
    fixed_size = symbols["disk_fixed_end"] - 0xfe90
    gateway_size = symbols["disk_audio_gate_end"] - 0x1600
    if (main_end > PAGE_BYTES or game_size > PAGE_BYTES
            or len(binary) != main_end + overlay_size + game_size + fixed_size + gateway_size):
        raise ValueError(f"Invalid disk runtime section sizes ({main_end}, {game_size}, {fixed_size})")
    pages[0x39] = binary[:main_end]
    pages[0x36] = binary[main_end + overlay_size:main_end + overlay_size + game_size]
    fixed_offset = main_end + overlay_size + game_size
    pages[0x3f] = pages[0x3f].ljust(0x1e90, b"\0") + binary[fixed_offset:fixed_offset + fixed_size]
    if len(pages[0x38]) > 0x0ea0:
        raise ValueError("Tile patterns overlap audio state")
    pages[0x38] = pages[0x38].ljust(0x1600, b"\0") + binary[-gateway_size:]
    pages[0x32], audio = compile_audio(work, assemble, SOURCE, symbols)
    audio["gateway_bytes"] = gateway_size

    hud_symbols = {name: symbols[name] for name in (
        "hud_page", "hud_address", "map_row", "get_new",
        "p4_hud_restore_aux", "p4_hud_fill_aux", "p4_hud_cold_aux",
    )}
    patch = bytearray()
    light_hashes = {}
    for page, dark, light in ((0x3a, "hud_pair", "hud_light"),
                               (0x37, "round_text", "round_text_light")):
        pages[page], _ = assemble(work, dark, defines=dict(profile, **hud_symbols))
        light_code, _ = assemble(work, light, defines=dict(profile, **hud_symbols))
        patch.extend(theme_patch(page, pages[page], light_code))
        light_hashes[f"{page:02X}"] = hashlib.sha256(light_code.ljust(PAGE_BYTES, b"\0")).hexdigest()
    patch.append(0)
    if len(patch) > 0x400:
        raise ValueError("XOR theme patches overlap the end of page 3D")
    if len(pages[0x3d]) > 0xda0:
        raise ValueError("Page 3D car routines exceed $0D9F")
    presentation = generate_presentation(work)
    (work / "presentation-imports.inc").write_text("".join(
        f"{name} equ ${symbols[name]:04x}\n" for name in (
            "score", "keyboard_init", "wait_fresh_blank", "disk_audio_post",
            "disk_audio_service", "disk_audio_switch", "disk_audio_next_source",
            "disk_audio_compare_joystick")))
    menu, menu_symbols = assemble(work, "disk_presentation", SOURCE / "disk_presentation.asm")
    if len(menu) > 0xc00:
        raise ValueError("Presentation exceeds $3D:$1000-$1BFF")
    presentation.update(bytes=len(menu), headroom_bytes=0xc00-len(menu), symbols=menu_symbols,
                        code_bytes=menu_symbols['pres_code_end']-0xd000,
                        data_bytes=menu_symbols['pres_end']-menu_symbols['pres_font_end'])
    pages[0x3d] = (pages[0x3d].ljust(0x1000, b"\0") + menu).ljust(0x1c00, b"\0") + patch

    text_save_end = symbols["DISK_TEXT_SAVE_END"] - 0xa000
    static_save_end = 0x1500 + (work / "hud.bin").stat().st_size // 3
    if static_save_end > 0x1980 or not 0x1a10 <= text_save_end <= 0x1e90:
        raise ValueError("Owner HUD or text save-under exceeds its allocation")
    return pages, {
        "symbols": symbols,
        "audio": audio,
        "presentation": presentation,
        "car_draw_bytes": car_sizes,
        "theme_patch_bytes": len(patch),
        "light_sha256": light_hashes,
        "runtime_high_water": {"38": PAGE_BYTES, "3B": 0x1000 + 13 * 304, "3E": text_save_end},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--pages", type=Path, help="directory with the hexadecimal .bin files from the page table")
    inputs.add_argument("--fixture", action="store_true", help="use synthetic data and a handoff loop")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--image", type=Path)
    args = parser.parse_args()
    output = args.output or (FIXTURE_OUTPUT if args.fixture else OUTPUT)
    gameplay = None
    if args.fixture:
        pages = fixture_pages()
    elif args.pages:
        pages = {}
        for page in PAGES:
            source = args.pages / f"{page:02x}.bin"
            pages[page] = AUDIO_STUB if page == 0x32 and not source.exists() else source.read_bytes()
    else:
        pages, gameplay = compile_gameplay()
    image = args.image or (output / "fixture.dsk" if args.fixture else IMAGE)
    result = build(pages, output, image, gameplay)
    print(f"{image}: {result['image_bytes']} bytes, {result['granules_used']}/68 granules")


if __name__ == "__main__":
    main()
