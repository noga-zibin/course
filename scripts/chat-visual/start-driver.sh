#!/usr/bin/env bash
# A cold simulator can time out while XCTest installs, before Maestro
# creates a session. Never retry a running flow, assertion or screenshot.
set -euo pipefail
startup_log="$RUNNER_TEMP/maestro-startup.log"
if "$@" 2>&1 | tee "$startup_log"; then
  exit 0
else
  status=$?
fi
if grep -Fq 'LocalXCTestInstaller$IOSDriverTimeoutException' "$startup_log" &&
    grep -Fq 'MaestroSessionManager.newSession(' "$startup_log" &&
    ! grep -Eq 'Running on|==> Flow|FAILED|Take screenshot' "$startup_log" &&
    [[ -z $(find "$GITHUB_WORKSPACE/shots" -name maestro.log -o -name takeScreenshot) ]]; then
  echo "::warning::XCTest failed to start before the first command. Starting the driver once more."
  exec "$@"
fi
exit "$status"
