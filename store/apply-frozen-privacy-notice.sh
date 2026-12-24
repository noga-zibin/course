#!/usr/bin/env bash
# Used by the frozen artifact-only workflows after their source check.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
test "$(git rev-parse HEAD)" = ee125daf65e632d4abc1f22855ebe3eb769e1593
notice_revision=b67441929c419c01ae1705270513d9a7f972860a
git fetch --no-tags --depth=1 origin "$notice_revision"
notice_files=(
  static/privacy.html
  locales/en.json
  tools/restore-copy.py
  frontends/portal/src/platform/privacy-policy.json
)
git restore --source="$notice_revision" --worktree -- "${notice_files[@]}"
git diff --check
for file in "${notice_files[@]}"; do
  test "$(git hash-object "$file")" = "$(git rev-parse "$notice_revision:$file")"
done
printf 'Offline privacy notice revision %s\n' "$notice_revision"
