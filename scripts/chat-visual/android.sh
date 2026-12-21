#!/usr/bin/env bash
set -euo pipefail
tmp="$RUNNER_TEMP"

# Download the two large SDK packages while preparing the disposable APK.
# A truncated transfer (50673295669) otherwise aborts the emulator action
# before it can boot. Its normal SDK and emulator checks still run.
prepare_emulator_packages() {
  local sdk="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" attempt
  for attempt in 1 2 3; do
    if (set +o pipefail; yes | "$sdk" --install emulator 'system-images;android-35;default;x86_64' --channel=0 >/dev/null); then
      return 0
    fi
    if (( attempt < 3 )); then
      echo "::warning::Android SDK download failed on attempt $attempt. Retrying before emulator launch."
      sleep "$((attempt * 5))"
    fi
  done
  return 1
}
prepare_emulator_packages &
sdk_pid=$!
if [[ ${MATCHED_SIZES:-false} == true ]]; then
  python3 -m pip install 'Pillow>=12,<13'
fi
build=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)
python3 - "$tmp" <<'PY'
from pathlib import Path
from zipfile import ZipFile
import sys
with ZipFile('release/BuildPlay.apk') as old, ZipFile(Path(sys.argv[1])/'unsigned.apk','w') as new:
    assert 'assets/index.android.bundle' in old.namelist()
    for item in old.infolist():
        if item.filename.startswith('META-INF/') and item.filename.upper().endswith(('.SF','.RSA','.DSA','MANIFEST.MF')):continue
        item.extra=b''
        new.writestr(item,Path('bundle/android.hbc').read_bytes() if item.filename=='assets/index.android.bundle' else old.read(item))
PY
"$build/zipalign" -P 16 -f 4 "$tmp/unsigned.apk" "$tmp/aligned.apk"
keytool -genkeypair -keystore "$tmp/visual.jks" -storepass android -keypass android -alias visual -keyalg RSA -dname CN=Visual -validity 1
"$build/apksigner" sign --ks "$tmp/visual.jks" --ks-pass pass:android --out "$tmp/visual.apk" "$tmp/aligned.apk"
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-buildplay-kvm.rules
sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=kvm
wait "$sdk_pid"
