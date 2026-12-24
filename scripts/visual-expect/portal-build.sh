#!/usr/bin/env bash
set -euo pipefail

requested=${1:-}
if [[ -n "$requested" ]]; then
  [[ "$requested" =~ ^[0-9]+$ ]]
  candidates=$requested
else
  candidates=$(gh run list --workflow portal-apps.yml --branch main --status success \
    --limit 100 --json databaseId --jq '.[].databaseId')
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
