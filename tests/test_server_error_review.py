"""Cloud log checkpoints and handoff survive failed queue attempts."""

import datetime as dt
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "server_error_review", ROOT / "ops/monitoring/server-error-review.py",
)
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)


def test_failed_queue_preserves_pending_batch_and_continues_from_saved_window(
    tmp_path, monkeypatch,
):
    instructions = tmp_path / "instructions"
    instructions.write_text("Check only the supplied records.")
    monkeypatch.setattr(review, "INSTRUCTIONS", instructions)
    directory = tmp_path / "server-errors"
    directory.mkdir()
    old_end = "2026-11-28T16:51:15Z"
    (directory / f"{old_end}.reviewed.json").write_text("{}")
    now = dt.datetime(2026, 11, 30, 12, tzinfo=dt.timezone.utc)
    private_message = "synthetic cloud log payload 2f498ab7"
    event = {"jsonPayload": {"event": "game_function_timeout", "message": private_message}}
    results = iter([[event], []])
    windows = []
    queue_codes = iter([1, 0])

    def read(project, start, end):
        windows.append((start, end))
        return next(results)

    def queue(args, **kwargs):
        assert args[:2] == ["codex", "queue"]
        assert private_message not in args[-2]
        return subprocess.CompletedProcess(args, next(queue_codes), stdout="", stderr="")

    monkeypatch.setattr(review, "cloud_errors", read)
    monkeypatch.setattr(review.subprocess, "run", queue)
    with pytest.raises(RuntimeError, match="no success receipt"):
        review.review(tmp_path, "project", "thread", ROOT, now=now)
    (batch,) = directory.glob("*.pending.json")
    assert json.loads(batch.read_text())["entries"] == [event]
    assert batch.stat().st_mode & 0o777 == 0o600
    assert not list(tmp_path.glob("queued-*"))

    retry = now + dt.timedelta(minutes=1)
    assert "Queued" in review.review(tmp_path, "project", "thread", ROOT, now=retry)
    assert windows == [
        (old_end, "2026-11-30T11:55:00Z"),
        ("2026-11-30T11:55:00Z", "2026-11-30T11:56:00Z"),
    ]
    assert batch.exists()
    assert (tmp_path / "queued-2026-11-30.json").exists()
    assert "already queued" in review.review(tmp_path, "project", "thread", ROOT, now=retry)


def test_resource_limits_reach_daily_filter_with_exact_bounded_counts(caplog, monkeypatch):
    from game_platform.observability import JsonFormatter
    from game_platform.resource_events import LimitEvents

    events = LimitEvents()
    for _ in range(30):
        events.record("storage_hard")
    events.record("scratch_files")
    assert len(caplog.records) == 2
    events.flush()
    rows = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    assert all(row["event"] == "resource_limit" and row["severity"] == "ERROR" for row in rows)
    assert sum(r["occurrences"] for r in rows if r["rule"] == "storage_hard") == 30

    def read(args, **kwargs):
        assert '"resource_limit"' in args[3]
        return subprocess.CompletedProcess(args, 0, json.dumps([{"jsonPayload": rows[0]}]))

    monkeypatch.setattr(review.subprocess, "run", read)
    assert review.cloud_errors("project", "start", "end")[0]["jsonPayload"] == rows[0]


def test_resource_limits_sample_one_verified_account_without_double_counting(caplog):
    from game_platform.observability import JsonFormatter
    from game_platform.resource_events import LimitEvents

    events = LimitEvents()
    events.record("active_identity", guest_tag="opaque")
    events.record("active_identity", user_id="first-account")
    events.record("active_identity", user_id="second-account")
    events.flush()

    rows = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    assert [row.get("user_id") for row in rows] == [None, "first-account", None]
    assert sum(row["occurrences"] for row in rows) == 3
