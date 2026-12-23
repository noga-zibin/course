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
# Android can asynchronously underline part of a prefilled report while
# the consent dialog closes. Keep the paired emulator's text deterministic.
[[ ${GITHUB_ACTIONS:-} == true && $(adb shell getprop ro.kernel.qemu | tr -d '\r') == 1 ]]
adb shell settings put secure spell_checker_enabled 0
[[ $(adb shell settings get secure spell_checker_enabled | tr -d '\r') == 0 ]]
adb install --no-streaming "$RUNNER_TEMP/visual.apk"
if [[ $SIZE == tablet || $SIZE == laptop ]]; then
  python3 scripts/paired-visual/android_launcher.py
fi
adb shell am start -n fun.buildplay.debug/.MainActivity
PYTHONPATH="$RUNNER_TEMP/png" python3 scripts/paired-visual/native.py android /data/data/fun.buildplay.debug/files
