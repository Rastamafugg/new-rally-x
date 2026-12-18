#!/usr/bin/env python3
"""Compile decoded arcade graphics and a collision-checked Maze 0 road loop."""
import json
import os
from functools import lru_cache
from hud_parts import generate, PARTS
import xml.etree.ElementTree as ET
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
FULL = os.getenv("MAZE_DEMO") == "1"
CAPACITY = FULL and os.getenv("MAZE_CAPACITY") == "1"
PICKUP = FULL and os.getenv("MAZE_PICKUP") == "1"
ROUND = FULL and os.getenv("MAZE_ROUND") == "1"
if sum((ROUND,PICKUP,CAPACITY))>1:
    raise ValueError("Choose one maze fixture")
OUT = ROOT / ("build/round1" if ROUND else "build/maze-pickup" if PICKUP else "build/maze-capacity" if CAPACITY else "build/maze-demo" if FULL else "build/scroll-demo")
GUARD_BYTE = 247
GUARD = b"\xa5\x5a"
VIEW_HEIGHT = 225
HUD_X = 112
HUD_BYTES = 48
HUD_HEIGHT = 224

def read(name):
    return json.loads((ROOT / name).read_text())
PROM = read("assets/arcade/proms.json")
TILES = read("assets/arcade/tiles.json")["tiles"]
SPRITES = read("assets/arcade/sprites.json")["sprites"]
MAZE = read("spec/mazes.json")["mazes"][0]
TABLES = json.loads(MAZE["decoding_rule"]["notes"])["wall_tables"]
COLORS = [c["rgb"] for c in PROM["palette_decode"]["colors"][:16]]
# Repurpose duplicate black slot 1 for the steady grey player marker.
def gime_rgb(value):
    return tuple((((value >> h) & 1)*2 + ((value >> l) & 1))*85 for h,l in ((5,2),(4,1),(3,0)))
PALETTE = bytes(min(range(64), key=lambda v: sum((a-b)**2 for a,b in zip(gime_rgb(v), c))) for c in COLORS)
PALETTE = PALETTE[:1] + bytes([0x38]) + PALETTE[2:]
# JSON calls plane 0 bit 0. MAME assigns its first decoded plane bit 1.
def pen(p):
    return ((p&1)<<1)|(p>>1)

def ink(index):
    return 0 if index == 1 else index

def packed(pixels):
    return bytes(a*16+b for a,b in zip(pixels[::2], pixels[1::2]))

def rotate(pixels):
    return [list(row) for row in zip(*pixels[::-1])]

def tile(index, attr):
    pixels = TILES[index]["pixels"]
    # MAME rallyx_get_tile_info inverts the tile X-flip attribute.
    if not attr & 64: pixels = [r[::-1] for r in pixels]
    if attr & 128: pixels = pixels[::-1]
    return [[ink(PROM["color_lookup"]["entries"][(attr&63)*4+pen(p)]) for p in row] for row in pixels]

# Rectangle corners are road-cell centers. Coordinates below are sprite top-left.
CROP = (15,29)
FLAGS = {(17,32):1, (22,32):2}
if PICKUP:
    FLAGS = {(17,32):1}
if CAPACITY:
    FLAGS.update(dict.fromkeys([(7,4),(10,10),(19,16),(21,22),(5,28),(4,34),(13,40),(19,46)],1))
if ROUND:
    # Fixed first-round fixture. Recipe 4 is lucky, 3 is a rock.
    FLAGS = {(15,45):1,(5,35):1,(11,30):1,(24,24):1,(29,17):1,
             (20,13):1,(16,7):1,(10,5):1,(17,27):4,(10,43):2}
RECT = (16,30,21,36)
def route():
    x1,y1,x2,y2 = RECT
    x1=(x1-CROP[0])*24+4; x2=(x2-CROP[0])*24+4
    y1=(y1-CROP[1])*24+4; y2=(y2-CROP[1])*24+4
    return ([(x,y1,0) for x in range(x1,x2)] + [(x2,y,1) for y in range(y1,y2)] +
            [(x,y2,2) for x in range(x2,x1,-1)] + [(x1,y,3) for y in range(y2,y1,-1)])
ROUTE = route()

def original_maze():
    return bytes(1 if c=='#' else 0 for r in MAZE['layout']['rows'] for c in r)

def terrain(full=False, objects=None):
    rows=MAZE['layout']['rows']
    masks=[int(v,16) for v in TABLES['neighborhood_masks']['bytes']]
    features=[int(v,16) for v in TABLES['wall_feature_masks']['bytes']]
    wall=[int(v,16) for v in TABLES['wall_tiles']['bytes']]
    recipes=TABLES['object_road_3x3_tile_recipes']['recipes']
    left, top = (0, 0) if full else CROP
    canvas = [[0]*(768 if full else 512) for _ in range(1344 if full else 256)]
    # Demonstration object placements, outside the driving loop; not Round 1 PRNG output.
    if objects is None:
        objects=FLAGS if ROUND else {} if PICKUP else {**FLAGS, (19,33):3, (23,36):3}
    for cy in range(top, 56 if full else top+11):
      for cx in range(left,32):
        descriptor=0
        if rows[cy][cx]=='#':
          for k,(dy,dx) in enumerate(( (dy,dx) for dy in (-1,0,1) for dx in (-1,0,1) )):
            if 0<=cy+dy<56 and 0<=cx+dx<32 and rows[cy+dy][cx+dx]=='#': descriptor |= masks[k]
          descriptor=descriptor or 0x87
        recipe=recipes[objects.get((cx,cy),0)]['tile_bytes_row_major']
        for ty in range(3):
          for tx in range(3):
            if descriptor:
              f=features[(ty*3+tx)*4:(ty*3+tx+1)*4]
              selection=sum(bit for bit,m in zip((4,2,1),f[1:]) if descriptor&m)
              code=wall[selection]; attr=13|f[0]
            else:
              b=int(recipe[ty*3+tx],16)
              code=(b&31)|128; attr=(b&192)|(21+bool(b&32))
            pixels=tile(code,attr)
            for iy,row in enumerate(pixels):
              y=(cy-top)*24+ty*8+iy
              if y>=len(canvas): continue
              for ix,c in enumerate(row):
                x=(cx-left)*24+tx*8+ix
                if x<len(canvas[0]): canvas[y][x]=c
    for x,y,_ in ROUTE:
      assert all(rows[CROP[1]+yy//24][CROP[0]+xx//24]=='.' for yy in range(y,y+16) for xx in range(x,x+16)), (x,y)
    return b''.join(packed(row) for row in canvas)

def vehicle(body=1, direction=0):
    actor='player_car' if body in (1,8) else 'red_car'
    suffix=('horizontal_positive','vertical_positive','horizontal_negative','vertical_negative')[direction]
    animation=next(a for a in read('spec/events-animations.json')['sprite_animations'] if a['id']==actor+'_'+suffix)
    f=animation['frames'][0]
    pixels=SPRITES[f['sprite_id']]['pixels']
    if f['flip_x']: pixels=[r[::-1] for r in pixels]
    if f['flip_y']: pixels=pixels[::-1]
    lookup=PROM['color_lookup']['entries'][f['color']['index']*4:][:4]
    # MAME transpen_mask compares INDIRECT INDEX 0, not RGB black.
    # Indirect index 1 is opaque black (tires), despite sharing RGB with 0.
    return rotate([[None if lookup[pen(p)]==0 else ink(lookup[pen(p)]) for p in row] for row in pixels])

def sprite_rows(body,direction,shift):
    rows=[]
    for row in vehicle(body,direction):
      pixels=[None]*shift+row+[None]*(2-shift)
      rows.append([((240 if a is None else 0)|(15 if b is None else 0), (a or 0)*16+(b or 0)) for a,b in zip(pixels[::2],pixels[1::2])])
    return rows

HUD_MAP = ROOT / "tiled/coco3/scroll-hud.tmx"


@lru_cache(maxsize=1)
def hud_parts():
    return generate(ROOT, [gime_rgb(v) for v in PALETTE])


def load_hud(path=HUD_MAP):
    """Translate Tiled panel-local pixels to packed static bytes and dynamic anchors."""
    root = ET.parse(path).getroot()
    if (root.get("orientation") != "orthogonal" or root.get("infinite", "0") != "0"
            or [int(root.get(k)) for k in ("width", "height", "tilewidth", "tileheight")] != [12, 28, 8, 8]):
        raise ValueError("HUD requires a 12 x 28 grid of 8 x 8 pixels")
    colors = {"#%02x%02x%02x" % gime_rgb(v): i for i, v in enumerate(PALETTE) if i}
    entries, anchors, occupied = {}, {}, set()

    def paint(x, y, color):
        key = y, x // 2
        entries[key] = entries.get(key, 0) | (color << 4 if x % 2 == 0 else color)

    def reserve(name, x, y, w, h):
        if x % 2 or y % 1 or w % 2 or h % 1 or x < 0 or y < 0 or x+w > 96 or y+h > 224:
            raise ValueError(f"{name}: use even X and width, integer Y and height inside 96 x 224")
        area = {(i, j) for i in range(int(x), int(x+w), 2) for j in range(int(y), int(y+h))}
        if occupied & area:
            raise ValueError(f"HUD object {name} overlaps another object")
        occupied.update(area)
        return map(int, (x, y, w, h))

    sheets = root.findall("tileset")
    arcade = next(t for t in sheets if t.get("source") == "arcade.tsx")
    indicators = next(t for t in sheets if t.get("name") == "Live indicators")
    first = int(arcade.get("firstgid"))
    parts = next(t for t in sheets if t.get("source") == "hud-parts.tsx")
    part_base = int(parts.get("firstgid"))
    sheet = hud_parts()
    dynamic = int(indicators.get("firstgid"))
    if indicators.get("objectalignment") != "topleft":
        raise ValueError("Keep the indicator tileset aligned to the top left")
    for layer in root:
        if layer.tag in ("properties", "tileset") or layer.get("visible") == "0":
            continue
        dx, dy = (float(layer.get(k, 0)) for k in ("offsetx", "offsety"))
        if float(layer.get("opacity", 1)) != 1:
            raise ValueError("Use fully opaque HUD layers")
        if ROUND and layer.get("name") in ("Score","Round value"):
            continue
        if layer.tag == "layer":
            data = layer.find("data")
            if data.get("encoding") != "csv":
                raise ValueError("Set Tiled map layer format to CSV")
            cells = [int(v) for v in data.text.strip().split(",")]
            if len(cells) != 336 or layer.get("width") != "12":
                raise ValueError("HUD tile layers must be 12 x 28")
            rgb = layer.get("tintcolor", "#ffffff").lower()
            if rgb not in colors:
                raise ValueError(f"Use a HUD palette tint: {', '.join(colors)}")
            for n, gid in enumerate(cells):
                if not gid:
                    continue
                tile_id = gid - first
                if tile_id not in b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-":
                    raise ValueError(f"{layer.get('name')}: use unflipped arcade letters, digits or hyphen")
                x, y, _, _ = reserve(layer.get("name"), dx+8*(n%12), dy+8*(n//12), 8, 8)
                for j, row in enumerate(TILES[tile_id]["pixels"]):
                    for i, pixel in enumerate(row):
                        if pixel:
                            paint(x+i, y+j, colors[rgb])
            continue
        if layer.tag != "objectgroup":
            raise ValueError("Use tile layers and indicator object layers only")
        for obj in layer.findall("object"):
            if obj.get("visible") == "0":
                continue
            name = obj.get("name", "")
            part = int(obj.get("gid", 0)) - part_base
            if ROUND and 0 <= part < len(PARTS):
                continue
            if 0 <= part < len(PARTS):
                _, _, w, h = PARTS[part]
                if (float(obj.get("rotation", 0)) or float(obj.get("width")) != w
                        or float(obj.get("height")) != h):
                    raise ValueError("Keep HUD parts unrotated at native size")
                x, y, _, _ = reserve(name or "HUD part", float(obj.get("x"))+dx,
                                     float(obj.get("y"))+dy, w, h)
                for j in range(h):
                    for i in range(w):
                        r, g, b, a = sheet.getpixel((i, 16*part+j))
                        if a:
                            paint(x+i, y+j, colors["#%02x%02x%02x" % (r, g, b)])
                continue
            if (name not in ("fuel", "radar") or name in anchors or float(obj.get("rotation", 0))
                    or int(obj.get("gid", 0)) != dynamic + (name == "radar")):
                raise ValueError("Keep one unrotated fuel and radar tile object")
            x, y, w, h = (float(obj.get(k, 0)) for k in ("x", "y", "width", "height"))
            x, y, w, h = reserve(name, x+dx, y+dy, w, h)
            if name == "radar" and (w, h) != (68, 116):
                raise ValueError("Radar requires 68 x 116 pixels for the 32 x 56 maze")
            if name == "fuel":
                if (w, h) != (44, 1):
                    raise ValueError("Fuel bar must be 44 x 1")
                anchors[name] = (HUD_X + x//2, y)
            else:
                anchors[name] = (HUD_X + x//2 + 1, y + 2)
                for cx, cy in (() if ROUND else FLAGS):
                    if (CAPACITY or PICKUP) and (cx,cy) == (17,32):
                        continue  # The removable marker uses the live radar pass.
                    for j in range(2):
                        for i in range(2):
                            paint(x+2+2*cx+i, y+2+2*cy+j, 3)
                for i in range(w):
                    paint(x+i, y, 6)
                    paint(x+i, y+h-1, 6)
                for j in range(1, h-1):
                    paint(x, y+j, 6)
                    paint(x+w-1, y+j, 6)
    if set(anchors) != {"fuel", "radar"}:
        raise ValueError("Both fuel and radar rectangles must be visible")
    return [(y, x, c) for (y, x), c in sorted(entries.items())], anchors


def pack_page(data):
    """Pack byte repeats and literal spans, each at most 128 bytes."""
    out = bytearray()
    offset = 0
    while offset < len(data):
        run = 1
        while run < 128 and offset + run < len(data) and data[offset + run] == data[offset]:
            run += 1
        if run >= 3:
            out.extend((0x80 | (run - 1), data[offset]))
            offset += run
            continue
        start = offset
        offset += run
        while offset < min(len(data), start + 128):
            if len(data[offset:offset + 3]) == 3 and data[offset] == data[offset + 1] == data[offset + 2]:
                break
            offset += 1
        out.append(offset - start - 1)
        out.extend(data[start:offset])
    return bytes(out)


def address(offset, register):
    return f"{offset or ''},{register}"



def capacity_radar():
    """Keep physical restore addresses for each owner. Player draws last."""
    last = 2 if PICKUP else 8
    code = [f'lda #{3*(last-1)}', 'tst cap_gone', 'bne cap_marker_count', f'lda #{3*last}',
            'cap_marker_count:', 'sta $b00c', 'lda base_y', 'adda #hud_radar_y+radar_crop_y',
            'sta cap_y', 'lda base_x', 'adda #hud_radar_x+radar_crop_x', 'sta cap_x',
            'tst cap_gone', 'bne cap_rivals']
    for i in reversed(range(last+1)):
        if i == last-1:
            code.append('cap_rivals:')
        code += [f'ldd cap_dots+{3*i}', 'lsla', 'adda cap_y', 'addb cap_x',
                 'jsr cap_map_dot', 'lda ,x', 'ldb 256,x', 'std ,u++']
        if i:
            code.append('lda #$33' if i==last else 'lda #$bb')
        else:
            code += ['lda #$11', 'tst radar_flash', 'beq cap_player', 'ldb sim_field',
                     'bitb #8', 'beq cap_player', 'clra', 'cap_player:']
        code += ['sta ,x', 'sta 256,x']
    code += ['rts', 'radar_restore:', 'ldb $b00c', f'cmpb #{3*last}', 'beq cap_nine', 'leau -5,u', 'cap_nine:']
    # Saves are in reverse order. Bias U by five for an absent flag.
    for i in range(last+1):
        if i == last:
            code += ['lda $b00c', f'cmpa #{3*last}', 'bne cap_restored']
        k = (last-i)*5
        code += [f'lda {k},u', 'sta MMU+2', 'inca', 'sta MMU+3', f'ldx {k+1},u',
                 f'ldd {k+3},u', 'sta ,x', 'stb 256,x']
    code += ['cap_restored:', 'rts']
    (OUT/'capacity_radar.inc').write_text(''.join(
        (line if line.endswith(':') else '        '+line)+'\n' for line in code))


def compile_world(scene):
    (OUT / "columns.inc").write_text("        lda ,x\n        sta ,y+\n        abx\n" * 29)
    (OUT / "stage.inc").write_text("        ldd ,y++\n        std ,x++\n" * 21)
    # Each 8 KiB page addresses 64 tile rows at a 128-byte pitch. Pad the
    # right margin for terrain behind the HUD and the final scanline.
    pages = bytearray(3 * 8192)
    tiles = {bytes(32): 0}
    for y in range(168):
        for x in range(96):
            start = y*8*384 + x*4
            tile_bytes = b"".join(scene[start+i*384:start+i*384+4] for i in range(8))
            pages[y*128+x] = 2 * tiles.setdefault(tile_bytes, len(tiles))
    if PICKUP:
        # Keep the ROM map bare. Install the single object at round setup.
        flagged = terrain(True, objects=FLAGS)
        ids = []
        for y in range(96,99):
            for x in range(51,54):
                off = y*8*384 + x*4
                data = b''.join(flagged[off+i*384:off+i*384+4] for i in range(8))
                assert pages[y*128+x] == 2*tiles[bytes([0x88])*32]
                ids.append(2*tiles.setdefault(data,len(tiles)))
        (OUT/'flag.bin').write_bytes(bytes(ids))
    # Generate a direct paint routine per unique tile. Keep the current
    # colour pair in D across stores to avoid reloading uniform roads.
    if len(tiles) > 64:
        raise ValueError("Tile jump table exceeds signed 6809 B offset")
    if ROUND:
        from round_assets import round_assets
        from round_text import generate_text
        round_assets(OUT,FLAGS,scene,pages,tiles[bytes([0x88])*32]*2)
        generate_text(OUT)
    if CAPACITY or PICKUP:
        capacity_radar()
        (OUT/'capacity.inc').write_text(f'road_id equ {2*tiles[bytes([0x88])*32]}\n')
        (OUT/'cell.bin').write_bytes(bytes((p+8)//24 for p in range(1344)))
    code = ["        org $c000"]
    # Second table paints both copies with a single decode and colour load.
    code.append("        fdb " + ",".join(f"paint_{n}" for n in range(len(tiles))))
    code.append("        fill 0,$c080-*")
    code.append("        fdb " + ",".join(f"dual_{n}" for n in range(len(tiles))))
    for mirrored in (False, True):
        for n, data in enumerate(tiles):
            code.append(("dual_" if mirrored else "paint_")+str(n))
            writes = {}
            for i in range(0, 32, 2):
                writes.setdefault(data[i:i+2], []).append(256*(i//4) + i%4)
            for ink, offsets in writes.items():
                code.append(f"        ldd #${ink.hex()}")
                for offset in offsets:
                    code.append(f"        std {offset},x")
                    if mirrored:
                        code.append(f"        std {offset+16384},x")
            code.append("        rts")
    (OUT/"paint.asm").write_text("\n".join(code)+"\n")
    # Only horizontal spans can combine adjacent tiles. Column dispatch
    # keeps the original single-tile tables in the painter page.
    spans = []
    for prefix in ('paint', 'dual'):
        spans.append(f'{prefix}_span_table')
        for n,data in enumerate(tiles):
            entry = f'{prefix}_{n}'
            if len(set(data)) == 1:
                entry = 'solid_' + entry
            spans.append(f'        fdb {entry}')
        for n,data in enumerate(tiles):
            if len(set(data)) != 1:
                continue
            spans += [f'solid_{prefix}_{n}', '        cmpb ,y',
                      f'        bne one_{prefix}_{n}', '        lda count',
                      f'        beq one_{prefix}_{n}', f'        ldd #${data[:2].hex()}',
                      '        jmp solid_run', f'one_{prefix}_{n}', f'        jmp >{prefix}_{n}']
    # D and Y hold the four identical bytes pushed by each PSHU.
    # Use U as the destination stack. S remains available for interrupts.
    for size in (2,3,4):
        spans += [f'fill_{size}', f'        leau {size*4},x']
        for row in range(8):
            if row:
                spans.append(f'        leau {256+size*4},u')
            spans += ['        pshu d,y'] * size
        spans.append('        rts')
    (OUT/'span.inc').write_text('\n'.join(spans)+'\n')
    roads = MAZE["layout"]["rows"]
    graph = bytearray()
    for y, row in enumerate(roads):
        for x, cell in enumerate(row):
            mask = 0
            for dx, dy, bit in ((1,0,2),(0,1,8),(-1,0,1),(0,-1,4)):
                if cell == "." and 0 <= x+dx < 32 and 0 <= y+dy < 56 and roads[y+dy][x+dx] == ".":
                    mask |= bit
            graph.append(mask)
    (OUT/"roads.bin").write_bytes(graph)

    for i in range(3):
        (OUT/f"terrain_{i}.bin").write_bytes(pack_page(pages[i*8192:(i+1)*8192]))
    print(f"Full map: {len(tiles)} tile patterns, {sum(map(bool,graph))} road cells")


def sprite_layout(v):
    # Eight draw slots per page. The two body colours share four erasers.
    return 52 + (v % 8)//4, 768*(v%4 + 4*(v//8)), 6144 + 512*(v%4)


def maze_car_passes():
    """Unroll six fixed save slots. Variant table holds MMU page and entry high byte."""
    lines = []
    for label, index in (("car_variants", 1), ("car_erasers", 2)):
        lines.append(label)
        for v in range(16):
            layout = sprite_layout(v)
            lines.append(f"        fcb {layout[0]},${0xc0+layout[index]//256:02x}")
    lines += ["restore_sprites", "        jsr get_old", "        lbeq cars_restored"]
    for i in range(2 if ROUND else 6):
        old = f"$b000+old_cars+{3*i}"
        lines += [f"        ldd {old}", "        cmpa #255", f"        beq restored_{i}",
                  "        jsr map_row", f"        ldb {old}+2", "        ldy #car_erasers",
                  "        ldd b,y", "        sta MMU+6", "        tfr b,a",
                  "        clrb", "        tfr d,y", f"        ldu #$b000+vehicle_save+{144*i+16}",
                  "        jsr ,y", f"restored_{i}"]
    lines += ["cars_restored", "        rts", "draw_sprites"]
    for i in reversed(range(2 if ROUND else 6)):
        old = f"$b000+old_cars+{3*i}"
        car = f"car_state+{3*i}"
        lines += [f"        ldd {car}", "        cmpa #255", f"        beq hidden_{i}",
                  "        adda camera_y", "        lsrb", "        addb camera_x",
                  f"        std {old}", "        jsr map_row", f"        lda {car}+1",
                  f"        ldb {car}+2", "        lsra", "        rolb", "        lslb"]
        if i:
            lines.append("        addb #16")
        lines += [f"        stb {old}+2", f"        ldu #$b000+vehicle_save+{144*i+16}",
                  "        jsr draw_visible", f"        bra drawn_{i}", f"hidden_{i}",
                  f"        sta {old}", f"drawn_{i}"]
    lines += ["        rts", "draw_visible", "        ldy #car_variants", "        ldd b,y",
              "        sta MMU+6", "        tfr b,a", "        clrb", "        tfr d,y", "        jmp ,y"]
    (OUT / "maze_cars.inc").write_text("\n".join(lines)+"\n")


def maze_sprite(rows):
    """Save only touched bytes. Pair adjacent pixels' packed bytes where possible."""
    draw, undo = [], []
    saved = 0
    base = 0
    for y, row in enumerate(rows):
        x = 0
        if y and sum(mask != 255 for mask, _ in row) >= 5:
            first = next(i for i,(mask,_) in enumerate(row) if mask != 255)
            new_base = y*256+first
            for routine in (draw, undo):
                routine.append(f'        leax {new_base-base},x')
            base = new_base
        while x < len(row):
            mask, ink = row[x]
            if mask == 255:
                x += 1
                continue
            pair = x+1 < len(row) and row[x+1][0] != 255
            reg = 'd' if pair else 'a'
            loc = address(y*256+x-base, 'x')
            slot = address(saved-16, 'u')
            draw += [f'        ld{reg} {loc}', f'        st{reg} {slot}']
            undo += [f'        ld{reg} {slot}', f'        st{reg} {loc}']
            if pair and not (mask or row[x+1][0]):
                draw.append(f'        ldd #${ink*256+row[x+1][1]:04x}')
            else:
                for r, (m, c) in zip('ab', row[x:x+1+pair]):
                    if m:
                        draw.append(f'        and{r} #${m:02x}')
                        if c:
                            draw.append(f'        or{r} #${c:02x}')
                    else:
                        draw.append(f'        ld{r} #${c:02x}')
            draw.append(f'        st{reg} {loc}')
            saved += 1+pair
            x += 1+pair
    if saved > 144:
        raise ValueError("Car save exceeds its owner slot")
    return draw + ['        rts'], undo + ['        rts']


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    scene=terrain(FULL)
    (OUT/'terrain.bin').write_bytes(scene)
    (OUT/'maze.bin').write_bytes(original_maze())
    (OUT/'palette.bin').write_bytes(PALETTE)
    if FULL:
        compile_world(scene)
    else:
        for i in range(8): (OUT/f'terrain_{i}.bin').write_bytes(pack_page(scene[i*8192:(i+1)*8192]))
    sprite_data=bytearray()
    for body in (1,2):
      for direction in range(4):
        for shift in (0,1):
          for row in sprite_rows(body,direction,shift):
            for mask,c in row: sprite_data.extend((mask,c))
    (OUT/'sprites.bin').write_bytes(sprite_data)
    entries, anchors = load_hud()
    if PICKUP:
        from pickup_score import score_entries
        collected = score_entries(entries,True)
        entries = score_entries(entries,False)
        assert [e[:2] for e in entries] == [e[:2] for e in collected]
        compile_hud(collected,'hud_collected')
    (OUT / 'hud_layout.inc').write_text(
        f'radar_crop_x equ {CROP[0]}\nradar_crop_y equ {2*CROP[1]}\n' + ''.join(
        f'hud_{name}_{axis} equ {value}\n'
        for name, point in anchors.items() for axis, value in zip('xy', point)))
    (OUT/'radar_cells.bin').write_bytes(bytes((v+8)//24 for v in range(256)))
    (OUT/'hud.bin').write_bytes(bytes(v for e in entries for v in e))
    groups=bytearray()
    from itertools import groupby
    for y,group in groupby(entries,key=lambda e:e[0]):
      groups.append(y)
      for _,x,c in group: groups.extend((x,c))
      groups.append(255)
    (OUT/'hud_rows.bin').write_bytes(groups)
    (OUT/'hud.inc').write_text('hud_data\n        includebin "hud_rows.bin"\nhud_data_end\n')
    (OUT/'route.inc').write_text('ROUTE_LEN equ '+str(len(ROUTE))+'\nroute_data\n'+''.join('        fcb '+','.join(map(str,(y,x,d)))+'\n' for x,y,d in ROUTE))
    (OUT/'sprites.inc').write_text('sprite_data\n        includebin "sprites.bin"\n')
    (OUT/'copy_row.inc').write_text(''.join(f'        ldd {address(i,"u")}\n        std {address(i,"x")}\n' for i in range(0,160,2)))
    # Assemble maze draw and restore separately so each slot can be checked.
    for variant in range(16):
      body=1+variant//8; direction=(variant%8)//2; shift=variant%2
      rows=sprite_rows(body,direction,shift)
      code=[f'        org ${0xc000+(variant%4)*2048:04x}']
      if FULL:
        _, draw, undo = sprite_layout(variant)
        for prefix, offset, routine in zip(('sprite','undo'), (draw,undo), maze_sprite(rows)):
            code = [f'        org ${0xc000+offset:04x}'] + routine
            (OUT/f'{prefix}_{variant}.asm').write_text('\n'.join(code)+'\n')
        continue
      for y in range(16):
        for x in range(0,8,2):
          code += [f'        ldd {address(y*256+x,"x")}',f'        std {address(y*9+x,"u")}']
        code += [f'        lda {address(y*256+8,"x")}',f'        sta {address(y*9+8,"u")}']
      for y,row in enumerate(rows):
        for x,(mask,c) in enumerate(row):
          if mask==255: continue
          loc=address(y*256+x,'x')
          if mask: code += [f'        lda {loc}',f'        anda #${mask:02x}',f'        ora #${c:02x}']
          else: code += [f'        lda #${c:02x}']
          code += [f'        sta {loc}']
      code += ['        rts']
      (OUT/f'sprite_{variant}.asm').write_text('\n'.join(code)+'\n')
    restore=[]
    for y in range(16):
      for x in range(0,8,2): restore += [f'        ldd {address(y*9+x,"u")}',f'        std {address(y*256+x,"x")}']
      restore += [f'        lda {address(y*9+8,"u")}',f'        sta {address(y*256+8,"x")}']
    (OUT/'restore_car.inc').write_text('\n'.join(restore)+'\n')
    if FULL:
        maze_car_passes()
        # Active-low matrix, grouped by column. Each pair is (row mask,
        # game bit). Left/A, right/D, up/W, down/S, Space, B, F and H.
        matrix = {0xdf: [(8,1)], 0xfd: [(1,1)], 0xbf: [(8,2),(1,128)],
                  0xef: [(1,2),(8,8)], 0xf7: [(8,4),(4,8)], 0x7f: [(4,4),(8,16)],
                  0xfb: [(1,32)], 0xfe: [(2,64)]}
        keys = ['        clrb']
        for column, flags in matrix.items():
            keys.extend([f'        lda #${column:02x}', '        sta $ff02', '        lda $ff00'])
            if column == 0xef:
                keys.append('        sta key_column_four')
            for row, flag in flags:
                keys.extend([f'        bita #{row}', '        bne *+4', f'        orb #{flag}'])
        keys.append('        stb keys')
        (OUT/'maze_keys.inc').write_text('\n'.join(keys)+'\n')
        fuel = []
        for restoring in (False, True):
            fuel.append("fuel_load" if restoring else "fuel_save")
            for i in range(0, 22, 2):
                if restoring:
                    fuel.extend([f"        ldd {i},u", f"        std {i},x"])
                else:
                    fuel.extend([f"        ldd {i},x", f"        std {i},u",
                                 f"        ldd {i},y", f"        std {i},x"])
            fuel.append("        rts")
        (OUT / 'fuel.inc').write_text('\n'.join(fuel)+'\n')
    compile_hud(entries,'hud_pair')
    print(f'Compiled authentic Maze 0, 16 masked car variants, {len(entries)} sparse HUD bytes.')
    (OUT/'assets.json').write_text(json.dumps(dict(crop_cells=CROP,loop_cells=RECT,route_pixels=len(ROUTE),hud_width_bytes=HUD_BYTES,hud_height=HUD_HEIGHT,hud_entries=len(entries),palette=list(PALETTE)),indent=2))


def compile_hud(entries,name):
    hud_code = ['        org $c000', '        jmp >static_draw', '        jmp >static_restore']
    for restoring in (False,True):
      code=['        org $c000']
      saved=0
      # Two mapped pages cover 32 rows even at line 31 plus the maze bias.
      height = 32 if FULL else 16
      direct = None
      base = 0
      for band in range(0,224,height):
        group=[(y-band,x,c) for y,x,c in entries if band<=y<band+height]
        if not group and not FULL: continue
        if FULL and band:
            # Advance the mapped pages without losing the sub-page bias.
            code += ['        inc >hud_page', '        lda >hud_page',
                     '        sta $ffa2', '        inca', '        sta $ffa3']
        else:
            code += [f'        lda #{band}', '        jsr hud_address']
        if not FULL:
            code.append(f'        leau {1280+saved},u')
        i=0
        while i<len(group):
          y,x,c=group[i]; pair=i+1<len(group) and group[i+1][:2]==(y,x+1)
          reg='d' if pair else 'a'; slot=',u++' if pair else ',u+'
          if FULL:
            # Both owners are mapped at $b000. Select a 256-byte save
            # region with DP, returning to page zero before runtime calls.
            page, low = divmod(0xb500+saved+i, 256)
            if page != direct:
                code += [f'        lda #${page:x}', '        tfr a,dp']
                direct = page
            slot = f'<${low:02x}'
          # Rebase once per dense line to use short indexed operands.
          same_row = i+1 < len(group) and group[i+1][0] == y
          if FULL and abs(y*256+x-base) > 127 and same_row:
            new_base = y*256+x
            code.append(f'        leax {new_base-base},x')
            base = new_base
          loc=address(y*256+x-base,'x')
          # Save isolated border pixels together with one word access.
          if FULL and same_row and not pair and (i+2 == len(group) or group[i+2][:2] != (y,group[i+1][1]+1)):
            _, x2, c2 = group[i+1]
            other = address(y*256+x2-base,'x')
            if restoring:
                code.append(f'        ldd {slot}')
            else:
                code += [f'        lda {loc}', f'        ldb {other}', f'        std {slot}',
                         f'        ldd #${c*256+c2:04x}']
            code += [f'        sta {loc}', f'        stb {other}']
            i += 2
            continue
          if restoring: code += [f'        ld{reg} {slot}']
          else:
            if pair: c=c*256+group[i+1][2]
            code += [f'        ld{reg} {loc}',f'        st{reg} {slot}',f'        ld{reg} #${c:x}']
          code += [f'        st{reg} {loc}'];i+=2 if pair else 1
        saved+=len(group)
      if FULL:
          code += ['        clra', '        tfr a,dp']
      code += ['        rts']
      if FULL:
          hud_code.append('static_restore' if restoring else 'static_draw')
          hud_code.extend(code[1:])
      else:
          (OUT/('hud_restore.asm' if restoring else 'hud_draw.asm')).write_text('\n'.join(code)+'\n')
    if FULL:
        (OUT/f'{name}.asm').write_text('\n'.join(hud_code)+'\n')


if __name__=='__main__': main()
