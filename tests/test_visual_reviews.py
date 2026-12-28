"""Regression tests for the VM screenshot queue, without GitHub or Codex access."""
import importlib.util
import json
from pathlib import Path
import subprocess
from typing import cast
from unittest.mock import Mock

import pytest


@pytest.fixture
def review():
    path = Path(__file__).resolve().parents[1] / "scripts/visual_reviews.py"
    spec = importlib.util.spec_from_file_location("visual_reviews", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(i, event="schedule", result: str | None = "failure", **extra):
    return dict(id=i, head_sha="a"*40, run_attempt=1, event=event, conclusion=result,
                status="completed" if result else "in_progress", display_title="trial") | extra


def queue():
    return {"seen": [], "open": [], "history": []}


def test_all_scheduled_failures_survive_later_success_and_legacy_launch(review, tmp_path):
    old = tmp_path / "attempted"
    old.mkdir()
    (old / "visual-12-1").touch()
    runs = [run(15, "workflow_dispatch"), run(14, result="success"), run(13), run(12)]
    q = queue()
    for _ in range(2):
        review.discover(q, review.SITE, runs, tmp_path, None)
    assert [r["id"] for r in q["open"]] == [12, 13]
    assert q["latest_success"]["id"] == 14


@pytest.mark.parametrize("workflow", ["site-visual.yml", "chat-visual.yml"])
def test_scheduled_rerun_keeps_earlier_failure(review, tmp_path, workflow):
    first = run(16)
    rerun = run(16, result="success", run_attempt=2)
    api = Mock(return_value=first)
    q = queue()
    for _ in range(2):
        review.discover(q, workflow, [rerun], tmp_path, api)
    assert q["open"] == [review.record(first)]
    assert q["latest_success"] == review.record(rerun)
    api.assert_called_once_with("actions/runs/16/attempts/1")


def test_superseded_gate_attempts_and_device_timeouts(review, tmp_path):
    q = queue()
    old = tmp_path / "attempted"
    old.mkdir()
    (old / "11-1").write_text("Inspected and fixed")
    (old / "12-1").touch()
    api = Mock(side_effect=lambda path, **kw: {"jobs": [] if "/10/" in path else
               [{"name": "Visual expectations", "conclusion": "failure"}]})
    runs = [run(14, "push", "success"), run(13, "push", "cancelled"), run(12, "push"),
            run(11, "push"), run(10, "push", "cancelled"), run(9, "workflow_dispatch")]
    for _ in range(2):
        review.discover(q, review.GATE, runs, tmp_path, api)
    assert [r["id"] for r in q["open"]] == [12, 13]
    assert api.call_count == 4
    review.discover(q, review.GATE, [run(12, "push", run_attempt=2)], tmp_path, api)
    assert q["open"][-1]["attempt"] == 2
    assert review.GUIDES[review.GATE] == review.agent_text("ops/visual")
    assert len(set(review.GUIDES.values())) == 3


def pending(review, ready=True):
    q = queue()
    review.enqueue(q, run(1))
    q.update(report={"fixes": "fixed"}, check={"token": "abc", "revision": "a"*40,
                                               "ready": ready, "count": 1, "started": 1})
    return q


def test_waits_for_next_full_audit_and_tracks_its_attempt(review, tmp_path, monkeypatch):
    q = pending(review)
    monkeypatch.setattr(review.subprocess, "run", Mock(side_effect=AssertionError("Unexpected dispatch")))
    smoke = run(5, "workflow_dispatch", "success")
    cancelled = run(4, result="cancelled", created_at="1970-01-01T00:00:10Z")
    old = run(3, result="success", created_at="1970-01-01T00:00:00Z")
    actual = run(2, result=None, created_at="1970-01-01T00:00:10Z")
    review.verify(q, review.SITE, [smoke, cancelled, old], tmp_path, None)
    assert "run" not in q["check"]
    review.verify(q, review.SITE, [smoke, cancelled, old, actual], tmp_path, None)
    assert q["check"]["run"]["id"] == 2 and q["open"]
    api = Mock(return_value=dict(actual, status="completed", conclusion="failure"))
    review.verify(q, review.SITE, [], tmp_path, api)
    api.assert_called_once_with("actions/runs/2/attempts/1")
    assert [r["id"] for r in q["open"]] == [1, 2]
    assert "check" not in q and not q["history"]


@pytest.mark.parametrize("workflow", ["site-visual.yml", "chat-visual.yml"])
@pytest.mark.parametrize("first_result,rerun_result", [("success", None), ("failure", "success")])
def test_scheduled_verification_uses_full_attempt_even_when_rerun_is_listed(
        review, tmp_path, monkeypatch, workflow, first_result, rerun_result):
    q = pending(review)
    monkeypatch.setattr(review, "includes", lambda *args: True)
    first = run(2, result=first_result, created_at="1970-01-01T00:00:10Z")
    rerun = run(2, result=rerun_result, created_at=first["created_at"], run_attempt=2)
    api = Mock(return_value=first)

    review.verify(q, workflow, [rerun], tmp_path, api)

    api.assert_called_once_with("actions/runs/2/attempts/1")
    last_check = cast(object, q.get("last_check"))
    assert isinstance(last_check, dict)
    assert last_check.get("run") == review.record(first)
    assert last_check.get("result") == first_result
    assert "check" not in q
    if first_result == "success":
        assert len(q["history"]) == 1 and not q["open"]
    else:
        assert q["open"][-1] == review.record(first) and not q["history"]


@pytest.mark.parametrize("ready,new_failure,ancestor,closed", [
    (True, False, True, True), (False, False, True, False),
    (True, True, True, False), (True, False, False, False)])
def test_only_a_verified_complete_review_closes(review, tmp_path, monkeypatch, ready, new_failure, ancestor, closed):
    q = pending(review, ready)
    if new_failure:
        review.enqueue(q, run(3))
    monkeypatch.setattr(review, "includes", lambda *args: ancestor)
    monkeypatch.setattr(review, "git", Mock())
    actual = run(2, result="success", created_at="1970-01-01T00:00:10Z")
    review.verify(q, review.CHAT, [actual], tmp_path, None)
    assert bool(q["history"]) == closed
    assert bool(q["open"]) != closed


def test_ci_checks_the_visual_job_on_descendant_after_cancellation(review, tmp_path, monkeypatch):
    q = pending(review)
    monkeypatch.setattr(review, "includes", lambda *args: True)
    runs = [run(3, "push", "failure", head_sha="b"*40), run(2, "push", "cancelled")]
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "success"}]})
    review.verify(q, review.GATE, runs, tmp_path, api)
    assert q["history"][0]["check"]["run"]["id"] == 3


@pytest.mark.parametrize("result", ["failure", "timed_out"])
def test_blocked_web_release_reopens_waiting_review_once(review, tmp_path, result):
    q = pending(review)
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": result}]})
    blocked = run(2, "push")
    review.discover(q, review.GATE, [blocked], tmp_path, api)
    assert "check" not in q and q["due"] == 0
    assert q["last_check"]["revision"] == "a" * 40
    assert [r["id"] for r in q["open"]] == [1, 2] and not q["history"]
    assert review.url(q["open"][-1]) in q["notice"]

    # A second scan and a green web gate cannot clear a pending device review.
    q["check"] = pending(review)["check"]
    api.return_value["jobs"][0]["conclusion"] = "success"
    review.discover(q, review.GATE, [run(3, "push", "success"), blocked], tmp_path, api)
    assert q["check"] and len(q["open"]) == 2 and not q["history"]


def test_recheck_waits_past_reviewed_attempt_for_new_deployment(review, tmp_path, monkeypatch):
    q = pending(review, ready=False)
    monkeypatch.setattr(review.time, "time", lambda: 60)
    monkeypatch.setattr(review, "includes", lambda *args: True)
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "success"}]})
    runs = [run(1, "workflow_dispatch", "success", post_release=True),
            run(0, "workflow_dispatch", "success", post_release=True)]
    review.verify(q, review.GATE, runs, tmp_path, api)
    api.assert_not_called()
    assert "check" in q and "last_check" not in q

    runs.insert(0, run(2, "workflow_dispatch", "success", post_release=True, head_sha="b"*40))
    review.verify(q, review.GATE, runs, tmp_path, api)
    assert q["last_check"]["run"]["id"] == 2
    assert q["open"] and not q["history"]


def test_recheck_investigates_new_attempt_even_when_workflow_green(review, tmp_path):
    q = pending(review, ready=False)
    latest = run(1, "workflow_dispatch", "success", post_release=True, run_attempt=2)
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "failure"}]})
    review.discover(q, review.GATE, [latest], tmp_path, api)
    review.verify(q, review.GATE, [latest], tmp_path, api)
    assert q["last_check"]["result"] == "failure"
    assert [item["attempt"] for item in q["open"]] == [1, 2]
    assert not q["history"]


def test_queued_rerun_does_not_hide_unseen_deployed_failure(review, tmp_path):
    deployed = "b" * 40
    title = "VM screenshots " + deployed
    first = run(7, "workflow_dispatch", display_title=title)
    latest, = review.release_runs([dict(first, run_attempt=2, status="queued", conclusion=None)])
    api = Mock(return_value=first)
    q = queue()
    review.discover(q, review.GATE, [latest], tmp_path, api)
    assert q["open"] == [{"id": 7, "attempt": 1, "sha": deployed, "result": "failure"}]
    api.assert_called_once_with("actions/runs/7/attempts/1")
    api.reset_mock()
    review.discover(q, review.GATE, [latest], tmp_path, api)
    api.assert_not_called()


def test_release_startup_failure_reaches_review_without_visual_jobs(review, tmp_path):
    q = queue()
    failed = run(7, "workflow_dispatch", "startup_failure", post_release=True)
    api = Mock(side_effect=AssertionError("Workflow failure needs no job lookup"))

    review.discover(q, review.GATE, [failed], tmp_path, api)
    review.discover(q, review.GATE, [failed], tmp_path, api)
    assert q["open"] == [review.record(failed)]
    api.assert_not_called()


def test_successful_deployed_rerun_does_not_certify_full_audit(review, tmp_path, monkeypatch):
    q = pending(review)
    monkeypatch.setattr(review.time, "time", lambda: 60)
    monkeypatch.setattr(review, "includes", lambda *args: True)
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "success"}]})
    older = run(1, "workflow_dispatch", "success", post_release=True)
    rerun = run(2, "workflow_dispatch", "success", post_release=True, run_attempt=2)
    review.verify(q, review.GATE, [rerun, older], tmp_path, api)
    assert q["check"] and not q["history"]
    api.assert_not_called()

    fresh = run(3, "workflow_dispatch", "success", post_release=True)
    review.verify(q, review.GATE, [fresh, rerun, older], tmp_path, api)
    assert q["history"][0]["check"]["run"]["id"] == 3
    assert not q["open"]


def test_worker_report_requires_pushed_clean_checkout(review, monkeypatch):
    q = queue()
    result = dict(status="verify", bugs="clipping", fixes="layout", open="", revision="a"*40)
    monkeypatch.setattr(review, "includes", lambda *args: True)
    monkeypatch.setattr(review, "git", Mock(side_effect=["", "a"*40, "dirty", "", "a"*40, ""]))
    for bad in ({}, dict(result, open="unresolved"), result):
        with pytest.raises(ValueError):
            review.accept_result(q, bad, None)
        assert "check" not in q
    review.accept_result(q, result, None)
    check = q.get("check")
    assert isinstance(check, dict) and check["ready"] and not q["history"]


def test_timeout_preserves_work_and_resumes_one_worker_per_tick(review, tmp_path, monkeypatch):
    monkeypatch.setattr(review, "git", Mock())
    api = lambda path, **kw: {"workflow_runs": [run(1)] if review.SITE in path else []}
    session = "abcd1234-5678-1234-1234-123456789012"
    folder = tmp_path / "reviews/site-visual"
    def timeout(directory, q, workflow, workspace):
        q["worker_log"] = "log"
        (directory / "log").write_text("session id: " + session)
        (directory / "progress.md").write_text("remaining groups")
        raise subprocess.TimeoutExpired("codex", 60)
    monkeypatch.setattr(review, "reviewer", timeout)
    review.tick(tmp_path, tmp_path, api)
    q = json.loads((folder / "queue.json").read_text())
    assert q["session"] == session and q["open"]
    assert "TimeoutExpired" in (tmp_path / "reviews/summary.md").read_text()
    worker = Mock()
    monkeypatch.setattr(review, "reviewer", worker)
    review.tick(tmp_path, tmp_path, api)
    worker.assert_not_called()
    monkeypatch.setattr(review.time, "time", lambda: q["due"] + 1)
    review.tick(tmp_path, tmp_path, api)
    worker.assert_called_once()
    assert worker.call_args.args[1]["session"] == session
    assert (folder / "progress.md").read_text() == "remaining groups"


def test_nonblocking_diffs_still_reach_the_agent_once(review, tmp_path):
    q = queue()
    jobs = [{"name": "Visual expectations", "conclusion": "success"},
            {"name": "compare / compare (phone)", "conclusion": "success", "steps": [
                {"name": "Report-only screenshot differences", "conclusion": "success"}]}]
    api = Mock(return_value={"jobs": jobs})
    successful = run(25, "push", "success")
    for _ in range(2):
        review.discover(q, review.GATE, [successful], tmp_path, api)
    assert [item["id"] for item in q["open"]] == [25]
    assert review.gate_result(api, successful) == "success"
    jobs[1]["steps"][0]["conclusion"] = "skipped"
    review.discover(q, review.GATE, [run(26, "push", "success")], tmp_path, api)
    assert len(q["open"]) == 1


def test_release_warning_uses_deployed_commit_even_if_main_advanced(review, tmp_path):
    q = queue()
    sha = "b" * 40
    runs = list(review.release_runs([
        run(22, "workflow_dispatch", "success", display_title="VM screenshots " + sha),
        run(21, "workflow_dispatch", "success", display_title="unrelated"),
    ]))
    api = Mock(return_value={"jobs": [
        {"name": "Visual expectations", "conclusion": "success"},
        {"name": "compare", "conclusion": "success", "steps": [
            {"name": "Post-release visual warning", "conclusion": "success"},
        ]},
    ]})
    review.discover(q, review.GATE, runs, tmp_path, api)
    assert [(r["id"], r["sha"]) for r in q["open"]] == [(22, sha)]
    assert review.gate_result(api, runs[0]) == "failure"


def test_reviewed_advisory_cannot_certify_a_full_release(review, tmp_path, monkeypatch):
    released = run(1, "workflow_dispatch", "success", post_release=True)
    clean = run(2, "workflow_dispatch", "success", post_release=True)
    jobs = [{"name": "Visual expectations", "conclusion": "success"}]
    api = Mock(side_effect=[{"jobs": jobs + [
        {"name": "compare / compare (phone)", "conclusion": "success", "steps": [
            {"name": "Report-only screenshot differences", "conclusion": "success"},
        ]},
    ]}, {"jobs": jobs}])
    monkeypatch.setattr(review, "includes", lambda *args: True)
    q = pending(review)
    review.verify(q, review.GATE, [released], tmp_path, api)
    last_check = cast(object, q.get("last_check"))
    assert isinstance(last_check, dict) and last_check["result"] == "advisory"
    assert len(q["open"]) == 1 and not q["history"]

    q["check"] = pending(review)["check"]
    review.verify(q, review.GATE, [clean, released], tmp_path, api)
    assert q["history"][0]["check"]["run"]["id"] == 2
    assert not q["open"]


@pytest.mark.parametrize("descendant,started,expected", [
    (True, False, [3]), (False, False, [1, 3]), (True, True, [1, 3]),
])
def test_only_replaced_unstarted_deployments_skip_review(
        review, tmp_path, monkeypatch, descendant, started, expected):
    q = queue()
    runs = list(review.release_runs([
        run(4, "workflow_dispatch", None, display_title="Screenshot benchmark " + "d"*40),
        run(3, "workflow_dispatch", "cancelled", display_title="VM screenshots " + "c"*40),
        run(2, "workflow_dispatch", None, display_title="VM screenshots " + "b"*40),
        run(1, "workflow_dispatch", "cancelled", display_title="VM screenshots " + "a"*40),
    ]))
    monkeypatch.setattr(review, "includes", lambda cwd, old, new:
                        descendant and old == "a"*40 and new == "b"*40)
    api = Mock(return_value={"jobs": [{"conclusion": "success"}] if started else []})
    for _ in range(2):
        review.discover(q, review.GATE, runs, tmp_path, api, workspace=tmp_path)
    assert [item["id"] for item in q["open"]] == expected
    assert api.call_count == 2
