# Gameplay integration plan

This proposal starts from [scrolling baseline 4531b43](https://github.com/Rastamafugg/new-rally-x/commit/4531b436652906bb13f7436b4919092654301043). Keep the free-drive and stress commands as regression fixtures. Build gameplay as a separate target sharing the renderer. The first playable milestone is a complete single-player Round 1, including a retry and a transition to Round 2.

## Constraints and decisions

- The [six-car measurements](maze-demo.md#six-car-stress-test) support an initial **1,024 additional 6809 cycles per displayed frame** across gameplay, audio, interrupts, memory mapping and extra drawing. At two ticks per frame that averages 512 cycles per tick. The smallest observed wait with the test load was 767 cycles. Keep that as a safety margin. Replacing demonstration logic can recover cycles. Count savings only after profiling the replacement.
- The display budget is 59,964 cycles per two refreshes. Keep the two-pixel horizontal camera grid, full driving speed, steady same-direction car spacing, transparent editable HUD and blinking player marker. Use simulation ticks for movement, timers and sound. Compare the nominal 59.923 Hz CoCo refresh with the source timing in [hardware](../spec/hardware.json) and [audio](../spec/audio.json) before choosing how to handle long-term drift.
- The [memory map](maze-demo.md#circular-scrolling) leaves RAM pages 54, 55 and 59 free. Prototype state and lookup tables on 54, optional sprite poses on 55 and phase-specific code or audio on 59. Measure the actual fit before reserving them. Resident runtime space is 1,696 bytes. The HUD page has 701 bytes left. The four readable cartridge tails are 1,301, 7,170, 6,872 and 5,628 bytes. A single asset larger than 7,170 bytes needs splitting, compression or repacking.
- Keep the active HUD focused on score, fuel, lives, round and radar. Show the shared record outside active play. Keep test controls and automatic driving separate from the gameplay smoke binding.

## Phases and exit tests

### 1. Prove capacity before adding rules

The [Phase 1 measurements](phase1-capacity.md) support 512 additional cycles per displayed frame for the first pickup experiment with four-direction cars. This allowance applies on top of the combined workload below.

Separate simulated actors, radar markers and screen sprites. [Mechanics](../spec/mechanics.json) lists seven rivals in Round 3 while [hardware](../spec/hardware.json) specifies six sprite slots. Simulate eight cars, select up to six for drawing and keep all active cars on radar. Verify the source selection order with crowded captures. Do not discard an actor's movement or collision state when it loses a drawing slot.

Run three small experiments first. Exercise eight active cars with six displayed and ten flag markers. Remove one object while crossing a buffer seam. Play a representative sound-register burst during a turn. Cost the remaining turn and spin poses before expanding the generated sprite code. Run the experiments together and record peak component times and bank placement. If the combined work misses the deadline, optimize the measured bottleneck before proceeding.

### 2. Make one pickup work end to end

The [one-flag build and verification results](phase2-pickup.md) cover all three connected approaches at (17,32). General object placement, variable scores and pursuit still need implementation.

Use a repeatable Round 1 setup on Maze 0. Replace baked demonstration flags and rocks with a mutable object list and an underlying road map. One pickup must update the object, score, HUD and radar exactly once. Erase old overlays before repainting. Invalidate every affected buffer owner, alignment, mirrored row and prepared strip before its next use. Invalidate retained HUD pixels if the background beneath them changes.

Pass when the collected flag stays gone after reversing, switching alignments, crossing both seams, stopping and returning from outside the cached window. Compare both buffers against a software reference. A pickup must never require a full maze refill.

### 3. Complete the first playable round

Implement the [flow states](../spec/flow.json) for setup, start, active play, tally, life loss, retry and game over. Start with one pursuing rival, ten flags and no rocks. Use the extracted movement, intersection, collision, fuel, smoke, bonus and extra-life rules. Drive the score and fuel displays from state. Wire [event and animation](../spec/events-animations.json) cues to the same transitions.

Replay normal and special flag order, lucky flag before and at the final pickup, low fuel, smoke activation, stun recovery, crash and retry. Check score, fuel, remaining flags and lives after each event. Finish all ten flags, advance once to Round 2 and separately exhaust all lives. Compare earned progression with recorded runs wherever available. Label forced transitions separately.

### 4. Expand rounds and player ownership

Generate compact data for the four gameplay mazes using [maze selection](../spec/mazes.json) and the separate difficulty records. Load a maze during setup. Add seeded placement, rocks, higher rival counts, challenging stages and alternating players. Preserve each side's score, round, lives, object lists, elapsed time and fuel state.

Exercise Round 3 with seven rivals, the Round 4 maze change, later challenging stages, the Round 16 maze wrap and difficulty records beyond it. Switch players after a loss and verify the returning side's state. Check that every object is reachable and every packed asset fits its bank.

### 5. Integrate sound and presentation

Use the audio timing measured in Phase 1 to build the GMC SN76489 player. Test music, simultaneous effects, priority and interruption during live play. Add boot, credits, title, cast, the separate demo maze, attract playback, game over and record celebration using [screens](../spec/screens.json) and the flow graph. Keep the arcade's single volatile record, initial 20,000 and existing-record tie rule as the starting behaviour.

Verify a complete unattended attract cycle, interruption by start, return from game over, tied and higher records, and sound gating. Recheck peak scrolling with actual sound writes and simultaneous pickup or collision effects.

### 6. Finish controls, diagnostics and release checks

Use [options and debug](../spec/options-debug.json) to separate arcade settings from CoCo extensions. Add input mapping and replay diagnostics. Treat persistent scores and initials as optional extensions pending a storage decision. Confirm menu changes apply at the intended reset boundary.

Run clean builds, scripted play, randomized-RAM boot, windowed XRoar and physical 512 KiB CoCo 3/GMC checks. Keep hardware status explicitly unverified until measured. Archive the cartridge hash, memory map, timings, replay inputs and any remaining deviations.

## Evidence needed for acceptance tests

Keep the following checks separate from the performance tests. For each capture, record the source revision, starting state, input sequence and frame numbers so the result can be reproduced.

| Phase | Test case | What the evidence supports |
|---|---|---|
| 2–3 | Record a flag pickup while stationary and another while scrolling. Capture the first visible score popup and the first frame showing restored terrain. | Check one award and correct restoration. Leave the exact popup duration open until the captures establish it. See `flag_score_popup` in [events and animations](../spec/events-animations.json). |
| 4 | Trace reads of `$3500–$357F` during boot, normal play, a challenging stage and round rollover. Record the reader address and game state for any hit. | The recorded runs only establish a boot checksum read. Use verified round records for expected behaviour. A post-boot read would warrant investigation before assigning these tables a role. |
| 5 | Record an isolated crash and a simultaneous extra-life melody and sound effect. Identify the target cartridge oscillator from hardware documentation or measurement before calculating tone dividers. | Check cue order and that both voices remain audible. Leave crash duration and exact pitch open until measured. Treat the chip mapping as a port choice. See [audio](../spec/audio.json). |
| 5–6 | Start from reset, tie the shared record, exceed it and reset again. If an extended table is approved, separately test insertion, initials cancellation, inactivity and reload. | The arcade check covers one volatile record and preserves the previous score on a tie. The ten-entry table and initials are optional. Choose a timeout before testing inactivity. See `high_score_management` in [mechanics](../spec/mechanics.json). |

## Regression policy

Run these existing checks before changing the renderer and after each shared renderer change.

```powershell
python scripts/validate_extraction.py --repository
.\new-rally-x.ps1 maze-demo
.\new-rally-x.ps1 maze-demo-verify
.\new-rally-x.ps1 maze-demo-stress 1024
.\new-rally-x.ps1 maze-demo-stress 1024 --reverse
.\new-rally-x.ps1 maze-demo-stress 1024 --mixed
.\new-rally-x.ps1 maze-demo-stress 1024 --mixed --reverse
```

The synthetic load represents future work in the demo. Profile the gameplay target with real work enabled and the synthetic loop disabled. Add only the unused portion of the allowance when testing remaining capacity. Require two refreshes per moving frame, zero travel refills and no unexplained raster differences. Test reversals, diagonal turns, simultaneous events and stationary HUD changes separately. Report forced relocations outside the ordinary play sample.

Keep unknown actor fields and the unresolved coordinate tables at `$3500–$357F` out of gameplay assumptions. Record any new evidence alongside the affected rule before relying on it.
