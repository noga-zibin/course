"""Recovery tests for the boundary between Codex, report writes and email delivery."""
from contextlib import nullcontext
import importlib
import json
from pathlib import Path
from unittest.mock import Mock
from urllib.error import URLError

import pytest


@pytest.fixture
def worker(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "ops/bug-reports"))
    mod = importlib.import_module("feedback_worker")
    monkeypatch.setattr(mod.review, "with_review_policy", lambda *args: {"_review_policy": {"preauthorized": True}})
    mod.queue.initialize(tmp_path)
    return mod


def test_audit_only_attaches_approved_snapshots_once_per_batch(worker, tmp_path):
    api = Mock()
    api.request.side_effect = [{"trusted_report": {"text": "Private request"}}, None,
                               RuntimeError("unavailable"), {"text": "Unfiltered detail"}]
    packet = [{"report": key} for key in ("trusted", "other", "trusted", "offline", "unexpected")]
    worker.attach_audit_evidence(api, packet, tmp_path)
    assert [call.args for call in api.request.call_args_list] == [
        (f"/admin/bug-reports/{key}/audit",) for key in ("trusted", "other", "offline", "unexpected")]
    assert all(not call.kwargs for call in api.request.call_args_list)
    assert packet[0] == packet[2] == {"trusted_report_file": "trusted-1.json"}
    assert packet[1] == packet[3] == packet[4] == {}
    path, = tmp_path.glob("*.json")
    assert json.loads(path.read_text()) == {"text": "Private request"}
    assert path.stat().st_mode & 0o777 == 0o400
    api.request.return_value = None
    api.request.side_effect = None
    later = [{"report": "trusted"}]
    worker.attach_audit_evidence(api, later, tmp_path)
    assert later == [{}]


def test_activity_schema_upgrade_preserves_existing_events(worker, tmp_path):
    legacy_state = tmp_path / "legacy"
    legacy_state.mkdir()
    with worker.queue.database(legacy_state) as db:
        db.execute("""CREATE TABLE activity (id INTEGER PRIMARY KEY, job INTEGER NOT NULL,
                      kind TEXT NOT NULL, created REAL NOT NULL)""")
        db.execute("INSERT INTO activity VALUES (1, 1, 'queued', 100)")

    worker.queue.initialize(legacy_state)
    worker.queue.initialize(legacy_state)

    with worker.queue.database(legacy_state) as db:
        old = db.execute("SELECT kind, created, eligible_at, scheduled_by FROM activity").fetchone()
    assert tuple(old) == ("queued", 100, None, None)


def test_audit_can_revisit_a_review_that_finishes_after_packet_snapshot(
        worker, tmp_path, monkeypatch):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "submission", "submission")
        job = db.execute("SELECT * FROM jobs").fetchone()

    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    api = Mock()
    api.request.return_value = None
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    def audit(*_):
        packet = json.loads((tmp_path / "activity.json").read_text())
        assert identifier not in json.dumps(packet)
        assert "trusted_report_file" not in packet[0]
        assert packet[0]["finished"] is None
        assert packet[0]["due"] == job["due"]
        assert packet[0]["eligible_at"] == job["due"]
        assert packet[0]["priority"] == job["priority"]
        assert packet[0]["snapshot_at"] >= packet[0]["created"]
        worker.finish(tmp_path, job)
        return {"findings": "The saved review missed a check.", "changes": "", "reviews": [
            {"run": job["run"], "finding": "Carry forward the missing check.", "revisit": True},
        ]}

    monkeypatch.setattr(worker.agent, "invoke", audit)
    worker.evaluate(tmp_path, {})

    with worker.queue.database(tmp_path) as db:
        correction = db.execute("SELECT * FROM jobs WHERE source='audit'").fetchone()
        assert correction["event"] == "audit:" + job["run"]
        assert correction["report"] == identifier
        assert json.loads(correction["input"]) == {"findings": "Carry forward the missing check."}


@pytest.mark.parametrize("case", ["scheduled", "other run", "prepared", "started", "build", "pending"])
def test_repeated_audit_uses_only_its_undispatched_verification(worker, tmp_path, case):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "audit:original", "audit")
        audit = db.execute("SELECT * FROM jobs").fetchone()
        worker.finish_job(db, audit["seq"])
        run = audit["run"]
        evidence = {"version": "v2", "verification_commit": "b" * 40,
                    "verification_delay": 7200, "full_review_due": 30000}
        if case == "pending":
            evidence = {"version": "v2", "pending_delay": 7200}
        event = "follow:" + ("other" if case == "other run" else run)
        worker.queue.enqueue(db, identifier, event, "followup", evidence, priority=10, delay=1800)
        original = db.execute("SELECT * FROM jobs WHERE event=?", (event,)).fetchone()
        if case == "started":
            worker.queue.log_event(db, original["seq"], "worker attempt started")
        if case == "prepared":
            db.execute("UPDATE jobs SET prepared='{}' WHERE event=?", (event,))
        if case == "build":
            db.execute("UPDATE jobs SET build_poll_due=due WHERE event=?", (event,))

        worker.schedule_audit_revisit(db, run, "Recheck the saved revision.")
        follow = db.execute("SELECT * FROM jobs WHERE event=?", (event,)).fetchone()
        assert follow["due"] == original["due"] and follow["priority"] == 10
        revisit = db.execute("SELECT * FROM jobs WHERE event=?", ("audit:" + run,)).fetchone()
        if case == "scheduled":
            assert revisit is None
            evidence.pop("full_review_due")
            evidence["findings"] = "Recheck the saved revision."
        else:
            assert revisit["source"] == "audit"
        assert json.loads(follow["input"]) == evidence


def test_audit_batches_repeated_activity_without_skipping_interleaved_runs(worker, tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "AUDIT_EVENT_LIMIT", 8)
    with worker.queue.database(tmp_path) as db:
        for i in range(5):
            worker.queue.enqueue(db, f"{i:032x}", f"event-{i}", "submission")
        worker.queue.log_event(db, 1, "review: URLError")
        worker.queue.log_event(db, 1, "worker attempt started", eligible_at=12, scheduled_by="retry")
        worker.queue.enqueue(db, "f" * 32, "sixth", "submission")
        for _ in range(9):
            worker.queue.log_event(db, 1, "worker attempt started", eligible_at=23, scheduled_by="build_running")

    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    monkeypatch.setattr(worker, "attach_audit_evidence", Mock())
    monkeypatch.setattr(worker.review, "BugAPI", Mock())
    monkeypatch.setattr(worker.agent, "agent_text", Mock(return_value="Audit activity"))
    packets = []

    def audit(*_):
        packet = json.loads((tmp_path / "activity.json").read_text())
        packets.append(packet)
        return {"findings": "Checked.", "changes": "", "reviews": [
            {"run": run, "finding": "Checked.", "revisit": False}
            for run in dict.fromkeys(item["run"] for item in packet)
        ]}

    monkeypatch.setattr(worker.agent, "invoke", audit)
    worker.evaluate(tmp_path, {})

    assert [len(p) for p in packets] == [7, 8, 2]
    assert [item["event_id"] for p in packets for item in p] == list(range(1, 18))
    assert packets[0][5]["kind"] == "review: URLError"
    assert packets[0][6]["scheduled_by"] == "retry" and packets[0][6]["eligible_at"] == 12
    assert packets[1][1]["scheduled_by"] == "build_running"
    with worker.queue.database(tmp_path) as db:
        assert worker.queue.cursor(db, "audit") == 17


def test_audit_retries_a_lost_session_with_smaller_batches(worker, tmp_path, monkeypatch):
    with worker.queue.database(tmp_path) as db:
        for i in range(11):
            worker.queue.enqueue(db, f"{i:032x}", f"event-{i}", "submission")

    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    monkeypatch.setattr(worker, "attach_audit_evidence", Mock())
    monkeypatch.setattr(worker.review, "BugAPI", Mock())
    monkeypatch.setattr(worker.agent, "agent_text", Mock(return_value="Audit activity"))
    attempts = []

    def audit(*_):
        packet = json.loads((tmp_path / "activity.json").read_text())
        with worker.queue.database(tmp_path) as db:
            attempts.append(([row["event_id"] for row in packet], worker.queue.cursor(db, "audit")))
        if len(packet) > 2 and packet[0]["event_id"] <= 5:
            raise worker.CodexSessionLost("Session ended without a result")
        return {"findings": "Audited feedback.", "changes": "", "reviews": [
            {"run": row["run"], "finding": "Checked.", "revisit": False} for row in packet
        ]}

    monkeypatch.setattr(worker.agent, "invoke", audit)
    worker.evaluate(tmp_path, {})

    # Recover the full batch size after passing the problematic events.
    assert attempts == [([1, 2, 3, 4, 5], None), ([1, 2], None), ([3, 4], 2), ([5, 6], 4),
                        ([7, 8, 9, 10, 11], 6)]
    with worker.queue.database(tmp_path) as db:
        assert worker.queue.cursor(db, "audit") == 11
        assert db.execute("SELECT count(*) FROM audits").fetchone()[0] == 4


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
    api.get.return_value = {"id": identifier, "status": "handled", "updated_at": "v2",
                            "feedback_run": job["run"], "feedback_state": "closed"}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    monkeypatch.setattr(worker.review, "complete_authorization", lambda *_: None)
    worker.process(tmp_path, {}, job)
    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        job = db.execute("SELECT * FROM jobs").fetchone()
        assert job["finished"] and job["delivery"] is None
        assert [r[0] for r in db.execute("SELECT kind FROM activity ORDER BY id")] == [
            "queued", "worker attempt started", "review started", "review completed"]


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


@pytest.mark.parametrize("automatic,reporter,commit,stage", [
    (True, "player", "", "pending"),
    (False, None, "b" * 40, "pending_verification"),
    (False, "player", "", "pending_user"),
])
def test_recovered_clarification_needs_a_reply_channel(
        worker, tmp_path, monkeypatch, automatic, reporter, commit, stage):
    identifier = "d" * 32
    result = worker.disposition("Please confirm.", state="pending_user", next_steps="Confirm.")
    result.update(commit=commit, changes_summary="Published change." if commit else "")
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "submission")
        db.execute("UPDATE jobs SET prepared=?", (json.dumps({"result": result, "expected": "v1", "status": "open"}),))
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.get.return_value = dict(id=identifier, automatic=automatic, reporter_user_id=reporter,
                                updated_at="v1", status="open")
    api.request.return_value = dict(id=identifier, updated_at="v2", feedback_run=job["run"])
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    worker.process(tmp_path, {}, job)
    body = api.request.call_args.kwargs["body"]
    assert body["feedback"]["state"] == stage
    assert body["commit"] == (commit or None) and not body["rollout_verified"]
    assert bool(body["feedback"]["message"]) == (stage == "pending_user")
    with worker.queue.database(tmp_path) as db:
        pending = db.execute("SELECT input FROM jobs WHERE finished IS NULL").fetchall()
    assert len(pending) == (0 if stage == "pending_user" else 1)
    if commit:
        assert json.loads(pending[0]["input"])["verification_commit"] == commit


@pytest.mark.parametrize("still_live", [True, False])
def test_deployed_fix_gets_two_hour_polls_and_bounded_full_reviews(worker, tmp_path, monkeypatch, still_live):
    identifier, commit = "a" * 32, "b" * 40
    now = 1000
    monkeypatch.setattr(worker.time, "time", lambda: now)
    api = Mock()
    row = dict(id=identifier, updated_at="v1", status="handling", feedback_state="pending_verification", commit=commit)
    api.get.return_value = row
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    live = Mock(return_value="c" * 40)
    includes = Mock(return_value=True)
    monkeypatch.setattr(worker.review, "live_web_revision", live)
    monkeypatch.setattr(worker.review, "includes_revision", includes)
    result = worker.disposition("Check access.", state="pending_verification", next_steps="Replay.")
    result.update(commit=commit)
    investigate = Mock(return_value={"result": result, "expected": "v1", "status": "handling"})
    monkeypatch.setattr(worker, "investigate", investigate)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "followup", {
            "version": "v1", "verification_commit": commit, "verification_delay": 7200})
        job = db.execute("SELECT * FROM jobs").fetchone()
    api.request.return_value = {**row, "updated_at": "v2", "feedback_run": job["run"]}
    worker.process(tmp_path, {}, job)
    investigate.assert_called_once()
    api.get.return_value = api.request.return_value
    api.request.reset_mock()
    investigate.reset_mock()
    includes.return_value = still_live
    for n in range(1, 5):
        now += 7200
        with worker.queue.database(tmp_path) as db:
            job, = db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchall()
            assert job["due"] == now
        if n == 4 or not still_live:
            investigate.return_value = None
        worker.process(tmp_path, {}, job)
        assert live.call_count == n + 1
        api.request.assert_not_called()
        if n == 4 or not still_live:
            investigate.assert_called_once()
            break
        investigate.assert_not_called()
        with worker.queue.database(tmp_path) as db:
            event = db.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 1").fetchone()
            assert event["kind"] == "fix still live" and event["eligible_at"] == now + 7200


@pytest.mark.parametrize("hours_offline", [7, 9])
@pytest.mark.parametrize(("response", "error"), [
    (TimeoutError, TimeoutError),
    (None, RuntimeError),
    ({"feedback_run": "another-run"}, RuntimeError),
])
def test_recovered_live_review_keeps_its_original_deadline(
        worker, tmp_path, monkeypatch, hours_offline, response, error):
    identifier, commit = "a" * 32, "b" * 40
    now = 1000
    monkeypatch.setattr(worker.time, "time", lambda: now)
    api = Mock()
    row = dict(id=identifier, updated_at="v1", status="handling", feedback_state="pending_verification", commit=commit)
    api.get.return_value = row
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    monkeypatch.setattr(worker.review, "live_web_revision", lambda _: commit)
    monkeypatch.setattr(worker.review, "includes_revision", lambda *_: True)
    result = worker.disposition("Live checks incomplete.", state="pending_verification", next_steps="Replay.")
    result.update(commit=commit)
    investigate = Mock(return_value={"result": result, "expected": "v1", "status": "handling"})
    monkeypatch.setattr(worker, "investigate", investigate)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "initial", "followup", {
            "version": "v1", "verification_commit": commit, "verification_delay": 7200})
        job = db.execute("SELECT * FROM jobs").fetchone()

    # The write succeeded, but the response did not confirm it before restart.
    api.request.side_effect = [response]
    with pytest.raises(error) as exc:
        worker.process(tmp_path, {}, job)
    if error is RuntimeError:
        assert str(exc.value) == "Report write was not confirmed"
    deadline = now + 8 * 3600
    now += hours_offline * 3600
    api.get.return_value = {**row, "updated_at": "v2", "feedback_run": job["run"]}
    with worker.queue.database(tmp_path) as db:
        recovered, = db.execute("SELECT * FROM jobs WHERE finished IS NULL")
        assert recovered["seq"] == job["seq"] and recovered["prepared"]
    worker.process(tmp_path, {}, recovered)
    investigate.assert_called_once()
    api.request.assert_called_once()
    with worker.queue.database(tmp_path) as db:
        followup, = db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchall()
    assert followup["due"] == max(now, deadline)
    assert json.loads(followup["input"])["full_review_due"] == deadline


def test_stale_followup_is_superseded_without_starting_review(worker, tmp_path, monkeypatch):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "followup", {"version": "v1"})
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.get.return_value = {"id": identifier, "updated_at": "v2", "status": "handling"}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    investigate = Mock()
    monkeypatch.setattr(worker, "investigate", investigate)

    worker.process(tmp_path, {}, job)

    investigate.assert_not_called()
    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        assert db.execute("SELECT finished FROM jobs").fetchone()[0] is not None
        assert [row["kind"] for row in db.execute("SELECT kind FROM activity ORDER BY id")] == [
            "queued", "worker attempt started", "review superseded"]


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
        worker.schedule_report(tmp_path, current)
    worker.process(tmp_path, {}, job)
    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        pending = db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchall()
        assert len(pending) == 1
        assert pending[0]["event"] == f"version:{identifier}:{new}"
        assert json.loads(pending[0]["input"]) == {"version": new}
        assert [row["kind"] for row in db.execute(
            "SELECT kind FROM activity WHERE job=? ORDER BY id", (job["seq"],)
        )] == ["queued", "worker attempt started", "review started", "review superseded"]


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


def test_live_configuration_followup_can_record_private_progress(worker):
    result = dict(state="pending", investigation="Confirmed the live configuration.",
                  next_steps="Exercise the affected live behavior.", changes_summary="",
                  rationale="The behavior check is still pending.", score=4, message="", commit="")

    assert worker.checked_result(result, True, current_state="pending", scheduled_followup=True) == result
    with pytest.raises(ValueError, match="message"):
        worker.checked_result(result, True, current_state="pending")
    with pytest.raises(ValueError, match="message"):
        worker.checked_result(result, True, current_state="investigating", scheduled_followup=True)
    with pytest.raises(ValueError, match="message"):
        worker.checked_result({**result, "state": "pending_user"}, True,
                              current_state="pending", scheduled_followup=True)
    with pytest.raises(ValueError, match="next step"):
        worker.checked_result({**result, "next_steps": ""}, True,
                              current_state="pending", scheduled_followup=True)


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


def test_report_read_retry_activity_records_safe_operation(worker, tmp_path, monkeypatch, capsys):
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, "a" * 32, "one", "submission")
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.get.side_effect = [URLError(TimeoutError("private error detail")),
                           URLError(OSError("private error detail"))]
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    initial_due = job["due"]
    scheduled_due = []
    for _ in range(2):
        with pytest.raises(worker.ReportReadTransportError) as failure:
            worker.process(tmp_path, {}, job)
        worker.failed(tmp_path, job, "review", failure.value)
        with worker.queue.database(tmp_path) as db:
            job = db.execute("SELECT * FROM jobs").fetchone()
            scheduled_due.append(job["due"])

    with worker.queue.database(tmp_path) as db:
        events = [tuple(row) for row in db.execute(
            "SELECT kind, eligible_at, scheduled_by FROM activity ORDER BY id")]
    assert events == [
        ("queued", initial_due, None),
        ("worker attempt started", initial_due, None),
        ("Report detail read: transport timeout", scheduled_due[0], None),
        ("worker attempt started", scheduled_due[0], "retry"),
        ("Report detail read: transport error", scheduled_due[1], None),
    ]
    assert job["attempts"] == 2
    assert "private error detail" not in capsys.readouterr().out


@pytest.mark.parametrize(("error", "event"), [
    (URLError(OSError("private transport detail")), "Build request: transport error"),
    (URLError(TimeoutError("private transport detail")), "Build request: transport timeout"),
    (TimeoutError("private transport detail"), "Build request: transport timeout"),
])
def test_build_transport_failure_records_safe_operation(worker, tmp_path, capsys, error, event):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "submission")
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.request.side_effect = error
    row = {"id": identifier, "updated_at": "version"}
    policy = dict.fromkeys(("authorization_declined", "authorization_pending", "explicitly_authorized"), False)

    with pytest.raises(worker.BuildRequestTransportError) as failure:
        worker.restricted_turn(tmp_path, {}, job, row, api, policy)
    worker.failed(tmp_path, job, "review", failure.value)

    with worker.queue.database(tmp_path) as db:
        assert [r["kind"] for r in db.execute("SELECT kind FROM activity ORDER BY id")] == ["queued", event]
        saved = db.execute("SELECT * FROM jobs").fetchone()
    assert saved["attempts"] == 1 and saved["finished"] is None
    log = capsys.readouterr().out
    assert event in log
    assert "private transport detail" not in log


def test_missing_build_route_records_retry_episode_and_escalation(worker, tmp_path):
    identifier = "a" * 32
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "one", "submission")
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.request.side_effect = RuntimeError("Bug-report API returned HTTP 404")
    row = {"id": identifier, "updated_at": "version"}
    policy = dict.fromkeys(("authorization_declined", "authorization_pending", "explicitly_authorized"), False)

    for attempt in range(40):
        assert job["attempts"] == attempt
        assert worker.restricted_turn(tmp_path, {}, job, row, api, policy) is None
        with worker.queue.database(tmp_path) as db:
            job = db.execute("SELECT * FROM jobs").fetchone()

    with pytest.raises(worker.BuildRouteUnavailable) as failure:
        worker.restricted_turn(tmp_path, {}, job, row, api, policy)
    worker.failed(tmp_path, job, "review", failure.value)
    with worker.queue.database(tmp_path) as db:
        events = [event["kind"] for event in db.execute("SELECT kind FROM activity ORDER BY id")]
        saved = db.execute("SELECT * FROM jobs").fetchone()
    assert events == ["queued", "Build poll: HTTP 404, retry in 30s", "Build poll: HTTP 404, using capped backoff"]
    assert saved["attempts"] == 41
    assert saved["finished"] is None


def test_substantial_portal_changes_require_explicit_approval(worker):
    result = {"scope": "substantial", "state": "verified", "commit": "a" * 40, "changes_summary": "Changed behavior"}
    policy = {"authorization_required": True, "explicitly_authorized": False,
              "authorization_pending": False, "authorization_declined": False}
    with pytest.raises(ValueError, match="trusted approver decision"):
        worker.verify_authority(result, policy)
    worker.verify_authority({**result, "state": "pending_owner", "changes_summary": "", "commit": ""}, policy)
    worker.verify_authority({**result, "scope": "routine"}, policy)
    worker.verify_authority({**result, "scope": "game_change"}, policy)
    worker.verify_authority(result, {**policy, "explicitly_authorized": True})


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


def test_pending_followups_stay_two_hours_apart_after_legacy_job(worker, tmp_path, monkeypatch):
    identifier = "d" * 32
    api = Mock()
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "legacy", "followup", {"version": "one"})
        job = db.execute("SELECT * FROM jobs").fetchone()
    monkeypatch.setattr(worker.queue.time, "time", lambda: 1000)
    for expected_delay in (7200, 7200):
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
def test_audit_preserves_check_schedule_and_deadline_for_the_same_fix(
        worker, tmp_path, monkeypatch, scheduled_version, scheduled_commit, keep_schedule):
    identifier, commit = "a" * 32, "b" * 40
    deadline = 4600
    monkeypatch.setattr(worker.time, "time", lambda: 1000)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "scheduled", "followup", {
            "version": scheduled_version, "verification_commit": scheduled_commit, "verification_delay": 7200,
            "full_review_due": deadline,
        }, delay=3600, priority=10)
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
        predecessor = db.execute("SELECT seq, finished FROM jobs WHERE event='scheduled'").fetchone()
        predecessor_events = [row["kind"] for row in db.execute(
            "SELECT kind FROM activity WHERE job=? ORDER BY id", (predecessor["seq"],))]
    expected = {
        "version": "new", "verification_commit": commit, "verification_delay": 7200,
    }
    if keep_schedule:
        expected["full_review_due"] = deadline
    assert json.loads(replacement["input"]) == expected
    assert replacement["due"] == (deadline if keep_schedule else 8200)
    assert replacement["priority"] == (10 if keep_schedule else 5)
    assert predecessor["finished"] == (1000 if keep_schedule else None)
    assert predecessor_events == (["queued", "review superseded"] if keep_schedule else ["queued"])


@pytest.mark.parametrize(("scheduled_version", "finished", "delegated", "expected_delay", "expected_due", "expected_priority"), [
    ("old", None, False, 7200, 8200, 10),
    ("old", None, True, 7200, 8200, 10),
    ("stale", None, False, 7200, 8200, 5),
    ("old", 900, False, 7200, 8200, 5),
])
def test_pending_audit_preserves_only_the_current_open_followup(
        worker, tmp_path, monkeypatch, scheduled_version, finished, delegated, expected_delay, expected_due, expected_priority):
    identifier = "a" * 32
    publication = {"game_id": "board", "version": 7}
    monkeypatch.setattr(worker.time, "time", lambda: 1000)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "scheduled", "followup", {
            "version": scheduled_version, "pending_delay": 86400, "build_publication": publication,
        }, delay=80000, priority=10)
        db.execute("UPDATE jobs SET finished=? WHERE event='scheduled'", (finished,))
        worker.queue.enqueue(db, identifier, "audit", "audit")
        saved = {"result": {"state": "pending"}, "expected": "old"}
        if delegated:
            # The audit ran a new Build that failed before publication.
            saved["delegated_by"] = "trusted"
        db.execute("UPDATE jobs SET prepared=? WHERE event='audit'", (json.dumps(saved),))
        job = db.execute("SELECT * FROM jobs WHERE event='audit'").fetchone()
    api = Mock()
    api.get.return_value = {"id": identifier, "updated_at": "new", "feedback_run": job["run"]}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    worker.process(tmp_path, {}, job)

    api.request.assert_not_called()
    with worker.queue.database(tmp_path) as db:
        replacement = db.execute("SELECT * FROM jobs WHERE event=?", ("follow:" + job["run"],)).fetchone()
    expected = {"version": "new", "pending_delay": expected_delay}
    if scheduled_version == "old" and finished is None and not delegated:
        expected["build_publication"] = publication
    assert json.loads(replacement["input"]) == expected
    assert replacement["due"] == expected_due
    assert replacement["priority"] == expected_priority


def test_submissions_and_replies_share_the_immediate_queue(worker, tmp_path, monkeypatch):
    stamp = 1_783_454_400
    monkeypatch.setattr(worker.time, "time", lambda: stamp)
    submitted = {"status": "open", "updated_at": "2026-07-07T20:00:00+00:00"}
    worker.schedule_report(tmp_path, {**submitted, "id": "new"})
    worker.schedule_report(tmp_path, {**submitted, "id": "reply", "changed_by": "reporter"})
    worker.schedule_report(tmp_path, {**submitted, "id": "pending", "status": "escalated"})
    with worker.queue.database(tmp_path) as db:
        jobs = [(row["report"], row["source"], row["due"], row["priority"])
                for row in db.execute("SELECT * FROM jobs ORDER BY seq")]
    assert jobs == [("new", "submission", stamp, 0), ("reply", "reply", stamp, 0)]


def test_reconcile_resumes_waiting_trusted_automatic_proposal_once(worker, tmp_path):
    row = {"id": "a" * 32, "status": "escalated", "updated_at": "v2", "automatic": True,
           "reporter_user_id": "reporter", "user": {"id": "reporter", "is_guest": False},
           "platform_proposal": {"kind": "bug", "major": True, "summary": "Fix the shared renderer."},
           "feedback_run": "prior", "changed_by": "bug-report-review"}
    api = Mock()
    api.pages.side_effect = lambda *, status: [[row]] if status == "escalated" else []
    api.get.return_value = {**row, "trusted_reporter": True}
    worker.reconcile(tmp_path, api)
    worker.reconcile(tmp_path, api)
    with worker.queue.database(tmp_path) as db:
        jobs = db.execute("SELECT report, input FROM jobs").fetchall()
    assert [(job["report"], json.loads(job["input"])) for job in jobs] == [(row["id"], {"version": "v2"})]


def test_release_jobs_deferred_by_the_daily_schedule(worker, tmp_path, monkeypatch):
    monkeypatch.setattr(worker.time, "time", lambda: 1000)
    with worker.queue.database(tmp_path) as db:
        for source in ("submission", "reply", "followup", "retry"):
            worker.queue.enqueue(db, source, source, "submission" if source == "retry" else source,
                                 {"verification_delay": 600} if source == "followup" else {}, priority=5, delay=86400)
        db.execute("UPDATE jobs SET attempts=1 WHERE event='retry'")
    monkeypatch.setattr(worker.time, "time", lambda: 1100)
    worker.queue.release_daily_jobs(tmp_path)
    with worker.queue.database(tmp_path) as db:
        assert [(row["due"], row["priority"]) for row in db.execute("SELECT * FROM jobs ORDER BY seq")] == [
            (1100, 0), (1100, 0), (8200, 5), (87400, 5)]


def test_reminds_once_per_proposal_after_three_days(worker, tmp_path):
    from datetime import datetime

    version = "2026-12-12T18:00:00+00:00"
    pending = {"id": "a" * 32, "status": "escalated", "approval_requested_at": version}
    decided = {**pending, "id": "b" * 32, "authorization": {"decision": "declined", "decided_at": version}}
    changed = {**pending, "id": "c" * 32}
    api, mail = Mock(), Mock()
    api.pages.return_value = [[pending, decided, changed]]
    api.get.side_effect = lambda identifier, **_: pending if identifier == pending["id"] else {
        **changed, "status": "open"}
    config = {"api_base": "https://buildplay.fun"}

    worker.overdue_approvals(tmp_path, config, api, mail, "owner@example.org",
                             now=datetime.fromisoformat("2026-12-15T17:59:59+00:00"))
    api.get.assert_not_called()
    mail.enqueue.assert_not_called()
    for _ in range(2):
        worker.overdue_approvals(tmp_path, config, api, mail, "owner@example.org",
                                 now=datetime.fromisoformat("2026-12-15T18:00:00+00:00"))
    mail.enqueue.assert_called_once()
    payload = mail.enqueue.call_args.args[1]
    assert payload["to"] == ["owner@example.org"]
    assert "/portal#approvals=" + pending["id"] in payload["text"]
    assert not any(call.args[0] == decided["id"] for call in api.get.call_args_list)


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


@pytest.mark.parametrize("row", [
    {"reporter_user_id": "reporter", "automatic": True},
    {"reporter_user_id": None, "automatic": False},
])
def test_private_review_uses_run_and_verification_instructions(worker, tmp_path, monkeypatch, row):
    invoke = Mock(return_value={"state": "pending"})
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    repo = tmp_path / "repo"
    thread = tmp_path / "thread"
    run = "12345678-1234-5678-1234-567812345678"
    images = (tmp_path / "evidence.png",)
    api = Mock()

    result = worker.conversation_turn(repo, "prompt", thread, row, {"run": run, "error": None},
                                      api, False, images=images)

    assert result == {"state": "pending"}
    prompt = invoke.call_args.args[1]
    assert prompt.startswith("prompt\n\n" + worker.RELEASE_VERIFICATION_INSTRUCTIONS)
    assert "There is no reporter reply channel. Do not use pending_user." in prompt
    invoke.assert_called_once_with(repo, prompt,
                                   worker.agent.REPORT, thread_file=thread, run=run, images=images,
                                   security_review=False)
    api.request.assert_not_called()


@pytest.mark.parametrize("fields, guidance", [
    ({"score": None}, ("its score or changes_summary was missing",)),
    ({"commit": "a" * 40}, ("Otherwise use pending_verification",
                           "Keep the full revision only for a behavior fix",
                           "use verified only with live website evidence",
                           "Without a tracked fix, leave commit empty")),
    ({"investigation": " "}, ("investigation or rationale was blank",
                             "Fill both fields even when the phase is unchanged")),
    ({"rationale": ""}, ("investigation or rationale was blank",
                         "Fill both fields even when the phase is unchanged")),
])
def test_retry_reviewer_gets_validation_guidance(worker, tmp_path, monkeypatch, fields, guidance):
    invoke = Mock()
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, "a" * 32, "one", "followup")
        job = db.execute("SELECT * FROM jobs").fetchone()
    result = worker.disposition("Resolved without a change.")
    result.update(fields)
    with pytest.raises(worker.ReviewResultError) as failure:
        worker.checked_result(result, False)
    worker.failed(tmp_path, job, "review", failure.value)
    with worker.queue.database(tmp_path) as db:
        retry = db.execute("SELECT * FROM jobs").fetchone()

    worker.conversation_turn(tmp_path, "Review the result.", None, {}, retry, Mock(), False)

    prompt = invoke.call_args.args[1]
    assert "The worker rejected" in prompt
    for requirement in guidance:
        assert requirement in prompt
    if "score" in fields:
        assert worker.CLOSURE_ASSESSMENT_INSTRUCTIONS in prompt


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
    def state(path, **kwargs):
        if "/agent-model?" in path:
            return {"token": "scoped-token"}
        assert started.wait(5)
        return {"state": "deleted"}
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    monkeypatch.setattr(worker.agent, "stop_review", stop)
    api = Mock()
    api.request.side_effect = state
    with pytest.raises(RuntimeError, match="unit stopped"):
        worker.conversation_turn(tmp_path/"repo", "", tmp_path/"thread",
                                 {"id":"a"*32,"reporter_user_id":"reporter","updated_at":"version"},
                                 {"run":run, "error":None, "source":"reply"}, api, False)


@pytest.mark.parametrize("trusted,automatic,direct", [(False, False, False), (True, True, False), (True, False, True)])
def test_only_trusted_manual_requests_receive_full_access(worker, tmp_path, monkeypatch, trusted, automatic, direct):
    policy = {"preauthorized": trusted, "explicitly_authorized": True,
              "authorization_declined": False, "authorization_pending": False}
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": policy})
    full = Mock(return_value={"state": "closed"})
    monkeypatch.setattr(worker, "trusted_turn", full)
    api = Mock()
    api.request.return_value = {"stage": "answered", "message": "Done"}
    row = {"id": "a" * 32, "text": "private user text", "reporter_user_id": "user",
           "status": "open", "updated_at": "1", "automatic": automatic}
    result = worker.investigate(tmp_path, {}, {}, row, {}, api)
    assert result["trusted"] is direct and full.called is direct
    if not direct:
        api.request.assert_called_once_with("/admin/bug-reports/" + row["id"] + "/build",
            method="POST", body={"version": "1", "approve_game": False})
        assert row["text"] not in str(result)


def test_platform_reviewer_gets_only_bounded_file_and_no_session(worker, tmp_path, monkeypatch):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    policy = {"explicitly_authorized": False, "authorization_declined": False, "authorization_pending": False}
    row = {"id": "a" * 32, "text": "private raw report", "diagnostics": {"logs": ["private trace"]}}
    proposal = {"kind": "feature", "major": True, "summary": "Expose a reusable event."}
    call = Mock(return_value=worker.disposition("No change required."))
    monkeypatch.setattr(worker, "conversation_turn", call)
    def review(value, resume_game=True):
        return worker.platform_review(tmp_path, {}, {"source": "owner_reply"}, row, Mock(), policy, value, resume_game)
    assert review(proposal)["state"] == "pending_owner"
    row["feedback_state"] = "pending_verification"
    handoff = review(proposal)
    assert handoff["state"] == "pending_owner"
    assert handoff["next_steps"] == proposal["summary"]
    assert "Live verification is still pending" in handoff["message"]
    assert "remaining checks on the existing live release" in handoff["investigation"]
    call.assert_not_called()
    with pytest.raises(ValueError):
        review({**proposal, "summary": "語" * 400})
    with pytest.raises(ValueError):
        review({**proposal, "major": 0})
    row["platform_proposal"] = proposal
    policy["explicitly_authorized"] = True
    assert review(proposal)["state"] == "closed"
    assert call.call_args.args[2] is None
    assert "private" not in (tmp_path / "proposal.txt").read_text()
    assert json.loads((tmp_path / "proposal.txt").read_bytes()) == proposal
    assert not (tmp_path / "evidence.json").exists()
    assert row["text"] not in call.call_args.args[1]
    assert "private trace" not in call.call_args.args[1]
    assert worker.BUILD_PREREQUISITE_TRACKING_INSTRUCTIONS in call.call_args.args[1]
    assert worker.LIVE_RELEASE_EVIDENCE_INSTRUCTIONS in call.call_args.args[1]
    assert worker.FIX_REVISION_TRACKING_INSTRUCTIONS in call.call_args.args[1]
    assert "A game still needs to return to isolated Build" in call.call_args.args[1]
    review(proposal, resume_game=False)
    assert "A game still needs to return to isolated Build" not in call.call_args.args[1]
    call.side_effect = lambda *a, **kw: dict(
        worker.disposition("Ready to retry.", state="pending", next_steps="Exercise through Build."),
        ready_for_build_retry=True)
    assert "retry_build" not in review(proposal, resume_game=False)
    assert review(proposal)["retry_build"] is True


@pytest.mark.parametrize("phase", ["pending_verification", "pending_owner", "pending"])
def test_standalone_proposal_cannot_retain_tooling_revision(worker, tmp_path, monkeypatch, phase):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    proposal = {"kind": "bug", "major": True, "summary": "Check the shared renderer."}
    row = {"id": "a" * 32, "platform_proposal": proposal, "feedback_state": phase, "commit": "a" * 40}
    policy = {"explicitly_authorized": True, "authorization_declined": False, "authorization_pending": False}
    outcome = worker.disposition("Added diagnostics.", state="pending_verification",
                                 next_steps="Check rendering.", same_game_effect="build_or_verification_only",
                                 player_result_before="No trace", player_result_after="Trace recorded")
    outcome.update(commit=row["commit"], scope="substantial")
    if phase == "pending":
        row["commit"] = None
    turn = Mock(return_value=outcome)
    monkeypatch.setattr(worker, "conversation_turn", turn)
    with pytest.raises(worker.ReviewResultError, match=worker.REVISION_EFFECT_ERROR):
        worker.platform_review(tmp_path, {}, {"source": "audit"}, row, Mock(), policy, proposal, False)
    assert "Set same_game_effect to player_behavior" in turn.call_args.args[1]
    assert "what the player sees or can do on the same published content" in turn.call_args.args[1]
    assert "pending_verification to pending, fill the message field" in turn.call_args.args[1]


@pytest.mark.parametrize(("effect", "retry", "after", "accepted"), [
    ("build_or_verification_only", False, "Input accepted", False),
    ("unconfirmed", False, "Input accepted", False),
    ("player_behavior", True, "Input accepted", False),
    ("player_behavior", False, "", False),
    ("player_behavior", False, " input  IGNORED ", False),
    ("player_behavior", False, "Input accepted", True),
])
def test_platform_game_verification_requires_matching_effect(worker, tmp_path, monkeypatch, effect, retry, after, accepted):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    proposal = {"kind": "bug", "major": True, "summary": "Check the shared renderer."}
    row = {"id": "a" * 32, "platform_proposal": proposal, "feedback_state": "pending_verification",
           "commit": "a" * 40, "resume_game": True}
    policy = {"explicitly_authorized": True, "authorization_declined": False, "authorization_pending": False}
    outcome = worker.disposition("Rechecked rollout.", state="pending_verification",
                                 next_steps="Check the live interaction.", same_game_effect=effect,
                                 player_result_before="Input ignored", player_result_after=after,
                                 ready_for_build_retry=retry)
    outcome.update(commit=row["commit"], scope="substantial")
    monkeypatch.setattr(worker, "conversation_turn", Mock(return_value=outcome))
    verify = Mock()
    monkeypatch.setattr(worker, "verify_publication", verify)

    def review():
        return worker.platform_review(tmp_path, {}, {"source": "audit"}, row, Mock(), policy, proposal, True)

    if accepted:
        result = review()
        assert result["commit"] == row["commit"] and "same_game_effect" not in result
        assert "Input ignored" in result["investigation"] and after in result["investigation"]
        assert "player_result_before" not in result and "player_result_after" not in result
        verify.assert_called_once()
    else:
        with pytest.raises(worker.ReviewResultError, match=worker.GAME_EFFECT_ERROR):
            review()
        verify.assert_not_called()


@pytest.mark.parametrize("resume_game", [True, False])
@pytest.mark.parametrize(("effect", "commit"), [
    ("build_or_verification_only", ""),
    ("player_behavior", "b" * 40),
])
def test_platform_clarification_without_reply_channel_tracks_only_reviewed_fix(
        worker, tmp_path, monkeypatch, effect, commit, resume_game):
    from game_platform.bug_reports import BugReportStatusChange, changed_report, reviewed_report

    row = {"id": "a" * 32, "updated_at": "v1", "status": "handling", "automatic": True,
           "feedback_state": "pending_verification", "commit": "a" * 40, "resume_game": resume_game,
           "release_commit": "a" * 40, "released_at": "v1",
           "platform_proposal": {"kind": "bug", "major": False, "summary": "Check replay handling."}}
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, row["id"], "verify", "followup", {"version": row["updated_at"]})
        job = db.execute("SELECT * FROM jobs").fetchone()

    def write_status(path, *, method, body):
        assert method == "POST" and path == f"/admin/bug-reports/{row['id']}/status"
        change = BugReportStatusChange.model_validate(body).model_dump()
        saved = reviewed_report(changed_report(row, change, changed_by="worker", now="v2"))
        assert saved["workflow_stage"] == ("released" if commit else "in_progress")
        assert saved["release_commit"] == saved["commit"] == (commit or None)
        assert saved["released_at"] == ("v2" if commit else None)
        return saved

    api = Mock()
    api.get.return_value = row
    api.request.side_effect = write_status
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)
    policy = dict.fromkeys(
        ("authorization_declined", "authorization_pending", "explicitly_authorized", "preauthorized"), False,
    )
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": policy})
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    outcome = worker.disposition("Which replay failed?", state="pending_user", next_steps="Confirm the replay.",
                                 same_game_effect=effect, ready_for_build_retry=False,
                                 player_result_before="Replay stops" if commit else "",
                                 player_result_after="Replay finishes" if commit else "")
    outcome.update(commit=commit, scope="routine" if commit else "no_change")
    monkeypatch.setattr(worker.agent, "invoke", Mock(return_value=outcome))
    monkeypatch.setattr(worker, "verify_publication", Mock())

    worker.process(tmp_path, {}, job)

    change = api.request.call_args.kwargs["body"]
    assert change["feedback"]["state"] == ("pending_verification" if commit else "pending")
    assert change["commit"] == (commit or None)
    with worker.queue.database(tmp_path) as db:
        followup, = db.execute("SELECT input FROM jobs WHERE finished IS NULL")
    evidence = json.loads(followup["input"])
    assert evidence.get("verification_commit") == (commit or None)
    assert ("pending_delay" in evidence) == (not commit)


@pytest.mark.parametrize(("trusted", "snapshot_id", "expected"), [
    (True, "reporter", "closed"),
    (False, "reporter", "pending_owner"),
    (True, "different", "pending_owner"),
])
def test_automatic_platform_approval_uses_current_trust(worker, tmp_path, monkeypatch, trusted, snapshot_id, expected):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    prompt = Mock(wraps=worker.agent.agent_text)
    monkeypatch.setattr(worker.agent, "agent_text", prompt)
    review = Mock(return_value=worker.disposition("No change required."))
    monkeypatch.setattr(worker, "conversation_turn", review)
    row = {"id": "a" * 32, "status": "escalated", "feedback_state": "pending_owner",
           "automatic": True, "reporter_user_id": "reporter", "trusted_reporter": trusted,
           "user": {"id": snapshot_id, "is_guest": False},
           "platform_proposal": {"kind": "bug", "major": True, "summary": "Fix the shared renderer."}}
    policy = {"explicitly_authorized": False, "authorization_declined": False, "authorization_pending": True}
    assert worker.restricted_turn(tmp_path, {}, {"source": "submission"}, row, Mock(), policy)["state"] == expected
    if expected == "closed":
        assert review.call_args.kwargs["security_review"] is True
        assert prompt.call_args.kwargs["approved"] is True
        assert "Keep any published fix pending verification" in review.call_args.args[1]
        row["resume_game"] = True
        worker.restricted_turn(tmp_path, {}, {"source": "submission"}, row, Mock(), policy)
        instructions = review.call_args.args[1]
        assert "Keep any published fix pending verification" not in instructions
        assert "even when the proposal changes production code" in instructions
        assert "set ready_for_build_retry " in instructions
    else:
        review.assert_not_called()


@pytest.mark.parametrize(("reported_commit", "expected_state"), [
    ("", "pending"),
    ("f" * 40, "pending_verification"),
])
def test_automatic_proposal_tracks_only_confirmed_fix_when_reviewer_requests_more_approval(
    worker, tmp_path, monkeypatch, reported_commit, expected_state,
):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    outcome = worker.disposition("Found an unrelated issue.", state="pending_owner",
                                 next_steps="Approve a separate renderer change.")
    outcome.update(scope="substantial", commit=reported_commit, same_game_effect="player_behavior",
                   player_result_before="Content clipped", player_result_after="Content visible")
    monkeypatch.setattr(worker, "conversation_turn", Mock(return_value=outcome))
    verify = Mock()
    monkeypatch.setattr(worker, "verify_publication", verify)
    row = {"id": "a" * 32, "status": "handling", "feedback_state": "pending_verification",
           "commit": "f" * 40, "changes_summary": "Fixed the shared renderer.",
           "updated_at": "v1", "automatic": True, "reporter_user_id": "reporter", "trusted_reporter": True,
           "user": {"id": "reporter", "is_guest": False},
           "platform_proposal": {"kind": "bug", "major": True, "summary": "Fix the shared renderer."}}
    policy = dict.fromkeys(
        ("authorization_declined", "authorization_pending", "explicitly_authorized", "preauthorized"), False,
    )
    monkeypatch.setattr(worker.review, "authorizations", Mock(return_value={}))
    monkeypatch.setattr(worker.review, "with_review_policy", Mock(return_value={"_review_policy": policy}))
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, row["id"], "verify", "followup", {"version": row["updated_at"]})
        job = db.execute("SELECT * FROM jobs").fetchone()
    api = Mock()
    api.get.return_value = row
    api.request.return_value = {**row, "updated_at": "v2", "feedback_run": job["run"]}
    monkeypatch.setattr(worker.review, "BugAPI", lambda *_: api)

    worker.process(tmp_path, {}, job)

    change = api.request.call_args.kwargs["body"]
    assert change["feedback"]["state"] == expected_state
    assert change["commit"] == (reported_commit or None)
    assert change["resolution"].endswith("Approve a separate renderer change.")
    if reported_commit:
        assert change["changes_summary"] == row["changes_summary"]
        assert "Verify the published fix" in change["resolution"]
    else:
        assert row["commit"] in change["resolution"]
    verify.assert_called_once_with(repo, outcome, api)


@pytest.mark.parametrize(("reported_commit", "expected_state"), [
    ("", "pending"),
    ("a" * 40, "pending_verification"),
])
def test_approved_platform_verification_keeps_runner_prerequisite_pending(
    worker, tmp_path, monkeypatch, reported_commit, expected_state,
):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    result = worker.disposition("The test runner is unavailable.", state="pending_owner",
                                next_steps="Provision a disposable browser test runner.")
    result.update(commit=reported_commit, scope="substantial", reproduced=True,
                  same_game_effect="player_behavior", player_result_before="Input ignored",
                  player_result_after="Input accepted")
    monkeypatch.setattr(worker, "conversation_turn", Mock(return_value=result))
    verify = Mock()
    monkeypatch.setattr(worker, "verify_publication", verify)
    row = {"id": "a" * 32, "status": "handling", "updated_at": "2026-12-27T21:00:00Z",
           "authorization": {"decided_at": "2026-12-27T18:00:00Z"},
           "approval_requested_at": "2026-12-27T19:00:00Z",
           "commit": "a" * 40, "feedback_state": "pending_verification",
           "changes_summary": "Fixed input handling.",
           "platform_proposal": {"kind": "feature", "major": True, "summary": "Fix input handling."}}
    policy = {"explicitly_authorized": True, "authorization_declined": False, "authorization_pending": False,
              "preauthorized": False}
    monkeypatch.setattr(worker.review, "authorizations", Mock(return_value={}))
    monkeypatch.setattr(worker.review, "with_review_policy", Mock(return_value={"_review_policy": policy}))
    api = Mock()

    saved = worker.investigate(tmp_path, {}, {"source": "followup"}, row, {}, api)
    outcome = saved["result"]

    assert outcome["state"] == expected_state
    assert outcome["commit"] == reported_commit
    assert outcome["reproduced"] is True
    assert outcome["next_steps"].endswith("Provision a disposable browser test runner.")
    if reported_commit:
        assert outcome["changes_summary"] == row["changes_summary"]
        assert outcome["message"] == ""
    else:
        assert outcome["scope"] == "no_change"
        assert outcome["message"]
        assert row["commit"] in outcome["next_steps"]
    assert worker.checked_result(outcome, True, current_state=row["feedback_state"]) == outcome
    verify.assert_called_once_with(repo, outcome, api)


@pytest.mark.parametrize(("stage", "message", "expected"), [
    ("failed", "Build validation found a settlement issue.", "closed"),
    ("failed", "Could you retry the build?", "closed"),
    ("awaiting_reply", "The revision has a validation issue.", "closed"),
    ("awaiting_reply", "Should a tie split the chips equally?", "pending_user"),
    ("awaiting_reply", "平局时应该平分筹码吗？", "pending_user"),
])
def test_delegated_build_only_waits_for_a_clarification(worker, tmp_path, stage, message, expected):
    row = {"id": "a" * 32, "updated_at": "v2"}
    policy = dict.fromkeys(("authorization_declined", "authorization_pending", "explicitly_authorized"), False)
    api = Mock()
    api.request.return_value = {"stage": stage, "message": message}
    result = worker.restricted_turn(tmp_path, {}, {}, row, api, policy, delegated=True)
    assert result["state"] == expected
    assert result["message"] == message
    assert result["next_steps"] == (message if expected == "pending_user" else "")


@pytest.mark.parametrize("approved", [False, True])
def test_game_approval_handoff_preserves_the_question(worker, tmp_path, approved):
    row = {"id": "a" * 32, "updated_at": "v2", "game_approval": approved}
    policy = {"authorization_declined": False, "authorization_pending": False, "explicitly_authorized": True}
    api = Mock()
    question = "Review the proposed change."
    api.request.return_value = {"stage": "approval", "message": question}
    result = worker.restricted_turn(tmp_path, {}, {}, row, api, policy)
    assert api.request.call_args.kwargs["body"]["approve_game"] is approved
    assert result["state"] == "pending_owner" and result["game_approval"]
    assert result["next_steps"] == question
    assert ("earlier approval" in result["message"]) is approved
    assert ("investigate the approval handoff" in result["investigation"]) is approved


@pytest.mark.parametrize("build_message", ["Updated.", "x" * 4000])
def test_approved_game_stays_isolated_and_a_decline_never_invokes_an_agent(
        worker, tmp_path, monkeypatch, build_message):
    policy = {"authorization_declined": False, "authorization_pending": False, "explicitly_authorized": True}
    row = {"id": "a" * 32, "updated_at": "v2", "game_approval": True, "game_id": "selected"}
    api = Mock()
    links = [{"label": "Play", "href": "/game"}]
    api.request.return_value = {"stage": "ready", "message": build_message, "links": links}
    monkeypatch.setattr(worker.agent, "invoke", Mock(side_effect=AssertionError("unexpected trusted agent")))
    def dispatch():
        return worker.restricted_turn(tmp_path, {}, {}, row, api, policy)
    result = dispatch()
    assert result["state"] == "closed"
    verification = "This update has no results for the requested behavior or a live play check."
    suffix = "\n\n" + verification
    if len(build_message) == 4000:
        assert result["message"] == "x" * (3999 - len(suffix)) + "…" + suffix
        assert len(result["message"]) == 4000
    else:
        assert result["message"] == build_message + suffix
    assert result["links"] == links
    assert result["changes_summary"] == "Build reported publication complete."
    assert result["investigation"] == result["rationale"] == result["changes_summary"] + " " + verification
    api.request.assert_called_once_with("/admin/bug-reports/" + row["id"] + "/build",
        method="POST", body={"version": "v2", "approve_game": True})
    policy["authorization_declined"] = True
    assert "declined" in dispatch()["message"]
    assert api.request.call_count == 1


def test_trusted_review_continues_after_limit_with_complete_history(worker, tmp_path, monkeypatch):
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    policy = {"preauthorized": True, "explicitly_authorized": False,
              "authorization_declined": False, "authorization_pending": False}
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": policy})
    invoke = Mock(return_value=worker.disposition("Checked the correction."))
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    turns = [{"id": str(i), "text": f"Turn {i}"} for i in range(129)]
    row = {"id": "a"*32, "reporter_user_id": "user", "automatic": False, "too_long": True,
           "turn_count": len(turns), "updated_at": "1", "status": "handled"}
    job = {"source": "audit", "error": None, "run": "one"}
    api = Mock(local_origin="http://127.0.0.1:8003")

    def page(path, **kwargs):
        if path == f"/admin/bug-reports/{row['id']}/agent-model?version=1":
            assert kwargs == {"method": "POST"}
            return {"token": "scoped-token"}
        after = int(path.split("after=")[1])
        return {"items": turns[after:after+16], "total": len(turns), "state": "closed"}

    api.request.side_effect = page
    saved = worker.investigate(tmp_path, {}, job, row, {}, api)
    assert saved["trusted"] and saved["result"]["too_long"] is False
    assert invoke.call_args.kwargs["security_review"] is False
    assert invoke.call_args.kwargs["model_connection"] == (
        f"http://127.0.0.1:8003/internal/feedback-agent/{row['id']}/v1", "scoped-token")
    assert json.loads((tmp_path / "evidence.json").read_text())["portal_conversation"] == turns

    policy["preauthorized"] = False
    policy["explicitly_authorized"] = True
    restricted = Mock(return_value=worker.disposition("Ready."))
    monkeypatch.setattr(worker, "restricted_turn", restricted)
    limited = worker.investigate(tmp_path, {}, job, row, {}, api)
    assert not limited["trusted"] and not limited["result"]["too_long"]
    restricted.assert_called_once()
    invoke.assert_called_once()


def test_compaction_events_do_not_interrupt_direct_reviews(worker, tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    agent = worker.agent
    content = importlib.import_module("agent_content")
    monkeypatch.setattr(content, "REFERENCE", tmp_path / "reference")
    monkeypatch.setattr(content, "_files", None)
    monkeypatch.setattr(agent.subprocess, "Popen", MagicMock())
    monkeypatch.setattr(agent.subprocess, "run", Mock())
    session = Mock()
    monkeypatch.setattr(agent, "Session", Mock(return_value=session))
    session.request.return_value = {"thread": {"id": "session"}}
    item = {"item": {"type": "contextCompaction"}}
    events = [
        {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"last": {"totalTokens": 216000}}}},
        {"method": "item/started", "params": item},
        {"method": "thread/compacted"},
        {"method": "item/completed", "params": item},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": '{"answer":"ok"}'}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
    ]
    contract = agent.schema({"answer": agent.STRING})
    with pytest.raises(RuntimeError, match="requires the VM Firebase reference"):
        agent.invoke(tmp_path, "review", contract)
    agent.subprocess.Popen.assert_not_called()
    content.install({"prompts/shared/platform.txt": "fixture"})
    session.read.side_effect = events
    assert agent.invoke(tmp_path, "review", contract) == {"answer": "ok"}
    args = agent.subprocess.Popen.call_args.args[0]
    disabled = {value for flag, value in zip(args, args[1:]) if flag == "--disable"}
    assert {"plugins", "remote_plugin"} <= disabled
    assert "MemoryMax=1200M" in args
    session.read.side_effect = events[:1] + events[4:]
    assert agent.invoke(tmp_path, "proposal", contract, security_review=True) == {"answer": "ok"}
    for event in events[1:4]:
        session.read.side_effect = [event]
        with pytest.raises(agent.CompactedReview):
            agent.invoke(tmp_path, "proposal", contract, security_review=True)


@pytest.mark.parametrize(("operation", "label"), [
    ("initialize", "CodexTimeout (session initialization)"),
    ("request", "CodexTimeout (thread startup)"),
    ("read", "CodexTimeout (turn processing)"),
    ("transport_json", "ReviewTransportJSONError"),
    ("transport_encoding", "ReviewTransportJSONError"),
    ("transport_non_object", "ReviewTransportJSONError"),
    ("result_json", "ReviewResultJSONError"),
    ("failed", "ReviewTurnIncomplete (turn failed)"),
    ("interrupted", "ReviewTurnIncomplete (turn interrupted)"),
    ("private diagnostic", "ReviewTurnIncomplete (unknown turn status)"),
    ("oversized", "ReviewResultTooLarge"),
])
def test_retry_activity_identifies_codex_failure_stage(worker, tmp_path, monkeypatch, capsys, operation, label):
    from unittest.mock import MagicMock

    agent = worker.agent
    monkeypatch.setattr(agent, "require_reference", Mock())
    monkeypatch.setattr(agent, "agent_text", Mock(return_value="fixture"))
    monkeypatch.setattr(agent.subprocess, "Popen", MagicMock())
    monkeypatch.setattr(agent.subprocess, "run", Mock())
    session = Mock()
    read_frame = agent.Session.read
    monkeypatch.setattr(agent, "Session", Mock(return_value=session))
    session.request.return_value = {"thread": {"id": "session"}}
    transport_frames = {
        "transport_json": b"private diagnostic\n",
        "transport_encoding": b'"private diagnostic\xff"\n',
        "transport_non_object": b'["private diagnostic"]\n',
    }
    if operation in transport_frames:
        session.buffer = bytearray(transport_frames[operation])
        session.read.side_effect = lambda deadline: read_frame(session, deadline)
    elif operation in {"result_json", "oversized"}:
        session.read.side_effect = [
            {"method": "item/completed", "params": {"item": {
                "type": "agentMessage", "text": "private diagnostic" * (8_000 if operation == "oversized" else 1),
            }}},
            {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        ]
    elif operation in {"failed", "interrupted", "private diagnostic"}:
        session.read.side_effect = [
            {"method": "turn/completed", "params": {"turn": {"status": operation, "error": "private diagnostic"}}},
        ]
    else:
        getattr(session, operation).side_effect = agent.CodexTimeout("private diagnostic")
    with pytest.raises((agent.CodexTimeout, agent.ReviewTransportJSONError, agent.ReviewResultJSONError,
                        agent.ReviewTurnIncomplete, agent.ReviewResultTooLarge)) as failure:
        agent.invoke(tmp_path, "review", agent.schema({"answer": agent.STRING}))

    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, "a" * 32, "one", "followup")
        job = db.execute("SELECT * FROM jobs").fetchone()
    worker.failed(tmp_path, job, "review", failure.value)

    label = f"review: {label}"
    with worker.queue.database(tmp_path) as db:
        event = db.execute("SELECT kind FROM activity ORDER BY id DESC LIMIT 1").fetchone()
        saved = db.execute("SELECT error, attempts FROM jobs").fetchone()
    assert event["kind"] == saved["error"] == label
    assert saved["attempts"] == 1
    log = capsys.readouterr().out
    assert label in log
    assert "private diagnostic" not in log


def test_concurrent_related_approvals_keep_one_decision_and_private_duplicate_history(worker):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    api = Mock()
    start = threading.Barrier(2)
    pending = []

    def post(path, method, body):
        identifier = path.split("/")[-2]
        if body["status"] == "escalated":
            pending.append({**body["feedback"], "id": identifier, "automatic": True})
        return body

    api.request.side_effect = post
    api.pages.side_effect = lambda status: iter([[], list(pending)])

    def submit(identifier, summary):
        start.wait(timeout=5)
        return worker.submit_approval(api, {"id": identifier, "automatic": True}, {
            "expected_updated_at": identifier, "status": "escalated", "resolution": "Investigated",
            "feedback": {"state": "pending_owner", "run": identifier, "message": "",
                         "approval_question": summary[:500],
                         "platform_proposal": {"kind": "bug", "major": True, "summary": summary}}})

    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(submit, "a"*32, "Retry Android public reads after cover GET 504s."),
                 pool.submit(submit, "b"*32, "Recover the Android carousel from a gateway timeout.")]
        results = [call.result() for call in calls]
    assert len(pending) == 1
    assert sorted(item["status"] for item in results) == ["escalated", "handled"]
    closed = next(item for item in results if item["status"] == "handled")
    assert pending[0]["id"] in closed["resolution"]
    assert closed["feedback"]["state"] == "closed" and closed["feedback"]["message"] == ""
    assert closed["feedback"]["run"] == closed["expected_updated_at"]
    assert all("authorization" not in item for item in results)


def test_approval_matching_respects_scope_decisions_and_game_continuations(worker):
    def automatic(identifier, summary):
        return {"id": identifier, "automatic": True, "approval_question": summary,
                "platform_proposal": {"kind": "bug", "major": True, "summary": summary}}

    left = automatic("a", "Browser Script error. (/:0:0) on startup")
    right = automatic("b", "Improve script error diagnostics when there is no stack trace")
    assert worker.same_proposal(left, right)
    assert not worker.same_proposal(left, {**right, "authorization": {"decision": "declined"}})
    assert not worker.same_proposal(left, {**right, "automatic": False})
    assert not worker.same_proposal(left, {**right, "game_id": "other"})
    assert not worker.same_proposal(left, {**right, "resume_game": True})
    assert not worker.same_proposal(left, {**right, "game_approval": True})
    assert not worker.same_proposal(left, automatic("b", "Browser Script error. (/app:20:5) on startup"))
    other = automatic("c", "Fix stale unread counts after reopening the account inbox")
    same = automatic("d", "Investigate stale unread counts after reopening account inbox.")
    assert worker.same_proposal(other, same)
    assert not worker.same_proposal(other, {**same, "platform_proposal": {**same["platform_proposal"], "kind": "feature"}})
    assert not worker.same_proposal(other, {**same, "id": "c"})


def test_trusted_game_handoff_is_durable_and_platform_review_stays_bounded(worker, tmp_path, monkeypatch):
    row = {"id": "b" * 32, "reporter_user_id": "trusted", "text": "private game request",
           "updated_at": "v1", "status": "open", "turn_count": 0, "investigation_announced": True}
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, row["id"], "first", "arrival", {"version": "v1"})
    def get_job():
        with worker.queue.database(tmp_path) as db:
            return dict(db.execute("SELECT * FROM jobs").fetchone())
    policy = {"preauthorized": True, "explicitly_authorized": False,
              "authorization_pending": False, "authorization_declined": False}
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": policy})
    repos = []
    def checkout(*args):
        repo = tmp_path / f"turn-{len(repos)}" / "course"
        repo.mkdir(parents=True)
        repos.append(repo)
        return nullcontext(repo)
    monkeypatch.setattr(worker.agent, "checkout", checkout)
    proposal = {"kind": "feature", "major": True, "summary": "Provide a generic renderer feature."}
    def invoke(repo, prompt, contract, **options):
        if contract is worker.agent.TRUSTED_REPORT:
            assert row["id"] in prompt and worker.agent.POLICY in prompt and not options["security_review"]
            assert json.loads((repo.parent / "evidence.json").read_text())["report"]["text"] == row["text"]
            return {"state": "delegate_game", "scope": "game_change", "game_id": "", "commit": "", "changes_summary": ""}
        assert contract is worker.agent.PLATFORM_PROPOSAL_REPORT and options["security_review"]
        assert contract["properties"]["game_id"]["enum"] == [""]
        assert "game_change" not in contract["properties"]["scope"]["enum"]
        assert "Leave game_id empty" in prompt
        assert "True" in prompt and str(repo.parent / "proposal.txt") in prompt
        assert json.loads((repo.parent / "proposal.txt").read_bytes()) == proposal
        assert not (repo.parent / "evidence.json").exists() and row["text"] not in prompt
        return worker.disposition("Reviewing support.", state="pending", next_steps="Verify runtime.")
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    api = Mock(local_origin="http://127.0.0.1:8003")
    def endpoint(path, **kw):
        if "/events?" in path:
            return {"state": "investigating"}
        if path == f"/admin/bug-reports/{row['id']}/agent-model?version=v1":
            assert kw == {"method": "POST"}
            return {"token": "scoped-token"}
        assert path.endswith("/build")
        assert kw["body"] == {"version": "v1", "approve_game": False, "delegate_game": True}
        return {"stage": "running"} if not getattr(endpoint, "done", False) else {"stage": "proposal", "proposal": proposal}
    api.request.side_effect = endpoint
    def attempt():
        job = get_job()
        return worker.investigate(tmp_path, {}, job, row, json.loads(job["input"]), api)
    original_due = get_job()["due"]
    clock = Mock(time=Mock(return_value=original_due), monotonic=worker.time.monotonic)
    monkeypatch.setattr(worker, "time", clock)
    assert attempt() is None
    clock.time.return_value += 10
    assert attempt() is None
    polling = get_job()
    assert json.loads(polling["input"])["delegated_by"] == "trusted"
    assert polling["due"] > original_due
    assert polling["attempts"] == 0 and polling["finished"] is None
    with worker.queue.database(tmp_path) as db:
        assert [r[0] for r in db.execute("SELECT kind FROM activity ORDER BY id")] == [
            "queued", "game delegated", "Build poll: running"]
    clock.time.return_value = original_due + 60
    assert attempt() is None
    clock.time.return_value += 10
    assert attempt() is None
    with worker.queue.database(tmp_path) as db:
        assert [tuple(r) for r in db.execute("""SELECT kind, eligible_at FROM activity
            WHERE kind LIKE 'Build poll:%' ORDER BY id""")] == [
                ("Build poll: running", original_due + 10),
                ("Build poll: still running", original_due + 70),
            ]
    assert get_job()["attempts"] == 0
    endpoint.done = True
    saved = attempt()
    assert saved["result"]["resume_game"] and saved["result"]["state"] == "pending"
    assert saved["delegated_by"] == "trusted" and len(repos) == 2
    policy["preauthorized"] = False
    api.request.side_effect = lambda *a, **kw: {"stage": "proposal", "proposal": proposal}
    revoked = attempt()
    assert revoked["result"]["state"] == "pending_owner" and "delegated_by" not in revoked
    assert "delegate_game" not in api.request.call_args.kwargs["body"] and len(repos) == 2


@pytest.mark.parametrize(("build_stage", "build_receipt", "next_step"), [
    ("ready", {"game_id": "board", "published_game_version": 7}, "Open the live game"),
    ("failed", {"game_id": "board", "published_game_version": 7}, "Open the live game"),
    ("ready", {"game_id": "board", "published_game_version": None}, "Review why Build finished without publishing"),
    ("failed", {"game_id": "board"}, "Review the Build blocker"),
])
def test_delegated_build_schedules_trusted_followup_without_repolling(
        worker, tmp_path, monkeypatch, build_stage, build_receipt, next_step):
    row = {"id": "b" * 32, "reporter_user_id": "trusted", "updated_at": "v1", "status": "open",
           "feedback_state": "investigating"}
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, row["id"], "first", "reply", {
            "version": "v1", "build_publication": {"game_id": "board", "version": 6},
        })

    def get_job():
        with worker.queue.database(tmp_path) as db:
            return dict(db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchone())

    policy = {"preauthorized": True, "explicitly_authorized": False,
              "authorization_pending": False, "authorization_declined": False}
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": policy})
    plan = "Open the live game and check that the help panel opens and closes."
    trusted = Mock(return_value={"state": "delegate_game", "next_steps": plan})
    monkeypatch.setattr(worker, "trusted_turn", trusted)
    api = Mock()
    api.get.return_value = row
    api.request.return_value = {"stage": "running"}
    monkeypatch.setattr(worker.review, "BugAPI", lambda _: api)

    worker.process(tmp_path, {}, get_job())
    poll = get_job()
    assert json.loads(poll["input"])["build_verification"] == plan
    # A restart during the two-hour migration must preserve the running Build's
    # ten-second poll and its dispatch evidence even though attempts is zero.
    with worker.queue.database(tmp_path) as db:
        worker.queue.checkpoint(db, "immediate-feedback-v1", True)
    worker.queue.release_daily_jobs(tmp_path)
    resumed = get_job()
    assert resumed["due"] == resumed["build_poll_due"] == poll["due"]
    worker.process(tmp_path, {}, resumed)
    unsampled_poll = get_job()
    pending = {**row, "updated_at": "v2", "status": "handling", "feedback_state": "pending",
               "feedback_run": poll["run"]}
    message = "Published." if build_stage == "ready" else "Validation stopped publication."
    api.request.side_effect = [{"stage": build_stage, "version": "v1", "message": message, **build_receipt}, pending]
    worker.process(tmp_path, {}, unsampled_poll)

    with worker.queue.database(tmp_path) as db:
        attempts = db.execute("""SELECT eligible_at, scheduled_by FROM activity
            WHERE kind='worker attempt started' ORDER BY id""").fetchall()
        running = db.execute("""SELECT kind FROM activity
            WHERE kind LIKE 'Build poll:%running' ORDER BY id""").fetchall()
    assert [(event["eligible_at"], event["scheduled_by"]) for event in attempts[1:]] == [
        (poll["due"], "build_running"), (unsampled_poll["due"], "build_running"),
    ]
    assert attempts[0]["scheduled_by"] is None
    assert [event["kind"] for event in running] == ["Build poll: running"]

    status = api.request.call_args.kwargs["body"]
    assert status["status"] == "handling" and status["feedback"]["state"] == "pending"
    assert next_step in status["resolution"]
    assert status["resolution"].endswith(plan)
    assert plan not in status["feedback"]["message"]
    followup = get_job()
    evidence = json.loads(followup["input"])
    assert followup["source"] == "followup"
    expected = {"version": "v2", "pending_delay": 7200}
    if build_receipt.get("published_game_version") == 7:
        assert "Build published game board version 7." in status["resolution"]
        expected["build_publication"] = {"game_id": "board", "version": 7}
    else:
        assert "publication complete" not in status["resolution"]
    assert evidence == expected
    trusted.assert_called_once()

    api.request.reset_mock()
    trusted.return_value = worker.disposition("Reviewed the Build outcome.")
    worker.investigate(tmp_path, {}, followup, pending, evidence, api)
    assert trusted.call_count == 2
    assert trusted.call_args.args[4] == expected
    api.request.assert_not_called()


@pytest.mark.parametrize("pending_retry", [False, True])
def test_platform_change_resumes_delegated_game_on_new_version(worker, tmp_path, monkeypatch, pending_retry):
    identifier = "b" * 32
    now = 1000
    monkeypatch.setattr(worker.queue.time, "time", lambda: now)
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "original", "arrival", {"version": "v1"})
        job = dict(db.execute("SELECT * FROM jobs").fetchone())
    result = {**worker.disposition("Platform capability verified."), "state": "verified",
              "commit": "a" * 40, "resume_game": True}
    if pending_retry:
        result.update(state="pending", commit="", retry_build=True, next_steps="Exercise through Build.")
    job["prepared"] = json.dumps({"result": result, "expected": "v1", "status": "handling",
                                  "delegated_by": "trusted"})
    row = {"id": identifier, "updated_at": "v2", "feedback_run": job["run"], "status": "handled",
           "feedback_state": "verified", "reporter_user_id": "trusted", "resume_game": True,
           "platform_proposal": {"kind": "feature", "major": True, "summary": "Support reusable views."}}
    if pending_retry:
        row.update(status="handling", feedback_state="pending")
    api = Mock()
    api.get.return_value = row
    monkeypatch.setattr(worker.review, "BugAPI", lambda _: api)
    monkeypatch.setattr(worker.review, "complete_authorization", Mock())
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": {
        "preauthorized": True, "authorization_pending": False, "authorization_declined": False,
        "explicitly_authorized": False}})
    worker.process(tmp_path, {}, job)
    with worker.queue.database(tmp_path) as db:
        followup = dict(db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchone())
    assert followup["source"] == "followup"
    evidence = json.loads(followup["input"])
    if pending_retry:
        assert evidence == {"version": "v2", "delegated_by": "trusted", "retry_build": True, "pending_delay": 7200}
        assert followup["due"] == now + 7200
        worker.review.complete_authorization.assert_not_called()
    else:
        assert evidence == {"version": "v2", "delegated_by": "trusted"}
        assert followup["due"] == now
        worker.review.complete_authorization.assert_called_once_with(tmp_path, {}, identifier)
    api.request.return_value = {"stage": "running"}
    assert worker.investigate(tmp_path, {}, followup, row, evidence, api) is None
    api.request.assert_called_once_with("/admin/bug-reports/" + identifier + "/build", method="POST",
                                        body={"version": "v2", "approve_game": False, "delegate_game": True})


@pytest.mark.parametrize(("phase", "tracked"), [
    ("pending", None), ("pending_verification", "d" * 40), ("pending_verification", "e" * 40),
])
@pytest.mark.parametrize(("version", "delegator", "ready"), [
    ("v1", "trusted", True), ("v1", "trusted", False), ("stale", "trusted", True), ("v1", "other", True),
])
def test_audit_rechecks_build_retry_without_losing_delegated_verification(
        worker, tmp_path, monkeypatch, phase, tracked, version, delegator, ready):
    identifier = "b" * 32
    monkeypatch.setattr(worker.time, "time", lambda: 1000)
    plan = "Open the published game and check that the help panel closes."
    row = {"id": identifier, "updated_at": "v1", "feedback_run": "previous", "status": "handling",
           "feedback_state": "pending", "reporter_user_id": "trusted", "resume_game": True,
           "platform_proposal": {"kind": "bug", "major": False, "summary": "Repair replay validation."}}
    schedule = {"pending_delay": 7200, "retry_build": True}
    if phase == "pending_verification":
        row.update(feedback_state=phase, commit="d" * 40)
        schedule = {"verification_delay": 7200, "verification_commit": tracked}
    with worker.queue.database(tmp_path) as db:
        worker.queue.enqueue(db, identifier, "follow:previous", "followup", {
            "version": version, **schedule,
            "delegated_by": delegator, "build_verification": plan,
        }, delay=3600)
        worker.queue.enqueue(db, identifier, "audit:previous", "audit", {"findings": "Recheck rollout."})
        audit = db.execute("SELECT * FROM jobs WHERE source='audit'").fetchone()
    api = Mock()
    api.get.return_value = row
    updated = {**row, "updated_at": "v2", "feedback_run": audit["run"], "feedback_state": "pending", "commit": None}
    api.request.return_value = updated
    monkeypatch.setattr(worker.review, "BugAPI", lambda _: api)
    monkeypatch.setattr(worker.review, "authorizations", lambda *_: {})
    monkeypatch.setattr(worker.review, "with_review_policy", lambda *_: {"_review_policy": {
        "preauthorized": True, "authorization_pending": False, "authorization_declined": False,
        "explicitly_authorized": False}})
    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    review = Mock(return_value=worker.disposition("Checking rollout.", state="pending",
                  next_steps="Check the prerequisite.", ready_for_build_retry=ready))
    monkeypatch.setattr(worker, "conversation_turn", review)

    worker.process(tmp_path, {}, audit)

    review.assert_called_once()
    assert plan not in review.call_args.args[1]
    assert ("correct the inherited verification phase" in review.call_args.args[1]) == (phase == "pending_verification")
    api.request.assert_called_once()
    assert api.request.call_args.args[0].endswith("/status")
    with worker.queue.database(tmp_path) as db:
        retry = db.execute("SELECT * FROM jobs WHERE event=?", ("follow:" + audit["run"],)).fetchone()
        if phase == "pending_verification":
            previous = db.execute("SELECT * FROM jobs WHERE event='follow:previous'").fetchone()
            events = [r["kind"] for r in db.execute(
                "SELECT kind FROM activity WHERE job=? ORDER BY id", (previous["seq"],))]
            replaced = version == "v1" and delegator == "trusted" and tracked == row["commit"]
            assert previous["finished"] == (1000 if replaced else None)
            assert events == (["queued", "review superseded"] if replaced else ["queued"])
            assert retry["due"] == 8200 and retry["priority"] == 5
    evidence = json.loads(retry["input"])
    assert evidence.get("retry_build", False) is ready
    if version == "stale" or delegator != "trusted" or tracked != row.get("commit"):
        assert "delegated_by" not in evidence and "build_verification" not in evidence
        return
    assert evidence["delegated_by"] == "trusted" and evidence["build_verification"] == plan
    if not ready:
        return

    api.get.return_value = updated
    api.request.reset_mock()
    api.request.side_effect = [
        {"stage": "ready", "version": "v2", "game_id": "board", "published_game_version": 7, "message": "Published."},
        {"id": identifier, "updated_at": "v3", "feedback_run": retry["run"]},
    ]
    worker.process(tmp_path, {}, retry)
    build, status = api.request.call_args_list
    assert build.args[0].endswith("/build")
    assert build.kwargs["body"] == {"version": "v2", "approve_game": False, "delegate_game": True}
    assert status.kwargs["body"]["feedback"]["state"] == "pending"
    assert status.kwargs["body"]["resolution"].endswith(plan)
    with worker.queue.database(tmp_path) as db:
        check, = db.execute("SELECT input FROM jobs WHERE finished IS NULL")
    assert json.loads(check["input"]) == {"version": "v3", "pending_delay": 7200,
                                          "build_publication": {"game_id": "board", "version": 7}}


@pytest.mark.parametrize("trusted", [False, True])
def test_website_verification_uses_platform_session(worker, tmp_path, monkeypatch, trusted):
    invoke = Mock(return_value={"state": "verified"})
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    row = {"id": "a" * 32, "reporter_user_id": "user", "updated_at": "v1"}
    api = Mock(local_origin="http://127.0.0.1:8003")
    api.request.return_value = {"token": "token", "state": "pending_verification"}
    worker.conversation_turn(tmp_path, "Review.", None, row,
                             {"source": "followup", "run": "job", "error": None}, api, False,
                             allow_delegation=trusted)
    assert api.request.call_args_list[0].args[0].endswith("/agent-model?version=v1&verification=true")
    prompt = invoke.call_args.args[1]
    assert "check only the live BuildPlay website" in prompt
    assert "Skip TestFlight" in prompt and "two hours" in prompt
    assert "Never use closed with a commit" in prompt
    assert prompt.count(worker.CLOSURE_ASSESSMENT_INSTRUCTIONS) == int(trusted)


@pytest.mark.parametrize("source", ["audit", "reply", "followup"])
@pytest.mark.parametrize(("effect", "after", "track", "accepted"), [
    ("build_or_verification_only", "Visible", True, False),
    ("unconfirmed", "Visible", True, False),
    ("player_behavior", " hidden ", True, False),
    ("player_behavior", "Visible", True, True),
    ("build_or_verification_only", "", False, True),
])
def test_trusted_verification_rechecks_inherited_revision(
        worker, tmp_path, monkeypatch, source, effect, after, track, accepted):
    from game_platform.bug_reports import changed_report

    repo = tmp_path / "course"
    repo.mkdir()
    monkeypatch.setattr(worker.agent, "checkout", lambda *_: nullcontext(repo))
    api = Mock(local_origin="http://localhost")
    api.request.return_value = {"token": "token", "state": "investigating"}
    job = {"source": source, "run": "job", "error": None}
    row: dict[str, str | None] = {
        "id": "a" * 32, "status": "handling", "updated_at": "v1", "reporter_user_id": "user",
        "feedback_state": "pending_verification", "commit": "a" * 40,
    }
    candidate = row["commit"]
    if source == "followup":
        row.update(feedback_state="pending", commit=None)
    if source == "reply":
        row = changed_report(row, {"portal_reply": "Still hidden.", "author_id": "user", "event_id": "reply-01"},
                             changed_by="reporter", now="v2")
        assert row["feedback_state"] is None and row["commit"] == "a" * 40
    policy = {"preauthorized": True, "authorization_pending": False, "authorization_declined": False}
    response = worker.disposition("Check the visible result.", state="pending_verification" if track else "pending",
                                  next_steps="Repeat the operation.", revision_effect=effect,
                                  player_result_before="Hidden" if track else "", player_result_after=after)
    if track:
        response.update(commit=candidate, scope="routine")
    invoke = Mock(return_value=response)
    monkeypatch.setattr(worker.agent, "invoke", invoke)
    verify = Mock()
    monkeypatch.setattr(worker, "verify_publication", verify)
    if accepted:
        result = worker.trusted_turn(tmp_path, {}, job, row, {}, api, policy)
        assert result["commit"] == (candidate if track else "")
        assert ("Before the revision — Hidden\nAfter the revision — Visible" in result["investigation"]) == track
        assert not {"revision_effect", "player_result_before", "player_result_after"} & result.keys()
        verify.assert_called_once()
    else:
        with pytest.raises(worker.ReviewResultError, match=worker.REVISION_EFFECT_ERROR):
            worker.trusted_turn(tmp_path, {}, job, row, {}, api, policy)
        verify.assert_not_called()
    assert invoke.call_args.args[2] is worker.agent.TRUSTED_VERIFICATION_REPORT
