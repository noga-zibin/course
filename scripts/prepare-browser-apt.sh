#!/usr/bin/env bash
# Only for the disposable Ubuntu runners that install Playwright dependencies.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && ${RUNNER_ENVIRONMENT:-} != self-hosted ]]

# The unrelated Microsoft feed returned 403 during apt update in 50853742195.
# Keep Ubuntu's repositories and signature verification intact.
for file in /etc/apt/sources.list.d/microsoft-prod.{list,sources}; do
  if [[ -f "$file" ]] && grep -Fq 'https://packages.microsoft.com/ubuntu/24.04/prod' "$file"; then
    sudo mv -- "$file" "$file.disabled"
  fi
done

# The Azure mirror stalled in 50700710103. Only remove it when the runner
# already provides the official HTTPS fallback.
mirrors=/etc/apt/apt-mirrors.txt
if [[ -f "$mirrors" ]] && grep -q '^https://archive\.ubuntu\.com/ubuntu' "$mirrors"; then
  sudo sed -i -E '\|^https?://azure\.archive\.ubuntu\.com/ubuntu|d' "$mirrors"
fi
