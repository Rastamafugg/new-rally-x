# Phase 4 rounds and HUD verification

Acceptance status: **FAIL**. The remaining timing blockers are not complete. Changes remain local; no commit or push was made.

## Retained fixes

The late-level rendering stall was reproduced in a Light full-clear fixture with one flag remaining. `turn_prepare` could combine a 29-tile column prefix with the 19-tile row budget, requesting 48 tiles from a 41-slot staging table. The retained cap of 41 prevents the computed jump from entering code before `stage_ids`. This establishes one concrete stall path; it does not establish that every reported intermittent live crash had this cause.

The late-level speed audit also found that Phase 4 always selected the normal rival speed word. It now selects the alternate word at offset 4 of the same eight-byte speed record when two or fewer flags remain. Elapsed tiers remain bounded at 0, 1 and 2, and the host verifier checks every round-record speed offset against all 21 extracted speed records. The strengthened full-clear verifier checks actual completed-frame speeds against those extracted normal and alternate words, excluding the pickup/tier transition frame itself.

Dark mask records now advance for both horizontal alignments on every owner update. Cold initialization derives each alignment's own viewport phase, physical page, bias and pixel origin. Mask writes keep the canonical ring and the visible mirrored tail coherent. Biased addresses that carry into the next physical page are normalized before mirror selection. The old terrain-restoration mask pass has been replaced by native boundary-column repainting when the camera moves right. Off-screen left-column preparation is retained; clipping it previously marked an unpainted prefix as ready. The entering panel strips and the partially repainted tile fringe are blackened again before HUD composition. The new `MASK_FAR` debugger guard fails a fixture if an ordinary driving frame requests a full-panel repair.

Mask filling uses register counters, an unrolled column path, and stack pushes of zeroed registers for full-width entering rows. Vertical terrain prefetch now restarts after an empty prefix and advances by six tiles per single-row visit, limiting ordinary single-row preparation to 47 tiles instead of the former prefix-dependent burst of up to 60. These changes bring Dark vertical/slots/effects and Light vertical/upward/effects under the deadline, but do not satisfy every fixture.

The approved wider static HUD letters and Light inks remain unchanged: native eight-pixel glyph cells plus two pixels between static letters, cyan slot 6 for white, and medium green slot 12 for yellow. `SCORE`, `FUEL` and `ROUND` retain their approved positions. No `HI-SCORE` or separate `1UP` label was added. The smoke-stun release fix remains: a contacting rival releases its pinned cloud when its own stun ends, even if a later overlapping rival is still stunned. Terrain row and column writes retain eager canonical/mirror updates, preserving the Light upward pixel fix.

## Late-level audit and functional coverage

`full-clear` uses seeds `ACE1`, `1357` and `BEEF` with three pickup orders. It drives native keyboard movement through all ten flags for every seed in each theme. Initial round/score setup and collision immunity are forced; movement, flags, lucky/special awards, smoke and collection are native. Starting at 19,900 exercises decimal carry and exactly one 20,000-point extra life. At two and one flags remaining, only the elapsed-counter boundary is forced; native ticking performs the tier change. Both final suites complete all 30 pickups without a rendering stall. Timing still makes the overall full-clear cases fail.

The source audit checked these boundaries:

- `search_flags` uses ten 33-byte records at `$1100..$1249`; `p4_last_nearest` owns `$0160..$0161` and resets on a new life. Mask scratch starts separately at `$0162`; the reveal counter is `$0169`.
- Speed selection indexes only the three elapsed-tier entries and uses word offsets 0/4 inside a valid eight-byte speed record. The final tests cover both late flag counts and all elapsed tiers.
- Score carry remains within the six unpacked decimal digits; the extra-life bit prevents repeated 20,000-point awards. The fixture verifies decimal digits and exactly one awarded life in every clear.
- `game_repair` processes the three canonical/mirror descriptors for each owner, decrements its two-owner repair count, and runs after saved sprites/effects are removed. The placement restriction keeps mutable 3x3 objects within their mirrored strip.
- `p4_fx_drawn` remains a two-owner bitmap. New-life cleanup invalidates all four effect saves for both owners and clears the bitmap before a cold refill.
- The fixtures sample the stack inside `$1F10..$1FFF`, preserve the `$1F00..$1F0F` guard, and check fixed MMU pages 56, 57 and 63 in the resident apertures. Terrain/HUD/cars remap their working apertures explicitly. This is emulator evidence and a source audit, not an exhaustive proof for arbitrary play.

## Current build and checks

Build with `./new-rally-x.ps1 phase4` and launch with `./new-rally-x.ps1 phase4-run`. Press H to switch themes.

A MAME write watchpoint caught the Dark horizontal mask writing into physical page 62 at offset zero. A four-byte fill starting at byte $FE crossed the end of a mapped page on its last scanline. The fill now splits at that boundary and remaps the second word. Both width paths clear register D before writing black. The horizontal fixture checks the 48-byte panel on all 224 lines before lettering on newly masked frames.

The alternate ring updates first. The selected ring supplies the actual scanout page and row. The axis and endurance fixtures check the page against camera position and buffer parity. Both copies of mirrored terrain update immediately because a deferred copy can become visible before the next idle frame. A diagonal strip excludes the corner already drawn by its entering row.

Run `./new-rally-x.ps1 phase4-test` and `./new-rally-x.ps1 phase4-test --theme light --skip-boot --skip-regressions` to reproduce the checks. For this run the Dark suite used `--skip-regressions` and the same regression function ran separately. See `build/phase4/verification.json`, `verification-light.json` and `regressions-final.log`. Individual cases now write separate reports. The additional Dark panel check is in `verification-horizontal.json`.

Acceptance requires at most 59,964 active cycles and exactly two fields between eligible flips. Wait and flip are excluded. Cold invalidation and refill events exclude their frame and two subsequent records. Timing includes ordinary mask repairs and prefetch. A dash means no eligible interval.

| Fixture | Dark frames / peak cycles / misses | Light frames / peak cycles / misses |
|---|---|---|
| full-clear | 4,703 / 146,846 / 1,301 FAIL | 5,639 / 78,121 / 264 FAIL |
| rounds | 11 / - / 0 PASS | 13 / - / 0 PASS |
| challenge | 89 / 140,400 / 24 FAIL | 108 / 76,693 / 4 FAIL |
| earned | 55 / 123,409 / 35 FAIL | 85 / 53,210 / 0 PASS |
| ownership | 127 / 125,264 / 68 FAIL | 187 / 53,432 / 0 PASS |
| rocks | 3 / - / 0 PASS | 5 / - / 0 PASS |
| slots | 21 / 56,125 / 0 PASS | 20 / 68,706 / 2 FAIL |
| effects | 78 / 56,095 / 0 PASS | 80 / 56,619 / 0 PASS |
| clipping | 83 / - / 0 PASS | 85 / - / 0 PASS |
| smoke-hit | 86 / 49,587 / 0 PASS | 88 / 54,601 / 0 PASS |
| turns | 397 / 32,842 / 0 PASS | 399 / 39,776 / 0 PASS |
| horizontal | 350 / 133,334 / 227 FAIL | 577 / 53,378 / 0 PASS |
| vertical | 577 / 54,506 / 0 PASS | 577 / 53,652 / 0 PASS |
| upward | 275 / 125,891 / 23 FAIL | 290 / 57,997 / 0 PASS |
| endurance | 2,472 / 147,138 / 957 FAIL | 3,165 / 77,363 / 75 FAIL |

Dark passed 275 upward pixel checks. Endurance recorded 0 invalid instruction fetches. Timing failed for full-clear, challenge, earned, ownership, horizontal, upward, endurance.

Light passed 289 upward pixel checks. Endurance recorded 0 invalid instruction fetches. Timing failed for full-clear, challenge, slots, endurance.

The scoped Dark test checked 233 moving masks. The horizontal watchpoint detected no HUD writes to either owner's eraser entry at $A000 in either theme. The stationary HUD fixture passed 18 comparisons. Both XRoar memory initializations reached six flips. No warm full-panel repairs occurred.

All 12 shared regressions passed, including the four six-car stress variants with 1,024 injected cycles. These exercise the baseline renderer. The Phase 4 Light crowded-slot fixture still missed two deadlines. Smoke, crash and diagonal sprite image checks passed.

Dark horizontal frame 87 used 60,965 cycles for terrain and reveal work alone. The HUD draw interval, which includes effects and cars, used another 51,881 cycles. These costs include catch-up after earlier misses. The current renderer cannot sustain the two-field target throughout the tested routes.

## Layout and limits

`build/nrallyx-phase4.rom` is 65,536 bytes. SHA-256 `0cd388af7403d3458a853763333a6343c0c2fa426876539498b0dc9feb9475ac`. Bank usage is 15,594, 15,872, 15,522 and 15,553 bytes against a 15,872-byte limit per bank. All 64 physical pages are assigned. Free space is 97 resident bytes, 278 gameplay bytes, 61 HUD bytes and 74 text bytes.

Physical hardware, arbitrary-duration play, fully earned multi-round progression, sound and exact arcade elapsed timing remain unverified. The endurance and seeded clears use forced collision immunity.
