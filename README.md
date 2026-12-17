# New Rally-X extraction specification

This repository is the computer-readable extraction stage for the arcade-to-CoCo 3/GMC pipeline targeting New Rally-X (`nrallyx`). It records source ROM structure, runtime observations, implementation behavior, and unresolved findings for downstream conversion and porting work.

## Free driving

The [full-maze demo](docs/maze-demo.md) uses the same hardware and tools as the bounded benchmark. Build with `.\new-rally-x.ps1 maze-demo` and launch with `.\new-rally-x.ps1 maze-demo-run`. Use arrows or WASD to drive and T to toggle exact two-pixel steps.

The separate [Phase 1 capacity test](docs/phase1-capacity.md) exercises eight moving cars, six screen slots, radar, a scripted flag removal and timed sound writes. It leaves the free-driving cartridge unchanged.

The [Phase 2 pickup](docs/phase2-pickup.md) lets you drive over a normal flag and earn 100 points. Build with `.\new-rally-x.ps1 maze-pickup` and launch with `.\new-rally-x.ps1 maze-pickup-run`. From the starting position go one junction right, then two cells down.

## Clean checkout and HUD editing

Use Python 3 with Pillow and jsonschema. From the repository root in PowerShell, run these commands before first opening the map.

```powershell
python scripts/validate_extraction.py --repository
python scripts/hud_parts.py
python scripts/verify_tiled_hud.py --rasterizer D:\Tiled\tmxrasterizer.exe
```

Adjust the Tiled path for your installation. The second command prepares the local colour-converted sheet from the included reference captures. The third checks the editor rendering. Open [scroll-hud.tmx](tiled/coco3/scroll-hud.tmx) in Tiled 1.12.2. The [demo guide](docs/scroll-demo-report.md) describes editing, controls, and measurements.

The repository check verifies the shipped bundle and excludes 117 generated evidence paths under `build/nrallyx-re/`. The full validator below still requires local evidence. Git uses LF text endings for reproducible hashes. Generated images, emulator captures, raw program data and cartridge builds stay under the ignored build directory.

For the CoCo 3 demo, WSL needs Python 3 with Pillow and lwasm. Verification also needs MAME with CoCo 3 firmware and XRoar. The build generates the editor sheet automatically.

```powershell
.\new-rally-x.ps1 scroll-demo
.\new-rally-x.ps1 scroll-demo-verify
.\new-rally-x.ps1 scroll-demo-run
```

## Repository layout

| Path | Contents |
| --- | --- |
| `schemas/` | Draft 7 schemas for the manifest and eight specification documents. |
| `spec/` | Eight implementation specifications and the generated `manifest.json`. |
| `assets/arcade/` | Decoded ROM graphics, PROMs, waveform data, screen captures, and asset manifests. |
| `scripts/` | ROM extraction, disassembly support, probe capture, specification builders, and validation. |
| `docs/` | The generated extraction validation report. |
| `build/` | Linear ROM, disassembly, decoded ROM tables, analysis notes, probe reports, and traces. |

## Reproduction in WSL

Run from the project root. The ROM archive defaults to `/home/rastamafugg/mame/roms/nrallyx.zip`.

```sh
cd /mnt/e/projects/new-rally-x
python3 scripts/extract_rom_assets.py --rom-zip /home/rastamafugg/mame/roms/nrallyx.zip
/usr/games/mame nrallyx -rompath /home/rastamafugg/mame/roms -video none -sound none -nothrottle -debug -debugger none -autoboot_script scripts/dump_nrallyx_disasm.lua -seconds_to_run 2
python3 scripts/extract_rom_tables.py
python3 scripts/run_nrallyx_probes.py --mame /usr/games/mame --rompath /home/rastamafugg/mame/roms
python3 scripts/build_spec.py
python3 scripts/validate_extraction.py --spec-dir spec --schemas-dir schemas --report-out docs/extraction-report.md
```

`build_spec.py` runs `build_spec_core.py` and `build_spec_presentation.py`, then regenerates `spec/manifest.json`. Pass `--skip-subbuilders` to rebuild the manifest from the current eight documents without regenerating them.

## Specification documents

| File | CoCo 3/GMC implementation use |
| --- | --- |
| `spec/manifest.json` | Bundle index, schema links, source hashes, evidence counts, and unresolved work. |
| `spec/hardware.json` | CPU address map, timing, inputs, DIP switches, video, palette, and sound hardware interfaces. |
| `spec/flow.json` | Boot, attract mode, credits, gameplay, round transitions, and service flow. |
| `spec/screens.json` | Screen layouts, layers, regions, HUD fields, and visual capture references. |
| `spec/mazes.json` | Maze encoding, round-to-maze selection, world bounds, and radar projection. |
| `spec/mechanics.json` | Main loop, movement, enemy behavior, collisions, scoring, round progression, and high-score management. |
| `spec/events-animations.json` | Gameplay events, sprite and tile animations, and scripted sequences. |
| `spec/audio.json` | Sound cues, source sound-driver behavior, and proposed CoCo 3/GMC audio mapping. |
| `spec/options-debug.json` | DIP switch behavior, CoCo menu options, service tests, debug hooks, and replay fixtures. |

## Validation receipts

| Runtime | Commands | Exit codes | Errors | Warnings | Checks |
| --- | --- | ---: | ---: | ---: | --- |
| Windows Python 3.14.7 | `python scripts/build_spec.py`; `python scripts/validate_extraction.py --spec-dir spec --schemas-dir schemas --report-out docs/extraction-report.md` | 0; 0 | 0 | 0 | 10 schemas, 8 documents, 160 files, 158 SHA-256 checks, 2,299 address checks |
| WSL Python 3.8.10 | `wsl python3 scripts/validate_extraction.py --spec-dir spec --schemas-dir schemas` | 0 | 0 | 0 | 10 schemas, 8 documents, 160 files, 158 SHA-256 checks, 2,299 address checks |

Evidence coverage across the eight specification documents is 1,175 records: 764 disassembled, 62 observed, 102 forced-fixture, 154 inferred, 8 unresolved, and 85 port-extension. The Windows validation command writes the detailed receipt to `docs/extraction-report.md`.
