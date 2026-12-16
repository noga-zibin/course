#!/usr/bin/env bash
set -euo pipefail
ditto -x -k host/BuildPlay-simulator.zip host
app=host/BuildPlay.app
cp studio.bundle "$app/main.jsbundle"
python3 frontends/portal/scripts/sign-ios-simulator.py "$app"
bundle=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$app/Info.plist")
xcrun simctl list devices available --json > devices.json
for device in "$1"; do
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
  python3 - "$sim" "$device" "$bundle" <<'PY'
from pathlib import Path
import signal
import subprocess
import sys
import time

sim, device, bundle = sys.argv[1:]
command = ['xcrun', 'simctl', 'io', sim]
video = subprocess.Popen(command + ['recordVideo', '--codec=h264', f'media/{device}.mov'])
try:
    time.sleep(1)
    subprocess.run(['xcrun','simctl','launch',sim,bundle],check=True,timeout=45)
    start = time.monotonic()
    for i in range(1, 21):
        time.sleep(max(0, start+3.7*i-time.monotonic()))
        subprocess.run(command + ['screenshot',f'media/{device}-{i}.png'],timeout=15,check=True)
finally:
    video.send_signal(signal.SIGINT)
    try:
        video.wait(20)
    except subprocess.TimeoutExpired:
        video.kill()
PY
  xcrun simctl shutdown "$sim"
done
