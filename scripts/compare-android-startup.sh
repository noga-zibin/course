#!/usr/bin/env bash
set -euo pipefail
serial=${ANDROID_SERIAL:-emulator-5554}
mkdir -p samples
for pass in reference-1 candidate-1 candidate-2 reference-2; do
  echo "Measuring $pass"
  adb -s "$serial" install --no-streaming "${pass%-*}/BuildPlay.apk"
  python3 tests/performance/wait-for-android-emulator-idle.py --serial "$serial"
  python3 tests/performance/measure-android-first-draw.py --serial "$serial" "samples/$pass.json"
  adb -s "$serial" uninstall fun.buildplay.debug
done

# Collect all four sets before checking the unchanged release budget. A slow
# reference is useful diagnostic data, but cannot fail the candidate's check.
python3 - <<'PY' | tee -a "$GITHUB_STEP_SUMMARY"
import json
from pathlib import Path
from statistics import mean

print("| APK | First pass (ms) | Second pass (ms) | Overall mean (ms) |")
print("|---|---:|---:|---:|")
for label in ("reference", "candidate"):
    first, second = [json.loads(Path(f"samples/{label}-{i}.json").read_text()) for i in (1, 2)]
    print(f"| {label} | {mean(first):.1f} | {mean(second):.1f} | {mean(first + second):.1f} |")
PY
export BUILDPLAY_PERF_PLATFORM=android
result=0
for pass in reference-1 candidate-1 candidate-2 reference-2; do
  echo "Checking $pass"
  if ! BUILDPLAY_PERF_INPUT="samples/$pass.json" node --test tests/performance/cold-startup.test.mjs; then
    if [[ $pass == candidate-* ]]; then result=1; fi
  fi
done
exit "$result"
