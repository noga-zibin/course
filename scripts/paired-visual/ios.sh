#!/bin/bash
set -euo pipefail
source scripts/paired-visual/simulator.sh
prepare_simulator Paired "$SIZE"
id=edu.columbia.gameportal.starter
if [[ $SIZE == laptop ]]; then
  # Landscape-only applications can be letterboxed on a portrait iPad.
  # Turn the simulator itself and leave the app's supported orientations intact.
  "$RUNNER_TEMP/driver/maestro/bin/maestro" --device "$device" test scripts/paired-visual/rotate.yaml
else
  xcrun simctl launch "$device" "$id"
fi
folder=$(xcrun simctl get_app_container "$device" "$id" data)
PYTHONPATH="$RUNNER_TEMP/png" python3 scripts/paired-visual/native.py "$device" "$folder/Documents"
