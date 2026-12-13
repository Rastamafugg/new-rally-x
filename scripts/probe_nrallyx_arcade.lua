-- New Rally-X runtime observations for MAME 0.220.
local machine = manager:machine()
local cpu = machine.devices[':maincpu']
local program = cpu.spaces.program
local debugger = machine:debugger()
local screen = machine.screens[':screen']
local mode = assert(os.getenv('NRALLYX_SCENARIO'))
local output = assert(os.getenv('NRALLYX_PROBE_OUT'))
local limit = assert(tonumber(os.getenv('NRALLYX_FRAMES')))
local difficulty = tonumber(os.getenv('NRALLYX_DIFFICULTY') or '0')
local bonus = tonumber(os.getenv('NRALLYX_BONUS') or '2')
local audio = mode == 'audio_cues'
local service = audio or mode == 'service' or mode == 'dip_service'
local matrix = mode == 'dip_paid' or mode == 'dip_service'
local frame = 0

local function open(name)
    return assert(io.open(output .. '/' .. name, 'w'))
end

local trace = open('frames.tsv')
local events = open('events.tsv')
events:write('frame\tkind\tvalue\tdetail\n')
local function event(kind, value, detail)
    events:write(frame, '\t', kind, '\t', value, '\t', detail or '', '\n')
end

local function read(address)
    return program:read_u8(address)
end

local function write(address, value)
    program:write_u8(address, value)
end

local function word(address)
    return read(address) | (read(address + 1) << 8)
end

local function put_word(address, value)
    write(address, value & 255)
    write(address + 1, value >> 8)
end

local function bytes(address, length)
    local values = {}
    for offset = 0, length - 1 do
        values[#values + 1] = string.format('%02x', read(address + offset))
    end
    return table.concat(values)
end

local function field(port, mask)
    for _, entry in pairs(machine:ioport().ports[port].fields) do
        if entry.mask == mask then return entry end
    end
    error(string.format('missing I/O field %s %02x', port, mask))
end

local function set_dip(port, mask, value)
    field(port, mask).user_value = value
end

local function dip_settings(rank, award)
    set_dip(':DSW', 0x38, rank)
    set_dip(':DSW', 0x06, award)
end

dip_settings(difficulty, bonus)
set_dip(':DSW', 0xc0, 0xc0)
set_dip(':DSW', 1, service and 0 or 1)
set_dip(':P2', 1, 1)

local inputs = {}
for _, port in ipairs({':P1', ':P2'}) do
    inputs[port] = {}
    for bit = 1, 7 do
        inputs[port][1 << bit] = field(port, 1 << bit)
    end
end
inputs[':P1'][1] = field(':P1', 1)

local function input(port, mask, active)
    inputs[port][mask]:set_value(active and 1 or 0)
    event('input', string.format('%s/%02x', port, mask), active and 'down' or 'up')
end

local function pulse(port, mask, start, length)
    if frame == start then input(port, mask, true) end
    if frame == start + length then input(port, mask, false) end
end

local function breakpoint(address, args, condition)
    local format = 'NRX PC %04X'
    for _ in ipairs(args) do format = format .. ' %02X' end
    local expressions = #args > 0 and ',' .. table.concat(args, ',') or ''
    cpu:debug():bpset(address, condition, 'printf "' .. format .. '",pc' .. expressions .. ';g')
end

local function watch(kind, access, address, length, condition)
    local format = 'NRX ' .. kind .. ' %04X %04X'
    local args = 'wpaddr,pc'
    if access == 'w' then
        format = format .. ' %02X'
        args = args .. ',wpdata'
    end
    cpu:debug():wpset(program, access, address, length, condition, 'printf "' .. format .. '",' .. args .. ';g')
end

if audio then
    watch('bang', 'w', 0xa180, 1)
    for _, address in ipairs({0xa115, 0xa11a, 0xa11f}) do
        watch('voice', 'w', address, 1)
    end
elseif mode == 'dip_service' then
    -- The callback records each stable service setting after several service IRQs.
elseif mode == 'dip_paid' then
    for _, address in ipairs({0x0527, 0x0558, 0x0563, 0x1b5c, 0x0869, 0x0c04}) do
        breakpoint(address, {'b@800e', 'b@81b0'})
    end
else
    for _, address in ipairs({
        0x3986, 0x04f7, 0x0586, 0x0594, 0x06b9, 0x075a, 0x085e,
        0x08bf, 0x090e, 0x0952, 0x09ca, 0x0a85, 0x0a92, 0x0c04, 0x1379,
        0x1396, 0x1006, 0x18c1, 0x19a1, 0x1a96, 0x1baa, 0x1bcd, 0x1c53,
        0x1c66, 0x1e6b, 0x1e92, 0x1fa9, 0x1f6d, 0x1f71, 0x208a, 0x20b1,
        0x3cb2, 0x3cd4, 0x3df0
    }) do
        breakpoint(address, {'b@828f', 'b@8020', 'b@81b0'})
    end
    breakpoint(0x01f0, {'b@8020', 'b@8022'})
    breakpoint(0x0c2c, {'b@8020', 'b@8022'})
    breakpoint(0x1da2, {'b@828f'})
    breakpoint(0x1dd4, {'b@828f'})
    breakpoint(0x150c, {'b@828f'})
    breakpoint(0x1b1f, {'b@8292', 'b@828a', 'b@826b'})
    breakpoint(0x1ecc, {'b@8269', 'b@826a', 'b@826b'}, 'b@8021==2 && b@828b==1')
    watch('read', 'r', 0x3500, 0x80)
    watch('read', 'r', 0x82f2, 2)
    watch('word_write', 'w', 0x82f2, 2)
    watch('scroll', 'w', 0xa130, 1)
    watch('scroll', 'w', 0xa140, 1)
    watch('bang', 'w', 0xa180, 1)
end

local names = {
    'frame', 'screen_frame', 'pc', 'dsw', 'mode', 'session', 'phase', 'flag_bits',
    'credits', 'wait', 'grace', 'maze_page', 'attract_word', 'scroll_x', 'scroll_y',
    'starting_lives', 'lives', 'round', 'bonus1', 'bonus2', 'car_count', 'ord', 'flags',
    'fuel_divider', 'fuel_divisor', 'fuel_units', 'fuel_tens', 'tier', 'empty',
    'elapsed', 'opponent_speed', 'alternate_speed', 'target_speed', 'record',
    'score_row', 'record_row', 'voice_mask', 'request1', 'request2', 'request3',
    'music_phase', 'cue_id', 'sprite_8014', 'sprite_8814', 'radar_8034', 'radar_8834',
    'radar_attribute_shadow', 'actor_velocities', 'grid_sentinel',
}
trace:write(table.concat(names, '\t'), '\n')

local scroll_x, scroll_y = 0, 0
local attract_word = 0
local wsg_voices = {A115 = 1, A11A = 2, A11F = 4}
local wsg_mask = 0
local bang_bit = 0
local function write_frame()
    local voices = 0
    for voice = 0, 2 do
        if read(0x8b94 + voice) & 15 ~= 0 then voices = voices | (1 << voice) end
    end
    local velocity = {}
    for opponent = 0, 7 do
        local base = 0x8088 + 0x20 * opponent
        velocity[#velocity + 1] = bytes(base + 1, 3)
    end
    local row = {
        frame, screen:frame_number(), cpu.state['PC'].value, read(0xa100),
        read(0x8020), read(0x8021), read(0x8022), read(0x8023), read(0x8024),
        read(0x824b), read(0x824c), read(0x828f), attract_word, scroll_x, scroll_y,
        read(0x800e), read(0x800f), read(0x81b0), word(0x81b3), word(0x81b9),
        read(0x824e), read(0x8250), read(0x8271), read(0x8269), read(0x826e),
        read(0x826a), read(0x826b), read(0x828a), read(0x8292), read(0x8289),
        word(0x8025), word(0x8029), word(0x8027), read(0x82d0),
        bytes(word(0x8990), 8), bytes(0x8060, 8), audio and wsg_mask or voices, read(0x89f4),
        read(0x89f5), read(0x89f6), read(0x8baf), read(0x8ba8),
        bytes(0x8014, 12), bytes(0x8814, 12), bytes(0x8034, 12),
        bytes(0x8834, 12), bytes(0x8294, 12), table.concat(velocity),
        read(0x9f00),
    }
    trace:write(table.concat(row, '\t'), '\n')
end

local captured = {}
local function snapshot(name, witness)
    if matrix or audio or captured[name] then return end
    local result = screen:snapshot(output .. '/' .. name .. '.png')
    assert(not result, 'snapshot failure: ' .. tostring(result))
    captured[name] = true
    event('snapshot', name, witness)
end

local function grid_observation()
    local mismatch30, mismatch34, objects = 0, 0, 0
    for offset = 0, 0x6ff do
        local value = read(0x9800 + offset)
        local wall = (value & 0xf8) ~= 0
        local bit = 0x80 >> (offset & 7)
        local map_offset = offset >> 3
        if wall ~= ((read(0x3000 + map_offset) & bit) ~= 0) then mismatch30 = mismatch30 + 1 end
        if wall ~= ((read(0x3400 + map_offset) & bit) ~= 0) then mismatch34 = mismatch34 + 1 end
        if value >= 1 and value <= 4 then objects = objects + 1 end
    end
    event('grid', read(0x828f), table.concat({mismatch30, mismatch34, objects}, ','))
end

local cursor = #debugger.consolelog
local first, last = {}, {}
local clear_tally
local function debugger_events()
    local current = {}
    local console = debugger.consolelog
    for index = cursor + 1, #console do
        local line = assert(console[index], 'debugger output lost before collection')
        local kind, value, detail = line:match('^NRX ([%w_]+) (%x+) ?(.*)$')
        if kind == 'PC' then
            local key = value .. ' ' .. detail
            current[key] = (current[key] or 0) + 1
            first[value] = first[value] or frame
            last[value] = frame
            if value == '1FA9' and read(0x8271) == 10 then clear_tally = clear_tally or frame end
        elseif kind == 'scroll' then
            local data = tonumber(detail:match('(%x+)$'), 16)
            if value == 'A130' then scroll_x = data else scroll_y = data end
        elseif kind == 'word_write' then
            -- Reconstruct this word from CPU writes to keep the read watchpoint free of probe accesses.
            local data = tonumber(detail:match('(%x+)$'), 16)
            if value == '82F2' then
                attract_word = (attract_word & 0xff00) | data
            else
                attract_word = (attract_word & 0xff) | (data << 8)
            end
            event(kind, value, detail)
        elseif kind == 'voice' then
            local bit = wsg_voices[value]
            local active = tonumber(detail:match('(%x+)$'), 16) & 15 ~= 0
            wsg_mask = (wsg_mask & ~bit) | (active and bit or 0)
        elseif kind == 'bang' then
            local pc, data = detail:match('^(%x+) (%x+)$')
            local new_bit = tonumber(data, 16) & 1
            if new_bit ~= bang_bit then
                event(kind, value, string.format('%s %02x', pc, new_bit))
                bang_bit = new_bit
            end
        elseif kind then
            event(kind, value, detail)
        end
    end
    cursor = #console
    local keys = {}
    for key in pairs(current) do keys[#keys + 1] = key end
    table.sort(keys)
    for _, key in ipairs(keys) do
        event('pc', key:sub(1, 4), current[key] .. ' ' .. key:sub(6))
    end
    if last['0952'] == frame then grid_observation() end
end

local function after(address, delay)
    return first[address] and frame == first[address] + delay
end

local function matches(address, rom, length)
    for offset = 0, length - 1 do
        if read(address + offset) ~= read(rom + offset) then return false end
    end
    return true
end

local function rom_text_at(address, rom, length)
    -- Some presentation strings are read in reverse VRAM column order.
    if matches(address, rom, length) then return true end
    for offset = 0, length - 1 do
        if read(address - offset) ~= read(rom + offset) then return false end
    end
    return true
end

local function near_player_cell()
    local cell = word(0x8079)
    local x = read(0x806d)
    local y = read(0x806f)
    if x >= 128 then x = x - 256 end
    if y >= 128 then y = y - 256 end
    if x > 12 then cell = cell + 1 elseif x < -12 then cell = cell - 1 end
    if y > 12 then cell = cell - 32 elseif y < -12 then cell = cell + 32 end
    return cell
end

local function place_flag(slot, class, reason)
    local table_address = word(0x8992) + 2 * slot
    local original = word(table_address)
    local cell = near_player_cell()
    assert(cell >= 0x9800 and cell < 0x9f00, 'player cell outside grid')
    assert(original >= 0x9800 and original < 0x9f00, 'flag slot is empty')
    if read(original) == class then write(original, 0) end
    write(cell, class)
    put_word(table_address, cell)
    event('fixture', reason, string.format('slot=%d old=%04x cell=%04x', slot, original, cell))
end

local staff_keys = {
    [0x35] = {':P1', 0x20}, [0x34] = {':P1', 0x10}, [0x33] = {':P1', 8},
    [0x32] = {':P1', 4}, [0x30] = {':P1', 1},
    [0x37] = {':P1', 0x80}, [0x36] = {':P1', 0x40},
    [0x46] = {':P2', 0x80}, [0x45] = {':P2', 0x40}, [0x44] = {':P2', 0x20},
    [0x43] = {':P2', 0x10}, [0x42] = {':P2', 8}, [0x41] = {':P2', 4},
    [0x39] = {':P2', 2},
}

local function service_inputs()
    pulse(':P1', 2, 880, 198)
    for offset = 0, 15 do
        local code = read(0x3e0d + offset)
        if code ~= 0xff then
            local key = assert(staff_keys[code], string.format('unknown staff input %02x', code))
            pulse(key[1], key[2], 888 + 11 * offset, 5)
        end
    end
end

local fixture = {}
local active = {}
local function set_fuel(units, tens)
    write(0x826a, units)
    write(0x826b, tens)
    write(0x8269, 0)
    event('fixture', 'fuel_pair', string.format('P1 fuel set to (%d,%d); divider reset', units, tens))
end

local function paid_inputs()
    local start = 930
    pulse(':P1', 0x80, 860, 6)
    pulse(':P1', 0x40, start, 16)
    if mode == 'challenging' and frame == start - 1 then
        assert(read(0x8024) > 0 and read(0x8020) == 1, 'no credit screen for challenge fixture')
        write(0x81b0, 3)
        event('fixture', 'challenge_round', 'P1 internal round set to 3 before native increment')
    end
    if read(0x8020) ~= 2 then return end
    local round = read(0x81b0)
    active[round] = active[round] or frame
    local age = frame - active[round]
    if mode == 'play' then
        local direction = ({0x08, 0x20, 0x04, 0x10})[math.floor(age / 48) % 4 + 1]
        if direction ~= fixture.direction then
            if fixture.direction then input(':P1', fixture.direction, false) end
            input(':P1', direction, true)
            fixture.direction = direction
        end
        local smoke = age % 127 >= 24 and age % 127 < 34
        if smoke ~= fixture.smoke then
            input(':P1', 2, smoke)
            fixture.smoke = smoke
        end
    elseif mode == 'clear_and_lucky' and round == 2 then
        if age >= 20 and not fixture.lucky then
            place_flag(8, 4, 'lucky_flag_collision')
            fixture.lucky = true
        elseif after('1E92', 30) and not fixture.clear then
            fixture.clear = true
            write(0x8271, 9)
            event('fixture', 'nine_flags', 'P1 persistent collection counter set to 9')
            place_flag(0, 1, 'tenth_flag_collision')
        end
    elseif mode == 'new_record' and age >= 20 and not fixture.record then
        fixture.record = true
        for offset = 0, 7 do write(word(0x8990) + offset, read(0x8060 + offset)) end
        write(0x800f, 1)
        event('fixture', 'record_threshold', 'score row seeded at record equality, final life')
        place_flag(0, 1, 'record_scoring_flag')
    elseif mode == 'challenging' and round == 4 and age == 200 then
        set_fuel(1, 3)
    elseif mode == 'ordinary_exhaustion' and round == 2 and age == 120 then
        set_fuel(1, 10)
    end
end

local function dip_matrix()
    local index = math.floor((frame - 850) / 8)
    if index < 0 or index >= 32 then return end
    local slot = (frame - 850) % 8
    local rank, award = 8 * (index // 4), 2 * (index % 4)
    if slot == 0 then dip_settings(rank, award) end
    if slot == 7 then
        local data = {read(0xa100), read(0x8002), read(0x8003), read(0x8004),
            read(0x8006), read(0x8007)}
        event('dip_service', string.format('%02x/%02x', rank, award), table.concat(data, ','))
        event('dip_bonus_tiles', string.format('%02x/%02x', rank, award), bytes(0x858b, 16))
    end
end

local request = {
    normal_bgm = {2, 0x10, 2}, challenging_bgm = {2, 0x10, 4},
    start_jingle = {2, 0x80}, challenge_intro = {2, 0x40},
    round_clear = {2, 0x20}, new_record = {2, 0x04},
    coin = {3, 0x80}, service_credit = {3, 0x40}, flag = {1, 0x04},
    special_flag = {1, 0x08}, smoke = {1, 0x10}, low_fuel = {1, 0x20},
    extra_life = {1, 0x01}, fuel_tally_tick = {1, 0x02},
    engine_tone = {1, 0x40, 2}, bang_crash = {1, 0x80},
}
local function audio_request()
    local cue = assert(os.getenv('NRALLYX_CUE'))
    local spec = assert(request[cue])
    if cue == 'service_credit' then pulse(':P1', 1, 900, 6) end
    if frame == 900 then
        if spec[3] then
            -- Service IRQ uses the same arbiter; give it a valid round pointer.
            put_word(0x898a, 0x81b0)
            write(0x81b0, spec[3])
        end
        if cue ~= 'service_credit' then
            write(0x89f3 + spec[1], read(0x89f3 + spec[1]) | spec[2])
        end
        if cue == 'engine_tone' then
            -- The arbiter reaches the engine path only when gameplay music is running.
            write(0x89f5, read(0x89f5) | 0x10)
        end
        event('cue_trigger', cue, cue == 'service_credit' and 'service input' or 'request bit')
    elseif cue == 'engine_tone' and frame == 1020 then
        write(0x89f4, read(0x89f4) & 0xbf)
        event('cue_stop', cue, 'request bit cleared')
    end
end

local function snapshots()
    if mode == 'attract' then
        if read(0x848b) == 0x4f and read(0x848c) == 0x4b then
            snapshot('boot-check', 'ROM check OK tiles')
        end
        if after('06B9', 1) then snapshot('attract-title', 'completed title/cast at PC 06B9') end
        if after('0C04', 1) then snapshot('attract-demo-start', 'demo activation at PC 0C04') end
        if after('0C04', 100) and read(0x8020) == 0 then snapshot('attract-demo-active', 'demo mode active') end
        if (after('18C1', 1) or after('1BAA', 1)) and read(0x8020) == 3 then
            snapshot('attract-demo-crash', 'crash PC followed by demo transition')
        end
    elseif mode == 'credit' then
        local caption = 0x2193
        if read(0x8024) > 0 and rom_text_at(0x8566, caption + 1, 10) then
            snapshot('credit-push-start', 'credit counter and start prompt tiles')
        end
    elseif mode == 'play' then
        if after('0C04', 1) then snapshot('round1-start', 'paid activation at PC 0C04') end
        if after('0C04', 25) and read(0x8020) == 2 then snapshot('round1-gameplay', 'paid mode active') end
        if after('1006', 1) then snapshot('round1-smoke', 'smoke patch committed at PC 1006') end
        if after('19A1', 1) and read(0x8271) > 0 then snapshot('round1-flag-collected', 'native pickup and nonzero collected count') end
        if after('18C1', 1) or after('1BAA', 1) then snapshot('round1-crash', 'native crash') end
        if after('1C53', 1) then snapshot('game-over', 'native game-over animation') end
    elseif mode == 'clear_and_lucky' then
        if after('1FA9', 160) and read(0x8271) < 10 then snapshot('lucky-flag-tally', 'first tally during lucky flag') end
        if clear_tally and frame == clear_tally + 160 and read(0x8271) == 10 then
            snapshot('round-clear-tally', 'tenth flag and native tally')
        end
        if read(0x81b0) == 3 and read(0x8020) == 2 and read(0x824c) < 90 then
            snapshot('round2-start', 'internal round 3 in paid gameplay')
        end
    elseif mode == 'challenging' then
        if after('0A85', 1) then snapshot('challenging-stage-intro', 'intro rules fully drawn') end
        if first['0C04'] and frame > first['0C04'] and read(0x81b0) == 4
            and read(0x8020) == 2 and word(0x8025) == 0 then
            for offset = 2, 10, 2 do
                local y = 241 - read(0x8814 + offset)
                local attribute = read(0x8815 + offset)
                local x = read(0x8015 + offset) + 2 * (attribute & 128)
                if attribute & 63 == 2 and x < 216 and y >= 16 and y < 232 then
                    snapshot('challenging-stage-active', 'visible red sprite with zero opponent target speed')
                end
            end
        end
        if after('1F6D', 12) and read(0x8292) ~= 0 then
            snapshot('challenging-stage-exhausted', 'empty fuel latch and elapsed wake-up')
        end
    elseif mode == 'new_record' then
        if after('1C66', 5) and read(0x82d0) == 1 then
            snapshot('new-record', 'record latch and native celebration entry')
        end
    elseif mode == 'service' then
        if frame == 850 and read(0xa100) & 1 == 0 and read(0x8002) == 3 then
            snapshot('service-mode', 'service DIP active and display decoder populated')
        end
        if last['3DF0'] == frame and matches(0x8684, 0x3dfc, 17) then
            snapshot('service-staff-credit', 'native history match at PC 3DF0 and staff tiles')
        end
    end
end

emu.register_frame_done(function()
    frame = frame + 1
    debugger_events()
    if audio then
        audio_request()
    elseif mode == 'dip_service' then
        dip_matrix()
    elseif mode == 'service' then
        service_inputs()
    elseif mode == 'credit' then
        pulse(':P1', 0x80, 860, 6)
    elseif mode ~= 'attract' then
        paid_inputs()
    end
    snapshots()
    write_frame()
    if frame == limit then
        event('done', frame, screen:frame_number())
        trace:close()
        events:close()
        machine:exit()
    end
end)

