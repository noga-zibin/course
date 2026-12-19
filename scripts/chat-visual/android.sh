#!/usr/bin/env bash
set -euo pipefail
tmp="$RUNNER_TEMP"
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
