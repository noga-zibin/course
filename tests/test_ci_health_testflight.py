"""A partial Actions rerun can carry forward a successful mobile delivery job."""
import importlib.util
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize("upload_hour, expected", [(10, "426.1"), (11, "426.2"), (12, "426.3")])
def test_versions_use_attempt_that_executed_job(monkeypatch, upload_hour, expected):
    path = Path(__file__).resolve().parents[1] / "scripts/check-ci-health.py"
    spec = importlib.util.spec_from_file_location("ci_health", path)
    monitor = importlib.util.module_from_spec(spec)
    # The VM uses PyJWT for store authentication, which this check never needs.
    monkeypatch.setitem(sys.modules, "jwt", Mock())
    spec.loader.exec_module(monitor)

    def timestamp(hour):
        return f"2026-12-07T{hour:02d}:00:00Z"

    attempts = {
        f"actions/runs/42/attempts/{n}": {
            "id": 42, "run_number": 426, "run_attempt": n, "run_started_at": timestamp(9 + n),
        }
        for n in (1, 2, 3)
    }
    jobs = [{"name": name, "conclusion": "success",
             "run_attempt": 3, "started_at": timestamp(upload_hour)}
            for name in ("BuildPlay iOS (TestFlight upload)", "BuildPlay Android (Play AAB)")]
    responses = {**attempts, "actions/runs/42/jobs": {"jobs": jobs}}
    monkeypatch.setattr(monitor, "github", lambda path, **query: responses[path])
    run = attempts["actions/runs/42/attempts/3"]
    assert monitor.testflight_version(run) == expected
    assert monitor.play_version_code(run) == 42600 + upload_hour - 9


def test_screenshot_review_skips_manual_trials_and_resolved_failures(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts/check-ci-health.py"
    spec = importlib.util.spec_from_file_location("ci_health", path)
    monitor = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "jwt", Mock())
    spec.loader.exec_module(monitor)
    failure = dict(id=12, run_attempt=2, html_url="https://example.test/run", event="push", conclusion="failure")
    trials = [dict(failure, event="workflow_dispatch"), dict(failure, conclusion="cancelled")]
    check = monitor.screenshot_review
    assert not check("chat-visual.yml", trials)
    result = check("chat-visual.yml", trials + [failure])
    assert "chat-review" in result["visual-12-2"]
    assert not check("chat-visual.yml", [dict(failure, conclusion="success"), failure])
    assert "website-gallery" in check("site-visual.yml", [dict(failure, event="schedule")])["visual-12-2"]


def test_visual_gate_reviews_superseded_runs_and_deduplicates_attempts(monkeypatch, tmp_path):
    path = Path(__file__).resolve().parents[1] / "scripts/check-ci-health.py"
    spec = importlib.util.spec_from_file_location("ci_health", path)
    monitor = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "jwt", Mock())
    spec.loader.exec_module(monitor)
    gating = Mock(side_effect=lambda run, name: {"conclusion": "success" if run["id"] == 11 else "failure"})
    monkeypatch.setattr(monitor, "job", gating)
    failure = dict(id=12, run_attempt=1, html_url="https://example.test/run",
                   head_sha="a"*40, event="push", conclusion="failure")
    runs = [dict(failure, id=13, conclusion="success"), failure, dict(failure, id=11),
            dict(failure, id=10, event="workflow_dispatch")]
    review = monitor.visual_gate_reviews(runs, tmp_path)
    assert list(review) == ["12-1"]
    for term in ("visual-phone", "visual-tablet", "visual-laptop", "web, iOS and Android", "OPEN"):
        assert term in review["12-1"]
    (tmp_path / "attempted").mkdir()
    (tmp_path / "attempted/12-1").touch()
    assert not monitor.visual_gate_reviews(runs, tmp_path)
    assert gating.call_count == 2
    assert "12-2" in monitor.visual_gate_reviews([dict(failure, run_attempt=2)], tmp_path)
    # GitHub can cancel the whole run on a device timeout even after all
    # images were captured. A superseded pending run has no gate to inspect.
    gating.side_effect = lambda run, name: {"conclusion": "failure"} if run["id"] == 14 else None
    cancelled = dict(failure, id=14, conclusion="cancelled")
    assert list(monitor.visual_gate_reviews([cancelled, dict(cancelled, id=15)], tmp_path)) == ["14-1"]
