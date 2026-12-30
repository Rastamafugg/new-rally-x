"""Verify disk contents, all handoff RAM and Phase 4 gameplay in MAME."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import zlib
import random

from build_phase4_disk import (
    FIXTURE_OUTPUT, HEADER, IMAGE, IMAGE_BYTES, OUTPUT, PAGES, PAGE_BYTES, RECORD, SECTOR_BYTES,
    ROOT, build, fixture_pages,
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sector_index(track, sector):
    return (track * 18 + sector - 1) * SECTOR_BYTES


def read_files(image):
    require(len(image) == IMAGE_BYTES, "unexpected DECB disk geometry")
    fat_start = sector_index(17, 2)
    fat = image[fat_start:fat_start + 68]
    used = set()
    files = {}
    for offset in range(sector_index(17, 3), sector_index(18, 1), 32):
        entry = image[offset:offset + 32]
        if entry[0] == 0xff:
            break
        if entry[0] == 0:
            continue
        name = entry[:8].decode("ascii").rstrip() + "." + entry[8:11].decode("ascii")
        require(entry[11:13] == b"\x02\0" and name not in files,
                f"{name} has an invalid directory entry")
        granule = entry[13]
        final_bytes = int.from_bytes(entry[14:16], "big")
        require(1 <= final_bytes <= SECTOR_BYTES, f"{name} has an invalid last sector")
        contents = bytearray()
        while True:
            require(granule < 68 and granule not in used, f"{name} has an invalid FAT chain")
            used.add(granule)
            track, half = divmod(granule, 2)
            track += track >= 17
            start = sector_index(track, 1 + 9 * half)
            link = fat[granule]
            if 0xc1 <= link <= 0xc9:
                length = (link - 0xc1) * SECTOR_BYTES + final_bytes
                contents.extend(image[start:start + length])
                break
            contents.extend(image[start:start + 9 * SECTOR_BYTES])
            granule = link
        files[name] = bytes(contents)
    require(used == {index for index, link in enumerate(fat) if link != 0xff},
            "FAT has allocated granules outside the directory chains")
    require(files.keys() == {"NRALLYX.BIN", "NRXPAY.BIN"}, "unexpected DECB file set")
    return files, len(used)


def decode_rle(encoded):
    decoded = bytearray()
    pos = 0
    while pos < len(encoded):
        token = encoded[pos]
        pos += 1
        if token >= 128:
            require(pos < len(encoded), "truncated run")
            decoded.extend(encoded[pos:pos + 1] * (token - 128 + 3))
            pos += 1
        else:
            end = pos + token + 1
            require(end <= len(encoded), "truncated literal")
            decoded.extend(encoded[pos:end])
            pos = end
        require(len(decoded) <= PAGE_BYTES, "decoded page overflow")
    return bytes(decoded)


def verify_payload(payload):
    require(len(payload) >= 512 and len(payload) % SECTOR_BYTES == 0,
            "payload must be sector aligned")
    magic, version, count, sectors, crc = HEADER.unpack_from(payload)
    require((magic, version, count, sectors) == (b"NRXD", 1, 16, len(payload) // 256),
            "invalid payload header")
    require(zlib.crc32(payload[HEADER.size:512]) == crc, "header CRC mismatch")
    pos = 512
    pages = {}
    for index, expected in enumerate(PAGES):
        page, codec, length, checksum = RECORD.unpack_from(payload, HEADER.size + index * RECORD.size)
        require(page == expected and codec in (0, 1) and 0 < length <= PAGE_BYTES,
                f"invalid page record {index}")
        end = pos + length
        next_page = (end + 255) & ~255
        require(next_page <= len(payload) and not any(payload[end:next_page]),
                f"invalid page padding at {page:02X}")
        page_data = payload[pos:end]
        if codec == 1:
            page_data = decode_rle(page_data)
        require(len(page_data) == PAGE_BYTES and zlib.crc32(page_data) == checksum,
                f"size or CRC mismatch on page {page:02X}")
        pages[page] = page_data
        pos = next_page
    require(pos == len(payload), "extra sectors after payload")
    return pages


def verify_handoff_page(page, actual, expected):
    if page == 0x38:
        inventory = actual[0x1500:0x150e]
        require(inventory[:6] == bytes((0x16, 2, 0, 0, 0, 0))
                and inventory[7:] == b"\xff" * 7, "stock FDC audio inventory mismatch")
        # The saved selector byte contains the machine's open-bus value.
        expected = expected[:0x1500] + inventory + expected[0x150e:]
    require(actual == expected, f"emulator RAM mismatch on page {page:02X}")


def verify_audio(pages, manifest):
    from build_phase4_audio import timing_spec

    audio = manifest["gameplay"]["audio"]
    symbols = audio["symbols"]
    page = pages[0x32]
    size = symbols["audio_end"] - 0xa000
    require(9 < size <= PAGE_BYTES and size == manifest["pages"]["32"]["source_bytes"]
            and not any(page[size:]), "audio page size or padding mismatch")
    for offset, target in zip((0, 3, 6), ("audio_tick", "audio_switch", "audio_post")):
        require(page[offset:offset+3] == struct.pack(">BH", 0x7e, symbols[target]),
                f"incorrect audio entry vector at {0xa000+offset:04x}")
    for name, reported in audio["templates"].items():
        actual = symbols[f"firq_{name}_end"] - symbols[f"firq_{name}"]
        require(actual == reported and 0 < actual <= 48, f"invalid {name} FIRQ template length")
    require(0 < audio["gateway_bytes"] <= 0x200 and pages[0x3f][0x1ef4] == 0x7e
            and pages[0x3f][0x1ef7] == 0x7e, "invalid audio gateways or interrupt vectors")
    desc = symbols["audio_cues"] - 0xa000
    for index, cue in enumerate(timing_spec()):
        address, flags, _ = struct.unpack_from(">HBB", page, desc+4*index)
        end = symbols["audio_pitches"] - 0xa000
        pos = address - 0xa000
        require(desc+64 <= pos < end and flags & 3 < 3 and bool(flags & 0x80) == cue["loops"],
                f"invalid descriptor for {cue['id']}")
        length = 0
        while pos+2 <= end:
            ticks = struct.unpack_from(">H", page, pos)[0]
            if not ticks:
                break
            require(pos+4 <= end and page[pos+2] <= 72 and page[pos+3] <= 15,
                    f"invalid command in {cue['id']}")
            length += ticks
            pos += 4
        else:
            raise ValueError(f"missing terminator for {cue['id']}")
        spec_ticks = cue["loop_frame"] if cue["loops"] else cue["duration_frames"]
        require(length == (spec_ticks if spec_ticks is not None else 24),
                f"incorrect duration for {cue['id']}: {length}")
    print(f"Audio page {size}/{PAGE_BYTES} bytes, gateways {audio['gateway_bytes']}/512 bytes, "
          f"16 cue streams, FIRQ templates {audio['templates']}")


def verify_mame(mame, rompath, image, output, pages, expected_failure=None):
    capture = output / f"{image.stem}-handoff.bin"
    capture.unlink(missing_ok=True)
    lua = output / f"verify-{image.stem}.lua"
    lua.write_text(f"""
local m = manager:machine()
local cpu = m.devices[":maincpu"]
local mem = cpu.spaces["program"]
local pc = cpu.state["PC"]
local frames = 0
emu.register_frame_done(function()
    frames = frames + 1
    if frames == 180 then emu.keypost('LOADM"NRALLYX":EXEC\\n') end
    local status = mem:read_u8(0x35ff)
    if status >= 0xe1 and status <= 0xe6 and frames > 180
        and pc.value >= 0x8000 and mem:read_u8(0x2600) == 0x34
        and (mem:read_u8(0xffa1) & 0x3f) == 0x39 then
        assert((mem:read_u8(0xffa2) & 0x3f) == 0x3a, "Loader did not restore BASIC PAR2")
        print(string.format("Loader status %02X", status))
        m:exit()
    end
    if pc.value ~= 0x2000 or mem:read_u8(0x2000) ~= 0x20
        or mem:read_u8(0x2001) ~= 0xfe then return end
    if cpu.state["S"].value ~= 0x1fff or (mem:read_u8(0xffa0) & 0x3f) ~= 0x38
        or (mem:read_u8(0xffa1) & 0x3f) ~= 0x39
        or (mem:read_u8(0xffa7) & 0x3f) ~= 0x3f then
        print("Unexpected handoff stack or MMU mapping")
        m:exit()
        return
    end
    local f = assert(io.open({json.dumps(capture.as_posix())}, "wb"))
    local window = mem:read_u8(0xffa2)
    for _, page in ipairs({{{", ".join(map(str, PAGES))}}}) do
        mem:write_u8(0xffa2, page)
        local data = {{}}
        for i = 0x4000, 0x5fff do data[#data+1] = string.char(mem:read_u8(i)) end
        f:write(table.concat(data))
    end
    mem:write_u8(0xffa2, window)
    f:close()
    print(string.format("Handoff PC=%04X S=%04X frame=%d", pc.value, cpu.state["S"].value, frames))
    m:exit()
end)
""")
    result = subprocess.run(
        [mame, "coco3", "-ram", "512K", "-rompath", str(rompath), "-flop1", str(image),
         "-video", "none", "-sound", "none", "-nothrottle", "-seconds_to_run", "180",
         "-autoboot_delay", "0", "-autoboot_script", str(lua)],
        cwd=output, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        timeout=90, check=False,
    )
    log = output / f"mame-{image.stem}.log"
    log.write_text(result.stdout)
    if expected_failure is not None:
        status = f"Loader status {expected_failure:02X}"
        require(result.returncode == 0 and status in result.stdout and not capture.exists(),
                f"MAME did not reject {image.stem} as expected. See {log}")
        return f"{image.stem} rejected with {expected_failure:02X}"
    require(result.returncode == 0 and capture.is_file(),
            f"MAME did not reach the synthetic entry point. See {log}")
    raw = capture.read_bytes()
    for index, page in enumerate(PAGES):
        verify_handoff_page(page, raw[index * PAGE_BYTES:(index + 1) * PAGE_BYTES], pages[page])
    require(len(raw) == len(PAGES) * PAGE_BYTES, "unexpected RAM capture size")
    return next(line for line in result.stdout.splitlines() if line.startswith("Handoff "))



def verify_cartridges():
    baseline = OUTPUT / "cartridge-baseline.sha256"
    rows = baseline.read_text().splitlines()
    require(len(rows) == 6, "expected six cartridge hashes in the baseline")
    names = set()
    for row in rows:
        expected, name = row.split(maxsplit=1)
        require(name not in names, f"duplicate cartridge baseline entry {name}")
        names.add(name)
        actual = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        require(actual == expected, f"cartridge ROM changed: {name}")
    print("All six cartridge SHA-256 hashes match the baseline")


def verify_themes(pages, gameplay):
    patch = pages[0x3d][0x1c00:]
    source = 0
    light = {}
    for target in (0x3a, 0x37):
        require(patch[source] == target, "theme patch target mismatch")
        size = patch[source+1]
        require(0 < size < 128 and size % 3 == 0, "invalid theme dictionary size")
        source += 2
        dictionary = [struct.unpack_from(">HB", patch, i) for i in range(source, source+size, 3)]
        source += size
        data = bytearray(pages[target])
        offset = 0
        done = False
        while not done:
            require(source+3 <= len(patch), "theme patch index stream overflow")
            group = int.from_bytes(patch[source:source+3], "big")
            source += 3
            for shift in (18, 12, 6, 0):
                index = (group >> shift) & 63
                if index == 63:
                    done = True
                    break
                require(index < len(dictionary), "theme patch dictionary index overflow")
                delta, mask = dictionary[index]
                offset += delta
                require(offset < PAGE_BYTES, "theme patch target page overflow")
                data[offset] ^= mask
        light[target] = bytes(data)
        require(hashlib.sha256(data).hexdigest() == gameplay["light_sha256"][f"{target:02X}"],
                f"XOR patch does not reconstruct the assembled Light page {target:02X}")
    require(not any(patch[source:]) and source+1 == gameplay["theme_patch_bytes"],
            "invalid theme patch trailer")
    return light


def verify_gameplay_mame(mame, rompath, image, output, pages, gameplay, light):
    output = output / "gameplay"
    output.mkdir(exist_ok=True)
    symbols = gameplay["symbols"]
    hooks = ("draw_visible", "p4_span_nonempty", "disk_column_staged", "disk_hud_theme",
             "p4_object_tiles", "p4_params", "p4_rocks", "p4_positions", "game_flags", "fields",
             "aud_seen", "aud_active")
    symbols_lua = ", ".join(f"{name}={addr}" for name, addr in symbols.items()
                            if name in hooks or name.startswith(("p4_bank_", "p4_draw_", "p4_undo_")))
    lua = output / "verify-gameplay.lua"
    lua.write_text(f"local symbols = {{{symbols_lua}}}\nlocal pages = {{{', '.join(map(str, PAGES))}}}\n"
                   + Path(__file__).with_suffix(".lua").read_text())
    for pattern in ("handoff-*.bin", "column-*.bin", "dark-*.bin", "light-*.bin", "reversed-*.bin"):
        for path in output.glob(pattern):
            path.unlink()
    trace = output / "error.log"
    trace.unlink(missing_ok=True)
    result = subprocess.run(
        [mame, "coco3", "-ram", "512K", "-rompath", str(rompath), "-flop1", str(image),
         "-video", "none", "-sound", "none", "-nothrottle", "-seconds_to_run", "180",
         "-noreadconfig", "-debug", "-debugger", "none", "-log",
         "-autoboot_delay", "0", "-autoboot_script", str(lua)],
        cwd=output, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        timeout=90, check=False,
    )
    log = output / "mame-gameplay.log"
    log.write_text(result.stdout)
    for page, data in pages.items():
        capture = output / f"handoff-{page:02x}.bin"
        require(capture.is_file(), f"MAME did not capture page {page:02X}. See {log}")
        verify_handoff_page(page, capture.read_bytes(), data)
    print(f"MAME handoff matched all {len(pages)*PAGE_BYTES} bytes across {len(pages)} pages")
    require(result.returncode == 0 and "GAMEPLAY_OK" in result.stdout and "[LUA ERROR]" not in result.stdout,
            f"MAME gameplay checks did not complete. See {log}")
    require("GAMEPLAY_PORT_WRITE" not in trace.read_text(), f"gameplay wrote to a ROM control port. See {trace}")
    for page in light:
        for label, expected in (("dark", pages[page]), ("light", light[page]), ("reversed", pages[page])):
            require((output / f"{label}-{page:02x}.bin").read_bytes() == expected,
                    f"emulated {label} patch differs on page {page:02X}")
    state = (output / "column-state.bin").read_bytes()
    row, col, length = (state[symbols[name]] for name in ("ty", "strip_pos", "rows_left"))
    require(row < 84 < row+length and col < 96, "MAME did not sample a column across row 84")
    packed = [(output / f"column-{page:02x}.bin").read_bytes() for page in (0x30, 0x31)]
    require((output / "column-ids.bin").read_bytes() ==
            bytes(packed[y//84][96*(y%84) + col] for y in range(row, row+length)),
            "MAME column IDs diverged across row 84")
    print(next(line for line in result.stdout.splitlines() if line.startswith("GAMEPLAY_OK")))
    print(f"Column {col} rows {row} through {row+length-1} matched. Dark, Light and reversed pages matched.")
    print("Object tiles, owner guards, fixed IRQ region and audio code matched.")
    print("Zero gameplay writes to $FF40, $FFDE and $FFDF")


def verify_presentation_mame(mame, rompath, image, output, gameplay):
    work = output / ("presentation-modern" if Path(mame).suffix.lower()=='.exe' else "presentation")
    work.mkdir(exist_ok=True)
    local_image=work/image.name
    shutil.copyfile(image,local_image)
    symbols = dict(gameplay['symbols'], **gameplay['presentation']['symbols'])
    lua = work/'verify.lua'
    rng = random.Random(0x5123d)
    (work/'random-low.bin').write_bytes(bytes(rng.randrange(256) for _ in range(0xb00)))
    (work/'random-settings.bin').write_bytes(bytes(rng.randrange(256) for _ in range(0xe0)))
    lua.write_text('local s = {' + ','.join(f'{k}={v}' for k,v in symbols.items()) + '}\n'
        + 'local m = type(manager.machine)=="function" and manager:machine() or manager.machine\n'
          'local dbg = type(m.devices[":maincpu"].debug)=="function" and m.devices[":maincpu"]:debug() or m.devices[":maincpu"].debug\n'
          'dbg:bpset(0x2000, '
          '\"(b@ffa0&3f)==38 && (b@ffa1&3f)==39 && s==1fff\", '
          '\"load random-low.bin,0,b00;load random-settings.bin,1520,e0;g\")\n'
        + Path(__file__).with_name('verify_phase4_presentation.lua').read_text())
    result = subprocess.run([mame,'coco3','-ram','512K','-rompath',str(rompath),
        '-flop1',str(local_image),'-video','none','-sound','none','-nothrottle',
        '-noreadconfig','-debug','-debugger','none','-log','-seconds_to_run','240',
        '-autoboot_delay','0','-autoboot_script',str(lua)],cwd=work,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
    log=work/'mame-presentation.log'
    log.write_text(result.stdout)
    for line in result.stdout.splitlines():
        if line.startswith('PRESENTATION_'): print(line)
    require(result.returncode==0 and 'PRESENTATION_OK' in result.stdout
            and 'PRESENTATION_FAIL' not in result.stdout, f'Presentation verification failed. See {log}')
    require('PRESENTATION_PORT_WRITE' not in (work/'error.log').read_text(),
            'Presentation/gameplay cycle wrote a ROM control port')


def verify_presentation(pages, gameplay):
    menu = gameplay['presentation']
    symbols = menu['symbols']
    size = symbols['pres_end']-0xd000
    require(0 < size == menu['bytes'] <= 0xc00 and menu['headroom_bytes']==0xc00-size,
            'Presentation exceeds its page 3D reservation')
    require(symbols['pres_code_end']==symbols['pres_font']
            and symbols['pres_font_end']-symbols['pres_font']==menu['font_bytes'],
            'Presentation code/font boundaries disagree')
    require(pages[0x3d][0x1000]==0x7e and pages[0x3d][0x1003]==0x7e
            and not any(pages[0x3d][0x1000+size:0x1c00]),
            'Presentation entry points or headroom damaged')
    require(gameplay['car_draw_bytes']['3D']<=0xda0 and menu['screen_count']==6,
            'Presentation overlaps sprites or has missing screens')
    print(f"Presentation {size}/3072 bytes ({menu['headroom_bytes']} free), "
          f"code {menu['code_bytes']}, original glyphs {menu['font_bytes']}, data {menu['data_bytes']}")



def verify_expansion_audio(mame, rompath, image, output, page, gameplay):
    """MAME 0.277+ has an SSC and Orchestra-90 plus Lua bus taps for AY."""
    probes = output / "audio"
    probes.mkdir(exist_ok=True)
    # Synthetic, non-executable ROMs. The second bank differs from the first.
    # The alternate image deliberately presents a DECB signature in bank zero.
    gmc = probes / "banked.rom"
    gmc.write_bytes(bytes(0x4000) + bytes([0x5a]) * 0x4000)
    decb = probes / "decb-signature.rom"
    rom = bytearray(gmc.read_bytes())
    rom[6:8] = b"\x00\xea"
    decb.write_bytes(rom)
    # MAME's CoCo PSG is a different device at $FF5E/F. The Lua fixture
    # models the requested $FF5C/D AY bus, including MPI slot selection.
    variants = (
        ("gmc", ((1, "gmc"), (3, "ssc")), gmc, 0x77, 0, {0: 0, 5: 1}, 1, None,
         ((0,0,0,0), (1,0,0,0), (2,0,0,0), (2,1,1,1), (4,0,0,0),
          (5,0,1,2), (6,0,0,1), (4,0,0,0)), True, True),
        ("ay", ((3, "ssc"),), None, 0x76, 5, {5: 1}, 1, None,
         ((5,0,0,0), (4,0,0,0)), False, False),
        ("ssc", ((2, "orch90"), (3, "ssc")), None, 0x5e, 6, {3: 1}, None, None,
         ((6,0,0,0), (4,0,0,0)), True, False),
        ("orchestra", ((1, "gmc"), (2, "orch90")), decb, 0x1e, 3, {3: 1}, None, 0,
         ((3,0,0,0), (3,1,1,2), (4,0,0,0)), False, False),
    )
    fields = ("fields", "tick", "disk_spurious", "aud_mask", "aud_slots", "aud_source", "aud_wave",
              "aud_wave_active", "aud_octave", "aud_mix", "aud_active", "aud_ticks", "aud_seen",
              "score", "game_state", "game_delay", "game_grace", "flags_left", "round_no",
              "game_flags", "aw_subfuel", "aw_drain", "fuel", "lives", "cell_x", "cell_y",
              "progress", "p4_positions", "p4_params", "p4_last_nearest", "aud_tracks",
              "aud_command", "aud_stop_all", "aud_mixbuf", "disk_audio_compare_joystick",
              "disk_audio_gate_end", "disk_audio_next_source")
    symbols = ",".join(f"{key}={gameplay['symbols'][key]}" for key in fields)
    audio = gameplay["audio"]
    templates = {}
    for name, size in audio["templates"].items():
        start = audio["symbols"][f"firq_{name}"] - 0xa000
        templates[name] = "{" + ",".join(map(str, page[start:start+size])) + "}"
    template_lua = ",".join(f"{key}={value}" for key, value in templates.items())
    test_lua = Path(__file__).with_name("verify_phase4_audio.lua").read_text()

    def run(variant):
        name, devices, cart, mask, default, slots, ay, skip, sequence, timeout, cues = variant
        work = probes / name
        work.mkdir(exist_ok=True)
        disk = work / image.name
        shutil.copyfile(image, disk)
        args = ["-ext", "multi", "-ext:multi:slot4", "fdc"]
        for slot, device in devices:
            args.extend((f"-ext:multi:slot{slot}", device))
        if cart:
            args.extend(("-cart2", str(cart)))
        values = ",".join("{" + ",".join(map(str, entry)) + "}" for entry in sequence)
        slot_lua = ",".join(f"[{key}]={value}" for key, value in slots.items())
        lua = work / "audio.lua"
        lua.write_text(
            f"local symbols = {{{symbols}}}\n"
            f"local config = {{mask={mask},default={default},slots={{{slot_lua}}},"
            f"ay={ay if ay is not None else 'nil'},skip={skip if skip is not None else 'nil'},"
            f"timeout={str(timeout).lower()},cues={str(cues).lower()},flips=64,"
            f"sequence={{{values}}},templates={{{template_lua}}}}}\n" + test_lua)
        command = [mame, "coco3", "-ram", "512K", "-rompath", str(rompath), "-flop1", str(disk),
                   "-video", "none", "-sound", "none", "-nothrottle", "-seconds_to_run", "180",
                   "-noreadconfig", "-autoboot_delay", "0", "-autoboot_script", str(lua), *args]
        result = subprocess.run(command, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=120, check=False)
        log = work / "mame-audio.log"
        log.write_text(result.stdout)
        return name, log, result

    with ThreadPoolExecutor(max_workers=len(variants)) as pool:
        results = list(pool.map(run, variants))
    failures = []
    for name, log, result in results:
        for line in result.stdout.splitlines():
            if line.startswith("AUDIO_"):
                print(f"{name} {line}")
        if result.returncode != 0 or "AUDIO_OK" not in result.stdout or "LUA ERROR" in result.stdout:
            failures.append(f"{name} ({log})")
    require(not failures, "Expansion audio verification failed for " + ", ".join(failures))

def corrupted_fixtures(disk, output):
    directory = sector_index(17, 3)
    entry = next(offset for offset in range(directory, sector_index(18, 1), 32)
                 if disk[offset:offset + 11] == b"NRXPAY  BIN")
    granule = disk[entry + 13]
    fat_link = sector_index(17, 2) + granule
    track, half = divmod(granule, 2)
    track += track >= 17
    header = sector_index(track, 1 + 9 * half)
    for name, offset, replacement, status in (
        ("fat-cycle", fat_link, granule, 0xe2),
        ("header-crc", header + 8, disk[header + 8] ^ 1, 0xe5),
        ("page-crc", header + 513, disk[header + 513] ^ 1, 0xe5),
    ):
        corrupt = output / f"{name}.dsk"
        bad = bytearray(disk)
        bad[offset] = replacement
        corrupt.write_bytes(bad)
        yield corrupt, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fixture", action="store_true", help="build and verify a synthetic disk")
    parser.add_argument("--mame", default=shutil.which("mame") or "/usr/games/mame")
    parser.add_argument("--rompath", type=Path, default=Path.home() / "mame" / "roms")
    parser.add_argument("--host-only", action="store_true", help="skip emulation")
    parser.add_argument("--audio-mame", help="MAME 0.277+ executable for expansion and timing checks")
    parser.add_argument("--audio-rompath", type=Path, help="ROM directory for expansion checks")
    parser.add_argument("--audio-only", action="store_true", help="skip legacy gameplay emulation")
    parser.add_argument("--presentation-only", action="store_true", help="run native menu emulation without legacy gameplay")
    args = parser.parse_args()
    if args.audio_only and (not args.audio_mame or args.host_only or args.fixture):
        parser.error("--audio-only requires --audio-mame and a gameplay disk")
    output = (args.output or (FIXTURE_OUTPUT if args.fixture else OUTPUT)).resolve()
    image = args.image or (output / "fixture.dsk" if args.fixture else IMAGE)
    image = image.resolve()
    if args.fixture:
        expected = fixture_pages()
        build(expected, output, image)
    disk = image.read_bytes()
    files, granules = read_files(disk)
    payload = files["NRXPAY.BIN"]
    pages = verify_payload(payload)
    loader = files["NRALLYX.BIN"]
    require(loader[:1] == b"\0" and loader[3:5] == b"\x26\0"
            and loader[-5:] == b"\xff\0\0\x26\0"
            and 0 < int.from_bytes(loader[1:3], "big") == len(loader) - 10 <= 4096,
            "invalid DECB loader packet")
    print(f"Host verified {len(pages)} pages, {len(disk)} disk bytes, {granules}/68 granules")
    print(f"SHA-256 {hashlib.sha256(disk).hexdigest()}")
    if args.fixture:
        require(all(pages[page] == expected[page].ljust(PAGE_BYTES, b"\0") for page in PAGES),
                "fixture data does not match the decoded payload")
        if not args.host_only:
            rompath = args.rompath.resolve()
            handoff = verify_mame(args.mame, rompath, image, output, pages)
            print(f"{handoff}, {len(pages) * PAGE_BYTES} RAM bytes matched")
            for corrupt, status in corrupted_fixtures(disk, output):
                print(verify_mame(args.mame, rompath, corrupt, output, pages, status))
    else:
        manifest = json.loads((output / "manifest.json").read_text())
        require(manifest["image_sha256"] == hashlib.sha256(disk).hexdigest()
                and manifest["granules_used"] == granules, "disk and manifest do not match")
        for page, data in pages.items():
            require(manifest["pages"][f"{page:02X}"]["sha256"] == hashlib.sha256(data).hexdigest(),
                    f"manifest page hash mismatch on {page:02X}")
        verify_audio(pages, manifest)
        verify_cartridges()
        gameplay = manifest["gameplay"]
        verify_presentation(pages, gameplay)
        light = verify_themes(pages, gameplay)
        if not args.host_only and not args.audio_only:
            verify_presentation_mame(args.mame, args.rompath.resolve(), image, output, gameplay)
            if not args.presentation_only:
                verify_gameplay_mame(args.mame, args.rompath.resolve(), image, output, pages, gameplay, light)
        if args.audio_mame and not args.host_only:
            verify_expansion_audio(args.audio_mame, (args.audio_rompath or args.rompath).resolve(),
                                   image, output, pages[0x32], gameplay)


if __name__ == "__main__":
    main()
