#!/usr/bin/env python3
"""Generate the 256x192x16 CoCo 3 / GMC cold-boot loading screen assets."""

from __future__ import annotations

from pathlib import Path

from compile_scroll_demo import OUT, PALETTE, ROOT, TILES, gime_rgb, pack_page, packed, vehicle

WIDTH = 256
HEIGHT = 192
STRIDE = WIDTH // 2  # 128 bytes/scanline at 4bpp
PAGE_BYTES = 8192

BAR_SLOTS = 16
BAR_X = 64           # centered: (256 - 16 * 8) / 2 = 64
BAR_Y = 108          # inside page 1 (scanlines 64..127)
BAR_PAGE_OFFSET = (BAR_Y - 64) * STRIDE + BAR_X // 2

SLASH_GLYPH = (
    (0, 0, 0, 0, 0, 0, 1, 0),
    (0, 0, 0, 0, 0, 1, 1, 0),
    (0, 0, 0, 0, 1, 1, 0, 0),
    (0, 0, 0, 1, 1, 0, 0, 0),
    (0, 0, 1, 1, 0, 0, 0, 0),
    (0, 1, 1, 0, 0, 0, 0, 0),
    (0, 1, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0),
)

# 8x8 empty and filled progress slots (authentic Rally-X palette indices:
# 0=black, 1=grey, 2=red, 3=yellow, 13=med blue, 15=white).
EMPTY_SLOT = (
    ( 0,  0,  0,  0,  0,  0,  0,  0),
    ( 0, 13, 13, 13, 13, 13, 13,  0),
    ( 0, 13,  0,  0,  0,  0, 13,  0),
    ( 0, 13,  0,  0,  0,  0, 13,  0),
    ( 0, 13,  0,  0,  0,  0, 13,  0),
    ( 0, 13,  0,  0,  0,  0, 13,  0),
    ( 0, 13, 13, 13, 13, 13, 13,  0),
    ( 0,  0,  0,  0,  0,  0,  0,  0),
)

FILLED_SLOT = (
    ( 0,  0,  0,  0,  0,  0,  0,  0),
    ( 0,  3,  3,  3,  3,  3,  3,  0),
    ( 0,  3,  2,  2,  2,  3,  3,  0),
    ( 0,  3,  2, 15,  2,  3,  3,  0),
    ( 0,  3,  2,  2,  2,  3,  3,  0),
    ( 0,  3,  3,  3,  3,  3,  3,  0),
    ( 0,  4,  4,  4,  4,  4,  4,  0),
    ( 0,  0,  0,  0,  0,  0,  0,  0),
)


def _glyph_pixels(ch: str) -> list[list[int]]:
    if ch == "/":
        return [list(r) for r in SLASH_GLYPH]
    return TILES[ord(ch)]["pixels"]


def _draw_text(canvas: list[list[int]], y: int, text: str, color: int, x: int | None = None) -> None:
    if x is None:
        x = (WIDTH - len(text) * 8) // 2
    for idx, ch in enumerate(text):
        if ch == " ":
            continue
        glyph = _glyph_pixels(ch)
        gx = x + idx * 8
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit:
                    canvas[y + row_i][gx + col_i] = color


def _draw_sprite(canvas: list[list[int]], x: int, y: int, pixels: list[list[int | None]]) -> None:
    for row_i, row in enumerate(pixels):
        for col_i, pen in enumerate(row):
            if pen is not None:
                canvas[y + row_i][x + col_i] = pen


def _draw_tile(canvas: list[list[int]], x: int, y: int, tile: tuple[tuple[int, ...], ...]) -> None:
    for row_i, row in enumerate(tile):
        for col_i, pen in enumerate(row):
            canvas[y + row_i][x + col_i] = pen


def loading_pixels(filled_slots: int = 0) -> list[list[int]]:
    canvas = [[0] * WIDTH for _ in range(HEIGHT)]

    # Top and bottom accent rules
    for x in range(24, WIDTH - 24):
        canvas[20][x] = 2   # red
        canvas[21][x] = 3   # yellow
        canvas[170][x] = 3  # yellow
        canvas[171][x] = 2  # red

    # Horizontal road strip with grey curbs so black car tires/outlines stand out
    for x in range(24, WIDTH - 24):
        canvas[67][x] = 1   # grey top curb
        canvas[92][x] = 1   # grey bottom curb
    for y in range(68, 92):
        for x in range(24, WIDTH - 24):
            canvas[y][x] = 8  # gameplay road color

    # Authentic Rally-X 8x8 font text
    _draw_text(canvas, 32, "NEW RALLY-X", color=3)   # yellow
    _draw_text(canvas, 50, "COCO 3 / GMC", color=6)  # cyan
    _draw_text(canvas, 76, "LOADING...", color=0)    # black on road strip
    _draw_text(canvas, 136, "PLEASE WAIT", color=14) # pale yellow

    # Authentic 16x16 player (blue) and rival (red) cars flanking LOADING...
    _draw_sprite(canvas, 44, 72, vehicle(1, 0))   # blue player car facing right
    _draw_sprite(canvas, 196, 72, vehicle(2, 2))  # red rival car facing left

    # 16 empty progress slots at y=108 (entirely within physical page 1)
    for slot in range(BAR_SLOTS):
        pattern = FILLED_SLOT if slot < filled_slots else EMPTY_SLOT
        _draw_tile(canvas, BAR_X + slot * 8, BAR_Y, pattern)
    return canvas


def build_loading_screen(out_dir: Path = OUT) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    canvas = loading_pixels()
    raw = b"".join(packed(row) for row in canvas)
    assert len(raw) == 3 * PAGE_BYTES

    total_rle = 0
    for page_idx in range(3):
        chunk = raw[page_idx * PAGE_BYTES:(page_idx + 1) * PAGE_BYTES]
        rle = pack_page(chunk)
        (out_dir / f"loading_{page_idx}.bin").write_bytes(rle)
        total_rle += len(rle)

    glyph_bytes = b"".join(packed(row) for row in FILLED_SLOT)
    assert len(glyph_bytes) == 32
    (out_dir / "loading_glyph.bin").write_bytes(glyph_bytes)
    (out_dir / "loading.inc").write_text(
        f"LOADING_BAR_OFFSET equ ${BAR_PAGE_OFFSET:04x}\n"
        f"LOADING_SLOTS equ {BAR_SLOTS}\n",
        encoding="ascii",
    )
    return {"raw_bytes": len(raw), "rle_bytes": total_rle}


def save_preview(out_dir: Path = OUT) -> Path:
    from PIL import Image

    canvas = loading_pixels(filled_slots=8)
    rgb_pal = [gime_rgb(v) for v in PALETTE]
    img = Image.new("RGB", (WIDTH, HEIGHT))
    img.putdata([rgb_pal[p] for row in canvas for p in row])
    path = out_dir / "loading_preview.png"
    img.save(path)
    return path


if __name__ == "__main__":
    info = build_loading_screen()
    preview = save_preview()
    print(f"Loading screen: {info['raw_bytes']} -> {info['rle_bytes']} RLE bytes, preview: {preview.relative_to(ROOT)}")
