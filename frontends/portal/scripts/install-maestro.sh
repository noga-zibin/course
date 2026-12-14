#!/usr/bin/env bash
set -euo pipefail

install_dir=${1:?Provide the installation directory}
mkdir -p "$install_dir"
archive="$install_dir/maestro.zip"
curl --fail --location --retry 3 --output "$archive" \
  https://github.com/mobile-dev-inc/Maestro/releases/download/cli-2.12.1/maestro.zip
printf '%s  %s\n' '54dbb0716425626604973cbb374c585ca30272375d9ce15177a1152765ddd9d7' "$archive" | shasum -a 256 -c -
unzip -q "$archive" -d "$install_dir"
chmod +x "$install_dir/maestro/bin/maestro"
"$install_dir/maestro/bin/maestro" --version
