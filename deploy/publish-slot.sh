#!/usr/bin/env bash
# Publish the CI-tested revision. Keep the active generation if staging fails.
set -Eeuo pipefail
sha=$1
cd /opt/game-platform/game_platform
git diff --quiet HEAD --
previous=$(git rev-parse HEAD)
git merge-base --is-ancestor "$previous" "$sha"
previous_app=$(readlink static/app)
previous_pid=$(systemctl show game-platform -p MainPID --value)
python=/opt/game-platform/.venv/bin/python
rollback() {
  trap - ERR
  git checkout --quiet --detach "$previous"
  ln -sfnT "$previous_app" static/app
  if [ -f deploy/sync-runtime.sh ]; then
    bash deploy/sync-runtime.sh
  elif [ -d /opt/game-platform/runtime-envs/legacy ]; then
    ln -sfnT /opt/game-platform/runtime-envs/legacy /opt/game-platform/.venv
  elif ! git diff --quiet "$previous" "$sha" -- requirements.txt; then
    if [ -f deploy/switch-quickjs.sh ]; then
      bash deploy/switch-quickjs.sh "$python" "$(sed -nE '/^quickjs(-ng)?[<=>]/p' requirements.txt)"
    fi
    "$python" -m pip install --disable-pip-version-check --quiet -r requirements.txt
  fi
  if [ "$(systemctl show game-platform -p MainPID --value)" != "$previous_pid" ]; then
    python3 /usr/local/lib/buildplay/slot-manager.py rollback
  fi
  exit 1
}
trap rollback ERR
git merge --quiet --ff-only "$sha"
test "$(git rev-parse HEAD)" = "$sha"
ln -sfnT "/opt/game-platform/web-builds/$sha/app" static/app
bash deploy/reload-production.sh
python3 deploy/verify_portal_startup.py --retry "$sha"
