# Phase 3: Single-Player Round 1 Cartridge

Phase 3 delivers a playable single-player Round 1 cartridge (`build/nrallyx-round1.rom`) built on the circular-scrolling Maze 0 renderer.

## Commands

- Build: `.\new-rally-x.ps1 round1` (`bash scripts/build.sh round1`)
- Run in XRoar: `.\new-rally-x.ps1 round1-run` (`bash scripts/build.sh round1-run`)
- Automated MAME + XRoar verification: `.\new-rally-x.ps1 round1-test` (`bash scripts/build.sh round1-test`)

## ROM and Bank Usage

Each ROM is 65,536 bytes. Each Games Master Cartridge (GMC) bank has a 15,872-byte readable window (`$3E00`). The build checks segment ends and overlaps. The table reports occupied bytes, excluding padding.

| Target | Bank 0 | Bank 1 | Bank 2 | Bank 3 | ROM SHA-256 |
|---|---:|---:|---:|---:|---|
| `round1` | 12,567 | 9,725 | 12,497 | 14,135 | `3f9103c79afa63f1880b48bed07212624dc57e098a69e58beeb2447876d7b0ba` |
| `maze-demo` | 8,978 | 10,433 | 14,831 | 10,244 | `33999b51230196a1e6b0c9face3718fc5b9f6671045bd667c5df0570890535b5` |
| `maze-capacity` | 9,080 | 10,625 | 14,845 | 10,244 | `854b892cd54696364a4883e6862574eb3d165fce8cb0db68ea36d759ff9ee68c` |
| `maze-pickup` | 15,180 | 10,548 | 10,781 | 13,710 | `0c44b6c7c20083fca6d184936b40e57481e154993a1f9d7445808029a64d61c8` |
| `scroll-demo` | 12,088 | 8,522 | 11,592 | 12,631 | `8c8fc2ae688cd29e195d43488ebb74a5faea17930e0ea2901a08a6fc53c44589` |

Round 1 has 3,252, 6,147, 3,375 and 1,737 bytes of readable tail space in banks 0 through 3.

## Cold Boot

- At cartridge entry, the bootstrap selects native CoCo 3 graphics with all color entries and the border set to black. It expands a 256×192 bitmap with 16 colors from three run-length encoded (RLE) streams in bank 0. The streams total 1,986 bytes and expand to 24,576 bytes on physical pages `$00..$02`. The bitmap uses the decoded Rally-X tiles, sprites and color PROMs. The real palette is installed at vertical blank, before the bootstrap copies the runtime or initializes owner state at `$0400`.
- The relocated loader advances the first 12 slots as it unpacks terrain and code. After the switch to all-RAM mode, the runtime moves the loading framebuffer to pages `$3B..$3D` before either gameplay buffer is filled. Each completed buffer adds two slots. The pickup demo uses page `$36` for its alternate HUD so the loading pages are available during boot. The 320×225 gameplay display is selected at field retrace. Progress code runs only during boot.
- `build/round1/loading_screen.png` is the original 640×240 MAME 0.220 RGB snap at field callback 100, with 14 of 16 slots filled. Pixel comparison verified the complete capture, including the black border and the doubled horizontal scale. Across callbacks 30–114, 84 snaps matched the loading bitmap and one sampled a progress-slot repaint. The next callback sampled the display transition and callback 116 showed the full 320×225 field. Stock CoCo 3 firmware shows green before cartridge entry. The cartridge selects black immediately, then reveals the loading art after unpacking.

## XRoar Default Run

The five silent `-run` targets default to `-ao null` until Phase 5. Trailing command-line options can override the audio output. This avoids the suspended WSLg PulseAudio sink stalling XRoar's pacer.

```sh
bash scripts/build.sh round1-run -ui null -timeout 4 -trap pc=0x216d -trap-range 6 -trap-snap build/round1/xroar-default.sna -trap-timeout 0
```

XRoar reported its null audio module, exited with status 0 and wrote a 525,554-byte snapshot at the sixth flip. The command took 2.15 seconds in WSL.

## RAM Page Allocation

- Pages `0..47` (`$00..$2F`): Two 24-page circular terrain rings (Buffer A and Buffer B)
- Pages `48..51` (`$30..$33`): Maze 0 tile map (`terrain_0..2`) and tile painters / road graph (`terrain_3`)
- Page `52` (`$34`): Masked sprite draw/undo code (variants split between pages 52 and 53)
- Page `53` (`$35`): Masked sprite code
- Page `54` (`$36`): Round 1 gameplay logic (`round_game.inc`, `round_display.inc`, `awards.inc`, `rival.inc`, `round_smoke.inc`), 5,386 bytes free
- Page `55` (`$37`): Dynamic text overlay (`round_text.bin`, 6,750 bytes), 1,442 bytes free
- Page `56..57` (`$38..$39`): Fixed runtime (`$2000..$3FFF`, 3,916 bytes free) and low-RAM state/stack
- Page `58` (`$3A`): Static HUD painter/restorer (`hud_pair.bin`), 1,773 bytes free
- Page `59` (`$3B`): Free (8,192 bytes unallocated)
- Pages `60..61` (`$3C..$3D`): Solid HUD save-under backing
- Pages `62..63` (`$3E..$3F`): Owner-local state apertures (`$B000..$BFFF`), including vehicle save-under (`$B100+`), smoke/impact save-under (`$B300+`), static HUD save-under (`$B500+`), fuel/radar save-under (`$B980+`), and dynamic text metadata/save-under (`$BA00..$BFFF`)

## Dynamic Text Overlay (`scripts/round_text.py`)

`round_text.py` generates `round_text.asm` (assembled to `round_text.bin` on RAM page 55, `$C000` = `rt_draw`, `$C003` = `rt_erase`). It renders:

- 6-digit score, spare-life count, and round number into the transparent HUD
- Playfield-centered state banners (`READY`, `CRASH`, `BONUS`, `GAME OVER`, `ROUND 2`) at `y = 104`

Painter order is strictly LIFO per buffer owner:
- Draw pass: `draw_static_hud` -> `rt_draw` (saves under text to owner `$BA10+`) -> `hud_dynamic` (fuel, radar dots, smoke clouds, impact) -> `draw_sprites` (player & rival cars)
- Erase pass: `restore_sprites` -> `hud_dynamic(1)` -> `rt_erase` -> `restore_static_hud`

## Verification & Cycle Budget

All 5 MAME replay modes and the randomized-RAM XRoar boot check pass with 0 missed 2-field deadlines (budget: 59,964 cycles per 2 refreshes at 29.96 FPS):

| Mode | Fixture Type | Frames | Peak Active Cycles | Misses | Verified Outcome |
|---|---|---:|---:|---:|---|
| `clear` | Earned | 798 | 57,034 | 0 | 10 flags (lucky 5th), tally to fuel 0, transition to `state=5` (`ROUND 2`, `level=2`, `score=13900`, `lives=3`) |
| `loss` | Earned | 513 | 54,873 | 0 | 1 flag collected (`remaining=9`), 3 crashes -> retries preserving `remaining=9` -> `state=4` (`GAME OVER`, `lives=0`) |
| `lucky-last` | Earned | 864 | 57,034 | 0 | 10 flags (lucky 10th), no early tally, final tally to `state=5` (`ROUND 2`, `level=2`, `score=12020`, `lives=3`) |
| `fuel` | Forced RAM (`fuel=10, subfuel=0`) | 651 | 56,254 | 0 | Drains `100 -> 0` and decays `speed` monotonically `544 -> 192` (`0x00C0`) with `lives=3` |
| `bonus` | Forced RAM (`score=19900`) | 56 | 56,632 | 0 | Flag pickup `19900 -> 20000` awards extra life (`lives: 3 -> 4`, `remaining=9`) |

- The randomized-RAM XRoar run reached six flips and wrote `build/round1/xroar-boot.sna` (525,554 bytes).
- Screenshot receipts (verified in `scripts/verify_round.py` via Pillow pixel checks):
  - `build/round1/clear/sample_0015.png`: `READY` banner centered over playfield, `SCORE 000000`, `2` spare lives, `ROUND 1`
  - `build/round1/clear/sample_1635.png`: `ROUND 2` banner centered over playfield, `SCORE 013900`, `2` spare lives, `ROUND 2`
  - `build/round1/loss/sample_1098.png`: `GAME OVER` banner centered over playfield, `0` spare lives, `ROUND 1`

## WSL Regressions

- Extraction validation passed with no errors or warnings. It checked 10 schemas, 160 files and 158 SHA-256 hashes.
- `maze-demo-verify` passed with 113 matching RGB snapshots, 486 two-field trip flips and zero terrain refills.
- All four `maze-demo-stress 1024` runs passed. Every measured interval took two fields.

| Stress options | Measured intervals | Peak active cycles |
|---|---:|---:|
| Default | 1,537 | 59,111 |
| `--reverse` | 1,565 | 59,079 |
| `--mixed` | 1,537 | 58,958 |
| `--mixed --reverse` | 1,565 | 59,000 |

- `maze-capacity` and `maze-pickup` built successfully. The three pickup replays passed.
- `scroll-demo-verify` passed its input replay, six pixel-exact RGB screenshots, 49,152 framebuffer guard checks and randomized-RAM XRoar boot.

## Remaining Limitations

- Audio is silent until Phase 5 (GMC SN76489 sound integration).
- Round 1 uses a single pursuing rival, fixed Round 1 flag placement, and no rocks; multi-round progression, rocks, higher rival counts, challenging stages, and 2-player alternation belong to Phase 4.
- Physical 512 KiB CoCo 3 + GMC hardware remains unverified (emulated in MAME and XRoar only).
