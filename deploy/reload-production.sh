#!/usr/bin/env bash
set -euo pipefail
cd /opt/game-platform/game_platform
bash deploy/sync-runtime.sh
install -d /usr/local/lib/buildplay /etc/systemd/system/game-platform.service.d
install -Dm755 deploy/slot-manager.py /usr/local/lib/buildplay/slot-manager.py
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
TimeoutStartSec=300
UNIT
install -d -m 700 -o "$(systemctl show game-platform.service -p User --value | sed 's/^$/root/')" /var/lib/buildplay-chat-media
install -d -m 700 /run/buildplay-handoff
systemctl daemon-reload
systemctl reload-or-restart game-platform.service
