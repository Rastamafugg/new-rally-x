"""Phase 4 emulation fixtures and source-backed asset assertions.

Forced-state fixtures are labeled separately from earned keyboard play.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import tempfile
from collections import deque
from compile_scroll_demo import OUT,PHASE4,ROOT
from phase4_assets import MAZES,ROUNDS,SPEEDS,graph,reachable,selection,place
from maze_trace import values,write_markers,read_frames
from analyze_six_cars import active_cycles,rounded_fields
from verify_scroll_demo import verify_xroar

def host_checks():
    assert len(ROUNDS)==19 and len(SPEEDS)==21
    assert all(len(record)==8 for record in SPEEDS)
    assert all(offset%8==0 and offset+8<=8*len(SPEEDS)
               for record in ROUNDS for offset in record[5:8])
    assert (OUT/'phase4_maps.bin').stat().st_size==4*256
    assert (OUT/'phase4_rounds.bin').read_bytes()==b''.join(ROUNDS)
    for n in (1,3,4,5,16,17,19,20,21,22,23,24,99):
        maze,diff=selection(n)
        assert maze==((n-1)//4)%4
        assert diff==(n if n<20 else 16+(n-20)%4)
    for m in MAZES:
        seen=reachable(m['layout']['rows'])
        assert all(c!='.' or x+32*y in seen for y,r in enumerate(m['layout']['rows']) for x,c in enumerate(r))
    for maze in range(4):
        seen=reachable(MAZES[maze]['layout']['rows'])
        for seed in range(1,65):
            flags,rocks,_=place(maze,12,seed)
            assert all(x+32*y in seen for x,y in flags)
    return {'seeded_host_cases':256,'maze_bytes':1024,'round_records':19,'speed_records':21,
            'all_speed_offsets_in_bounds':True,'all_open_roads_reachable':True}

def script(out,debug,mode,snapdir=None):
    return r'''
local m=manager:machine()
local builtin_assert=assert
local function assert(condition,...)
 if not condition then m:exit() end
 return builtin_assert(condition,...)
end
for line in io.lines("DEBUG") do m:debugger():command(line) end
local mem=m.devices[":maincpu"].spaces["program"]
local p=m:ioport().ports
local keys={p[":row0"]:field(0x10),p[":row2"]:field(8),p[":row3"]:field(0x20),p[":row3"]:field(8)}
local space=p[":row3"]:field(0x80)
local two=p[":row4"]:field(4)
local function b(a) return mem:read_u8(a) end
local function w(a,v) mem:write_u8(a,v) end
local function word(a) return b(a)*256+b(a+1) end
local function bytes(a,n) local t={} for i=0,n-1 do t[#t+1]=b(a+i) end return table.concat(t,",") end
local function road()
 local old=b(0xffa2) w(0xffa2,51)
 local t={} for i=0,1791 do t[#t+1]=b(0x5900+i) end
 w(0xffa2,old) return t
end
local function check_objects(tag)
 local f=assert(io.open("@@OUT@@/phase4_objects.bin","rb"))
 local recipes=f:read("*a") f:close()
 local old=b(0xffa2)
 for i=0,9+b(0x385) do
  local a=i<10 and 0x3ac+2*i or 0x394+2*(i-10)
  local kind=i<10 and b(0x360+i) or 3
  if i<10 and kind==3 then kind=4 end
  local x,y=b(a)*3,b(a+1)*3
  for dy=0,2 do
   w(0xffa2,48+(y+dy)//64)
   for dx=0,2 do
    local got=b(0x4000+((y+dy)%64)*128+x+dx)
    local want=recipes:byte(kind*9+dy*3+dx+1)
    assert(got==want,string.format("object %s index=%d tile=%d,%d got=%d expected=%d",tag,i,x+dx,y+dy,got,want))
   end
  end
 end
 w(0xffa2,old)
end
local function dump(tag)
 if tag=="boot" or tag:match("^round") or tag:match("^clear%-") or tag=="p1-return" then check_objects(tag) end
 local g=road()
 local old=b(0xffa5) w(0xffa5,62+b(0x76))
 local markers=(word(0xb00c)-0xb996)/4
 w(0xffa5,old)
 print("RECEIPT "..tag.." "..bytes(0x300,256).." FLAGS "..bytes(0x1100,330).." GRAPH "..table.concat(g,",").." RIVALS "..bytes(0x1400,112).." MARKERS "..markers)
end
local delta={1,32,-1,-32}
local function steer(target)
 local g=road()
 local start=b(0x39)+32*b(0x3a)
 if b(0x3c)>0 then start=start+delta[b(0x3b)+1] end
 if start==target then return b(0x3b)+1 end
 local q={target} local head=1 local dirs={} local seen={[target]=true}
 while head<=#q do
  local n=q[head] head=head+1
  for d,bit in ipairs({2,8,1,4}) do
   if (g[n+1]&bit)~=0 then
    local next=n+delta[d]
    if not seen[next] then
     seen[next]=true dirs[next]=((d+1)%4)+1 q[#q+1]=next
    end
   end
  end
 end
 return dirs[start] or b(0x3b)+1
end
local n,age,stage,wait,last=0,0,0,0,-1
local targetrounds={3,4,5,9,16,17,19,20,21,22,23}
local mode="MODE"
local axis=@@AXIS@@
local started=false
local diagshot=false
local clipcases={{15,49,12,24},{10,49,2,24},{20,49,2,24},{15,45,12,4},{15,55,12,5},{10,45,2,4},{20,55,2,5}}
if mode=="smoke-hit" then clipcases={{15,48,12,24}} end
local savedfx={}
local car_background={}
local oracle_frames=0
local smoke_oracle_frames=0
local resume_x,resume_y=nil,nil
local unhit_started=false
local unhit_seen={}
local shared_started=false
local covered={}
local irq_vector_samples={}
local lasttick,stalled=nil,0
local fuelvalues,tiers,smokeseen={}, {}, false
local expected_code={}
local terrain_map={}
local terrain_patterns=nil
local cloud_pattern=nil
local impact_pattern=nil
local effect_edge_coverage={}
local origin_owners={}
local function rawfile(name)
 local f=io.open("@@SNAP@@/"..name,"rb")
 if not f then return nil end
 local result=f:read("*a") f:close() return result
end
local last_remaining=nil
local panel_tick=nil
local panel_checks=0
local function check_panel()
 local meta=rawfile("panel_meta.raw")
 if not meta or meta:byte(8)==panel_tick then return end
 panel_tick=meta:byte(8)
 local pages={}
 for i=0,8 do pages[#pages+1]=assert(rawfile("panel"..i..".raw")) end
 local data=table.concat(pages)
 local bias=meta:byte(0x78)*256+meta:byte(0x79)
 for y=0,224 do
  local start=(meta:byte(2)+y)*256+meta:byte(1)+bias+113
  local col=data:sub(start,start+47):find("[^%z]")
  if col then
   m:exit()
   error(string.format("Dark mask tick=%d y=%d byte=%d value=%02x",panel_tick,y,col-1,data:byte(start+col-1)))
  end
 end
 panel_checks=panel_checks+1
end
local clear_orders={{0,1,2,3,4,5,6,7,8,9},{9,8,7,6,5,4,3,2,1,0},{8,3,9,0,6,2,7,1,5,4}}
local clear_seeds={0xace1,0x1357,0xbeef}
local clear_case=1
local clear_seen={}
local clear_tiers={}
local clear_smoke=false
local function load_terrain_map()
 terrain_map={}
 local old=b(0xffa2)
 for page=48,50 do
  w(0xffa2,page)
  for i=0,8191 do terrain_map[#terrain_map+1]=b(0x4000+i) end
 end
 w(0xffa2,old)
end
local function maze_oracle()
 if last_remaining~=b(0x309) then last_remaining=b(0x309) load_terrain_map() end
 for owner=0,1 do
  local meta=rawfile("before_meta_"..owner..".raw")
  if meta and (not car_background[owner] or meta:byte(8)~=car_background[owner].meta:byte(8)) then
   local before={}
   for i=0,8 do before[#before+1]=assert(rawfile("before_"..owner.."_"..i..".raw")) end
   before=table.concat(before)
   local vx=meta:byte(0x36)*256+meta:byte(0x37)
   local vy=meta:byte(0x38)*256+meta:byte(0x39)
   local bias=meta:byte(0x78)*256+meta:byte(0x79)
   if mode=="effects" then
    for slot=0,2 do
     local address=0x1470+3*slot
     if meta:byte(address+1)>0 then
      local left=meta:byte(address+2)*12-vx//2
      local limit=meta:byte(0x21)==0 and 160 or 112
      local shape=left>=limit and "hidden" or (left>limit-12 and "clipped" or "full")
      effect_edge_coverage[owner..":"..slot..":"..shape]=true
     end
    end
   end
   for y=0,224 do
    if meta:byte(8)>2 or y<104 or y>=112 then
     for x=0,(meta:byte(0x21)==0 and 159 or 111) do
      local wx=vx//2+x local wy=vy+y
      local tile=terrain_map[(wy//8)*128+wx//4+1]//2
      local expected=terrain_patterns:byte(tile*32+(wy%8)*4+wx%4+1)
      if mode=="effects" then
       for slot=0,11 do
        local address=0x1470+3*slot
        if meta:byte(address+1)>0 then
         local fx=meta:byte(address+2)*12 local fy=meta:byte(address+3)*24
         if wx>=fx and wx<fx+12 and wy>=fy and wy<fy+24 then
          expected=cloud_pattern:byte((wy-fy)*12+wx-fx+1)
         end
        end
       end
       if meta:byte(0x30c)==2 then
        local fx=(meta:byte(0x32)*256+meta:byte(0x33)-4)//2
        local fy=meta:byte(0x34)*256+meta:byte(0x35)-4
        if wx>=fx and wx<fx+12 and wy>=fy and wy<fy+24 then
         expected=impact_pattern:byte((wy-fy)*12+wx-fx+1)
        end
       end
      end
      local offset=(meta:byte(2)+y)*256+meta:byte(1)+bias+x+1
      assert(offset>=1 and offset<=#before,"terrain snapshot offset out of bounds: "..offset)
      if before:byte(offset)~=expected then
      local pc=m.devices[":maincpu"].state["PC"].value
      local msg=string.format("terrain/effect mismatch owner=%d age=%d pc=%04x tick=%d meta_tick=%d cx=%d cy=%d prog=%d x=%d y=%d wx=%d wy=%d vx=%d vy=%d tile=%d got=%02x exp=%02x",owner,age,pc,b(7),meta:byte(8),b(0x39),b(0x3a),b(0x3c),x,y,wx,wy,vx,vy,tile,before:byte(offset),expected)
      print(msg) m:exit() error(msg)
     end
     end
    end
   end
   if mode=="upward" and vx==0 and vy==0 then
    assert(terrain_patterns:byte((terrain_map[1]//2)*32+1)==0x88,"Maze 1 origin is not road tile="..terrain_map[1].." pattern="..terrain_patterns:byte((terrain_map[1]//2)*32+1).." age="..age.." stage="..stage)
    origin_owners[owner]=true
   end
   car_background[owner]={meta=meta}
   oracle_frames=oracle_frames+1
  end
 end
end
local function car_oracle()
 for owner=0,1 do
  local meta=rawfile("before_meta_"..owner..".raw")
  if meta and (not car_background[owner] or meta:byte(8)~=car_background[owner].meta:byte(8)) then
   local previous=car_background[owner]
   if previous then
    local after={}
    for i=0,8 do after[#after+1]=assert(rawfile("after_"..owner.."_"..i..".raw")) end
    after=table.concat(after)
    local d=previous.meta
    local bias=d:byte(0x78)*256+d:byte(0x79)
    for car=0,5 do
     local y=d:byte(0x41+3*car)
     local x=d:byte(0x42+3*car)
     if y~=255 then
      covered[owner..":"..(car==0 and "player" or "rival")..":"..d:byte(0x43+3*car)..":"..(x%2)]=true
      local start=(y+d:byte(2))*256+(x//2)+d:byte(1)+bias
      for row=0,15 do for col=0,8 do
       local offset=start+row*256+col+1
       assert(after:byte(offset)==previous.data:byte(offset),"stale car pixel owner "..owner.." car "..car.." offset "..offset.." tick "..d:byte(8))
      end end
     end
    end
    oracle_frames=oracle_frames+1
   end
   local before={}
   for i=0,8 do before[#before+1]=assert(rawfile("before_"..owner.."_"..i..".raw")) end
   before=table.concat(before)
   local vx=meta:byte(0x36)*256+meta:byte(0x37)
   local vy=meta:byte(0x38)*256+meta:byte(0x39)
   local bias=meta:byte(0x78)*256+meta:byte(0x79)
   if mode=="effects" then
    for slot=0,2 do
     local address=0x1470+3*slot
     if meta:byte(address+1)>0 then
      local left=meta:byte(address+2)*12-vx//2
      local limit=meta:byte(0x21)==0 and 160 or 112
      local shape=left>=limit and "hidden" or (left>limit-12 and "clipped" or "full")
      effect_edge_coverage[owner..":"..slot..":"..shape]=true
     end
    end
   end
   for y=0,224 do
    -- READY occupies rows 104..111; every other road byte is terrain.
    if y<104 or y>=112 then for x=0,111 do
     local wx=vx//2+x local wy=vy+y
     local tile=terrain_map[(wy//8)*128+wx//4+1]//2
     local expected=terrain_patterns:byte(tile*32+(wy%8)*4+wx%4+1)
     local offset=(meta:byte(2)+y)*256+meta:byte(1)+bias+x+1
     assert(before:byte(offset)==expected,"terrain mismatch owner "..owner.." x "..x.." y "..y)
    end end
   end
   car_background[owner]={meta=meta,data=before}
  end
 end
end
local function checkfx(capture)
 local old2,old3,old4=b(0xffa2),b(0xffa3),b(0xffa4)
 w(0xffa4,59)
 for owner=0,1 do
  local r=0x8000+owner*0x1000
  if capture then
   assert(b(r+292)==1,"missing clipped effect owner "..owner)
   local c=clipcases[stage]
   assert(b(r+2)==c[3] and b(r+3)==c[4],"wrong clip dimensions")
   savedfx[owner]={page=b(r+293),addr=word(r+294),width=b(r+2),height=b(r+3),data={}}
   for i=0,c[3]*c[4]-1 do savedfx[owner].data[i+1]=b(r+4+i) end
  else
   assert(b(r+292)==0,"effect remains active after erasure")
   local s=savedfx[owner]
   w(0xffa2,s.page) w(0xffa3,s.page+1)
   for y=0,s.height-1 do
    for x=0,s.width-1 do
     local got=b(s.addr+256*y+x)
     local exp=s.data[y*s.width+x+1]
     if got~=exp then
      local row={} for rx=0,s.width-1 do row[#row+1]=string.format("%02x",b(s.addr+256*y+rx)) end
      local srow={} w(0xffa4,59) for rx=0,s.width-1 do srow[#srow+1]=string.format("%02x",b(0x8000+owner*0x1000+4+y*s.width+rx)) end
      w(0xffa4,52+owner) local oc5=b(0x9000+0x100+864+15) w(0xffa4,59)
      local msg=string.format("stale effect pixel owner=%d case=%d tick=%d cur_own=%d spage=%d saddr=%04x oc5=%d csy=%d,%d,%d,%d,%d,%d rx=%d ry=%d x=%d y=%d got=%02x exp=%02x b292=%d row=%s save=%s",owner,stage,b(7),b(0x76),s.page,s.addr,oc5,b(0x40),b(0x43),b(0x46),b(0x49),b(0x4c),b(0x4f),word(0x1400),word(0x1402),x,y,got,exp,b(0x8000+owner*0x1000+292),table.concat(row," "),table.concat(srow," "))
      print(msg) m:exit() error(msg)
     end
    end
   end
  end
 end
 w(0xffa2,old2) w(0xffa3,old3) w(0xffa4,old4)
end
local function check_smoke_visible()
 local f=assert(io.open("@@OUT@@/cloud.bin","rb")) local cloud=f:read("*a") f:close()
 for owner=0,1 do
  local record=rawfile("smoke_record_"..owner..".raw")
  local pixels=rawfile("smoke_pixels_"..owner..".raw")
  local stun=rawfile("smoke_stun_"..owner..".raw")
  if not record or not pixels or not stun or stun:byte(1)==0 then return end
  if record:byte(597)==1 then unhit_seen[owner]=true end
  if unhit_seen[owner] and b(0x1473)==0 and record:byte(597)==0 then
   assert(record:byte(598)==record:byte(294),"unhit cloud snapshot page differs")
   local unhit_address=record:byte(599)*256+record:byte(600)-0x4000
   for y=0,23 do for x=0,11 do
    assert(pixels:byte(unhit_address+256*y+x+1)==record:byte(309+y*12+x),"unhit smoke failed to erase")
   end end
  end
  assert(record:byte(293)==1,"smoke save disappeared during stun owner="..owner)
  assert(record:byte(3)==12 and record:byte(4)==24,"stunned smoke is not 24x24")
  local address=record:byte(295)*256+record:byte(296)-0x4000
  for y=0,23 do for x=0,11 do
   -- The centered spinning car covers only the middle 16x16 pixels.
   if y<4 or y>=20 or x<2 or x>=10 then
    assert(pixels:byte(address+256*y+x+1)==cloud:byte(y*12+x+1),"smoke border erased during stun owner="..owner.." x="..x.." y="..y.." got="..pixels:byte(address+256*y+x+1).." exp="..cloud:byte(y*12+x+1).." player="..bytes(0x31,8).." actor="..bytes(0x1400,12).." age="..age)
   end
  end end
 end
 smoke_oracle_frames=smoke_oracle_frames+1
 if smoke_oracle_frames==40 then
  assert(unhit_seen[0] and unhit_seen[1] and b(0x1473)==1,"stationary cloud lost")
  w(0x1474,0) -- Move that patch outside the backing window to test eviction.
 end
 if smoke_oracle_frames>=2 and not unhit_started then
  w(0x1473,1) w(0x1474,18) w(0x1475,48) unhit_started=true
 end
end
emu.register_frame_done(function()
 if not started then
  if b(0x10c)~=0x7e or b(7)~=1 or b(0x3c8)~=0 then return end
  local old=b(0xffa2)
  for _,page in ipairs({60,61,62,63}) do
   local f=assert(io.open("@@OUT@@/code_page_"..page..".raw","rb"))
   local expected=f:read("*a") f:close() w(0xffa2,page)
   expected_code[page]=expected
   for i=0,(page>=62 and 4095 or 8191) do
    if b(0x4000+i)~=expected:byte(i+1) then m:exit() error("boot code page mismatch "..page.." offset "..i.." got "..b(0x4000+i).." expected "..expected:byte(i+1).." MMU "..bytes(0xffa0,8).." BANK "..b(0xff40)) end
   end
  end
  w(0xffa2,old)
  if mode=="turns" or mode=="upward" or mode=="horizontal" or mode=="vertical" or mode=="effects" then
   local f=assert(io.open("@@OUT@@/tile_patterns.bin","rb")) terrain_patterns=f:read("*a") f:close()
   load_terrain_map()
   if mode=="effects" then
    local f=assert(io.open("@@OUT@@/cloud.bin","rb")) cloud_pattern=f:read("*a") f:close()
    f=assert(io.open("@@OUT@@/impact.bin","rb")) impact_pattern=f:read("*a") f:close()
   end
  end
  print("SPRITE_BOOT_PASS")
  started=true dump("boot")
  for i=0,15 do w(0x1f00+i,0xa5) end
  local mapped=b(0xffa4)
  for page=52,53 do
   w(0xffa4,page)
   for i=0,15 do w(0x90f0+i,0xa6) w(0x94f0+i,0xa6) end
  end
  w(0xffa4,mapped)
 end
 n=n+1
 if mode=="turns" then car_oracle() end
 if (mode=="upward" or mode=="horizontal" or mode=="vertical" or mode=="effects") and stage>=1 and age>=20 then maze_oracle() end
 local state=b(0x30b)
 local action=0
 space:set_value(0) two:set_value(0)
 if mode=="turns" then
  age=age+1
  w(0x30b,0) w(0x30c,255)
  w(0x3b,(age//16)%4)
  local shift=(age//64)%2
  local x=60+shift+2*((age//128)%2)
  w(0x31,x>>8) w(0x32,x&255)
  for i=0,0 do
   local a=0x1400+16*i
   local rx=x+32 local ry=word(0x33)
   w(a,rx>>8) w(a+1,rx&255) w(a+2,ry>>8) w(a+3,ry&255)
   w(a+4,(age//16)%4) w(a+5,0)
  end
  if age>=800 then
   for owner=0,1 do for _,actor in ipairs({"player","rival"}) do for pose=0,11 do for shift=0,1 do
    assert(covered[owner..":"..actor..":"..pose..":"..shift],"missing pose/alignment owner "..owner.." "..actor.." "..pose.." "..shift)
   end end end end
   print("CAR_ORACLE_PASS "..oracle_frames.." COVERAGE 96") dump("turns-end") print("DONE") m:exit()
  end
 elseif mode=="horizontal" or mode=="vertical" then
  if mode=="horizontal" and age>10 and b(0x20)~=0 then check_panel() end
  if stage==0 then
   w(0x39,axis[1]) w(0x3a,axis[2]) w(0x3b,mode=="horizontal" and 0 or 1) w(0x3c,0)
   local x=axis[1]*24+4 local y=axis[2]*24+4
   w(0x31,x>>8) w(0x32,x&255) w(0x33,y>>8) w(0x34,y&255)
   w(0x30b,1) w(0x337,1) stage=1
  end
  age=age+1 w(0x30d,255)
  local target=stage==1 and axis[3]+32*axis[4] or axis[1]+32*axis[2]
  if b(0x39)+32*b(0x3a)==target and b(0x3c)==0 then stage=3-stage end
  action=steer(stage==1 and axis[3]+32*axis[4] or axis[1]+32*axis[2])
  if age>=1200 then print("TERRAIN_ORACLE_PASS "..oracle_frames) print("MASK_CHECKS "..panel_checks) dump("axis-end") print("DONE") m:exit() end
 elseif mode=="upward" then
  if stage==0 then
   w(0x39,15) w(0x3a,50) w(0x3b,3) w(0x3c,0)
   local x=15*24+4 local y=50*24+4
   w(0x31,x>>8) w(0x32,x&255) w(0x33,y>>8) w(0x34,y&255)
   w(0x30b,1) w(0x30d,255) w(0x337,1) stage=1
  end
  age=age+1 w(0x30d,255) w(0x308,60)
  action=steer(11+32*5)
  if stage==1 and b(0x39)==11 and b(0x3a)<=5 and b(0x3c)==0 then
   stage=2 age=0
  elseif stage==2 then
   action=steer(0)
   if b(0x39)==0 and b(0x3a)==0 and b(0x3c)==0 then
    stage=3 age=0 w(0x30b,0) w(0x30c,255) action=0
   end
  elseif stage==3 or stage==4 then
   w(0x30b,0) w(0x30c,255) action=0
   if age>=100 and b(0x337)==0 and b(0x140)==0 then
    assert(word(0x35)==0 and word(0x37)==0,"Maze 1 origin camera not clamped")
    assert(origin_owners[0] and origin_owners[1],"Maze 1 origin missing a buffer")
    if stage==3 then
     print("MAZE_NATIVE_ORIGIN_PASS")
     -- Check cold initialization independently of the streamed approach.
     w(0x337,1) stage=4 age=0 origin_owners={}
    else
     print("MAZE_ORIGIN_PASS")
     print("UPWARD_ORACLE_PASS "..oracle_frames) dump("upward-end") print("DONE") m:exit()
    end
   end
  end
 elseif mode=="endurance" then
  local cpu=m.devices[":maincpu"]
  assert(cpu.state["S"].value>=0x1f10 and cpu.state["S"].value<=0x1fff,"stack escaped reserved region")
  local pc=cpu.state["PC"].value
  local executable=(pc>=0x2000 and pc<0xfe00) or (pc>=0x10c and pc<0x110) or (pc>=0xfef7 and pc<=0xfefc)
  if not executable then
   -- MAME's video callback can observe the 6809 between the two IRQ
   -- vector reads: PC has vector high byte FE and the saved PC low byte.
   -- Check the complete IRQ frame, then install an execution breakpoint
   -- so actually fetching an opcode at this address still fails the run.
   local s=cpu.state["S"].value
   local saved=word(s+10)
   local vector_read=s<=0x1ff4 and (b(s)&0x80)~=0 and (cpu.state["CC"].value&0x10)~=0
    and b(0xfff8)==0xfe and b(0xfff9)==0xf7 and (pc>>8)==0xfe and (pc&255)==(saved&255)
    and saved>=0x2000 and saved<0xfe00
   assert(vector_read,"PC escaped executable regions "..pc.." S "..s.." CC "..cpu.state["CC"].value.." MMU "..bytes(0xffa0,8).." BANK "..b(0xff40).." ROM_BUSY "..b(0x3c8).." STACK "..bytes(s,12).." CODE "..bytes(pc,8))
   if not irq_vector_samples[pc] then
    print(string.format("IRQ_VECTOR_SAMPLE %04x saved=%04x",pc,saved))
    m:debugger():command(string.format('bp %x,1,{logerror "PC_EXEC_ESCAPE %%d",totalcycles;g}',pc))
    irq_vector_samples[pc]=true
   end
  end
  -- The 512 KiB MMU implements six page bits; upper read bits float.
  assert((b(0xffa0)&63)==56 and (b(0xffa1)&63)==57 and (b(0xffa7)&63)==63,"resident MMU mapping changed: "..bytes(0xffa0,8))
  for i=0,15 do assert(b(0x1f00+i)==0xa5,"stack guard overwritten") end
  local mapped=b(0xffa4)
  for page=52,53 do
   w(0xffa4,page)
   for i=0,15 do assert(b(0x90f0+i)==0xa6 and b(0x94f0+i)==0xa6,"car save overflow") end
  end
  if n%120==0 and b(0x3c8)==0 then
   for page=62,63 do
    w(0xffa4,page)
    for i=0,4095 do assert(b(0x8000+i)==expected_code[page]:byte(i+1),"eraser code changed page "..page.." offset "..i.." got "..b(0x8000+i).." expected "..expected_code[page]:byte(i+1).." MMU "..bytes(0xffa0,8).." BANK "..b(0xff40)) end
   end
  end
  w(0xffa4,mapped)
  if b(7)==lasttick and state==1 then stalled=stalled+1 else stalled=0 end
  assert(stalled<8,"CPU stopped rendering while video continued") lasttick=b(7)
  if state==0 or state==5 then space:set_value(1) end
  if state==1 then
   age=age+1 w(0x30d,255)
   fuelvalues[b(0x308)]=true tiers[b(0x391)]=true
   if b(0x1470)>0 or b(0x1473)>0 or b(0x1476)>0 then smokeseen=true end
   local target=stage==2 and 14 or 0
   if b(0x309)==10 then
    for i=0,9 do
     if b(0x360+i)~=0 then target=b(0x3ac+2*i)+32*b(0x3ad+2*i) break end
    end
   else
    if stage==0 then stage=1 end
    target=stage==2 and 14 or 0
    if b(0x39)+32*b(0x3a)==target and b(0x3c)==0 then stage=3-stage target=stage==2 and 14 or 0 end
   end
   action=steer(target)
   if age%180==20 then space:set_value(1) end
  end
  if age>=2800 and tiers[0] and tiers[1] and tiers[2] and smokeseen then
   local count=0 for _ in pairs(fuelvalues) do count=count+1 end
   assert(count>=3 and smokeseen,"fuel/smoke not exercised")
   dump("endurance-end") print("CPU "..m.devices[":maincpu"].state["PC"].value.." S "..m.devices[":maincpu"].state["S"].value.." MMU "..bytes(0xffa0,8))
   print("ENDURANCE_PASS "..age)
   print("DONE") m:exit()
  end
 elseif mode=="rounds" then
  if stage==0 then
   stage=1 w(0x307,targetrounds[stage]-1) w(0x30b,3) w(0x30c,0) w(0x309,0) w(0x314,0)
  elseif state==5 and wait==0 then
   dump("round"..b(0x307)) wait=1
  elseif wait>0 then
   wait=wait+1
   if wait>12 then
    stage=stage+1
    if stage>#targetrounds then print("DONE") m:exit() return end
    w(0x307,targetrounds[stage]-1) w(0x30b,3) w(0x30c,0) w(0x309,0) w(0x314,0) wait=0
   end
  end
 elseif mode=="challenge" then
  if stage==0 then
   w(0x307,2) w(0x30b,3) w(0x30c,0) w(0x309,0) w(0x314,0) stage=1
  elseif stage==1 and state==5 then
   dump("challenge-start") w(0x30b,1) w(0x30d,255) stage=2
  elseif stage==2 then
   age=age+1
   w(0x30d,255)
   action=steer(2+32*5)
   if age==200 then dump("challenge-still") w(0x308,1) stage=3 end
  elseif stage==3 then
   age=age+1 w(0x30d,255) action=steer(29+32*50)
   if age==260 then dump("challenge-wake") print("DONE") m:exit() end
  end
 elseif mode=="full-clear" then
  local cpu=m.devices[":maincpu"]
  assert(cpu.state["S"].value>=0x1f10 and cpu.state["S"].value<=0x1fff,"full-clear stack escaped")
  for i=0,15 do assert(b(0x1f00+i)==0xa5,"full-clear stack guard") end
  assert((b(0xffa0)&63)==56 and (b(0xffa1)&63)==57 and (b(0xffa7)&63)==63,"full-clear resident MMU changed")
  if b(7)==lasttick and state==1 and stage==2 and b(0x337)==0 and b(0x140)==0 then stalled=stalled+1 else stalled=0 end
  if stalled>=120 then
   print("FULL_CLEAR_STALL PC "..cpu.state["PC"].value.." S "..cpu.state["S"].value.." REMAINING "..b(0x309).." PREFIX "..b(0xa1).." SPAN "..b(0x7e))
   m:exit() error("full-clear rendering stalled")
  end
  lasttick=b(7)
  if stage==0 then
   w(0x38d,clear_seeds[clear_case]>>8) w(0x38e,clear_seeds[clear_case]&255)
   w(0x307,0) w(0x30b,3) w(0x30c,0) w(0x309,0) w(0x314,0)
   stage=1
  elseif stage==1 and state==5 and b(0x337)==0 and b(0x140)==0 then
   dump("clear-start-"..clear_case)
   -- Cross 20,000 through real flag awards, including digit carry.
   for i,v in ipairs({0,1,9,9,0,0}) do w(0x2ff+i,v) end
   w(0x319,0) w(0x306,3) w(0x30b,1)
   stage=2 last_remaining=10
  elseif stage==2 then
   w(0x30d,255) -- Collision immunity; movement and awards remain native.
   age=age+1
   if state==1 then
    clear_tiers[b(0x391)]=true
    if b(0x1470)>0 or b(0x1473)>0 or b(0x1476)>0 then clear_smoke=true end
    for i=0,5 do assert(b(0x300+i)<=9,"full-clear score digit out of range") end
    for _,i in ipairs(clear_orders[clear_case]) do
     if b(0x360+i)~=0 then action=steer(b(0x3ac+2*i)+32*b(0x3ad+2*i)) break end
    end
    if age%180==20 then space:set_value(1) end
   end
   local remaining=b(0x309)
   if remaining~=last_remaining then
    assert(remaining==last_remaining-1,"full-clear skipped flag count")
    clear_seen[remaining]=true dump("clear-"..clear_case.."-"..remaining)
    -- Force only the timer boundary at the two late-level counts.
    -- The native tick selects the next tier and speed table entry.
    if remaining==2 or remaining==1 then
     w(0x38f,31) w(0x390,b(0x384)-1)
    end
    last_remaining=remaining
   end
   if remaining==0 then
    assert(b(0x306)==4 and (b(0x319)&1)==1,"20,000 extra life missing or repeated")
    assert(clear_seen[1] and clear_seen[2],"late-level states missing")
    clear_case=clear_case+1 stage=3
   end
  elseif stage==3 and state==5 and b(0x337)==0 and b(0x140)==0 then
   if clear_case>3 then
    assert(clear_tiers[0] and clear_tiers[1] and clear_tiers[2],"full-clear elapsed tiers missing")
    assert(clear_smoke,"full-clear smoke missing")
    print("FULL_CLEAR_PASS 3 30") print("DONE") m:exit() return
   end
   stage=0 clear_seen={}
  end
 elseif mode=="earned" then
  if state==0 or state==5 then space:set_value(1) end
  if state==1 then
   age=age+1
   for i=0,9 do
    if b(0x360+i)~=0 then action=steer(b(0x3ac+2*i)+32*b(0x3ad+2*i)) break end
   end
  end
  if b(0x309)<=9 then dump("earned-flag") print("DONE") m:exit() end
 elseif mode=="ownership" then
  if stage<=1 and state==0 then two:set_value(1) stage=1 end
  if stage==1 and b(0x38c)==2 and state==1 then stage=2 end
  if stage==2 or stage==4 then
   if state==0 then space:set_value(1) end
   if state==1 then
    w(0x30d,255)
    for i=0,9 do if b(0x360+i)~=0 then action=steer(b(0x3ac+2*i)+32*b(0x3ad+2*i)) break end end
    if b(0x309)<=9 then
     dump(stage==2 and "p1-earned" or "p2-earned")
     -- Force collision state only after an earned pickup.
     w(0x306,b(0x306)-1) w(0x30b,2) w(0x30c,1) stage=stage+1
    end
   end
  elseif stage==3 and b(0x38b)==1 and state==0 and b(0x337)==0 and b(0x140)==0 then dump("p2-turn") stage=4
  elseif stage==5 and b(0x38b)==0 and state==0 and b(0x337)==0 and b(0x140)==0 then dump("p1-return") print("DONE") m:exit() end
 elseif mode=="clipping" or mode=="smoke-hit" then
  -- Keep the player below the contact patch. Right is a closed exit at
  -- (15,50); allowing its previous Up request covers the smoke border.
  if mode=="smoke-hit" then
   w(0x2f,2) w(9,1) w(0x3c,0) w(0x39,15) w(0x3a,50)
   w(0x31,1) w(0x32,108) w(0x33,4) w(0x34,180)
  end
  w(0x30c,255)
  if stage==0 then stage=1 age=0 end
  age=age+1
  local c=clipcases[stage] or clipcases[1]
  if age==8 then w(0x1470,mode=="smoke-hit" and 50 or 200) w(0x1471,c[1]) w(0x1472,c[2]) end
  if age==16 then
   checkfx(true)
   if mode=="smoke-hit" then
    space:set_value(1) w(0x30d,255) w(0x337,1) w(0x382,1) w(0x308,60)
    local x=c[1]*24+4 local y=c[2]*24+4
    w(0x1400,x>>8) w(0x1401,x&255) w(0x1402,y>>8) w(0x1403,y&255)
    w(0x1405,0) w(0x1406,c[1]) w(0x1407,c[2]) w(0x1408,0)
   else w(0x1470,0) end
  end
  if mode=="smoke-hit" then
   w(0x30d,255)
   if age==20 then
    assert(b(0x1470)>0 and b(0x1405)>0,"rival did not enter spin or smoke cleared early")
    stage=2 wait=0
   elseif stage==2 then
    if b(0x1405)>0 then
     -- A later rival must not postpone the first actor's patch erase.
     if b(0x1405)<=24 and not shared_started then
      w(0x382,2)
      w(0x1410,1) w(0x1411,108) w(0x1412,4) w(0x1413,132)
      w(0x1414,3) w(0x1415,80) w(0x1416,15) w(0x1417,48) w(0x1418,0)
      shared_started=true
     end
     assert(b(0x1470)>0,"smoke expired while rival still spinning")
     check_smoke_visible()
    else
     assert(b(0x1470)==0,"smoke remained active after rival finished spinning")
     if wait==0 then
      assert(shared_started and b(0x1415)>0,"shared rival was not still stunned at first release")
      print("SHARED_SMOKE_RELEASE_PASS "..b(0x1415))
      wait=b(7) resume_x=word(0x1400) resume_y=word(0x1402)
     end
     if (b(7)-wait)%256>=3 then
      if resume_x then
       assert(b(0x1405)==0 and (word(0x1400)~=resume_x or word(0x1402)~=resume_y),"rival failed to resume after smoke")
       w(0x382,1) resume_x=nil
      end
      w(0x1400,0) w(0x1401,0) w(0x1402,0) w(0x1403,0)
     end
     if (b(7)-wait)%256>=10 then
      assert(unhit_seen[0] and unhit_seen[1] and b(0x1473)==0,"unhit smoke eviction not exercised on both buffers")
      checkfx(false) print("SMOKE_HIT_PASS "..smoke_oracle_frames) print("CLIP_PASS 1")
      print("UNHIT_SMOKE_PASS")
      dump("clipping-erased") print("DONE") m:exit()
     end
    end
   end
  elseif age==24 then
   checkfx(false) print("CLIP_PASS "..stage)
   stage=stage+1 age=0
   if stage>#clipcases then dump("clipping-erased") print("DONE") m:exit() end
  end
 elseif mode=="effects" then
  if stage==0 then
   for i=0,2 do
    w(0x1470+3*i,255) w(0x1471+3*i,b(0x20)==0 and 24 or 20) w(0x1472+3*i,47+i)
   end
   stage=3 age=0
  elseif stage==3 then
   age=age+1 w(0x30b,0) w(0x30c,255)
   local x=340+4*((age//8)%13)
   w(0x31,x>>8) w(0x32,x&255)
   if b(0x20)~=0 then check_panel() end
   if age>=224 then
    for owner=0,1 do for slot=0,2 do for _,shape in ipairs({"hidden","clipped","full"}) do
     assert(effect_edge_coverage[owner..":"..slot..":"..shape],"missing three-cloud edge coverage "..owner..":"..slot..":"..shape)
    end end end
    print("THREE_CLOUD_EDGE_PASS 18")
    for i=0,2 do w(0x1470+3*i,0) end
    w(0x31,1) w(0x32,108) stage=4 age=0
   end
  elseif stage==4 then
   age=age+1 w(0x30b,0) w(0x30c,255)
   if age>=24 then stage=1 age=0 w(0x30b,1) end
  elseif stage==1 then
   age=age+1 w(0x30d,255) action=steer(2+32*5)
   if age==4 then
    local x=word(0x31)+24 local y=word(0x33)
    w(0x1400,x>>8) w(0x1401,x&255) w(0x1402,y>>8) w(0x1403,y&255)
    w(0x1405,136)
   end
   for i=0,2 do
    if age==12+24*i then
     w(0x1470+3*i,200) w(0x1471+3*i,b(0x39)) w(0x1472+3*i,b(0x3a))
    end
   end
   if age==42 then m.screens[":rgb"]:snapshot("@@OUT@@/shot_smoke_24x24.png") end
   if age==80 then
    for i=0,2 do w(0x1470+3*i,0) end
   end
   if age==110 then dump("effects-erased") end
   if age==140 then
    local rx=word(0x31) local ry=word(0x33)
    w(0x1400,rx>>8) w(0x1401,rx&255) w(0x1402,ry>>8) w(0x1403,ry&255)
    w(0x1405,0)
    w(0x30d,0) stage=2 age=0
   end
  elseif stage==2 then
   age=age+1
   if age==12 then
    assert(state==2 and b(0x40)==255 and b(0x4f)==255,"colliding cars remained visible")
    assert(b(0x140c)==1,"rival did not trigger the impact")
    m.screens[":rgb"]:snapshot("@@OUT@@/shot_crash_24x24.png")
    m.screens[":rgb"]:snapshot("@@OUT@@/shot_crash_enemy.png")
   end
   if age==16 then w(0x30c,1) end
   if age>20 and state==0 then print("TERRAIN_ORACLE_PASS "..oracle_frames) print("MASK_CHECKS "..panel_checks) dump("effects-retry") print("DONE") m:exit() end
  end
  if stage==1 and not diagshot and (b(0x42)>=4 or b(0x51)>=4) then
   m.screens[":rgb"]:snapshot("@@OUT@@/shot_turn_diag.png") diagshot=true
  end
  if stage==1 and age>=8 and age<=80 and age%2==0 then
   m.screens[":rgb"]:snapshot(string.format("@@OUT@@/effects/diag_%03d.png",age))
  end
 elseif mode=="slots" then
  if stage==0 then w(0x307,2) w(0x30b,3) w(0x30c,0) w(0x309,0) w(0x314,0) stage=1
  elseif stage==1 and state==5 then w(0x30b,1) w(0x30d,255) stage=2
  elseif stage==2 then
   age=age+1 w(0x30d,255)
   for i=0,6 do
    local a=0x1400+16*i
    w(a,b(0x31)) w(a+1,b(0x32)) w(a+2,b(0x33)) w(a+3,b(0x34))
    w(a+6,b(0x39)) w(a+7,b(0x3a)) w(a+8,0)
   end
   for i=0,6 do w(0x1405+16*i,136) end
   if age==80 then dump("slots-full") print("DONE") m:exit() end
  end
 elseif mode=="rocks" then
  if stage==0 then w(0x307,2) w(0x30b,3) w(0x30c,0) w(0x309,0) w(0x314,0) stage=1
  elseif stage==1 and state==5 then
   -- Forced overlap at a real placed rock, not earned driving.
   w(0x30b,1) w(0x30d,0)
   w(0x39,b(0x394)) w(0x3a,b(0x395)) w(0x3c,0)
   w(0x308,1)
   local x=b(0x394)*24+4 local y=b(0x395)*24+4
   w(0x31,x>>8) w(0x32,x&255) w(0x33,y>>8) w(0x34,y&255)
   w(0x1400,x>>8) w(0x1401,x&255) w(0x1402,y>>8) w(0x1403,y&255)
   w(0x1406,b(0x394)) w(0x1407,b(0x395)) w(0x1408,0)
   stage=2
  elseif stage==2 and state==2 then
   wait=wait+1
   if wait==30 then
    m.screens[":rgb"]:snapshot("@@OUT@@/shot_crash_rock.png")
    dump("rock-crash") print("DONE") m:exit()
   end
  end
 end
 for k,key in ipairs(keys) do key:set_value(k==action and 1 or 0) end
 if state~=last then print("STATE "..n.." "..state.." "..b(0x38b).." "..b(0x309)) last=state end
 if n>(mode=="full-clear" and 60000 or 15000) then print("TIMEOUT") dump("timeout") m:exit() end
end)
'''.replace('DEBUG',str(debug)).replace('MODE',mode).replace('@@OUT@@',str(OUT)).replace('@@SNAP@@',str(snapdir or out)).replace('@@AXIS@@',axis_route(mode))


def axis_route(mode):
    rows=MAZES[0]['layout']['rows']
    routes=[]
    vertical=mode=='vertical'
    for fixed in range(32 if vertical else 56):
        start=None
        for moving in range((56 if vertical else 32)+1):
            x,y=(fixed,moving) if vertical else (moving,fixed)
            road=0<=x<32 and 0<=y<56 and rows[y][x]=='.'
            if road and start is None: start=moving
            if not road and start is not None:
                end=moving-1
                routes.append((end-start,(fixed,start,fixed,end) if vertical else (start,fixed,end,fixed)))
                start=None
    return '{'+','.join(map(str,max(routes)[1]))+'}'

def run(mode,theme='dark'):
    values.update(scan_page='b@6')
    build=json.loads((OUT/'build.json').read_text()); out=OUT/(mode if theme=='dark' else 'light/'+mode); out.mkdir(parents=True,exist_ok=True)
    values.update({f'pose{i}':f'b@{0x42+3*i:x}' for i in range(6)})
    values.update(state='b@30b',round='b@307',fuel='b@308',remaining='b@309',player='b@38b',rivals='b@382',rspeed='w@392',slots='b@3c4',overflow='b@3c5',tier='b@391')
    debug=write_markers(out,build['symbols'],[
        f'bp {build["symbols"]["round_invalidate"]:x},x==80,{{logerror "COLD %d",totalcycles;g}}',
        f'bp {build["symbols"]["p4_hud_far"]-0x4000:x},(b@ffa4&3f)==36&&b@30b==1&&b@140==0,'+
        '{logerror "MASK_FAR %d %d %d",totalcycles,w@35,w@37;g}'])
    if mode in ('upward','horizontal','vertical','effects'):
        # HUD code must never write into the decoded map (physical pages 48..50).
        commands=debug.read_text().replace('\ng\n','\n')
        for aperture in range(2,6):
            condition=f'(b@ffa{aperture}&3f)>=30&&(b@ffa{aperture}&3f)<=32&&((b@ffa6&3f)==3a||(b@ffa6&3f)==3c)'
            commands+=f'wp {aperture*0x2000:x},2000,w,{condition},'+'{logerror "HUD_MAP_WRITE %x",pc;g}\n'
        debug.write_text(commands+'\ng\n')
    if mode=='full-clear':
        commands=debug.read_text().replace('\ng\n','\n')
        # The staged tile list has exactly 41 slots. An overlong turn
        # prefix jumps ahead of stage_ids and can stop the renderer.
        commands+=f'\nbp {build["symbols"]["draw_span"]:x},b@7e>29,'+'{logerror "SPAN_OVERFLOW %d",b@7e;g}\ng\n'
        debug.write_text(commands)
    snapshot_directory=tempfile.TemporaryDirectory(prefix='phase4-oracle-')
    snapdir=Path(snapshot_directory.name)
    if mode=='horizontal':
        # A word crossing the third mask aperture can overwrite the first
        # opcode of either owner's eraser at $A000, even between samples.
        commands=debug.read_text().replace('\ng\n','\n')
        commands+='wp a000,1,w,(b@ffa5&3e)==3e&&((b@ffa6&3f)==3a||(b@ffa6&3f)==3c),'
        commands+='{logerror "HUD_ERASER_WRITE %x %x",pc,b@ffa5;g}\ng\n'
        debug.write_text(commands)
    if mode in ('horizontal','effects') and theme=='dark':
        # Sample after the solid mask and before static lettering. A retained
        # panel already contains lettering and must not be compared to black.
        commands=debug.read_text().replace('\ng\n','\n')
        actions=['do temp0=b@ffa2']
        for i in range(9):
            actions += [f'do b@ffa2=b@6+{i}',f'save "{snapdir}/panel{i}.raw",4000,2000']
        actions += ['do b@ffa2=temp0',f'save "{snapdir}/panel_meta.raw",0,100','g']
        commands+=f'bp {build["symbols"]["sparse_draw"]:x},b@b4==0&&b@20!=0,'+'{'+ ';'.join(actions)+'}\ng\n'
        debug.write_text(commands)
    if mode=='smoke-hit':
        commands=debug.read_text().replace('\ng\n','\n')
        for owner in (0,1):
            record=0x8000+owner*0x1000
            actions=['do temp0=b@ffa2','do temp1=b@ffa3','do temp2=b@ffa4','do b@ffa4=3b',
                     f'save "{snapdir}/smoke_record_{owner}.raw",{record:x},260',
                     f'do b@ffa2=b@{record+293:x}','do b@ffa3=b@ffa2+1',
                     f'save "{snapdir}/smoke_pixels_{owner}.raw",4000,4000',
                     f'save "{snapdir}/smoke_stun_{owner}.raw",1405,1',
                     'do b@ffa2=temp0','do b@ffa3=temp1','do b@ffa4=temp2','g']
            commands+=f'\nbp {build["symbols"]["frame_end"]:x},b@76=={owner},'+'{'+ ';'.join(actions)+'}\n'
        import re
        commands=re.sub(r'^bp '+format(build['symbols']['frame_end'],'x')+r',1,.*\n','',commands,flags=re.M)
        # Preserve the stage timestamp when adding the completed-frame capture.
        commands=commands.replace('{do temp0=', '{logerror "STAGE 7 %d",totalcycles;do temp0=')
        debug.write_text(commands+'\ng\n')
    if mode in ('turns','upward','horizontal','vertical','effects'):
        for path in out.glob('*.raw'): path.unlink()
        commands=debug.read_text()
        hooks=(('car_under_hud_start','before'),('hud_erase_start','after')) if mode=='turns' else (('car_under_hud_start','before'),)
        for label,prefix in hooks:
            address=build['symbols'][label]
            for owner in (0,1):
                actions=['do temp0=b@ffa2']
                for i in range(9):
                    actions += [f'do b@ffa2=b@6+{i}',f'save "{snapdir}/{prefix}_{owner}_{i}.raw",4000,2000']
                actions += ['do b@ffa2=temp0',f'save "{snapdir}/{prefix}_meta_{owner}.raw",0,1800','g']
                # Integrate the existing stage marker into the conditional hook.
                stage=6 if prefix=='before' else 2
                if prefix=='after':
                    actions.insert(0,f'logerror "STAGE {stage} %d",totalcycles')
                commands += f'\nbp {address:x},b@76=={owner},'+'{'+ ';'.join(actions)+'}\n'
            import re
            commands=re.sub(r'^bp '+format(address,'x')+r',1,.*\n','',commands,flags=re.M)
        # Install all hooks before releasing the debugger.
        commands=commands.replace('\ng\n','\n')+'\ng\n'
        debug.write_text(commands)
    source=script(out,debug,mode,snapdir)
    if theme=='light':
        (OUT/'light'/'effects').mkdir(parents=True,exist_ok=True)
        source=source.replace('local started=false','local started=false local light_requested=false')
        source=source.replace('if b(0x10c)~=0x7e or b(7)~=1 or b(0x3c8)~=0 then return end', '''if not light_requested then
   if b(0x10c)~=0x7e or b(7)~=1 or b(0x3c8)~=0 then return end
   w(0x20,0) w(0x337,1) light_requested=true return
  end
  if b(7)<3 or b(0x337)~=0 or b(0x140)~=0 or b(0x3c8)~=0 then return end''')
        source=source.replace('{20,49,2,24}','{24,49,2,24}').replace('{20,55,2,5}','{24,55,2,5}')
        source=source.replace(str(OUT)+'/shot_',str(OUT/'light')+'/shot_')
        source=source.replace(str(OUT)+'/effects/diag_',str(OUT/'light')+'/effects/diag_')
    lua=out/'drive.lua'; lua.write_text(source)
    cmd=['mame','coco3','-ext','games_master','-cart',str(OUT.parent/'nrallyx-phase4.rom'),'-ramsize','512K','-video','none','-sound','none','-nothrottle','-seconds_to_run',('1800' if mode=='full-clear' else '360'),'-debug','-debugger','none','-log','-autoboot_script',str(lua),'-autoboot_delay','0','-snapview','RGB','-nosnapbilinear','-noreadconfig','-rompath',os.environ.get('MAME_ROMPATH',str(Path.home()/'mame/roms'))]
    with (out/'mame.log').open('w') as f:
        subprocess.run(cmd,cwd=out,env=dict(os.environ,SDL_VIDEODRIVER='dummy'),stdout=f,stderr=subprocess.STDOUT,timeout=900 if mode=="full-clear" else 300,check=True)
    log=(out/'mame.log').read_text()
    lua_errors=[line for line in log.splitlines() if '[LUA ERROR]' in line]
    assert not lua_errors,'\n'.join(lua_errors[:3])
    assert 'DONE' in log,log[-2500:]
    assert 'SPAN_OVERFLOW' not in (out/'error.log').read_text(),'terrain staging exceeded 41 tiles'
    assert 'MASK_FAR' not in (out/'error.log').read_text(),'warm Dark mask selected a full-panel repair'
    if mode=='horizontal':
        assert 'HUD_ERASER_WRITE' not in (out/'error.log').read_text(),'HUD wrote into owner eraser code'
    assert 'HUD_MAP_WRITE' not in (out/'error.log').read_text(),'HUD overwrote decoded maze tiles'
    assert 'PC_EXEC_ESCAPE' not in (out/'error.log').read_text(),'CPU executed outside its code regions'
    receipts={}
    for line in log.splitlines():
        if line.startswith('RECEIPT '):
            tag=line.split()[1]
            parts=line.split()
            receipts[tag]={'state':list(map(int,parts[2].split(','))),'flags':list(map(int,parts[4].split(','))),'graph':list(map(int,parts[6].split(','))),'rivals':list(map(int,parts[8].split(','))),'radar_markers':float(parts[10])}
    for tag,r in receipts.items():
        s=r['state']; maze=s[0x80]
        assert r['graph']==list(graph(MAZES[maze]['layout']['rows'])),tag
        seen=reachable(MAZES[maze]['layout']['rows'])
        coords=[tuple(s[0xac+2*i:0xae+2*i]) for i in range(10)]
        assert all(x+32*y in seen for x,y in coords),(tag,coords)
        assert len(set(coords))==10,(tag,coords)
    initial=receipts['boot']['state']
    expected_flags,expected_rocks,expected_seed=place(0,0,0xace1)
    assert [tuple(initial[172+2*i:174+2*i]) for i in range(10)]==expected_flags
    assert initial[141]*256+initial[142]==expected_seed
    assertions=['cold-boot placement matches independent LFSR oracle']
    for tag,r in receipts.items():
        s=r['state']; maze,difficulty=selection(s[7])
        assert s[128]==maze and s[129]==difficulty,tag
        assert s[130:138]==list(ROUNDS[difficulty-1]),tag
        coords=[tuple(s[172+2*i:174+2*i]) for i in range(10)]
        rocks=[tuple(s[148+2*i:150+2*i]) for i in range(s[133])]
        for i,(x,y) in enumerate(coords):
            assert all(abs(x-a)>=4 or abs(y-b)>=4 for a,b in coords[:i]),tag
            assert all(abs(x-a)>=3 or abs(y-b)>=3 for a,b in rocks),tag
            assert all(abs(x-a)>=5 or abs(y-b)>=5 for a,b in ((15,0),(15,50))),tag
            assert r['flags'][33*i:33*i+2]==[x,y],tag
        candidates={(p['x'],p['y']) for p in MAZES[maze]['rocks']['candidates']}
        assert len(set(rocks))==len(rocks) and all(p in candidates for p in rocks),tag
        assert all(abs(x-a)>=3 or abs(y-b)>=3 for i,(x,y) in enumerate(rocks) for a,b in rocks[:i]),tag
        blocked={x+32*y for x,y in rocks}
        seen={1615}; todo=deque(seen)
        while todo:
            node=todo.popleft()
            for bit,d in ((2,1),(8,32),(1,-1),(4,-32)):
                if r['graph'][node]&bit and node+d not in seen and node+d not in blocked:
                    seen.add(node+d); todo.append(node+d)
        assert all(x+32*y in seen for x,y in coords),(tag,'rock-blocked reachability')
    assertions += ['exact parameter/maze selection','open-road placement and source separation','runtime road graph matches source','all flags reachable with rocks blocked','flag metadata matches placement']
    if mode=='rounds':
        assert {int(k[5:]) for k in receipts if k.startswith('round')}=={3,4,5,9,16,17,19,20,21,22,23}
        assertions.append('4 to 5, 16 to 17, 19 to 20 and full repeated difficulty sequence')
    elif mode=='challenge':
        first=receipts['challenge-start']; still=receipts['challenge-still']; wake=receipts['challenge-wake']
        assert first['state'][130]==7 and first['state'][138]==1
        assert still['state'][146:148]==[0,0] and still['rivals']==first['rivals']
        assert wake['state'][146:148]==[3,0] and wake['rivals']!=still['rivals']
        assertions += ['seven rivals remain stationary before fuel=1','all rivals wake at elevated speed']
    elif mode=='full-clear':
        assert 'FULL_CLEAR_PASS 3 30' in log
        assert all(f'clear-{case}-{remaining}' in receipts for case in (1,2,3) for remaining in range(10))
        for case,seed in enumerate((0xace1,0x1357,0xbeef),1):
            state=receipts[f'clear-start-{case}']['state']
            expected,_,_=place(0,0,seed)
            assert [tuple(state[172+2*i:174+2*i]) for i in range(10)]==expected
        assertions.append('three seeds/orders; all thirty native pickups; lucky/special tally, late-level states, smoke, score carry and 20,000 extra life')
    elif mode=='earned':
        assert receipts['earned-flag']['state'][9]==9
        assertions.append('earned keyboard flag pickup without gameplay RAM writes')
    elif mode=='ownership':
        p1=receipts['p1-earned']; p2=receipts['p2-earned']; back=receipts['p1-return']
        assert p1['state'][139]==0 and p2['state'][139]==1 and back['state'][139]==0
        assert p1['state'][172:192]!=p2['state'][172:192]
        required=list(range(6))+[7,8,9]+list(range(16,20))+[25]+list(range(96,106))+list(range(128,139))+list(range(141,146))+list(range(148,192))
        assert all(p1['state'][i]==back['state'][i] for i in required)
        assert back['state'][6]==p1['state'][6]-1
        assert p1['flags']==back['flags']
        assertions.append('P1/P2 earned pickups; exact P1 score/round/objects/fuel/elapsed restoration after forced life loss')
    elif mode=='slots':
        s=receipts['slots-full']['state']; actors=receipts['slots-full']['rivals']
        assert s[196]==5 and s[197]==1,('sprite slots/overflow',s[196],s[197])
        assert actors[5*16+10]==0xe0 and actors[5*16+13]==0x32
        assert actors[6*16+10]==0
        assert 17<=receipts['slots-full']['radar_markers']<=18
        assertions.append('six sprite slots; overflow mutates sixth rival and stops before seventh')
    elif mode=='effects':
        proof=OUT if theme=='dark' else OUT/'light'
        assert (proof/'shot_smoke_24x24.png').exists() and (proof/'shot_crash_24x24.png').exists() and (proof/'shot_crash_enemy.png').exists()
        assertions.append('three active clouds, rival stun, expiration and crash/retry')
    elif mode=='clipping':
        assert log.count('CLIP_PASS ')==7
        assertions.append('seven full/edge/corner rectangles restore every saved byte on both video buffers')
    elif mode=='smoke-hit':
        assert 'SMOKE_HIT_PASS' in log and 'CLIP_PASS 1' in log
        assert 'SHARED_SMOKE_RELEASE_PASS' in log and 'UNHIT_SMOKE_PASS' in log
        import re
        assert int(re.search(r'SMOKE_HIT_PASS (\d+)',log).group(1))>=10
        assertions.append('actual rival contact pins cloud for full stun duration and restores every background byte on both buffers when stun==0')
    elif mode=='rocks':
        crashed=receipts['rock-crash']['state']
        assert crashed[6]==2 and crashed[11]==2 and crashed[198]>0
        assert ((OUT if theme=='dark' else OUT/'light')/'shot_crash_rock.png').exists()
        assertions.append('forced real-rock overlap crashes player and knocks rival')
    frames=read_frames(out,branch_cycles=5,min_visible=0)
    if mode=='full-clear':
        late_counts=set()
        for previous,frame in zip(frames,frames[1:]):
            # Awards happen after speed selection. Compare only stable
            # counts/tiers so the pickup tick itself is not misclassified.
            if frame['state']!=1 or previous['state']!=1 or any(
                    frame[key]!=previous[key] for key in ('round','remaining','tier')):
                continue
            _,difficulty=selection(frame['round'])
            offset=ROUNDS[difficulty-1][5+frame['tier']]
            speed=SPEEDS[offset//8]
            word=4 if frame['remaining']<=2 else 0
            expected=int.from_bytes(speed[word:word+2],'little')
            assert frame['rspeed']==expected,('full-clear rival speed',frame['remaining'],frame['tier'],frame['rspeed'],expected)
            if frame['remaining'] in (1,2): late_counts.add(frame['remaining'])
        assert late_counts=={1,2},'full-clear alternate-speed coverage missing'
        assertions.append('stable completed frames use the exact normal/alternate rival speed word, including both late flag counts and elapsed tiers')
    if mode=='turns':
        assert 'COVERAGE 96' in log and 'CAR_ORACLE_PASS ' in log
        assertions.append('all twelve player/rival poses at both pixel alignments on both buffers; exact 16x9-byte footprint restoration')
    if mode=='upward':
        assert 'UPWARD_ORACLE_PASS ' in log
        assert 'MAZE_ORIGIN_PASS' in log and 'MAZE_NATIVE_ORIGIN_PASS' in log,'Maze 1 origin was not checked'
        assertions.append('Maze 1 origin cold fill matches road tile recipes on both buffers, including all 320 Light pixels')
        assertions.append('continuous upward drive from y=50 to y=5 matches canonical pixel oracle on every visible playfield byte of both buffers')
    if mode=='endurance':
        import re
        fields=int(re.search(r'ENDURANCE_PASS (\d+)',log).group(1))
        assert fields>=2700 and len(frames)>1000
        assert receipts['endurance-end']['state'][9]<10
        assertions.append(f'{fields} active video fields; continuing render heartbeat, PC, stack guard, MMU, fuel, smoke, pickups and both elapsed-tier transitions')
    if mode in ('horizontal','vertical','endurance'):
        for frame in frames[3:]:
            expected=max(0,min(544,frame['x']-104)) & ~1
            assert frame['vx']==expected,(mode,'camera origin',frame)
            if 104<=frame['x']<=648:
                assert frame['screen_x']==104,(mode,'horizontal player shimmy',frame)
            assert frame['surface']&2==frame['vx']&2,(mode,'horizontal ring')
            # The requested surface alone cannot detect a stale MMU context
            # left by the last update of the alternate alignment.
            align=(frame['vx']>>1)&1
            row=((frame['vy']>>3)+32*((frame['surface']&1)^align))&63
            assert frame['scan_page']==24*align+(row>>2),(mode,'scanout page',frame)
        if mode=='horizontal':
            assert {0,2} <= {f['direction'] for f in frames}
            assert any(f['vx']&2 for f in frames)
        if mode=='vertical':
            assert {1,3} <= {f['direction'] for f in frames}
        assertions.append('source-backed two-pixel camera quantization and matching dual alignment ring')
    import re
    cold_clocks=list(map(int,re.findall(r'COLD (\d+)',(out/'error.log').read_text())))
    events={i for i,f in enumerate(frames) if f['refill'] or
            any((frames[i-1]['clock'] if i else 0)<clock<=f['clock'] for clock in cold_clocks)}
    moving=[(frames[i-1],frames[i]) for i in range(3,len(frames))
            if not any(j in events for j in range(i-2,i+1))
            and frames[i-1]['state']==frames[i]['state']
            and (frames[i]['state']==1 or mode=='turns')
            and frames[i-1]['round']==frames[i]['round']]
    if mode=='slots':
        poses={f['pose5'] for f in frames if f['state']==1}
        assert set(range(12))<=poses,('missing crowded slot-5 poses',sorted(set(range(12))-poses))
        assertions.append('crowded six-car fixture cycles all twelve arcade poses')
    peaks=max((active_cycles(b) for a,b in moving),default=0)
    misses=[b for a,b in moving if rounded_fields(b['clock']-a['clock'])!=2]
    report={'fixture':'earned keyboard' if mode=='earned' else 'forced round/state fixture; ownership pickups earned', 'frames':len(frames),'peak_active_cycles':peaks if moving else None,'missed_deadlines':len(misses),'passed':len(misses)==0 and peaks<=59964,'assertions':assertions,'receipts':receipts}
    report['cold_or_refill_frames']=sorted(events)
    report['warm_mask_full_repairs']=0
    if mode in ('horizontal','effects') and theme=='dark':
        checks=re.search(r'MASK_CHECKS (\d+)',log)
        assert checks and int(checks.group(1))>0,'no moving Dark panel captures'
        report['moving_panel_snapshots']=int(checks.group(1))
    if mode=='endurance':
        report['irq_vector_samples']=[{'pc':int(pc,16),'saved_pc':int(saved,16)}
            for pc,saved in re.findall(r'IRQ_VECTOR_SAMPLE ([0-9a-f]+) saved=([0-9a-f]+)',log)]
        report['invalid_instruction_fetches']=0
    if mode in ('upward','horizontal','vertical','effects'):
        oracle=re.search(r'(?:TERRAIN|UPWARD)_ORACLE_PASS (\d+)',log)
        assert oracle and int(oracle.group(1))>0,'no terrain snapshots checked'
        report['buffer_oracle_snapshots']=int(oracle.group(1))
        report['mismatched_pixels']=0
    if mode=='effects':
        assert 'THREE_CLOUD_EDGE_PASS 18' in log,'three-cloud edge fixture not completed'
        report['three_cloud_edge_states']=18
    (out/'verification.json').write_text(json.dumps(report,indent=2))
    print(mode,{k:v for k,v in report.items() if k not in ('receipts','assertions')},flush=True)
    return report

def regressions():
    commands=[('extraction',['python3','scripts/validate_extraction.py','--repository'])]
    targets=[['round1'],['round1-test'],['maze-demo'],['maze-demo-verify'],
             ['maze-demo-stress','1024'],['maze-demo-stress','1024','--reverse'],
             ['maze-demo-stress','1024','--mixed'],['maze-demo-stress','1024','--mixed','--reverse'],
             ['maze-capacity'],['maze-pickup'],['scroll-demo']]
    commands += [('-'.join(t),['bash','scripts/build.sh',*t]) for t in targets]
    env=dict(os.environ)
    for key in ('MAZE_PHASE4','MAZE_ROUND','MAZE_CAPACITY','MAZE_PICKUP','MAZE_DEMO'):
        env.pop(key,None)
    folder=OUT/'regression'; folder.mkdir(exist_ok=True)
    result={}
    for name,cmd in commands:
        with (folder/(name+'.log')).open('w') as f:
            status=subprocess.run(cmd,cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600).returncode
        result[name]=status==0
        print('regression',name,'PASS' if status==0 else 'FAIL',flush=True)
    return result

def boot_checks(build):
    random_bytes=verify_xroar(build['symbols'],'phase4-run')
    snapshot=OUT/'xroar-default.sna'; snapshot.unlink(missing_ok=True)
    start=time.monotonic()
    result=subprocess.run(['bash','scripts/build.sh','phase4-run','-ui','null','-timeout','5',
        '-trap',f"pc=0x{build['symbols']['flip_end']:x}",'-trap-range','6','-trap-snap',str(snapshot),'-trap-timeout','0'],
        cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=15)
    elapsed=time.monotonic()-start
    (OUT/'xroar-default.log').write_text(result.stdout)
    assert result.returncode==0 and snapshot.stat().st_size>512*1024
    return {'random_ram_snapshot_bytes':random_bytes,'default_snapshot_bytes':snapshot.stat().st_size,
            'default_six_flip_wall_seconds':elapsed}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--case',choices=['full-clear','rounds','challenge','earned','ownership','rocks','slots','effects','clipping','smoke-hit','turns','horizontal','vertical','upward','endurance','hud'])
    parser.add_argument('--skip-boot',action='store_true')
    parser.add_argument('--skip-regressions',action='store_true')
    parser.add_argument('--theme',choices=['dark','light'],default='dark')
    args=parser.parse_args()
    assert PHASE4
    build=json.loads((OUT/'build.json').read_text())
    assert hashlib.sha256((OUT.parent/'nrallyx-phase4.rom').read_bytes()).hexdigest()==build['sha256']
    for bank in range(4):
        segments=sorted((s for s in build['segments'] if s['bank']==bank),key=lambda s:s['offset'])
        assert all(0<=s['offset']<s['end']<=0x3e00 for s in segments)
        assert all(a['end']<=b['offset'] for a,b in zip(segments,segments[1:]))
    assert min(build['budget'][k] for k in ('runtime_free_bytes','game_free_bytes','text_free_bytes','hud_free_bytes'))>=0
    result={'sha256':build['sha256'],'theme':args.theme,'host':host_checks(),'cases':{},'errors':{}}
    modes=[args.case] if args.case else ['full-clear','rounds','challenge','earned','ownership','rocks','slots','effects','clipping','smoke-hit','turns','horizontal','vertical','upward','endurance','hud']
    if args.theme=='light' and not args.case:
        # The shared HUD fixture already exercises both themes with real H.
        modes.remove('hud')
    for mode in modes:
        try:
            if mode=='hud':
                from verify_phase4_hud import verify as verify_hud
                result['cases'][mode]=verify_hud()
                print('hud PASS',flush=True)
            else:
                result['cases'][mode]=run(mode,args.theme)
        except (AssertionError,RuntimeError) as error:
            result['errors'][mode]=str(error)
            print(mode,'ASSERTION FAILED',str(error)[:300],flush=True)
    if not args.skip_boot:
        result['boot']=boot_checks(build)
    if not args.case and not args.skip_regressions:
        result['regressions']=regressions()
    if (not args.case and args.theme=='dark') or args.case=='effects':
        from verify_phase4_visuals import verify
        try:
            result['visuals']=verify()
        except (AssertionError,RuntimeError) as error:
            result['errors']['visuals']=str(error)
            print('visuals ASSERTION FAILED',str(error),flush=True)
    result['passed']=not result['errors'] and all(r['passed'] for r in result['cases'].values()) and all(result.get('regressions',{}).values())
    # Preserve the last complete suite when rerunning an individual fixture.
    stem='verification' if args.theme=='dark' else 'verification-light'
    if args.case:
        stem+='-'+args.case
    (OUT/(stem+'.json')).write_text(json.dumps(result,indent=2))
    print('Phase 4 scoped check:' if args.case else 'Phase 4 acceptance:', 'PASS' if result['passed'] else 'FAIL',flush=True)
    if not result['passed']:
        raise SystemExit(1)
if __name__=='__main__': main()
