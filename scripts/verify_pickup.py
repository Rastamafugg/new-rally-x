"""Drive the one-object Round 1 fixture with keyboard inputs in MAME."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from analyze_six_cars import active_cycles, rounded_fields
from compile_scroll_demo import OUT, PICKUP
from maze_trace import read_frames, write_markers
from pickup_pixels import verify_pixels
from stress_maze_demo import path


APPROACHES = {'horizontal': (-1,0), 'vertical': (-32,1), 'south': (32,3)}


def run(direction):
    offset, heading = APPROACHES[direction]
    assert PICKUP
    rom = OUT.parent/'nrallyx-maze-pickup.rom'
    build = json.loads((OUT/'build.json').read_text())
    assert hashlib.sha256(rom.read_bytes()).hexdigest() == build['sha256']
    sym = build['symbols']
    out = OUT/direction
    out.mkdir(exist_ok=True)
    graph = (OUT/'roads.bin').read_bytes()
    # Approach from the west or north, reverse after collection, evict
    # the entire local view, then drive back over the empty cell.
    start, flag = 30*32+16, 32*32+17
    via = flag+offset
    points = [start,via,flag,via,1791,0,flag]
    legs = [path(graph,a,b) for a,b in zip(points,points[1:])]
    if direction == 'south':
        # Approach on the western parallel road to avoid an earlier pickup.
        legs[0] = {**path(graph,start,via-1), **path(graph,via-1,via)}
    routes = ','.join('{' + ','.join(f'[{k}]={v}' for k,v in leg.items()) + '}' for leg in legs)
    extra = []
    for label,tag,params in [
            ('pickup_check','CHECK','totalcycles'),
            ('choose_surface','CHECKED','totalcycles'),
            ('pickup_commit','COMMIT','totalcycles'),
            ('stream_edges','STREAM','totalcycles'),
            ('cap_clear','PATCH','a,x'),
            ('draw_sprites','OBJECT','b@b8,b@b9,b@ba,b@bb,b@b00c,b@b4')]:
        fmt = ' %d'*(1+params.count(','))
        extra.append(f'bp {sym[label]:x},1,{{logerror "{tag}{fmt}",{params};g}}')
    debug = write_markers(out,sym,extra)
    lua = out/'drive.lua'
    lua.write_text(f"""
local m=manager:machine()
for line in io.lines("{debug}") do m:debugger():command(line) end
local p=m:ioport().ports
local keys={{p[":row0"]:field(0x10),p[":row2"]:field(8),p[":row3"]:field(0x20),p[":row3"]:field(8)}}
local routes={{{routes}}}
local goals={{{','.join(map(str,points[1:]))}}}
local delta={{1,32,-1,-32}}
local leg,n,hold,finish=1,0,0,0
local mem=m.devices[":maincpu"].spaces["program"]
local function byte(addr) return mem:read_u8(addr) end
emu.register_frame_done(function()
 if byte(0x10c)~=0x7e or (n==0 and byte(7)~=1) then return end
 n=n+1
 local cell=byte(0x39)+32*byte(0x3a)
 if byte(0x3c)>0 then cell=cell+delta[byte(0x3b)+1] end
 if leg==2 and byte(0xb9)==1 then
    hold=hold+1
    if hold>{0 if direction=="south" else 18} then leg=3 end
 elseif leg~=2 and cell==goals[leg] then
    if leg==#goals and byte(0x3c)>=15 then
       finish=finish+1
       if finish==11 then print("ROUTE COMPLETE") m:exit() return end
    elseif leg<#goals then leg=leg+1 end
 end
 local action=routes[leg][cell] or (byte(0x3b)+1)
 if n<{22 if direction=="horizontal" else 20} or (leg==2 and hold>0) or finish>0 then action=0 end
 for k,key in ipairs(keys) do key:set_value(k==action and 1 or 0) end
 if n>=6 and (n<100 or n%65==0 or (leg==#goals and math.abs(byte(0x3a)-32)<5)) then
    print(string.format("STAMP %d %d",n,byte(7)))
    m.screens[":rgb"]:snapshot(string.format("{out}/sample_%04d.png",n))
 end
end)
""")
    cmd = ['mame','coco3','-ext','games_master','-cart',str(rom),'-ramsize','512K',
           '-video','none','-sound','none','-nothrottle','-seconds_to_run','85','-debug',
           '-debugger','none','-log','-autoboot_script',str(lua),'-autoboot_delay','0',
           '-snapview','RGB','-nosnapbilinear','-noreadconfig','-rompath',os.environ.get('MAME_ROMPATH',str(Path.home()/'mame/roms'))]
    with (out/'maze.log').open('w') as stream:
        subprocess.run(cmd,cwd=out,env=dict(os.environ,SDL_VIDEODRIVER='dummy'),
                       stdout=stream,stderr=subprocess.STDOUT,timeout=120,check=True)
    frames = read_frames(out)
    log = (out/'error.log').read_text()
    def records(tag,n=1):
        return [list(map(int,row.split()[1:])) for row in re.findall(tag+r' \d+'*n,log)]
    states = records('OBJECT',6)
    assert len(states)>=len(frames)>100
    checks, checked = records('CHECK'),records('CHECKED')[2:]
    commits, streams = records('COMMIT'),records('STREAM')[2:]
    for i,f in enumerate(frames):
        for name,value in zip(('object','gone','pending','score','radar','retained'),states[i]):
            f[name]=value
        f['pickup_cycles']=checked[i][0]-checks[i][0]+streams[i][0]-commits[i][0]
    (out/'trace.json').write_text(json.dumps(frames))
    assert 'ROUTE COMPLETE' in (out/'maze.log').read_text()
    assert all(rounded_fields(b['clock']-a['clock'])==2 for a,b in zip(frames,frames[1:]))
    assert all(not f['refill'] and f['visible']<=2 for f in frames)
    hit = next(i for i,f in enumerate(frames) if abs(f['x']-412)<12 and abs(f['y']-772)<12)
    assert frames[hit]['direction']==heading
    for i,f in enumerate(frames):
        gone = int(i>=hit)
        assert (f['object'],f['gone'],f['score'],f['pending'],f['radar'])==(1-gone,gone,100*gone,max(0,3-(i-hit)) if gone else 0,6-3*gone)
    assert sorted(records('PATCH',2))==sorted([[0,16596],[16,16596],[8,16596],[24,16595],[32,16595],[40,16595]])
    assert all(not f['retained'] for f in frames[hit:hit+2])
    if direction != 'south':
        assert any(f['retained'] for f in frames[hit+2:hit+12])
    assert any(f['direction']==(heading^2) for f in frames[hit:hit+18])
    assert {(0,0),(544,1120)} <= {(f['vx'],f['vy']) for f in frames}
    assert {f['surface'] for f in frames[hit:]}==set(range(4))
    assert abs(frames[-1]['x']-412)<12 and abs(frames[-1]['y']-772)<12
    result = dict(surface=frames[hit]['surface'], sha256=build['sha256'], intervals=len(frames)-1, hit=hit,
                  peak_active=max(map(active_cycles,frames)), minimum_wait=min(f['cycles']['wait'] for f in frames[2:]),
                  pickup_cycles=[f['pickup_cycles'] for f in frames[hit:hit+4]])
    print(out.name,result,flush=True)
    assert all(0 < f['pickup_cycles'] <= 512 for f in frames)
    assert result['minimum_wait']>=767
    result['pixels']=verify_pixels(frames,out)
    print(result['pixels'])
    (out/'report.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approach',choices=APPROACHES)
    args=parser.parse_args()
    for direction in ([args.approach] if args.approach else APPROACHES):
        run(direction)
