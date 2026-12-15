#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
case ${1:-check-env} in
  check-env)
    python3 --version
    lwasm --version
    mame -version
    xroar --version
    python3 -c 'from PIL import Image'
    mame -verifyroms coco3
    ;;
  scroll-demo)
    python3 scripts/compile_scroll_demo.py
    python3 scripts/build_scroll_demo_gmc.py
    ;;
  scroll-demo-run)
    shift
    exec xroar -machine coco3 -ram 512 -cart-type gmc \
      -cart-rom "$PWD/build/nrallyx-scroll-demo.rom" -cart-autorun -tv-input rgb "$@"
    ;;
  scroll-demo-verify)
    shift
    python3 scripts/verify_scroll_demo.py "$@"
    ;;
  *)
    echo "Usage: bash scripts/build.sh {check-env|scroll-demo|scroll-demo-run|scroll-demo-verify}" >&2
    exit 2
    ;;
esac
