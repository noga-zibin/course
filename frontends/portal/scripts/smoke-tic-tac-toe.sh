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
    # The existing local-only simulator app receives the link once XCTest is ready.
    :
    ;;
  *)
    printf 'Unsupported platform: %s\n' "$platform" >&2
    exit 2
    ;;
esac

export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
# On hosted Intel Macs the XCTest installer can exhaust six minutes
# before Maestro starts the flow (51189767648). Only extend driver setup.
if [[ $platform == ios && ${RUNNER_ARCH:-} == X64 ]]; then
  export MAESTRO_DRIVER_STARTUP_TIMEOUT=600000
fi
play_turn() {
  local results=$1 resume=$2
  mkdir -p "$results"
  "$maestro" --device "$device" test -e "APP_ID=$app_id" -e "LOCAL_ROUTE=$route" -e "RESUME_LINK=$resume" \
    --format junit --output "$results/junit.xml" \
    --debug-output "$results" --test-output-dir "$results" \
    "$scripts_dir/../native-smoke/tic-tac-toe.yaml"
}

play_turn "$output" no || {
  status=$?
  if [[ $platform != ios ]] || ! python3 "$scripts_dir/ios-link-handoff.py" "$output"; then
    exit "$status"
  fi
  echo "::warning::XCTest disconnected during link confirmation. Reconnecting once to the same simulator."
  xcrun simctl io "$device" screenshot "$output/interrupted.png" || true
  play_turn "$output/resumed" yes
}
