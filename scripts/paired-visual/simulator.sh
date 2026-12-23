# Shared by the app inventory and the interactive chat walkthrough.
source scripts/paired-visual/wide.sh

simulator_step() {
  local label=$1 start=$SECONDS
  shift
  # A background simctl process can exit during a log write on macOS.
  # Only the command's exit status determines whether setup succeeded.
  printf 'Starting %s\n' "$label" || :
  "$@" || return $?
  printf 'Completed %s in %ss\n' "$label" "$((SECONDS-start))" || :
}

prepare_simulator() {
  local suite=$1 profile=$2 model runtime device_ready driver='' app status_bar install_status=0
  # Installer and simulator use separate directories. Check both jobs
  # before starting the flow, including on a cold runner.
  if [[ ( $suite == Visual && ${DIRECT_XCTEST:-false} != true ) ||
        ( $profile == laptop && -z ${SIMULATOR:-} ) ]]; then
    export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_DRIVER_STARTUP_TIMEOUT=360000
    if [[ ! -x "$RUNNER_TEMP/driver/maestro/bin/maestro" ]]; then
      bash frontends/portal/scripts/install-maestro.sh "$RUNNER_TEMP/driver" &
      driver=$!
    fi
  fi
  if [[ $suite == Paired && -n ${SIMULATOR:-} ]]; then
    device=$SIMULATOR
    # The installed app is a copy. Prepare the next signed bundle and host
    # tools while the simulator removes the previous installation and data.
    simulator_step "Remove chat fixture" xcrun simctl uninstall "$device" edu.columbia.gameportal.starter &
    device_ready=$!
  else
    case "$profile" in
      phone|iphone) model=com.apple.CoreSimulator.SimDeviceType.iPhone-16 ;;
      tablet|ipad) model=com.apple.CoreSimulator.SimDeviceType.iPad-Air-11-inch-M3 ;;
      laptop|wide) model=$(wide_tablet_type) ;;
      *) echo "Unknown simulator profile: $profile" >&2; return 1 ;;
    esac
    runtime=$(xcrun simctl list runtimes -j | jq -er '
      [.runtimes[] | select(.isAvailable and (.identifier | contains(".iOS-")))]
      | sort_by(.version | split(".") | map(tonumber)) | last.identifier')
    device=$(xcrun simctl create "$suite" "$model" "$runtime")
    # Sign the fixture and prepare host tools while iOS is booting. Wait for
    # bootstatus explicitly so a failed boot cannot reach install or capture.
    xcrun simctl bootstatus "$device" -b &
    device_ready=$!
    if [[ $suite == Visual && ${DIRECT_XCTEST:-false} == true ]]; then
      # The UI test target is independent of the installed fixture. Use the
      # same destination and derived data when running its compiled tests.
      bash scripts/chat-visual/ios/run.sh "$device" build &
      driver=$!
    fi
    ditto -x -k release/BuildPlay-simulator.zip "$RUNNER_TEMP/visual"
  fi
  app="$RUNNER_TEMP/visual/BuildPlay.app"
  cp bundle/ios.hbc "$app/main.jsbundle"
  codesign --force --sign - --preserve-metadata=identifier,entitlements "$app"
  if [[ $suite == Paired ]]; then
    python3 -m pip install --target "$RUNNER_TEMP/png" 'Pillow>=11,<13'
  fi
  wait "$device_ready"
  # Both require a booted simulator. Neither depends on the other. Never
  # launch the fixture until both commands have completed successfully.
  simulator_step "$suite status bar" xcrun simctl status_bar "$device" override --time 10:15 --batteryLevel 100 &
  status_bar=$!
  simulator_step "$suite install" xcrun simctl install "$device" "$app" || install_status=$?
  wait "$status_bar"
  if (( install_status )); then return "$install_status"; fi
  # A driver failure must still fail chat, but the installed simulator is
  # usable for the independent inventory. Avoid booting a second device.
  if [[ $suite == Visual ]]; then
    echo "simulator=$device" >> "$GITHUB_OUTPUT"
  fi
  if [[ -n $driver ]]; then wait "$driver"; fi
}
