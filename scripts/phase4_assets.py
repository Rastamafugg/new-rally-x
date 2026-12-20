"""Phase 4 assets, extracted parameter records, and host placement oracle."""
import json
import re
from collections import deque
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MAZES=json.loads((ROOT/'spec/mazes.json').read_text())['mazes'][:4]
def rules():
    result={}
    def walk(v):
        if isinstance(v,dict):
            if 'id' in v and 'actions' in v: result[v['id']]=v
            for x in v.values(): walk(x)
        elif isinstance(v,list):
            for x in v: walk(x)
    walk(json.loads((ROOT/'spec/mechanics.json').read_text()))
    return result
RULES=rules()
def raw(name):
    return bytes.fromhex(RULES[name]['actions'][0]['args']['raw_hex']['literal'])
ROUNDS=[raw(f'round_record_{i}') for i in range(1,20)]
SPEEDS=[raw(f'speed_record_{i}') for i in range(21)]
def selection(n): return ((n-1)//4)%4, n if n<=19 else 16+(n-20)%4
def graph(rows):
    return bytes(sum(bit for dx,dy,bit in ((1,0,2),(0,1,8),(-1,0,1),(0,-1,4)) if c=='.' and 0<=x+dx<32 and 0<=y+dy<56 and rows[y+dy][x+dx]=='.') for y,r in enumerate(rows) for x,c in enumerate(r))
def reachable(rows):
    g=graph(rows); seen={1615}; todo=deque(seen)
    while todo:
        n=todo.popleft()
        for bit,d in ((2,1),(8,32),(1,-1),(4,-32)):
            if g[n]&bit and n+d not in seen: seen.add(n+d); todo.append(n+d)
    return seen

def place(maze_id, rock_count, seed):
    """Independent host oracle for the runtime LFSR and strict rejection rules."""
    rows=MAZES[maze_id]['layout']['rows']
    def random():
        nonlocal seed
        seed=(seed>>1) ^ (0xb400 if seed&1 else 0)
        return seed
    def separated(point, others, distance):
        return all(abs(point[0]-x)>=distance or abs(point[1]-y)>=distance for x,y in others)
    rocks=[]
    attempts=0
    while len(rocks)<rock_count:
        attempts+=1
        if attempts>100000: raise ValueError('Rock placement exhausted oracle bound')
        candidate=MAZES[maze_id]['rocks']['candidates'][random()&15]
        point=(candidate['x'],candidate['y'])
        if separated(point,rocks,3): rocks.append(point)
    flags=[]
    while len(flags)<10:
        attempts+=1
        if attempts>100000: raise ValueError('Flag placement exhausted oracle bound')
        value=random(); x=(value>>8)&31; y=value&63
        if y>=56 or (3*y)%32>26 or rows[y][x]!='.': continue
        point=(x,y)
        if separated(point,((15,0),(15,50)),5) and separated(point,flags,4) and separated(point,rocks,3):
            flags.append(point)
    return flags,rocks,seed

def generate(out,tiles):
    # Generate direct-U addressing from the shared pursuit implementation.
    rival=(ROOT/'src/scroll_demo/rival.inc').read_text()
    rival=rival[rival.index('rival_tick\n'):rival.rindex('        endc')]
    names=set(re.findall(r'^(rv_\w+|rival_tick)\s*$',rival,re.M))
    for name in sorted(names,key=len,reverse=True):
        rival=re.sub(r'\b'+name+r'\b','p4_'+name,rival)
    for name,offset in [('rival_x',0),('rival_y',2),('rival_dir',4),('rival_stun',5),('rv_cell_x',6),('rv_cell_y',7),('rv_progress',8),('rv_fraction',9)]:
        rival=re.sub(r'\b'+name+r'\b',str(offset)+',u',rival)
    # Advance a straight segment in one addition. Stop at every junction,
    # retaining the shared steering policy and per-field collision endpoint.
    start=rival.index('p4_rv_step\n')
    end=rival.index('        ldd world_x',start)
    rival=rival[:start]+(ROOT/'src/scroll_demo/phase4_motion.inc').read_text()+rival[end:]
    (out/'phase4_rival.inc').write_text('; Generated from rival.inc; direct actor addressing.\n'+rival)
    from compile_scroll_demo import TABLES,tile,packed
    masks=[int(v,16) for v in TABLES['neighborhood_masks']['bytes']]
    features=[int(v,16) for v in TABLES['wall_feature_masks']['bytes']]
    wall=[int(v,16) for v in TABLES['wall_tiles']['bytes']]
    descriptors={0}
    packedmaps=bytearray()
    for m in MAZES:
        rows=m['layout']['rows']
        packedmaps.extend(sum((rows[y][x+i]=='#')<<(7-i) for i in range(8)) for y in range(56) for x in range(0,32,8))
        packedmaps.extend(v for p in m['rocks']['candidates'] for v in (p['x'],p['y']))
        for y,r in enumerate(rows):
            for x,c in enumerate(r):
                if c=='#':
                    d=0
                    for k,(dy,dx) in enumerate(( (dy,dx) for dy in (-1,0,1) for dx in (-1,0,1) )):
                        if 0<=x+dx<32 and 0<=y+dy<56 and rows[y+dy][x+dx]=='#': d|=masks[k]
                    descriptors.add(d or 0x87)
    def ids(descriptor,kind=0):
        result=[]
        for k in range(9):
            if descriptor:
                f=features[k*4:k*4+4]
                sel=sum(bit for bit,m in zip((4,2,1),f[1:]) if descriptor&m)
                code=wall[sel]; attr=13|f[0]
            else:
                b=int(TABLES['object_road_3x3_tile_recipes']['recipes'][kind]['tile_bytes_row_major'][k],16)
                code=(b&31)|128; attr=(b&192)|(21+bool(b&32))
            data=b''.join(packed(r) for r in tile(code,attr))
            result.append(2*tiles.setdefault(data,len(tiles)))
        return bytes(result)
    desc=sorted(descriptors)
    recipes=b''.join(ids(d) for d in desc)
    (out/'phase4_maps.bin').write_bytes(packedmaps)
    (out/'phase4_recipes.bin').write_bytes(recipes)
    # Word offsets avoid assumptions about the number of descriptor recipes.
    (out/'phase4_lookup.bin').write_bytes(b''.join((9*desc.index(d) if d in desc else 0).to_bytes(2,'big') for d in range(256)))
    (out/'phase4_objects.bin').write_bytes(b''.join(ids(0,k) for k in range(5)))
    (out/'phase4_rounds.bin').write_bytes(b''.join(ROUNDS))
    (out/'phase4_speeds.bin').write_bytes(b''.join(b''.join(r[i:i+2][::-1] for i in range(0,8,2)) for r in SPEEDS))
    road=ids(0)[0]
    (out/'round_clear.inc').write_text(f'round_road equ {road}\n'+''.join(f'        std {j*256+i},x\n' for j in range(24) for i in range(0,12,2)))
    effects={}
    for name,code,attr in [('cloud',0xbd,0x45),('impact',0xb4,0x46)]:
        # $100F increments the tile column; $101E advances a tile row.
        # Decoded tiles are already in display orientation. $100F/$101E
        # traverse the screen in row-major order, as the arcade PNGs confirm.
        canvas=[[0]*24 for _ in range(24)]
        for row in range(3):
            for col in range(3):
                pixels=tile(code+row*3+col,attr)
                for y in range(8):
                    for x in range(8): canvas[row*8+y][col*8+x]=pixels[y][x]
        (out/f'{name}.bin').write_bytes(b''.join(packed(r) for r in canvas))
        effects[name]={'source_tiles':list(range(code,code+9)),'attribute':attr,'display_tiles':[[code+r*3+c for c in range(3)] for r in range(3)],'size':[24,24]}
    (out/'effects.json').write_text(json.dumps(effects,indent=2))
    (out/'phase4_assets.json').write_text(json.dumps({'maps_bytes':len(packedmaps),'descriptor_count':len(desc),'tile_count':len(tiles),'round_records':[list(r) for r in ROUNDS]},indent=2))
