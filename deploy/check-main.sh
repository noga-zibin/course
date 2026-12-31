#!/usr/bin/env bash
# Only a verified change of main can supersede a deployment.
set -euo pipefail
current=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/main" --jq '.object.sha')
if [[ ! $current =~ ^[0-9a-f]{40}$ || ! $GITHUB_SHA =~ ^[0-9a-f]{40}$ ]]; then
  echo "Could not verify the tested revision against main." >&2
  exit 1
fi
if [[ $current == "$GITHUB_SHA" ]]; then
  echo "current=true" >> "$GITHUB_OUTPUT"
else
  echo "Skipping a superseded deployment. Main moved from $GITHUB_SHA to $current."
  echo "current=false" >> "$GITHUB_OUTPUT"
fi
