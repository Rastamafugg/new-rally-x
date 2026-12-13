-- Run with MAME's debugger enabled. NRALLYX_RE_OUT can override the output
-- directory when starting MAME outside the project root.
local machine = manager:machine()
local cpu = assert(machine.devices[":maincpu"])
local program = assert(cpu.spaces["program"])
local output = os.getenv("NRALLYX_RE_OUT") or "build/nrallyx-re"

local file = assert(io.open(output .. "/maincpu_live.bin", "wb"))
for address = 0, 0x3fff do
    assert(file:write(string.char(program:read_u8(address))))
end
assert(file:close())

-- dasm takes a start address and a byte count, both in hexadecimal.
machine:debugger():command('dasm "' .. output .. '/maincpu.asm",0,4000,1')
