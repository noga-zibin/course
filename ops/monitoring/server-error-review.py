#!/usr/bin/env python3
"""Save private Cloud Logging batches and queue the daily Codex repair."""

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid


INSTRUCTIONS = Path("/opt/game-platform/reference/ops/monitoring/server-error-review.txt")
EVENTS = (
    "game_function_timeout", "game_function_error", "game_function_memory",
    "computer_illegal_move", "unexpected_exception", "http_5xx", "resource_limit",
)


def save_json(path, payload):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(payload, handle)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def cloud_errors(project, start, end):
    events = " OR ".join(json.dumps(event) for event in EVENTS)
    query = (
        f'log_id("game_platform") AND severity>=ERROR AND jsonPayload.event=({events}) '
        f'AND receiveTimestamp >= "{start}" AND receiveTimestamp < "{end}"'
    )
    result = subprocess.run(
        ["gcloud", "logging", "read", query, f"--project={project}", "--freshness=30d",
         "--format=json", "--quiet"],
        capture_output=True, text=True, timeout=90,
    )
    if result.returncode:
        raise RuntimeError("Cloud Logging read failed; check the project's gcloud access")
    try:
        entries = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError("Cloud Logging returned invalid JSON") from None
    if not isinstance(entries, list) or any(
        not isinstance(entry, dict) or not isinstance(entry.get("jsonPayload"), dict)
        or entry["jsonPayload"].get("event") not in EVENTS
        for entry in entries
    ):
        raise RuntimeError("Cloud Logging returned an unexpected response")
    return entries


def timestamp(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def review(state_dir, project, thread_id, repository, *, now, dry_run=False):
    day = now.date().isoformat()
    receipt = state_dir / f"queued-{day}.json"
    if receipt.exists():
        return "A server-error review was already queued today"

    batches = state_dir / "server-errors"
    checkpoints = (path.name.split(".", 1)[0] for path in batches.glob("*.json"))
    # The latest batch is the checkpoint, including empty and reviewed batches.
    start = max(checkpoints, default=timestamp(now - dt.timedelta(days=7)))
    end = timestamp(now - dt.timedelta(minutes=5))
    entries = cloud_errors(project, start, end) if start < end else []
    if start < end and not dry_run:
        batches.mkdir(mode=0o700, exist_ok=True)
        status = "pending" if entries else "reviewed"
        save_json(batches / f"{end}.{status}.json", {
            "received_from": start, "received_before": end, "entries": entries,
        })

    if not entries and not any(batches.glob("*.pending.json")):
        return "No production server errors to review"
    if dry_run:
        return f"Would queue a review; found {len(entries)} new server error entries"

    prompt = (
        INSTRUCTIONS.read_text()
        + f"\nReview date (UTC): {day}\nRepository: {repository}\n"
        + f"Private state directory: {state_dir}\nCloud Logging batches: {batches}\n"
        + f"Google Cloud project: {project}\n"
    )
    result = subprocess.run(
        ["codex", "queue", "--thread", str(thread_id), "--message", prompt, "--resume"],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode or "warn" in (result.stdout + result.stderr).lower():
        raise RuntimeError("Could not confirm Codex queue/resume; no success receipt saved")
    save_json(receipt, {"date": day, "queued_at": now.isoformat()})
    return f"Queued daily server-error review; found {len(entries)} new server error entries"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--project", required=True)
    parser.add_argument("--thread-id", required=True, type=uuid.UUID)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    state_dir = args.state_dir.resolve()
    state_dir.mkdir(mode=0o700, exist_ok=True)
    with (state_dir / "watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(review(state_dir, args.project, args.thread_id, Path.cwd(),
                     now=dt.datetime.now(dt.timezone.utc), dry_run=args.dry_run), flush=True)


if __name__ == "__main__":
    main()
