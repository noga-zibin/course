#!/bin/bash
set -euo pipefail
case "$SIZE" in
 phone) model=iPhone-16 ;;
 tablet) model=iPad-Air-11-inch-M3 ;;
 laptop) model=iPad-Pro-13-inch-M4 ;;
esac
runtime=$(xcrun simctl list runtimes -j | jq -r '[.runtimes[]|select(.isAvailable and (.identifier|contains(".iOS-")))]|sort_by(.version)|last.identifier')
udid=$(xcrun simctl create Paired "com.apple.CoreSimulator.SimDeviceType.$model" "$runtime")
xcrun simctl bootstatus "$udid" -b
xcrun simctl status_bar "$udid" override --time 10:15 --batteryLevel 100
ditto -x -k release/BuildPlay-simulator.zip "$RUNNER_TEMP/visual"
app="$RUNNER_TEMP/visual/BuildPlay.app"
cp bundle/ios.hbc "$app/main.jsbundle"
if [[ $SIZE == laptop ]]; then
  for key in UISupportedInterfaceOrientations 'UISupportedInterfaceOrientations~ipad'; do
    plutil -replace "$key" -json '["UIInterfaceOrientationLandscapeLeft"]' "$app/Info.plist"
  done
fi
codesign --force --sign - --preserve-metadata=identifier,entitlements "$app"
xcrun simctl install "$udid" "$app"
id=edu.columbia.gameportal.starter
xcrun simctl launch "$udid" "$id"
folder=$(xcrun simctl get_app_container "$udid" "$id" data)
python3 scripts/paired-visual/native.py "$udid" "$folder/Documents"
