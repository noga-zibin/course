#!/usr/bin/env bash
set -euo pipefail
cd /opt/game-platform
bash game_platform/deploy/sync-runtime.sh
.venv/bin/python -m game_platform.runtime_vm sync
install -d -m 700 /var/lib/buildplay-chat-media /run/buildplay-handoff
systemctl daemon-reload
if systemctl is-enabled --quiet buildplay-queue-backup.timer; then
  systemctl start buildplay-queue-shutdown.service
fi
systemctl reload-or-restart game-platform.service
