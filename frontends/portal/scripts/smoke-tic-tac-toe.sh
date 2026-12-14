#!/usr/bin/env bash
set -euo pipefail

platform=${1:?Provide android or ios}
device=${2:?Provide the device ID}
app_id=${3:?Provide the installed app ID}
output=${4:?Provide the results directory}
maestro=${5:?Provide the Maestro executable}
scripts_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mkdir -p "$output"
route='buildplay://portal#local'

case "$platform" in
  android)
    adb -s "$device" shell am force-stop "$app_id"
    adb -s "$device" shell am start -W -a android.intent.action.VIEW -d "$route" \
      -p "$app_id" --ez buildplayLocalUiTest true
    ;;
  ios)
    SIMCTL_CHILD_BUILDPLAY_LOCAL_UI_TEST=1 xcrun simctl launch --terminate-running-process "$device" "$app_id"
    xcrun simctl openurl "$device" "$route"
    ;;
  *)
    printf 'Unsupported platform: %s\n' "$platform" >&2
    exit 2
    ;;
esac

export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
"$maestro" --device "$device" test -e "APP_ID=$app_id" \
  --format junit --output "$output/junit.xml" \
  --debug-output "$output" --test-output-dir "$output" \
  "$scripts_dir/../native-smoke/tic-tac-toe.yaml"
