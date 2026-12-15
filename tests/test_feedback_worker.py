"""Recovery tests for the boundary between Codex, report writes and email delivery."""
import importlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def worker(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "ops/bug-reports"))
    mod = importlib.import_module("feedback_worker")
    monkeypatch.setattr(mod.review, "with_review_policy", lambda *args: {"_review_policy": {"preauthorized": True}})
    mod.queue.initialize(tmp_path)
    return mod


def test_restart_after_report_write_finishes_outbox_without_another_agent(worker, tmp_path, monkeypatch):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "submission")
        worker.queue.enqueue(db, identifier, "one", "submission")
        job = db.execute("SELECT * FROM jobs").fetchone()
        result = {"state": "closed", "email": "We reviewed your example.", "next_steps": ""}
        prepared = {"result": result, "user": "account", "address": "player@example.org"}
        db.execute("UPDATE jobs SET prepared=?", (json.dumps(prepared),))
        job = db.execute("SELECT * FROM jobs").fetchone()
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
    api = Mock()
    api.get.return_value = {"id": identifier, "feedback_run": job["run"]}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    monkeypatch.setattr(worker.review, "complete_authorization", lambda *_: None)
    worker.process(tmp_path, {}, job)
    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        job = db.execute("SELECT * FROM jobs").fetchone()
        assert job["finished"] and job["delivery"] is None
        assert [r[0] for r in db.execute("SELECT kind FROM activity ORDER BY id")] == [
            "queued", "review started", "review completed"]


def test_manual_report_starts_without_a_public_placeholder(worker, tmp_path, monkeypatch):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "submission")
        job = db.execute("SELECT * FROM jobs").fetchone()
    row = {"id": identifier, "reporter_user_id": "player", "updated_at": "v1", "status": "open"}
    api = Mock()
    api.get.return_value = row
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    class ReviewStarted(Exception):
        pass

    investigate = Mock(side_effect=ReviewStarted)
    monkeypatch.setattr(worker, "investigate", investigate)
    with pytest.raises(ReviewStarted):
        worker.process(tmp_path, {}, job)
    investigate.assert_called_once()
    api.request.assert_called_once_with("/admin/bug-reports/" + identifier + "/investigation",
                                        method="POST", body={"version": "v1"})


@pytest.mark.parametrize(("automatic", "reporter", "contactable"), [
    (True, "player", False), (True, None, False), (False, None, False), (False, "player", True),
])
def test_resumed_result_only_posts_reply_text_for_contactable_reports(
        worker, tmp_path, monkeypatch, automatic, reporter, contactable):
    identifier = "a" * 32
    result = {"state": "pending_verification", "email": "Awaiting rollout.", "analysis_summary": "Release details.",
              "investigation": "Deployment checked.", "next_steps": "Replay after deployment.",
              "changes_summary": "Fixed the interaction.", "commit": "b" * 40, "score": 5, "rationale": "Observed failure."}
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "submission")
        db.execute("UPDATE jobs SET prepared=?", (json.dumps({"result": result, "expected": "v1", "status": "open"}),))
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.get.return_value = {"id": identifier, "automatic": automatic, "reporter_user_id": reporter,
                            "updated_at": "v1", "status": "open"}
    api.request.return_value = {"id": identifier, "updated_at": "v2", "feedback_run": job["run"]}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    worker.process(tmp_path, {}, job)

    saved = api.request.call_args.kwargs["body"]
    assert saved["feedback"]["message"] == (result["email"] if contactable else "")
    assert saved["feedback"]["analysis_summary"] == (result["analysis_summary"] if contactable else "")
    assert result["investigation"] in saved["resolution"]
    assert result["next_steps"] in saved["resolution"]


@pytest.mark.parametrize("already_queued", [False, True])
def test_stale_reply_uses_the_current_arrival_version(worker, tmp_path, monkeypatch, already_queued):
    identifier = "a" * 32
    old, new = "2026-07-07T19:00:00+00:00", "2026-07-07T19:01:00+00:00"
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "reply", {"version": old})
        db.execute("UPDATE jobs SET prepared=?", (json.dumps({"result": {"state": "pending_user"}, "expected": old}),))
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    current = {"id": identifier, "updated_at": new, "status": "open", "changed_by": "reporter"}
    api.get.return_value = current
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    if already_queued:
        worker.schedule_report(tmp_path, {}, current)
    worker.process(tmp_path, {}, job)
    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        pending = db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchall()
        assert len(pending) == 1
        assert pending[0]["event"] == f"version:{identifier}:{new}"
        assert json.loads(pending[0]["input"]) == {"version": new}
        assert [row["kind"] for row in db.execute(
            "SELECT kind FROM activity WHERE job=? ORDER BY id", (job["seq"],)
        )] == ["queued", "review started", "review superseded"]


def test_no_verified_closure_without_commit_or_email(worker):
    result = dict(state="verified", next_steps="", investigation="Inspected deployment.", score=4,
                  rationale="Affects players", changes_summary="Changed the view", message="", commit="")
    with pytest.raises(ValueError, match="message"):
        worker.checked_result(result, "player@example.org")
    with pytest.raises(ValueError, match="commit"):
        worker.checked_result(result, None)


def test_manual_verification_followup_can_record_private_progress(worker):
    result = dict(state="pending_verification", investigation="Deployment is running.",
                  next_steps="Check the live revision after deployment.", changes_summary="",
                  rationale="The fix is published.", score=4, message="", commit="a" * 40)

    assert worker.checked_result(result, True, current_state="pending_verification") == result
    with pytest.raises(ValueError, match="message"):
        worker.checked_result(result, True, current_state="pending")
    with pytest.raises(ValueError, match="message"):
        worker.checked_result({**result, "state": "pending_user"}, True, current_state="pending_verification")


def test_retry_records_only_safe_validation_details(worker, tmp_path, capsys):
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, "a" * 32, "one", "followup")
        job = db.execute("SELECT * FROM jobs").fetchone()

    with pytest.raises(worker.ReviewResultError) as failure:
        worker.checked_result({"state": "private report text"}, True)
    worker.failed(tmp_path, job, "review", failure.value)
    worker.failed(tmp_path, job, "review", ValueError("private report text"))

    with worker.queue.database(tmp_path) as db:
        events = [row["kind"] for row in db.execute("SELECT kind FROM activity ORDER BY id")]
    assert events == ["queued", "review: ReviewResultError: Unknown outcome", "review: ValueError"]
    log = capsys.readouterr().out
    assert "ReviewResultError: Unknown outcome" in log
    assert "private report text" not in log


def test_substantial_changes_require_owner_approval(worker):
    result = {"scope": "substantial", "state": "verified", "commit": "a" * 40, "changes_summary": "Changed behavior"}
    policy = {"authorization_required": True, "explicitly_authorized": False,
              "authorization_pending": False, "authorization_declined": False}
    with pytest.raises(ValueError, match="owner decision"):
        worker.verify_authority(result, policy)
    worker.verify_authority({**result, "state": "pending_owner", "changes_summary": "", "commit": ""}, policy)
    worker.verify_authority({**result, "scope": "routine"}, policy)


def test_confirmation_finishes_reply_without_reclosing_report(worker, tmp_path, monkeypatch):
    result = dict(state="acknowledged", scope="no_change", message="", changes_summary="", next_steps="",
                  investigation="The reporter confirmed receipt.", rationale="Delivery confirmation only.",
                  commit="", score=0)
    with pytest.raises(ValueError, match="handled report"):
        worker.checked_result(result, "player@example.org")
    worker.checked_result(result, "player@example.org", handled_reply=True)
    identifier = "a" * 32
    api = Mock()
    api.get.return_value = {"id": identifier, "updated_at": "v1", "status": "handled"}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "confirmation", "reply")
        db.execute("UPDATE jobs SET prepared=?", (json.dumps({"result": result, "expected": "v1"}),))
        job = db.execute("SELECT * FROM jobs").fetchone()
    worker.process(tmp_path, {}, job)
    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        finished = db.execute("SELECT finished,delivery FROM jobs").fetchone()
        assert finished["finished"] and finished["delivery"] is None


def test_pending_followups_back_off_after_legacy_job(worker, tmp_path, monkeypatch):
    identifier = "d" * 32
    api = Mock()
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "legacy", "followup", {"version": "one"})
        job = db.execute("SELECT * FROM jobs").fetchone()
    monkeypatch.setattr(worker.queue.time, "time", lambda: 1000)
    for expected_delay in (600, 1200):
        with worker.queue.database(tmp_path) as db:
            saved = {"result": {"state": "pending"}, "address": None}
            db.execute("UPDATE jobs SET prepared=? WHERE seq=?", (json.dumps(saved), job["seq"]))
            job = db.execute("SELECT * FROM jobs WHERE seq=?", (job["seq"],)).fetchone()
        api.get.return_value = {"id": identifier, "updated_at": "one", "feedback_run": job["run"]}
        worker.process(tmp_path, {}, job)
        with worker.queue.database(tmp_path) as db:
            job = db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchone()
            assert json.loads(job["input"])["pending_delay"] == expected_delay
            assert job["due"] == 1000 + expected_delay


@pytest.mark.parametrize(("scheduled_version", "scheduled_commit", "keep_schedule"), [
    ("old", "b" * 40, True),
    ("stale", "b" * 40, False),
    ("old", "c" * 40, False),
])
def test_audit_preserves_verification_backoff_for_the_same_fix(
        worker, tmp_path, monkeypatch, scheduled_version, scheduled_commit, keep_schedule):
    identifier, commit = "a" * 32, "b" * 40
    monkeypatch.setattr(worker.time, "time", lambda: 1000)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "scheduled", "followup", {
            "version": scheduled_version, "verification_commit": scheduled_commit, "verification_delay": 38400,
        }, delay=36000, priority=10)
        worker.queue.enqueue(db, identifier, "audit", "audit")
        saved = {"result": {"state": "pending_verification", "commit": commit}, "expected": "old"}
        db.execute("UPDATE jobs SET prepared=? WHERE event='audit'", (json.dumps(saved),))
        job = db.execute("SELECT * FROM jobs WHERE event='audit'").fetchone()
    api = Mock()
    api.get.return_value = {"id": identifier, "updated_at": "new", "feedback_run": job["run"]}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    worker.process(tmp_path, {}, job)

    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        replacement = db.execute("SELECT * FROM jobs WHERE event=?", ("follow:" + job["run"],)).fetchone()
    assert json.loads(replacement["input"]) == {
        "version": "new", "verification_commit": commit, "verification_delay": 38400 if keep_schedule else 600,
    }
    assert replacement["due"] == (37000 if keep_schedule else 1600)
    assert replacement["priority"] == (10 if keep_schedule else 5)


def test_daily_routing_uses_new_york_time_and_leaves_trusted_reports_ready(worker, tmp_path, monkeypatch):
    from datetime import datetime
    stamp = datetime.fromisoformat("2026-07-07T20:00:00+00:00").timestamp()
    monkeypatch.setattr(worker.time, "time", lambda: stamp)
    monkeypatch.setattr(worker.review, "with_review_policy", lambda _, row: {"_review_policy": {"preauthorized": row["trust"]}})
    for trusted in (True, False):
        worker.schedule_report(tmp_path, {}, {"id": str(trusted), "trust": trusted, "status": "open",
            "updated_at": "2026-07-07T20:00:00+00:00"})
    with worker.queue.database(tmp_path) as db:
        due = {row["report"]: row["due"] for row in db.execute("SELECT report,due FROM jobs")}
    assert due["True"] == stamp
    assert due["False"] == datetime.fromisoformat("2026-07-08T19:00:00+00:00").timestamp()

    # A follow-up queued under an earlier schedule can reach dispatch before its daily slot.
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, "False", "early-followup", "followup")
        job = db.execute("SELECT * FROM jobs WHERE event='early-followup'").fetchone()
    api = Mock()
    api.get.return_value = {"trust": False}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    worker.process(tmp_path, {}, job)
    with worker.queue.database(tmp_path) as db:
        assert db.execute("SELECT due FROM jobs WHERE seq=?", (job["seq"],)).fetchone()[0] == due["False"]
        events = db.execute("SELECT kind FROM activity WHERE job=? ORDER BY id", (job["seq"],))
        assert [row["kind"] for row in events] == ["queued", "deferred to daily review"]


@pytest.mark.parametrize("via_arrivals", [False, True])
def test_report_deletion_retires_only_its_queued_work(worker, tmp_path, monkeypatch, via_arrivals):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "active", "submission")
        worker.queue.enqueue(db, identifier, "later", "followup", delay=86400)
        worker.queue.enqueue(db, "b" * 32, "other", "submission")
        job = db.execute("SELECT * FROM jobs WHERE event='active'").fetchone()
    api = worker.review.BugAPI({"api_base": "https://buildplay.fun", "password_file": "/unused"})
    detail = {"id": identifier, "status": "deleted"}
    monkeypatch.setattr(api, "request", Mock(return_value=detail))
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    investigate = Mock()
    monkeypatch.setattr(worker, "investigate", investigate)
    if via_arrivals:
        class EndOfFeed(Exception):
            pass

        api.request.side_effect = [{"ids": [identifier], "reconcile": False, "cursor": "next"}, detail, EndOfFeed]
        monkeypatch.setattr(worker, "reconcile", Mock())
        with pytest.raises(EndOfFeed):
            worker.arrivals(tmp_path, {})
    else:
        worker.process(tmp_path, {}, job)
    investigate.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        assert [r[0] for r in db.execute("SELECT event FROM jobs WHERE finished IS NULL")] == ["other"]
        assert db.execute("SELECT count(*) FROM activity WHERE kind='cancelled by reporter'").fetchone()[0] == 2
        if via_arrivals:
            assert worker.queue.cursor(db, "arrivals") == "next"


def test_running_agent_stop_is_scoped_to_the_deleted_run(worker, tmp_path, monkeypatch):
    import threading
    import uuid
    started, stopped = threading.Event(), threading.Event()
    run = str(uuid.uuid4())
    def invoke(*args, **kwargs):
        assert kwargs["run"] == run
        started.set()
        assert stopped.wait(5)
        raise RuntimeError("unit stopped")
    def stop(identifier):
        assert identifier == run
        stopped.set()
    def state(*args):
        assert started.wait(5)
        return {"state": "deleted"}
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    monkeypatch.setattr(worker.agent, "stop_review", stop)
    api = Mock()
    api.request.side_effect = state
    with pytest.raises(RuntimeError, match="unit stopped"):
        worker.conversation_turn(tmp_path/"repo", "", tmp_path/"thread", {"id":"a"*32,"reporter_user_id":"reporter"},
                                 {"run":run}, api, False)
