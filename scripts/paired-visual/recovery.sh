#!/bin/bash
# Use the identical section and numbering for the JS bundle, device driver
# and verifier in a focused run. The default inventory is always complete.
set -euo pipefail
inventory=scripts/paired-visual/cases.json
jq -e '{Store:(.Store|with_entries(select(.key=="platform-edge-unavailable" or .key=="shop-seasonal+More+Collections" or .key=="shop+More+Milestone rewards"))), "Settings and recovery":."Settings and recovery",
  "Recipient profiles":{
    "profile-unavailable+New chat+Ada":"Keep the equipped look when activity is unavailable",
    "profile-updated+New chat+Ada":"Show the refreshed look and online status",
    "profile-removed+New chat+Ada":"Remove unequipped items after a refresh"
  }} | select((.Store|length)==3 and (."Settings and recovery"|length)>0)' "$inventory" > "$inventory.tmp"
mv "$inventory.tmp" "$inventory"
