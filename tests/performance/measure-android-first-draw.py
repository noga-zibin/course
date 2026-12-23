"""Record Android's time to initial display for five cold release launches."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time


def cpu_ticks(adb):
    stats = subprocess.check_output([*adb, "shell", "cat", "/proc/stat"], text=True, timeout=10)
    cpu = stats.splitlines()[0].split()
    if cpu[0] != "cpu":
        raise RuntimeError("Android did not report aggregate CPU ticks")
    # Guest and guest_nice are already included in user and nice.
    ticks = list(map(int, cpu[1:9]))
    return sum(ticks), ticks[3]


def wait_for_idle(adb, required_intervals):
    total, idle = cpu_ticks(adb)
    quiet_intervals = 0
    for _ in range(36):
        time.sleep(5)
        next_total, next_idle = cpu_ticks(adb)
        idle_fraction = (next_idle - idle) / (next_total - total)
        print(f"Android emulator CPU idle: {idle_fraction:.0%}", flush=True)
        quiet_intervals = quiet_intervals + 1 if idle_fraction >= 0.9 else 0
        if quiet_intervals == required_intervals:
            return
        total, idle = next_total, next_idle
    raise RuntimeError("Android emulator CPU did not settle within three minutes")


def stop_app(adb, package):
    subprocess.run([*adb, "shell", "am", "force-stop", package], check=True, timeout=30)
    deadline = time.monotonic() + 10
    # Wait for the old process to exit before asking Android to time the launch.
    while time.monotonic() < deadline:
        process = subprocess.run([*adb, "shell", "pidof", package], capture_output=True, text=True, timeout=5)
        if process.returncode == 1 and not process.stdout and not process.stderr:
            return
        process.check_returncode()
        time.sleep(0.25)
    raise RuntimeError(f"Android process for {package} did not exit after force-stop")


def report_launch_phases(serial, package, count):
    # Read the event buffer once, after all launches. No tracing or extra adb
    # traffic during measurement. Only emit numeric timings for this process.
    tags = ["am_proc_start", "am_proc_bound", "wm_on_create_called",
            "wm_on_resume_called", "wm_activity_launch_time"]
    try:
        events = subprocess.check_output(
            ["adb", "-s", serial, "logcat", "-b", "events", "-d", "-v", "threadtime",
             "-v", "epoch", "-s", *tags], text=True, errors="replace", timeout=15,
        )
    except (subprocess.SubprocessError, OSError):
        print("Android launch diagnostics unavailable")
        return

    launches = []
    for line in events.splitlines():
        event = re.match(r"\s*(\d+\.\d+)\s+(\d+)\s+\d+\s+\w\s+(\w+)\s*:\s*\[(.*)\]", line)
        if not event:
            continue
        timestamp, pid, tag, payload = event.groups()
        fields = payload.split(",")
        if tag == "am_proc_start" and len(fields) >= 4 and fields[3] == package:
            launches.append((float(timestamp), fields[1], {}))
        if not launches:
            continue
        start, app_pid, times = launches[-1]
        if ((tag == "am_proc_bound" and fields[1:3] == [app_pid, package])
                or (tag in ("wm_on_create_called", "wm_on_resume_called") and pid == app_pid)
                or (tag == "wm_activity_launch_time" and len(fields) >= 3
                    and fields[2].startswith(package + "/"))):
            times.setdefault(tag, round((float(timestamp) - start) * 1000))
    if len(launches) != count:
        print(f"Android event buffer has {len(launches)} process starts for {count} launches")
        return
    for index, (_, _, times) in enumerate(launches, 1):
        print(f"Launch {index} milestones after am_proc_start (ms): {times}")


def measure(serial, package):
    adb = ["adb", "-s", serial]
    if subprocess.check_output([*adb, "shell", "getprop", "ro.kernel.qemu"], text=True).strip() != "1":
        raise RuntimeError("Use a disposable emulator for cold-start measurements")
    component = subprocess.check_output(
        [*adb, "shell", "cmd", "package", "resolve-activity", "--brief", package],
        text=True, timeout=30,
    ).strip().splitlines()[-1]
    if not component.startswith(package + "/"):
        raise RuntimeError(f"Could not resolve the installed launch activity: {component}")
    samples = []
    for index in range(5):
        stop_app(adb, package)
        # Keep the 30-second post-boot idle requirement. After each force-stop,
        # the process can disappear while Android is still restoring the launcher.
        # Require a quiet five-second interval before timing the next cold start.
        wait_for_idle(adb, required_intervals=6 if index == 0 else 1)
        result = subprocess.check_output([
            *adb, "shell", "am", "start", "-W", "-n", component,
            "--ez", "buildplayLocalUiTest", "true",
        ], text=True, timeout=45)
        total = re.search(r"^TotalTime: (\d+)$", result, re.MULTILINE)
        if not total or int(total[1]) <= 0 or "LaunchState: COLD" not in result:
            raise RuntimeError(f"Android did not report a cold draw:\n{result}")
        samples.append(int(total[1]))
    return samples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--package", default="fun.buildplay.debug")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    samples = measure(args.serial, args.package)
    args.output.write_text(json.dumps(samples) + "\n")
    print("Android first-draw samples (ms):", samples)
    report_launch_phases(args.serial, args.package, len(samples))
