# Phase 4 disk presentation

Build with `bash scripts/build.sh phase4-disk`. The outputs are
`build/nrallyx-phase4.dsk` and `build/phase4-disk/manifest.json`.
PowerShell forwards the same actions, for example
`./new-rally-x.ps1 phase4-disk-run --preset null-audio`.

Run with `bash scripts/build.sh phase4-disk-run`. XRoar uses CoCo 3,
512 KiB RAM, RS-DOS, drive 0, and `LOADM"NRALLYX":EXEC`.
Audio is enabled by default. `--preset dac`, `--preset orchestra90`,
`--preset gmc`, `--preset mpi`, and `--preset null-audio` select the
hardware/audio configuration. `PHASE4_AUDIO_PRESET` sets the default.
GMC/MPI require `PHASE4_GMC_ROM` to name a local cartridge ROM visible to
XRoar. Additional XRoar arguments pass through after the preset.

The Title screen offers Play, Options, Controls, High Scores, and Attract.
Options commit at the next game boundary. Lives and bonus schedules follow
the port options in `spec/options-debug.json`: Off; 20K/80K, 20K/100K,
or 20K/120K with three starting lives; 20K, 40K, or 60K with four.
Starting Round is selected before placement. Controls displays the active
keyboard or joystick bindings; the control-device option selects keyboard or the right
joystick for gameplay. Sound settings apply immediately through the fixed
audio gateway. Waveform is editable only for DAC and Orchestra-90; other
active backends display 1-bit or Native. Off disables all dependent rows.

Menus accept arrows/WASD, Enter/Space, Escape, joystick axes and either
right-port button. Direction repeat starts after 20 serviced fields and
repeats every seven fields. Hold Fire for 30 serviced fields to go back.
Transitions wait for release. Attract drives a deterministic directional
sequence and returns on input or after 600 simulation ticks. Game Over
shows the final score and record notice, then returns on select/back or
after 300 idle presentation fields. Scores persist for the session.

Page $3D offsets $1000-$1BFF hold presentation code, original glyphs, and
records. Assembler and host checks enforce the complete reservation;
the manifest reports the actual internal boundaries. Sprite routines below
$0DA0 and reversible theme patches at $1C00 remain separate. Fixed RAM
$38:$1520-$15FF holds menu settings and five sorted six-digit scores;
audio inventory at $1500-$1514 remains intact. The bitmap uses pages
$00-$03, 128 bytes per scanline, and a 32 by 28 text grid. Selection changes
repaint the affected rows; screen changes clear the bitmap. Every game
entry blacks the palette, clears all terrain pages $00-$2F, invalidates both
owners, and invokes native occupancy and terrain cold fills.

Run `bash scripts/build.sh phase4-disk-test` for host checks, randomized
menu/game state at cold boot, keyboard menus, Fire hold/back, two complete
gameplay return cycles, both themes, round/lives commitment, sorted session
scores, guards, all-page loader captures, terrain column/object checks,
theme reversibility, and zero gameplay writes to $FF40/$FFDE/$FFDF.
All six cartridge SHA-256 hashes must match the existing baseline.
MAME 0.220 cannot override analog axes from Lua; its receipt explicitly
reports that limit. MAME 0.289 verifies actual axis input using
`python scripts/verify_phase4_disk.py --presentation-only --mame <mame.exe> --rompath <local-rom-library>`.
The verifier copies the disk per emulator run to avoid image locks.

Expansion regression uses MAME 0.277+:
`python scripts/verify_phase4_disk.py --audio-only --audio-mame <mame.exe> --audio-rompath <local-rom-library>`.
It checks GMC/MPI, AY, SSC, Orchestra-90, sampled waveforms, octave/mix,
bounded SSC failure, all 16 cue IDs, IRQ routing and timing. The scripts
use the existing local ROM library; they do not download ROMs.
Logs are written under `build/phase4-disk/{presentation,presentation-modern,gameplay,audio}`.
