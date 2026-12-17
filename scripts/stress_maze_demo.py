"""Measure the maze demo with forced cars or the standalone capacity ROM."""
import argparse
from collections import Counter, deque
import hashlib
import json
import os
from pathlib import Path
import subprocess

from compile_scroll_demo import ROOT, OUT, FULL, CAPACITY
from maze_trace import read_frames, write_markers
from analyze_six_cars import analyze


def path(graph, start, goal):
    queue = deque([start])
    parents = {start: None}
    while queue:
        node = queue.popleft()
        if node == goal:
            break
        for d, (mask, delta) in enumerate(zip((2,8,1,4), (1,32,-1,-32)), 1):
            dest = node + delta
            if graph[node] & mask and dest not in parents:
                parents[dest] = node, d
                queue.append(dest)
    turns = {}
    while goal != start:
        goal, direction = parents[goal]
        turns[goal] = direction
    return turns


def run(load, mixed, reverse, options=0):
    assert FULL
    rom = ROOT/'build'/f'nrallyx-{OUT.name}.rom'
    manifest = json.loads((OUT/'build.json').read_text())
    assert manifest['sha256'] == hashlib.sha256(rom.read_bytes()).hexdigest()
    sym = manifest['symbols']
    out = OUT.parent / (f'six-cars-{load}' + ('-mixed' if mixed else '') + ('-reverse' if reverse else ''))
    if CAPACITY:
        from capacity_checks import markers, verify
        out = OUT / (('combined','audio','pickup','actors')[options] + ('-reverse' if reverse else '')
                     + (f'-{load}' if load else ''))
    out.mkdir(exist_ok=True)
    graph = (OUT/'roads.bin').read_bytes()
    corners = [55*32, 31, 55*32+31, 0]
    points = [30*32+16] + (corners[::-1] if reverse else corners)
    legs = [path(graph,a,b) for a,b in zip(points,points[1:])]
    routes = ','.join('{' + ','.join(f'[{k}]={v}' for k,v in leg.items()) + '}' for leg in legs)
    # Force projected positions, leaving route simulation and radar intact.
    # Default to odd X and left-facing sprites for expensive masked writes.
    positions = (0x1010,0x20a0,0x5840,0x9878,0xc0b0)
    offset = '(b@7&1f)' if mixed else '((b@7&1f)|1)'
    writes = f'temp0={offset};' + ';'.join(f'w@{0x43+i*3:x}={p:x}+temp0' for i,p in enumerate(positions))
    extra = [f'bp {sym["choose_surface"]:x},1,{{{writes};g}}']
    if not mixed:
        extra.append(f'bp {sym["stream_edges"]:x},1,{{b@45=2;b@48=2;b@4b=2;b@4e=2;b@51=2;g}}')
    debug = write_markers(out,sym,markers(sym,options) if CAPACITY else extra)
    patch = ''
    if load:
        # Replace JSR choose_surface with JSR stub only in emulated RAM.
        # LDX immediate (3), LEAX -1,X / BNE (5+3), JMP extended (4).
        addr = sym['runtime_end']
        stub = bytes([0x8e]) + (load//8).to_bytes(2,'big') + bytes.fromhex('301f26fc7e') + sym['choose_surface'].to_bytes(2,'big')
        assert addr+len(stub) <= 0x4000
        call = sym['sprite_restore_start']-5
        patch = f"""
   assert(mem:read_u8({call})==0xbd and mem:read_u16({call+1})=={sym['choose_surface']})
   for i,v in ipairs({{{','.join(map(str,stub))}}}) do mem:write_u8({addr}-1+i,v) end
   mem:write_u16({call+1},{addr})
"""
    lua = out/'drive.lua'
    capture = f"""
 n=n+1
 if (n>=10 and n<=90 and n%2==0) or n%91==0 then
   print(string.format("STAMP %d %d",n,mem:read_u8(7)))
   m.screens[":rgb"]:snapshot(string.format("{out}/sample_%04d.png",n))
 end
""" if CAPACITY else ''
    lua.write_text(f"""
local m=manager:machine()
for line in io.lines("{debug}") do m:debugger():command(line) end
local p=m:ioport().ports
local keys={{p[":row0"]:field(0x10),p[":row2"]:field(8),p[":row3"]:field(0x20),p[":row3"]:field(8)}}
local routes={{{routes}}}
local goals={{{','.join(map(str,points[1:]))}}}
local delta={{1,32,-1,-32}}
local leg=0
local n=0
local mem=m.devices[":maincpu"].spaces["program"]
emu.register_frame_done(function()
 if leg==0 then
   if mem:read_u8(0x10c)~=0x7e or mem:read_u8(7)~=1 then return end
   leg=1
   {patch}
 end
 local cell=mem:read_u8(0x39)+32*mem:read_u8(0x3a)
 if mem:read_u8(0x3c)>0 then cell=cell+delta[mem:read_u8(0x3b)+1] end
 if cell==goals[leg] and mem:read_u8(0x3c)==0 then
   if leg==#goals then
     print("ROUTE COMPLETE")
     m:exit()
   else
     leg=leg+1
   end
 end
 local action=routes[leg][cell] or (mem:read_u8(0x3b)+1)
 for k,key in ipairs(keys) do key:set_value(k==action and 1 or 0) end
 {capture}
end)
""")
    cmd = ['mame','coco3','-ext','games_master','-cart',str(rom),'-ramsize','512K',
           '-video','none','-sound','none','-nothrottle','-seconds_to_run','85','-debug',
           '-debugger','none','-log','-autoboot_script',str(lua),'-autoboot_delay','0',
           '-snapview','RGB','-nosnapbilinear','-noreadconfig','-rompath',os.environ.get('MAME_ROMPATH',str(Path.home()/'mame/roms'))]
    with (out/'maze.log').open('w') as log:
        subprocess.run(cmd,cwd=out,env=dict(os.environ,SDL_VIDEODRIVER='dummy'),
                       stdout=log,stderr=subprocess.STDOUT,timeout=110,check=True)
    frames = read_frames(out)
    (out/'trace.json').write_text(json.dumps(frames))
    assert len(frames)>100 and all(f['visible']==6 for f in frames)
    if not CAPACITY:
        for f in frames:
            offset = (f['tick']-1)&31
            if not mixed:
                offset |= 1
            assert all(f[f'car{i}']==p+offset for i,p in enumerate(positions,1))
    assert not any(f['mode'] or f['step_mode'] or f['refill'] for f in frames)
    fields = Counter(round((b['clock']-a['clock'])/29982) for a,b in zip(frames,frames[1:]))
    assert "ROUTE COMPLETE" in (out/'maze.log').read_text()
    assert {(0,1120),(544,0),(544,1120),(0,0)} <= {(f['vx'],f['vy']) for f in frames}
    report,_ = analyze(frames,out/'trace.json')
    if CAPACITY:
        report['capacity'] = verify(frames,out,options,reverse)
    report.update(rom_sha256=manifest['sha256'], injected_cycles=load+7 if load else 0,
                  mixed=mixed, reverse=reverse, legs=[len(r) for r in legs])
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(out, len(frames),fields,report['peak_active'],report['minimum_wait'])
    return set(fields)=={2}


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.set_defaults(cycles=0,mixed=False,case='combined')
    if CAPACITY:
        parser.add_argument('--case', choices=['combined','audio','pickup','actors'])
        parser.add_argument('--cycles',type=int,default=0,help='additional synthetic work per frame')
    else:
        parser.add_argument('cycles',type=int,nargs='?',default=0)
        parser.add_argument('--mixed',action='store_true')
    parser.add_argument('--reverse',action='store_true')
    args=parser.parse_args()
    if not 0 <= args.cycles <= 20000 or args.cycles % 8:
        parser.error('Use a multiple of eight between 0 and 20000')
    options = ('combined','audio','pickup','actors').index(args.case)
    raise SystemExit(0 if run(args.cycles,args.mixed,args.reverse,options) else 1)
