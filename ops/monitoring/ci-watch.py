#!/usr/bin/env python3
"""Check BuildPlay's main-branch CI and queue repairs in an existing Codex thread."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import uuid


REPOSITORY = "yoav-zibin/course"
WORKFLOWS = {"ci.yml": "CI/CD", "scaling.yml": "Firestore query storage"}
ROOT = Path(__file__).resolve().parents[2]
UNIT = "buildplay-ci-watch"
FAILED = {"failure", "timed_out", "startup_failure"}


def github(path):
    result = subprocess.run(
        ["/usr/bin/gh", "api", f"repos/{REPOSITORY}/{path}"],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode:
        raise RuntimeError("GitHub CI lookup failed; check the GitHub CLI connection")
    return json.loads(result.stdout)


def check(state_dir, thread_id, *, dry_run):
    head = github("git/ref/heads/main")["object"]["sha"]
    failures = []
    for workflow, title in WORKFLOWS.items():
        runs = github(f"actions/workflows/{workflow}/runs?branch=main&event=push"
                      f"&head_sha={head}&per_page=1")["workflow_runs"]
        if not runs:
            print(f"{title} for {head[:8]} has no run yet", flush=True)
            continue
        run = runs[0]
        if run["head_sha"] != head:
            raise RuntimeError("GitHub returned a CI run for a different revision")
        if run["status"] == "completed":
            print(f"{title} for {head[:8]}: {run['conclusion']}", flush=True)
            if run["conclusion"] in FAILED:
                receipt = state_dir / f"queued-{run['id']}-{run['run_attempt']}"
                if not receipt.exists():
                    failures.append((workflow, run, receipt))
        else:
            print(f"{title} for {head[:8]}: {run['status']}", flush=True)

    if not failures:
        return
    if dry_run:
        print(f"Would queue a repair for {len(failures)} failed workflow(s)")
        return

    urls = "\n".join(f"- {workflow}: https://github.com/{REPOSITORY}/actions/runs/{run['id']}"
                     for workflow, run, _ in failures)
    prompt = f"Fix CI on main for {REPOSITORY}.\n\nFailed runs:\n{urls}"
    result = subprocess.run(
        ["/usr/bin/codex", "queue", "--thread", str(thread_id), "--message", prompt, "--resume"],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode or "warn" in (result.stdout + result.stderr).lower():
        raise RuntimeError("Could not confirm that Codex queued and resumed the CI repair")
    for _, _, receipt in failures:
        receipt.touch(mode=0o600)
    print(f"Queued a repair for {len(failures)} failed workflow(s)")


def unit_arg(value):
    return json.dumps(str(value).replace("%", "%%").replace("$", "$$"), ensure_ascii=False)


def install(state_dir, thread_id):
    directory = Path.home() / ".config/systemd/user"
    directory.mkdir(parents=True, exist_ok=True)
    service = directory / f"{UNIT}.service"
    timer = directory / f"{UNIT}.timer"
    command = " ".join(map(unit_arg, (Path(__file__).resolve(), thread_id, state_dir)))
    service.write_text(
        "[Unit]\nDescription=Check main CI and queue a BuildPlay repair\n"
        "Wants=network-online.target codex-remote-control.service\n"
        "After=network-online.target codex-remote-control.service\n\n"
        f"[Service]\nType=oneshot\nWorkingDirectory={str(ROOT).replace('%', '%%')}\n"
        f"ExecStart=/usr/bin/python3 {command}\nTimeoutStartSec=180\nUMask=0077\n"
    )
    timer.write_text(
        "[Unit]\nDescription=Check BuildPlay main CI every hour\n\n"
        "[Timer]\nOnCalendar=*-*-* *:10:00 UTC\nPersistent=true\n"
        f"Unit={service.name}\n\n[Install]\nWantedBy=timers.target\n"
    )
    subprocess.run(["systemd-analyze", "--user", "verify", str(service), str(timer)], check=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", timer.name], check=True)
    subprocess.run(["systemctl", "--user", "restart", timer.name], check=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("thread_id", type=uuid.UUID)
    parser.add_argument("state_dir", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    state_dir = args.state_dir.resolve()
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state_dir / "watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.install:
            install(state_dir, args.thread_id)
        else:
            check(state_dir, args.thread_id, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
