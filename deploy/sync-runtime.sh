#!/usr/bin/env bash
# Build clean environments outside the serving slots. Only publish complete installs.
set -euo pipefail
# The release workflow uses 077 for credentials and rollback records. This
# subprocess installs only public packages. Operator tools run unprivileged.
umask 022
repo=$(cd "$(dirname "$0")/.." && pwd)
root=$(dirname "$repo")
install -d -m 755 "$root/runtime-envs"
exec 9>"$root/runtime-envs/install.lock"
flock 9
work=$(mktemp -d "$root/runtime-envs/tmp.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
export PIP_DISABLE_PIP_VERSION_CHECK=1

prepare() {
  local group=$1 manifest=$2 path prefix
  # Reuse only a matching, unmodified install. Rebuilding also drops packages
  # no longer reachable from the manifest, including transitive dependencies.
  prefix="$root/runtime-envs/$group-$(sha256sum "$repo/$manifest" | cut -d' ' -f1)"
  for path in "$prefix".*; do
    if [[ -f "$path/installed" ]] &&
       "$path/bin/python" -m pip freeze --all | cmp -s - "$path/installed"; then
      ln -s "$path" "$work/$group"
      return
    fi
  done
  path=$(mktemp -d "$prefix.XXXXXXXX")
  chmod 755 "$path"
  python3 -m venv "$path"
  "$path/bin/python" -m pip install --quiet -r "$repo/$manifest"
  "$path/bin/python" -m pip check
  "$path/bin/python" -m pip freeze --all > "$work/installed"
  mv "$work/installed" "$path/installed"
  ln -s "$path" "$work/$group"
}

prepare core requirements.txt
if [[ -s "$root/builder-codex-user" ]]; then
  prepare agent requirements-agent.txt
  "$work/agent/bin/python" -I -B -c 'from PIL import Image; import pypdfium2'
  mv -Tf "$work/agent" "$root/.agent-venv"
fi

# The original installation is a directory. Keep it until the first successful
# staged deployment has been verified. Subsequent switches are atomic.
if [[ -d "$root/.venv" && ! -L "$root/.venv" ]]; then
  mv -T "$root/.venv" "$root/runtime-envs/legacy"
  mv -T "$work/core" "$root/.venv" || {
    mv -T "$root/runtime-envs/legacy" "$root/.venv"
    exit 1
  }
else
  mv -Tf "$work/core" "$root/.venv"
fi
