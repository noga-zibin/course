#!/usr/bin/env bash
set -euo pipefail
cd /opt/game-platform/game_platform
bash deploy/sync-runtime.sh
install -d /usr/local/lib/buildplay /etc/systemd/system/game-platform.service.d
install -Dm755 deploy/refresh-review-config.py /usr/local/lib/buildplay/refresh-review-config.py
cat > /etc/systemd/system/game-platform.service.d/95-review-config.conf <<'UNIT'
[Service]
ExecStartPost=/opt/game-platform/.venv/bin/python -I /usr/local/lib/buildplay/refresh-review-config.py
ExecReload=/opt/game-platform/.venv/bin/python -I /usr/local/lib/buildplay/refresh-review-config.py
UNIT
install -Dm755 deploy/slot-manager.py /usr/local/lib/buildplay/slot-manager.py
install -Dm644 deploy/buildplay-queue-{backup.service,backup.timer,flush.service,shutdown.service} /etc/systemd/system/
install -m644 ops/{report_resource,backup_queues}.py /usr/local/lib/buildplay/
cat > /etc/systemd/system/game-platform.service.d/90-handoff.conf <<'UNIT'
[Service]
Environment=BUILDPLAY_CHAT_MEDIA_DIR=/var/lib/buildplay-chat-media
StateDirectory=buildplay-chat-media
StateDirectoryMode=0700
RuntimeDirectory=buildplay-handoff
RuntimeDirectoryMode=0700
NotifyAccess=all
ExecStart=
ExecStart=/usr/bin/python3 /usr/local/lib/buildplay/slot-manager.py start
ExecReload=/usr/bin/python3 /usr/local/lib/buildplay/slot-manager.py reload $MAINPID
ExecStopPost=/usr/bin/python3 /usr/local/lib/buildplay/slot-manager.py stopped
Delegate=cpu memory
MemorySwapMax=0
OOMPolicy=continue
TimeoutStartSec=1500
UNIT
install -d -m 700 -o "$(systemctl show game-platform.service -p User --value | sed 's/^$/root/')" /var/lib/buildplay-chat-media
install -d -m 700 /run/buildplay-handoff
systemctl daemon-reload
if systemctl is-enabled --quiet buildplay-queue-backup.timer; then
  systemctl start buildplay-queue-shutdown.service
fi
systemctl reload-or-restart game-platform.service
