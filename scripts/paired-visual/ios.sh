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
xcrun simctl status_bar "$udid" override --time 10:15 --batteryLevel 100
ditto -x -k release/BuildPlay-simulator.zip "$RUNNER_TEMP/visual"
app="$RUNNER_TEMP/visual/BuildPlay.app"
cp bundle/ios.hbc "$app/main.jsbundle"
if [[ $SIZE == laptop ]]; then
  landscape_only "$app"
fi
codesign --force --sign - --preserve-metadata=identifier,entitlements "$app"
xcrun simctl install "$udid" "$app"
id=edu.columbia.gameportal.starter
xcrun simctl launch "$udid" "$id"
folder=$(xcrun simctl get_app_container "$udid" "$id" data)
python3 scripts/paired-visual/native.py "$udid" "$folder/Documents"
