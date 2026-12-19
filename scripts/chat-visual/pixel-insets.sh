#!/bin/bash
# The emulator starts its Pixel 7 overlay during boot. If adb restarts at
# the same time (e.g. adb root), boot still succeeds with a generic status
# bar. Require the actual profile before launching either chat fixture.
set -euo pipefail
overlay=com.android.systemui.emulation.pixel_7
for attempt in {1..6}; do
  adb wait-for-device
  if adb shell cmd overlay enable-exclusive --user 0 --category "$overlay" &&
     adb shell cmd overlay list --user 0 | tr -d '\r' | grep -Fx "[x] $overlay"; then
    exit 0
  fi
  sleep 2
done
echo "Missing Pixel 7 screen insets" >&2
adb shell cmd overlay list --user 0
exit 1
