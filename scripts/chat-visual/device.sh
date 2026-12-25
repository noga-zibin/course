#!/usr/bin/env bash
set -euo pipefail
tmp="$RUNNER_TEMP"
export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
mkdir -p "$GITHUB_WORKSPACE/shots"

record_android_failure() {
  local status=$?
  if (( status == 0 )); then
    return
  fi
  local layers
  # In 51469983297 AudioPreview delivered the entire tone while captures
  # still showed chat. Capture the framebuffer independently of Maestro
  # before querying the window state and compositor layers.
  local framebuffer="$GITHUB_WORKSPACE/shots/compositor-failure"
  # Limit the log to system media tags and redact URIs in their messages.
  {
    if timeout 10s adb exec-out screencap -p > "$framebuffer.tmp" && [[ -s "$framebuffer.tmp" ]]; then
      mv "$framebuffer.tmp" "$framebuffer.png"
    else
      rm -f "$framebuffer.tmp"
    fi
    timeout 10s adb shell dumpsys window windows | awk '
      /^[[:space:]]*Window #[0-9]+ Window\{/ {
        viewer = /com[.]android[.]music\//
        if (viewer) print
      }
      /mCurrentFocus=/ || (viewer && /mViewVisibility=|mHasSurface=|mDrawState=|mSurfaceController=|isOnScreen=|isVisible=/) { print }
    ' || true
    if layers=$(timeout 10s adb shell dumpsys SurfaceFlinger --list); then
      printf 'AudioPreview compositor layers:\n'
      printf '%s\n' "$layers" | awk '
        /com[.]android[.]music\/.*AudioPreview/ && count++ < 20 { print }
        END { if (!count) print "(no matching layer)" }
      '
    fi
    timeout 10s adb logcat -d -v brief -s AudioPreview MediaPlayer MediaPlayerNative \
      NuPlayer NuPlayerDriver GenericSource AudioTrack AudioFlinger MediaFocusControl |
      sed -E 's@[[:alnum:]+.-]+://[^[:space:]]+@[uri]@g' | tail -n 200 || true
  } > "$GITHUB_WORKSPACE/shots/device-logcat.txt" 2>&1 || true
  return "$status"
}

case "$DEVICE" in
  iphone|ipad|wide)
    source scripts/paired-visual/simulator.sh
    defaults write com.apple.iphonesimulator ConnectHardwareKeyboard -bool false
    prepare_simulator Visual "$DEVICE"
    if [[ ${DIRECT_XCTEST:-false} == true ]]; then
      exec bash scripts/chat-visual/ios/run.sh "$device"
    fi
    # On a cold Intel host the iPad XCTest installer exceeded six minutes
    # before the first command in 50963667113. Keep the walkthrough deadline.
    if [[ ${MATCHED_SIZES:-false} == false && ${RUNNER_ARCH:-} == X64 ]]; then
      export MAESTRO_DRIVER_STARTUP_TIMEOUT=600000
    fi
    app_id=edu.columbia.gameportal.starter
    # Start the fresh fixture once, independently of Maestro's launch command.
    # The flow still requires the conversation and both days before capture.
    if ! xcrun simctl launch "$device" "$app_id"; then
      echo "::error::Simulator failed to launch the chat fixture before Maestro"
      xcrun simctl io "$device" screenshot "$GITHUB_WORKSPACE/shots/failure.png" || true
      exit 1
    fi
    ;;
  pixel*)
    trap record_android_failure EXIT
    device=emulator-5554
    case "$DEVICE" in
      pixel)
        # Boot at stock metrics in display.sh. A forced size can leave
        # WindowManager using different cutout geometry from the display.
        size=$(adb shell wm size | tr -d '\r')
        density=$(adb shell wm density | tr -d '\r')
        printf '%s\n' "$size" "$density"
        [[ $size == 'Physical size: 1080x2400' && $density == 'Physical density: 420' ]]
        bash scripts/chat-visual/pixel-insets.sh standalone
        ;;
      pixel-phone) adb shell wm size 1179x2556; adb shell wm density 480; bash scripts/chat-visual/pixel-insets.sh ;;
      pixel-tablet) adb shell wm size 1640x2360; adb shell wm density 320 ;;
      pixel-wide) adb shell wm size 2752x2064; adb shell wm density 320 ;;
    esac
    adb shell settings put secure show_ime_with_hard_keyboard 1
    adb install --no-streaming "$tmp/visual.apk"
    if [[ $DEVICE == pixel-tablet || $DEVICE == pixel-wide ]]; then
      python3 scripts/paired-visual/android_launcher.py
    fi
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
bash scripts/chat-visual/start-driver.sh "$tmp/driver/maestro/bin/maestro" --device "$device" test -e "DEVICE=$DEVICE" -e "APP_ID=$app_id" \
  -e "MATCHED_SIZES=${MATCHED_SIZES:-false}" \
  --debug-output "$GITHUB_WORKSPACE/debug" --test-output-dir "$GITHUB_WORKSPACE/shots" \
  scripts/chat-visual/flow.yaml || {
    status=$?
    # XCTest can stop responding without saving a failure frame in Maestro.
    # Retain the simulator surface separately, never as a named checkpoint.
    if [[ $DEVICE != pixel* ]]; then
      xcrun simctl io "$device" screenshot "$GITHUB_WORKSPACE/shots/failure.png" || true
      # Maestro can log a driver exception after closing the per-flow log.
      # Keep exception types and call sites from the hidden session log
      # without exporting the full debug directory or exception payloads.
      for log in "$GITHUB_WORKSPACE"/debug/.maestro/tests/*/maestro.log; do
        [[ -f "$log" ]] || continue
        awk '
          $2 == "[ERROR]" && $3 ~ /^[[:alnum:]_.$-]+:$/ { print $1, $3 }
          /^(Caused by: )?[[:alnum:]_.$]+(Exception|Error)([$:]|$)/ {
            type = ($1 == "Caused" ? $3 : $1)
            sub(/:.*/, "", type)
            print type
            frames = 8
          }
          frames && $1 == "at" && $2 ~ /^(maestro|xcuitest|ios)[.]/ {
            print "  at", $2
            frames--
          }
        ' "$log" | tail -n 80 >> "$GITHUB_WORKSPACE/shots/maestro-errors.log" || true
      done
    fi
    if [[ ${MATCHED_SIZES:-false} == true ]] &&
        python3 scripts/visual_policy.py "$DEVICE" "$GITHUB_WORKSPACE/shots"; then
      echo "::warning::Maestro stopped during report-only steps on $DEVICE. Inspect the uploaded log."
      exit 0
    fi
    exit "$status"
  }
if [[ $DEVICE == pixel* ]]; then
  # This is a translucent window. The transcript behind it already has
  # the same filename, so a title match alone cannot establish playback.
  adb shell dumpsys window | grep -E 'mCurrentFocus=.*com[.]android[.]music/'
fi
if [[ $DEVICE == pixel* && ${MATCHED_SIZES:-false} == true ]]; then
  # The external audio player is the last step. No taps or navigation
  # after the title assertion until the full seek bar reaches the framebuffer.
  python3 scripts/chat-visual/audio_player.py "$GITHUB_WORKSPACE/shots"
  if [[ $DEVICE == pixel-tablet || $DEVICE == pixel-wide ]]; then
    python3 scripts/paired-visual/android_launcher.py --check-chat "$GITHUB_WORKSPACE/shots"
  fi
fi
