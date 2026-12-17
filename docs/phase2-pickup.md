# Phase 2 pickup

This separate Maze 0 cartridge contains one normal flag, one rival on a fixed route and no rocks. The score changes from 000 to 100 once. The flag disappears from the road and radar. No contact, pursuit, sounds, tally or round transition are enabled.

## Run

Use the [demo prerequisites](../README.md#clean-checkout-and-hud-editing). From PowerShell at the repository root run

```powershell
.\new-rally-x.ps1 maze-pickup
.\new-rally-x.ps1 maze-pickup-run
```

Drive with arrows or WASD. Start right, then hold down before reaching the first junction. The flag is two cells down that road. Reverse, leave the area and return to check persistence. Restart the cartridge for another pickup.

## Verify

```powershell
.\new-rally-x.ps1 maze-pickup-test
```

The [MAME driver](../scripts/verify_pickup.py) uses keyboard inputs. It approaches from the west, north and south. The east side is blocked. Two runs stop immediately after collection and one reverses immediately. All drive to the southeast and northwest extremes, cross both scrolling seams, use all four buffer and alignment combinations, and return to the flag. Results are under `build/maze-pickup/{horizontal,vertical,south}/`.

The tested SHA-256 was `0c3992690404e7a8e085acab15df55fc5b3379308a3ed5b9838c47b1653c6158`. All 3,029 intervals took two refreshes with no travel refills. Peak active work was 54,068 cycles. The shortest wait after warmup was 5,807 cycles. The [pixel checker](../scripts/pickup_pixels.py) matched 340 whole captures and 183 captures composed of adjacent frames at one scan boundary. Both buffers matched whole images before and after pickup and on the final return. XRoar reached the sixth display flip with randomized RAM. Physical hardware is untested.

## Implementation and limits

The compiler emits an empty road map and a separate nine-tile flag. [Round setup](../src/scroll_demo/pickup.asm) installs one mutable object at (17,32). The car must be closer than 12 pixels to its centre on both axes after simulation. This midpoint convention follows the [arcade probe](../scripts/probe_nrallyx_arcade.lua). The [first normal award](../spec/mechanics.json) is 100 points. The marker is drawn before the rival and flashing player.

On collection, the renderer restores the old overlays and updates the canonical map. Each buffer gets both visible alignments repaired on its next use. The shifted alignment currently displays its mirrored tail. Its primary copy stays off screen for at least 80 pixels of travel, so the renderer can repair those two copies on frames three and four. The prepared strips are outside the central flag area. This schedule and the [erase offsets](../src/scroll_demo/flag_clear.inc) are specific to this object and location.

The initial implementation spent 628 cycles on the first frame. The four-pass version peaked at 485 cycles for the combined pickup check and commit routines, including returns and excluding their two calling instructions. The 512-cycle test covers those routines. Full frame timing separately includes HUD, radar, simulation and rendering. The loaded six-vehicle Phase 1 test remains separate.

The two compiled score states share identical save positions. Both owners refresh the static HUD after a score change even when stationary. The second HUD uses page 59 and 7,677 compressed cartridge bytes. Pages 54 and 55 remain free, with 1,331 resident bytes available. Replace these two fixed states with variable digits before supporting multiple awards.
