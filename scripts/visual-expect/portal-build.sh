#!/usr/bin/env bash
set -euo pipefail

requested=${1:-}
if [[ -n "${DAILY_REVISION:-}" ]]; then
  # Dispatch resolves main again. Never substitute another day's binaries.
  [[ "$requested" =~ ^[0-9]+$ && "$DAILY_REVISION" =~ ^[0-9a-f]{40}$ ]]
  gh api "repos/$GITHUB_REPOSITORY/actions/runs/$requested" |
    jq -e --arg sha "$DAILY_REVISION" '.event == "schedule" and .head_branch == "main" and
      .path == ".github/workflows/portal-apps.yml" and .head_sha == $sha' >/dev/null
fi
if [[ -n "$requested" ]]; then
  [[ "$requested" =~ ^[0-9]+$ ]]
  candidates=$requested
else
  # Fetch the whole candidate window in one page. In chat run 52592387220
  # the first result with both artifacts was six days behind newer builds.
  candidates=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/portal-apps.yml/runs?branch=main&status=success&per_page=100&page=1" |
    jq -r '.workflow_runs | sort_by(.run_number) | reverse[] | .id')
  echo "Newest successful Portal apps candidate: ${candidates%%$'\n'*}" >&2
fi

# A successful archive-only Portal apps run can skip both simulator builds.
# Consider only runs that can supply both platforms to the matched review.
for run in $candidates; do
  artifacts=$(gh api --paginate "repos/$GITHUB_REPOSITORY/actions/runs/$run/artifacts?per_page=100" \
    --jq '.artifacts[] | select(.expired == false and .size_in_bytes > 0) | .name')
  if grep -Fxq BuildPlay-android-apk <<< "$artifacts" &&
     grep -Fxq BuildPlay-ios-simulator <<< "$artifacts"; then
    printf '%s\n' "$run"
    exit 0
  fi
  echo "Portal apps $run lacks a retained Android APK or iOS simulator artifact." >&2
done

echo "No Portal apps run in the selection provides both required visual binaries." >&2
exit 1
