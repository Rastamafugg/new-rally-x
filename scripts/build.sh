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
  scroll-demo-run|maze-demo-run|maze-capacity-run|maze-pickup-run)
    demo=${1%-run}
    shift
    pacing=()
    # XRoar uses audio writes to pace the CPU even for a silent cartridge.
    # 200 samples at 48 kHz gives eight writes per 30 Hz game frame.
    if [[ ${PULSE_SERVER:-} == unix:/mnt/wslg/PulseServer && -S /mnt/wslg/PulseServer ]] &&
       "$emulator" -ui null -ao help 2>&1 | grep -Eq '^[[:space:]]*pulse[[:space:]]'; then
      pacing=(-ao pulse -ao-rate 48000 -ao-fragment-frames 200)
    fi
    exec "$emulator" -machine coco3 -ram 512 -cart-type gmc \
      -cart-rom "$PWD/build/nrallyx-$demo.rom" -cart-autorun -tv-input rgb "${pacing[@]}" "$@"
    ;;
  scroll-demo-verify)
    shift
    python3 scripts/verify_scroll_demo.py "$@"
    ;;
  *)
    echo "Usage: bash scripts/build.sh {check-env|maze-pickup|maze-pickup-run|maze-pickup-test|maze-capacity|maze-capacity-test|maze-capacity-run|maze-demo|maze-demo-run|maze-demo-verify|maze-demo-stress|scroll-demo|scroll-demo-run|scroll-demo-verify}" >&2
    exit 2
    ;;
esac
