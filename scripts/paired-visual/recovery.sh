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
  "Recipient profiles":."Recipient profiles",
  "Walkthrough controls":{
    "tutorial+step=10":"Explain the fifth move",
    "tutorial+step=11":"Play the fifth move",
    "tutorial+step=12":"Explain the sixth move",
    "tutorial+step=13":"Play the sixth move",
    "tutorial+step=14":"Explain the winning move",
    "tutorial+step=15":"Match finished and Begin play",
    "tutorial+step=15+walkthrough-replay":"Replay from the beginning",
    "tutorial+step=3+walkthrough-speed-0.5":"Half speed",
    "tutorial+step=3+walkthrough-speed-2":"Double speed",
    "tutorial+step=3+walkthrough-skip-explanation":"Skip to the next explanation"
  }
} | select((.Store|length)==4 and (."Build and analytics"|length)==1 and (."Settings and recovery"|length)>0 and (."Recipient profiles"|length)==3)' "$inventory" > "$inventory.tmp"
mv "$inventory.tmp" "$inventory"
