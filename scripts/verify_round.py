"""MAME keyboard replays for the Round 1 cartridge."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from PIL import Image
from analyze_six_cars import active_cycles, rounded_fields
from compile_scroll_demo import OUT, FLAGS, ROUND
from maze_trace import read_frames, values, write_markers
from stress_maze_demo import path
from verify_scroll_demo import verify_xroar

MODES = ('clear','loss','lucky-last','fuel','bonus')
FIXTURE_TYPE = {
    'clear': 'earned',
    'loss': 'earned',
    'lucky-last': 'earned',
    'fuel': 'forced RAM fixture (fuel=10, subfuel=0)',
    'bonus': 'forced RAM fixture (score=19900)',
}
ACTIVE_BUDGET = 59964
ORDER = [0,9,1,2,8,3,4,5,6,7]


def driver(mode,out,debug):
    graph=(OUT/'roads.bin').read_bytes()
    ids=[x+32*y for x,y in FLAGS]
    order=ORDER if mode!='lucky-last' else [i for i in ORDER if i!=8]+[8]
    # Recompute the next leg on a retry from the starting cell. A table
    # indexed by flag count permits real pickups only, with no teleport.
    start=15+32*50
    steps=[]
    if mode == 'fuel':
        wps = [15+32*50, 2+32*50, 2+32*5, 29+32*5, 29+32*50]
        steps = ['{' + ','.join(f'[{n}]={a}' for n, a in path(bytearray(graph), wps[i], wps[(i+1)%len(wps)]).items()) + '}'
                 for i in range(len(wps))]
    else:
        for i,k in enumerate(order):
            g=bytearray(graph)
            if mode=='lucky-last' and k!=8:
                for node in range(len(g)):
                    for mask,delta in zip((2,8,1,4),(1,32,-1,-32)):
                        if node+delta==ids[8]:
                            g[node]&=~mask
            route=path(g,ids[order[i-1]] if i else start,ids[k])
            steps.append('{'+','.join(f'[{n}]={a}' for n,a in route.items())+'}')
    # Only these deliberately forced scenarios modify gameplay RAM.
    patch={'fuel':'mem:write_u8(0x308,10) mem:write_u8(0x313,0)',
           'bonus':'mem:write_u8(0x301,1) mem:write_u8(0x302,9) mem:write_u8(0x303,9)'}.get(mode,'')
    return f"""
local m=manager:machine()
for line in io.lines("{debug}") do m:debugger():command(line) end
local p=m:ioport().ports
local keys={{p[":row0"]:field(0x10),p[":row2"]:field(8),p[":row3"]:field(0x20),p[":row3"]:field(8)}}
local space=p[":row3"]:field(0x80)
local mem=m.devices[":maincpu"].spaces["program"]
local function b(a) return mem:read_u8(a) end
local legs={{{','.join(steps)}}}
local delta={{1,32,-1,-32}}
local started=false
local n,age,last,tail,wp=0,0,-1,0,1
local wps={{1602,162,189,1629,1615}}
local mode="{mode}"
emu.register_frame_done(function()
 if not started then
    if b(0x10c)~=0x7e or b(7)~=1 then return end
    started=true
    {patch}
 end
 n=n+1
 local state=b(0x30b)
 local remaining=b(0x309)
 if state==1 then age=age+1 end
 local cell=b(0x39)+32*b(0x3a)
 if b(0x3c)>0 then cell=cell+delta[b(0x3b)+1] end
 local action=0
 if mode=="loss" then
    action=4
 elseif mode=="fuel" then
    if cell==wps[wp] then wp=(wp % #wps) + 1 end
    local route=legs[wp]
    if route then action=route[cell] or b(0x3b)+1 end
 else
    local route=legs[11-remaining]
    if route then action=route[cell] or b(0x3b)+1 end
 end
 for k,key in ipairs(keys) do key:set_value(k==action and 1 or 0) end
 local smoke=(mode=="fuel" and ((age>=5 and age<10) or (age>=305 and age<310) or (age>=360 and age<365))) or (mode~="loss" and mode~="fuel" and (age%310>=5 and age%310<10))
 space:set_value((n>=14 and n<18 or smoke) and 1 or 0)
 if state~=last or (n%90==0) or b(0x30a)>0 or tail==5 or tail==42 then
    print(string.format("STAMP %d %d %d",n,b(7),state))
    m.screens[":rgb"]:snapshot(string.format("{out}/sample_%04d.png",n))
 end
 last=state
 if state==4 or state==5 or (mode=="bonus" and remaining<10) or (mode=="fuel" and ((b(0x308)==0 and (b(0x30e)*256+b(0x30f))<=192) or age>=1500)) then
    tail=tail+1
    if tail>=48 then print("DONE") m:exit() end
 end
 if age>4000 then m:exit() end
end)
"""


def run(mode):
    assert ROUND
    build=json.loads((OUT/'build.json').read_text())
    rom=OUT.parent/'nrallyx-round1.rom'
    assert hashlib.sha256(rom.read_bytes()).hexdigest()==build['sha256']
    out=OUT/mode
    out.mkdir(exist_ok=True)
    values.update(state='b@30b',event='b@30a',lives='b@306',level='b@307',remaining='b@309',
                  tank='b@308',used='b@313',stun='b@325',speed='w@30e',rx='w@320',ry='w@322',
                  ordinal='b@310',factor='b@311',grace='b@30d',burst='b@339',repair='b@334')
    for i in range(6):
        values[f'digit{i}']=f'b@{768+i:x}'
    for i in range(10):
        values[f'flag{i}']=f'b@{864+i:x}'
    debug=write_markers(out,build['symbols'])
    lua=out/'drive.lua'
    lua.write_text(driver(mode,out,debug))
    cmd=['mame','coco3','-ext','games_master','-cart',str(rom),'-ramsize','512K',
         '-video','none','-sound','none','-nothrottle','-seconds_to_run','85','-debug',
         '-debugger','none','-log','-autoboot_script',str(lua),'-autoboot_delay','0',
         '-snapview','RGB','-nosnapbilinear','-noreadconfig','-rompath',os.environ.get('MAME_ROMPATH',str(Path.home()/'mame/roms'))]
    with (out/'maze.log').open('w') as stream:
        subprocess.run(cmd,cwd=out,env=dict(os.environ,SDL_VIDEODRIVER='dummy'),
                       stdout=stream,stderr=subprocess.STDOUT,timeout=160,check=True)
    frames=read_frames(out,branch_cycles=5,min_visible=0)
    for f in frames:
        f['score']=sum(f.pop(f'digit{i}')*10**(5-i) for i in range(6))
        f['fuel']=f['tank']*10-f['used']
    (out/'trace.json').write_text(json.dumps(frames))
    print(mode,len(frames),flush=True)
    for i,f in enumerate(frames):
        if i==0 or f['event'] or f['state']!=frames[i-1]['state']:
            print(i,*(f[k] for k in ('state','event','remaining','lives','score','fuel','cx','cy','stun')))
    if frames:
        active=[b for a,b in zip(frames,frames[1:]) if b['state']==1]
        peak=max(map(active_cycles,active),default=0)
        misses=sum(rounded_fields(b['clock']-a['clock'])!=2 for a,b in zip(frames,frames[1:]) if b['state']==1)
        print('last',frames[-1]['state'],frames[-1]['cx'],frames[-1]['cy'],'peak',peak,'misses',misses,
              f'[{FIXTURE_TYPE[mode]}]')
    assert_mode(mode, frames, out)


def _has_white(img, x0, y0, x1, y1):
    crop = img.crop((x0, y0, x1, y1))
    return (255, 255, 255) in crop.getdata()


def verify_screenshots(mode, out):
    stamps = []
    for line in (out / 'maze.log').read_text().splitlines():
        if line.startswith('STAMP '):
            _, n, tick, state = line.split()
            stamps.append((int(n), int(tick), int(state)))
    assert stamps, f'{mode}: no screenshot stamps recorded'
    # Verify HUD score and round/lives white text on the final steady frame.
    last_n, _, last_state = stamps[-1]
    last_img = Image.open(out / f'sample_{last_n:04d}.png').convert('RGB')
    assert _has_white(last_img, 448, 0, 640, 60), f'{mode}: missing white HUD score text in sample_{last_n:04d}.png'
    assert _has_white(last_img, 448, 180, 640, 240), f'{mode}: missing white HUD lives/round text in sample_{last_n:04d}.png'
    if mode in ('clear', 'lucky-last'):
        assert last_state == 5, f'{mode}: expected final screenshot in state 5, got {last_state}'
        assert _has_white(last_img, 168, 104, 280, 128), f'{mode}: missing ROUND 2 banner in sample_{last_n:04d}.png'
    if mode == 'clear':
        ready = [n for n, _, st in stamps if n > 1 and st == 1][0]
        ready_img = Image.open(out / f'sample_{ready:04d}.png').convert('RGB')
        assert _has_white(ready_img, 184, 104, 264, 128), f'{mode}: missing READY banner in sample_{ready:04d}.png'
        active_mid = [n for n, _, st in stamps if st == 1 and n >= 180]
        assert active_mid, f'{mode}: missing active-play screenshot'
        mid_img = Image.open(out / f'sample_{active_mid[0]:04d}.png').convert('RGB')
        assert not _has_white(mid_img, 184, 104, 200, 128), f'{mode}: stale banner pixels in active play sample_{active_mid[0]:04d}.png'
    if mode == 'loss':
        assert last_state == 4, f'{mode}: expected final screenshot in state 4, got {last_state}'
        assert _has_white(last_img, 152, 104, 296, 128), f'{mode}: missing GAME OVER banner in sample_{last_n:04d}.png'


def assert_mode(mode, frames, out):
    assert frames, f'{mode}: empty trace'
    active = [b for a, b in zip(frames, frames[1:]) if b['state'] == 1]
    assert active, f'{mode}: never entered active play (state == 1)'
    peak = max(map(active_cycles, active))
    misses = sum(rounded_fields(b['clock'] - a['clock']) != 2 for a, b in zip(frames, frames[1:]) if b['state'] == 1)
    assert misses == 0, f'{mode}: {misses} missed 2-field deadlines during active play'
    assert peak <= ACTIVE_BUDGET, f'{mode}: peak active cycles {peak} exceeds {ACTIVE_BUDGET}'
    assert frames[0]['state'] == 0 and frames[0]['level'] == 1 and frames[0]['lives'] == 3 and frames[0]['remaining'] == 10

    if mode == 'clear':
        tallies = [f for f in frames if f['state'] == 3]
        assert any(f['remaining'] == 5 for f in tallies), 'clear: missing non-final lucky tally (remaining=5)'
        final_tally = [f for f in tallies if f['remaining'] == 0]
        assert final_tally and final_tally[-1]['fuel'] <= 6 and final_tally[-1]['fuel'] < final_tally[0]['fuel'], (
            'clear: final tally did not drain fuel to completion')
        r2 = [f for f in frames if f['state'] == 5]
        assert r2 and r2[-1]['level'] == 2 and r2[-1]['lives'] == 3, 'clear: failed to reach state=5 (ROUND 2, level=2)'
        assert frames[-1]['state'] == 5 and frames[-1]['remaining'] == 10
    elif mode == 'lucky-last':
        tallies = [f for f in frames if f['state'] == 3]
        assert tallies and all(f['remaining'] == 0 for f in tallies), 'lucky-last: unexpected tally before final flag'
        assert tallies[-1]['fuel'] <= 6 and tallies[-1]['fuel'] < tallies[0]['fuel'], (
            'lucky-last: final tally did not drain fuel to completion')
        r2 = [f for f in frames if f['state'] == 5]
        assert r2 and r2[-1]['level'] == 2 and r2[-1]['lives'] == 3, 'lucky-last: failed to reach state=5 (ROUND 2, level=2)'
    elif mode == 'fuel':
        assert frames[0]['fuel'] == 100, f'fuel: expected forced start fuel=100, got {frames[0]["fuel"]}'
        empty = [f for f in frames if f['state'] == 1 and f['fuel'] == 0]
        assert empty, 'fuel: never reached fuel == 0'
        speeds = [f['speed'] for f in empty]
        assert speeds[0] == 544 and speeds[-1] == 192, f'fuel: speed decay {speeds[0]} -> {speeds[-1]} did not reach 192 (0x00C0)'
        assert all(b <= a for a, b in zip(speeds, speeds[1:])), 'fuel: speed increased while fuel == 0'
        assert all(f['lives'] == 3 for f in frames), 'fuel: lost a life before completing speed decay'
    elif mode == 'loss':
        assert any(f['remaining'] == 9 and f['score'] == 100 for f in frames), 'loss: did not collect 1 flag before crashing'
        crashes = [b['lives'] for a, b in zip(frames, frames[1:]) if a['state'] == 1 and b['state'] == 2]
        assert crashes == [2, 1, 0], f'loss: expected 3-life loss sequence [2, 1, 0], got {crashes}'
        retries = [b for a, b in zip(frames, frames[1:]) if a['state'] == 2 and b['state'] == 0]
        assert len(retries) == 2 and all(r['remaining'] == 9 for r in retries), 'loss: retries did not preserve remaining=9'
        assert frames[-1]['state'] == 4 and frames[-1]['lives'] == 0 and frames[-1]['remaining'] == 9, 'loss: did not end in state=4 (GAME OVER)'
    elif mode == 'bonus':
        assert frames[0]['score'] == 19900 and frames[0]['lives'] == 3, 'bonus: expected forced start score=19900, lives=3'
        assert frames[-1]['score'] == 20000 and frames[-1]['lives'] == 4 and frames[-1]['remaining'] == 9, (
            f'bonus: expected score=20000, lives=4, remaining=9, got {frames[-1]}')

    verify_screenshots(mode, out)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('modes',nargs='*')
    args=parser.parse_args()
    selected = args.modes or MODES
    for mode in selected:
        assert mode in MODES
        run(mode)
    if not args.modes:
        symbols = json.loads((OUT / 'build.json').read_text())['symbols']
        snapshot_bytes = verify_xroar(symbols, 'round1-run')
        print(f'xroar-random-ram: PASS (six buffer flips, {snapshot_bytes} byte snapshot)')
