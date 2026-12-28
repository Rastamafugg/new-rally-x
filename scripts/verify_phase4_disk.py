"""Verify disk contents, all handoff RAM and Phase 4 gameplay in MAME."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import zlib

from build_phase4_disk import (
    FIXTURE_OUTPUT, HEADER, IMAGE, IMAGE_BYTES, OUTPUT, PAGES, PAGE_BYTES, RECORD, SECTOR_BYTES,
    ROOT, AUDIO_STUB, build, fixture_pages,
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
        require(raw[index * PAGE_BYTES:(index + 1) * PAGE_BYTES] == pages[page],
                f"emulator RAM mismatch on page {page:02X}")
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
             "p4_object_tiles", "p4_params", "p4_rocks", "p4_positions", "game_flags", "fields")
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
        require(capture.is_file() and capture.read_bytes() == data,
                f"MAME handoff mismatch on page {page:02X}. See {log}")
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
    print("Object tiles, owner guards, fixed IRQ region and audio stub matched.")
    print("Zero gameplay writes to $FF40, $FFDE and $FFDF")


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
    args = parser.parse_args()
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
        require(pages[0x32] == AUDIO_STUB.ljust(PAGE_BYTES, b"\0"), "invalid audio stub page")
        verify_cartridges()
        gameplay = manifest["gameplay"]
        light = verify_themes(pages, gameplay)
        if not args.host_only:
            verify_gameplay_mame(args.mame, args.rompath.resolve(), image, output, pages, gameplay, light)


if __name__ == "__main__":
    main()
