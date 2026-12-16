#!/usr/bin/env bash
set -euo pipefail
if [[ $1 == pack ]]; then
  build=$(find "$ANDROID_HOME/build-tools" -name zipalign | sort -V | tail -1)
  mkdir assets
  cp studio.bundle assets/index.android.bundle
  cp host/BuildPlay.apk host.apk
  zip -qd host.apk 'META-INF/*.RSA' 'META-INF/*.SF' 'META-INF/MANIFEST.MF' || true
  zip -0q host.apk assets/index.android.bundle
  "$build" -f -P 16 4 host.apk aligned.apk
  STORE_DEMO_PASS=$(openssl rand -hex 24)
  export STORE_DEMO_PASS
  keytool -genkeypair -keystore ephemeral.jks -storepass:env STORE_DEMO_PASS -keypass:env STORE_DEMO_PASS -alias temp -keyalg RSA -dname CN=Emulator
  "$(dirname "$build")/apksigner" sign --ks ephemeral.jks --ks-pass env:STORE_DEMO_PASS --out demo.apk aligned.apk
  exit
fi
adb install demo.apk
package=fun.buildplay.debug
adb shell settings put global sysui_demo_allowed 1
adb shell am broadcast -a com.android.systemui.demo -e command enter
adb shell am broadcast -a com.android.systemui.demo -e command notifications -e visible false
adb shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm 0941
for profile in phone:1080x1920:352 small:1224x2176:312 large:1530x2720:280; do
  IFS=: read -r device size density <<< "$profile"
  adb shell am force-stop "$package"
  adb shell wm size "$size"
  adb shell wm density "$density"
  sleep 3
  if [[ $device == phone ]]; then
    adb shell screenrecord --time-limit 89 --bit-rate 16000000 /sdcard/phone.mp4 &
    video=$!
  fi
  adb shell monkey -p "$package" -c android.intent.category.LAUNCHER 1
  for i in $(seq 1 19); do
    sleep 3.7
    adb exec-out screencap -p > "media/$device-$i.png"
  done
  if [[ $device == phone ]]; then
    wait "$video" || true
    adb pull /sdcard/phone.mp4 media/
    adb logcat -d -s ReactNativeJS:E AndroidRuntime:E | tail -70
  fi
done
