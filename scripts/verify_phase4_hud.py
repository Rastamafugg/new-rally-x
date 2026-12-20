"""Real H-key transitions and full-buffer HUD compositing pixel oracle."""
import json
import os
from pathlib import Path
import subprocess

from compile_scroll_demo import OUT, vehicle, load_hud, hud_parts
from round_text import _tiled_anchors, _glyph_bytes


def verify_position(cell=22):
    actor_offset=4 if cell==22 else -12
    # Change counts after each theme switch to exercise old per-buffer saves.
    lives={20:(3,1,2),24:(3,5,4),22:(3,3,3)}[cell]
    build=json.loads((OUT/'build.json').read_text())
    folder=OUT/'hud'/str(cell); folder.mkdir(parents=True,exist_ok=True)
    debug=folder/'hud.cmd'
    commands=[]
    for epoch in range(3):
        for owner in range(2):
            prefix=folder/f'epoch{epoch}_{owner}'
            actions=['do temp0=b@ffa2']
            for page in range(8):
                actions += [f'do b@ffa2=b@6+{page}',f'save "{prefix}_{page}.raw",4000,2000']
            actions += ['do b@ffa2=temp0',f'save "{prefix}_meta.raw",0,100',
                        f'save "{prefix}_owner.raw",b000,1000','g']
            theme=0 if epoch==1 else 1
            commands.append(f'bp {build["symbols"]["flip_end"]:x},b@76=={owner}&&b@15f=={epoch}&&b@20=={theme},'+'{'+ ';'.join(actions)+'}')
    debug.write_text('\n'.join(commands)+'\ng\n')
    lua=r'''
local m=manager:machine()
for line in io.lines("DEBUG") do m:debugger():command(line) end
local mem=m.devices[":maincpu"].spaces["program"]
local h=m:ioport().ports[":row1"]:field(1)
local function b(a) return mem:read_u8(a) end
local function w(a,v) mem:write_u8(a,v) end
local age=0 local started=false
emu.register_frame_done(function()
 if not started then
  if b(0x10c)~=0x7e or b(7)~=1 or b(0x3c8)~=0 then return end
  assert(b(0x20)==1,"boot theme is not Dark")
  w(0x15f,0) started=true
  local old=b(0xffa2)
  for page=48,50 do
   w(0xffa2,page)
   local f=assert(io.open("FOLDER/terrain_"..page..".raw","wb"))
   local t={} for i=0,8191 do t[#t+1]=string.char(b(0x4000+i)) end
   f:write(table.concat(t)) f:close()
  end
  w(0xffa2,old)
 end
 age=age+1
 w(0x30b,0) w(0x30c,255) w(0x382,1)
 local x=CELL*24+OFFSET local y=49*24+4
 w(0x1400,x>>8) w(0x1401,x&255) w(0x1402,y>>8) w(0x1403,y&255)
 w(0x1404,0) w(0x1405,0) w(0x140b,0)
 -- Pin the test cloud beyond the normal eviction window at the HUD's far edge.
 w(0x1470,255) w(0x1471,CELL) w(0x1472,49)
 h:set_value(((age>=80 and age<88) or (age>=240 and age<248)) and 1 or 0)
 if age==70 then
  assert(b(0x20)==1) m.screens[":rgb"]:snapshot("OUT/shot_hud_dark.png")
 end
 if age==100 then assert(b(0x20)==0,"H did not select Light") w(0x306,LIGHT_LIVES) end
 if age==150 then w(0x15f,1) end
 if age==220 then m.screens[":rgb"]:snapshot("OUT/shot_hud_light.png") end
 if age==270 then assert(b(0x20)==1,"H did not restore Dark") w(0x306,DARK_LIVES) end
 if age==310 then w(0x15f,2) end
 if age>=350 then print("HUD_TOGGLE_PASS") m:exit() end
end)
'''.replace('DEBUG',str(debug)).replace('FOLDER',str(folder)).replace('OUT',str(OUT)).replace('CELL',str(cell)).replace('OFFSET',str(actor_offset))
    lua=lua.replace('LIGHT_LIVES',str(lives[1])).replace('DARK_LIVES',str(lives[2]))
    script=folder/'hud.lua'; script.write_text(lua)
    cmd=['mame','coco3','-ext','games_master','-cart',str(OUT.parent/'nrallyx-phase4.rom'),
         '-ramsize','512K','-video','none','-sound','none','-nothrottle','-seconds_to_run','30',
         '-debug','-debugger','none','-log','-autoboot_script',str(script),'-autoboot_delay','0',
         '-snapview','RGB','-nosnapbilinear','-noreadconfig','-rompath',os.environ.get('MAME_ROMPATH',str(Path.home()/'mame/roms'))]
    with (folder/'mame.log').open('w') as log:
        subprocess.run(cmd,cwd=folder,env=dict(os.environ,SDL_VIDEODRIVER='dummy'),stdout=log,stderr=subprocess.STDOUT,timeout=120,check=True)
    log=(folder/'mame.log').read_text()
    assert '[LUA ERROR]' not in log and 'HUD_TOGGLE_PASS' in log,log[-1800:]
    terrain=b''.join((folder/f'terrain_{p}.raw').read_bytes() for p in range(48,51))
    patterns=(OUT/'tile_patterns.bin').read_bytes()
    entries,_=load_hud()
    anchors=_tiled_anchors()
    car=hud_parts().crop((0,0,16,16))
    fields=((anchors[0],('0',40)),(anchors[2],('01',0)))
    result={'themes':['Dark','Light','Dark'],'buffers':{},'screenshots':['shot_hud_dark.png','shot_hud_light.png']}
    for epoch in range(3):
        for owner in range(2):
            prefix=folder/f'epoch{epoch}_{owner}'
            meta=prefix.with_name(prefix.name+'_meta.raw').read_bytes()
            state=prefix.with_name(prefix.name+'_owner.raw').read_bytes()
            actual=b''.join(prefix.with_name(prefix.name+f'_{page}.raw').read_bytes() for page in range(8))
            word=lambda data,index:int.from_bytes(data[index:index+2],'big')
            vx,vy,bias=word(meta,0x35),word(meta,0x37),word(meta,0x77)
            expected=bytearray(160*225)
            for y in range(225):
                wy=vy+y
                for x in range(160):
                    wx=vx//2+x
                    tile=terrain[(wy//8)*128+wx//4]//2
                    expected[y*160+x]=patterns[tile*32+(wy%8)*4+wx%4]
            light=epoch==1
            limit=160 if light else 112
            smoke=(OUT/'cloud.bin').read_bytes()
            smoke_x=(cell*24-vx)//2
            for y in range(24):
                for x in range(12):
                    if 0<=smoke_x+x<limit:
                        expected[(76+y)*160+smoke_x+x]=smoke[y*12+x]
            def sprite(body,x,y,direction):
                for dy,row in enumerate(vehicle(body,direction)):
                    for dx,color in enumerate(row):
                        if color is None: continue
                        px=x+dx
                        if not 0<=px<2*limit: continue
                        offset=(y+dy)*160+px//2
                        if px%2: expected[offset]=(expected[offset]&240)|color
                        else: expected[offset]=(expected[offset]&15)|(color<<4)
            sprite(1,meta[0x41],meta[0x40],meta[0x42])
            sprite(2,cell*24+actor_offset-vx,80,0)
            if not light:
                for y in range(225): expected[y*160+112:(y+1)*160]=bytes(48)
            remap=lambda value:6 if value==15 else 12 if value==3 else value
            for y,x,value in entries:
                if light: value=16*remap(value>>4)+remap(value&15)
                expected[y*160+112+x]=value
            ignored=set()
            spare_count=lives[epoch]-1
            assert state[0xa07]==spare_count,(epoch,owner,'reserves',state[0xa07],spare_count)
            car_x,car_y,_=anchors[1]
            for i in range(spare_count):
                for dy in range(16):
                    for dx in range(16):
                        if not car.getpixel((dx,dy))[3]: continue
                        px=car_x+i*16+dx
                        offset=(car_y+dy)*160+112+px//2
                        shift=0 if px%2 else 4
                        expected[offset]=(expected[offset]&~(15<<shift))|((12 if light else 3)<<shift)
            for (anchor_x,anchor_y,_),digits in fields:
                text,advance=digits
                for digit,char in enumerate(text):
                    for dy,words in enumerate(_glyph_bytes(char,6 if light else 15)):
                        for wi,(mask_a,ink_a,mask_b,ink_b) in enumerate(words):
                            for bi,(mask,ink) in enumerate(((mask_a,ink_a),(mask_b,ink_b))):
                                x=112+(anchor_x+advance+8*digit)//2+2*wi+bi
                                offset=(anchor_y+dy)*160+x
                                expected[offset]=(expected[offset]&mask)|ink
            for y in range(104,112):
                ignored.update(range(y*160,y*160+112))
            for x in range(22): expected[52*160+116+x]=0xcc if light else 0x33
            # Dynamic radar saves contain exact physical coordinates of each dot.
            marker_end=word(state,12)-0xb000
            for offset in range(0x996,marker_end,4):
                dot_y=(state[offset]-meta[1])&255
                dot_x=(state[offset+1]-meta[0])&255
                for y in (dot_y,dot_y+1): ignored.add(y*160+dot_x)
            compared=0
            for y in range(225):
                start=(meta[1]+y)*256+meta[0]+bias
                for x in range(160):
                    i=y*160+x
                    if i in ignored: continue
                    got=actual[start+x]
                    assert got==expected[i],(epoch,owner,x,y,hex(got),hex(expected[i]))
                    compared+=2
            for (anchor_x,anchor_y,_),digits in fields:
                text,advance=digits
                for digit,char in enumerate(text):
                    for dy,words in enumerate(_glyph_bytes(char,6 if light else 15)):
                        for wi,(mask_a,ink_a,mask_b,ink_b) in enumerate(words):
                            for bi,(mask,ink) in enumerate(((mask_a,ink_a),(mask_b,ink_b))):
                                x=112+(anchor_x+advance+8*digit)//2+2*wi+bi
                                y=anchor_y+dy
                                got=actual[(meta[1]+y)*256+meta[0]+bias+x]
                                assert got & (255-mask)==ink,(epoch,owner,'text contrast',x,y,got,mask,ink)
            result['buffers'][f'{epoch}:{owner}']={'compared_pixels':compared,'reserve_cars':spare_count,
                'excluded_pixels':len(ignored)*2,'mismatched_pixels':0}
    result['passed']=True
    (folder/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def verify():
    # A partly clipped car/cloud at each edge, plus a fully covered actor.
    result={'positions':{str(cell):verify_position(cell) for cell in (20,24,22)}}
    result['passed']=all(case['passed'] for case in result['positions'].values())
    (OUT/'hud'/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    print(json.dumps(verify(),indent=2))
