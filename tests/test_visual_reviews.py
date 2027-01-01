"""Regression tests for the VM screenshot queue, without GitHub or Codex access."""
import importlib.util
import json
from pathlib import Path
import subprocess
from typing import Any, cast
from unittest.mock import MagicMock, Mock

import pytest


@pytest.fixture
def review():
    path = Path(__file__).resolve().parents[1] / "scripts/visual_reviews.py"
    spec = importlib.util.spec_from_file_location("visual_reviews", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fetch_objects_uses_a_screenshot_only_tracking_ref(review, tmp_path, monkeypatch):
    fetch = Mock()
    monkeypatch.setattr(review, "git", fetch)

    review.fetch_objects(tmp_path)

    fetch.assert_called_once_with(
        tmp_path, "fetch", "--quiet", "--no-tags", "--refmap=", "--no-write-fetch-head",
        "origin", "refs/heads/main:refs/ci-health/screenshots-main",
    )


def run(i, event="schedule", result: str | None = "failure", **extra):
    return dict(id=i, head_sha="a"*40, run_attempt=1, event=event, conclusion=result,
                status="completed" if result else "in_progress", display_title="trial") | extra


def queue() -> dict[str, Any]:
    return {"seen": [], "open": [], "history": []}


@pytest.mark.parametrize("status", [0, 1])
def test_review_worker_cleans_artifact_scratch_on_exit(review, tmp_path, monkeypatch, status):
    folder = tmp_path / "review"
    checkout = folder / "course"
    checkout.mkdir(parents=True)
    journal = folder / "progress.md"
    journal.write_text("earlier findings")
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setattr(review, "review_scratch_parent", lambda: runtime)
    monkeypatch.setattr(review, "require_reference", Mock())
    monkeypatch.setattr(review, "agent_text", Mock(return_value="Review evidence."))
    accepted = Mock()
    monkeypatch.setattr(review, "accept_result", accepted)
    worker = Mock()
    worker.__enter__ = Mock(return_value=worker)
    worker.__exit__ = Mock(return_value=False)
    worker.wait.return_value = status

    def launch(args, *, env, **kwargs):
        scratch = Path(env["TMPDIR"])
        assert scratch.parent == runtime
        assert str(scratch) in args[-1]
        assert "resume" in args
        (scratch / "captures.zip").touch()
        if status == 0:
            (folder / "result.json").write_text("{}")
        return worker

    monkeypatch.setattr(review.subprocess, "Popen", launch)
    q = queue() | {"open": [{"id": 10, "attempt": 1, "sha": "a" * 40}], "session": "prior-session"}
    if status == 0:
        review.reviewer(folder, q, review.SITE, checkout)
        accepted.assert_called_once_with(q, {}, checkout)
    else:
        with pytest.raises(subprocess.CalledProcessError):
            review.reviewer(folder, q, review.SITE, checkout)
        accepted.assert_not_called()
    assert list(runtime.iterdir()) == []
    assert journal.read_text() == "earlier findings"


@pytest.mark.parametrize("workflow", ["site-visual.yml", "chat-visual.yml"])
def test_latest_scheduled_audit_replaces_older_work(review, workflow):
    q = queue()
    review.discover(q, workflow, [run(12), run(11)], None)
    assert q["open"] == [review.record(run(12))]
    latest = run(14, result="success")
    for _ in range(2):
        review.discover(q, workflow, [run(15, "workflow_dispatch"), latest, run(13)], None)
    assert q["open"] == [review.record(latest)]
    assert q["latest_success"] == review.record(latest)


@pytest.mark.parametrize("workflow", ["site-visual.yml", "chat-visual.yml", "ci.yml"])
def test_queued_rerun_of_clean_captures_does_not_reopen_an_older_failure(review, workflow):
    q = queue()
    deployed = workflow == review.GATE
    event = "workflow_dispatch" if deployed else "schedule"
    older = run(11, event, post_release=deployed)
    clean = run(12, event, "success", post_release=deployed)
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "success"}]})
    review.discover(q, workflow, [clean, older], api)
    queued = run(12, event, None, post_release=deployed, run_attempt=2, status="queued")
    review.discover(q, workflow, [queued, older], api)
    assert q["open"] == []
    assert q["latest_review"] == review.record(clean)

    failed = dict(queued, status="completed", conclusion="failure")
    review.discover(q, workflow, [failed, older], api)
    assert q["open"] == [review.record(failed)]


def test_migration_preserves_verification_and_drops_historical_work(review):
    q = pending(review)
    q["open"].append(review.record(run(2)))
    q["check"]["count"] = 2
    q["session"] = "old review"
    review.coalesce(q)
    assert q["open"] == [review.record(run(2))]
    assert q["check"]["count"] == 1
    assert "session" not in q
    review.enqueue(q, run(3))
    assert q["open"] == [review.record(run(3))]
    assert "check" not in q and "superseded" in q["last_check"]["result"]
    review.enqueue(q, run(2))
    assert q["open"] == [review.record(run(3))]


def pending(review, ready=True, *, source=None):
    q = queue()
    if source is None:
        source = run(1)
    review.enqueue(q, source)
    q.update(report={"fixes": "fixed"}, check={"token": "abc", "revision": source["head_sha"],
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
    assert [r["id"] for r in q["open"]] == [2]
    assert "check" not in q and not q["history"]


def test_cancelled_tracked_audit_does_not_replace_the_review_under_verification(review, tmp_path, monkeypatch):
    q = pending(review)
    monkeypatch.setattr(review, "includes", lambda *args: True)
    audit = run(2, result=None, created_at="1970-01-01T00:00:10Z")
    review.verify(q, review.SITE, [audit], tmp_path, None)
    assert q["check"]["run"] == review.record(audit)
    cancelled = dict(audit, status="completed", conclusion="cancelled")
    review.verify(q, review.SITE, [cancelled], tmp_path, None)
    assert q["open"] == [review.record(run(1))]
    assert "run" not in q["check"] and not q["history"]
    fresh = run(3, result="success", created_at="1970-01-02T00:00:10Z")
    review.verify(q, review.SITE, [fresh, cancelled], tmp_path, None)
    assert q["history"][0]["check"]["run"] == review.record(fresh)
    assert not q["open"]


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
    review.discover(q, review.GATE, [blocked], api)
    assert "check" not in q and q["due"] == 0
    assert q["last_check"]["revision"] == "a" * 40
    assert [r["id"] for r in q["open"]] == [2] and not q["history"]

    # A second scan and a green web gate cannot clear a pending device review.
    q["check"] = pending(review)["check"]
    api.return_value["jobs"][0]["conclusion"] = "success"
    review.discover(q, review.GATE, [run(3, "push", "success"), blocked], api)
    assert q["check"] and len(q["open"]) == 1 and not q["history"]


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
    review.discover(q, review.GATE, [latest], api)
    review.verify(q, review.GATE, [latest], tmp_path, api)
    assert q["last_check"]["result"] == "superseded by newer screenshot evidence"
    assert [item["attempt"] for item in q["open"]] == [2]
    assert not q["history"]


@pytest.mark.parametrize("result", ["success", "failure"])
def test_blocked_recheck_uses_matching_benchmark_only_as_evidence(review, tmp_path, monkeypatch, result):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    monkeypatch.setattr(review.time, "time", lambda: 60)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    blocked = run(1, "push")
    q = pending(review, ready=False, source=blocked)
    review.save(folder, q)
    title = "Screenshot benchmark " + blocked["head_sha"]
    # A newer workflow ref can capture an older checkout specified in the title.
    benchmark = run(5, "workflow_dispatch", result, display_title=title, head_sha="b"*40)
    audits = [benchmark, dict(benchmark, id=4)]
    runs = {review.GATE: [blocked], review.RELEASE: audits}

    def api(path, **kwargs):
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((folder / "queue.json").read_text())

    q = poll()
    assert "check" not in q and not q["history"] and q["due"] == 0
    assert q["latest_review"] == review.record(blocked)
    evidence = review.record(dict(benchmark, head_sha=blocked["head_sha"]))
    assert q["open"] == [dict(review.record(blocked), benchmark=evidence)]
    assert review.url(evidence) in (folder.parent / "summary.md").read_text()
    assert not list(review.release_runs(audits))

    # Neither the same diagnostic nor an older one should reopen a recheck.
    q["check"] = pending(review, ready=False, source=blocked)["check"]
    review.save(folder, q)
    assert poll()["check"] == q["check"]
    # A deployment must still reach verification even with a lower run ID.
    deployment = run(3, "workflow_dispatch", "success", post_release=True)
    jobs = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "success"}]})
    review.verify(q, review.GATE, [deployment], tmp_path, jobs)
    assert q["last_check"]["run"] == review.record(deployment)
    assert q["last_check"]["result"] == "success"
    assert q["open"] and not q["history"]


def test_superseded_push_keeps_its_diagnostic_in_the_review_list(review, tmp_path, monkeypatch):
    blocked = run(1, "push", run_attempt=2)
    q = pending(review, ready=False, source=blocked)
    benchmark = run(2, "workflow_dispatch", "success", head_sha="b"*40,
                    display_title="Screenshot benchmark " + blocked["head_sha"])
    review.discover_benchmark(q, [blocked], [benchmark])
    review.enqueue(q, run(3, "push", head_sha="c"*40))
    latest = run(4, "push", head_sha="d"*40)
    review.enqueue(q, latest)

    checkout = tmp_path / "course"
    checkout.mkdir()
    monkeypatch.setattr(review, "require_reference", Mock())
    monkeypatch.setattr(review, "agent_text", Mock(return_value=""))

    def finish_batch(*, timeout):
        result = dict(status="continue", bugs="", fixes="", open="inspect devices", revision=latest["head_sha"])
        (tmp_path / "result.json").write_text(json.dumps(result))
        return 0

    worker = MagicMock()
    worker.return_value.__enter__.return_value.wait.side_effect = finish_batch
    monkeypatch.setattr(review.subprocess, "Popen", worker)
    review.reviewer(tmp_path, q, review.GATE, checkout)
    review.summary(tmp_path, {review.GATE: q})

    assert review.DEVICE_WAIT in worker.call_args.args[0][-1]
    original, following = q["earlier_web"]
    diagnostic = original["benchmark"]
    for text in (worker.call_args.args[0][-1], (tmp_path / "summary.md").read_text()):
        assert text.index(review.url(original)) < text.index(review.url(diagnostic)) < text.index(review.url(following))
        assert review.url(diagnostic) + " " + blocked["head_sha"] in text
        assert benchmark["head_sha"] not in text
    assert q["open"] == [review.record(latest)]
    assert "check" not in q and not q["history"]


def test_recheck_recovers_diagnostic_omitted_by_an_older_monitor(review, tmp_path, monkeypatch):
    q = pending(review, ready=False, source=run(5, "push"))
    report = dict(status="recheck", bugs="", fixes="", open="need device evidence", revision="a"*40)
    q["report"] = report
    diagnostic = review.record(run(2, "workflow_dispatch", "success"))
    blocked = dict(review.record(run(1, "push")), benchmark=diagnostic)
    q["last_web_review"] = [blocked, review.record(run(3, "push"))]
    check = q["check"].copy()

    review.coalesce(q)
    assert q["earlier_web"] == [blocked]
    newer = review.record(run(4, "push"))
    q["earlier_web"] = [newer]
    for _ in range(2):
        review.coalesce(q)
        assert q["earlier_web"] == [blocked, newer]
        assert q["check"] == check and q["open"] == [review.record(run(5, "push"))]
    evidence = "\n".join(review.earlier_web_evidence(q))
    assert (evidence.index(review.url(blocked)) < evidence.index(review.url(diagnostic))
            < evidence.index(review.url(newer)))

    q["last_check"] = q.pop("check")
    review.accept_result(q, dict(report, status="continue"), tmp_path)
    review.coalesce(q)
    assert q["earlier_web"] == [blocked, newer]
    monkeypatch.setattr(review, "git", Mock(side_effect=["", "a"*40, ""]))
    monkeypatch.setattr(review, "includes", lambda *args: True)
    review.accept_result(q, report, tmp_path)
    review.coalesce(q)
    assert "earlier_web" not in q and q["last_web_review"][0]["benchmark"] == diagnostic
    assert not q["check"]["ready"] and not q["history"]


def test_benchmark_cannot_supersede_verification_or_a_newer_push(review):
    blocked = run(1, "push")
    benchmark = run(2, "workflow_dispatch", "success",
                    display_title="Screenshot benchmark " + blocked["head_sha"])
    q = pending(review, source=blocked)
    review.discover_benchmark(q, [blocked], [benchmark])
    assert q["check"]["ready"]
    q["check"]["ready"] = False
    review.discover_benchmark(q, [run(3, "push", "success"), blocked], [benchmark])
    review.discover_benchmark(q, [blocked], [
        dict(benchmark, display_title="Screenshot benchmark " + "b"*40),
        dict(benchmark, status="in_progress", conclusion=None),
        dict(benchmark, conclusion="cancelled"),
        dict(benchmark, run_attempt=2),
        dict(benchmark, event="push"),
    ])
    assert "check" in q and q["open"] == [review.record(blocked)]
    q["check"]["run"] = review.record(run(4, "workflow_dispatch", None))
    review.discover_benchmark(q, [blocked], [benchmark])
    assert q["check"]["run"]["id"] == 4


def test_queued_rerun_leaves_latest_finished_deployment_in_place(review):
    q = queue()
    first = run(7, "workflow_dispatch", post_release=True)
    review.discover(q, review.GATE, [first], None)
    queued = dict(first, run_attempt=2, status="queued", conclusion=None)
    review.discover(q, review.GATE, [queued], None)
    assert q["open"] == [review.record(first)]


def test_release_startup_failure_reaches_review_without_visual_jobs(review, tmp_path):
    q = queue()
    failed = run(7, "workflow_dispatch", "startup_failure", post_release=True)
    api = Mock(side_effect=AssertionError("Workflow failure needs no job lookup"))

    review.discover(q, review.GATE, [failed], api)
    review.discover(q, review.GATE, [failed], api)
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
        review.discover(q, review.GATE, [successful], api)
    assert [item["id"] for item in q["open"]] == [25]
    assert review.gate_result(api, successful) == "success"
    jobs[1]["steps"][0]["conclusion"] = "skipped"
    review.discover(q, review.GATE, [run(26, "push", "success")], api)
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
    review.discover(q, review.GATE, runs, api)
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


def test_unstarted_deployments_do_not_replace_latest_finished_evidence(review):
    q = queue()
    runs = [
        run(4, "workflow_dispatch", "cancelled", post_release=True),
        run(3, "workflow_dispatch", None, post_release=True),
        run(2, "workflow_dispatch", "failure", post_release=True),
        run(1, "workflow_dispatch", "failure", post_release=True),
    ]
    api = Mock(return_value={"jobs": []})
    for _ in range(2):
        review.discover(q, review.GATE, runs, api)
    assert q["open"] == [review.record(runs[2])]
    api.assert_called_once()


def test_late_device_warning_survives_newer_web_pushes_until_inspected(review, tmp_path, monkeypatch):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    monkeypatch.setattr(review.time, "time", lambda: 60)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    q = pending(review)
    push = run(5, "push")
    q["open"] = [review.record(push)]
    q["latest_review"] = review.record(push)
    q["seen"].append("5-1")
    review.save(folder, q)
    deployed = run(4, "workflow_dispatch", "success", display_title="VM screenshots " + "b"*40)
    older = dict(deployed, id=2)
    runs = {review.GATE: [push], review.RELEASE: [older, deployed]}

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            assert path == "actions/runs/4/attempts/1/jobs"
            return {"jobs": [{"name": "Visual expectations", "conclusion": "success"},
                             {"name": "chat / device (iphone)", "conclusion": "failure"}]}
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    review.tick(tmp_path, tmp_path, api, poll_only=True)
    state = json.loads((folder / "queue.json").read_text())
    assert state["open"] == q["open"] and state["latest_review"] == q["latest_review"]
    assert "check" not in state and not state["history"]
    assert state["late_release"]["sha"] == "b"*40 and "4-1" not in state["seen"]
    assert review.url(state["late_release"]) in (folder.parent / "summary.md").read_text()

    report = dict(status="continue", bugs="WebKit", fixes="", open="inspect devices", revision="a"*40)
    review.accept_result(state, report, tmp_path)
    review.enqueue(state, run(6, "push"))
    report.update(status="recheck", open="need fresh deployment")
    with pytest.raises(ValueError, match="Missing report"):
        review.accept_result(state, report, tmp_path)
    assert state["late_release"]["id"] == 4
    monkeypatch.setattr(review, "git", Mock(side_effect=["", "a"*40, ""]))
    report["bugs"] = "4/1 failed iPhone keyboard edit"
    review.accept_result(state, report, tmp_path)
    assert state["open"][0]["id"] == 6 and state["seen"].count("4-1") == 1
    assert not state["check"]["ready"] and not state["history"]
    review.gate_evidence(state, [run(6, "push")], list(review.release_runs([deployed])), tmp_path, None)
    assert "late_release" not in state and "check" in state


@pytest.mark.parametrize("device_result", ["success", "failure"])
@pytest.mark.parametrize("first", ["web", "devices", "together"])
def test_daily_dispatch_of_older_source_cannot_replace_newer_web_failure(
        review, tmp_path, monkeypatch, device_result, first):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    built, pushed = "b" * 40, "c" * 40
    monkeypatch.setattr(review, "includes", lambda _, older, newer: (older, newer) == (built, pushed))
    push = run(5, "push", head_sha=pushed)
    daily = run(6, "workflow_dispatch", device_result, head_sha=pushed,
                display_title="Daily screenshots " + built)
    runs = {review.GATE: [push], review.RELEASE: [daily]}

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            result = "failure" if path.startswith("actions/runs/5/") else "success"
            return {"jobs": [{"name": "Visual expectations", "conclusion": result}]}
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    if first != "together":
        pending_run = push if first == "devices" else daily
        pending_run.update(status="in_progress", conclusion=None)
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        pending_run.update(status="completed", conclusion="failure" if first == "devices" else device_result)
    for poll in range(3):
        if poll == 2:
            # The push query covers one day less than the device query.
            runs[review.GATE].clear()
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        state = json.loads((tmp_path / "reviews/ci/queue.json").read_text())
        assert state["open"] == [review.record(push)]
        assert state["latest_review"] == review.record(push) and not state["history"]
        if device_result == "failure":
            assert state["late_release"] == review.record(dict(daily, head_sha=built))
            assert "6-1" not in state["seen"]
        else:
            assert "late_release" not in state and state["seen"].count("6-1") == 1

    # A subsequent full capture of the push itself can replace the pending review.
    fresh = dict(daily, id=7, display_title="Daily screenshots " + pushed)
    runs[review.RELEASE].insert(0, fresh)
    review.tick(tmp_path, tmp_path, api, poll_only=True)
    state = json.loads((tmp_path / "reviews/ci/queue.json").read_text())
    assert state["open"] == [review.record(fresh)]


@pytest.mark.parametrize("ready", [True, False])
def test_older_daily_capture_does_not_hide_running_verification(review, tmp_path, monkeypatch, ready):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    revision = "c" * 40
    push = run(5, "push", head_sha=revision)
    stale = run(6, "workflow_dispatch", "success", display_title="Daily screenshots " + "b" * 40)
    fresh = run(7, "workflow_dispatch", None, head_sha=revision, display_title="Daily screenshots " + revision)
    benchmark = run(8, "workflow_dispatch", "success", display_title="Screenshot benchmark " + revision)
    runs = {review.GATE: [push], review.RELEASE: [stale]}
    folder = tmp_path / "reviews/ci"

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            result = "failure" if path.startswith("actions/runs/5/") else "success"
            return {"jobs": [{"name": "Visual expectations", "conclusion": result}]}
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((folder / "queue.json").read_text())

    state = poll()
    monkeypatch.setattr(review, "git", Mock(side_effect=["", revision, ""]))
    review.accept_result(state, dict(status="verify" if ready else "recheck", bugs="WebKit",
                                     fixes="", open="", revision=revision), tmp_path)
    review.save(folder, state)
    started = state["check"]["started"]
    monkeypatch.setattr(review.time, "time", lambda: started + (31 * 3600 if ready else 60))
    runs[review.RELEASE].extend([fresh, benchmark])
    waiting = poll()
    assert waiting["open"] == [review.record(push)]
    assert waiting["check"]["run"] == review.record(fresh)
    assert not waiting["history"]

    fresh.update(status="completed", conclusion="success")
    finished = poll()
    assert finished["last_check"]["run"] == review.record(fresh)
    assert finished["last_check"]["result"] == "success"
    assert bool(finished["history"]) == ready


def test_visual_test_import_pre_push_check_ignores_existing_debt_and_guards(monkeypatch):
    import runpy

    check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-pre-push.py"))
    validate = check["check_test_loaders"]
    old = """def test_prior():
    spec = spec_from_file_location('old', path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
"""
    monkeypatch.setitem(validate.__globals__, "git", Mock(return_value=b"100644 blob"))
    monkeypatch.setitem(validate.__globals__, "blob", Mock(return_value=old.encode()))
    path = "tests/test_visual_expectations.py"
    new = old.replace("test_prior", "test_capture")
    validate("base", path, "\n" + old)
    validate("base", path, old + new.replace("    module =", "    assert spec and spec.loader\n    module ="))
    with pytest.raises(ValueError, match="test_capture.*spec.loader"):
        validate("base", path, old + new)


def test_daily_visual_dispatches_review_the_build_sha_and_ignore_diagnostics(review, tmp_path, monkeypatch):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    captured = "b" * 40
    runs = {
        review.RELEASE: [
            run(6, "workflow_dispatch", "success", display_title="Screenshot benchmark " + captured),
            run(4, "workflow_dispatch", display_title="Daily screenshots " + captured),
        ],
        review.CHAT: [
            run(7, "workflow_dispatch", "success", display_title="Chat visual checks"),
            run(5, "workflow_dispatch", display_title="Daily chat screenshots " + captured),
        ],
    }

    def api(path, **kwargs):
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    review.tick(tmp_path, tmp_path, api, poll_only=True)
    for folder, expected in [("ci", 4), ("chat-visual", 5)]:
        state = json.loads((tmp_path / "reviews" / folder / "queue.json").read_text())
        assert [(item["id"], item["sha"]) for item in state["open"]] == [(expected, captured)]


def test_device_verification_can_wait_for_tomorrows_build(review, tmp_path, monkeypatch):
    q = pending(review)
    monkeypatch.setattr(review.time, "time", lambda: 26 * 3600)
    review.verify(q, review.GATE, [], tmp_path, None)
    assert "check" in q
    monkeypatch.setattr(review.time, "time", lambda: 31 * 3600)
    review.verify(q, review.GATE, [], tmp_path, None)
    assert "check" not in q and "No eligible CI run" in q["notice"]


def test_continuous_site_review_retains_uninspected_failures_across_clean_pushes(review, tmp_path, monkeypatch):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda _, source, head: source == head)
    runs = [run(1, "push", "success")]

    def api(path, **kwargs):
        return {"workflow_runs": runs if review.SITE in path else []}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((tmp_path / "reviews/site-visual/queue.json").read_text())

    assert not poll()["open"]
    runs[:0] = [run(5, "workflow_dispatch", "success"), run(4, "push", "success"),
                run(3, "push"), run(2, "push")]
    q = poll()
    assert [item["id"] for item in q["earlier_web"]] == [2]
    assert [item["id"] for item in q["open"]] == [3]
    assert q["latest_success"]["id"] == 4
    assert poll()["earlier_web"] == q["earlier_web"]

    fixed = "b" * 40
    monkeypatch.setattr(review, "git", Mock(side_effect=["", fixed, ""]))
    monkeypatch.setattr(review, "includes", lambda *args: True)
    review.accept_result(q, dict(status="verify", bugs="two changed galleries", fixes="fixed",
                                 open="", revision=fixed), tmp_path)
    review.save(tmp_path / "reviews/site-visual", q)
    monkeypatch.setattr(review, "includes", lambda _, source, head: source == head)
    assert poll()["check"]["revision"] == fixed
    runs[:0] = [run(8, "push", None), run(7, "push", "cancelled"),
                run(6, "push", "success", head_sha=fixed, created_at="1970-01-01T00:00:00Z")]
    verified = poll()
    assert not verified["open"] and verified["history"][0]["check"]["run"]["id"] == 6


@pytest.mark.parametrize("native", [True, False])
def test_only_a_web_review_can_be_verified_by_the_next_web_gate(review, tmp_path, monkeypatch, native):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    source = run(1, "workflow_dispatch" if native else "push")
    review.save(folder, pending(review, source=source))
    # A newer push still in progress must not hide an already completed gate.
    runs = [run(3, "push", None), run(2, "push", "success")]

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            return {"jobs": [{"name": "Visual expectations", "conclusion": "success"}]}
        return {"workflow_runs": runs if review.GATE in path else []}

    monkeypatch.setattr(review.time, "time", lambda: 60)
    review.tick(tmp_path, tmp_path, api, poll_only=True)
    state = json.loads((folder / "queue.json").read_text())
    if native:
        assert state["check"] and state["open"] and not state["history"]
    else:
        assert not state["open"] and state["history"][0]["check"]["run"]["id"] == 2


@pytest.mark.parametrize("prior_push, attempt, daily", [
    (1, 1, None), (None, 1, None), (2, 2, None), (2, 2, "unchanged"),
    (2, 2, "rerunning"), (2, 2, "rerun complete"), (2, 2, "interrupted review"),
])
def test_failed_job_lookup_retries_the_push_even_after_a_clean_push(
        review, tmp_path, monkeypatch, prior_push, attempt, daily):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    pushes = [run(prior_push, "push", "success")] if prior_push is not None else []
    failed = run(2, "push", run_attempt=attempt)
    # A daily dispatch can have a higher ID while capturing an older revision.
    built = "b" * 40
    device = run(3, "workflow_dispatch", "failure" if daily == "interrupted review" else "success",
                 display_title="Daily screenshots " + built)
    devices = [device] if daily else []
    monkeypatch.setattr(review, "includes", lambda _, older, newer: (older, newer) == (built, failed["head_sha"]))
    lookup = Mock(side_effect=[OSError(), {"jobs": [{"name": "Visual expectations", "conclusion": "failure"}]}])

    def api(path, **kwargs):
        if path == f"actions/runs/2/attempts/{attempt}/jobs":
            return lookup()
        if path.endswith("/jobs"):
            return {"jobs": [{"name": "Visual expectations", "conclusion": "success"}]}
        return {"workflow_runs": {review.GATE: pushes, review.RELEASE: devices}.get(path.split("/")[2], [])}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((tmp_path / "reviews/ci/queue.json").read_text())

    if pushes:
        initial = poll()
        if daily == "interrupted review":
            assert initial["open"] == [review.record(dict(device, head_sha=built))]
        else:
            assert not initial["open"]
        if daily:
            assert initial["latest_review"]["sha"] == built
    # GitHub lists only the latest attempt for each push.
    pushes[:] = [failed, run(1, "push", "success")]
    assert poll()["error"] == "OSError"
    if daily in ("rerunning", "rerun complete", "interrupted review"):
        devices[:] = [run(3, "workflow_dispatch", "success" if daily == "rerun complete" else None,
                         run_attempt=2, display_title=device["display_title"])]
    pushes.insert(0, run(4, "push", "success", head_sha="c" * 40))
    retried = poll()
    assert retried["open"] == [review.record(failed)]
    assert retried["last_web_push"] == 4 and "error" not in retried
    if daily == "interrupted review":
        assert retried["late_release"] == review.record(dict(device, head_sha=built))
    assert poll()["open"] == retried["open"] and lookup.call_count == 2


@pytest.mark.parametrize("captured", ["a" * 40, "b" * 40])
def test_rerunning_device_capture_still_covers_same_or_older_web_revision(
        review, tmp_path, monkeypatch, captured):
    monkeypatch.setattr(review, "includes", lambda _, older, newer: older == "a" * 40 and newer == captured)
    q = queue()
    daily = run(3, "workflow_dispatch", "success", display_title="Daily screenshots " + captured)
    api = Mock(return_value={"jobs": [{"name": "Visual expectations", "conclusion": "success"}]})
    review.discover(q, review.GATE, list(review.release_runs([daily])), api)
    rerun = dict(daily, run_attempt=2, status="in_progress", conclusion=None)
    missed = run(2, "push", run_attempt=2)
    clean = run(4, "push", "success")
    review.gate_evidence(q, [clean, missed], list(review.release_runs([rerun])), tmp_path, api, [missed])
    assert [call.args[0] for call in api.call_args_list] == [
        "actions/runs/3/attempts/1/jobs", "actions/runs/4/attempts/1/jobs"]
    assert not q["open"] and q["latest_review"]["sha"] == captured


@pytest.mark.parametrize("workflow, fresh_id, attempt", [
    ("site-visual.yml", 4, 1), ("ci.yml", 4, 1), ("ci.yml", 3, 2),
])
def test_web_recheck_waits_for_new_evidence_after_a_pass(review, tmp_path, monkeypatch, workflow, fresh_id, attempt):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    revision = "a" * 40
    monkeypatch.setattr(review, "git", Mock(side_effect=["", revision, ""]))
    folder = tmp_path / "reviews" / workflow.removesuffix(".yml")
    folder.mkdir(parents=True)
    failed = run(1, "push")
    review.save(folder, pending(review, ready=False, source=failed))
    pushes = [run(3, "push", "success"), run(2, "push", "success"), failed]

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            return {"jobs": [{"name": "Visual expectations", "conclusion": "success"}]}
        return {"workflow_runs": pushes if workflow in path else []}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((folder / "queue.json").read_text())

    state = poll()
    assert state["last_check"]["run"]["id"] == 3 and "check" not in state
    review.accept_result(state, dict(status="recheck", bugs="", fixes="", open="Need fresh captures",
                                     revision=revision), tmp_path)
    review.save(folder, state)
    waiting = poll()
    assert waiting["check"] == state["check"] and not waiting["history"]
    if attempt > 1:
        pushes.pop(0)
    pushes.insert(0, run(fresh_id, "push", "success", run_attempt=attempt))
    fresh = poll()
    assert fresh["last_check"]["run"] == review.record(pushes[0]) and "check" not in fresh
    assert fresh["open"] == [review.record(failed)] and not fresh["history"]


@pytest.mark.parametrize("next_evidence", ["devices", "web failure", "web advisory", "other CI failure"])
def test_device_only_recheck_skips_clean_pushes_but_keeps_new_evidence(
        review, tmp_path, monkeypatch, next_evidence):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    original = run(1, "push")
    revision = original["head_sha"]
    state = pending(review, ready=False, source=original)
    verified = run(2, "push", "success")
    state["last_check"] = dict(state.pop("check"), run=review.record(verified), result="success")
    monkeypatch.setattr(review, "git", Mock(side_effect=["", revision, ""]))
    review.accept_result(state, dict(status="recheck", bugs="", fixes="", revision=revision,
                                     open=review.DEVICE_WAIT + " Inspect the iPad timeline."), tmp_path)
    review.save(folder, state)
    runs = {review.GATE: [run(3, "push", "success"), verified, original], review.RELEASE: []}

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            job: dict[str, Any] = {"name": "Visual expectations", "conclusion": "success"}
            if path == "actions/runs/4/attempts/1/jobs":
                if next_evidence == "web failure":
                    job["conclusion"] = "failure"
                if next_evidence == "web advisory":
                    job["steps"] = [{"name": "Report-only screenshot differences", "conclusion": "success"}]
            return {"jobs": [job]}
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((folder / "queue.json").read_text())

    waiting = poll()
    assert waiting["check"] == state["check"] and waiting["last_check"] == state["last_check"]
    assert waiting["open"] == [review.record(original)] and not waiting["history"]
    if next_evidence == "devices":
        fresh = run(4, "workflow_dispatch", "success", display_title="Daily screenshots " + revision)
        runs[review.RELEASE].append(fresh)
    else:
        fresh = run(4, "push", "success" if next_evidence == "web advisory" else "failure")
        runs[review.GATE].insert(0, fresh)
    received = poll()
    assert "check" not in received and not received["history"]
    if next_evidence == "other CI failure":
        assert received["last_check"]["run"] == review.record(fresh)
        assert received["open"] == waiting["open"]
    else:
        assert received["open"] == [review.record(fresh)]


def test_partial_web_rerun_cannot_hide_new_full_device_verification(review, tmp_path, monkeypatch):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    failed = run(1, "push")
    review.save(folder, pending(review, source=failed))
    rerun = run(2, "push", "success", run_attempt=2)
    daily = run(3, "workflow_dispatch", "success", display_title="Daily screenshots " + failed["head_sha"])
    runs = {review.GATE: [rerun, failed], review.RELEASE: [daily]}

    def api(path, **kwargs):
        if path.endswith("/jobs"):
            return {"jobs": [{"name": "Visual expectations", "conclusion": "success"}]}
        return {"workflow_runs": runs.get(path.split("/")[2], [])}

    review.tick(tmp_path, tmp_path, api, poll_only=True)
    state = json.loads((folder / "queue.json").read_text())
    assert not state["open"] and state["history"][0]["check"]["run"] == review.record(daily)


@pytest.mark.parametrize("next_run", ["deployed", "rerun", "failure", "advisory", "devices", "unknown"])
def test_deployment_wait_keeps_skipped_pushes_out_of_rechecks(review, tmp_path, monkeypatch, next_run):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    original = run(1, "push")
    state = pending(review, ready=False, source=original)
    state["check"]["started"] = review.time.time()
    state["report"] = dict(status="recheck", open=review.DEPLOY_WAIT + " Also verify iOS.")
    pushes = [run(3, "push", "success"), run(2, "push", "success"), original]
    devices = []
    calls = []

    def api(path, **kwargs):
        if not path.endswith("/jobs"):
            return {"workflow_runs": {review.GATE: pushes, review.RELEASE: devices}.get(path.split("/")[2], [])}
        calls.append(path)
        fresh = "/4/" in path or "/attempts/2/" in path
        gate: dict[str, Any] = {"name": "Visual expectations", "conclusion": "success"}
        jobs = [gate]
        if fresh and next_run == "advisory":
            gate["steps"] = [dict(name="Report-only screenshot differences", conclusion="success")]
        if not fresh or next_run != "unknown":
            status = "success" if fresh and next_run in ("deployed", "rerun", "devices") else "skipped"
            jobs.append(dict(name="deploy", conclusion="success", steps=[
                dict(name=name, conclusion=status) for name in ("Deploy over SSH", "Verify deployed service health")]))
        return {"jobs": jobs}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((folder / "queue.json").read_text())

    # Include both completed pushes since the last poll.
    state["last_web_push"] = 1
    review.save(folder, state)
    waiting = poll()
    assert waiting["check"]["skipped_deployments"] == ["2-1", "3-1"]
    assert poll() == waiting and len(calls) == 2
    assert "skipped both deployment and service health" in (folder.parent / "summary.md").read_text()
    if next_run == "devices":
        fresh = run(4, "workflow_dispatch", "success", display_title="Daily screenshots " + original["head_sha"])
        devices.append(fresh)
    elif next_run == "rerun":
        fresh = run(3, "push", "success", run_attempt=2)
        pushes[0] = fresh
    else:
        fresh = run(4, "push", "failure" if next_run == "failure" else "success")
        pushes.insert(0, fresh)
    received = poll()
    assert "check" not in received and not received["history"]
    if next_run in ("advisory", "devices"):
        assert received["open"] == [review.record(fresh)]
    else:
        assert received["last_check"]["run"] == review.record(fresh)
        assert received["open"] == [review.record(original)]


@pytest.mark.parametrize("timing", ["seen before wait", "finished out of order"])
def test_deployment_wait_checks_pushes_missed_by_discovery(review, tmp_path, monkeypatch, timing):
    monkeypatch.setattr(review, "fetch_objects", Mock())
    monkeypatch.setattr(review, "includes", lambda *args: True)
    folder = tmp_path / "reviews/ci"
    folder.mkdir(parents=True)
    original = run(1, "push")
    state = pending(review, ready=False, source=original)
    state["check"]["started"] = review.time.time()
    pushes = [run(2, "push", "success"), original]
    calls = []

    def api(path, **kwargs):
        if not path.endswith("/jobs"):
            return {"workflow_runs": pushes if review.GATE in path else []}
        calls.append(path)
        status = "success" if "/4/" in path else "skipped"
        return {"jobs": [
            dict(name="Visual expectations", conclusion="success"),
            dict(name="deploy", conclusion="success", steps=[
                dict(name=name, conclusion=status) for name in ("Deploy over SSH", "Verify deployed service health")]),
        ]}

    def poll():
        review.tick(tmp_path, tmp_path, api, poll_only=True)
        return json.loads((folder / "queue.json").read_text())

    if timing == "seen before wait":
        review.discover(state, review.GATE, pushes, api)
        assert "2-1" in state["seen"]
    else:
        pushes[0] = run(2, "push", None)
        pushes.insert(0, run(3, "push", "success"))
    state["report"] = dict(status="recheck", open=review.DEPLOY_WAIT)
    review.save(folder, state)
    if timing == "finished out of order":
        assert poll()["check"]["skipped_deployments"] == ["3-1"]
        pushes[1] = run(2, "push", "success")

    waiting = poll()
    assert "2-1" in waiting["check"]["skipped_deployments"]
    assert "run" not in waiting["check"] and "last_check" not in waiting
    count = len(calls)
    assert poll() == waiting and len(calls) == count
    if timing == "finished out of order":
        # A rerun can expose the older push to discovery after verification saw it.
        pushes[0] = run(3, "push", None, run_attempt=2)
        assert poll()["check"] == waiting["check"] and len(calls) == count
    pushes.insert(0, run(4, "push", "success"))
    assert poll()["last_check"]["run"] == review.record(pushes[0])


@pytest.mark.parametrize("write", ['row["retry"] = True', 'row.update(commit=None)'])
def test_pre_push_flags_new_mixed_string_rows_only(monkeypatch, write):
    import runpy

    check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-pre-push.py"))
    validate = check["check_test_rows"]
    row = '''def test_prior(condition):
    row = {"commit": "a" * 40, "status": "ok"}
    saved = row["commit"]
    if condition:
        ''' + write + "\n"
    monkeypatch.setitem(validate.__globals__, "git", Mock(return_value=b"100644 blob"))
    monkeypatch.setitem(validate.__globals__, "blob", Mock(return_value=row.encode()))
    path = "tests/test_example.py"
    new = row.replace("test_prior", "test_new")
    validate("base", path, "\n" + row)
    validate("base", path, new.replace("row =", "row: dict[str, object] ="))
    validate("base", path, new.replace('"status": "ok"', '"status": None'))
    with pytest.raises(ValueError, match="test_new.*row"):
        validate("base", path, row + new)


def test_pre_push_checks_reference_names_without_blocking_first_capture(monkeypatch, capsys):
    import runpy

    check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-pre-push.py"))
    validate = check["check_references"]
    cases, prefix = check["CASES"], check["APPROVED"]
    missing = "phone/ios/item_New.webp"

    def blob(revision, path):
        if path == cases:
            return b'{"Group":{"item+Old":""}}' if revision == "old" else b'{"Group":{"item+New":""}}'
        return b"- takeScreenshot: 01-history\n"

    def tree(*args):
        rev = args[3]
        item = "item_Old" if rev in ("old", "capture") else "item_New"
        return b"".join(f"100644 {prefix}{size}/{platform}/{name}.webp\0".encode()
                        for size in ("phone", "tablet", "laptop") for platform in ("web", "ios", "android")
                        for name in (item, "chat-01-history")
                        if rev != "deleted" or f"{size}/{platform}/{name}.webp" != missing)

    monkeypatch.setitem(validate.__globals__, "blob", blob)
    monkeypatch.setitem(validate.__globals__, "git", tree)
    validate("old", "capture", {cases})
    assert "9 new missing, 9 new obsolete" in capsys.readouterr().err
    validate("capture", "fixed", {prefix + missing})
    validate("deleted", "deleted", {prefix + "tablet/web/item_New.webp"})
    with pytest.raises(ValueError, match=missing):
        validate("fixed", "deleted", {prefix + missing})
