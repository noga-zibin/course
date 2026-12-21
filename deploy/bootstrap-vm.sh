#!/usr/bin/env bash
# Fresh host only. Prepare without taking over deliveries from the active host.
set -euo pipefail
cd /opt/game-platform
test "$(id -u)" = 0
test "$(stat -c '%u:%a' config.json)" = 0:600
if systemctl is-active --quiet game-platform; then exit 1; fi
umask 022
bash game_platform/deploy/sync-runtime.sh
.venv/bin/python -m game_platform.runtime_vm provision
