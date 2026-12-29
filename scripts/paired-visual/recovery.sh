#!/bin/bash
# Use the identical section and numbering for the JS bundle, device driver
# and verifier in a focused run. The default inventory is always complete.
set -euo pipefail
inventory=scripts/paired-visual/cases.json
# Include the preceding screens used to reject stale frames. The focused
# inventory is renumbered, so full-inventory indices cannot be used here.
jq -e '{
  # Keep the timed invite used by the native phone keyboard diagnostic.
  # The first four move controls are reached through Next. Later moves
  # and the speed controls are in the separate Walkthrough controls group.
  "Navigation and games":(."Navigation and games"|with_entries(select(
    .key=="platform-edge-stakes+Invite your friends to play+Match options+5 ✦+3 min" or
    (.key|test("^tutorial(\\+walkthrough-next\\+walkthrough-next){1,4}$"))))),
  Matches:(.Matches|with_entries(select(.key=="platform-saved-payout" or .key=="platform-saved-timer"))),
  "Account and privacy":(."Account and privacy"|with_entries(select(
    .key=="login" or (.key|startswith("signin")) or (.key|startswith("platform-edge-region")) or
    (.key|startswith("platform-edge-edit")) or .key=="avatars" or .key=="avatars-error"))),
  Store:(.Store|with_entries(select(.key=="platform-edge-unavailable" or .key=="shop" or .key=="shop+store-favorite-avatar-bee" or
    .key=="shop+More" or .key=="shop-seasonal+More+Collections" or .key=="shop+More+Milestone rewards"))),
  "Build and analytics":(."Build and analytics"|with_entries(select(.key=="platform-edge-analytics-loading" or .key=="report+Send report"))),
  "Public information":."Public information",
  "Settings and recovery":."Settings and recovery",
  "Recipient profiles":."Recipient profiles",
  "Walkthrough controls":."Walkthrough controls"
} | select((."Navigation and games"|length)==5 and (.Matches|length)==2 and (."Account and privacy"|length)==17 and (.Store|length)==6 and (."Build and analytics"|length)==2 and (."Public information"|length)==6 and (."Settings and recovery"|length)>0 and (."Recipient profiles"|length)==3 and (."Walkthrough controls"|length)==10)' "$inventory" > "$inventory.tmp"
mv "$inventory.tmp" "$inventory"
