#!/bin/bash
set -euo pipefail
adb root
adb wait-for-device
case "$SIZE" in
  phone) adb shell wm size 1179x2556; adb shell wm density 480 ;;
  tablet) adb shell wm size 1640x2360; adb shell wm density 320 ;;
  laptop) adb shell wm size 1366x1024; adb shell wm density 160 ;;
esac
adb install --no-streaming "$RUNNER_TEMP/visual.apk"
adb shell am start -n fun.buildplay.debug/.MainActivity
python3 scripts/paired-visual/native.py android /data/data/fun.buildplay.debug/files
