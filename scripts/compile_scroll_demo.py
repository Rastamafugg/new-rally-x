#!/usr/bin/env python3
"""Compile decoded arcade graphics and a collision-checked Maze 0 road loop."""
import json
from functools import lru_cache
from hud_parts import generate, PARTS
import xml.etree.ElementTree as ET
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/scroll-demo"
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

def terrain(maze=None, tiles=None):
    rows=MAZE['layout']['rows']
    masks=[int(v,16) for v in TABLES['neighborhood_masks']['bytes']]
    features=[int(v,16) for v in TABLES['wall_feature_masks']['bytes']]
    wall=[int(v,16) for v in TABLES['wall_tiles']['bytes']]
    recipes=TABLES['object_road_3x3_tile_recipes']['recipes']
    canvas=[[0]*512 for _ in range(256)]
    # Demonstration object placements, outside the driving loop; not Round 1 PRNG output.
    objects={**FLAGS, (19,33):3, (23,36):3}
    for cy in range(CROP[1],min(CROP[1]+11,56)):
      for cx in range(CROP[0],min(CROP[0]+19,32)):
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
              y=(cy-CROP[1])*24+ty*8+iy
              if y>=256: continue
              for ix,c in enumerate(row):
                x=(cx-CROP[0])*24+tx*8+ix
                if x<512: canvas[y][x]=c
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
                for cx, cy in FLAGS:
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



def main():
    OUT.mkdir(parents=True,exist_ok=True)
    scene=terrain()
    (OUT/'terrain.bin').write_bytes(scene)
    (OUT/'maze.bin').write_bytes(original_maze())
    (OUT/'palette.bin').write_bytes(PALETTE)
    for i in range(8): (OUT/f'terrain_{i}.bin').write_bytes(pack_page(scene[i*8192:(i+1)*8192]))
    sprite_data=bytearray()
    for body in (1,2):
      for direction in range(4):
        for shift in (0,1):
          for row in sprite_rows(body,direction,shift):
            for mask,c in row: sprite_data.extend((mask,c))
    (OUT/'sprites.bin').write_bytes(sprite_data)
    entries, anchors = load_hud()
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
    # Four fixed 2 KiB slots per generated sprite page; decoder verifies fit.
    for variant in range(16):
      body=1+variant//8; direction=(variant%8)//2; shift=variant%2
      rows=sprite_rows(body,direction,shift)
      code=[f'        org ${0xc000+(variant%4)*2048:04x}']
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
    for restoring in (False,True):
      code=['        org $c000']
      saved=0
      for band in range(0,224,16):
        group=[(y-band,x,c) for y,x,c in entries if band<=y<band+16]
        if not group: continue
        code += [f'        lda #{band}', '        jsr hud_address',f'        leau {1280+saved},u']
        i=0
        while i<len(group):
          y,x,c=group[i]; pair=i+1<len(group) and group[i+1][:2]==(y,x+1)
          reg='d' if pair else 'a'; slot=',u++' if pair else ',u+'
          loc=address(y*256+x,'x')
          if restoring: code += [f'        ld{reg} {slot}']
          else:
            if pair: c=c*256+group[i+1][2]
            code += [f'        ld{reg} {loc}',f'        st{reg} {slot}',f'        ld{reg} #${c:x}']
          code += [f'        st{reg} {loc}'];i+=2 if pair else 1
        saved+=len(group)
      code += ['        rts']
      (OUT/('hud_restore.asm' if restoring else 'hud_draw.asm')).write_text('\n'.join(code)+'\n')

    (OUT/'assets.json').write_text(json.dumps(dict(crop_cells=CROP,loop_cells=RECT,route_pixels=len(ROUTE),hud_width_bytes=HUD_BYTES,hud_height=HUD_HEIGHT,hud_entries=len(entries),palette=list(PALETTE)),indent=2))
    print(f'Compiled authentic Maze 0, 16 masked car variants, {len(entries)} sparse HUD bytes.')
if __name__=='__main__': main()
