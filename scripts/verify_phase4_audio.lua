-- MAME 0.277 expansion-bus and timing checks. Profile and symbols are supplied by Python.
local m = manager.machine
local cpu = m.devices[":maincpu"]
local mem = cpu.spaces.program
local function b(addr) return mem:read_u8(addr) end
local function w(addr, value) mem:write_u8(addr, value) end
local function word(addr) return 256*b(addr)+b(addr+1) end
local function check(ok, message)
    if not ok then m:exit() error(message) end
end

local refs = {}
local function wt(start, finish, name, cb)
    refs[#refs+1] = mem:install_write_tap(start, finish, name, cb)
end
local function rt(start, finish, name, cb)
    refs[#refs+1] = mem:install_read_tap(start, finish, name, cb)
end

local flags = cpu.state.CC
local select, firq_enable, init0 = 0x33, 0, 0
local basic_par2, disk_calls = nil, 0
local ssc_field, ssc_first, ssc_modes, ssc_min = nil, false, 0, nil
local probe, live = false, false
local probe_hits = {}
local forbidden, sample_writes, port_writes = 0, 0, 0
local joystick_writes, requested_call = {}, nil
local joystick_expected = nil
local function remember_joystick_write(addr, data)
    local pc = cpu.state.PC.value
    if pc >= symbols.disk_audio_compare_joystick and pc < symbols.disk_audio_gate_end then
        joystick_writes[addr] = data
    end
end
wt(0xff01, 0xff03, "joystick selector", remember_joystick_write)
wt(0xff20, 0xff23, "joystick PIA restore", remember_joystick_write)
local previous_gmc, gmc_gap = nil, nil
local values = {}
local test_ay = {}
local ay_index = 0
local no_ssc_ready = false

wt(0xff90, 0xff90, "GIME INIT0", function(_, data) init0 = data end)
wt(0x00ea, 0x00ea, "Disk BASIC operation", function(_, data)
    local pc = cpu.state.PC.value
    if pc < 0x2600 or pc >= 0x3500 or data ~= 2 then return end
    local par2 = b(0xffa2) & 63
    basic_par2 = basic_par2 or par2
    check(par2 == basic_par2, "DSKCON entered with the staging window mapped")
    disk_calls = disk_calls+1
end)
wt(0xff7f, 0xff7f, "MPI selection", function(_, data)
    select = data & 0x33
end)
wt(0xffde, 0xffdf, "ROM mode", function(addr)
    local pc = cpu.state.PC.value
    if pc >= 0x2600 and pc < 0x3500 then probe = addr == 0xffde end
    if live then forbidden = forbidden+1 end
end)
wt(0xff40, 0xff41, "GMC and FDC", function(addr)
    if probe and addr == 0xff40 then
        check(init0 & 4 ~= 0, "Probe ran with SCS disabled")
        local slot = select & 3
        probe_hits[slot] = (probe_hits[slot] or 0)+1
    end
    if live then
        if addr == 0xff40 then forbidden = forbidden+1
        else
            port_writes = port_writes+1
            local now = cpu.total_cycles
            if now and previous_gmc then
                local gap = now-previous_gmc
                gmc_gap = math.min(gmc_gap or gap, gap)
            end
            previous_gmc = now
        end
    end
end)
wt(0xff5c, 0xff5d, "Ladybug AY fixture", function(addr, data)
    if config.ay and select & 3 == config.ay then
        if addr == 0xff5c then ay_index = data & 15
        else test_ay[ay_index] = data end
        if live then port_writes = port_writes+1 end
    end
end)
rt(0xff5d, 0xff5d, "Ladybug AY readback", function()
    if config.ay and select & 3 == config.ay then return test_ay[ay_index] or 0 end
end)
wt(0xff7d, 0xff7d, "SSC reset", function(_, data)
    local pc = cpu.state.PC.value
    if probe or (pc >= 0xa000 and pc < 0xc000) then
        check(init0 & 4 ~= 0, "SSC reset with SCS disabled")
        if not probe and data == 0 then
            ssc_field, ssc_first = b(symbols.fields), true
        end
    end
end)
wt(0xff7e, 0xff7e, "SSC command", function(_, data)
    local pc = cpu.state.PC.value
    if pc >= 0xa000 and pc < 0xc000 then
        check(init0 & 4 ~= 0 and select & 0x30 == 0x30, "SSC command with incorrect SCS or CTS")
        check(b(0xff01) & 8 == 0 and b(0xff03) & 8 ~= 0 and b(0xff23) & 8 ~= 0,
              "SSC command without cartridge analog audio enabled")
        if ssc_first then
            local elapsed = (b(symbols.fields)-ssc_field) & 255
            check(data == 0xaf and elapsed >= 4, "SSC command sent before four field edges")
            ssc_modes = ssc_modes+1
            ssc_min = math.min(ssc_min or elapsed, elapsed)
            ssc_first = false
        else
            check(ssc_field ~= nil, "SSC command without a prior reset")
        end
    end
    if live then port_writes = port_writes+1 end
end)
rt(0xff7e, 0xff7e, "SSC timeout fixture", function()
    if no_ssc_ready then return 0x1f end
end)
wt(0xff93, 0xff93, "FIRQ enable", function(_, data) firq_enable = data end)
local function sample(addr, data)
    local pc = cpu.state.PC.value
    if live and pc >= 0xfe90 and pc <= 0xfec0 then
        sample_writes = sample_writes+1
        values[addr == 0xff22 and data & 2 or data] = true
    end
end
wt(0xff20, 0xff22, "PIA samples", sample)
wt(0xff7a, 0xff7b, "Orchestra samples", sample)

local count, previous_field, total, buckets = 0, nil, 0, {}
local measuring = false
wt(0xff9f, 0xff9f, "Video flip", function()
    if requested_call then
        local callback = requested_call
        requested_call = nil
        callback()
    end
    if not measuring then return end
    local field = b(symbols.fields)
    if previous_field and count < config.flips then
        local elapsed = (field-previous_field) & 255
        count = count+1
        total = total+elapsed
        buckets[elapsed] = (buckets[elapsed] or 0)+1
    end
    previous_field = field
end)

local ports = m.ioport.ports
local space = ports[":row3"].fields["Space"]
local function key(row, mask)
    for _, field in pairs(ports[":row"..row].fields) do
        if field.mask == mask then return field end
    end
    error("Missing keyboard matrix field")
end
space = space or key(3,128)
local coin, service = key(0, 8), key(2,64)
local function seen(id) return b(symbols.aud_seen+id) end

local frames, age, current, ticks_before = 0, 0, 1, 0
local phase, at = "boot", 0

local function call_gateway(address, arg)
    -- At the video I/O write PC points to flip_video's RTS. The temporary
    -- caller is in unused fixed RAM and preserves the game's CC and D.
    requested_call = function()
        if arg then
            joystick_expected = {[0xff01]=b(0xff01)&0x3f, [0xff03]=b(0xff03)&0x3f,
                                 [0xff20]=b(0xff20), [0xff23]=b(0xff23)&0x3f}
        end
        local program = {0x34,0x07,0xcc,0x01,0x58,0xbd,address>>8,address&255,0x35,0x87}
        local scratch = 0x0fb0
        for i, byte in ipairs(program) do w(scratch+i-1, byte) end
        local pc, sp = cpu.state.PC, cpu.state.S
        local resume = pc.value
        sp.value = sp.value-2
        w(sp.value, resume>>8)
        w(sp.value+1, resume&255)
        pc.value = scratch
    end
end

local function check_guards()
    local saved = b(0xffa2)
    for _, page in ipairs({0x3e, 0x3f}) do
        w(0xffa2, page)
        for i=0,15 do
            check(b(0x50f0+i) == 0xa5 and b(0x54f0+i) == 0x5a, "Sprite guard changed")
        end
    end
    w(0xffa2, saved)
end

local options = {{0,0}, {1,1}, {1,2}}
local option_index = 1
local option_cues = {10, 4, 5}
local function start_options()
    local octave, mix = table.unpack(options[option_index])
    w(symbols.aud_octave, octave)
    w(symbols.aud_mix, mix)
    w(symbols.aud_stop_all, 1)
    for _, id in ipairs(option_cues) do
        w(symbols.aud_command+2*id+1, 0)
        w(symbols.aud_command+2*id, 1)
    end
    phase, at = "options", age
end
local function start_source(entry)
    local source, wave, octave, mix = table.unpack(entry)
    w(symbols.aud_source, source)
    w(symbols.aud_wave, wave)
    w(symbols.aud_octave, octave)
    w(symbols.aud_mix, mix)
    ticks_before = word(symbols.aud_ticks)
    at = age
    phase = "switch"
end
local function stats()
    local keys, parts = {}, {}
    for elapsed in pairs(buckets) do keys[#keys+1] = elapsed end
    table.sort(keys)
    for _, n in ipairs(keys) do parts[#parts+1] = n.."x"..buckets[n] end
    return table.concat(parts, ",")
end
local function cue_checks()
    local function go(name)
        phase, at = name, age
    end
    local function move_to_flag(kind)
        local addr = symbols.p4_positions
        w(symbols.game_flags, kind)
        w(symbols.cell_x, b(addr)); w(symbols.cell_y, b(addr+1))
        w(symbols.progress, 0)
        w(symbols.p4_last_nearest, 255); w(symbols.p4_last_nearest+1, 255)
    end
    if phase == "cue_smoke" then
        if age-at < 3 then return end
        space:set_value(1)
        if seen(13) == 0 then return end
        space:set_value(0)
        w(symbols.fuel, 11)
        w(symbols.aw_subfuel, 9)
        w(symbols.aw_drain, b(symbols.p4_params+1)-1)
        go("cue_low")
    elseif phase == "cue_low" and seen(8) > 0 then
        w(symbols.score+1, 1)
        for i=2,3 do w(symbols.score+i, 9) end
        move_to_flag(1)
        go("cue_flag")
    elseif phase == "cue_flag" and seen(6) > 0 then
        check(seen(5) > 0, "Extra-life cue missing")
        w(symbols.flags_left, 1)
        move_to_flag(2)
        go("cue_clear")
    elseif phase == "cue_clear" and seen(11) > 0 then
        check(seen(14) > 0, "Special flag cue missing")
        w(symbols.game_delay, 0)
        w(symbols.fuel, 2)
        w(symbols.aw_subfuel, 8)
        w(symbols.round_no, 2)
        go("cue_challenge")
    elseif phase == "cue_challenge" and seen(1) > 0 then
        check(seen(7) > 0, "Fuel tally cue missing")
        if b(symbols.game_state) == 5 then w(symbols.game_delay, 1) end
        if b(symbols.game_state) == 0 then space:set_value(1) end
        if seen(2) == 0 then return end
        space:set_value(0)
        -- Give the active round a road rock and run the regular collision path.
        local x, y = b(symbols.cell_x), b(symbols.cell_y)
        w(0x1800+32*y+x, 2)
        w(symbols.p4_params+3, 1)
        w(symbols.game_grace, 0)
        w(symbols.lives, 1)
        go("cue_crash")
    elseif phase == "cue_crash" and seen(0) > 0 then
        w(symbols.game_delay, 1)
        go("cue_record")
    elseif phase == "cue_record" and seen(9) > 0 then
        local all = {}
        for i=0,15 do
            check(seen(i) > 0, string.format("Missing gameplay cue %02x", i))
            all[#all+1] = string.format("%02x=%d", i, seen(i))
        end
        check(forbidden == 0, "ROM control write during audio gameplay")
        check_guards()
        print("AUDIO_CUES " .. table.concat(all, " "))
        start_options()
    end
    check(age-at < 210, "Gameplay cue timeout in "..phase)
end

emu.register_frame_done(function()
    frames = frames+1
    check(#refs >= 10, "Expansion taps missing")
    if frames == 180 then emu.keypost('LOADM"NRALLYX":EXEC\n') end
    if not live then
        if b(0xffa0)&63 == 0x38 and b(0xffa1)&63 == 0x39
           and b(0x153e) == 1 and b(0x1530) == 0 and b(0x1535) == 0 and b(symbols.tick) < 5 then
            space:set_value(1)
        end
        if b(0xffa0)&63 ~= 0x38 or b(0xffa1)&63 ~= 0x39
           or b(symbols.aud_mask) ~= config.mask or not (b(symbols.tick) >= 5 and b(symbols.tick) < 128) then
            if frames == 5600 then
                check(false, string.format("Boot or inventory timeout: mask=%02x source=%d PC=%04x menu=%d lock=%d input=%02x tick=%d selected=%d",
                    b(symbols.aud_mask), b(symbols.aud_source), cpu.state.PC.value,
                    b(0x153e),b(0x1535),b(0x153d),b(symbols.tick),b(0x1531))
                    ..string.format(" S=%04x stack=%04x,%04x,%04x,%04x CC=%02x maps=%02x,%02x,%02x active=%d",
                    cpu.state.S.value,word(cpu.state.S.value),word(cpu.state.S.value+2),word(cpu.state.S.value+4),word(cpu.state.S.value+6),flags.value,
                    b(0xffa0),b(0xffa5),b(0xffa6),b(symbols.aud_active)))
            end
            return
        end
        live = true
        check(b(symbols.aud_source) == config.default, "Incorrect probe default")
        local inventory = {}
        for id=0,6 do
            local actual = b(symbols.aud_slots+id)
            check(actual == (config.slots[id] or 255), "Incorrect probe slot for source "..id)
            inventory[#inventory+1] = string.format("%02x", actual)
        end
        check(disk_calls > 2, "Disk BASIC PAR2 check did not observe payload calls")
        check(next(probe_hits) ~= nil, "Expansion scan did not touch any non-FDC slots")
        check(probe_hits[3] == nil, "Expansion probe touched the boot FDC slot")
        if config.skip then check(probe_hits[config.skip] == nil, "DECB ROM signature not skipped") end
        print(string.format("AUDIO_PROBE mask=%02x default=%d slots=%s", config.mask,
            config.default, table.concat(inventory, ",")))
        space:set_value(1)
        coin:set_value(1)
        service:set_value(1)
        start_source(config.sequence[1])
    end
    age = age+1
    if b(symbols.game_state) == 1 then
        space:set_value(0)
        if phase == "switch" or phase == "measure" then w(symbols.game_grace, 255) end
    end
    if age == 9 then coin:set_value(0) service:set_value(0) end
    if phase == "switch" then
        local source, wave, octave, mix = table.unpack(config.sequence[current])
        if age-at < 10 then return end
        check(b(symbols.aud_active) == source, "Switch failed for source "..source)
        check(b(symbols.aud_wave_active) == wave, "Waveform preference was not applied")
        check(word(symbols.aud_ticks) ~= ticks_before, "Logical clock stalled")
        local sampled = source >= 1 and source <= 3
        check(firq_enable == (sampled and 0x20 or 0), "Unexpected FIRQ source")
        check(word(0xfef5) == (sampled and 0xfe90 or symbols.disk_spurious), "Stale FIRQ vector")
        check(flags.value & 0x10 == 0 or cpu.state.PC.value >= 0xfe90,
              "Field IRQ was left masked")
        if sampled then
            local template = source == 1 and "pb1"
                 or (source == 2 and "dac_" or "orch_")..(wave == 0 and "triangle" or "square")
            for offset, byte in ipairs(config.templates[template]) do
                check(b(0xfe8f+offset) == byte, "Incorrect sampled template")
            end
        end
        if config.slots[source] then
            check(select & 3 == config.slots[source] and select & 0x30 == 0x30,
                  "Runtime slot or ROM selector mismatch")
        end
        count, previous_field, total, buckets = 0, nil, 0, {}
        sample_writes, port_writes, values, previous_gmc, gmc_gap = 0, 0, {}, nil, nil
        measuring, phase, at = true, "measure", age
    elseif phase == "measure" then
        check(age-at < 600, "Flip timing collection stalled")
        if count == config.flips then
            local source, wave, octave, mix = table.unpack(config.sequence[current])
            measuring = false
            local sampled = source >= 1 and source <= 3
            if sampled then
                check(sample_writes > 0 and next(values) ~= nil, "Sample handler never ran")
                local first = next(values)
                check(next(values, first) ~= nil, "Sample output never changed")
            else
                check(sample_writes == 0, "Stray sampled output")
            end
            if source == 0 or source == 5 or source == 6 then
                check(port_writes > 0, "PSG did not publish any registers")
            end
            if source == 6 then
                check(ssc_modes > 0 and not ssc_first, "SSC direct-register mode was not reached")
                print(string.format("AUDIO_SSC modes=%d min_reset_fields=%d", ssc_modes, ssc_min))
            end
            if source == 4 then check(port_writes == 0, "Off wrote to PSG hardware") end
            if gmc_gap then check(gmc_gap >= 16, "GMC writes too close") end
            print(string.format(
                "AUDIO_SWITCH source=%d wave=%d octave=%d mix=%d flips=%d fields=%d distribution=%s samples=%d writes=%d",
                source, wave, octave, mix, count, total, stats(), sample_writes, port_writes))
            current = current+1
            if config.cues and source == 2 and wave == 1 then
                call_gateway(symbols.disk_audio_compare_joystick, true)
                phase, at = "joystick", age
            elseif config.sequence[current] then start_source(config.sequence[current])
            elseif config.timeout then
                no_ssc_ready = true
                w(symbols.aud_source, 6)
                phase, at = "timeout", age
            else
                check(forbidden == 0, "ROM control write during audio gameplay")
                print("AUDIO_OK")
                m:exit()
            end
        end
    elseif phase == "joystick" and age-at >= 6 then
        for address, expected in pairs(joystick_expected or {}) do
            local actual = joystick_writes[address]
            local mask = address == 0xff20 and 255 or 0x3f
            check(actual and actual & mask == expected, "Joystick PIA state not restored")
        end
        check(joystick_writes[0xff20] ~= nil and firq_enable == 0x20, "Joystick call did not complete")
        print("AUDIO_JOYSTICK selector, DAC and sound route restored")
        call_gateway(symbols.disk_audio_next_source)
        phase, at = "cycle", age
    elseif phase == "cycle" and age-at >= 6 then
        check(b(symbols.aud_active) == 4 and firq_enable == 0, "Source cycle failed to skip absent Orchestra")
        print("AUDIO_CYCLE DAC to Off, skipping absent Orchestra")
        start_source(config.sequence[current])
    elseif phase == "options" and age-at >= 5 then
        local octave, mix = table.unpack(options[option_index])
        for lane, id in ipairs(option_cues) do
            local track = symbols.aud_tracks+id*8
            local note, level = b(track+4), b(track+5)
            local filtered = (lane == 1 and mix == 2) or (lane ~= 1 and mix == 1)
            check(note > 0 and b(symbols.aud_mixbuf+2*(lane-1)) == note-12*octave
                  and b(symbols.aud_mixbuf+2*(lane-1)+1) == (filtered and level//2 or level),
                  "Octave or mix output mismatch on lane "..lane)
        end
        print(string.format("AUDIO_OPTIONS octave=%d mix=%d verified on three voices", octave, mix))
        option_index = option_index+1
        if options[option_index] then start_options()
        else
            print("AUDIO_OK")
            m:exit()
        end
    elseif phase == "timeout" and age-at >= 10 then
        check(b(symbols.aud_active) == 4 and b(symbols.aud_source) == 4
              and firq_enable == 0 and word(0xfef5) == symbols.disk_spurious,
              "SSC timeout did not recover to Off")
        print("AUDIO_TIMEOUT bounded SSC failure selected Off")
        if config.cues then
            no_ssc_ready = false
            w(symbols.aud_source, 2)
            phase, at = "cue_smoke", age
        else
            print("AUDIO_OK")
            m:exit()
        end
    elseif phase:sub(1,4) == "cue_" then
        if phase ~= "cue_crash" and phase ~= "cue_record" then w(symbols.game_grace, 255) end
        cue_checks()
    end
    if age > 4000 then check(false, "Audio test timed out") end
end)
