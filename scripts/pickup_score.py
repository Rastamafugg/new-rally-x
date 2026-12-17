"""Generate fixed-layout score variants for the editable Tiled HUD."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable, Tuple

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from compile_scroll_demo import HUD_MAP, PALETTE, TILES, gime_rgb


Entry = Tuple[int, int, int]


def _score_template() -> tuple[int, int, int, list[int]]:
    """Read the score field's origin, color, and width from the Tiled map."""
    root = ET.parse(HUD_MAP).getroot()
    arcade = next(
        tileset for tileset in root.findall("tileset")
        if tileset.get("source") == "arcade.tsx"
    )
    first_gid = int(arcade.get("firstgid"))
    layer = next(layer for layer in root.findall("layer") if layer.get("name") == "Score")
    width = int(layer.get("width"))
    cells = [int(value) for value in layer.find("data").text.strip().split(",")]
    if len(cells) != width * int(layer.get("height")):
        raise ValueError("Tiled Score layer must contain its full CSV grid")

    source_digits = []
    for index, gid in enumerate(cells):
        if not gid:
            continue
        tile_id = gid - first_gid
        if tile_id not in range(ord("0"), ord("9") + 1):
            raise ValueError("Tiled Score layer must contain digit tiles only")
        source_digits.append((index % width, index // width, tile_id))
    if not source_digits:
        raise ValueError("Tiled Score layer must contain at least one digit tile")

    source_digits.sort()
    columns = [column for column, _, _ in source_digits]
    rows = {row for _, row, _ in source_digits}
    if len(rows) != 1 or columns != list(range(columns[0], columns[0] + len(columns))):
        raise ValueError("Tiled Score digits must be contiguous on one row")

    x = float(layer.get("offsetx", 0)) + columns[0] * 8
    y = float(layer.get("offsety", 0)) + source_digits[0][1] * 8
    if x % 2 or not x.is_integer() or not y.is_integer():
        raise ValueError("Tiled Score origin must use an even integer X and integer Y")

    tint = layer.get("tintcolor", "#ffffff").lower()
    colors = {"#%02x%02x%02x" % gime_rgb(value): index
              for index, value in enumerate(PALETTE) if index}
    if tint not in colors:
        raise ValueError(f"Tiled Score tint is not in the HUD palette: {tint}")

    return int(x), int(y), colors[tint], [tile_id for _, _, tile_id in source_digits]


def _render_digits(digits: str, x: int, y: int, color: int) -> dict[tuple[int, int], int]:
    """Render digit tiles into (row, byte-column) packed-pixel entries."""
    rendered: dict[tuple[int, int], int] = {}
    for digit_index, digit in enumerate(digits):
        pixels = TILES[ord(digit)]["pixels"]
        left = x + digit_index * 8
        for row, pixel_row in enumerate(pixels):
            for pair in range(4):
                high = color if pixel_row[pair * 2] else 0
                low = color if pixel_row[pair * 2 + 1] else 0
                value = high << 4 | low
                if value:
                    rendered[(y + row, left // 2 + pair)] = value
    return rendered


def score_entries(entries: Iterable[Entry], collected: bool) -> list[Entry]:
    """Return the HUD entries with a fixed-width score of 000 or 100.

    ``entries`` is the sparse list returned by ``compile_scroll_demo.load_hud``.
    ``collected`` selects the 100-point state. Both returned lists have the
    same sorted coordinates so separate compiled pages use the same save layout.
    """
    if not isinstance(collected, bool):
        raise TypeError("collected must be a bool")

    source = list(entries)
    original = {(row, column): value for row, column, value in source}
    if len(original) != len(source):
        raise ValueError("entries must not contain duplicate coordinates")

    x, y, color, source_digits = _score_template()
    digit_count = max(3, len(source_digits))
    if x < 0 or y < 0 or x + digit_count * 8 > 96 or y + 8 > 224:
        raise ValueError("Tiled Score field must fit inside the 96 x 224 HUD panel")
    start_column = x // 2
    first_row = y
    last_row = y + 8
    last_column = start_column + digit_count * 4

    # The generated score field owns its full byte rectangle, including the
    # third digit that extends the two-digit editable template to 100.
    result = {
        (row, column): value
        for (row, column), value in original.items()
        if not (first_row <= row < last_row and start_column <= column < last_column)
    }

    zero = _render_digits("0" * digit_count, x, y, color)
    hundred = _render_digits("100".zfill(digit_count), x, y, color)
    selected = hundred if collected else zero
    for key in zero.keys() | hundred.keys():
        # Retain zero-valued slots when a glyph does not touch that byte.
        result[key] = selected.get(key, 0)

    return [(row, column, value) for (row, column), value in sorted(result.items())]
