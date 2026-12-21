#!/bin/bash
set -euo pipefail
source scripts/paired-visual/simulator.sh
prepare_simulator Paired "$SIZE"
id=edu.columbia.gameportal.starter
rotate=false
if [[ $SIZE == laptop && -z ${SIMULATOR:-} ]]; then
  rotate=true
else
  xcrun simctl launch "$device" "$id"
  if [[ $SIZE == laptop ]]; then
    # The shared iPad generally retains the walkthrough orientation. Only
    # skip a second XCTest session if the freshly installed app confirms it.
    data=$(xcrun simctl get_app_container "$device" "$id" data)
    rotate=true
    for ((attempt=0;attempt<40;attempt++)); do
      if jq -e '.ready and .width > .height and .height > 0' "$data/Documents/result.json" >/dev/null 2>&1; then
        echo "Reusing landscape orientation reported by the paired app"
        rotate=false
        break
      fi
      sleep .25
    done
  fi
fi
if [[ $rotate == true ]]; then
  if [[ ! -x "$RUNNER_TEMP/driver/maestro/bin/maestro" ]]; then
    export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
    bash frontends/portal/scripts/install-maestro.sh "$RUNNER_TEMP/driver"
  fi
  # Landscape-only applications can be letterboxed on a portrait iPad.
  # Turn the simulator itself and leave the app's supported orientations intact.
  "$RUNNER_TEMP/driver/maestro/bin/maestro" --device "$device" test scripts/paired-visual/rotate.yaml
fi
folder=$(xcrun simctl get_app_container "$device" "$id" data)
PYTHONPATH="$RUNNER_TEMP/png" python3 scripts/paired-visual/native.py "$device" "$folder/Documents"
