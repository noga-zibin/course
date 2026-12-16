#!/usr/bin/env bash
set -euo pipefail
ditto -x -k host/BuildPlay-simulator.zip host
app=host/BuildPlay.app
cp studio.bundle "$app/main.jsbundle"
python3 frontends/portal/scripts/sign-ios-simulator.py "$app"
bundle=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$app/Info.plist")
xcrun simctl list devices available --json > devices.json
for device in iPhone iPad; do
  sim=$(python3 - "$device" <<'PY'
import json, sys
pool=[d for group in json.load(open('devices.json'))['devices'].values() for d in group]
for label in (['Pro Max', 'Plus', 'Pro'] if sys.argv[1]=='iPhone' else ['13-inch', '12.9-inch', 'Pro']):
    matches=[d for d in pool if d['name'].startswith(sys.argv[1]) and label in d['name']]
    if matches:
        print(matches[-1]['udid'])
        break
PY
)
  xcrun simctl bootstatus "$sim" -b
  xcrun simctl install "$sim" "$app"
  xcrun simctl status_bar "$sim" override --time '9:41' --batteryState charged --batteryLevel 100 || true
  xcrun simctl io "$sim" recordVideo --codec=h264 "media/$device.mov" &
  video=$!
  sleep 1
  xcrun simctl launch "$sim" "$bundle"
  for i in $(seq 1 11); do
    sleep 6
    xcrun simctl io "$sim" screenshot "media/$device-$i.png"
  done
  sleep 6
  kill -INT "$video" || true
  wait "$video" || true
  xcrun simctl shutdown "$sim"
done
