# Phase 1 capacity test

**Proceed with a single mutable pickup on the existing four-direction renderer.** Allow at most 512 additional cycles per displayed frame for the next experiment. Keep the full turn and spin set out of the runtime until its memory layout is resolved.

## Reproduce

Run from PowerShell with the [demo prerequisites](../README.md#clean-checkout-and-hud-editing). The capacity ROM is a separate benchmark. Its rivals move in scripted screen-relative lanes, including over walls. They do not pursue the player. The sound chip stays muted.

```powershell
.\new-rally-x.ps1 maze-capacity
.\new-rally-x.ps1 maze-capacity-run
```

Use the following commands for unattended MAME measurements. Rebuild after source changes. Each test writes its own trace, screenshots and report under `build/maze-capacity/`. A missed deadline, refill or unexplained screenshot fails the test.

```powershell
.\new-rally-x.ps1 maze-capacity-test --case actors
.\new-rally-x.ps1 maze-capacity-test --case pickup
.\new-rally-x.ps1 maze-capacity-test --case audio
.\new-rally-x.ps1 maze-capacity-test
.\new-rally-x.ps1 maze-capacity-test --reverse
.\new-rally-x.ps1 maze-capacity-test --cycles 512
.\new-rally-x.ps1 maze-capacity-test --cycles 512 --reverse
.\new-rally-x.ps1 maze-capacity-test --cycles 1024
.\new-rally-x.ps1 maze-capacity-test --cycles 1024 --reverse
python scripts/summarize_capacity.py
wsl python3 scripts/cost_maze_poses.py
wsl python3 scripts/check_dense_poses.py
wsl python3 scripts/probe_capacity_slots.py
wsl python3 scripts/check_capacity_overflow.py
```

## What was exercised

- The player follows connected roads. Seven scripted rivals update from elapsed simulation time. Five rival slots and the player are drawn. The test alternates two groups, retains three rivals across the change and verifies all seven radar coordinates every frame. Selection changes are scripted. Actual pursuit, collision state, general visibility tests and dynamic slot allocation still need measurement.
- Ten flag markers start on the radar. Nine use the generated static HUD. The marker at (17,32) uses the live overlay. On the forward route at camera (284,760), the test clears this object's nine tile IDs and repaints the affected bytes on each hidden buffer before use. It touches both alignments and both mirrored tails across the Y=768 boundary. The reverse route keeps all ten flags. This tests one known location and shape. General pickup detection, arbitrary dirty regions and scoring belong to the next phase.
- The combined and audio cases issue eight writes per displayed frame to the GMC sound register at $FF41, including during turns. The shortest observed spacing was 18 CPU cycles. The isolated sound burst added 153 cycles on the peak forward frame. This covers register traffic only. Cue arbitration, frequency conversion, sound quality and a second burst per frame are outside the test.
- The generated radar code saves the physical page, address and original pixels. Restoring in reverse order handles overlapping markers. The combined routes matched 122 whole captures and 27 captures split at one scan boundary. There were no unexplained captures.

## Arcade selection evidence

The last two commands require the local arcade ROM in the WSL MAME ROM directory. The [table probe](../scripts/probe_capacity_slots.py) stages empty, partly occupied, full and duplicate cases. The arcade code at $161A checks for duplicates before searching for vacancies from slot 6 down to slot 1.

All 350 observed pointer-write sequences matched the predictions, including 330 forced selections and 20 unforced selections. Across the full-table fixture's 13 calls only the first rival reached selection. Each of the other four fixtures covered all seven rivals across multiple passes.

The [overflow check](../scripts/check_capacity_overflow.py) leaves the player and the pointer table intact. It forces the loop count to seven and makes each tested rival eligible. In 464 MAME passes the final slot order was player, rival 5, 4, 3, 2, 1. Rival 6 reached $1647. The call to $1885 left $E0 and $32 at offsets 0 and $13 of its actor record and returned with B=1. The loop then ended before testing rival 7. A future implementation must account for that state change. These are forced traces. Natural crowd frequency and subsequent rival behaviour remain unverified.

## CPU measurements

MAME on a 512 KiB CoCo 3, transparent HUD, normal speed. The SHA-256 of the tested capacity cartridge is `7add3f27b134183d146ae6650bfd4045c8d845c38bc00ef7dd764bce68744bc9`. Timing excludes the first two frames to warm both buffers. Each forward run covers 1,536 intervals and each reverse run 1,564. All measured intervals took two refreshes, about 29.96 frames per second.

| Case | Peak active cycles | Shortest wait in cycles |
|---|---:|---:|
| Actors and radar | 58,275 | 1,607 |
| Plus pickup | 58,099 | 1,782 |
| Plus sound only | 58,428 | 1,453 |
| Combined forward | 58,252 | 1,628 |
| Combined reverse | 58,407 | 1,467 |
| Combined plus 512, worst route | 58,926 | 949 |
| Combined plus 1,024, worst route | 59,438 | 438 |

The extra load runs in emulated RAM and adds seven cycles of setup and exit overhead. The [baseline](maze-demo.md#six-car-stress-test) reserved 767 cycles of minimum wait. The 512-cycle test preserved that reserve on both routes. The 1,024-cycle test fell below it. These are provisional limits for this fixture. Reprofile after replacing any scripted work.

The pickup lowers the forward peak because later frames have one fewer live marker. On the actual two removal frames the combined run used 53,294 and 51,583 cycles, respectively 435 and 317 more than the same frames with sound alone. The reverse peak comprised 1,994 input and simulation cycles, 4,844 sprite restore, 6,809 HUD erase, 25,287 terrain and sound, 9,788 HUD draw, 1,691 radar and fuel, and 7,994 sprite draw and commit.

## Storage measurements

The current capacity ROM uses 61 RAM pages and leaves 1,594 resident code bytes, 511 HUD code bytes and 24 KiB in three free pages. Its readable ROM bank tails are 1,011, 7,166, 6,858 and 5,628 bytes. The two existing car pages occupy 11,676 compressed bytes, leaving a total of 32,339 bytes available for replacement sprite streams after reclaiming them.

The [pose estimator](../scripts/cost_maze_poses.py) assembled 48 distinct draw routines for two colours, twelve orientations and two horizontal alignments. Smoke spin reuses the rival routines. Each car saves 88–97 bytes, inside the 144-byte slot. The existing fixed slots need six pages and 35,872 compressed bytes. That exceeds the five available pages and the replacement ROM space by 3,533 bytes before dispatch changes.

The [dense packing trial](../scripts/check_dense_poses.py) groups each matching pair of car colours with a shared eraser. It stores the second routine as byte differences using XOR. The host decoded all 24 pairs byte-for-byte. Five streams total 25,152 bytes. A 120-byte table and those streams fit the existing banks with 7,067 bytes left across four banks. This uses every whole free RAM page. The trial excludes the 6809 expansion and dispatch code and its timing. It is a sizing result only.

The original bounded and maze ROM hashes were unchanged. The maze verifier and four original stress cases passed. XRoar reached the sixth capacity buffer flip with randomized RAM. Physical hardware remains unverified.
