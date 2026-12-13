#!/usr/bin/env python3
"""Install the per-report feedback worker and hourly process evaluator."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.parse
import uuid

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parent.parent
UNIT = "buildplay-feedback"
AUDIT = UNIT + "-evaluation"
HOURLY_CALENDAR = "*-*-* *:00:00 UTC"


def timer_unit():
    return (
        "[Unit]\nDescription=Evaluate BuildPlay feedback handling every hour\n\n"
        "[Timer]\nOnCalendar=" + HOURLY_CALENDAR + "\nPersistent=true\nAccuracySec=1s\nUnit=" + AUDIT +
        ".service\n\n[Install]\nWantedBy=timers.target\n"
    )


def unit_path(path):
    return json.dumps(str(path).replace("%", "%%").replace("$", "$$"))


def api_origin(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urllib.parse.urlsplit(value.rstrip("/"))
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or
                parsed.password or parsed.path or parsed.query or parsed.fragment):
            return None
        return parsed.hostname.casefold(), parsed.port if parsed.port is not None else 443
    except ValueError:
        return None


def with_owner_google_user_id(config, previous, *, owner_google_user_id=None,
                              validate_owner_id):
    """Keep an owner pin only within its repository/API origin, or replace it."""
    candidate = owner_google_user_id
    if candidate is None and isinstance(previous, dict):
        origin = api_origin(config.get("api_base"))
        if (previous.get("repository") == config.get("repository") and
                origin is not None and origin == api_origin(previous.get("api_base"))):
            candidate = previous.get("owner_google_user_id")
    owner = validate_owner_id(candidate)
    result = dict(config)
    result.pop("owner_google_user_id", None)
    if owner is not None:
        result["owner_google_user_id"] = owner
    return result


def with_student_user_ids(config, previous, *, student_user_ids=None,
                          validate_student_ids):
    """Preserve private student pins only for the same repository/API origin."""
    candidate = student_user_ids
    if candidate is None and isinstance(previous, dict):
        origin = api_origin(config.get("api_base"))
        if (previous.get("repository") == config.get("repository") and
                origin is not None and origin == api_origin(previous.get("api_base"))):
            candidate = previous.get("student_user_ids")
    students = validate_student_ids(candidate)
    result = dict(config)
    result.pop("student_user_ids", None)
    if students:
        result["student_user_ids"] = students
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thread-id", help="Existing private authorization scope to preserve on migration")
    credentials = parser.add_mutually_exclusive_group(required=True)
    credentials.add_argument("--server-config", type=Path, help="Server JSON containing master_password")
    credentials.add_argument("--password-file", type=Path, help="Private file containing the master password")
    parser.add_argument("--state-dir", type=Path,
                        default=Path.home() / ".local/share/buildplay-bug-reports")
    parser.add_argument("--api-base", default="https://buildplay.fun")
    parser.add_argument("--owner-google-user-id",
                        help="Canonical UUID of the verified Google owner account")
    parser.add_argument("--student-user-ids-file", type=Path,
                        help="Private JSON array of at most 24 verified account UUIDs for the 12 students")
    args = parser.parse_args()
    if args.server_config is not None:
        credential = {"server_config": str(args.server_config.resolve(strict=True))}
    else:
        password_file = args.password_file.resolve(strict=True)
        if password_file.stat().st_mode & 0o077:
            raise ValueError("The existing master-password file must be private (mode 600)")
        credential = {"password_file": str(password_file)}
    state = args.state_dir.resolve()
    state.mkdir(parents=True, mode=0o700, exist_ok=True)
    state.chmod(0o700)
    previous = json.loads((state / "config.json").read_text()) if (state / "config.json").exists() else {}
    scope_id = args.thread_id or previous.get("thread_id") or str(uuid.uuid4())
    uuid.UUID(scope_id)
    config = {"repository": "yoav-zibin/course", "branch": "main", "thread_id": scope_id,
              "api_base": args.api_base, "repository_path": str(REPOSITORY), **credential}
    sys.path.insert(0, str(ROOT))
    from review import BugAPI, save_json, validate_owner_google_user_id, validate_student_user_ids
    config = with_owner_google_user_id(
        config, previous, owner_google_user_id=args.owner_google_user_id,
        validate_owner_id=validate_owner_google_user_id,
    )
    students = None
    if args.student_user_ids_file is not None:
        if args.student_user_ids_file.stat().st_mode & 0o077:
            raise ValueError("The student user-ID file must be private (mode 600)")
        students = json.loads(args.student_user_ids_file.read_text())
        if not isinstance(students, list):
            raise ValueError("The student user-ID file must contain a JSON array")
    config = with_student_user_ids(
        config, previous, student_user_ids=students,
        validate_student_ids=validate_student_user_ids,
    )
    BugAPI(config)
    save_json(state / "config.json", config)
    directory = Path.home() / ".config/systemd/user"
    directory.mkdir(parents=True, exist_ok=True)
    service = directory / (UNIT + ".service")
    audit = directory / (AUDIT + ".service")
    timer = directory / (AUDIT + ".timer")
    resources = "Environment=BUILDPLAY_FEEDBACK_PARENT=%n\nUMask=0077\nNice=10\nMemoryMax=512M\nTasksMax=96\n"
    command = "ExecStart=/usr/bin/python3 " + unit_path(ROOT / "feedback_worker.py") + " --state-dir " + unit_path(state)
    service.write_text(
        "[Unit]\nDescription=Process BuildPlay feedback as it arrives\nAfter=network-online.target\n"
        "[Service]\nType=simple\nRestart=always\nRestartSec=3\n" + resources + command +
        " serve\n[Install]\nWantedBy=default.target\n")
    audit.write_text("[Unit]\nDescription=Evaluate BuildPlay feedback handling\n"
                     "[Service]\nType=oneshot\n" + resources + command + " evaluate\n")
    timer.write_text(timer_unit())
    slice_unit = directory / (UNIT + ".slice")
    slice_unit.write_text("[Unit]\nDescription=Resource limits for BuildPlay feedback agents\n"
                          "[Slice]\nMemoryMax=3G\nMemorySwapMax=0\nCPUQuota=150%\nTasksMax=400\n")
    subprocess.run(["systemd-analyze", "--user", "verify", str(service), str(audit), str(timer),
                    str(slice_unit)], check=True)
    (directory / "buildplay-feedback-approvals.service").write_text(
        "[Unit]\nDescription=Send the daily feedback approvals\n[Service]\nType=oneshot\nUMask=0077\n"
        + command + " approvals\nRestart=on-failure\nRestartSec=60\n")
    (directory / "buildplay-feedback-approvals.timer").write_text(
        "[Unit]\nDescription=Daily owner approval digest\n[Timer]\nOnCalendar=*-*-* 18:00:00 America/New_York\n"
        "AccuracySec=1s\nPersistent=true\n[Install]\nWantedBy=timers.target\n")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    for retired in ("buildplay-bug-reports.timer", "buildplay-mail-backlog.timer", "buildplay-report-receipts.timer"):
        if (directory / retired).exists():
            subprocess.run(["systemctl", "--user", "disable", "--now", retired], check=True)
    subprocess.run(["systemctl", "--user", "enable", UNIT + ".service", AUDIT + ".timer"], check=True)
    subprocess.run(["systemctl", "--user", "restart", UNIT + ".service", AUDIT + ".timer"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", "buildplay-feedback-approvals.timer"], check=True)


if __name__ == "__main__":
    main()
