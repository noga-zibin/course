#!/bin/bash
set -euo pipefail
# The emulator may restart its adb daemon immediately after boot.
for attempt in {1..4}; do
  adb wait-for-device
  if adb root; then break; fi
  sleep 3
done
adb wait-for-device
[[ $(adb shell id -u | tr -d '\r') == 0 ]]
case "$SIZE" in
  phone) adb shell wm size 1179x2556; adb shell wm density 480; bash scripts/chat-visual/pixel-insets.sh ;;
  tablet) adb shell wm size 1640x2360; adb shell wm density 320 ;;
  laptop) adb shell wm size 2752x2064; adb shell wm density 320 ;;
esac
adb install --no-streaming "$RUNNER_TEMP/visual.apk"
adb shell am start -n fun.buildplay.debug/.MainActivity
python3 scripts/paired-visual/native.py android /data/data/fun.buildplay.debug/files
