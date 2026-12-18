#!/usr/bin/env python3
"""Boot the GMC image in MAME and check raster output and CPU-cycle traces."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import shutil

from PIL import Image

from compile_scroll_demo import (
    GUARD, GUARD_BYTE, OUT, PALETTE, ROOT, VIEW_HEIGHT, load_hud, CROP, vehicle, ROUTE,
)

PHASES = (
    "frame_start", "sprite_restore_start", "hud_erase_start", "edge_start",
    "hud_draw_start", "radar_start", "sprite_draw_start", "frame_end",
    "flip_start", "flip_end",
)
PHASE_NAMES = (
    "input", "sprite_restore", "hud_erase", "edge_stream",
    "hud_draw", "radar_fuel", "sprite_draw_and_commit",
)


def run_mame(symbols, seconds):
    debugger = OUT / "measure.cmd"
    lines = [
        f'bp {symbols[phase]:x},1,{{logerror "NRX {i} %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d",'
        "totalcycles,b@0,b@1,b@7,b@6,b@9,b@8,b@20,w@25,b@24,b@22,w@2b,b@2d,b@2e,b@c,b@30;g}"
        for i, phase in enumerate(PHASES)
    ]
    debugger.write_text("\n".join(lines + ["g"]) + "\n")
    lua = OUT / "verify.lua"
    lua.write_text(f"""
local machine = manager:machine()
local dbg = machine:debugger()
for line in io.lines("{debugger.as_posix()}") do dbg:command(line) end
emu.register_stop(function()
    local console = machine:debugger().consolelog
    for i = 1, #console do print(console[i]) end
end)
local screen = machine.screens[":rgb"]
local mem = machine.devices[":maincpu"].spaces["program"]
local captures = {{180, 240, 420, 480, 780, 840}}
local ports = machine:ioport().ports
local flash = ports[":row0"]:field(0x40)
local h = ports[":row1"]:field(0x01)
local space = ports[":row3"]:field(0x80)
local border = ports[":row0"]:field(0x04)
local left = ports[":row3"]:field(0x20)
local up = ports[":row3"]:field(0x08)
local d = ports[":row0"]:field(0x10)
local s = ports[":row2"]:field(0x08)
local test_at = math.floor({seconds} * 59.9) - 63
local fields, first_play_field = 0, nil
emu.register_frame_done(function()
    fields = fields + 1
    if not first_play_field then
        if mem:read_u8(0x10c) ~= 0x7e or mem:read_u8(7) ~= 1 then return end
        first_play_field = fields
    end
    local frames = fields - first_play_field + 1
    if frames == 120 or frames == 700 then flash:set_value(1) end
    if frames == 145 or frames == 725 then flash:set_value(0) end
    if frames == 320 or frames == 640 then h:set_value(1) end
    if frames == 345 or frames == 665 then h:set_value(0) end
    local offset = fields - test_at
    if offset == 0 then
        space:set_value(1)
        border:set_value(1)
    elseif offset == 8 then
        space:set_value(0)
        border:set_value(0)
    elseif offset == 11 then
        left:set_value(1)
        up:set_value(1)
    elseif offset == 25 then
        left:set_value(0)
        up:set_value(0)
    elseif offset == 29 then
        d:set_value(1)
        s:set_value(1)
    elseif offset == 43 then
        d:set_value(0)
        s:set_value(0)
    elseif offset == 46 then
        space:set_value(1)
        border:set_value(1)
    elseif offset == 54 then
        space:set_value(0)
        border:set_value(0)
    end
    local i, candidate
    for group, start in ipairs(captures) do
        if frames >= start and frames < start + 16 then
            i, candidate = group, frames - start + 1
            break
        end
    end
    if not i then return end
    local tick = mem:read_u8(7)
    local saved = mem:read_u8(0xffa2)
    local bad = 0
    for p = 0x10, 0x1f do
        mem:write_u8(0xffa2, p)
        for k = 0, 31 do
            local address = 0x4000 + k * 256 + {GUARD_BYTE}
            if mem:read_u8(address) ~= {GUARD[0]} or mem:read_u8(address + 1) ~= {GUARD[1]} then
                bad = bad + 1
            end
        end
    end
    mem:write_u8(0xffa2, saved)
    print(string.format("NRXGUARD %d %d %d %d", i, candidate, tick, bad))
    screen:snapshot(string.format("{OUT.as_posix()}/candidate_%02d_%d.png", i, candidate))
end)
""")
    env = os.environ.copy()
    env.setdefault("SDL_VIDEODRIVER", "dummy")
    command = [
        "mame", "coco3", "-ext", "games_master", "-cart", str(ROOT / "build/nrallyx-scroll-demo.rom"),
        "-ramsize", "512K", "-video", "none", "-sound", "none", "-nothrottle",
        "-seconds_to_run", str(seconds), "-debug", "-debugger", "none", "-log",
        "-autoboot_script", str(lua), "-autoboot_delay", "0",
        "-snapview", "RGB", "-nosnapbilinear", "-noreadconfig",
        "-rompath", os.environ.get("MAME_ROMPATH", str(Path.home() / "mame/roms")),
    ]
    result = subprocess.run(command, cwd=OUT, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=90)
    (OUT / "mame.log").write_text(result.stdout)
    if result.returncode:
        raise RuntimeError(f"MAME exited with {result.returncode}. See {OUT / 'mame.log'}")
    return result.stdout + (OUT / "error.log").read_text()


def read_trace(log):
    phases = {}
    completed = []
    for values in re.findall(r"NRX " + " ".join([r"(\d+)"]*17), log):
        phase, cycles, x, y, tick, page, manual, profiler, mode, distance, fraction, field, player_distance, player_fraction, reverse, keys, flash = map(int, values)
        if phase == 0:
            phases = {}
        phases[phase] = cycles
        if phase != 9 or len(phases) != 10:
            continue
        breakdown = {name: phases[i+1] - phases[i] for i, name in enumerate(PHASE_NAMES)}
        breakdown["vblank_flip"] = phases[9] - phases[8]
        completed.append(dict(x=x, y=y, tick=tick, page=page, phases=breakdown,
                              manual=manual, profiler=profiler, mode=mode, distance=distance, fraction=fraction, field=field, player_distance=player_distance, player_fraction=player_fraction, reverse=reverse, keys=keys, flash=flash,
                              active=sum(breakdown.values()), flip_clock=phases[9]))
    return completed


def gime_rgb(value):
    return tuple((((value >> high) & 1) * 2 + ((value >> low) & 1)) * 85
                 for high, low in ((5, 2), (4, 1), (3, 0)))


def expected_pixels(terrain, frame):
    x, y, tick = (frame[k] for k in ("x", "y", "tick"))
    screen = [bytearray(terrain[row*256+x:row*256+x+160]) for row in range(y, y+VIEW_HEIGHT)]
    if frame['mode']:
        for row in range(224): screen[row][112:160] = bytes(48)
    entries, anchors = load_hud()
    fx, fy = anchors["fuel"]
    rx, ry = anchors["radar"]
    for row, byte_column, ink in entries:
        screen[row][112 + byte_column] = ink
    for i in range(22):
        screen[fy][fx+i] = 0x33 if i + (tick >> 3 & 15) < 22 else 0xff
    player_ink = 0 if frame["flash"] and frame["field"] & 8 else 0x11
    for i in reversed(range(6)):
        offset = frame["player_distance"] if i == 0 else (frame["distance"] + 88*i) % len(ROUTE)
        sx, sy, _ = ROUTE[offset]
        col = rx + CROP[0] + (sx + 8)//24
        row = ry + 2*(CROP[1] + (sy + 8)//24)
        screen[row][col] = screen[row+1][col] = player_ink if i == 0 else 0xbb
    for i in range(6):
        distance=frame['player_distance'] if i==0 else (frame['distance']+88*i)%len(ROUTE)
        sx,sy,d = ROUTE[distance]
        if i==0 and frame['reverse']: d=ROUTE[(distance-1)%len(ROUTE)][2]^2
        for dy,row in enumerate(vehicle(1 if i==0 else 2,d)):
            for dx,color in enumerate(row):
                if color is None: continue
                xx=sx+dx-2*x; yy=sy+dy-y
                shift=4 if xx%2==0 else 0
                screen[yy][xx//2]=(screen[yy][xx//2] & (15 if shift else 240)) | (color<<shift)
    palette = [gime_rgb(ink) for ink in PALETTE]
    return [palette[pixel] for row in screen for byte in row for pixel in (byte >> 4, byte & 15)]


def verify_raster(frames, guards):
    terrain = (OUT / "terrain.bin").read_bytes()
    shots = []
    owners = set()
    positions = set()
    for group in range(1, 7):
        for _, candidate, sampled_tick, _ in (entry for entry in guards if entry[0] == group):
            path = OUT / f"candidate_{group:02d}_{candidate}.png"
            with Image.open(path) as raw:
                frame_image = raw.convert("RGB")
            if frame_image.size != (640, 240):
                raise RuntimeError(f"Unexpected MAME RGB snapshot dimensions: {frame_image.size}")
            image_pixels = list(frame_image.crop((0, 8, 640, 8 + VIEW_HEIGHT)).getdata())
            if image_pixels[::2] != image_pixels[1::2]:
                continue
            for frame in frames:
                position = frame["x"], frame["y"]
                required_page={1:0x18,2:0x10,3:0x10,4:0x18}.get(group)
                if required_page is not None and frame['page']!=required_page: continue
                if ((sampled_tick - frame["tick"]) & 255) not in (0, 1, 2) :
                    continue
                black = bool(frame["flash"] and frame["field"] & 8)
                if group >= 5 and (not frame["flash"] or black != (group == 5)):
                    continue
                if image_pixels[::2] != expected_pixels(terrain, frame):
                    continue
                target = OUT / f"shot_{group:02d}.png"
                shutil.copyfile(path, target)
                owners.add(frame["page"])
                positions.add(position)
                shots.append(dict(flash=frame["flash"], black=black, file=target.name, sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                                  mode=frame["mode"], tick=frame["tick"], x=2*position[0], y=position[1], page=frame["page"]))
                break
            if len(shots) == group:
                break
        if len(shots) != group:
            raise RuntimeError(f"Capture group {group} had no complete frame matching the raster oracle")
    if {(s['mode'],s['page']) for s in shots}!={(0,0x10),(0,0x18),(1,0x10),(1,0x18)}:
        raise RuntimeError('Both modes must have pixel-exact captures from both buffers')
    if owners != {0x10, 0x18}:
        raise RuntimeError(f"Screenshots must cover both framebuffer owners, got {owners}")
    for group, candidate, _, _ in guards:
        (OUT / f"candidate_{group:02d}_{candidate}.png").unlink()
    return shots


def verify_input(frames):
    manual=[f for f in frames if f['manual']]
    assert manual and all(f['profiler'] for f in manual)
    assert not frames[-1]['manual'] and not frames[-1]['profiler']
    assert {f['mode'] for f in frames}=={0,1}
    assert {f['keys']&15 for f in manual}>={0,5,10}
    assert any(b['player_distance']!=a['player_distance'] for a,b in zip(manual,manual[1:]))
    assert any(f['reverse'] for f in manual)
    assert any(a['player_distance']==b['player_distance'] and a['distance']!=b['distance'] for a,b in zip(manual,manual[1:]))
    modulus=len(ROUTE)*256
    checked=0
    for a,b in zip(frames,frames[1:]):
        elapsed=(b['field']-a['field'])&255
        actual=((b['distance']-a['distance'])*256+b['fraction']-a['fraction'])%modulus
        assert actual==(elapsed*0x220)%modulus, (a,b)
        checked+=1
    # Compile-time collision checks cover every point of every car's loop,
    # including all 256 opaque/transparent footprint pixels at all poses.
    return dict(manual_frames=len(manual),hud_modes=[0,1],speed_intervals_checked=checked,
                fixed_point_speed=0x220,route_pixels=len(ROUTE))


def verify_xroar(symbols, action="scroll-demo-run"):
    snapshot = OUT / "xroar-boot.sna"
    snapshot.unlink(missing_ok=True)
    result = subprocess.run([
        "bash", "scripts/build.sh", action, "-ui", "null", "-ao", "null",
        "-ram-init", "random", "-timeout", "5", "-trap", f"pc=0x{symbols['flip_end']:x}",
        "-trap-range", "6", "-trap-snap", str(snapshot), "-trap-timeout", "0",
    ], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15)
    (OUT / "xroar.log").write_text(result.stdout)
    if result.returncode or not snapshot.is_file() or snapshot.stat().st_size < 512 * 1024:
        raise RuntimeError(f"XRoar did not reach its sixth buffer flip. See {OUT / 'xroar.log'}")
    return snapshot.stat().st_size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=44, help="emulated seconds (at least 18)")
    args = parser.parse_args()
    if args.seconds < 18:
        parser.error("--seconds must be at least 18")
    manifest = json.loads((OUT / "build.json").read_text())
    if hashlib.sha256((ROOT / "build/nrallyx-scroll-demo.rom").read_bytes()).hexdigest() != manifest["sha256"]:
        raise RuntimeError("ROM checksum does not match its assembler manifest")
    for i in range(1, 7):
        (OUT / f"shot_{i:02d}.png").unlink(missing_ok=True)
        for candidate in range(1, 5):
            (OUT / f"candidate_{i:02d}_{candidate}.png").unlink(missing_ok=True)
    log = run_mame(manifest["symbols"], args.seconds)
    frames = read_trace(log)
    guards = [tuple(map(int, values)) for values in re.findall(r"NRXGUARD (\d+) (\d+) (\d+) (\d+)", log)]
    if len(frames) < 50 or len(guards) != 96 or any(errors for _, _, _, errors in guards):
        raise RuntimeError(f"Insufficient or invalid cycle/guard samples ({len(frames)=}, {guards=}). See {OUT / 'mame.log'}")
    shots = verify_raster(frames, guards)
    if {(s["flash"], s["black"]) for s in shots} != {(0, False), (1, True), (1, False)}:
        raise RuntimeError(f"Expected steady grey plus both F phases: {shots}")
    if sum(a["flash"] != b["flash"] for a,b in zip(frames, frames[1:])) != 2:
        raise RuntimeError("F must toggle once per press")
    inputs = verify_input(frames)
    xroar_bytes = verify_xroar(manifest["symbols"])
    # Use consecutive complete frames before the scripted manual test.
    # Discard both owner transitions after H so warm costs use the same mode
    # for current drawing and that owner's preceding restoration.
    first_manual=next(i for i,f in enumerate(frames) if f['manual'])
    steady=frames[2:first_manual]
    modes={}
    for mode,name in ((0,'sparse'),(1,'solid_hud')):
        eligible=[i for i in range(3,len(steady)) if all(f['mode']==mode for f in steady[i-3:i+1])]
        samples=[steady[i] for i in eligible]
        intervals=[(steady[i]['flip_clock']-steady[i-1]['flip_clock'])/29982 for i in eligible]
        modes[name]=dict(frames=len(samples),min_cycles=min(f['active'] for f in samples),mean_cycles=statistics.mean(f['active'] for f in samples),worst_cycles=max(f['active'] for f in samples),fields_per_frame=dict(Counter(round(v) for v in intervals)),effective_hz=59.923/statistics.mean(intervals))
    period_counts=Counter(round((b['flip_clock']-a['flip_clock'])/29982) for a,b in zip(steady,steady[1:]))
    results = {
        "modes": modes,
        "rom_sha256": manifest["sha256"],
        "measured_frames": len(steady),
        "min_cycles": min(frame["active"] for frame in steady),
        "average_cycles": statistics.mean(frame["active"] for frame in steady),
        "worst_frame": max(steady, key=lambda frame: frame["active"]),
        "refresh_intervals": dict(sorted(period_counts.items())),
        "guard_pairs_checked": len(guards) * 512,
        "screenshots": shots,
        "input": inputs,
        "xroar_trap_snapshot_bytes": xroar_bytes,
    }
    for mode,name in ((0,'sparse'),(1,'solid_hud')):
        selected=next(shot for shot in shots if shot['mode']==mode)
        shutil.copyfile(OUT/selected['file'],OUT/f'shot_{name}.png')
    (OUT / "verification.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(modes,indent=2))
    print(f"Checked {results['guard_pairs_checked']} framebuffer guard pairs and six pixel-exact RGB snapshots.")
    print("MAME active cycles across {measured_frames} warm automatic renders: "
          "{min_cycles:,} min, {average_cycles:,.2f} mean, {worst_frame[active]:,} worst.".format(**results))
    print(f"Refresh intervals in fields: {dict(period_counts)}")
    print(f"Verified manual arrows, WASD, Space, B, F and H, plus XRoar boot ({xroar_bytes} byte trap snapshot).")
    print(f"Receipts: {(OUT / 'verification.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
