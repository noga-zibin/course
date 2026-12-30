"""Capture held checkpoints on the matched simulator host."""

import pathlib
import plistlib
import subprocess
import sys
import time

HELD_STAGES = {
    "iphone": ("05-photo", "06-video-viewer", "08-long"),
    "ipad": ("06-video-viewer",),
    "wide": ("07-audio",),
}


def runner_temp(simulator: str, bundle_id: str) -> pathlib.Path:
    while True:
        result = subprocess.run(
            ["xcrun", "simctl", "get_app_container", simulator, bundle_id, "data"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and result.stdout.strip():
            return pathlib.Path(result.stdout.strip()) / "tmp"
        time.sleep(2)


def capture_if_requested(simulator: str, folder: pathlib.Path, stage: str) -> None:
    prefix = f"chat-host-{stage}"
    ready = folder / f"{prefix}.ready"
    if not ready.is_file():
        return
    # Consume the request before publishing the response. Only XCTest can
    # request a new frame, after saving an obstructed one as a diagnostic.
    ready.unlink()

    # Publish only a complete frame. XCTest keeps the verified UI visible
    # until the PNG arrives or the capture fails.
    pending = folder / f"{prefix}-pending.png"
    # In 51971855086 simctl reported selecting the display only near the
    # original deadline. Keep the single request alive through that delay.
    timeout = 135 if stage == "08-long" else 90
    try:
        subprocess.run(
            ["xcrun", "simctl", "io", simulator, "screenshot", str(pending)],
            check=True,
            timeout=timeout,
        )
        pending.replace(folder / f"{prefix}.png")
    except (OSError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.TimeoutExpired):
            detail = f"timed out after {error.timeout}s"
        elif isinstance(error, subprocess.CalledProcessError):
            detail = f"exit status {error.returncode}"
        elif isinstance(error, OSError):
            detail = f"OS error {error.errno}"
        else:
            detail = str(error)
        failure = folder / f"{prefix}-error.tmp"
        failure.write_text(f"CoreSimulator failed to capture {stage} ({detail})")
        failure.replace(folder / f"{prefix}.error")
    finally:
        pending.unlink(missing_ok=True)


if __name__ == "__main__":
    simulator, runner_info, device = sys.argv[1:]
    stages = HELD_STAGES[device]
    with open(runner_info, "rb") as info:
        bundle_id = plistlib.load(info)["CFBundleIdentifier"]
    folder = runner_temp(simulator, bundle_id)
    # run.sh stops this helper when the journey exits.
    while True:
        for stage in stages:
            capture_if_requested(simulator, folder, stage)
        time.sleep(0.2)
