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
    monitor = importlib.util.module_from_spec(spec)
    # The VM uses PyJWT for store authentication, which this check never needs.
    monkeypatch.setitem(sys.modules, "jwt", Mock())
    spec.loader.exec_module(monitor)
    return monitor


def test_current_main_fetches_missing_objects_without_updating_shared_refs(monitor, tmp_path, monkeypatch):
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
    assert git("rev-parse", "origin/main") == original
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
             "run_attempt": 3, "started_at": timestamp(upload_hour)}]
    responses = {**attempts, "actions/runs/42/jobs": {"jobs": jobs}}
    monkeypatch.setattr(monitor, "github", lambda path, **query: responses[path])
    run = attempts["actions/runs/42/attempts/3"]
    assert monitor.testflight_version(run) == expected
