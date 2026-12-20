#!/usr/bin/env bash
set -euo pipefail
source scripts/paired-visual/wide.sh
tmp="$RUNNER_TEMP"
export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
mkdir -p "$GITHUB_WORKSPACE/shots"
case "$DEVICE" in
  iphone|ipad|wide)
    if [[ "$DEVICE" == iphone ]]; then model=com.apple.CoreSimulator.SimDeviceType.iPhone-16; else model=com.apple.CoreSimulator.SimDeviceType.iPad-Air-11-inch-M3; fi
    if [[ "$DEVICE" == wide ]]; then model=$(wide_tablet_type); fi
    runtime=$(xcrun simctl list runtimes -j | jq -r '[.runtimes[]|select(.isAvailable and (.identifier|contains(".iOS-")))]|sort_by(.version)|last.identifier')
    xcrun simctl list devicetypes | grep -E 'iPhone 16|iPad Air'
    defaults write com.apple.iphonesimulator ConnectHardwareKeyboard -bool false
    device=$(xcrun simctl create Visual "$model" "$runtime")
    xcrun simctl bootstatus "$device" -b
    xcrun simctl status_bar "$device" override --time 10:15 --batteryLevel 100
    ditto -x -k release/BuildPlay-simulator.zip "$tmp/visual"
    app="$tmp/visual/BuildPlay.app"
    cp bundle/ios.hbc "$app/main.jsbundle"
    codesign --force --sign - --preserve-metadata=identifier,entitlements "$app"
    xcrun simctl install "$device" "$app"
    app_id=edu.columbia.gameportal.starter
    xcrun simctl launch "$device" "$app_id"
    sleep 6
    xcrun simctl io "$device" screenshot "$GITHUB_WORKSPACE/shots/launch.png"
    ;;
  pixel*)
    device=emulator-5554
    case "$DEVICE" in
      pixel) adb shell wm size 1080x2400; adb shell wm density 420 ;;
      pixel-phone) adb shell wm size 1179x2556; adb shell wm density 480; bash scripts/chat-visual/pixel-insets.sh ;;
      pixel-tablet) adb shell wm size 1640x2360; adb shell wm density 320 ;;
      pixel-wide) adb shell wm size 2752x2064; adb shell wm density 320 ;;
    esac
    adb shell settings put secure show_ime_with_hard_keyboard 1
    adb install --no-streaming "$tmp/visual.apk"
    # Keep a compositor capture for diagnosing emulator / driver differences.
    # The comparison still requires the pattern in the Maestro screenshot.
    (
      for attempt in {1..900}; do
        if compgen -G "$GITHUB_WORKSPACE/shots/*/flow/takeScreenshot/06-video-viewer.png" >/dev/null; then
          adb exec-out screencap -p > "$GITHUB_WORKSPACE/shots/compositor.png"
          break
        fi
        sleep 0.2
      done
    ) &
    app_id=fun.buildplay.debug
    ;;
esac
# Only the matched fixture pins the external player's cache filename.
audio_title='.*a8888f08.*'
if [[ "$DEVICE" == pixel ]]; then
  audio_title='.*[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-.*'
fi
bash scripts/chat-visual/start-driver.sh "$tmp/driver/maestro/bin/maestro" --device "$device" test -e "DEVICE=$DEVICE" -e "APP_ID=$app_id" -e "AUDIO_TITLE=$audio_title" \
  --debug-output "$GITHUB_WORKSPACE/debug" --test-output-dir "$GITHUB_WORKSPACE/shots" \
  scripts/chat-visual/flow.yaml || {
    status=$?
    # XCTest can stop responding without saving a failure frame in Maestro.
    # Retain the simulator surface separately, never as a named checkpoint.
    if [[ $DEVICE != pixel* ]]; then
      xcrun simctl io "$device" screenshot "$GITHUB_WORKSPACE/shots/failure.png" || true
    fi
    if [[ ${MATCHED_SIZES:-false} == true ]] &&
        python3 scripts/visual_policy.py "$DEVICE" "$GITHUB_WORKSPACE/shots"; then
      echo "::warning::Maestro stopped during report-only steps on $DEVICE. Inspect the uploaded log."
      exit 0
    fi
    exit "$status"
  }
