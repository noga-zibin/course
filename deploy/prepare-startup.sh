#!/usr/bin/env bash
# Run the tested revision's read-only warmup without changing the serving checkout.
set -euo pipefail
revision=$1
cd /opt/game-platform/game_platform
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/game_platform"
git archive "$revision" | tar -x -C "$work/game_platform"
python=/opt/game-platform/.venv/bin/python
if ! cmp -s requirements.txt "$work/game_platform/requirements.txt"; then
  "$python" -m venv "$work/venv"
  python="$work/venv/bin/python"
  "$python" -m pip install --quiet -r "$work/game_platform/requirements.txt"
fi
cd "$work"
if ! python3 game_platform/deploy/slot-manager.py prepare nice -n 10 "$python" -m game_platform.deployment_cache \
    /opt/game-platform/config.json "$revision"; then
  "$python" -I game_platform/ops/report_resource.py api_cache_preparation_failed
  exit 1
fi
if systemctl is-active --quiet caddy && [ -f /etc/caddy/Caddyfile ]; then
  python3 game_platform/deploy/enable-cutover-retries.py
fi
