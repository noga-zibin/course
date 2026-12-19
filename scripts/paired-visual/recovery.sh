#!/bin/bash
# Use the identical section and numbering for the JS bundle, device driver
# and verifier in a focused run. The default inventory is always complete.
set -euo pipefail
inventory=scripts/paired-visual/cases.json
jq -e 'with_entries(select(.key=="Settings and recovery")) | select(length==1)' "$inventory" > "$inventory.tmp"
mv "$inventory.tmp" "$inventory"
