#!/usr/bin/env python3
"""Verify and decode the New Rally-X ROM assets using MAME 0.220 layouts.

By default the archive is /home/rastamafugg/mame/roms/nrallyx.zip and the
project root is the parent of this script. --out-dir names a project root;
the script writes assets/arcade/* and build/nrallyx-re/rom-linear.bin below it.
"""

from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile


MAME_SOURCE = (
    "MAME 0.220 src/mame/drivers/rallyx.cpp ROM_START(nrallyx), "
    "rallyx_charlayout, rallyx_spritelayout, dotlayout; "
    "src/mame/video/rallyx.cpp rallyx_palette"
)

# name: (size, CRC-32, SHA-1), as declared by MAME 0.220 ROM_START(nrallyx).
EXPECTED_ROMS: dict[str, tuple[int, str, str]] = {
    "nrx_prg1.1d": (0x1000, "ba7de9fc", "2133ca327589600bcbd796c213f034daa0457f72"),
    "nrx_prg2.1e": (0x1000, "eedfccae", "9fca8500f724864a2b73e38bd40cbaeef41617d7"),
    "nrx_prg3.1k": (0x1000, "b4d5d34a", "c533470aac040b3471d79fd6d35beb4fd4b5bb19"),
    "nrx_prg4.1l": (0x1000, "7da5496d", "ffac2c07dda57285673073266712fa2987e3b34f"),
    "nrx_chg1.8e": (0x0800, "1fff38a4", "5f6ccce2e0daad5915d017e8d067f187eb2ed41d"),
    "nrx_chg2.8d": (0x0800, "85d9fffd", "12dff66d98a808b9dc952b2d87a56308b46a973e"),
    "rx1-6.8m": (0x0100, "3c16f62c", "7a3800be410e306cf85753b9953ffc5575afbcd6"),
    "nrx1-1.11n": (0x0020, "a0a49017", "494c920a157e9f876d533c1b0146275a366c4989"),
    "nrx1-7.8p": (0x0100, "4e46f485", "3f013aafba96a76d410f2db16d1d24d2fb257aaf"),
    "rx1-2.4n": (0x0020, "8f574815", "4f84162db9d58b64742c67dc689eb665b9862fb3"),
    "rx1-3.7k": (0x0020, "b8861096", "26fad384ed7a1a1e0ba719b5578e2dbb09334a25"),
    "rx1-5.3p": (0x0100, "4bad7017", "3e6da9d798f5e07fa18d6ce7d0b148be98c766d5"),
    "rx1-4.2m": (0x0100, "77245b66", "0c4d0bee858b97632411c440bea6948a74759746"),
}

PROGRAM_LOADS = {
    "nrx_prg1.1d": ((0x000, 0x0000), (0x800, 0x1000)),
    "nrx_prg2.1e": ((0x000, 0x0800), (0x800, 0x1800)),
    "nrx_prg3.1k": ((0x000, 0x2000), (0x800, 0x3000)),
    "nrx_prg4.1l": ((0x000, 0x2800), (0x800, 0x3800)),
}
CAR_SPRITE_INDEX = 60

ROM_REGION_LOADS: dict[str, list[dict[str, Any]]] = {
    name: [
        {"region": "maincpu", "source_offset": src, "destination_offset": dst, "size": 0x800}
        for src, dst in loads
    ]
    for name, loads in PROGRAM_LOADS.items()
}
ROM_REGION_LOADS.update(
    {
        "nrx_chg1.8e": [{"region": "gfx1", "source_offset": 0, "destination_offset": 0, "size": 0x800}],
        "nrx_chg2.8d": [{"region": "gfx1", "source_offset": 0, "destination_offset": 0x800, "size": 0x800}],
        "rx1-6.8m": [{"region": "gfx2", "source_offset": 0, "destination_offset": 0, "size": 0x100}],
        "nrx1-1.11n": [{"region": "proms", "source_offset": 0, "destination_offset": 0, "size": 0x20}],
        "nrx1-7.8p": [{"region": "proms", "source_offset": 0, "destination_offset": 0x20, "size": 0x100}],
        "rx1-2.4n": [{"region": "proms", "source_offset": 0, "destination_offset": 0x120, "size": 0x20}],
        "rx1-3.7k": [{"region": "proms", "source_offset": 0, "destination_offset": 0x140, "size": 0x20}],
        "rx1-5.3p": [{"region": "namco", "source_offset": 0, "destination_offset": 0, "size": 0x100}],
        "rx1-4.2m": [{"region": "namco", "source_offset": 0, "destination_offset": 0x100, "size": 0x100}],
    }
)


def digest_record(data: bytes) -> dict[str, Any]:
    return {
        "size": len(data),
        "crc32": f"{binascii.crc32(data) & 0xffffffff:08x}",
        "sha1": hashlib.sha1(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    """Write an 8-bit grayscale PNG with pixel values 0..3 expanded to gray."""
    if len(pixels) != width * height:
        raise ValueError(f"PNG pixel count mismatch for {path}: {len(pixels)} != {width * height}")
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # PNG filter type 0.
        for pixel in pixels[y * width : (y + 1) * width]:
            rows.append(pixel * 85)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", binascii.crc32(body) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(rows), level=9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def verify_png(path: Path, expected_width: int, expected_height: int) -> None:
    """Validate PNG chunk CRCs, dimensions, grayscale format, and scanline data."""
    raw = path.read_bytes()
    signature = b"\x89PNG\r\n\x1a\n"
    if not raw.startswith(signature):
        raise ValueError(f"Invalid PNG signature: {path}")
    offset = len(signature)
    image_data = bytearray()
    dimensions: tuple[int, int] | None = None
    saw_end = False
    while offset < len(raw):
        if offset + 12 > len(raw):
            raise ValueError(f"Truncated PNG chunk: {path}")
        length = struct.unpack(">I", raw[offset : offset + 4])[0]
        kind = raw[offset + 4 : offset + 8]
        start, end = offset + 8, offset + 8 + length
        if end + 4 > len(raw):
            raise ValueError(f"Truncated PNG payload: {path}")
        payload = raw[start:end]
        expected_crc = struct.unpack(">I", raw[end : end + 4])[0]
        if (binascii.crc32(kind + payload) & 0xFFFFFFFF) != expected_crc:
            raise ValueError(f"PNG chunk CRC mismatch in {path}")
        if kind == b"IHDR":
            width, height, depth, color_type, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if (depth, color_type, compression, filtering, interlace) != (8, 0, 0, 0, 0):
                raise ValueError(f"Unexpected PNG encoding in {path}")
            dimensions = (width, height)
        elif kind == b"IDAT":
            image_data.extend(payload)
        elif kind == b"IEND":
            saw_end = True
            offset = end + 4
            break
        offset = end + 4
    if not saw_end or offset != len(raw):
        raise ValueError(f"Missing or trailing data after PNG IEND: {path}")
    if dimensions != (expected_width, expected_height):
        raise ValueError(f"PNG dimensions {dimensions} != {(expected_width, expected_height)}: {path}")
    decoded = zlib.decompress(bytes(image_data))
    stride = expected_width + 1
    if len(decoded) != stride * expected_height:
        raise ValueError(f"PNG scanline length mismatch: {path}")
    if any(decoded[y * stride] != 0 for y in range(expected_height)):
        raise ValueError(f"Unexpected PNG filter in {path}")


def mame_bit(data: bytes, bit_offset: int) -> int:
    """MAME gfx layouts count bit 0 from the most significant bit of byte 0."""
    return (data[bit_offset >> 3] >> (7 - (bit_offset & 7))) & 1


def decode_gfx_element(
    region: bytes,
    *,
    width: int,
    height: int,
    count: int,
    plane_offsets: list[int],
    x_offsets: list[int],
    y_offsets: list[int],
    char_increment: int,
) -> list[list[list[int]]]:
    if len(x_offsets) != width or len(y_offsets) != height:
        raise ValueError("Graphics layout dimensions do not match offsets")
    elements: list[list[list[int]]] = []
    for code in range(count):
        base = code * char_increment
        image: list[list[int]] = []
        for y in range(height):
            row: list[int] = []
            for x in range(width):
                pen = 0
                for plane, plane_offset in enumerate(plane_offsets):
                    pen |= mame_bit(region, base + plane_offset + x_offsets[x] + y_offsets[y]) << plane
                row.append(pen)
            image.append(row)
        elements.append(image)
    return elements


def sheet_pixels(elements: list[list[list[int]]], columns: int, width: int, height: int) -> tuple[int, int, bytes]:
    rows = (len(elements) + columns - 1) // columns
    sheet_width, sheet_height = columns * width, rows * height
    output = bytearray(sheet_width * sheet_height)
    for index, element in enumerate(elements):
        ox, oy = (index % columns) * width, (index // columns) * height
        for y, row in enumerate(element):
            start = (oy + y) * sheet_width + ox
            output[start : start + width] = bytes(row)
    return sheet_width, sheet_height, bytes(output)


def ascii_art(pixels: list[list[int]]) -> str:
    shades = " .o#"
    return "\n".join("".join(shades[value] for value in row) for row in pixels)


def assert_ascii_glyphs(tiles: list[list[list[int]]]) -> dict[str, int]:
    glyph_ids = [*range(ord("0"), ord("9") + 1), *range(ord("A"), ord("Z") + 1)]
    glyphs = {chr(code): code for code in glyph_ids}
    signatures: set[tuple[int, ...]] = set()
    for char, code in glyphs.items():
        pixels = tiles[code]
        signature = tuple(pixel for row in pixels for pixel in row)
        if not any(signature):
            raise ValueError(f"ASCII glyph {char!r} (tile {code}) decoded blank")
        if signature in signatures:
            raise ValueError(f"ASCII glyph {char!r} duplicates an earlier glyph")
        signatures.add(signature)
    return glyphs


def emit_ascii_sanity(tiles: list[list[list[int]]], car_sprite: list[list[int]], car_index: int) -> None:
    for char in ("A", "0", "1"):
        print(f"ASCII {char!r} (tile {ord(char)}):\n{ascii_art(tiles[ord(char)])}")
    print(f"Car sprite {car_index}:\n{ascii_art(car_sprite)}")


def main() -> int:
    project_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rom-zip",
        type=Path,
        default=Path("/home/rastamafugg/mame/roms/nrallyx.zip"),
        help="MAME nrallyx.zip path (default: %(default)s)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=project_root,
        help="project root to receive assets/arcade and build outputs (default: script's project root)",
    )
    args = parser.parse_args()
    out_root = args.out_dir.resolve()
    arcade_dir = out_root / "assets" / "arcade"
    build_dir = out_root / "build" / "nrallyx-re"
    arcade_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)

    if not args.rom_zip.is_file():
        raise FileNotFoundError(f"ROM archive not found: {args.rom_zip}")
    try:
        archive = ZipFile(args.rom_zip)
    except (OSError, BadZipFile) as exc:
        raise ValueError(f"Unable to read ROM archive {args.rom_zip}: {exc}") from exc

    with archive:
        infos = archive.infolist()
        available_names = [info.filename for info in infos]
        duplicate_expected = sorted(name for name in EXPECTED_ROMS if available_names.count(name) != 1)
        if duplicate_expected:
            raise ValueError("Expected each MAME ROM member exactly once; missing or duplicate: " + ", ".join(duplicate_expected))

        roms: dict[str, bytes] = {}
        input_manifest: dict[str, Any] = {}
        for name, (expected_size, expected_crc, expected_sha1) in EXPECTED_ROMS.items():
            data = archive.read(name)
            actual = digest_record(data)
            if actual["size"] != expected_size:
                raise ValueError(f"{name}: size {actual['size']} != MAME size {expected_size}")
            if actual["crc32"] != expected_crc:
                raise ValueError(f"{name}: CRC-32 {actual['crc32']} != MAME CRC-32 {expected_crc}")
            if actual["sha1"] != expected_sha1:
                raise ValueError(f"{name}: SHA-1 {actual['sha1']} != MAME SHA-1 {expected_sha1}")
            roms[name] = data
            input_manifest[name] = {**actual, "mame_crc32": expected_crc, "mame_sha1": expected_sha1, "load_offsets": ROM_REGION_LOADS[name]}

    linear = bytearray(0x4000)
    for name, loads in PROGRAM_LOADS.items():
        data = roms[name]
        for source_offset, destination_offset in loads:
            linear[destination_offset : destination_offset + 0x800] = data[source_offset : source_offset + 0x800]
    linear_bytes = bytes(linear)
    linear_path = build_dir / "rom-linear.bin"
    linear_path.write_bytes(linear_bytes)

    gfx1 = roms["nrx_chg1.8e"] + roms["nrx_chg2.8d"]
    tile_x = [64, 65, 66, 67, 0, 1, 2, 3]
    tile_y = [row * 8 for row in range(8)]
    tiles = decode_gfx_element(
        gfx1,
        width=8,
        height=8,
        count=256,
        plane_offsets=[0, 4],
        x_offsets=tile_x,
        y_offsets=tile_y,
        char_increment=16 * 8,
    )
    sprite_x = [
        *[64 + i for i in range(4)],
        *[128 + i for i in range(4)],
        *[192 + i for i in range(4)],
        0, 1, 2, 3,
    ]
    sprite_y = [*range(0, 8 * 8, 8), *range(32 * 8, 40 * 8, 8)]
    sprites = decode_gfx_element(
        gfx1,
        width=16,
        height=16,
        count=64,
        plane_offsets=[0, 4],
        x_offsets=sprite_x,
        y_offsets=sprite_y,
        char_increment=64 * 8,
    )
    ascii_glyphs = assert_ascii_glyphs(tiles)

    tile_width, tile_height, tile_sheet = sheet_pixels(tiles, 16, 8, 8)
    sprite_width, sprite_height, sprite_sheet = sheet_pixels(sprites, 8, 16, 16)
    write_png(arcade_dir / "tiles_raw2bpp.png", tile_width, tile_height, tile_sheet)
    write_png(arcade_dir / "sprites_raw2bpp.png", sprite_width, sprite_height, sprite_sheet)

    tile_data = {
        "game": "New Rally-X (nrallyx)",
        "source_roms": ["nrx_chg1.8e", "nrx_chg2.8d"],
        "layout_source": MAME_SOURCE,
        "layout": {
            "name": "rallyx_charlayout",
            "size": [8, 8],
            "planes": 2,
            "plane_bit_offsets": [0, 4],
            "x_bit_offsets": tile_x,
            "y_bit_offsets": tile_y,
            "element_increment_bits": 128,
            "bit_numbering": "MAME bit offset 0 is the most significant bit of byte 0",
            "pixel_value": "plane 0 is bit 0; plane 1 is bit 1",
        },
        "sheet": {"file": "tiles_raw2bpp.png", "columns": 16, "rows": 16, "width": tile_width, "height": tile_height},
        "ascii_glyph_tile_indices": ascii_glyphs,
        "tiles": [{"index": i, "pixels": tile} for i, tile in enumerate(tiles)],
    }
    sprite_data = {
        "game": "New Rally-X (nrallyx)",
        "source_roms": ["nrx_chg1.8e", "nrx_chg2.8d"],
        "layout_source": MAME_SOURCE,
        "layout": {
            "name": "rallyx_spritelayout",
            "size": [16, 16],
            "planes": 2,
            "plane_bit_offsets": [0, 4],
            "x_bit_offsets": sprite_x,
            "y_bit_offsets": sprite_y,
            "element_increment_bits": 512,
            "bit_numbering": "MAME bit offset 0 is the most significant bit of byte 0",
            "pixel_value": "plane 0 is bit 0; plane 1 is bit 1",
        },
        "sheet": {"file": "sprites_raw2bpp.png", "columns": 8, "rows": 8, "width": sprite_width, "height": sprite_height},
        "sprites": [{"index": i, "pixels": sprite} for i, sprite in enumerate(sprites)],
    }
    (arcade_dir / "tiles.json").write_bytes(json_bytes(tile_data))
    (arcade_dir / "sprites.json").write_bytes(json_bytes(sprite_data))

    radar_prom = roms["rx1-6.8m"]
    radar_layout = {
        "name": "dotlayout",
        "size": [4, 4],
        "elements": 8,
        "planes": 2,
        "plane_bit_offsets": [6, 7],
        "x_bit_offsets": [0, 8, 16, 24],
        "y_bit_offsets": [0, 32, 64, 96],
        "element_increment_bits": 128,
        "bit_numbering": "MAME bit offset 0 is the most significant bit of byte 0",
        "pixel_value": "plane 0 is bit 0; plane 1 is bit 1",
    }
    radar_dots = decode_gfx_element(
        radar_prom,
        width=4,
        height=4,
        count=8,
        plane_offsets=radar_layout["plane_bit_offsets"],
        x_offsets=radar_layout["x_bit_offsets"],
        y_offsets=radar_layout["y_bit_offsets"],
        char_increment=radar_layout["element_increment_bits"],
    )
    radar_width, radar_height, radar_sheet = sheet_pixels(radar_dots, 8, 4, 4)
    write_png(arcade_dir / "radar_dots.png", radar_width, radar_height, radar_sheet)
    (arcade_dir / "radar_dots.json").write_bytes(
        json_bytes(
            {
                "game": "New Rally-X (nrallyx)",
                "source_rom": "rx1-6.8m",
                "layout_source": MAME_SOURCE,
                "layout": radar_layout,
                "sheet": {"file": "radar_dots.png", "columns": 8, "rows": 1, "width": radar_width, "height": radar_height},
                "dots": [{"index": i, "pixels": dot} for i, dot in enumerate(radar_dots)],
            }
        )
    )

    # MAME's nrallyx region order marks rx1-5.3p active and rx1-4.2m unused.
    waveforms: dict[str, Any] = {
        "game": "New Rally-X (nrallyx)",
        "source": MAME_SOURCE,
        "format": "8 waveforms x 32 samples; each PROM byte contributes its low 4 bits",
        "mame_sample_conversion": "signed_sample = (raw_nibble - 8), from namco_audio_device::update_namco_waveform",
        "proms": {},
    }
    for name, active in (("rx1-5.3p", True), ("rx1-4.2m", False)):
        data = roms[name]
        waveform_records = []
        for index in range(8):
            raw = [value & 0x0F for value in data[index * 32 : (index + 1) * 32]]
            waveform_records.append(
                {"index": index, "prom_offset": index * 32, "raw_nibbles": raw, "signed_samples": [sample - 8 for sample in raw]}
            )
        waveforms["proms"][name] = {
            "active_in_nrallyx": active,
            "mame_region_offset": ROM_REGION_LOADS[name][0]["destination_offset"],
            "waveforms": waveform_records,
        }
    (arcade_dir / "waveforms.json").write_bytes(json_bytes(waveforms))

    # MAME uses 0x21/0x47/0x97 for RGB resistor-weighted bits and 0x51/0xae for B.
    rgb_weights = [0x21, 0x47, 0x97]
    blue_weights = [0x51, 0xAE]
    palette_prom = roms["nrx1-1.11n"]
    lookup_prom = roms["nrx1-7.8p"]
    palette = []
    for index, value in enumerate(palette_prom):
        red = sum(((value >> bit) & 1) * weight for bit, weight in enumerate(rgb_weights))
        green = sum(((value >> (bit + 3)) & 1) * weight for bit, weight in enumerate(rgb_weights))
        blue = sum(((value >> (bit + 6)) & 1) * weight for bit, weight in enumerate(blue_weights))
        palette.append({"index": index, "prom_byte": value, "rgb": [red, green, blue]})
    lookup_entries = [value & 0x0F for value in lookup_prom]
    (arcade_dir / "proms.json").write_bytes(
        json_bytes(
            {
                "game": "New Rally-X (nrallyx)",
                "source": MAME_SOURCE,
                "palette_decode": {
                    "prom": "nrx1-1.11n",
                    "size": 32,
                    "resistors_ohms": {"red_bits_0_1_2": [1000, 470, 220], "green_bits_3_4_5": [1000, 470, 220], "blue_bits_6_7": [470, 220], "blue_pull_down": 1000},
                    "weights": {"red": rgb_weights, "green": rgb_weights, "blue": blue_weights},
                    "bit_layout": {"red": [0, 1, 2], "green": [3, 4, 5], "blue": [6, 7]},
                    "raw_hex": palette_prom.hex(),
                    "colors": palette,
                },
                "color_lookup": {
                    "prom": "nrx1-7.8p",
                    "size": 256,
                    "mame_operation": "palette index = PROM byte & 0x0f",
                    "raw_hex": lookup_prom.hex(),
                    "entries": lookup_entries,
                },
                "unused_video_proms": {
                    "rx1-2.4n": {"role": "video layout; MAME marks unused", "raw_hex": roms["rx1-2.4n"].hex()},
                    "rx1-3.7k": {"role": "video timing; MAME marks unused", "raw_hex": roms["rx1-3.7k"].hex()},
                },
            }
        )
    )

    generated_paths = [
        arcade_dir / "tiles.json",
        arcade_dir / "tiles_raw2bpp.png",
        arcade_dir / "sprites.json",
        arcade_dir / "sprites_raw2bpp.png",
        arcade_dir / "radar_dots.json",
        arcade_dir / "radar_dots.png",
        arcade_dir / "waveforms.json",
        arcade_dir / "proms.json",
        linear_path,
    ]
    output_manifest = {
        str(path.relative_to(out_root)).replace("\\", "/"): digest_record(path.read_bytes()) for path in generated_paths
    }
    manifest = {
        "game": "New Rally-X (nrallyx)",
        "mame_reference": MAME_SOURCE,
        "source_archive": str(args.rom_zip),
        "verified_rom_count": len(input_manifest),
        "roms": input_manifest,
        "program_rom": {
            "output": "build/nrallyx-re/rom-linear.bin",
            "size": len(linear_bytes),
            "sha256": hashlib.sha256(linear_bytes).hexdigest(),
            "sha1": hashlib.sha1(linear_bytes).hexdigest(),
            "crc32": f"{binascii.crc32(linear_bytes) & 0xffffffff:08x}",
            "load_layout": [
                {"rom": name, "source_offset": src, "destination_offset": dst, "size": 0x800}
                for name, loads in PROGRAM_LOADS.items()
                for src, dst in loads
            ],
        },
        "decoded_asset_hashes": output_manifest,
        "graphics_layouts": {
            "characters": tile_data["layout"],
            "sprites": sprite_data["layout"],
            "radar_dots": radar_layout,
        },
        "palette_weights_confirmed": {"red": rgb_weights, "green": rgb_weights, "blue": blue_weights},
        "sound_prom_usage": {"active": "rx1-5.3p", "unused": "rx1-4.2m"},
        "sanity_checks": {
            "ascii_glyphs_nonblank_and_unique": list(ascii_glyphs),
            "ascii_glyph_tile_indices": ascii_glyphs,
            "car_sprite_index_for_display": CAR_SPRITE_INDEX,
        },
    }
    (arcade_dir / "rom-manifest.json").write_bytes(json_bytes(manifest))

    if not any(pixel for row in sprites[CAR_SPRITE_INDEX] for pixel in row):
        raise ValueError(f"Car sanity sprite {CAR_SPRITE_INDEX} decoded blank")

    json_paths = [
        arcade_dir / "tiles.json",
        arcade_dir / "sprites.json",
        arcade_dir / "radar_dots.json",
        arcade_dir / "waveforms.json",
        arcade_dir / "proms.json",
        arcade_dir / "rom-manifest.json",
    ]
    for path in json_paths:
        json.loads(path.read_text(encoding="utf-8"))
    verify_png(arcade_dir / "tiles_raw2bpp.png", tile_width, tile_height)
    verify_png(arcade_dir / "sprites_raw2bpp.png", sprite_width, sprite_height)
    verify_png(arcade_dir / "radar_dots.png", radar_width, radar_height)
    for relative_path, expected_digest in output_manifest.items():
        actual_digest = digest_record((out_root / relative_path).read_bytes())
        if actual_digest != expected_digest:
            raise ValueError(f"Generated asset hash mismatch: {relative_path}")

    emit_ascii_sanity(tiles, sprites[CAR_SPRITE_INDEX], CAR_SPRITE_INDEX)
    print(f"Verified {len(input_manifest)} ROMs against MAME 0.220 CRC-32 and SHA-1.")
    print(f"Linear ROM SHA-256: {hashlib.sha256(linear_bytes).hexdigest()}")
    print(f"Wrote {len(generated_paths) + 1} assets under {out_root}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, BadZipFile) as exc:
        print(f"extract_rom_assets.py: error: {exc}", file=sys.stderr)
        raise SystemExit(1)
