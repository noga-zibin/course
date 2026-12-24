#!/bin/bash
# Both journeys use the same disposable AOSP Pixel 7 emulator. The emulator
# may enable its overlays after WindowManager has cached the display cutout.
# An enabled overlay alone then leaves the header at either 28dp or 45dp.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && $(adb shell getprop ro.kernel.qemu | tr -d '\r') == 1 ]]
for attempt in {1..4}; do
  adb wait-for-device
  if adb root; then break; fi
  sleep 2
done
adb wait-for-device
[[ $(adb shell id -u | tr -d '\r') == 0 ]]

pixel_overlays() {
  local overlays
  overlays=$(adb shell cmd overlay list --user 0 | tr -d '\r')
  grep -Fx '[x] com.android.internal.emulation.pixel_7' <<< "$overlays" &&
    grep -Fx '[x] com.android.systemui.emulation.pixel_7' <<< "$overlays"
}

for attempt in {1..6}; do
  for overlay in com.android.{internal,systemui}.emulation.pixel_7; do
    adb shell cmd overlay enable-exclusive --user 0 --category "$overlay" || break
  done
  if pixel_overlays; then break; fi
  sleep 2
done
pixel_overlays

# Launcher can provide the navigation inset from its taskbar without a
# window named NavigationBar. Check the provider and its own surface in
# the same WindowManager snapshot, including the current portrait height.
system_bars_ready() {
  awk -v status_height="$1" '
    /Window #[0-9]+ Window\{/ { status = navigation = 0 }
    /mAttrs=.*ty=STATUS_BAR / && $0 ~ ("fillx" status_height "([^0-9]|$)") { status = 1 }
    /mAttrs=.*ty=NAVIGATION_BAR |InsetsFrameProvider: .*type=navigationBars,/ { navigation = 1 }
    /mHasSurface=true isReadyForDisplay\(\)=true/ {
      if (status) haveStatus = 1
      if (navigation) haveNavigation = 1
    }
    END { exit !(haveStatus && haveNavigation) }
  '
}

# In 51281621753 the display had the Pixel cutout but WindowManager kept
# the zero inset from boot. Publish a real display change after launcher
# startup so WindowManager sees the overlay transition. Do this only once,
# before installing the app, without forcing a different size or density.
publish_pixel_cutout() {
  local overlay=com.android.internal.emulation.pixel_7
  local display attempt removed=false
  echo 'Publishing the Pixel cutout to WindowManager after launcher startup'
  adb shell cmd overlay disable --user 0 "$overlay"
  for attempt in {1..15}; do
    display=$(adb shell dumpsys display)
    if grep -F 'DisplayDeviceInfo{"Built-in Screen":' <<< "$display" |
        grep -F '1080 x 2400' | grep -vF 'cutout DisplayCutout' >/dev/null; then
      removed=true
      break
    fi
    sleep 1
  done
  adb shell cmd overlay enable-exclusive --user 0 --category "$overlay"
  pixel_overlays
  if [[ $removed != true ]]; then
    echo 'Pixel display did not report removal of its boot cutout' >&2
    return 1
  fi
}

refresh_standalone_system_ui() {
  # SystemUI can size its status bar before the physical display gets its
  # 136px cutout. Start it once with the final cutout already published.
  local display logical old_pid current_pid windows attempt published=false
  local cutout='cutout DisplayCutout{insets=Rect(0, 136 - 0, 0)'
  # In 51232650831 the physical display already reported 136px but
  # SystemUI still created a 74px window. Wait for the logical inset too.
  local inset='type=displayCutout frame=[0,0][1080,136] visible=true'
  for attempt in {1..30}; do
    display=$(adb shell dumpsys display)
    logical=$(adb shell dumpsys window displays)
    if grep -qF "$cutout" <<< "$display" && grep -qF "$inset" <<< "$logical"; then break; fi
    if [[ $published == false && $attempt -ge 5 && $attempt -le 15 ]] &&
        grep -qF "$cutout" <<< "$display" &&
        grep -qF 'mDisplayCutout=DisplayCutout{insets=Rect(0, 0 - 0, 0)' <<< "$logical"; then
      publish_pixel_cutout
      published=true
    fi
    sleep 2
  done
  if ! grep -F "$cutout" <<< "$display" || ! grep -F "$inset" <<< "$logical"; then
    grep -E 'mDisplayCutout=|type=(statusBars|displayCutout) ' <<< "$logical" || true
    echo 'Standalone Pixel cutout did not become ready' >&2
    return 1
  fi
  old_pid=$(adb shell pidof -s com.android.systemui | tr -d '\r')
  [[ $old_pid =~ ^[0-9]+$ ]]
  adb shell kill -TERM "$old_pid"
  for attempt in {1..30}; do
    current_pid=$(adb shell pidof -s com.android.systemui | tr -d '\r' || true)
    if [[ $current_pid =~ ^[0-9]+$ && $current_pid != "$old_pid" ]]; then
      if adb shell input keyevent KEYCODE_WAKEUP &&
          adb shell wm dismiss-keyguard &&
          windows=$(adb shell dumpsys window -a windows) &&
          system_bars_ready 136 <<< "$windows" &&
          adb shell dumpsys window | grep 'mCurrentFocus=.*com.android.launcher3'; then
        echo 'Standalone Pixel SystemUI restarted with the final display cutout'
        return 0
      fi
    fi
    sleep 2
  done
  echo 'Standalone Pixel SystemUI did not restore its system bars' >&2
  adb shell dumpsys window -a windows |
    grep -E 'Window #|mAttrs=|InsetsFrameProvider: .*type=(status|navigation)Bars,|mHasSurface=' || true
  return 1
}

matched_system_bars_ready() {
  local display windows
  display=$(adb shell dumpsys window displays) &&
    grep -qF 'type=statusBars frame=[0,0][1179,84] visible=true' <<< "$display" &&
    grep -qF 'type=navigationBars frame=[0,2412][1179,2556] visible=true' <<< "$display" &&
    windows=$(adb shell dumpsys window -a windows) &&
    system_bars_ready 84 <<< "$windows"
}

refresh_matched_system_ui() {
  local attempt old_pid current_pid
  for attempt in {1..10}; do
    if matched_system_bars_ready; then return 0; fi
    sleep 1
  done

  # In 51526063275 Quickstep gained focus with an 84px status inset
  # but the 144px navigation bar was absent throughout the paired run.
  # Restart SystemUI once before launching BuildPlay so its first layout
  # receives both insets from the final portrait display.
  echo 'Matched Pixel system bars are incomplete. Restarting SystemUI before capture.'
  adb shell dumpsys window displays | grep -E 'InsetsSource .*type=(status|navigation)Bars ' || true
  old_pid=$(adb shell pidof -s com.android.systemui | tr -d '\r')
  [[ $old_pid =~ ^[0-9]+$ ]]
  adb shell kill -TERM "$old_pid"
  for attempt in {1..30}; do
    current_pid=$(adb shell pidof -s com.android.systemui | tr -d '\r' || true)
    if [[ $current_pid =~ ^[0-9]+$ && $current_pid != "$old_pid" ]] &&
        adb shell input keyevent KEYCODE_WAKEUP &&
        adb shell wm dismiss-keyguard &&
        adb shell dumpsys window | grep 'mCurrentFocus=.*com.android.launcher3' &&
        matched_system_bars_ready; then
      echo 'Matched Pixel SystemUI restored both system bars'
      return 0
    fi
    sleep 1
  done
  echo 'Matched Pixel SystemUI did not restore its system bars' >&2
  adb shell dumpsys window displays
  return 1
}

# Reload the Android framework once with the final display metrics and
# overlays. Wait for the launcher before installing or starting BuildPlay.
sleep 3
adb shell stop
adb shell setprop sys.boot_completed 0
adb shell start
for attempt in {1..60}; do
  if [[ $(adb shell getprop sys.boot_completed | tr -d '\r') == 1 ]]; then
    adb shell input keyevent KEYCODE_WAKEUP
    adb shell wm dismiss-keyguard
    if ! adb shell dumpsys window | grep 'mCurrentFocus=.*com.android.launcher3'; then
      sleep 2
      continue
    fi
    pixel_overlays
    if [[ ${1:-} == standalone ]]; then
      refresh_standalone_system_ui
    else
      refresh_matched_system_ui
    fi
    adb shell dumpsys window displays |
      grep -E 'InsetsSource .*type=(statusBars|navigationBars|displayCutout) ' || true
    exit 0
  fi
  sleep 2
done
echo 'Pixel launcher did not become ready' >&2
adb shell dumpsys window displays
exit 1
