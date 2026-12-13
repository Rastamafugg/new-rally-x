#!/usr/bin/env python3
"""Extract verified New Rally-X ROM tables into a reviewable JSON file."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ROM_PATH = ROOT / "build" / "nrallyx-re" / "rom-linear.bin"
ANALYSIS_PATH = ROOT / "build" / "nrallyx-re" / "z80-analysis.md"
ASM_PATH = ROOT / "build" / "nrallyx-re" / "maincpu.asm"
TILES_PATH = ROOT / "assets" / "arcade" / "tiles.json"
OUTPUT_PATH = ROOT / "build" / "nrallyx-re" / "rom-tables.json"

EXPECTED_ROM_SIZE = 0x4000
EXPECTED_ROM_SHA256 = "d6943e556fcd6ffc32bcc1cc4abbec2249c16a2059a3cdc0ba9c942dbb765d4c"


def address(value: int) -> str:
    return f"${value:04X}"


def byte_hex(value: int) -> str:
    return f"0x{value:02X}"


def word_hex(value: int) -> str:
    return f"0x{value:04X}"


def raw_hex(data: bytes | bytearray | list[int]) -> str:
    return " ".join(f"{value:02X}" for value in data)


def get_span(rom: bytes, start: int, end: int) -> bytes:
    if start < 0 or end < start or end >= len(rom):
        raise ValueError(f"Invalid ROM span {address(start)}–{address(end)}")
    return rom[start : end + 1]


def decode_tile_bytes(data: bytes | list[int], tile_chars: dict[int, str]) -> str:
    punctuation = {
        0x21: "!",
        0x27: "'",
        0x28: "(",
        0x29: ")",
        0x2D: "-",
        0x2E: ".",
        0x3A: ":",
        0x3D: "=",
        0x40: " ",
    }
    decoded: list[str] = []
    for value in data:
        if value in tile_chars:
            decoded.append(tile_chars[value])
        elif value in punctuation:
            decoded.append(punctuation[value])
        else:
            decoded.append(f"[0x{value:02X}]")
    return "".join(decoded)


def asm_byte_at(asm_text: str, address_value: int) -> int | None:
    match = re.search(
        rf"(?m)^{address_value:04X}:\s+([0-9A-Fa-f]{{2}})\b", asm_text
    )
    return int(match.group(1), 16) if match else None


def extract_checksums(rom: bytes, analysis_text: str) -> dict[str, Any]:
    expected_match = re.search(r"SHA-256 \*\*([0-9a-f]{64})\*\*", analysis_text)
    analysis_sha = expected_match.group(1) if expected_match else None
    computed = [
        sum(rom[index * 0x1000 : (index + 1) * 0x1000]) & 0xFF
        for index in range(4)
    ]
    stored = list(rom[0x3FF9:0x3FFD])
    return {
        "block_size_bytes": 4096,
        "algorithm": "sum of each consecutive 4 KiB block modulo 256",
        "rom_linear_sha256": sha256(rom).hexdigest(),
        "analysis_sha256": analysis_sha,
        "sha256_matches_analysis": sha256(rom).hexdigest() == analysis_sha,
        "checksum_table_start": address(0x3FF9),
        "checksum_table_end": address(0x3FFC),
        "stored_checksum_bytes": [byte_hex(value) for value in stored],
        "blocks": [
            {
                "index": index,
                "start_address": address(index * 0x1000),
                "end_address": address((index + 1) * 0x1000 - 1),
                "computed_mod_256": computed[index],
                "computed_hex": byte_hex(computed[index]),
                "stored_byte_address": address(0x3FF9 + index),
                "stored_byte": byte_hex(stored[index]),
                "matches": computed[index] == stored[index],
            }
            for index in range(4)
        ],
        "all_checksums_match": computed == stored,
    }


def build_maze(rom: bytes, page_base: int) -> dict[str, Any]:
    rows: list[str] = []
    walls: set[tuple[int, int]] = set()
    for y in range(56):
        row_chars: list[str] = []
        for x in range(32):
            byte_value = rom[page_base + 4 * y + (x >> 3)]
            wall = (byte_value >> (7 - (x & 7))) & 1
            row_chars.append("#" if wall else ".")
            if wall:
                walls.add((x, y))
        rows.append("".join(row_chars))

    neighborhood_masks = list(rom[0x2531:0x253A])
    raw_descriptor_counts: Counter[int] = Counter()
    emitted_descriptor_counts: Counter[int] = Counter()
    neighbor_wall_counts: Counter[int] = Counter()
    zero_before_fallback = 0
    for x, y in walls:
        descriptor = 0
        wall_neighbors = 0
        mask_index = 0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if (nx, ny) in walls:
                    descriptor |= neighborhood_masks[mask_index]
                    if dx != 0 or dy != 0:
                        wall_neighbors += 1
                mask_index += 1
        raw_descriptor_counts[descriptor] += 1
        neighbor_wall_counts[wall_neighbors] += 1
        emitted = descriptor
        if emitted == 0:
            zero_before_fallback += 1
            emitted = 0x87
        emitted_descriptor_counts[emitted] += 1

    return {
        "page_base": address(page_base),
        "terrain_start": address(page_base),
        "terrain_end": address(page_base + 0xDF),
        "rows": rows,
        "height": 56,
        "width": 32,
        "open_road_cells": 56 * 32 - len(walls),
        "wall_cells": len(walls),
        "wall_descriptor_sanity": {
            "algorithm": "OR the ROM's row-major 3x3 neighborhood masks for wall neighbors; if the result is zero, emit 0x87",
            "mask_table_start": address(0x2531),
            "mask_table_end": address(0x2539),
            "mask_bytes": [byte_hex(value) for value in neighborhood_masks],
            "outside_map_neighbors": "excluded from the modeled neighborhood",
            "evaluated_wall_cells": len(walls),
            "zero_descriptor_before_fallback": zero_before_fallback,
            "emitted_0x87_fallbacks": zero_before_fallback,
            "neighbor_wall_count_histogram": {
                str(key): neighbor_wall_counts[key]
                for key in sorted(neighbor_wall_counts)
            },
            "raw_descriptor_histogram": {
                byte_hex(key): raw_descriptor_counts[key]
                for key in sorted(raw_descriptor_counts)
            },
            "emitted_descriptor_histogram": {
                byte_hex(key): emitted_descriptor_counts[key]
                for key in sorted(emitted_descriptor_counts)
            },
        },
    }


def coordinate_pairs(rom: bytes, start: int, count: int) -> list[dict[str, Any]]:
    result = []
    for index in range(count):
        x = rom[start + 2 * index]
        y = rom[start + 2 * index + 1]
        result.append(
            {
                "index": index,
                "x": x,
                "y": y,
                "x_hex": byte_hex(x),
                "y_hex": byte_hex(y),
            }
        )
    return result


def terrain_status(maze: dict[str, Any], x: int, y: int) -> str:
    if x < 0 or x >= 32 or y < 0 or y >= 56:
        return "out_of_range"
    return "wall" if maze["rows"][y][x] == "#" else "road"


def extract_rocks(rom: bytes, mazes: dict[int, dict[str, Any]]) -> dict[str, Any]:
    maps = []
    for page in range(0x30, 0x34):
        start = (page << 8) + 0xE0
        points = coordinate_pairs(rom, start, 16)
        for point in points:
            status = terrain_status(mazes[page], point["x"], point["y"])
            point["terrain_status"] = status
            point["open_road"] = status == "road"
        counts = Counter(point["terrain_status"] for point in points)
        maps.append(
            {
                "map_page": byte_hex(page),
                "start_address": address(start),
                "end_address": address(start + 0x1F),
                "candidate_count": len(points),
                "candidates": points,
                "terrain_status_counts": dict(counts),
            }
        )
    zero_start = 0x34E0
    zero_bytes = get_span(rom, zero_start, 0x34FF)
    return {
        "candidate_tables": maps,
        "page_34_tail": {
            "start_address": address(zero_start),
            "end_address": address(0x34FF),
            "raw_hex": raw_hex(zero_bytes),
            "all_zero": all(value == 0 for value in zero_bytes),
            "note": "$34E0-$34FF is zeroed",
        },
    }


def extract_unresolved_coordinates(
    rom: bytes, mazes: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    blocks = []
    for block_index, page in enumerate(range(0x30, 0x34)):
        start = 0x3500 + block_index * 0x20
        points = coordinate_pairs(rom, start, 16)
        for point in points:
            status = terrain_status(mazes[page], point["x"], point["y"])
            point["terrain_status"] = status
            point["open_road"] = status == "road"
        blocks.append(
            {
                "start_address": address(start),
                "end_address": address(start + 0x1F),
                "map_page_checked": byte_hex(page),
                "pair_count": len(points),
                "open_road_count": sum(point["open_road"] for point in points),
                "all_open_road": all(point["open_road"] for point in points),
                "coordinates": points,
            }
        )
    return blocks


def extract_rounds_and_speeds(rom: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    speed_fields = [
        "normal_opponent_speed",
        "target_player_speed",
        "alternate_opponent_speed",
        "exhausted_speed_floor",
    ]
    speeds = []
    for index in range(21):
        start = 0x23DD + index * 8
        values = [rom[start + 2 * word] | (rom[start + 2 * word + 1] << 8) for word in range(4)]
        speeds.append(
            {
                "index": index,
                "start_address": address(start),
                "end_address": address(start + 7),
                "raw_hex": raw_hex(get_span(rom, start, start + 7)),
                "velocities": {
                    field: {"hex": word_hex(value), "decimal": value}
                    for field, value in zip(speed_fields, values)
                },
            }
        )

    rounds = []
    for index in range(19):
        start = 0x2345 + index * 8
        record = list(rom[start : start + 8])
        slots = []
        for slot_index, byte_offset in enumerate(record[4:8], 1):
            aligned = byte_offset % 8 == 0
            speed_index = byte_offset // 8 if aligned else None
            record_address = 0x23DD + byte_offset
            valid = aligned and speed_index is not None and speed_index < len(speeds)
            slots.append(
                {
                    "slot": slot_index,
                    "speed_table_byte_offset": byte_hex(byte_offset),
                    "speed_record_index": speed_index if valid else None,
                    "speed_record_address": address(record_address) if valid else None,
                    "valid_speed_record": valid,
                }
            )
        rounds.append(
            {
                "displayed_round": index + 1,
                "start_address": address(start),
                "end_address": address(start + 7),
                "raw_hex": raw_hex(record),
                "red_cars": record[0],
                "fuel_divider": record[1],
                "tier_interval": record[2],
                "rocks": record[3],
                "speed_table_offsets": slots,
            }
        )
    return rounds, speeds


def score_row_numeric(row: bytes) -> dict[str, Any]:
    digit_offsets = [2, 1, 0, 7, 6, 5, 4, 3]
    digits: list[int] = []
    for offset in digit_offsets:
        value = row[offset]
        if 0 <= value <= 9:
            digits.append(value)
        elif 0x30 <= value <= 0x39:
            digits.append(value - 0x30)
        elif value == 0x40:
            digits.append(0)
        else:
            return {
                "is_numeric_score_row": False,
                "encoded_digit_order_offsets": digit_offsets,
                "numeric_score_units": None,
                "points": None,
            }
    # The carry order starts at row+2, so the first digit is least significant.
    score_units = sum(value * (10**place) for place, value in enumerate(digits))
    return {
        "is_numeric_score_row": True,
        "encoded_digit_order_offsets": digit_offsets,
        "digits_least_to_most_significant": digits,
        "numeric_score_units": score_units,
        "points_per_score_unit": 10,
        "points": score_units * 10,
    }


def extract_bonus(rom: bytes, tile_chars: dict[int, str]) -> dict[str, Any]:
    matrices = []
    for matrix_name, start in (("first", 0x2485), ("second", 0x24A5)):
        entries = []
        for index in range(16):
            pointer = rom[start + index * 2] | (rom[start + index * 2 + 1] << 8)
            row_offset = pointer - 0x24C5
            resolved_row = None
            if 0 <= row_offset <= 0x3F and row_offset % 8 == 0:
                resolved_row = row_offset // 8
            entries.append(
                {
                    "index": index,
                    "pointer": word_hex(pointer),
                    "resolved_score_row_index": resolved_row,
                    "resolved_score_row_address": address(pointer)
                    if resolved_row is not None
                    else None,
                }
            )
        matrices.append(
            {
                "name": matrix_name,
                "start_address": address(start),
                "end_address": address(start + 0x1F),
                "entry_count": len(entries),
                "entries": entries,
            }
        )

    rows = []
    for index in range(8):
        start = 0x24C5 + index * 8
        raw = get_span(rom, start, start + 7)
        numeric = score_row_numeric(raw)
        rows.append(
            {
                "index": index,
                "start_address": address(start),
                "end_address": address(start + 7),
                "raw_hex": raw_hex(raw),
                "raw_bytes": [byte_hex(value) for value in raw],
                **numeric,
                "decoded_text_fragment": decode_tile_bytes(raw, tile_chars)
                if not numeric["is_numeric_score_row"]
                else None,
                "kind": "no_bonus_sentinel" if start == 0x24E5 else "score_threshold",
            }
        )
    return {
        "pointer_matrices": matrices,
        "score_rows_start": address(0x24C5),
        "score_rows_end": address(0x2504),
        "score_rows": rows,
        "score_digit_decode": {
            "digit_byte_order_by_offset": [2, 1, 0, 7, 6, 5, 4, 3],
            "blank_byte": byte_hex(0x40),
            "blank_interpreted_as_digit": 0,
            "score_points_per_encoded_unit": 10,
            "basis": "The score increment routine starts at row+2 and carries through offsets +1,+0,+7,+6,+5,+4,+3, so the digit sequence is least-significant first; each score increment is ten points per z80-analysis.md.",
        },
    }


def extract_lookup_tables(rom: bytes) -> dict[str, Any]:
    feature_start, feature_end = 0x2505, 0x2528
    wall_start, wall_end = 0x2529, 0x2530
    neighbor_start, neighbor_end = 0x2531, 0x2539
    pose_start, pose_end = 0x253A, 0x2551
    recipe_start, recipe_end = 0x2552, 0x257E
    feature = list(get_span(rom, feature_start, feature_end))
    wall_tiles = list(get_span(rom, wall_start, wall_end))
    neighbor_masks = list(get_span(rom, neighbor_start, neighbor_end))
    poses = list(get_span(rom, pose_start, pose_end))
    recipes = list(get_span(rom, recipe_start, recipe_end))
    return {
        "wall_feature_masks": {
            "start_address": address(feature_start),
            "end_address": address(feature_end),
            "entry_count": len(feature),
            "bytes": [byte_hex(value) for value in feature],
        },
        "wall_tiles": {
            "start_address": address(wall_start),
            "end_address": address(wall_end),
            "entry_count": len(wall_tiles),
            "bytes": [byte_hex(value) for value in wall_tiles],
        },
        "neighborhood_masks": {
            "start_address": address(neighbor_start),
            "end_address": address(neighbor_end),
            "layout": "row-major 3x3 masks",
            "entry_count": len(neighbor_masks),
            "bytes": [byte_hex(value) for value in neighbor_masks],
        },
        "directional_sprite_poses": {
            "start_address": address(pose_start),
            "end_address": address(pose_end),
            "entry_count": len(poses),
            "bytes": [byte_hex(value) for value in poses],
            "sequences": [
                {
                    "index": sequence_index,
                    "start_address": address(pose_start + sequence_index * 12),
                    "end_address": address(pose_start + sequence_index * 12 + 11),
                    "pose_bytes": [byte_hex(value) for value in poses[sequence_index * 12 : sequence_index * 12 + 12]],
                }
                for sequence_index in range(2)
            ],
        },
        "object_road_3x3_tile_recipes": {
            "start_address": address(recipe_start),
            "end_address": address(recipe_end),
            "recipe_count": len(recipes) // 9,
            "entries_per_recipe": 9,
            "class_names_from_work_grid_notes": [
                "road",
                "normal_flag",
                "special_flag",
                "rock",
                "lucky_flag",
            ],
            "recipes": [
                {
                    "index": recipe_index,
                    "class_name": [
                        "road",
                        "normal_flag",
                        "special_flag",
                        "rock",
                        "lucky_flag",
                    ][recipe_index],
                    "start_address": address(recipe_start + recipe_index * 9),
                    "end_address": address(recipe_start + recipe_index * 9 + 8),
                    "tile_bytes_row_major": [byte_hex(value) for value in recipes[recipe_index * 9 : recipe_index * 9 + 9]],
                }
                for recipe_index in range(len(recipes) // 9)
            ],
        },
        "unclassified_0x257f": {
            "address": address(0x257F),
            "byte": byte_hex(rom[0x257F]),
        },
    }


def make_text_record(
    rom: bytes,
    tile_chars: dict[int, str],
    *,
    start: int,
    end: int,
    fmt: str,
    decoded_bytes: bytes | None = None,
    **extra: Any,
) -> dict[str, Any]:
    raw = get_span(rom, start, end)
    payload = raw if decoded_bytes is None else decoded_bytes
    return {
        "start_address": address(start),
        "end_address": address(end),
        "format": fmt,
        "raw_hex": raw_hex(raw),
        "decoded_ascii": decode_tile_bytes(payload, tile_chars),
        **extra,
    }


def parse_length_prefixed(rom: bytes, tile_chars: dict[int, str], start: int) -> dict[str, Any]:
    count = rom[start]
    end = start + count
    payload = get_span(rom, start + 1, end)
    return make_text_record(
        rom,
        tile_chars,
        start=start,
        end=end,
        fmt="length_prefixed",
        decoded_bytes=payload,
        payload_start_address=address(start + 1),
        payload_end_address=address(end),
        length_prefix= count,
        payload_raw_hex=raw_hex(payload),
    )


def parse_color_count(rom: bytes, tile_chars: dict[int, str], start: int, *, cited_start: int | None = None) -> dict[str, Any]:
    color, count = rom[start], rom[start + 1]
    payload_start = start + 2
    end = payload_start + count - 1
    payload = get_span(rom, payload_start, end)
    record = make_text_record(
        rom,
        tile_chars,
        start=start,
        end=end,
        fmt="color_count_prefixed",
        decoded_bytes=payload,
        color_byte=byte_hex(color),
        count_prefix=count,
        payload_start_address=address(payload_start),
        payload_end_address=address(end),
        payload_raw_hex=raw_hex(payload),
    )
    if cited_start is not None:
        record["cited_address"] = address(cited_start)
    return record


def parse_terminated_strings(
    rom: bytes, tile_chars: dict[int, str], start: int, end: int
) -> dict[str, Any]:
    strings = []
    cursor = start
    while cursor <= end:
        delimiter = rom.find(b"\x20", cursor, end + 1)
        if delimiter < 0:
            if cursor <= end:
                strings.append(
                    make_text_record(
                        rom,
                        tile_chars,
                        start=cursor,
                        end=end,
                        fmt="0x20_terminated",
                        decoded_bytes=get_span(rom, cursor, end),
                        terminated=False,
                    )
                )
            break
        if delimiter > cursor:
            strings.append(
                make_text_record(
                    rom,
                    tile_chars,
                    start=cursor,
                    end=delimiter,
                    fmt="0x20_terminated",
                    decoded_bytes=get_span(rom, cursor, delimiter - 1),
                    terminator_address=address(delimiter),
                    terminator_byte=byte_hex(0x20),
                    terminated=True,
                )
            )
        cursor = delimiter + 1
    return {
        "start_address": address(start),
        "end_address": address(end),
        "format": "0x20_terminated",
        "terminator_byte": byte_hex(0x20),
        "inline_blank_tile_byte": byte_hex(0x40),
        "strings": strings,
    }


def extract_text_tables(rom: bytes, tile_chars: dict[int, str]) -> dict[str, Any]:
    length_specs = [
        (0x2193, 0x2193),
        (0x21A5, 0x21A5),
        (0x21BD, 0x21BD),
        (0x21C7, 0x21C7),
        (0x21F9, 0x21F9),
        # The length-prefixed second bonus prompt begins at $2214.
        (0x2214, 0x2214),
    ]
    length_prefixed = []
    for record_start, cited_start in length_specs:
        record = parse_length_prefixed(rom, tile_chars, record_start)
        record["cited_address"] = address(cited_start)
        length_prefixed.append(record)
    color_count = [
        parse_color_count(rom, tile_chars, start)
        for start in (0x21D1, 0x21E5)
    ]

    record_celebration = []
    cursor = 0x1D3D
    while cursor <= 0x1D89:
        item = parse_color_count(rom, tile_chars, cursor)
        record_celebration.append(item)
        cursor = int(item["end_address"][1:], 16) + 1

    fixed_fragments = []
    for fragment_index in range((0x227E - 0x222F + 1) // 8):
        start = 0x222F + fragment_index * 8
        end = start + 7
        fixed_fragments.append(
            make_text_record(
                rom,
                tile_chars,
                start=start,
                end=end,
                fmt="fixed_8tile",
                tile_codes=[byte_hex(value) for value in get_span(rom, start, end)],
            )
        )

    service_fixed_specs = [
        (0x3AF3, 17, "free_play_caption"),
        (0x3B3E, 5, "coin_caption"),
        (0x3B43, 7, "credit_caption"),
        (0x3B67, 4, "car_caption"),
        (0x3BEA, 5, "bonus_caption"),
        (0x3BEF, 7, "nothing_caption"),
        (0x3C08, 4, "rank_caption"),
        (0x3C2A, 7, "table_caption"),
        (0x3C31, 7, "upright_caption"),
    ]
    service_strings = []
    for start, count, name in service_fixed_specs:
        record = make_text_record(
            rom,
            tile_chars,
            start=start,
            end=start + count - 1,
            fmt="fixed_tile_count",
            tile_count=count,
        )
        record["name"] = name
        service_strings.append(record)

    footer_start = 0x3DFC
    footer_text_start = 0x3DFE
    footer_text_end = 0x3E0C
    footer = make_text_record(
        rom,
        tile_chars,
        start=footer_start,
        end=footer_text_end,
        fmt="code_skip_then_fixed_15tile_text",
        decoded_bytes=get_span(rom, footer_text_start, footer_text_end),
        text_start_address=address(footer_text_start),
        text_end_address=address(footer_text_end),
        text_raw_hex=raw_hex(get_span(rom, footer_text_start, footer_text_end)),
        prefix_bytes=raw_hex(get_span(rom, footer_start, footer_text_start - 1)),
        note="The first two bytes at $3DFC are a relative jump in maincpu.asm; the displayed text begins at $3DFE.",
    )

    return {
        "tile_character_mapping": {
            "source": "assets/arcade/tiles.json ascii_glyph_tile_indices, reversed from character-to-tile-index entries",
            "punctuation_mapping_source": "Observed punctuation tile bytes in maincpu.asm text tables",
            "punctuation_tile_bytes": {
                "0x21": "!",
                "0x27": "'",
                "0x28": "(",
                "0x29": ")",
                "0x2D": "-",
                "0x2E": ".",
                "0x3A": ":",
                "0x3D": "=",
            },
            "blank_tile_byte": byte_hex(0x40),
            "string_terminator_byte": byte_hex(0x20),
            "unknown_tile_encoding": "[0xNN]",
            "ascii_glyph_tile_indices": {
                char: code for code, char in sorted(tile_chars.items())
            },
        },
        "length_prefixed_strings": length_prefixed,
        "color_count_prefixed_strings": color_count,
        "fixed_8tile_fragments": fixed_fragments,
        "challenge_and_cast_streams": [
            parse_terminated_strings(rom, tile_chars, 0x227F, 0x22C7),
            parse_terminated_strings(rom, tile_chars, 0x22C8, 0x233C),
        ],
        "record_celebration_color_count_strings": {
            "start_address": address(0x1D3D),
            "end_address": address(0x1D89),
            "records": record_celebration,
        },
        "service_strings": service_strings,
        "service_footer_at_3dfc": footer,
    }


def extract_service_tables(rom: bytes) -> dict[str, Any]:
    coin_start = 0x3AAB
    coin_entries = []
    for index in range(4):
        first = rom[coin_start + index * 2]
        second = rom[coin_start + index * 2 + 1]
        coin_entries.append(
            {
                "index": index,
                "start_address": address(coin_start + index * 2),
                "bytes": [byte_hex(first), byte_hex(second)],
                "values": [first, second],
            }
        )

    difficulty_start = 0x3AB3
    difficulty_entries = []
    rank_names = {0x41: "Easy", 0x42: "Medium", 0x43: "Hard"}
    for index in range(8):
        lives, rank = rom[difficulty_start + index * 2 : difficulty_start + index * 2 + 2]
        difficulty_entries.append(
            {
                "dip_index": index,
                "start_address": address(difficulty_start + index * 2),
                "lives_display_value": lives,
                "rank_tile_byte": byte_hex(rank),
                "rank_tile": chr(rank) if 0x41 <= rank <= 0x5A else None,
                "documented_rank": rank_names.get(rank),
            }
        )

    bonus_pointer_start = 0x3AC3
    bonus_ptrs = []
    bonus_display_tables = []
    for index in range(3):
        pointer = rom[bonus_pointer_start + index * 2] | (rom[bonus_pointer_start + index * 2 + 1] << 8)
        bonus_ptrs.append(
            {
                "index": index,
                "pointer_address": address(bonus_pointer_start + index * 2),
                "pointer": word_hex(pointer),
            }
        )
        if 0 <= pointer < len(rom):
            first_values = list(rom[pointer : pointer + 4])
            second_values = list(rom[pointer + 0x0C : pointer + 0x10])
            bonus_display_tables.append(
                {
                    "index": index,
                    "base_address": address(pointer),
                    "first_bonus_values": {
                        "start_address": address(pointer),
                        "end_address": address(pointer + 3),
                        "bytes": [byte_hex(value) for value in first_values],
                    },
                    "second_bonus_values": {
                        "start_address": address(pointer + 0x0C),
                        "end_address": address(pointer + 0x0F),
                        "bytes": [byte_hex(value) for value in second_values],
                    },
                }
            )
    return {
        "coinage_display": {
            "start_address": address(coin_start),
            "end_address": address(0x3AB2),
            "entry_count": len(coin_entries),
            "entries": coin_entries,
        },
        "difficulty_lives_table": {
            "start_address": address(difficulty_start),
            "end_address": address(0x3AC2),
            "entry_count": len(difficulty_entries),
            "entries": difficulty_entries,
        },
        "bonus_display_table": {
            "pointer_table_start": address(bonus_pointer_start),
            "pointer_table_end": address(bonus_pointer_start + 5),
            "pointer_count": len(bonus_ptrs),
            "pointers": bonus_ptrs,
            "resolved_display_values": bonus_display_tables,
            "selection_note": "Service code indexes the pointer table by lives and reads one four-byte row at the pointer plus the corresponding row at +0x0C.",
        },
    }


def extract_audio(rom: bytes) -> dict[str, Any]:
    frequency_start, frequency_end = 0x2AFD, 0x2B14
    frequencies = []
    for index in range(12):
        start = frequency_start + index * 2
        value = rom[start] | (rom[start + 1] << 8)
        frequencies.append(
            {
                "index": index,
                "start_address": address(start),
                "end_address": address(start + 1),
                "hex": word_hex(value),
                "decimal": value,
            }
        )

    waveform_start, waveform_end = 0x2B3C, 0x2B53
    waveform = [
        {"address": address(offset), "value": byte_hex(rom[offset])}
        for offset in range(waveform_start, waveform_end + 1)
    ]
    phase_start, phase_end = 0x2B54, 0x2B57
    phase = [
        {"address": address(offset), "value": byte_hex(rom[offset])}
        for offset in range(phase_start, phase_end + 1)
    ]

    pointer_start, pointer_end = 0x2B58, 0x2B87
    cues = []
    for cue_id in range(24):
        pointer_offset = pointer_start + cue_id * 2
        pointer = rom[pointer_offset] | (rom[pointer_offset + 1] << 8)
        cue: dict[str, Any] = {
            "cue_id": f"0x{cue_id:02X}",
            "pointer_address": address(pointer_offset),
            "pointer": word_hex(pointer),
        }
        if pointer == 0:
            cue.update(
                {
                    "stream_start_address": None,
                    "terminator_address": None,
                    "note_count": 0,
                    "total_raw_duration_ticks": 0,
                    "events": [],
                    "raw_hex": "",
                }
            )
            cues.append(cue)
            continue

        cursor = pointer
        events = []
        terminated = False
        while cursor < len(rom):
            note = rom[cursor]
            if note == 0xFF:
                terminated = True
                terminator = cursor
                break
            if cursor + 1 >= len(rom):
                break
            duration = rom[cursor + 1]
            events.append(
                {
                    "address": address(cursor),
                    "note_octave_byte": byte_hex(note),
                    "duration_byte": byte_hex(duration),
                    "duration_ticks": duration,
                    "frequency_index": note & 0x0F,
                    "octave_shift": note >> 4,
                }
            )
            cursor += 2
        stream_end = terminator if terminated else min(cursor, len(rom) - 1)
        cue.update(
            {
                "stream_start_address": address(pointer),
                "stream_end_address": address(stream_end),
                "terminator_address": address(terminator) if terminated else None,
                "terminated_by_0xff": terminated,
                "note_count": len(events),
                "total_raw_duration_ticks": sum(event["duration_ticks"] for event in events),
                "events": events,
                "raw_hex": raw_hex(get_span(rom, pointer, stream_end)),
            }
        )
        cues.append(cue)

    return {
        "frequency_words": {
            "start_address": address(frequency_start),
            "end_address": address(frequency_end),
            "entry_count": len(frequencies),
            "little_endian_words": frequencies,
        },
        "waveform_defaults": {
            "start_address": address(waveform_start),
            "end_address": address(waveform_end),
            "entry_count": len(waveform),
            "bytes": waveform,
        },
        "gameplay_music_phase_table": {
            "start_address": address(phase_start),
            "end_address": address(phase_end),
            "entry_count": len(phase),
            "bytes": phase,
        },
        "cue_pointer_table": {
            "start_address": address(pointer_start),
            "end_address": address(pointer_end),
            "entry_count": len(cues),
            "cues": cues,
        },
        "unclassified_zero_bytes": [
            {
                "start_address": address(start),
                "end_address": address(end),
                "raw_hex": raw_hex(get_span(rom, start, end)),
                "all_zero": all(value == 0 for value in get_span(rom, start, end)),
            }
            for start, end in ((0x2B15, 0x2B16), (0x2FFC, 0x2FFF))
        ],
        "stream_format": "(note_octave_byte, duration_byte) pairs; first-byte 0xFF terminates",
    }


def main() -> int:
    for path in (ROM_PATH, ANALYSIS_PATH, ASM_PATH, TILES_PATH):
        if not path.is_file():
            raise FileNotFoundError(f"Required input is missing: {path}")
    rom = ROM_PATH.read_bytes()
    if len(rom) != EXPECTED_ROM_SIZE:
        raise ValueError(f"Expected a 16 KiB ROM, found {len(rom)} bytes")

    analysis_text = ANALYSIS_PATH.read_text(encoding="utf-8", errors="replace")
    asm_text = ASM_PATH.read_text(encoding="utf-8", errors="replace")
    tiles_data = json.loads(TILES_PATH.read_text(encoding="utf-8"))
    ascii_indices = tiles_data.get("ascii_glyph_tile_indices")
    if not isinstance(ascii_indices, dict) or not ascii_indices:
        raise ValueError("tiles.json has no ascii_glyph_tile_indices mapping")
    tile_chars = {int(tile_code): char for char, tile_code in ascii_indices.items()}

    asm_anchor = 0x219A
    anchor_rom_byte = rom[asm_anchor]
    anchor_asm_byte = asm_byte_at(asm_text, asm_anchor)
    anchor_character = tile_chars.get(anchor_rom_byte)
    mapping_verified = (
        anchor_asm_byte == anchor_rom_byte
        and anchor_character == "T"
        and ascii_indices.get("T") == anchor_rom_byte
    )
    if not mapping_verified:
        raise ValueError("Tile mapping anchor at $219A does not agree across ROM, maincpu.asm, and tiles.json")

    checksums = extract_checksums(rom, analysis_text)
    maze_list = [build_maze(rom, page << 8) for page in range(0x30, 0x35)]
    maze_by_page = {int(item["page_base"][1:], 16) >> 8: item for item in maze_list}
    rounds, speed_records = extract_rounds_and_speeds(rom)
    audio = extract_audio(rom)
    output: dict[str, Any] = {
        "schema": "new-rally-x-rom-tables-v1",
        "source": {
            "rom_file": "build/nrallyx-re/rom-linear.bin",
            "rom_size_bytes": len(rom),
            "analysis_file": "build/nrallyx-re/z80-analysis.md",
            "maincpu_asm_file": "build/nrallyx-re/maincpu.asm",
            "tile_mapping_file": "assets/arcade/tiles.json",
            "tile_mapping_verification": {
                "maincpu_asm_anchor_address": address(asm_anchor),
                "rom_byte": byte_hex(anchor_rom_byte),
                "maincpu_asm_byte": byte_hex(anchor_asm_byte) if anchor_asm_byte is not None else None,
                "tiles_json_character": "T",
                "tiles_json_tile_index": ascii_indices["T"],
                "verified": mapping_verified,
            },
        },
        "rom_checksums": checksums,
        "mazes": maze_list,
        "rocks": extract_rocks(rom, maze_by_page),
        "unresolved_coordinate_blocks": extract_unresolved_coordinates(rom, maze_by_page),
        "exclusion_anchors": {
            "start_address": address(0x1417),
            "end_address": address(0x141A),
            "pairs": coordinate_pairs(rom, 0x1417, 2),
        },
        "round_setup_records": rounds,
        "speed_records": speed_records,
        "bonus_life_thresholds": extract_bonus(rom, tile_chars),
        "lookup_tables": extract_lookup_tables(rom),
        "text_tables": extract_text_tables(rom, tile_chars),
        "service_dip_tables": extract_service_tables(rom),
        "easter_egg_sequence": {
            "start_address": address(0x3E0D),
            "end_address": address(0x3E1C),
            "format": "16-byte service input sequence",
            "raw_hex": raw_hex(get_span(rom, 0x3E0D, 0x3E1C)),
            "values_decimal": list(get_span(rom, 0x3E0D, 0x3E1C)),
            "values_hex": [byte_hex(value) for value in get_span(rom, 0x3E0D, 0x3E1C)],
        },
        "audio_tables": audio,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(output, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )

    parsed = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    if parsed["schema"] != output["schema"]:
        raise ValueError("Generated JSON did not round-trip with the expected schema")

    checksum_match_count = sum(block["matches"] for block in checksums["blocks"])
    rock_count = sum(table["candidate_count"] for table in output["rocks"]["candidate_tables"])
    unresolved_count = sum(block["pair_count"] for block in output["unresolved_coordinate_blocks"])
    live_cues = sum(cue["stream_start_address"] is not None for cue in audio["cue_pointer_table"]["cues"])
    text_record_count = (
        len(output["text_tables"]["length_prefixed_strings"])
        + len(output["text_tables"]["color_count_prefixed_strings"])
        + len(output["text_tables"]["fixed_8tile_fragments"])
        + sum(len(table["strings"]) for table in output["text_tables"]["challenge_and_cast_streams"])
        + len(output["text_tables"]["record_celebration_color_count_strings"]["records"])
        + len(output["text_tables"]["service_strings"])
        + 1
    )
    sample_prompt = output["text_tables"]["length_prefixed_strings"][0]["decoded_ascii"].strip()
    sample_maze = maze_list[0]["rows"][0]
    lookup = output["lookup_tables"]
    lookup_entries = (
        lookup["wall_feature_masks"]["entry_count"]
        + lookup["wall_tiles"]["entry_count"]
        + lookup["neighborhood_masks"]["entry_count"]
        + lookup["directional_sprite_poses"]["entry_count"]
        + lookup["object_road_3x3_tile_recipes"]["recipe_count"]
        * lookup["object_road_3x3_tile_recipes"]["entries_per_recipe"]
    )
    print(
        "ROM tables extracted: "
        f"checksums={checksum_match_count}/4, maps={len(maze_list)}, "
        f"open_road_cells={[maze['open_road_cells'] for maze in maze_list]}, "
        f"rock_candidates={rock_count}, unresolved_coordinates={unresolved_count}, "
        f"rounds={len(rounds)}, speeds={len(speed_records)}, "
        f"bonus_rows={len(output['bonus_life_thresholds']['score_rows'])}, "
        f"lookup_tables=5/{lookup_entries}_entries, text_records={text_record_count}, "
        f"audio_cues={live_cues}/24"
    )
    print(f"Sample decoded string: {sample_prompt}")
    print(f"Sample maze $3000 row 0: {sample_maze}")
    print(f"JSON parsed successfully: {OUTPUT_PATH}")

    if not checksums["all_checksums_match"] or not checksums["sha256_matches_analysis"]:
        print("ROM checksum or SHA-256 verification failed", file=sys.stderr)
        return 1
    if any(not cue.get("terminated_by_0xff", True) for cue in audio["cue_pointer_table"]["cues"]):
        print("At least one non-null audio cue stream has no 0xFF terminator", file=sys.stderr)
        return 1
    if any(not slot["valid_speed_record"] for item in rounds for slot in item["speed_table_offsets"]):
        print("At least one round record has an invalid speed-table byte offset", file=sys.stderr)
        return 1
    if any(not block["all_open_road"] for block in output["unresolved_coordinate_blocks"]):
        print("At least one unresolved coordinate does not resolve to road", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
