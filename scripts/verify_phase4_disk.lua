-- MAME 0.220 gameplay checks. The Python verifier supplies page and symbol data.
local m = manager:machine()
local cpu = m.devices[":maincpu"]
local mem = cpu.spaces.program
local debugger = m:debugger()
local cpu_debug = cpu:debug()
local function b(a) return mem:read_u8(a) end
local function w(a, v) mem:write_u8(a, v) end
local function word(a) return 256*b(a)+b(a+1) end
local function check(ok, message)
    if not ok then m:exit() error(message) end
end

local ports = m:ioport().ports
local keys = {ports[":row0"]:field(0x10), ports[":row2"]:field(8),
              ports[":row3"]:field(0x20), ports[":row3"]:field(8)}
local space = ports[":row3"]:field(0x80)
local theme = ports[":row1"]:field(1)

local function read_page(page, offset, length)
    local old = b(0xffa2)
    w(0xffa2, page)
    local bytes = {}
    for addr = 0x4000+offset, 0x4000+offset+length-1 do
        bytes[#bytes+1] = string.char(b(addr))
    end
    w(0xffa2, old)
    return table.concat(bytes)
end

local function save_theme(label)
    for _, page in ipairs({0x37, 0x3a}) do
        local f = assert(io.open(string.format("%s-%02x.bin", label, page), "wb"))
        f:write(read_page(page, 0, 8192))
        f:close()
    end
end

local function guards()
    for _, page in ipairs({0x3e, 0x3f}) do
        check(read_page(page, 0x10f0, 16) == string.rep(string.char(0xa5), 16),
              string.format("car save underrun on %02X", page))
        check(read_page(page, 0x14f0, 16) == string.rep(string.char(0x5a), 16),
              string.format("car save overrun on %02X", page))
    end
end

local commands = {'do temp0=b@ffa2'}
for _, page in ipairs(pages) do
    commands[#commands+1] = string.format("do b@ffa2=%x", page)
    commands[#commands+1] = string.format("save handoff-%02x.bin,4000,2000", page)
end
commands[#commands+1] = 'do b@ffa2=temp0'
commands[#commands+1] = 'g'
cpu_debug:bpset(0x2000, "(b@ffa0&3f)==38 && (b@ffa1&3f)==39 && (b@ffa7&3f)==3f && s==1fff",
                table.concat(commands, ";"))
local function monitor_gameplay()
    for _, port in ipairs({0xff40, 0xffde, 0xffdf}) do
        debugger:command(string.format('wp %x,1,w,1,{logerror "GAMEPLAY_PORT_WRITE %04x PC=%%04x",pc;g}', port, port))
    end

    local function breakpoint(addr, condition, command)
        cpu_debug:bpset(addr, condition, command .. ";g")
    end
    breakpoint(symbols.draw_visible, "(cc&10)!=0 || (b@ffa5&3f)!=(3e+b@76)", 'do b@0f01=1')
    for variant = 0, 47 do
        local page = symbols["p4_bank_"..variant]
        local draw = symbols["p4_draw_"..variant]
        local erase = symbols["p4_undo_"..variant]
        local direction = variant < 16 and ((variant % 8)//2) or (4+(variant-16)%16//2)
        local erase_page = 0x3e+(2*direction+variant%2)//12
        breakpoint(draw, string.format("(b@ffa6&3f)==%x", page), 'do w@0f02=w@0f02+1')
        -- The two colours share one eraser entry.
        if variant < 8 or (variant >= 16 and variant < 32) then
            breakpoint(erase, string.format("(b@ffa4&3f)==%x", erase_page),
                       'do w@0f04=w@0f04+1;do b@(f06+(b@ffa5&1))=1')
        end
    end
    breakpoint(symbols.p4_span_nonempty, 'b@6d==53 || b@6d==54', 'do b@(f08+b@6d-53)=1')
    breakpoint(symbols.disk_column_staged,
        'b@0f0a==0 && b@6d<54 && (b@6d+b@8c)>54 && b@6d>40',
        'save column-state.bin,0,100;save column-ids.bin,200,b@8c;do temp0=b@ffa2;'
        .. 'do b@ffa2=30;save column-30.bin,4000,2000;'
        .. 'do b@ffa2=31;save column-31.bin,4000,2000;do b@ffa2=temp0;do b@0f0a=1')
end

local function read_fixed_code()
    local data = read_page(0x3f, 0x1ed0, 0x130)
    local clock = symbols.fields-0xfed0
    return data:sub(1, clock)..data:sub(clock+2)
end

local function check_objects()
    local maps = {read_page(0x30, 0, 8064), read_page(0x31, 0, 8064)}
    local recipes = read_page(0x36, symbols.p4_object_tiles-0xc000, 45)
    local function object(x, y, kind)
        for dy = 0, 2 do
            local row = 3*y+dy
            for dx = 0, 2 do
                local actual = maps[row//84+1]:byte((row%84)*96+3*x+dx+1)
                local expected = recipes:byte(9*kind+3*dy+dx+1)
                check(actual == expected, string.format("Object tile mismatch at %d,%d", 3*x+dx, row))
            end
        end
    end
    for i = 0, b(symbols.p4_params+3)-1 do
        local a = symbols.p4_rocks+2*i
        object(b(a), b(a+1), 3)
    end
    for i = 0, 9 do
        local a = symbols.p4_positions+2*i
        local kind = b(symbols.game_flags+i)
        object(b(a), b(a+1), kind == 3 and 4 or kind)
    end
end

local function route()
    local graph = read_page(0x33, 0x1900, 1792)
    local dx = {1, 32, -1, -32}
    local bits = {2, 8, 1, 4}
    -- Reach the long east-west lane while its window straddles tile row 84.
    local destination = 20+32*30
    local queue, seen, dirs = {destination}, {[destination]=true}, {}
    local head = 1
    while head <= #queue do
        local n = queue[head]
        head = head+1
        for d, step in ipairs(dx) do
            local next_cell = n+step
            if graph:byte(n+1) & bits[d] ~= 0 and not seen[next_cell] then
                queue[#queue+1], seen[next_cell] = next_cell, true
                dirs[next_cell] = (d+1)%4+1
            end
        end
    end
    return function()
        local n = b(0x39)+32*b(0x3a)
        local heading = b(0x3b)+1
        if b(0x3c)>0 then n=n+dx[heading] end
        return dirs[n] or heading
    end
end

local frames, age, crossed, moves = 0, 0, false, 0
local theme_stage, theme_tick = 0, 0
local steer, prev_y, prev_position, fixed_owner, audio_page
local handoff = false
emu.register_frame_done(function()
    frames = frames+1
    if frames == 180 then emu.keypost('LOADM"NRALLYX":EXEC\n') end
    if not handoff then
        local last = io.open("handoff-3f.bin", "rb")
        if not last then return end
        last:close()
        handoff = true
        -- Debug counters use the unused low-RAM gap above tile patterns.
        for addr = 0x0f01, 0x0f0a do w(addr, 0) end
        monitor_gameplay()
    end
    if age == 0 and (b(0x153e)==1 or b(7) < 4) then
        space:set_value(b(0x153e)==1 and b(0x1535) == 0 and 1 or 0)
        return
    end
    age = age+1
    local top = word(0x37)//8
    if prev_y and prev_y >= 84 and top < 84 then crossed = true end
    prev_y = top
    if age == 1 then
        guards()
        check_objects()
        fixed_owner = read_fixed_code()
        audio_page = read_page(0x32, 0, 8192)
        check(b(symbols.aud_active) == 2, "Stock machine selected a non-DAC backend")
        save_theme("dark")
        steer = route()
        print(string.format("Gameplay start frame=%d tile-row=%d", frames, top))
    end

    local state = b(0x30b)
    local position = word(0x31)*2048+word(0x33)
    if prev_position and position ~= prev_position and state == 1 then moves = moves+1 end
    prev_position = position
    space:set_value(state == 0 and 1 or 0)
    local action = state == 1 and steer() or 0
    for direction, key in ipairs(keys) do key:set_value(direction == action and 1 or 0) end

    local mode = b(0x20)
    if age > 12 and theme_stage == 0 and mode == 0 then
        theme_stage, theme_tick = 1, b(7)
    elseif theme_stage == 1 and (b(7)-theme_tick)%256 >= 3 then
        check(b(symbols.disk_hud_theme) == 0, "Light theme did not apply")
        save_theme("light")
        theme_stage = 2
    elseif theme_stage == 2 and mode == 1 then
        theme_stage, theme_tick = 3, b(7)
    elseif theme_stage == 3 and (b(7)-theme_tick)%256 >= 3 then
        check(b(symbols.disk_hud_theme) == 1, "Dark theme did not reverse")
        save_theme("reversed")
        theme_stage = 4
    end
    theme:set_value(age > 12 and (theme_stage == 0 or theme_stage == 2) and 1 or 0)

    if age % 60 == 0 then guards() end
    check(b(0x0f01) == 0, "Car draw used the wrong owner or masked IRQ")
    if theme_stage == 4 and crossed and b(0x0f08) == 1 and b(0x0f09) == 1 and b(0x0f0a) == 1 then
        guards()
        check(read_fixed_code() == fixed_owner, "Fixed IRQ page region changed")
        check(read_page(0x32, 0, 8192) == audio_page, "Gameplay changed the audio code page")
        check(b(symbols.aud_seen+15) > 0 and b(symbols.aud_seen+10) > 0
              and b(symbols.aud_seen+4) > 0, "Start, music or engine cue missing")
        local starts = {}
        for i = 0, 15 do starts[#starts+1] = string.format("%02x=%d", i, b(symbols.aud_seen+i)) end
        print("Gameplay cue starts " .. table.concat(starts, " "))
        check(moves >= 16 and word(0x0f02) > 0 and word(0x0f04) > 0
              and b(0x0f06) == 1 and b(0x0f07) == 1, "Driving or car pass coverage incomplete")
        print(string.format("GAMEPLAY_OK moves=%d draws=%d erasers=%d row=%d field=%d",
                            moves, word(0x0f02), word(0x0f04), top, frames))
        m:exit()
    end
    if age == 1400 then
        check(false, string.format("Gameplay coverage stalled: state=%d cell=%d,%d top=%d "
              .. "crossed=%s spans=%d,%d column=%d draws=%d erasers=%d theme-stage=%d",
              state, b(0x39), b(0x3a), top, tostring(crossed), b(0x0f08), b(0x0f09),
              b(0x0f0a), word(0x0f02), word(0x0f04), theme_stage))
    end
end)
