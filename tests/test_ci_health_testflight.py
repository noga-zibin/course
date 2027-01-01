"""Select the current mobile workflow and the attempt that delivered it."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest


@pytest.fixture
def monitor(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts/check-ci-health.py"
    spec = importlib.util.spec_from_file_location("ci_health", path)
    assert spec is not None and spec.loader is not None
    monitor = importlib.util.module_from_spec(spec)
    # The VM uses PyJWT for store authentication, which this check never needs.
    monkeypatch.setitem(sys.modules, "jwt", Mock())
    spec.loader.exec_module(monitor)
    return monitor


def test_only_fresh_empty_cancellation_behind_an_active_push_can_wait(monitor, monkeypatch):
    current = dict(id=5, event="push", conclusion="cancelled", status="completed")
    previous = dict(id=4, event="push", status="in_progress")
    runs = [current, previous]
    empty = {"jobs": [], "total_count": 0}
    monkeypatch.setattr(monitor, "age", lambda run: monitor.timedelta(seconds=25))
    assert monitor.pending_replacement(current, empty, runs)
    assert not monitor.pending_replacement(current, empty, [current])
    assert not monitor.pending_replacement(current, dict(empty, total_count=1), runs)
    assert not monitor.pending_replacement(current, dict(empty, jobs=[{"conclusion": "failure"}]), runs)
    assert not monitor.pending_replacement(dict(current, conclusion="failure"), empty, runs)
    monkeypatch.setattr(monitor, "age", lambda run: monitor.timedelta(minutes=3))
    assert not monitor.pending_replacement(current, empty, runs)


def test_current_main_remembers_fetched_revision_without_updating_shared_refs(monitor, tmp_path, monkeypatch):
    remote = tmp_path / "remote"
    checkout = tmp_path / "monitor"
    monkeypatch.chdir(tmp_path)
    git = lambda *args: monitor.command("git", *args).strip()
    git("init", "-b", "main", str(remote))

    def commit(message):
        git("-C", str(remote), "-c", "user.name=Test", "-c", "user.email=test@example.com",
            "commit", "--allow-empty", "-m", message)
        return git("-C", str(remote), "rev-parse", "HEAD")

    original = commit("initial")
    git("clone", str(remote), str(checkout))
    revision = commit("new main")
    monkeypatch.chdir(checkout)
    fetch_head = checkout / ".git" / "FETCH_HEAD"
    fetch_head.write_text("prior fetch\n")
    api = Mock(return_value={"sha": revision, "commit": {"committer": {"date": "2026-12-24T15:00:00Z"}}})
    monkeypatch.setattr(monitor, "github", api)

    assert monitor.current_main()[0] == revision
    assert git("rev-parse", "refs/ci-health/delivery-main") == revision
    assert git("rev-parse", "origin/main") == original
    assert git("rev-parse", "HEAD") == original
    assert fetch_head.read_text() == "prior fetch\n"
    command = Mock(side_effect=AssertionError("Known revision must not fetch"))
    monkeypatch.setattr(monitor, "command", command)
    assert monitor.current_main()[0] == revision
    command.assert_not_called()


def test_portal_run_stays_current_for_browser_only_changes(monitor, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def commit(*paths):
        for name in paths:
            path = Path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "fixture")
        return git("rev-parse", "HEAD")

    git("init", "-b", "main")
    run = {"event": "push", "head_sha": commit("frontends/portal/App.tsx")}
    browser = commit("frontends/portal/e2e/auth/login.spec.ts", "frontends/portal/playwright.config.ts")
    assert monitor.latest_run([run], browser, monitor.PORTAL_INPUTS) == run
    assert monitor.latest_run([run], browser, monitor.PLAY_INPUTS) is None

    # The workflow's playwright*.ts exclusion only applies at the Portal root.
    mixed = commit("frontends/portal/e2e/chat.spec.ts", "frontends/portal/src/playwright.ts")
    assert monitor.latest_run([run], mixed, monitor.PORTAL_INPUTS) is None


@pytest.mark.parametrize("case,blocked", [
    ("production hold", True),
    ("in review", True),
    ("upload error", False),
    ("additional failed job", False),
    ("incomplete jobs", False),
    ("missing log", False),
])
def test_play_production_hold_requires_unambiguous_attempt_evidence(monitor, monkeypatch, case, blocked):
    upload = {
        "id": 55, "name": monitor.PLAY_UPLOAD_JOB, "conclusion": "failure",
        "steps": [{"name": monitor.PLAY_PUBLISH_STEP, "conclusion": "failure"}],
    }
    jobs = [{"name": "BuildPlay Android (Play AAB)", "conclusion": "success"}, upload]
    if case == "additional failed job":
        jobs.append({"name": "Shared portal checks for Play", "conclusion": "failure"})
    api = Mock(return_value={"total_count": len(jobs) + (case == "incomplete jobs"), "jobs": jobs})
    message = "Play publication failed: HTTP 503" if case == "upload error" else monitor.PLAY_PRODUCTION_BLOCK
    if case == "in review":
        message = monitor.PLAY_IN_REVIEW
    log = Mock(return_value=f"2026-12-25T23:46:06.3310739Z {message}\n")
    if case == "missing log":
        log.side_effect = subprocess.CalledProcessError(1, ["gh"])
    monkeypatch.setattr(monitor, "github", api)
    monkeypatch.setattr(monitor, "command", log)

    assert monitor.play_production_blocked({"id": 42, "run_attempt": 2}) is blocked
    api.assert_called_once_with("actions/runs/42/attempts/2/jobs", per_page=100)
    if case in ("additional failed job", "incomplete jobs"):
        log.assert_not_called()


@pytest.mark.parametrize("publication_status", ["committed", "already_committed"])
def test_play_live_verification_uses_latest_run_that_published(monitor, monkeypatch, publication_status):
    artifact_only, skipped, superseded, published = [
        {"id": run_id, "conclusion": "success", "head_sha": str(run_id) * 40, "run_attempt": 1}
        for run_id in (4, 3, 2, 1)
    ]
    publish_step = "Publish internal testing release"
    jobs = {
        4: {"conclusion": "skipped", "steps": []},
        3: {"conclusion": "success", "steps": [{"name": publish_step, "conclusion": "skipped"}]},
        **{i: {"id": 100 + i, "conclusion": "success", "run_attempt": 1, "completed_at": "2026-12-24T11:16:00Z",
               "steps": [{"name": publish_step, "conclusion": "success"}]} for i in (1, 2)},
    }
    monkeypatch.setattr(monitor, "job", lambda run, name: jobs[run["id"]])

    def log(*args):
        path = args[-1]
        if path.endswith("/102/logs"):
            result = json.dumps({"status": "superseded", "source": superseded["head_sha"]})
        elif path.endswith("/101/logs"):
            record = json.dumps({"status": publication_status, "source": published["head_sha"], "versionCode": 42601})
            result = "***" + record[1:-1] + "***"
        else:
            raise AssertionError(path)
        return f"2026-12-24T11:15:25.7899954Z {result}\n"

    monkeypatch.setattr(monitor, "command", log)
    assert monitor.latest_play_upload([artifact_only, skipped, superseded, published]) == {
        **published, "status": "completed", "updated_at": jobs[1]["completed_at"], "version_code": 42601,
    }
    assert monitor.latest_play_upload([artifact_only, skipped, superseded]) is None


def test_failed_play_rerun_keeps_the_previous_publication(monitor, monkeypatch):
    run = {"id": 42, "head_sha": "a" * 40, "run_attempt": 3, "conclusion": "failure"}
    name = "Upload BuildPlay to Play internal testing"
    completed_at = "2026-12-24T11:16:00Z"
    upload = {"id": 100, "name": name, "run_attempt": 2, "conclusion": "success",
              "completed_at": completed_at,
              "steps": [{"name": "Publish internal testing release", "conclusion": "success"}]}
    jobs = Mock(return_value={"total_count": 2, "jobs": [
        {"id": 102, "name": name, "run_attempt": 3, "conclusion": "skipped"}, upload,
    ]})
    monkeypatch.setattr(monitor, "github", jobs)
    # An upload-only rerun can publish the bundle built by the first attempt.
    record = json.dumps({"status": "committed", "source": run["head_sha"], "versionCode": 42601})
    log = Mock(return_value=f"2026-12-24T11:15:25.7899954Z {record}\n")
    monkeypatch.setattr(monitor, "command", log)

    assert monitor.latest_play_upload([run]) == {
        **run, "run_attempt": 2, "conclusion": "success", "status": "completed",
        "updated_at": completed_at, "version_code": 42601,
    }
    jobs.assert_called_once_with("actions/runs/42/jobs", filter="all", per_page=100, page=1)
    assert log.call_args.args[-1].endswith("/100/logs")


def test_play_negative_evidence_is_reused_only_for_recent_completed_snapshots(
        monitor, monkeypatch, tmp_path):
    cache = tmp_path / "play.json"
    run = {"id": 42, "head_sha": "a" * 40, "run_attempt": 1, "status": "completed",
           "updated_at": "2026-12-24T11:16:00Z"}
    running = {**run, "id": 43, "status": "in_progress"}
    clock = Mock(return_value=1000)
    jobs = Mock(return_value=[])
    monkeypatch.setattr(monitor.time, "time", clock)
    monkeypatch.setattr(monitor, "upload_jobs", jobs)

    assert monitor.play_upload_evidence([running, run], cache) is None
    assert monitor.play_upload_evidence([running, run], cache) is None
    assert [call.args[0]["id"] for call in jobs.call_args_list] == [43, 42, 43]

    rerun = {**run, "run_attempt": 2}
    jobs.side_effect = subprocess.CalledProcessError(1, ["gh"])
    with pytest.raises(subprocess.CalledProcessError):
        monitor.play_upload_evidence([rerun], cache)
    assert list(json.loads(cache.read_text())) == [monitor.play_run_snapshot(run)]

    jobs.side_effect = None
    assert monitor.play_upload_evidence([rerun], cache) is None
    assert list(json.loads(cache.read_text())) == [monitor.play_run_snapshot(rerun)]
    clock.return_value += 3600
    assert monitor.play_upload_evidence([rerun], cache) is None
    assert jobs.call_count == 6


@pytest.mark.parametrize("publish_conclusion", ["failure", "success"])
def test_play_verifies_recorded_version_despite_failure_after_publication(
    monitor, monkeypatch, tmp_path, publish_conclusion,
):
    source = "a" * 40
    run = {"id": 42, "head_sha": source, "run_attempt": 1, "conclusion": "failure"}
    next_run = {**run, "id": 43, "head_sha": "b" * 40}
    upload = {
        "id": 100, "run_attempt": 1, "conclusion": "failure", "completed_at": "2026-12-24T11:16:00Z",
        "steps": [{"name": monitor.PLAY_PUBLISH_STEP, "conclusion": publish_conclusion}],
    }
    failed_upload = {**upload, "id": 101, "steps": [
        {"name": monitor.PLAY_PUBLISH_STEP, "conclusion": "failure"},
    ]}
    monkeypatch.setattr(monitor, "job", lambda run, name: upload if run["id"] == 42 else failed_upload)
    record = json.dumps({"status": "committed", "source": source, "versionCode": 42601})
    log = Mock(side_effect=[
        "2026-12-24T11:17:00Z Play publication failed: HTTP 503\n",
        f"2026-12-24T11:15:25.7899954Z {record}\n",
    ])
    monkeypatch.setattr(monitor, "command", log)

    delivery = monitor.latest_play_upload([next_run, run])
    assert delivery == {
        **run, "conclusion": "success", "status": "completed",
        "updated_at": upload["completed_at"], "version_code": 42601,
    }
    assert [call.args[-1].split("/")[-2] for call in log.call_args_list] == ["101", "100"]

    (tmp_path / "google-play-service-account.json").write_text(json.dumps({
        "client_email": "publisher@example.test", "private_key": "fake",
    }))
    oauth = Mock()
    oauth.json.return_value = {"access_token": "fake"}
    monkeypatch.setattr(monitor.requests, "post", Mock(return_value=oauth))
    name = f"BuildPlay 42601 ({source[:12]})"
    monkeypatch.setattr(monitor, "get_json", Mock(return_value={"releases": [{
        "releaseName": name, "releaseLifecycleState": "RELEASE_LIFECYCLE_STATE_PUBLISHED",
        "activeArtifacts": [{"versionCode": "42601"}],
    }]}))
    assert monitor.check_play(delivery, tmp_path) == (True, f"published {name}, expected {name}")


@pytest.mark.parametrize("upload_hour, expected", [(10, "426.1"), (11, "426.2"), (12, "426.3")])
def test_testflight_version_uses_attempt_that_executed_job(monitor, monkeypatch, upload_hour, expected):

    def timestamp(hour):
        return f"2026-12-07T{hour:02d}:00:00Z"

    attempts = {
        f"actions/runs/42/attempts/{n}": {
            "id": 42, "run_number": 426, "run_attempt": n, "run_started_at": timestamp(9 + n),
        }
        for n in (1, 2, 3)
    }
    jobs = [{"name": "BuildPlay iOS (TestFlight upload)", "conclusion": "success",
             "steps": [{"name": "Upload to TestFlight", "conclusion": "success"}],
             "run_attempt": 3, "started_at": timestamp(upload_hour)}]
    responses = {**attempts, "actions/runs/42/jobs": {"jobs": jobs}}
    monkeypatch.setattr(monitor, "github", lambda path, **query: responses[path])
    run = attempts["actions/runs/42/attempts/3"]
    assert monitor.testflight_version(run) == expected


@pytest.mark.parametrize("case", [
    "verified", "ordinary", "wrong link", "wrong attempt", "newer push", "unrelated",
    "missing receipt", "duplicate receipt", "failed deploy", "unavailable",
])
def test_tested_deployment_requires_current_attempt_and_exact_provenance(monitor, monkeypatch, tmp_path, case):
    previous = dict(head_sha="a"*40, updated_at="2026-12-28T18:00:00Z")
    tested = "b"*40
    main = "c"*40
    dispatch = dict(id=24, run_attempt=1, head_sha=main, event="workflow_dispatch", head_branch="main",
                    conclusion="success", updated_at="2026-12-28T18:22:35Z")
    link = tmp_path / "app"
    directory = main if case == "ordinary" else f"tested-24-1-{tested}"
    link.symlink_to(f"/opt/game-platform/web-builds/{directory}/app")
    monkeypatch.setattr(monitor, "WEB_LINK", link)
    if case == "wrong link":
        dispatch["id"] = 25
    if case == "wrong attempt":
        dispatch["run_attempt"] = 2
    if case == "newer push":
        previous["updated_at"] = "2026-12-28T19:00:00Z"
    deploy = dict(id=123, name="deploy", conclusion="failure" if case == "failed deploy" else "success")
    api = Mock(side_effect=[{"workflow_runs": [dispatch]}, {"jobs": [deploy]}])
    monkeypatch.setattr(monitor, "github", api)
    monkeypatch.setattr(monitor.subprocess, "run", Mock(return_value=Mock(returncode=int(case == "unrelated"))))
    line = f"2026-12-28T18:18:34.5065830Z Validated successful CI run 23 and artifact for {tested}.\n"
    log = Mock(return_value=line)
    if case == "missing receipt":
        log.return_value = line.replace(tested, main)
    if case == "duplicate receipt":
        log.return_value = line * 2
    if case == "unavailable":
        log.side_effect = OSError
    monkeypatch.setattr(monitor, "command", log)

    cache = tmp_path / "receipt.txt"
    actual = monitor.tested_dispatch(previous, main, cache)
    if case == "verified":
        assert actual == dict(dispatch, head_sha=tested) and dispatch["head_sha"] == main
        api.side_effect = [{"workflow_runs": [dispatch]}]
        assert monitor.tested_dispatch(previous, main, cache) == actual
        log.assert_called_once()
        api.side_effect = [{"workflow_runs": [dict(dispatch, run_attempt=2)]}]
        assert monitor.tested_dispatch(previous, main, cache) is previous
    else:
        assert actual is previous and not cache.exists()
    if case == "ordinary":
        api.assert_not_called()


def test_daily_apk_uses_scheduled_revision_even_after_newer_push_and_manual_build(monitor, monkeypatch):
    daily = dict(event="schedule", head_sha="a" * 40, id=10, run_attempt=1,
                 html_url="daily", status="completed", conclusion="success")
    newer = [dict(event=event, head_sha="b" * 40) for event in ("push", "workflow_dispatch")]
    receipt = dict(status="published", source=daily["head_sha"], digest="sha256:" + "1" * 64)
    publication = Mock(return_value=receipt)
    monkeypatch.setattr(monitor, "published_apk", publication)
    check = Mock(return_value=(True, "published"))
    monkeypatch.setattr(monitor, "check_apk", check)
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=1))
    problems = {}
    uploaded = Mock(return_value=(True, "available"))
    monkeypatch.setattr(monitor, "testflight_version", Mock(return_value="426.1"))
    monkeypatch.setattr(monitor, "check_testflight", uploaded)
    monitor.check_daily_native([*newer, daily], problems, "credentials")
    uploaded.assert_called_once_with("426.1", "credentials")
    publication.assert_called_once_with(daily)
    check.assert_called_once_with(receipt)
    assert not problems


def test_missing_daily_checks_schedule_history_before_reporting(monitor, monkeypatch):
    daily = dict(event="schedule", id=10, run_attempt=1, html_url="daily",
                 status="completed", conclusion="success")
    lookup = Mock(side_effect=[{"workflow_runs": [daily]}, {"workflow_runs": []}])
    monkeypatch.setattr(monitor, "github", lookup)
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=31))
    problems = {}
    monitor.check_daily_native([{"event": "workflow_dispatch"}], problems, None)
    lookup.assert_called_once_with("actions/workflows/portal-apps.yml/runs", branch="main",
                                   event="schedule", per_page=1)
    assert list(problems) == ["daily-10-1"]
    problems.clear()
    monitor.check_daily_native([], problems, None)
    assert list(problems) == ["daily-missing"]


@pytest.mark.parametrize("case", [
    "superseded", "ios failure", "failed rerun", "replaced asset", "republished", "missing log",
])
def test_daily_apk_verifies_the_publishing_attempt(monitor, monkeypatch, capsys, case):
    rerun = case in ("failed rerun", "replaced asset", "republished")
    failed = case in ("ios failure", "failed rerun", "replaced asset")
    daily = dict(event="schedule", id=10, run_attempt=2 if rerun else 1, head_sha="a" * 40, html_url="daily",
                 status="completed", conclusion="failure" if failed else "success")
    publish_step = dict(name="Publish without replacing a newer source revision", conclusion="success")
    upload = dict(id=100, name="Update rolling APK download", run_attempt=1, conclusion="success",
                  steps=[publish_step])
    jobs = [upload]
    if case == "republished":
        jobs.append(dict(upload, id=101, run_attempt=2))
    elif rerun:
        jobs.append(dict(upload, id=101, run_attempt=2, conclusion="failure",
                         steps=[dict(publish_step, conclusion="failure")]))
    digest = "sha256:" + "1" * 64
    second_digest = "sha256:" + "2" * 64
    receipt = dict(status="superseded" if case == "superseded" else "published", source=daily["head_sha"])
    if case != "superseded":
        receipt["digest"] = digest

    def log(*args):
        if case == "missing log":
            raise OSError
        if args[-1].endswith("/101/logs"):
            if case == "republished":
                return f"2026-12-24T11:20:00Z {json.dumps(dict(receipt, digest=second_digest))}\n"
            return "2026-12-24T11:20:00Z Android publication failed\n"
        assert args[-1].endswith("/100/logs")
        return f"2026-12-24T10:20:00Z {json.dumps(receipt)}\n"

    release = Mock(return_value={
        "body": f"Source: [{daily['head_sha']}]",
        "assets": [dict(name="BuildPlay.apk", state="uploaded", size=123,
                        digest=second_digest if case in ("replaced asset", "republished") else digest)],
    })

    def github(path, **query):
        if path == "actions/runs/10/jobs":
            listed = jobs if query.get("filter") == "all" else jobs[-1:]
            return {"jobs": listed, "total_count": len(listed)}
        return release(path)

    monkeypatch.setattr(monitor, "github", github)
    monkeypatch.setattr(monitor, "command", log)
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=1))
    ios = Mock(return_value=None)
    monkeypatch.setattr(monitor, "testflight_version", ios)
    problems = {}
    monitor.check_daily_native([daily], problems, None)
    ios.assert_called_once_with(daily)
    if case in ("superseded", "missing log"):
        release.assert_not_called()
    else:
        release.assert_called_once_with("releases/tags/portal-apps")
    assert ("publication evidence unavailable" in capsys.readouterr().out) == (case == "missing log")
    expected = {f"daily-10-{daily['run_attempt']}"} if failed else set()
    if case == "replaced asset":
        expected.add("apk-daily-10-2")
    assert set(problems) == expected


def test_fresh_daily_retry_does_not_mask_a_missed_schedule(monitor, monkeypatch):
    daily = dict(event="schedule", id=10, run_attempt=3, html_url="daily",
                 status="in_progress", conclusion=None, run_started_at="new")
    hours = {"created_at": 14, "run_started_at": 1}
    monkeypatch.setattr(monitor, "age", lambda run, field: monitor.timedelta(hours=hours[field]))
    problems = {}
    monitor.check_daily_native([daily], problems, None)
    assert not problems
    hours["created_at"] = 31
    monitor.check_daily_native([daily], problems, None)
    assert list(problems) == ["daily-10-3"]


@pytest.mark.parametrize("conclusion,hours", [("failure", 2), ("success", 31), (None, 6)])
def test_failed_overdue_or_stalled_daily_build_is_actionable(monitor, monkeypatch, conclusion, hours):
    daily = dict(event="schedule", id=10, run_attempt=1, html_url="daily", conclusion=conclusion,
                 status="completed" if conclusion else "in_progress")
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=hours))
    problems = {}
    monkeypatch.setattr(monitor, "job", Mock(return_value=None))
    monitor.check_daily_native([daily], problems, "credentials")
    assert list(problems) == ["daily-10-1"]


@pytest.mark.parametrize("event,upload", [
    ("push", None), ("schedule", None), ("workflow_dispatch", None),
    ("workflow_dispatch", "skipped"), ("workflow_dispatch", "success"),
])
def test_manual_release_monitor_ignores_daily_runs_and_private_exports(monitor, monkeypatch, event, upload):
    run = dict(event=event, head_sha="a" * 40, html_url="build", status="completed", conclusion="success",
               run_attempt=1, run_number=426, run_started_at="2026-12-24T10:00:00Z")
    job = Mock(return_value={"conclusion": upload, "started_at": "2026-12-24T10:15:00Z",
                             "steps": [{"name": "Upload to TestFlight", "conclusion": upload}]} if upload else None)
    check = Mock(return_value=(True, "uploaded"))
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=1))
    monkeypatch.setattr(monitor, "job", job)
    monkeypatch.setattr(monitor, "check_testflight", check)
    args = Mock()
    monitor.report_manual_release("portal-apps.yml", [run], run["head_sha"], args)
    if event != "workflow_dispatch":
        job.assert_not_called()
    if upload == "success":
        check.assert_called_once_with("426.1", args.credentials)
    else:
        check.assert_not_called()


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
@pytest.mark.parametrize("case", ["skipped upload", "failed cleanup", "failed rerun"])
def test_testflight_verifies_only_the_attempt_that_uploaded(monitor, monkeypatch, capsys, event, case):
    run = dict(event=event, head_sha="a" * 40, html_url="build", id=42, run_number=426,
               run_attempt=2 if case == "failed rerun" else 1, status="completed",
               conclusion="success" if case == "skipped upload" else "failure",
               run_started_at="2026-12-24T11:00:00Z" if case == "failed rerun" else "2026-12-24T10:00:00Z")
    published = dict(name=monitor.TESTFLIGHT_JOB, started_at="2026-12-24T10:15:00Z",
                     conclusion="failure" if case == "failed cleanup" else "success",
                     steps=[dict(name="Upload to TestFlight", conclusion="success")])
    latest = published if case == "failed cleanup" else dict(
        published, conclusion=run["conclusion"], steps=[dict(name="Upload to TestFlight", conclusion="skipped")])
    responses = {
        "actions/runs/42/jobs": {"jobs": [latest], "total_count": 1},
        "actions/runs/42/attempts/1": dict(run, run_attempt=1, run_started_at="2026-12-24T10:00:00Z"),
        "actions/runs/42/attempts/1/jobs": {"jobs": [published]},
    }
    monkeypatch.setattr(monitor, "github", lambda path, **query: responses[path])
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=1))
    monkeypatch.setattr(monitor, "check_apk", Mock(return_value=(True, "published")))
    check = Mock(return_value=(True, "available"))
    monkeypatch.setattr(monitor, "check_testflight", check)
    args = Mock()
    if event == "schedule":
        monitor.check_daily_native([run], {}, args.credentials)
    else:
        monitor.report_manual_release("portal-apps.yml", [run], run["head_sha"], args)
    assert "upload evidence unavailable" not in capsys.readouterr().out
    if case == "skipped upload":
        check.assert_not_called()
    else:
        check.assert_called_once_with("426.1", args.credentials)


def test_manual_play_verification_survives_changed_inputs_and_private_export(monitor, tmp_path, monkeypatch):
    published = dict(id=42, event="workflow_dispatch", head_sha="a" * 40, status="completed",
                     conclusion="failure", run_attempt=2, html_url="release")
    private = dict(published, id=43, head_sha="b" * 40, conclusion="success", run_attempt=1)
    upload = dict(id=100, name=monitor.PLAY_UPLOAD_JOB, run_attempt=1, conclusion="success",
                  completed_at="2026-12-24T11:16:00Z",
                  steps=[dict(name=monitor.PLAY_PUBLISH_STEP, conclusion="success")])
    responses = {
        "actions/runs/43/jobs": {"jobs": [dict(upload, steps=[])]},
        "actions/runs/42/jobs": {"total_count": 2, "jobs": [
            dict(upload, id=101, run_attempt=2, conclusion="failure", steps=[]), upload]},
    }
    monkeypatch.setattr(monitor, "github", lambda path, **query: responses[path])
    monkeypatch.setattr(monitor, "equivalent", lambda *_: False)
    monkeypatch.setattr(monitor, "age", lambda *_: monitor.timedelta(hours=1))
    receipt = json.dumps(dict(status="committed", source=published["head_sha"], versionCode=42601))
    log = Mock(return_value=f"2026-12-24T11:15:25Z {receipt}\n")
    monkeypatch.setattr(monitor, "command", log)
    check = Mock(return_value=(True, "published"))
    monkeypatch.setattr(monitor, "check_play", check)
    args = Mock(state=tmp_path, repair=False)
    monitor.report_manual_release("play-aab.yml", [private, published], "c" * 40, args)
    check.assert_called_once_with(dict(published, run_attempt=1, version_code=42601, conclusion="success",
                                       updated_at=upload["completed_at"]), args.credentials)
    log.assert_called_once_with("gh", "api", "--allow-escape-sequences",
                                f"repos/{monitor.REPO}/actions/jobs/100/logs")


def test_testflight_and_ota_follow_the_daily_build_while_play_remains_manual():
    workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
    portal = (workflows / "portal-apps.yml").read_text()
    ota = (workflows / "portal-testflight-update.yml").read_text()
    play = (workflows / "play-aab.yml").read_text()
    for workflow in (portal, ota, play):
        assert "\n  push:" not in workflow and "\n  workflow_dispatch:" in workflow
    assert portal.count("cron:") == 1 and "timezone: America/New_York" in portal
    assert "\n  schedule:" not in play and "\n  schedule:" not in ota
    signing, update = portal.split("\n  ios-testflight:\n")[1].split("\n  testflight-update:\n")
    assert "github.event_name == 'schedule'" in signing
    assert "inputs.public_candidate || inputs.upload_testflight" in signing
    assert "if: ${{ !inputs.public_candidate }}" in signing.split("- name: Upload to TestFlight")[1]
    assert "needs: [ios-smoke, ios-testflight]" in update
    assert "uses: ./.github/workflows/portal-testflight-update.yml" in update
    assert "  workflow_call:" in ota and "github.event_name == 'schedule'" in ota


def test_daily_repair_carries_evidence_only_between_attempts_of_one_run(monitor, tmp_path):
    assert not monitor.daily_handoff(["daily-missing", "100-1", "apk-daily-10-2"], tmp_path)
    first = monitor.daily_handoff(["daily-10-1"], tmp_path)
    path = tmp_path / "reports/portal-apps-10-attempt-1.md"
    assert str(path) in first and "Prior investigation" not in first
    path.write_text("untrusted contents")
    second = monitor.daily_handoff(["daily-10-2"], tmp_path)
    assert str(path) in second and "portal-apps-10-attempt-2.md" in second
    assert "independently" in second and "untrusted contents" not in second
    assert str(path) not in monitor.daily_handoff(["daily-11-2"], tmp_path)


def test_worker_hook_respects_existing_hooks_and_custom_paths(monitor, tmp_path, monkeypatch):
    shared = tmp_path / "installed"
    shared.write_text("#!/bin/sh\nexit 0\n")
    shared.chmod(0o700)
    monkeypatch.setitem(monitor.link_pre_push.__globals__, "SHARED_HOOK", shared)
    checkout = tmp_path / "worker"
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    hook = checkout / ".git/hooks/pre-push"
    hook.write_text("existing")
    monitor.link_pre_push(checkout)
    assert hook.read_text() == "existing"
    hook.unlink()
    with monkeypatch.context() as env:
        env.setenv("GIT_CONFIG_COUNT", "1")
        env.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
        env.setenv("GIT_CONFIG_VALUE_0", str(tmp_path / "custom"))
        monitor.link_pre_push(checkout)
        assert not hook.exists()
    monitor.link_pre_push(checkout)
    monitor.link_pre_push(checkout)
    assert hook.is_symlink() and hook.resolve() == shared
