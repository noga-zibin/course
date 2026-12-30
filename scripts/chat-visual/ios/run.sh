#!/usr/bin/env bash
# Run against the same freshly installed simulator fixture as the Maestro flow.
set -euo pipefail
sim=$1
case "$DEVICE" in iphone|ipad|wide) ;; *) exit 2 ;; esac
work="$RUNNER_TEMP/chat-test"
shots="$GITHUB_WORKSPACE/shots"
products="$work/build/Build/Products"
destination="platform=iOS Simulator,id=$sim"
plans=("$products"/*.xctestrun)
driver_ready() {
  [[ ${#plans[@]} == 1 && -s "${plans[0]}" &&
     -x "$products/Release-iphonesimulator/ChatTests-Runner.app/ChatTests-Runner" ]]
}
runner=(xcodebuild -project "$work/ChatJourney.xcodeproj" -scheme ChatJourney -configuration Release
  -destination "$destination" -derivedDataPath "$work/build"
  -parallel-testing-enabled NO)
if [[ ${2:-} == build ]]; then
  if driver_ready; then
    echo "Reusing compiled chat driver for $DEVICE"
    exit 0
  fi
  # Use the published macOS bundle, including its adjacent setting presets.
  # Homebrew can fail its sandbox check while CoreSimulator is migrating.
  tools=${CHAT_TOOLS:-"$RUNNER_TEMP/chat-tools"}
  mkdir -p "$work" "$tools"
  (
    cd "$tools"
    if [[ ! -f xcodegen.zip ]]; then
      # A DNS outage during cold boot exhausted three quick retries in
      # 51232650831. Bound the download separately from the walkthrough.
      download=(--retry 3)
      if [[ ${MATCHED_SIZES:-false} != true ]]; then
        download=(--retry 6 --retry-delay 20 --retry-max-time 240 --connect-timeout 15)
      fi
      curl -fsSL "${download[@]}" --max-time 90 -o xcodegen.zip.part \
        https://github.com/yonaskolb/XcodeGen/releases/download/2.49.1/xcodegen.zip
      mv xcodegen.zip.part xcodegen.zip
    fi
    echo '85a9fc411a8d0c1679093b9cd56f6cc4d6b360758eb8a0819cc730e10730f63b  xcodegen.zip' | shasum -a 256 -c -
    ditto -x -k xcodegen.zip "$work"
  )
  cp scripts/chat-visual/ios/{ChatTests.swift,project.yml} "$work/"
  printf '\nprivate let profile = "%s"\n' "$DEVICE" >> "$work/ChatTests.swift"
  standalone=true
  if [[ ${MATCHED_SIZES:-false} == true ]]; then standalone=false; fi
  echo "private let standalone = $standalone" >> "$work/ChatTests.swift"
  (cd "$work" && ./xcodegen/bin/xcodegen generate)
  "${runner[@]}" build-for-testing
  exit 0
fi
# Xcode's generated test plan locates the runner relative to the products
# directory. Always use this path, including on the first (uncached) run.
if ! driver_ready; then
  echo "No complete chat test runner in $products" >&2
  exit 1
fi
if [[ ${2:-} == invite ]]; then
  result="$work/invite.xcresult"
  diagnostics="$shots/diagnostics"
  status=0
  xcodebuild test-without-building -xctestrun "${plans[0]}" -destination "$destination" \
    -parallel-testing-enabled NO -only-testing:ChatTests/ChatTests/testInviteKeyboard \
    -resultBundlePath "$result" 2>&1 | tee "$diagnostics/invite-xctest.log" || status=$?
  xcrun xcresulttool export attachments --path "$result" --output-path "$work/invite-proofs"
  python3 - "$work/invite-proofs" "$diagnostics" "$status" <<'PY'
import json
from pathlib import Path
import shutil
import sys

proofs, diagnostics = map(Path, sys.argv[1:3])
tests = json.loads((proofs/'manifest.json').read_text())
expected = {'invite-keyboard-edited', 'invite-keyboard-submit'}
diagnostic_stages = expected | {
    'invite-keyboard-bank-edit-failure', 'invite-keyboard-ready-edit-failure',
    'invite-keyboard-submit-failure',
}
saved = set()
for test in tests:
    for item in test['attachments']:
        name = item.get('suggestedHumanReadableName', '')
        for stage in diagnostic_stages:
            if name.startswith(stage+'_') or name == stage+'.png':
                shutil.copyfile(proofs/item['exportedFileName'], diagnostics/(stage+'.png'))
                saved.add(stage)
if sys.argv[3] == '0' and not expected <= saved:
    sys.exit('Missing invite interaction captures: '+str(sorted(expected - saved)))
PY
  exit "$status"
fi
result="$work/conversation.xcresult"
# Start the freshly installed fixture once before attaching the test runner.
# On cold iPads XCTest can time out launching it before the first assertion.
if ! xcrun simctl launch "$sim" edu.columbia.gameportal.starter; then
  echo "Simulator failed to launch the chat fixture before XCTest" > "$shots/xctest-errors.log"
  xcrun simctl io "$sim" screenshot "$shots/failure.png" || true
  exit 1
fi
if [[ ( $DEVICE == iphone || $DEVICE == ipad ) && ${MATCHED_SIZES:-false} == true ]]; then
  # Hold the verified screen in the same live session for each host capture.
  runner_info="$products/Release-iphonesimulator/ChatTests-Runner.app/Info.plist"
  python3 scripts/chat-visual/ios/capture-checkpoints.py "$sim" "$runner_info" "$DEVICE" &
  capture_pid=$!
  trap 'kill "$capture_pid" 2>/dev/null || true' EXIT
fi
status=0
xcodebuild test-without-building -xctestrun "${plans[0]}" -destination "$destination" \
  -parallel-testing-enabled NO -skip-testing:ChatTests/ChatTests/testInviteKeyboard \
  -resultBundlePath "$result" 2>&1 | tee "$work/xctest.log" || status=$?
if (( status != 0 )); then
  # The job log stays unavailable while the paired inventory runs. Ship
  # just the test errors with the frames, even if attachment export fails.
  grep -E 'ChatTests\.swift:[0-9]+(:[0-9]+)?: error:|error: -\[ChatTests\.ChatTests testConversation\]|Screenshot interrupted at |Screenshot request failed for ' \
    "$work/xctest.log" > "$shots/xctest-errors.log" || true
  if grep -q 'Composer keyboard did not open' "$shots/xctest-errors.log"; then
    grep '^CHAT_COMPOSER_FOCUS ' "$work/xctest.log" >> "$shots/xctest-errors.log" || true
    if data=$(xcrun simctl get_app_container "$sim" edu.columbia.gameportal.starter data); then
      for event in touch release cancel focus blur; do
        if [[ -f "$data/Library/Caches/chat-composer-$event" ]]; then
          echo "Composer $event callback recorded."
        else
          echo "No composer $event callback receipt found."
        fi
      done | tee -a "$shots/xctest-errors.log"
    fi
  fi
  if grep -q 'iPhone photo viewer stayed open after Close' "$shots/xctest-errors.log"; then
    grep '^CHAT_PHOTO_CLOSE ' "$work/xctest.log" >> "$shots/xctest-errors.log" || true
    if data=$(xcrun simctl get_app_container "$sim" edu.columbia.gameportal.starter data); then
      if [[ -f "$data/Library/Caches/chat-photo-close-handled" ]]; then
        echo 'The photo dismissal callback ran, but the modal was still present.'
      else
        echo 'No photo dismissal callback receipt was found.'
      fi | tee -a "$shots/xctest-errors.log"
    fi
  fi
  # The fixture copies the WAV only inside the native file button handler.
  # Distinguish an unhandled touch from a failed handoff without changing
  # the app or retrying the press. Log no paths or file contents.
  if grep -q 'Quick Look did not cover' "$shots/xctest-errors.log"; then
    if data=$(xcrun simctl get_app_container "$sim" edu.columbia.gameportal.starter data); then
      if compgen -G "$data/Library/Caches/chat-attachments/*/tone.wav" >/dev/null; then
        echo 'Audio downloaded, but the viewer did not cover chat.'
      else
        echo 'The audio download never completed after the press.'
      fi | tee -a "$shots/xctest-errors.log"
    fi
  fi
fi
if [[ $DEVICE == wide ]]; then
  grep -E 'CHAT_LANDSCAPE_LEFT sendX=[0-9]+' "$work/xctest.log" > "$shots/xctest-layout.log" || true
fi
# Keep every completed checkpoint for diagnosis even on failure. Never
# substitute an automatic failure screenshot for a missing named capture.
xcrun xcresulttool export attachments --path "$result" --output-path "$work/proofs"
python3 - "$work/proofs" "$shots" "$sim" "$status" <<'PY'
import json, os, pathlib, re, shutil, subprocess, sys
folder, shots = map(pathlib.Path, sys.argv[1:3])
sim, status = sys.argv[3:]
flow = pathlib.Path('scripts/chat-visual/flow.yaml').read_text()
expected = set(re.findall(r'^\s*- takeScreenshot: (\S+)$', flow, re.M))
saved = set()
audio_ready = 0
for test in json.loads((folder/'manifest.json').read_text()):
    for item in test['attachments']:
        name = item.get('suggestedHumanReadableName', '')
        if name.startswith('chat-proof-tablet-audio-ready_'):
            audio_ready += 1
            continue
        if name.startswith('chat-frame-failure_'):
            shutil.copyfile(folder/item['exportedFileName'], shots/'failure.png')
            continue
        banner = re.fullmatch(r'chat-banner-([a-z0-9-]+-[1-3])(?:_.*|\.png)?', name)
        if banner:
            (shots/'diagnostics').mkdir(exist_ok=True)
            shutil.copyfile(folder/item['exportedFileName'], shots/'diagnostics'/f'banner-{banner[1]}.png')
            continue
        if not name.startswith('chat-frame-'):
            continue
        matches = [stage for stage in expected
                   if re.fullmatch(r'chat-frame-'+re.escape(stage)+r'(?:_.*|\.png)?', name)]
        if len(matches) != 1 or matches[0] in saved:
            sys.exit('Unknown or duplicate screenshot: '+name)
        stage = matches[0]
        shutil.copyfile(folder/item['exportedFileName'], shots/(stage+'.png'))
        saved.add(stage)
if status == '0' and os.environ['DEVICE'] == 'ipad' and os.environ.get('MATCHED_SIZES') == 'true':
    stage = '07-audio-viewer'
    if audio_ready != 1 or expected - saved != {stage}:
        sys.exit('Expected one final Quick Look receipt and every earlier checkpoint')
    # Capture the still-open player through CoreSimulator. Use the same
    # required filename, size validation and approved pixel comparison.
    pending = folder/(stage+'.png')
    # In 51645086152 display selection alone took more than 20 seconds.
    # Give the single capture time to finish on a busy hosted Mac.
    timeout = 90
    try:
        subprocess.run(['xcrun', 'simctl', 'io', sim, 'screenshot', str(pending)], check=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        message = f"CoreSimulator timed out after {timeout}s capturing {stage}\n"
        (shots/'xctest-errors.log').write_text(message)
        sys.exit(message.strip())
    shutil.move(pending, shots/pending.name)
    saved.add(stage)
if saved != expected:
    print((folder/'manifest.json').read_text()[:1300])
    sys.exit('Missing checkpoints: '+str(sorted(expected-saved)))
PY
exit "$status"
