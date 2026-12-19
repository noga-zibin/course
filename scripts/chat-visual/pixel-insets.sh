#!/bin/bash
# adb can restart while the emulator configures the cutout and system
# status bar independently. Boot still succeeds with just one applied.
set -euo pipefail
for attempt in {1..6}; do
  adb wait-for-device
  for overlay in com.android.{internal,systemui}.emulation.pixel_7; do
    adb shell cmd overlay enable-exclusive --user 0 --category "$overlay" || break
  done
  overlays=$(adb shell cmd overlay list --user 0 | tr -d '\r')
  if grep -Fx '[x] com.android.internal.emulation.pixel_7' <<< "$overlays" &&
     grep -Fx '[x] com.android.systemui.emulation.pixel_7' <<< "$overlays"; then
    exit 0
  fi
  sleep 2
done
echo "Missing Pixel 7 screen insets" >&2
adb shell cmd overlay list --user 0
exit 1
