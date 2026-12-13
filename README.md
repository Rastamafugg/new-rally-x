# New Rally-X extraction specification

This repository is the computer-readable extraction stage for the arcade-to-CoCo 3/GMC pipeline targeting New Rally-X (`nrallyx`). It records source ROM structure, runtime observations, implementation behavior, and unresolved findings for downstream conversion and porting work.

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
