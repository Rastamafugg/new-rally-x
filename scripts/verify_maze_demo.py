"""Exercise the full-map cartridge on a 512 KiB CoCo 3."""
import json
import hashlib
from collections import deque, Counter
import os
import re
import subprocess
from pathlib import Path
from PIL import Image, ImageChops
from compile_scroll_demo import ROOT, OUT, FULL, CROP, ROUTE, PALETTE, MAZE, vehicle, load_hud, gime_rgb

from verify_scroll_demo import verify_xroar
from maze_trace import write_markers, read_frames

assert FULL
rom = ROOT / 'build/nrallyx-maze-demo.rom'
manifest = json.loads((OUT/'build.json').read_text())
assert manifest['sha256'] == hashlib.sha256(rom.read_bytes()).hexdigest()
symbols = manifest['symbols']
roads = MAZE['layout']['rows']
directions = ((1,0),(0,1),(-1,0),(0,-1))
start, goal = (0,55), (31,0)
parents = {start: None}
queue = deque([start])
graph = (OUT/'roads.bin').read_bytes()
while queue:
    x,y = queue.popleft()
    mask = 0
    for d,(dx,dy) in enumerate(directions):
        a,b = x+dx,y+dy
        if 0 <= a < 32 and 0 <= b < 56 and roads[b][a] == '.':
            mask |= (2,8,1,4)[d]
            if (a,b) not in parents:
                queue.append((a,b))
                parents[a,b] = ((x,y),d)
    assert graph[y*32+x] == mask
assert len(parents) == sum(r.count('.') for r in roads)
# Drive a shortest path using only the emulated keyboard after the last fixture.
route = {}
pos = goal
while pos != start:
    pos,d = parents[pos]
    route[pos[1]*32+pos[0]] = d+1
turns = ','.join(f'[{k}]={v}' for k,v in route.items())

debug = write_markers(OUT, symbols)
lua = OUT/'maze.lua'
lua.write_text(f"""
local m = manager:machine()
for line in io.lines("{debug}") do m:debugger():command(line) end
local p=m:ioport().ports
local right=p[":row0"]:field(0x10)
local left=p[":row3"]:field(0x20)
local up=p[":row3"]:field(0x08)
local down=p[":row2"]:field(0x08)
local space=p[":row3"]:field(0x80)
local h=p[":row1"]:field(1)
local t=p[":row2"]:field(0x10)
local flash=p[":row0"]:field(0x40)
local turns={{{turns}}}
local keys={{right,down,left,up}}
local delta={{1,32,-1,-32}}
-- Anchor the legacy input schedule to the first simulation frame.
-- Changing cartridge packing changes boot time by several refreshes.
local n=nil
emu.register_frame_done(function()
 if not n then
   local mem=m.devices[":maincpu"].spaces["program"]
   if mem:read_u8(0x10c)~=0x7e or mem:read_u8(7)~=1 then return end
   n=110
 else
   n=n+1
 end
 if n==3422 then m:exit() end
 local function hold(key,a,b)
   if n==a then key:set_value(1) elseif n==b then key:set_value(0) end
 end
 hold(right,140,230)
 hold(down,230,340)
 hold(up,340,380)
 hold(down,380,430)
 hold(left,430,780)
 hold(up,780,1100)
 hold(flash,400,431)
 hold(flash,500,531)
 hold(h,610,640)
 hold(h,710,740)
 hold(space,1120,1160)
 hold(space,1390,1420)
 -- Stationary edge fixtures after the real keyboard drive.
 local corners={{[1460]={{0,0}},[1550]={{31,0}},[1640]={{31,55}},[1730]={{0,55}}}}
 local cell=corners[n]
 if cell then
   local mem=m.devices[":maincpu"].spaces["program"]
   for i=1,2 do
     local v=cell[i]*24+4
     mem:write_u8(0x38+i,cell[i])
     mem:write_u8(0x31+2*(i-1),math.floor(v/256))
     mem:write_u8(0x32+2*(i-1),v%256)
   end
   mem:write_u8(0x3c,0)
 end
 hold(t,3110,3140)
 hold(t,3320,3350)
 if n>=1820 and n<3160 then
   local mem=m.devices[":maincpu"].spaces["program"]
   local cell=mem:read_u8(0x39)+32*mem:read_u8(0x3a)
   if mem:read_u8(0x3c)>0 then cell=cell+delta[mem:read_u8(0x3b)+1] end
   local action=turns[cell] or 1
   for k,key in ipairs(keys) do key:set_value(k==action and 1 or 0) end
 end
 if n==3160 then right:set_value(0) end
 hold(left,3160,3300)
 if (n>=120 and n<1820 and n%15==0) or (n>=1820 and n%50==0) then
   print(string.format("STAMP %d %d",n,m.devices[":maincpu"].spaces["program"]:read_u8(7)))
   m.screens[":rgb"]:snapshot(string.format("{OUT}/maze_%04d.png",n))
 end
end)
""")
cmd = ['mame','coco3','-ext','games_master','-cart',str(rom),'-ramsize','512K',
       '-video','none','-sound','none','-nothrottle','-seconds_to_run','60','-debug',
       '-debugger','none','-log','-autoboot_script',str(lua),'-autoboot_delay','0',
       '-snapview','RGB','-nosnapbilinear','-noreadconfig','-rompath',
       os.environ.get('MAME_ROMPATH',str(Path.home()/'mame/roms'))]
with (OUT/'maze.log').open('w') as log:
    subprocess.run(cmd, cwd=OUT, env=dict(os.environ,SDL_VIDEODRIVER='dummy'),
                   stdout=log, stderr=subprocess.STDOUT, timeout=100, check=True)
frames = read_frames(OUT)
(OUT/'trace.json').write_text(json.dumps(frames))
assert frames, 'No completed flips in MAME trace'

def rival_screen(frame, i):
    x,y,d = ROUTE[(frame['distance']+88*i)%len(ROUTE)]
    pos = [x+24*CROP[0]-frame['vx'], y+24*CROP[1]-frame['vy']]
    if frame['moved'] and not frame['step_mode'] and d == frame['direction']:
        axis = d & 1
        pos[axis] += (1 if d < 2 else -1)*((frame['rfrac']-frame['pfrac']+128)//256)
        if axis == 0 and 104 <= frame['x'] <= 648:
            pos[0] -= frame['x'] % 2
    return tuple(pos)


def projection(frame):
    x, y = frame['vx'], frame['vy']
    canvas = Image.new("RGB", (320,225))
    canvas.paste(world.crop((x,y,x+320,y+225)))
    if frame['mode']:
        canvas.paste((0,0,0),(224,0,320,224))
    for row,col,byte in entries:
        canvas.putpixel((224+2*col,row),colors[byte>>4])
        canvas.putpixel((225+2*col,row),colors[byte&15])
    fx,fy = anchors['fuel']
    for i in range(22):
        color=colors[3 if i+((frame['tick']>>3)&15)<22 else 15]
        canvas.paste(color,(2*fx+2*i,fy,2*fx+2*i+2,fy+1))
    rx,ry = anchors['radar']
    for i in reversed(range(6)):
        if i:
            sx,sy,d = ROUTE[(frame['distance']+88*i)%len(ROUTE)]
            sx += 24*CROP[0]
            sy += 24*CROP[1]
        else:
            sx,sy,d = frame['x'],frame['y'],frame['direction']
        cx,cy = (sx+8)//24,(sy+8)//24
        if not i:
            # At an exact mid-cell boundary the origin switches after 12 pixels.
            cx=(sx+8-(d==2))//24
            cy=(sy+8-(d==3))//24
        u,v = 2*rx+2*cx,ry+2*cy
        color=colors[11 if i else 0 if frame['flash'] and frame['field']&8 else 1]
        canvas.paste(color,(u,v,u+2,v+2))
        if not i and 104 <= sx <= 648:
            sx = x + 104
        if i:
            rx_screen,ry_screen = rival_screen(frame,i)
            sx,sy = x+rx_screen,y+ry_screen
        if 0 <= sx-x <= 208 and 0 <= sy-y <= 208:
            for j,line in enumerate(cars[bool(i),d]):
                for k,c in enumerate(line):
                    if c is not None:
                        canvas.putpixel((sx-x+k,sy-y+j),colors[c])
    return canvas

colors=[gime_rgb(v) for v in PALETTE]
entries,anchors=load_hud()
cars={(r,d):vehicle(1+r,d) for r in (0,1) for d in range(4)}
world=Image.frombytes('P',(768,1344),bytes(c for v in (OUT/'terrain.bin').read_bytes()
                                         for c in (v>>4,v&15)))
world.putpalette([v for rgb in colors for v in rgb])
world=world.convert("RGB")
matched=[]
split_scans = []
fixture_scans = []
for n,tick in re.findall(r"STAMP (\d+) (\d+)",(OUT/'maze.log').read_text()):
    with Image.open(OUT/f'maze_{int(n):04d}.png') as raw:
        screen=raw.convert('RGB').crop((0,8,640,233))
    previous = None
    split = False
    for i,frame in enumerate(frames):
        if (int(tick)-frame['tick'])%256 not in (0,1,2):
            continue
        expected=projection(frame).resize((640,225),0)
        bounds = ImageChops.difference(expected, screen).getbbox()
        if not bounds:
            matched.append(frame)
            break
        # During scanout the two successive images must explain the entire
        # screen with one horizontal split. No arbitrary pixel tolerance.
        if previous and previous[0] == i-1:
            old = previous[1]
            split |= old[3] <= bounds[1] or bounds[3] <= old[1]
        previous = (i, bounds)
    else:
        if split:
            split_scans.append(int(n))
        elif 1460 <= int(n) < 1820:
            # Teleport fixtures rewrite live position after projection.
            fixture_scans.append(int(n))
        else:
            raise AssertionError(f"Unexpected raster at field {n}")
# MAME can snapshot a partly scanned frame. Require complete matching frames
# for every alignment, physical surface, corner, and both HUD modes.
assert len(matched) >= 40
assert {f['surface'] for f in matched} == set(range(4))
assert {f['mode'] for f in matched} == {0,1}
# The biased base crosses a physical 256-byte boundary inside the visible
# scanline. Check both alignments there and the mirrored end of each ring.
seam = [f for f in matched if 192 <= f['vx'] < 480]
assert {f['vx'] % 4 for f in seam} == {0,2}
tail = [f for f in matched if (f['vy'] + (256 if f['surface'] in (1,2) else 0)) % 512 >= 288]
assert tail and any(f['vy'] not in (0,1120) for f in tail)
assert {(0,0),(544,0),(0,1120),(544,1120)} <= {(f['vx'],f['vy']) for f in matched}
assert {f['direction'] for f in frames if f['manual']} == set(range(4))
assert frames[0]['flash'] == 1
assert [b['flash'] for a,b in zip(frames,frames[1:]) if a['flash'] != b['flash']] == [0,1]
assert {(f['flash'], bool(f['field'] & 8)) for f in matched if f['flash']} == {(1,False),(1,True)}
injected = []
for prev,f in zip(frames, frames[1:]):
    # Each scripted relocation is written after projection, during scanout.
    # Its first trace still shows the previous camera. Check all subsequent flips.
    if abs(prev['x']-f['x']) + abs(prev['y']-f['y']) > 64:
        injected.append((f['x'],f['y']))
        assert (prev['vx'],prev['vy']) == (f['vx'],f['vy'])
        continue
    x,y = f['cx'],f['cy']
    step = f['progress']
    dx,dy = directions[f['direction']]
    assert (x,y) in parents and 0 <= step < 24
    assert not step or (x+dx,y+dy) in parents
    assert (f['x'],f['y']) == (24*x+4+dx*step,24*y+4+dy*step), f
    assert f['vx'] == max(0,min(544,f['x']-104)) & ~1
    assert f['screen_x'] == (104 if 104 <= f['x'] <= 648 else f['x']-f['vx'])
    assert f['vy'] == max(0,min(1120,f['y']-104))
    assert f['surface'] & 2 == f['vx'] & 2

assert injected == [(4,4),(748,4),(748,1324),(4,1324)]

# Compare the actual sprite coordinates read from the 6809, including
# frames between screenshots. Check spacing independently of projection.
parallel = Counter()
for a,b in zip(frames, frames[1:]):
    if abs(a['x']-b['x']) + abs(a['y']-b['y']) > 64:
        continue
    for i in range(1,6):
        x,y = rival_screen(b,i)
        packed = b[f'car{i}']
        if not (0 <= x <= 208 and 0 <= y <= 208):
            assert packed >> 8 == 255
            continue
        assert packed == (y << 8 | x), (i,b,x,y)
        d = b['direction']
        if any(f['step_mode'] or not f['moved'] or f['direction'] != d
               or f[f'car{i}'] >> 8 == 255
               or ROUTE[(f['distance']+88*i)%len(ROUTE)][2] != d for f in (a,b)):
            continue
        axis = 'xy'[d & 1]
        # A blocked junction may consume only part of the player's step.
        expected = (a['pfrac'] + 544*((b['field']-a['field']) & 255)) // 256
        if abs(b[axis]-a[axis]) != expected:
            continue
        def spacing(f):
            car = f[f'car{i}']
            return ((car >> 8) - (f['y']-f['vy']) if d & 1
                    else (car & 255) - f['screen_x'])
        assert spacing(a) == spacing(b), (i,a,b)
        parallel[axis] += 1
assert parallel['x'] and parallel['y'], parallel
# Isolate the final keyboard-only trip. No teleports or skipped road segments.
seed = next(i for i,f in enumerate(frames) if (f['x'],f['y']) == (4,1324))
begin = next(i for i in range(seed,len(frames)) if frames[i]['keys'] & 15) - 1
end = next(i for i in range(begin,len(frames)) if (frames[i]['x'],frames[i]['y']) == (748,4))
trip = frames[begin:end+1]
intervals = Counter()
dxs = Counter()
visited = set()
for a,b in zip(trip,trip[1:]):
    visited.add(a['cy']*32+a['cx'])
    distance = abs(b['x']-a['x']) + abs(b['y']-a['y'])
    fields = (b['field']-a['field']) & 255
    assert 0 < distance <= (fields*544+255)//256, (a,b)
    intervals[round((b['clock']-a['clock'])/29982)] += 1
    dxs[abs(b['vx']-a['vx'])] += 1
assert visited == set(route)
assert any(104 < f['x'] < 648 and f['x'] % 2 for f in trip)
assert dxs[2] and not any(dx%2 for dx in dxs)
assert frames[end+2]['x']==748 and frames[end+2]['y']==4
fixed = [(a,b) for a,b in zip(frames,frames[1:]) if b['step_mode'] and b['keys']==1]
assert len(fixed) >= 30 and not frames[-1]['step_mode']
assert all(a['x']-b['x']==2 for a,b in fixed)
fixed_pans = [a['vx']-b['vx'] for a,b in fixed if a['vx']!=b['vx']]
assert len(fixed_pans)>5 and set(fixed_pans)=={2}, fixed_pans
summary = dict(parallel_intervals=dict(parallel), split_scans=len(split_scans), unmatched_fixture_fields=fixture_scans,
               mirror_matches=len(tail), horizontal_seam_matches=len(seam), fixed_two_pixel_pans=len(fixed_pans), sha256=manifest['sha256'], accessible_cells=len(parents), flips=len(frames),
               matched_snapshots=len(matched), trip_segments=len(route), trip_flips=end-begin,
               trip_fps=(end-begin)*29982*59.923/(trip[-1]['clock']-trip[0]['clock']),
               trip_refills=sum(f['refill'] for f in trip[1:]),
               trip_fields_per_flip=dict(intervals), trip_camera_steps=dict(dxs),
               xroar_snapshot_bytes=verify_xroar(symbols,'maze-demo-run'))
(OUT/'verification.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
