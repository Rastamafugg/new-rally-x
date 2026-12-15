# CoCo 3 scrolling demo

This benchmark runs on a 512 KiB CoCo 3 with a 64 KiB GMC cartridge and 320 x 225 video. Six cars follow a 528-pixel rectangular road loop in a cropped region of Maze 0. The camera moves up to 24 pixels in each direction, with four-pixel horizontal and one-pixel vertical steps. Two-pixel horizontal scrolling remains untested.

## Controls

| Key | Effect |
| --- | --- |
| F | Toggle the player radar dot between steady grey (default) and grey/black animation |
| H | Toggle the transparent panel (default) and solid black background |
| Space | Toggle automatic and manual driving |
| Arrows or WASD | Steer or reverse on the loop. Release to stop in manual mode |
| B | Toggle the border timing indicator |

Build with `.\new-rally-x.ps1 scroll-demo` and launch with `.\new-rally-x.ps1 scroll-demo-run`. The launch command uses the most recent build.

## Tiled editing

Run `python scripts/hud_parts.py` after cloning or clearing build outputs. Open [scroll-hud.tmx](../tiled/coco3/scroll-hud.tmx) in Tiled. The compiler also prepares the sheet during a build. Keep the 96 x 224 panel at 12 x 28 tiles and save layer data in CSV format.

* Use the Stamp Brush on the lettering layers. The [arcade sheet](../tiled/coco3/arcade.tsx) supports uppercase letters, digits and hyphen. Erase tiles for spaces. Use layer tint for colour. The layer offset allows fine positioning.
* Use Insert Tile on an object layer for [HUD parts](../tiled/coco3/hud-parts.tsx). The 11 selectable parts include a spare car, three flag types, fuel label, scale, segment and gauge, and three radar markers. Static parts are samples. Keep their native size and orientation. The full static gauge is expensive and can exceed the generated code budget.
* Move the live fuel and radar objects with Select Objects. Keep their names and native sizes of 44 x 1 and 68 x 116. Use even X, integer Y and non-overlapping footprints. The editor shows the initial marker positions. The live radar reserves the entire interior for moving dots.
* The active layout keeps score, fuel, radar, spare cars and round. The score, lives and round are examples. The yellow fuel bar cycles for benchmarking. The high score and player label are omitted.

Run `python scripts/verify_tiled_hud.py --rasterizer D:\Tiled\tmxrasterizer.exe` to compare the transparent Tiled render and catalog with compiler output. The CoCo renderer writes two pixels per byte, so an unlit neighbour of a coloured pixel can appear black on hardware. Rebuild after edits. The packer checks save space, 8 KiB code pages and cartridge banks.

## Radar and timing

The [reference captures](../assets/arcade/screens/) supply the colour samples. The local sheet removes background colours and maps foreground RGB values to the nearest demo palette colour. The grey player uses spare palette slot 1. Flags are yellow, enemies dark red. The player alternates between grey and black only with F enabled. The disassembly at $0300-$0310 switches attributes on counts 0 and 8 modulo 16. The counter advances at $03CD-$03D1. The demo samples bit 3 of its elapsed video field counter, about 134 ms per colour at 59.923 Hz. Slow rendering can skip transitions.

Each maze cell maps to two pixels per axis inside a 64 x 112 radar. The two fixed flags use the terrain placements (17,32) and (22,32). Car centres determine their cell, independent of camera position. The player draws last and dots restore in reverse order to handle shared cells. The loop spans only five cells horizontally and six vertically, so the dots stay close together. This benchmark has no flag collection, full-maze steering, collision AI or audio.

## Baseline verification

Run `.\new-rally-x.ps1 scroll-demo-verify` after building. MAME 0.220 measured the following warm automatic frames at 1.79 MHz, excluding vertical blank waits and HUD transition frames. The script checks both framebuffer owners, six pixel-exact screenshots, 49,152 guard pairs, 1,024 motion intervals and both F transitions. XRoar 1.10 booted with randomized RAM. Detailed results go to `build/scroll-demo/verification.json`.

| Metric | Transparent | Solid |
| --- | ---: | ---: |
| Warm frames | 940 | 41 |
| Minimum cycles | 54,676 | 203,075 |
| Mean cycles | 60,055.09 | 217,538.17 |
| Worst cycles | 112,901 | 276,648 |
| Effective frames per second | 26.72 | 7.90 |

The demo advances each car by 2.125 pixels per elapsed field using an 8-bit fraction. Rendering can span multiple fields. This does not establish a sustained 30 frames per second.

The baseline ROM SHA-256 is `b3c3f4c16f3a8c8f4fc4cae29ba7ed7009465eccc41760b0f547c650c56f61ea`. Bank payloads are 9,796, 13,606, 8,407 and 10,724 bytes. The static HUD uses 691 packed bytes. Each owner saves 22 fuel bytes and six four-byte radar records including addresses. Drawing and restoration code occupy 6,211 and 3,071 bytes.

| Physical 8 KiB pages | Use |
| --- | --- |
| $10-$17 and $18-$1F | Two display buffers with 256-byte rows |
| $20-$27 | Canonical terrain |
| $28-$2B | Generated sprite routines |
| $2C-$2D | Generated HUD draw and restore |
| $2F | Bootstrap overlay |
| $38-$39 | State, per-buffer saves, stack and resident code |
