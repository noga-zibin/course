#!/bin/bash
# Use the identical section and numbering for the JS bundle, device driver
# and verifier in a focused run. The default inventory is always complete.
set -euo pipefail
inventory=scripts/paired-visual/cases.json
# Include the preceding screens used to reject stale frames. The focused
# inventory is renumbered, so full-inventory indices cannot be used here.
jq -e '{
  Store:(.Store|with_entries(select(.key=="platform-edge-unavailable" or
    .key=="shop+More" or .key=="shop-seasonal+More+Collections" or .key=="shop+More+Milestone rewards"))),
  "Build and analytics":(."Build and analytics"|with_entries(select(.key=="platform-edge-analytics-loading"))),
  "Settings and recovery":."Settings and recovery",
  "Recipient profiles":{
    "profile-unavailable+New chat+Ada":"Keep the equipped look when activity is unavailable",
    "profile-updated+New chat+Ada":"Show the refreshed look and online status",
    "profile-removed+New chat+Ada":"Remove unequipped items after a refresh"
  }} | select((.Store|length)==4 and (."Build and analytics"|length)==1 and (."Settings and recovery"|length)>0)' "$inventory" > "$inventory.tmp"
mv "$inventory.tmp" "$inventory"
