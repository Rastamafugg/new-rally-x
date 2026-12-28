#!/usr/bin/env python3
"""Generate the Phase 3 and 4 dynamic HUD overlays."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from compile_scroll_demo import HUD_MAP, HUD_X, OUT, PALETTE, TILES, PHASE4, PHASE4_DISK, gime_rgb, hud_parts


SAVE_META = 0xBA00
SAVE_PIXELS = 0xBA10
SAVE_LIMIT = 0xC000
SCORE_ADDR = 0x0300
LIVES_ADDR = 0x0306
ROUND_ADDR = 0x0307
STATE_ADDR = 0x030B
STATE_TEXT = {
    0: "READY",
    2: "CRASH",
    3: "BONUS",
    4: "GAME OVER",
    5: "ROUND 2",
}
if PHASE4:
    STATE_TEXT.update({0:"@P READY",5:"ROUND ??",6:"@P CHALLENGE"})
    # The arcade BANG tile pattern is the crash message. A second banner
    # at screen centre obscures its exact 24x24 pixels.
    del STATE_TEXT[2]
PLAYFIELD_WIDTH = 224
MESSAGE_Y = 104
MAX_SPARES = 4  # Three starting lives plus two awards, less the active car.


def _tiled_anchors() -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], int]:
    root = ET.parse(HUD_MAP).getroot()
    if (root.get("orientation") != "orthogonal"
            or [int(root.get(k)) for k in ("tilewidth", "tileheight")] != [8, 8]):
        raise ValueError("Round text requires the 8 x 8 pixel Tiled HUD map")

    arcade = next(sheet for sheet in root.findall("tileset")
                  if sheet.get("source") == "arcade.tsx")
    first_gid = int(arcade.get("firstgid"))

    def layer_anchor(name: str) -> tuple[int, int, int, str]:
        layer = next(layer for layer in root.findall("layer") if layer.get("name") == name)
        width = int(layer.get("width"))
        height = int(layer.get("height"))
        cells = [int(value) for value in layer.find("data").text.strip().split(",")]
        if len(cells) != width * height:
            raise ValueError(f"Tiled {name} layer must contain its full CSV grid")
        occupied = [(i, gid) for i, gid in enumerate(cells) if gid]
        if not occupied:
            raise ValueError(f"Tiled {name} layer has no anchor tile")
        index, gid = occupied[0]
        tile_id = gid - first_gid
        if tile_id not in range(ord("0"), ord("9") + 1):
            raise ValueError(f"Tiled {name} anchor must be a digit tile")
        x = float(layer.get("offsetx", 0)) + index % width * 8
        y = float(layer.get("offsety", 0)) + index // width * 8
        if not x.is_integer() or not y.is_integer() or int(x) % 2:
            raise ValueError(f"Tiled {name} anchor must use integer pixels and even X")
        tint = layer.get("tintcolor", "#ffffff").lower()
        return int(x), int(y), tile_id, tint

    score_x, score_y, _, score_tint = layer_anchor("Score")
    round_x, round_y, _, round_tint = layer_anchor("Round value")
    if score_tint != round_tint:
        raise ValueError("Tiled Score and Round value must use the same text tint")

    lives = next(group for group in root.findall("objectgroup") if group.get("name") == "Lives")
    objects = lives.findall("object")
    if not objects:
        raise ValueError("Tiled Lives group must contain its icon positions")
    life_x = min(float(obj.get("x", 0)) for obj in objects)
    life_y = min(float(obj.get("y", 0)) for obj in objects)
    life_w = max(float(obj.get("width", 0)) for obj in objects)
    life_h = max(float(obj.get("height", 0)) for obj in objects)
    if (not life_x.is_integer() or not life_y.is_integer() or not life_w.is_integer()
            or not life_h.is_integer() or int(life_x) % 2 or life_w < 8 or life_h < 8):
        raise ValueError("Tiled Lives objects must provide an integer-pixel text anchor")

    colors = {"#%02x%02x%02x" % gime_rgb(value): index
              for index, value in enumerate(PALETTE) if index}
    if score_tint not in colors:
        raise ValueError(f"Tiled text tint is not in the HUD palette: {score_tint}")
    color = colors[score_tint]
    if PHASE4:
        first = next(int(t.get("firstgid")) for t in root.findall("tileset")
                     if t.get("source") == "hud-parts.tsx")
        for i, obj in enumerate(sorted(objects, key=lambda o: float(o.get("x")))):
            if (int(obj.get("gid")) != first or float(obj.get("rotation", 0))
                    or [float(obj.get(k)) for k in ("x", "y", "width", "height")]
                    != [life_x + 16*i, life_y, 16, 16]):
                raise ValueError("Lives must be a row of adjacent native spare car tiles")
        life_x += float(lives.get("offsetx", 0))
        life_y += float(lives.get("offsety", 0))
        if life_x % 2 or life_y % 1 or not (0 <= life_x <= 96-16*MAX_SPARES and 0 <= life_y <= 208):
            raise ValueError("Reserve cars must fit inside the HUD at even X")
        lives_y = int(life_y)
    else:
        lives_y = int(life_y) + max(0, (int(life_h) - 8) // 2)
    return (score_x, score_y, color), (int(life_x), lives_y, color), (round_x, round_y, color), color


def _glyph_bytes(char: str, color: int) -> list[list[tuple[int, int, int, int]]]:
    """Return eight rows of two word cells: mask/ink for each packed byte pair."""
    return _mask_rows(TILES[ord(char)]["pixels"], color)


def _mask_rows(pixels, color):
    rows = []
    for row in pixels:
        words = []
        for word_x in range(0, len(row), 4):
            mask = []
            ink = []
            for byte_x in (word_x, word_x + 2):
                transparent = 0
                foreground = 0
                for pixel_x in (byte_x, byte_x + 1):
                    high = pixel_x % 2 == 0
                    if row[pixel_x]:
                        foreground |= color << (4 if high else 0)
                    else:
                        transparent |= 0xF0 if high else 0x0F
                mask.append(transparent)
                ink.append(foreground)
            words.append((mask[0], ink[0], mask[1], ink[1]))
        rows.append(words)
    return rows


def _glyph_code(char: str, color: int, restoring: bool) -> list[str]:
    prefix = "rt_erase_" if restoring else "rt_draw_"
    return _blit_code(prefix + f"{ord(char):02X}", _glyph_bytes(char, color), color, restoring)


def _blit_code(label, rows, color, restoring):
    active_pairs = sum(mask_a != 0xFF or mask_b != 0xFF
                       for row in rows for mask_a, _, mask_b, _ in row)
    long_offsets = active_pairs <= 12 or len(rows) > 8
    code = [label]
    for row_index, words in enumerate(rows):
        for word_index, (mask_a, ink_a, mask_b, ink_b) in enumerate(words):
            offset = word_index * 2
            if long_offsets:
                offset += row_index * 256
            active_a = mask_a != 0xFF
            active_b = mask_b != 0xFF
            if not active_a and not active_b:
                continue
            if restoring:
                if active_a and active_b:
                    code += ["        ldd ,y++", f"        std {offset},x"]
                elif active_a:
                    code += ["        lda ,y+", f"        sta {offset},x"]
                else:
                    code += ["        lda ,y+", f"        sta {offset + 1},x"]
                continue

            if active_a and active_b:
                code += [f"        ldd {offset},x", "        std ,y++"]
                for reg, mask, ink in (("a", mask_a, ink_a), ("b", mask_b, ink_b)):
                    if color == 15 and not PHASE4:
                        if ink:
                            code.append(f"        or{reg} #${ink:02x}")
                    elif mask == 0:
                        code.append(f"        ld{reg} #${ink:02x}")
                    else:
                        code.append(f"        and{reg} #${mask:02x}")
                        if ink:
                            code.append(f"        or{reg} #${ink:02x}")
                code.append(f"        std {offset},x")
            elif active_a:
                code += [f"        lda {offset},x", "        sta ,y+"]
                if color == 15 and not PHASE4:
                    code.append(f"        ora #${ink_a:02x}")
                elif mask_a == 0:
                    code.append(f"        lda #${ink_a:02x}")
                else:
                    code.append(f"        anda #${mask_a:02x}")
                    if ink_a:
                        code.append(f"        ora #${ink_a:02x}")
                code.append(f"        sta {offset},x")
            else:
                code += [f"        lda {offset + 1},x", "        sta ,y+"]
                if color == 15 and not PHASE4:
                    code.append(f"        ora #${ink_b:02x}")
                elif mask_b == 0:
                    code.append(f"        lda #${ink_b:02x}")
                else:
                    code.append(f"        anda #${mask_b:02x}")
                    if ink_b:
                        code.append(f"        ora #${ink_b:02x}")
                code.append(f"        sta {offset + 1},x")
        if not long_offsets and row_index != len(rows) - 1:
            code.append("        leax 256,x")
    if not long_offsets:
        code.append(f"        leax {-256*(len(rows)-1)},x")
    code.append("        rts")
    return code


def _map_at(x: int, y: int, *, hud: bool = True) -> list[str]:
    byte_x = (HUD_X + x // 2) if hud else (x // 2)
    return ["        lda base_y", f"        adda #{y}", "        ldb base_x",
            f"        addb #{byte_x}", "        jsr >map_row"]


def _digit_call(source: str, metadata: int, table: str, tag: str) -> list[str]:
    good = f"{tag}_valid"
    return [f"        lda {source}", f"        sta ${metadata:04x}", "        cmpa #10",
            f"        blo {good}", "        clra", good, "        tfr a,b", "        lslb",
            f"        ldu #{table}", "        jsr [b,u]", "        leax 4,x"]


def _render_field(x: int, y: int, source_addrs: list[tuple[str, int]], restoring: bool,
                  tag: str) -> list[str]:
    table = "rt_erase_table" if restoring else "rt_draw_table"
    code = _map_at(x, y)
    if PHASE4 and tag in ("score", "erase_score"):
        # Both passes walk the owner's snapshot, including the leading zero run.
        if not restoring:
            for i in range(0, 6, 2):
                code += [f"        ldd ${SCORE_ADDR+i:04x}", f"        std ${SAVE_META+1+i:04x}"]
        return code + [
            "        ldu #$ba01", f"{tag}_skip", "        cmpu #$ba06", f"        beq {tag}_digit",
            "        tst ,u", f"        bne {tag}_digit", "        leau 1,u", "        leax 4,x",
            f"        bra {tag}_skip", f"{tag}_digit", "        ldb ,u+", "        cmpb #10",
            f"        blo {tag}_valid", "        clrb", f"{tag}_valid", "        lslb",
            "        pshs u", f"        ldu #{table}", "        jsr [b,u]", "        puls u",
            "        leax 4,x", "        cmpu #$ba07", f"        blo {tag}_digit",
        ]
    for index, (source, metadata) in enumerate(source_addrs):
        if restoring:
            source = f"${metadata:04x}"
        code.extend(_digit_call(source, metadata, table, f"{tag}_{index}"))
    return code


def _render_round(x: int, y: int, restoring: bool) -> list[str]:
    table = "rt_erase_table" if restoring else "rt_draw_table"
    code = _map_at(x, y) + [f"        ldu #{table}"]
    # Phase 4 rounds are already split into two decimal digits before draw.
    for digit in ("$ba08", "$ba09"):
        code += [f"        ldb {digit}", "        lslb", "        jsr [b,u]", "        leax 4,x"]
    return code


def _render_spares(x: int, y: int, restoring: bool) -> list[str]:
    tag = "rt_erase_car" if restoring else "rt_draw_car"
    code = []
    if not restoring:
        code += [f"        lda ${LIVES_ADDR:04x}", "        beq rt_car_count", "        deca",
                 f"        cmpa #{MAX_SPARES}", "        bls rt_car_count",
                 f"        lda #{MAX_SPARES}", "rt_car_count", "        sta $ba07"]
    # U counts down independently of the blitter's D, X and Y registers.
    return code + _map_at(x, y) + [
        "        clra", "        ldb $ba07", f"        beq {tag}_done", "        tfr d,u",
        f"{tag}_loop", f"        jsr {tag}", "        leax 8,x", "        leau -1,u",
        "        cmpu #0", f"        bne {tag}_loop", f"{tag}_done",
    ]


def _render_message(state: int, message: str, color: int, restoring: bool) -> list[str]:
    width = len(message) * 8
    x = (PLAYFIELD_WIDTH - width) // 2
    code = _map_at(x, MESSAGE_Y, hud=False)
    digit = 8
    for char in message:
        if PHASE4 and char in "?@":
            source = "$ba0b" if char == "@" else f"$ba{digit:02x}"
            table = "rt_erase_table" if restoring else "rt_draw_table"
            code += [f"        lda {source}", "        tfr a,b", "        lslb", f"        ldu #{table}", "        jsr [b,u]", "        leax 4,x"]
            if char == "?": digit += 1
            continue
        if char == " ":
            code.append("        leax 4,x")
            continue
        routine = f"rt_{'erase' if restoring else 'draw'}_{ord(char):02X}"
        code += [f"        jsr {routine}", "        leax 4,x"]
    return code


def _state_dispatch(restoring: bool) -> list[str]:
    code = ["        lda $ba00"] if restoring else ["        lda $030b", "        sta $ba00"]
    if PHASE4 and not restoring:
        code = ["        lda $038b", "        inca", "        sta $ba0b", "        lda $030b", "        tsta", "        bne rt_message_kind", "        tst $038a", "        beq rt_message_kind", "        lda #6", "rt_message_kind", "        sta $ba00"]
    labels = {state: f"rt_{'erase' if restoring else 'draw'}_state_{state}" for state in STATE_TEXT}
    for state, label in labels.items():
        code += [f"        cmpa #{state}", f"        lbeq {label}"]
    code += [f"        lbra rt_{'erase' if restoring else 'draw'}_done"]
    for state, message in STATE_TEXT.items():
        code += [labels[state]]
        code.extend(_render_message(state, message, 0, restoring))
        code += [f"        lbra rt_{'erase' if restoring else 'draw'}_done"]
    return code


def _estimate_save_bytes(color: int) -> int:
    if PHASE4:
        # Bound each glyph by its full 8x8 rectangle, including variable digits.
        longest = max(len(text.replace(" ", "")) for text in STATE_TEXT.values())
        return (6 + 2 + longest) * 32 + MAX_SPARES * 16 * 8
    longest_state = max(STATE_TEXT.values(), key=lambda text: len(text))
    glyphs = ["8"] * 8 + list(longest_state.replace(" ", ""))
    glyphs.extend("8" for _ in range(2))
    return sum(sum(mask != 0xFF for row in _glyph_bytes(char, color)
                   for word in row for mask in (word[0], word[2])) for char in glyphs)


def generate_text(out: str | Path, light: bool = False) -> Path:
    """Write the standalone overlay assembly for the selected phase."""
    (score_x, score_y, color), (life_x, life_y, _), (round_x, round_y, _), _ = _tiled_anchors()
    used_chars = set("0123456789" + "".join(STATE_TEXT.values())) - {" ", "?", "@"}
    for char in used_chars:
        if ord(char) >= len(TILES) or len(TILES[ord(char)]["pixels"]) != 8:
            raise ValueError(f"Missing 8 x 8 TILES glyph for {char!r}")

    code = [
        "        pragma nodollarlocal,6809",
        "        setdp $00",
        "base_x  equ $12",
        "base_y  equ $13",
        "        org $c000",
        "        jmp >rt_draw",
        "        jmp >rt_erase",
        "",
        "rt_draw",
        "        pshs d,x,y,u",
        f"        ldy #${SAVE_PIXELS:04x}",
    ]

    score_sources = [(f"${SCORE_ADDR + i:04x}", SAVE_META + 1 + i) for i in range(6)]
    code.extend(_render_field(score_x, score_y, score_sources, False, "score"))

    if PHASE4:
        code.extend(_render_spares(life_x, life_y, False))
        code += [f"        lda ${ROUND_ADDR:04x}", "        clrb", "rt_round_tens",
                 "        cmpa #10", "        blo rt_round_split", "        suba #10",
                 "        incb", "        cmpb #10", "        blo rt_round_tens",
                 "        clrb", "        bra rt_round_tens", "rt_round_split",
                 "        sta $ba09", "        stb $ba08"]
        code.extend(_render_round(round_x, round_y, False))
    else:
        code += [
            "        lda $0306",
            "        beq rt_spares_zero",
            "        deca",
            "        bra rt_spares_ready",
            "rt_spares_zero",
            "        clra",
            "rt_spares_ready",
            "        cmpa #10",
            "        blo rt_spares_valid",
            "        clra",
            "rt_spares_valid",
            f"        sta ${SAVE_META + 7:04x}",
        ]
        code.extend(_map_at(life_x, life_y))
        code += [f"        lda ${SAVE_META + 7:04x}", "        tfr a,b", "        lslb",
                 "        ldu #rt_draw_table", "        jsr [b,u]", "        leax 4,x"]

        code += [
            "        lda $0307",
            "        cmpa #10",
            "        blo rt_round_valid",
            "        clra",
            "rt_round_valid",
            f"        sta ${SAVE_META + 8:04x}",
        ]
        code.extend(_map_at(round_x, round_y))
        code += [f"        lda ${SAVE_META + 8:04x}", "        tfr a,b", "        lslb",
                 "        ldu #rt_draw_table", "        jsr [b,u]", "        leax 4,x"]
    code.extend(_state_dispatch(False))
    code += ["rt_draw_done", "        puls d,x,y,u,pc", "", "rt_erase", "        pshs d,x,y,u",
             f"        ldy #${SAVE_PIXELS:04x}"]

    code.extend(_render_field(score_x, score_y,
                              [(f"${SAVE_META + 1 + i:04x}", SAVE_META + 1 + i)
                               for i in range(6)], True, "erase_score"))
    if PHASE4:
        code.extend(_render_spares(life_x, life_y, True))
        code.extend(_render_round(round_x, round_y, True))
    else:
        code.extend(_render_field(life_x, life_y,
                                  [(f"${SAVE_META + 7:04x}", SAVE_META + 7)], True, "erase_lives"))
        code.extend(_render_field(round_x, round_y,
                                  [(f"${SAVE_META + 8:04x}", SAVE_META + 8)], True, "erase_round"))
    code.extend(_state_dispatch(True))
    code += ["rt_erase_done", "        puls d,x,y,u,pc", "", "rt_draw_table"]

    # Messages call letters directly. Only digits need indirect dispatch.
    table_size = 10 if PHASE4 else ord("Z") - ord("0") + 1
    for tile_offset in range(table_size):
        char_code = ord("0") + tile_offset
        char = chr(char_code)
        if char in used_chars:
            code.append(f"        fdb rt_draw_{char_code:02X}")
        else:
            code.append("        fdb rt_noop")
    code.append("rt_erase_table")
    for tile_offset in range(table_size):
        char_code = ord("0") + tile_offset
        char = chr(char_code)
        if char in used_chars:
            code.append(f"        fdb rt_erase_{char_code:02X}")
        else:
            code.append("        fdb rt_noop")

    for char in sorted(used_chars):
        glyph = _glyph_code(char, 6 if light else color, False)
        code.extend([""] + glyph)
        code.extend([""] + _glyph_code(char, color, True))
    if PHASE4:
        # Tile zero in hud-parts.tsx is the monochrome reserve car.
        sheet = hud_parts()
        car = [[sheet.getpixel((x, y))[3] for x in range(16)] for y in range(16)]
        ink = 12 if light else 3
        rows = _mask_rows(car, ink)
        code.extend(_blit_code("rt_draw_car", rows, ink, False))
        code.extend(_blit_code("rt_erase_car", rows, ink, True))
    code += ["", "rt_noop", "        rts"]

    target = Path(out) / ("round_text_light.asm" if light else "round_text.asm")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(code) + "\n", encoding="utf-8")

    save_bytes = _estimate_save_bytes(color)
    if SAVE_PIXELS + save_bytes > SAVE_LIMIT:
        raise ValueError(f"Text save-under needs {save_bytes} bytes, overflows $bfff")
    if PHASE4_DISK and not light:
        (Path(out) / "disk_text_save.inc").write_text(f"DISK_TEXT_SAVE_END equ ${SAVE_PIXELS+save_bytes:04x}\n")
    if PHASE4 and not light:
        generate_text(out, True)
    return target


if __name__ == "__main__":
    result = generate_text(OUT)
    print(f"Generated {result}")
