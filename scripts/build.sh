#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
# PowerShell invokes a non-login WSL shell. Respect the user's local
# XRoar wrapper (SDL2 on WSLg) even if .profile has not updated PATH.
emulator=${XROAR:-xroar}
if [[ -z ${XROAR:-} && -x $HOME/.local/bin/xroar ]]; then
  emulator="$HOME/.local/bin/xroar"
fi
case ${1:-check-env} in
  phase4-disk)
    shift
    python3 scripts/build_phase4_disk.py "$@"
    ;;
  phase4-disk-test)
    shift
    python3 scripts/verify_phase4_disk.py "$@"
    ;;
  phase4-disk-run)
    shift
    preset=${PHASE4_AUDIO_PRESET:-dac}
    if [[ ${1:-} == --preset ]]; then
      preset=${2:?--preset requires dac, gmc, mpi, orchestra90 or null-audio}
      shift 2
    fi
    hardware=(-cart rsdos)
    audio=()
    case ${preset,,} in
      dac) ;;
      null-audio) audio=(-ao null) ;;
      orchestra90|orchestra-90|orch90)
        hardware=(-cart mpi -mpi-slot 3 -mpi-load-cart 3=rsdos -mpi-load-cart 0=orch90) ;;
      gmc|mpi)
        : "${PHASE4_GMC_ROM:?Set PHASE4_GMC_ROM to the local GMC cartridge ROM}"
        hardware=(-cart phase4-gmc -cart-type gmc -cart-rom "$PHASE4_GMC_ROM"
          -cart mpi -mpi-slot 3 -mpi-load-cart 0=phase4-gmc -mpi-load-cart 3=rsdos) ;;
      *) echo "Unknown Phase 4 audio preset: $preset" >&2; exit 2 ;;
    esac
    exec "$emulator" -machine coco3 -ram 512 "${hardware[@]}" -tv-input rgb \
      "${audio[@]}" -load-fd0 "$PWD/build/nrallyx-phase4.dsk" \
      -type $'LOADM"NRALLYX":EXEC\r' "$@"
    ;;
  phase4)
    MAZE_PHASE4=1 MAZE_DEMO=1 bash scripts/build.sh scroll-demo
    ;;
  phase4-test)
    shift
    MAZE_PHASE4=1 MAZE_DEMO=1 python3 scripts/verify_phase4.py "$@"
    ;;
  round1)
    MAZE_ROUND=1 MAZE_DEMO=1 bash scripts/build.sh scroll-demo
    ;;
  round1-test)
    shift
    MAZE_ROUND=1 MAZE_DEMO=1 python3 scripts/verify_round.py "$@"
    ;;
  maze-pickup)
    MAZE_PICKUP=1 MAZE_DEMO=1 bash scripts/build.sh scroll-demo
    ;;
  maze-pickup-test)
    shift
    MAZE_PICKUP=1 MAZE_DEMO=1 python3 scripts/verify_pickup.py "$@"
    ;;
  maze-capacity)
    MAZE_CAPACITY=1 MAZE_DEMO=1 bash scripts/build.sh scroll-demo
    ;;
  maze-capacity-test)
    shift
    MAZE_CAPACITY=1 MAZE_DEMO=1 python3 scripts/stress_maze_demo.py "$@"
    ;;
  check-env)
    python3 --version
    lwasm --version
    mame -version
    "$emulator" --version
    python3 -c 'from PIL import Image'
    mame -verifyroms coco3
    ;;
  maze-demo)
    MAZE_DEMO=1 bash scripts/build.sh scroll-demo
    ;;
  maze-demo-verify)
    shift
    MAZE_DEMO=1 python3 scripts/verify_maze_demo.py "$@"
    python3 scripts/analyze_maze_timing.py --no-refills --max-gap-fields 2 --check-normal-cadence
    ;;
  maze-demo-stress)
    shift
    MAZE_DEMO=1 python3 scripts/stress_maze_demo.py "$@"
    ;;
  scroll-demo)
    python3 scripts/compile_scroll_demo.py
    python3 scripts/build_scroll_demo_gmc.py
    ;;
  scroll-demo-run|maze-demo-run|maze-capacity-run|maze-pickup-run|round1-run|phase4-run)
    demo=${1%-run}
    shift
    # Default to -ao null until Phase 5 integrates GMC audio, so WSLg's
    # suspended RDPSink does not stall XRoar's CPU pacer. Pass audio flags
    # after the target name to override.
    pacing=(-ao null)
    exec "$emulator" -machine coco3 -ram 512 -cart-type gmc \
      -cart-rom "$PWD/build/nrallyx-$demo.rom" -cart-autorun -tv-input rgb "${pacing[@]}" "$@"
    ;;
  scroll-demo-verify)
    shift
    python3 scripts/verify_scroll_demo.py "$@"
    ;;
  *)
    echo "Usage: bash scripts/build.sh {check-env|phase4|phase4-run|phase4-test|phase4-disk|phase4-disk-run|phase4-disk-test|round1|round1-run|round1-test|maze-pickup|maze-pickup-run|maze-pickup-test|maze-capacity|maze-capacity-test|maze-capacity-run|maze-demo|maze-demo-run|maze-demo-verify|maze-demo-stress|scroll-demo|scroll-demo-run|scroll-demo-verify}" >&2
    exit 2
    ;;
esac
