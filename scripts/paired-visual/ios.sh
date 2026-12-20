#!/bin/bash
set -euo pipefail
source scripts/paired-visual/wide.sh
case "$SIZE" in
 phone) model=com.apple.CoreSimulator.SimDeviceType.iPhone-16 ;;
 tablet) model=com.apple.CoreSimulator.SimDeviceType.iPad-Air-11-inch-M3 ;;
 laptop) model=$(wide_tablet_type) ;;
esac
runtime=$(xcrun simctl list runtimes -j | jq -r '[.runtimes[]|select(.isAvailable and (.identifier|contains(".iOS-")))]|sort_by(.version)|last.identifier')
udid=$(xcrun simctl create Paired "$model" "$runtime")
xcrun simctl bootstatus "$udid" -b
xcrun simctl status_bar "$udid" override --time 2026-12-19T10:15:00Z --batteryLevel 100
ditto -x -k release/BuildPlay-simulator.zip "$RUNNER_TEMP/visual"
app="$RUNNER_TEMP/visual/BuildPlay.app"
cp bundle/ios.hbc "$app/main.jsbundle"
codesign --force --sign - --preserve-metadata=identifier,entitlements "$app"
xcrun simctl install "$udid" "$app"
id=edu.columbia.gameportal.starter
if [[ $SIZE == laptop ]]; then
  # Landscape-only applications can be letterboxed on a portrait iPad.
  # Turn the simulator itself and leave the app's supported orientations intact.
  export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
  bash frontends/portal/scripts/install-maestro.sh "$RUNNER_TEMP/driver"
  "$RUNNER_TEMP/driver/maestro/bin/maestro" --device "$udid" test scripts/paired-visual/rotate.yaml
else
  xcrun simctl launch "$udid" "$id"
fi
folder=$(xcrun simctl get_app_container "$udid" "$id" data)
python3 -m pip install --target "$RUNNER_TEMP/png" 'Pillow>=11,<13'
PYTHONPATH="$RUNNER_TEMP/png" python3 scripts/paired-visual/native.py "$udid" "$folder/Documents"
