## Full-maze driving demo

Run from PowerShell with the same WSL dependencies as the scrolling benchmark.

```powershell
.\new-rally-x.ps1 maze-demo
.\new-rally-x.ps1 maze-demo-run
.\new-rally-x.ps1 maze-demo-verify
```

Manual mode starts at cell (16, 30). Hold an arrow key or WASD to drive. Release to stop. Hold a perpendicular direction ahead of a junction to take the next available turn. Press the opposite direction to reverse. Space toggles automatic driving, which follows the current road and turns clockwise when blocked. H switches panel backgrounds, F switches radar flashing, and B switches the border timing display.

The radar player dot starts blinking grey/black. Press F for steady grey.

**T toggles fixed steps.** The default advances the player by 2.125 pixels per elapsed field. Horizontal camera positions are multiples of two pixels. Several steps can pass before the next image appears. T advances the player by two pixels per displayed frame, making the exact steps visible at the cost of speed. The camera stops at the maze boundaries. Rivals keep their original timing.

While following the player, the renderer holds the sprite's left edge at X = 104. Previously, odd world positions put it at 105 because the camera rounds down to even pixels. This correction affects drawing only. Near either map edge the car moves freely on screen.

The player can traverse all connected roads in Maze 0. Rivals still run their original loop and appear when their full sprite fits inside the 224 x 224 playfield. Rocks and flags remain benchmark scenery. No pickups, impacts, scoring or pursuit logic are simulated. The transparent HUD can show terrain beyond the playfield. The area past the right map edge is black.

### Cars moving together

In normal play, the player and the rival loop advance by the same fractional distance each refresh. Their fractions can differ after the player stops. Rounding each car independently made their separation vary by a pixel. Rivals travelling in the player's direction now use the rounded relative distance and the player's on-screen anchor. The two-pixel camera, radar coordinates, route and driving speed are unchanged. The correction is disabled when stationary or in T mode.

The verifier reads each rival's actual packed screen position from the emulated 6809. It checks clipping and requires constant separation for consecutive visible samples with matching directions and a full normal player step. The test covered 61 horizontal and 78 vertical intervals. A blocked turn or a change of direction can legitimately change the separation.

### Windowed XRoar playback

The PowerShell launcher prefers the local XRoar wrapper in `~/.local/bin` when present. Set `XROAR` to override the executable. Under WSLg with PulseAudio, the launcher requests 200-sample fragments at 48 kHz. XRoar uses audio writes for pacing even when the cartridge is silent. These settings apply only to the launched process. Both terrain buffers are prepared before the simulation clock starts.

MAME measures emulated refresh intervals. A separate windowed XRoar run used a temporary automatic-driving copy of the cartridge and timed snapshot completions at flip_end. After warmup, 298 consecutive intervals spanned 9.98 seconds. Each took two emulated refreshes. The median wall-clock gap was 33.3 ms, with the middle 80% between 33.2 and 33.5 ms. Snapshot timing does not measure the monitor or compositor directly. The camera can still alternate four- and six-pixel horizontal steps to maintain normal speed on its two-pixel grid.

### Circular scrolling

The old renderer occasionally ran out of room and repainted an entire hidden window. Simulation time kept moving during the repaint. The next picture showed the car several steps farther down the road.

The new renderer tracks a 41 by 29 tile window for each horizontal alignment and each alternating frame. It paints only entering rows and columns. Straight vertical travel skips all unchanged rows. Startup and forced jumps beyond the cached window still require a full paint.

- Bank Panic supplied the pattern for updating exposed strips. Its horizontal wrap and split-screen techniques needed adaptation because this HUD occupies the right side of the same scanlines. The GIME display base (VOFF) supplies the eight-byte-aligned displacement and the horizontal offset (HOFF) supplies the remaining even bytes. This keeps the 160 visible bytes together while the base advances. A second terrain alignment shifts the picture by one byte, or two pixels at four bits per pixel.
- Bump 'n' Jump supplied the mirrored strip and dual-write pattern. Each ring has 512 lines plus a 256-line tail at 256 bytes per line. The tail repeats the first half so scanout crosses the end without a visible break. Generated tile routines update both copies in one pass. Alternating views sit 256 lines apart, with the starting halves reversed between alignments to distribute mirror work.

The 512 KiB prototype uses 61 of 64 physical 8 KiB pages.

| Pages | Use |
|---|---|
| 0-23, 24-47 | Two terrain alignments including mirrored tails |
| 48-50 | World tile indices |
| 51 | Tile painters and road graph |
| 52-53 | Eight car draws and four shared restore routines per page |
| 54-55, 59 | Free for gameplay (24 KiB) |
| 56-57 | Stack, state and resident runtime |
| 58 | Static HUD draw and restore |
| 60-61 | Solid panel saves |
| 62-63 | Alternating frame state and saved pixels |

The build checks that both car colours restore the same bytes before sharing code. The current HUD has 701 bytes of code space left on page 58. Larger Tiled edits may require more space. The resident runtime has 1,696 bytes left. Separate cartridge bank tails provide 1,301, 7,170, 6,872 and 5,628 bytes respectively (20,971 total). These exclude the bootstrap gap and the inaccessible top of each bank. See the budget object in `build/maze-demo/build.json` after each build.

### Incremental terrain preparation

The horizontal path stages tile IDs for an entering column in one pass, then paints up to 29 rows with page changes every four tile rows. The map stores doubled tile IDs for direct 6809 jump-table indexing. The vertical path combines two to four identical solid tiles into one fill using the 6809 U register as a write pointer. Interrupts retain the system stack. Columns use the original tile painters with up to four calls per page mapping.

Each alignment and frame buffer tracks how many tiles are ready in the next strip. At two refreshes per frame a buffer moves an average of 8.5 pixels between uses at normal driving speed. This occasionally exposes two 8-pixel strips at once. The renderer finishes the visible part first, then prepares a portion of the following strip. It prepares up to six additional tiles per alignment on a row or five on a column, uses idle time at boundaries and reuses the last exiting row on an immediate reversal. Turns can use a completed strip or fall back to painting both edges. The runtime waits for two refreshes even when the camera stops and drawing takes less than one.

The first fixed preparation budget increased the number of late frames. The adaptive build also uses shorter HUD addressing, word copies for fuel, and generated sprite routines that save and restore only touched bytes. Each car retains its previous variant for the restore pass. The transparent panel, editable layout and two-pixel positioning are unchanged.

### Measured performance

MAME drove the same 86 road segments from cell (0, 55) to (31, 0) with emulated keys, the transparent panel and normal movement. Each run took 972 refreshes, about 16.2 seconds. All five builds completed the trip without a full refill.

| Build | Frames/s | Two refreshes | Three refreshes |
|---|---:|---:|---:|
| Original circular renderer | 25.40 | 264 | 148 |
| Dedicated column path | 27.62 | 372 | 76 |
| First incremental prototype | 25.89 | 288 | 132 |
| Adaptive preparation and drawing optimizations | 29.96 | 486 | 0 |
| Gameplay integration optimizations | 29.96 | 486 | 0 |

The dedicated path reduced mean terrain work for a single entering column from 32,543 to 20,527 CPU cycles. The adaptive build averaged 21,090 including preparation. The latest build averaged 19,195. These are groups of comparable frames, not identical individual frames. The analyzer compares camera tile coordinates against the same buffer two flips earlier.

### Gameplay integration budget

The renderer retains static HUD pixels when the same buffer returns to the same camera origin in transparent mode. Radar and fuel still update. Moving frames use paired border pixels, 32-line bands and direct-page background storage. The field interrupt uses an absolute address because the HUD temporarily changes the direct-page register. Car drawing uses short offsets within dense rows. Keyboard columns are sampled once and the player skips the rival route lookup.

| MAME measurement | Before | After |
|---|---:|---:|
| Normal two-refresh intervals | 1,390 | 1,403 |
| Peak active cycles, normal sample | 58,714 | 51,631 |
| Gross cycles left at peak | 1,250 | 8,333 |
| Mean active cycles on 486 driving intervals | 45,739 | 36,101 |
| Peak active cycles on those intervals | 57,296 | 49,478 |

Two refreshes allow 59,964 gross cycles. The margin also covers the display flip and any additional interrupt work. The normal sample excludes startup and three-frame windows containing a refill, black panel or fixed-step mode. Its peak had four visible cars. The six-car stress test below determines the proposed limit for new work.

The input script starts on the first simulation tick so changed cartridge startup time does not move the entire test. Full traces differ in key sampling and forced relocations. Faster refills allowed 13 extra frames before the trip. On the 487 trip snapshots all recorded gameplay fields matched after rebasing the render tick and alternating buffer bit. The comparator checks that both offsets remain constant. An offscreen SDL XRoar automatic drive also recorded 306 consecutive two-refresh intervals with a median gap of 33.3 ms.

### Six-car stress test

Use **1,024 additional 6809 cycles per displayed frame** as the initial combined limit for gameplay and audio. At two logic ticks per displayed frame this allows 512 cycles per tick if divided evenly. Include interrupt, bank switching and drawing costs from new features. Actual gameplay and physical CoCo 3 timing are unverified. Repeat the test after changing the HUD, sprite art, terrain or simulation.

The previous renderer stopped preparing rows when five or more cars were visible. This left two full rows per alignment to draw at some boundaries. The new renderer keeps preparing terrain under load. When turning vertically it reuses a completed column or puts spare work toward the incoming row.

The MAME debugger places the five rivals inside the viewport after projection while retaining normal player movement, rival route calculations, radar and terrain. Default rivals face left at odd X coordinates for masked drawing. `--mixed` keeps their route poses and alternates X parity. These are synthetic rendering tests. The normal verifier checks actual radar and sprite placement. The two routes visit all four corners in opposite orders without teleporting.

```powershell
.\new-rally-x.ps1 maze-demo
.\new-rally-x.ps1 maze-demo-stress
.\new-rally-x.ps1 maze-demo-stress 1024
.\new-rally-x.ps1 maze-demo-stress 1024 --reverse
.\new-rally-x.ps1 maze-demo-stress 1024 --mixed
.\new-rally-x.ps1 maze-demo-stress 1024 --mixed --reverse
```

A nonzero argument adds a timed loop in emulated RAM after simulation. The loop costs the requested multiple of eight plus seven cycles for setup and return to the renderer. The ROM on disk is unchanged. The command fails if any display interval takes more or fewer than two refreshes. Each run writes `trace.json` and `report.json` under `build/six-cars-<cycles>` with optional mode suffixes. The report omits the first two frames so both buffers have six saved cars to restore.

Without added work the peak was 58,080 of 59,964 cycles. With a 1,024-cycle loop, all 6,200 measured intervals across both routes and both pose settings took two refreshes. The shortest measured wait was 767 cycles. The 1,536-cycle loop also passed both default-pose routes with only 249 cycles of minimum wait. The 2,048-cycle loop missed seven deadlines. The lower limit reserves time for projection and workload variation. It cannot guarantee timing on every possible route.

### Verification

Run `maze-demo-verify` after building. It checks all 935 open cells for connectivity, drives the 86-segment path, checks forced boundary placements and boots XRoar with randomized RAM. The final MAME run verified 20 exact two-pixel pans and 113 complete matching captures, including 18 horizontal seam and 31 vertical mirror checks. Another 27 captures matched two consecutive images separated by one horizontal scan boundary. Six captures in the forced relocation interval could not be matched. Those field numbers are recorded separately, and unmatched captures outside that interval fail verification.

The normal-mode cadence check requires exactly two refreshes. The trip also requires zero refills. See `build/maze-demo/verification.json` for the latest run. Save a copy of `build/maze-demo/trace.json` before rebuilding to compare revisions.

```powershell
python scripts/analyze_maze_timing.py --no-refills --max-gap-fields 2 --check-normal-cadence
python scripts/compare_gameplay_budget.py --trip-state build/pre-integration.json build/maze-demo/trace.json
```

The comparison command uses local baseline traces. The original `scroll-demo` commands still run the bounded benchmark.
