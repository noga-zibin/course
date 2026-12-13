#!/usr/bin/env bash
# Install the monthly DB-IP Country Lite data beside the private configuration.
set -euo pipefail
directory=${1:-/opt/game-platform}
destination="$directory/phone-country.mmdb"
edition=$(date -u +%Y-%m)
if [ -s "$destination" ] && [ "$(date -u -r "$destination" +%Y-%m)" = "$edition" ]; then
  exit 0
fi
download=$(mktemp "$directory/.phone-country.XXXXXXXX.gz")
database=${download%.gz}
trap 'rm -f -- "$download" "$database"' EXIT
curl --fail --silent --show-error --proto '=https' --max-time 40 --max-filesize 20000000 \
  "https://download.db-ip.com/free/dbip-country-lite-$edition.mmdb.gz" --output "$download"
gzip -dc -- "$download" > "$database"
chmod 0644 "$database"
mv -fT -- "$database" "$destination"
