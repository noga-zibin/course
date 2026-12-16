#!/usr/bin/env bash
set -euo pipefail
apk_path=${1:?Provide the standalone APK path}
results_path=${2:?Provide the results directory}
package_name=${3:-fun.buildplay.debug}
mkdir -p "$results_path"
adb wait-for-device
adb install --no-streaming -r "$apk_path" > "$results_path/install.log"

query_link() {
  adb shell cmd package query-activities --brief -a android.intent.action.VIEW \
    -c android.intent.category.BROWSABLE -d "$1" -p "$package_name"
}

for host in buildplay.fun www.buildplay.fun; do
  for route in '' / /portal '/portal#game=tictactoe' /portal/ /static/portal.html /static/welcome.html /static/app/index.html \
    /support /privacy /privacy/ /delete-account /child-safety /terms /game-index /static/privacy.html \
    /static/delete-account.html /i/abcd /invite/abcd /match/abcd /user/abcd /game/bundled-tictactoe; do
    url="https://$host$route"
    result=$(query_link "$url")
    if [[ "$result" != *"$package_name/"* ]]; then
      echo "Missing native handler for $url: $result" >&2
      exit 1
    fi
  done
  for route in /auth/app-login /auth/oauth/apple/callback /.well-known/assetlinks.json /v2/games /support/private /admin/bug-reports /matches/example; do
    url="https://$host$route"
    result=$(query_link "$url")
    if [[ "$result" == *"$package_name/"* ]]; then
      echo "Unexpected native handler for $url: $result" >&2
      exit 1
    fi
  done
done

adb logcat -c
component=$(adb shell cmd package resolve-activity --brief "$package_name" | tail -n 1 | tr -d '\r')
test -n "$component"
adb shell am start -W -n "$component" --ez buildplayLocalUiTest true > "$results_path/launch.log"
sleep 8
adb exec-out screencap -p > "$results_path/portal-launch.png"
adb logcat -d -s ReactNativeJS:E AndroidRuntime:E > "$results_path/runtime-errors.log"
adb shell pidof "$package_name" > "$results_path/pid.log"
python3 - "$results_path/runtime-errors.log" <<'PY'
from pathlib import Path
import sys
errors = Path(sys.argv[1]).read_text()
if 'FATAL EXCEPTION' in errors or 'ReactNativeJS' in errors:
    raise SystemExit('BuildPlay reported a native/JavaScript error; inspect runtime-errors.log and portal-launch.png')
PY
