"""Force seven eligible rivals with the original player slot intact in MAME 0.220."""
import os
from pathlib import Path
import re
import subprocess

OUT = Path(__file__).resolve().parents[1] / 'build' / 'capacity-overflow'
LUA = """
local m = manager:machine()
local cpu = m.devices[':maincpu']:debug()
for _,port in ipairs({':P2', ':DSW'}) do
    for _,item in pairs(m:ioport().ports[port].fields) do
        if item.mask == 1 then item.user_value = 1 end
    end
end
local f = 0
local function key(mask, value)
    for _,item in pairs(m:ioport().ports[':P1'].fields) do
        if item.mask == mask then item:set_value(value) end
    end
end
emu.register_frame_done(function()
    f = f + 1
    if f == 860 then key(128,1) elseif f == 866 then key(128,0)
    elseif f == 930 then key(64,1) elseif f == 946 then key(64,0) end
end)
-- Override the loop count and visibility inputs only. Leave the pointer table alone.
cpu:bpset(0x15f7,1,'a=7;logerror "BEGIN %04X",w@8002;g')
cpu:bpset(0x15fc,1,'b@(ix-3)=b@8052;b@(ix-1)=b@8053;g')
cpu:bpset(0x161a,1,'logerror " CAND %04X",ix;g')
cpu:bpset(0x1647,1,'logerror " FULL %04X",ix;g')
cpu:bpset(0x164f,1,'logerror " RETURN %02X %02X %02X",b,b@ix,b@(ix+13);g')
cpu:bpset(0x1618,1,'logerror " END %04X %04X %04X %04X %04X %04X.",w@8002,w@8004,w@8006,w@8008,w@800a,w@800c;g')
"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT/'overflow.lua').write_text(LUA)
    log = OUT/'error.log'
    log.write_text('')
    subprocess.run([os.getenv('MAME', '/usr/games/mame'), 'nrallyx', '-rompath',
                    os.getenv('MAME_ROMPATH', str(Path.home()/'mame/roms')),
                    '-noreadconfig', '-debug', '-debugger', 'none', '-autoboot_script',
                    'overflow.lua', '-autoboot_delay', '0', '-log', '-video', 'none',
                    '-sound', 'none', '-seconds_to_run', '26', '-nothrottle'],
                   cwd=OUT, check=True, timeout=90)
    data = log.read_text()
    records = re.findall(r'BEGIN [^.]+\.', data)
    expected = ('BEGIN 8073 CAND 8093 CAND 80B3 CAND 80D3 CAND 80F3 CAND 8113 '
                'CAND 8133 FULL 8133 RETURN 01 E0 32 END 8073 8113 80F3 80D3 80B3 8093.')
    if not records or len(records) != data.count('BEGIN ') or any(r != expected for r in records):
        raise SystemExit(f'Unexpected overflow trace in {log}')
    print(f'{len(records)} forced passes matched the player and five rivals.')


if __name__ == '__main__':
    main()
