-- Real keyboard navigation and repeated menu/game ownership handoffs.
local modern=type(manager.machine)~="function"
local m = modern and manager.machine or manager:machine()
local cpu = m.devices[":maincpu"]
local mem = cpu.spaces.program
local function b(a) return mem:read_u8(a) end
local function w(a,v) mem:write_u8(a,v) end
local function check(ok,msg) if not ok then error(msg) end end
local ports=(modern and m.ioport or m:ioport()).ports
local function field(tag,mask)
    for _,f in pairs(ports[tag].fields) do if f.mask==mask then return f end end
    error("Missing input "..tag)
end
local up=field(":row3",8)
local down=field(":row3",16)
local enter=field(":row6",1)
local back=field(":row6",4)
local right=field(":row3",64)
local joymax=modern and 1023 or 255
local joycenter=modern and 512 or 128
local joyx=field(":joystick_rx",joymax)
local joyy=field(":joystick_ry",joymax)
local fire=field(":joystick_buttons",modern and 1 or 4)
local frames=0
local function wait(n) for i=1,n do coroutine.yield() end end
local function until_ok(f,msg,n)
    for i=1,(n or 1000) do if f() then return end coroutine.yield() end
    error(msg..string.format(" PC=%04x screen=%d lock=%d input=%02x select=%d geom=%02x",
        cpu.state.PC.value,b(s.pres_screen),b(s.pres_lock),b(s.pres_input),b(s.pres_select),b(0xff99)))
end
local function key(k,n)
    k:set_value(1) wait(n or 4) k:set_value(0) wait(26)
end
local function screen(id)
    until_ok(function() return b(s.pres_screen)==id and b(s.pres_lock)==0 and b(s.pres_mode)==1 end,
             "Screen transition failed: "..id)
end
local function page(p,off,len)
    local old=b(0xffa2) w(0xffa2,p)
    local data={}
    for a=0x4000+off,0x4000+off+len-1 do data[#data+1]=string.char(b(a)) end
    w(0xffa2,old) return table.concat(data)
end
local function menu_row(index)
    local offset=(8+2*index)*1024
    return page(offset//8192,offset%8192,1024)
end
local function guards()
    for _,p in ipairs({0x3e,0x3f}) do
        check(page(p,0x10f0,16)==string.rep(string.char(0xa5),16),"Owner underrun")
        check(page(p,0x14f0,16)==string.rep(string.char(0x5a),16),"Owner overrun")
    end
end
local task=coroutine.create(function()
    until_ok(function() return b(0xffa0)&63==0x38 and b(0xffa1)&63==0x39
        and b(s.pres_mode)==1 and b(s.pres_lock)==0 end,"Cold Title timeout",9000)
    check(b(s.pres_theme)==0 and b(s.pres_lives)==0 and b(s.pres_bonus)==1 and b(s.pres_round)==0,
          "Random RAM affected cold defaults")
    check(page(0,0,8192)~=string.rep(string.char(0),8192),"Title bitmap is blank")
    local menu_code=page(0x3d,0x1000,0xc00)
    local sprites=page(0x3d,0,0xda0)
    local patches=page(0x3d,0x1c00,0x400)
    local debugger=modern and m.debugger or m:debugger()
    for _,port in ipairs({0xff40,0xffde,0xffdf}) do
        debugger:command(string.format('wp %x,1,w,b@153e!=1,{logerror "PRESENTATION_PORT_WRITE %04x PC=%%04x",pc;g}',port,port))
    end
    print("PRESENTATION_TITLE cold defaults and bitmap OK")
    key(down) key(enter) screen(1)
    key(enter) check(b(s.pres_theme)==1,"Light selection failed")
    key(down) key(enter) check(b(s.pres_lives)==1,"Four lives selection failed")
    key(down) key(enter) check(b(s.pres_bonus)==2,"Bonus selection failed")
    key(down) key(enter) key(enter) key(enter)
    check(b(s.pres_round)==3,"Starting round selection failed")
    key(down) key(down)
    local options_rows={}
    for index=0,6 do options_rows[index]=menu_row(index) end
    check(options_rows[5]~=string.rep(string.char(0),1024)
        and options_rows[6]~=string.rep(string.char(0),1024),"Options-only rows were not populated")
    key(enter) screen(2)
    check(b(s.pres_count)==5 and b(s.pres_select)==0,"Incorrect Sound selection bounds")
    for index=5,6 do
        check(menu_row(index)==string.rep(string.char(0),1024),"Options row leaked onto Sound")
    end
    key(up) check(b(s.pres_select)==4,"Sound Up did not wrap to Back")
    key(down) check(b(s.pres_select)==0,"Sound Down did not wrap to Source")
    -- Stock DAC -> Off -> PB1 -> DAC, skipping undetected expansions.
    key(enter) check(b(s.aud_source)==4,"Source did not select Off")
    key(down) key(enter) check(b(s.aud_wave)==0,"Off waveform was editable")
    key(down) key(enter) check(b(s.aud_octave)==0,"Off octave was editable")
    key(down) key(enter) check(b(s.aud_mix)==0,"Off mix was editable")
    key(up) key(up) key(up) key(enter)
    check(b(s.aud_source)==1,"Source did not select PB1")
    key(enter) check(b(s.aud_source)==2,"Source did not select DAC")
    key(down) key(enter) check(b(s.aud_wave)==1,"Square selection failed")
    key(down) key(enter) check(b(s.aud_octave)==1,"Octave selection failed")
    key(down) key(enter) check(b(s.aud_mix)==1,"Mix selection failed")
    check(b(s.aud_seen+6)>0,"Sound previews were not serviced")
    if modern then
        key(up) key(up) key(up) key(enter)
        check(b(s.aud_source)==4,"Timeout fixture did not start from Off")
        local off_rows={}
        for index=0,4 do off_rows[index]=menu_row(index) end
        local mask=b(s.aud_mask)
        w(s.aud_mask,mask|0x40)
        local polls=0
        local tap=mem:install_read_tap(0xff7e,0xff7e,"SSC not ready",function()
            polls=polls+1
            return 0x1f
        end)
        key(enter)
        tap:remove()
        w(s.aud_mask,mask)
        check(polls>0 and b(s.aud_source)==4,"SSC timeout did not return to Off")
        for index=0,4 do
            check(menu_row(index)==off_rows[index],"SSC timeout left stale Sound row "..index)
        end
        print("PRESENTATION_SSC timeout restored Off bitmap")
        key(enter) key(enter)
        check(b(s.aud_source)==2,"Timeout fixture did not restore DAC")
    end
    key(back) screen(1)
    check(b(s.pres_count)==7 and b(s.pres_select)==0,"Back did not restore Options")
    -- Selection moves from Sound to the first row, changing those highlights.
    for _,index in ipairs({1,2,3,4,6}) do
        check(menu_row(index)==options_rows[index],"Back did not restore Options row "..index)
    end
    key(down) key(down) key(down) key(down) key(down)
    for index=0,6 do
        check(menu_row(index)==options_rows[index],"Restored Options bitmap mismatch on row "..index)
    end
    key(enter) screen(2) key(up) key(enter) screen(1)
    key(back) screen(0)
    key(down) key(down) key(enter) screen(3)
    key(back) screen(0)
    key(down) key(down) key(down) key(enter) screen(4)
    key(back) screen(0)
    print("PRESENTATION_MENUS Options Sound Controls High Scores keyboard OK")
    if modern then
        joyy:set_value(joymax) wait(5) joyy:set_value(joycenter) wait(26)
        check(b(s.pres_select)==1,"Joystick down navigation failed")
    else
        key(down) -- MAME 0.220 does not implement analog Lua overrides.
    end
    key(fire) screen(1)
    fire:set_value(1) wait(12)
    check(b(s.pres_screen)==1,"Joystick Fire hold backed out before 30 fields")
    wait(23) fire:set_value(0) wait(30) screen(0)
    -- Restore Light after the short Fire action changed the theme, and
    -- commit Joystick as the gameplay device.
    key(down) key(enter) screen(1) key(enter)
    key(down) key(down) key(down) key(down) key(enter)
    check(b(s.pres_control)==1,"Control device selection failed")
    key(back) screen(0)
    key(down) key(down) key(enter) screen(3)
    check(page(1,20,4)==string.char(0,0x22,0x20,0),"Controls did not display active joystick bindings")
    key(back) screen(0)
    print("PRESENTATION_JOYSTICK "..(modern and "axes " or "analog-override-unavailable ").."Fire select and 30-field hold-back OK")
    for cycle=1,2 do
        key(enter)
        until_ok(function() return b(s.pres_mode)==2 and b(s.tick)>3 end,"Gameplay entry timeout")
        check(b(s.round_no)==4 and b(s.lives)==4,"Options not committed before object placement")
        check(b(s.disk_hud_theme)==(cycle==1 and 0 or 1),"HUD theme was not committed")
        check(page(0x3e,0x1003,1):byte()~=0 and page(0x3f,0x1003,1):byte()~=0,
              "Both terrain owners were not rebuilt")
        guards()
        -- At the first complete active boundary seed a deterministic final score,
        -- then invoke the native loss path with the final life exhausted.
        key(enter)
        until_ok(function() return b(s.game_state)==1 end,"Game did not start")
        if modern then
            joyx:set_value(joymax) wait(15)
            check(b(s.keys)&2~=0,"Joystick gameplay control was not committed")
            joyx:set_value(joycenter) wait(15)
        end
        for i=0,5 do w(s.score+i,0) end
        w(s.score+1,cycle) w(s.lives,0) w(s.game_state,2) w(s.game_delay,1)
        until_ok(function() return b(s.pres_screen)==5 and b(s.pres_mode)==1 end,"Game Over did not return")
        wait(90)
        check(b(s.pres_scores+1)==cycle and b(s.pres_new)==1,"Session high score not updated")
        check(b(s.aud_seen+9)>0,"New record cue not serviced")
        guards()
        key(back) screen(0)
        check(page(0x3d,0x1000,0xc00)==menu_code,"Presentation code corrupted")
        check(page(0x3d,0,0xda0)==sprites,"Page 3D sprites corrupted")
        check(page(0x3d,0x1c00,0x400)==patches,"XOR patches corrupted")
        if cycle==1 then
            key(down) key(enter) screen(1) key(enter) key(back) screen(0)
        end
    end
    check(b(s.pres_scores+7)==1,"Previous session score was not retained")
    key(down) key(down) key(down) key(down) key(enter)
    until_ok(function() return b(s.pres_mode)==2 and b(s.tick)>3 end,"Attract did not enter gameplay")
    check(b(s.pres_attract)==1,"Attract flag not committed")
    wait(60) fire:set_value(1) wait(5) fire:set_value(0)
    screen(0)
    check(b(s.pres_scores+1)==2,"Attract changed the session high score")
    print("PRESENTATION_ATTRACT native gameplay and input exit OK")
    print("PRESENTATION_OK cycles=2 themes=Dark,Light round=4 lives=4 sorted_scores=20000,10000 guards=intact")
    m:exit()
end)
emu.register_frame_done(function()
    frames=frames+1
    if frames==180 then emu.keypost('LOADM"NRALLYX":EXEC\n') end
    local ok,msg=coroutine.resume(task)
    if not ok then print("PRESENTATION_FAIL "..tostring(msg)) m:exit() end
end)
