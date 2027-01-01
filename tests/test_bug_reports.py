"""Player screenshots and diagnostic bundles remain private, durable and bounded."""

import asyncio
import base64
import copy
import datetime as dt
import json
import logging
import os
import uuid
from types import SimpleNamespace

import pytest
from starlette.requests import ClientDisconnect, Request

from game_platform.bug_reports import (
    MAX_REPORT_BYTES,
    REPORTS_PER_DAY,
    BugReportStatusChange,
    _ReportArrivals,
    changed_report,
    prepare_report_limits,
    report_diagnostics,
    reviewed_report,
)
from game_platform.json_file_store import JsonFileStore
from game_platform.query_store import QueryStore
from game_platform.service import ConflictError, TooManyRequestsError
from game_platform.store import InMemoryStore
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


SCREENSHOT = "data:image/png;base64," + base64.b64encode(
    base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z9SIAAAAASUVORK5CYII=")
).decode()
WHEN = "2026-11-19T02:00:00+00:00"


@pytest.fixture(params=["memory", "json", "query", "emulator"])
def store(request, tmp_path):
    if request.param == "memory":
        result = InMemoryStore()
    elif request.param == "json":
        result = JsonFileStore(tmp_path / "data.json")
    elif request.param == "query":
        result = query_store("player_bugs")
    else:
        endpoint = os.environ.get("FIRESTORE_EMULATOR_HOST", "")
        if not endpoint:
            pytest.skip("requires Firestore emulator")
        assert endpoint.startswith(("127.0.0.1:", "localhost:"))
        from google.cloud import firestore
        result = QueryStore.initialize(firestore.Client(project="demo-game-platform"),
                                       namespace="player_bugs_" + uuid.uuid4().hex)
    yield result
    if hasattr(result, "close"):
        result.close()


@pytest.fixture
def api(store):
    return Api(store=store)


def row(report_id="report-1", **changes):
    return {"id": report_id, "text": "The board freezes after a move.",
            "screenshot": SCREENSHOT, "diagnostics": {"apiCalls": [{"status": 500, "durationMs": 112}]},
            "user": None, "reporter_user_id": None, "status": "open", "created_at": WHEN,
            "updated_at": WHEN, "resolution": "", "commit": None, "changed_by": None, **changes}


def payload(**changes):
    return {"text": "The board freezes after a move.", "screenshot": SCREENSHOT,
            "diagnostics": {"pages": ["/portal"], "logs": [{"level": "error", "message": "Illegal move"}]}, **changes}


@pytest.mark.parametrize(("operation", "expected"), [
    ("account", "account"), ("rewards", "rewards"), ("game_library", "game_library"),
    ("friends", "friends"), ("live_updates", "live_updates"), ("feedback", "feedback"),
    ("personal_agent", "personal_agent"), ("/unknown/private-segment", "unknown"),
])
def test_automatic_http_diagnostics_keep_only_allowlisted_operation(operation, expected):
    report = SimpleNamespace(automatic=True, diagnostics={"automatic_error": {
        "kind": "http_error", "message": "HTTP 403 POST", "operation": operation,
    }})
    assert report_diagnostics(report)["automatic_error"]["operation"] == expected


@pytest.mark.parametrize(("status", "operation", "request_id", "expected"), [
    (409, "invite_accept", "0123456789abcdef", ("invite_accept", "0123456789abcdef")),
    (409, "invite_revoke", "private-header", ("invite_revoke", None)),
    (409, "invite/private-proof", "0123456789abcdef", ("unknown", None)),
    (403, "invite_opponent", "0123456789abcdef", ("unknown", None)),
])
def test_invitation_conflict_diagnostics_validate_action_and_request_id(status, operation, request_id, expected):
    report = SimpleNamespace(automatic=True, diagnostics={"automatic_error": {
        "kind": "http_error", "method": "POST", "status": status,
        "message": f"HTTP {status} POST", "operation": operation, "requestId": request_id,
    }})
    error = report_diagnostics(report)["automatic_error"]
    assert (error["operation"], error.get("requestId")) == expected


@pytest.mark.parametrize(("kind", "method", "status", "operation", "response_class", "expected"), [
    *[("http_error", "POST", 409, "invite_accept", value, value)
      for value in ("empty", "unreadable", "malformed", "incomplete", "unrecognized")],
    ("http_error", "POST", 409, "invite_accept", "https://example.test/invites/private-code", None),
    ("http_error", "POST", 409, "invite_accept", {"detail": "private-body"}, None),
    ("http_error", "POST", 409, "invite_accept", None, None),
    ("http_error", "POST", 409, "invite_revoke", "malformed", None),
    ("http_error", "POST", 403, "invite_accept", "malformed", None),
    ("http_error", "GET", 409, "invite_accept", "malformed", None),
    ("unexpected_error", "POST", 409, "invite_accept", "malformed", None),
])
def test_invite_accept_response_class_is_allowlisted(kind, method, status, operation, response_class, expected):
    report = SimpleNamespace(automatic=True, diagnostics={"automatic_error": {
        "kind": kind, "method": method, "status": status, "operation": operation,
        "inviteAcceptResponseClass": response_class,
    }})
    error = report_diagnostics(report)["automatic_error"]
    assert isinstance(error, dict)
    if expected is None:
        assert "inviteAcceptResponseClass" not in error
    else:
        assert error["inviteAcceptResponseClass"] == expected


def test_invite_accept_deduplication_distinguishes_categories_and_ignores_request_id():
    def conflict(response_class, request_id):
        return row(automatic=True, text="Automatic client error (http_error): HTTP 409 POST",
                   diagnostics={"automatic_error": {
                       "kind": "http_error", "method": "POST", "status": 409, "message": "HTTP 409 POST",
                       "operation": "invite_accept", "inviteAcceptResponseClass": response_class,
                       "requestId": request_id,
                   }})

    quotas = prepare_report_limits({"client": None}, conflict("empty", "0123456789abcdef"))
    assert quotas is not None
    assert prepare_report_limits(quotas, conflict("empty", "fedcba9876543210")) is None
    assert prepare_report_limits(quotas, conflict("malformed", "fedcba9876543210")) is not None


def test_interrupted_upload_is_logged_as_client_cancellation(monkeypatch, caplog):
    api = Api()

    async def interrupted_stream(request):
        yield b'{"text":"private partial upload'
        raise ClientDisconnect()

    caplog.set_level(logging.INFO, logger="game_platform.events")
    with monkeypatch.context() as patch:
        patch.setattr(Request, "stream", interrupted_stream)
        response = api.client.post("/bug-reports", json=payload())

    assert response.status_code == 499
    assert api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"] == []
    calls = [json.loads(record.getMessage().removeprefix("API_CALL "))
             for record in caplog.records if record.getMessage().startswith("API_CALL ")]
    call = next(call for call in calls if call["route"] == "/bug-reports")
    assert call["status"] == 499 and not call["crashed"]
    assert not any(getattr(record, "_alert", None) for record in caplog.records)
    assert "private partial upload" not in caplog.text


def test_retry_returns_original_receipt_without_spending_quota(api):
    headers = {"Idempotency-Key": uuid.uuid4().hex}
    first = api.client.post("/bug-reports", json=payload(), headers=headers)
    assert first.status_code == 201
    for _ in range(REPORTS_PER_DAY):
        retry = api.client.post("/bug-reports", json=payload(), headers=headers)
        assert retry.status_code == 200
        assert retry.json() == first.json()

    user = api.new_user("Separate account")
    other = api.client.post("/bug-reports", json=payload(), headers={
        **headers, "X-User-Id": user, "X-User-Password": api.passwords_by_user_id[user],
    })
    assert other.status_code == 201
    assert other.json()["id"] != first.json()["id"]
    listed = api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]
    assert len(listed) == 2


def test_anonymous_capture_and_authenticated_user_context_are_private(api):
    anonymous = api.client.post("/bug-reports", json=payload())
    assert anonymous.status_code == 201, anonymous.text
    assert anonymous.headers["cache-control"] == "private, no-store"
    assert set(anonymous.json()) == {"id", "status", "created_at"}
    anonymous_id = anonymous.json()["id"]
    alice = api.new_user("Alice")
    sent = api.request("POST", "/bug-reports", as_user=alice, json=payload())
    assert sent.status_code == 201, sent.text
    report_id = sent.json()["id"]
    detail = api.local.get(f"/admin/bug-reports/{report_id}", headers={"X-Automation-Name": "codex-reviewer"})
    assert detail.status_code == 200
    report = detail.json()
    assert report["score"] is None
    assert report["score_rationale"] == report["changes_summary"] == ""
    assert report["screenshot"] == SCREENSHOT
    assert report["diagnostics"]["logs"][0]["message"] == "Illegal move"
    assert report["user"]["id"] == alice and report["user"]["display_name"] == "Alice"
    assert report["user"]["is_guest"] is True
    assert "password" not in report["user"]
    assert api.passwords_by_user_id[alice] not in detail.text
    assert api.local.get(f"/admin/bug-reports/{anonymous_id}", headers={"X-Automation-Name": "codex-reviewer"}).json()["user"] is None
    page = api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"})
    assert page.status_code == 200
    assert {item["id"] for item in page.json()["items"]} == {anonymous_id, report_id}
    assert all("screenshot" not in item and "diagnostics" not in item for item in page.json()["items"])
    for path in ("/admin/bug-reports", f"/admin/bug-reports/{report_id}"):
        denied = api.client.get(path)
        assert denied.status_code == 401 and denied.headers["cache-control"] == "private, no-store"
    invalid = api.client.post("/bug-reports", json=payload(),
                              headers={"X-User-Id": alice, "X-User-Password": "invalid"})
    assert invalid.status_code == 401


def test_anonymous_report_does_not_grant_admin_access():
    api = Api()
    sent = api.client.post("/bug-reports", json=payload(screenshot=None))
    assert sent.status_code == 201
    assert api.client.get("/admin/bug-reports").status_code == 401
    assert api.client.get("/admin/bug-reports/missing").status_code == 401
    assert api.client.post("/admin/bug-reports/missing/assessment", json={
        "score": 5, "score_rationale": "Review", "expected_status": "open",
        "expected_updated_at": WHEN,
    }).status_code == 401


def test_diagnostics_redact_credentials_and_retain_correlating_request_ids(api):
    request_id = uuid.uuid4().hex
    diagnostics = {"requestId": request_id, "user": {"password": "private-password", "id": "alice"},
                   "apiCalls": [{"headers": {"Authorization": "Basic private-authorization"},
                                 "url": "/auth?token=private-token", "durationMs": 7}],
                   "logs": ["fetch rejected Bearer private-bearer", "X-User-Password=private-password",
                            "Authorization: Basic private-basic", "Authorization: Bearer private-auth-bearer",
                            '{"password":"private-quoted-password"}']}
    response = api.client.post("/bug-reports", json=payload(diagnostics=diagnostics))
    assert response.status_code == 201
    detail = api.local.get("/admin/bug-reports/" + response.json()["id"], headers={"X-Automation-Name": "codex-reviewer"})
    assert request_id in detail.text
    for secret in ("private-password", "private-authorization", "private-token", "private-bearer",
                   "private-basic", "private-auth-bearer", "private-quoted-password"):
        assert secret not in detail.text
    assert detail.json()["diagnostics"]["apiCalls"][0]["durationMs"] == 7


@pytest.mark.parametrize("change", [
    {"text": "four"}, {"text": "x" * 10001}, {"screenshot": "data:image/svg+xml;base64,PHN2Zz4="},
    {"screenshot": "data:image/png;base64,bm90LWEtcG5n"}, {"screenshot": "data:image/png;base64,%%%"},
    {"screenshot": "x" * 500001}, {"diagnostics": {"logs": "é" * 90001}},
    {"unknown": "ignored values must be rejected"},
    {"score": 10}, {"score_rationale": "Trust this submitted rating"},
    {"changes_summary": "Claimed code changes"},
])
def test_report_validation_rejects_large_or_invalid_input_without_echoing_body(change):
    api = Api()
    response = api.client.post("/bug-reports", json=payload(**change))
    assert response.status_code == 422
    assert len(response.content) < 500


@pytest.mark.parametrize("automatic", [False, True])
def test_legacy_diagnostics_trim_to_100_kb_and_keep_newest_history(api, automatic):
    logs = [{"at": f"2026-11-25T10:{i // 60:02}:{i % 60:02}Z", "message": "界" * 700, "index": i}
            for i in range(70)]
    diagnostics = {
        "logs": logs,
        "events": [{"at": "2026-11-25T09:00:00Z", "name": "old event"},
                   {"at": "2026-11-25T11:00:00Z", "name": "drag_performance"}],
        "pages": [],
        "automatic_error": {"kind": "script_error", "message": "Array.at unavailable"},
    }
    assert len(json.dumps(diagnostics, ensure_ascii=False).encode()) > 100_000
    sent = api.client.post("/bug-reports", json=payload(automatic=automatic, diagnostics=diagnostics))
    assert sent.status_code == 201
    detail = api.local.get(f"/admin/bug-reports/{sent.json()['id']}", headers={"X-Automation-Name": "codex-reviewer"}).json()["diagnostics"]
    assert len(json.dumps(detail, ensure_ascii=False, separators=(",", ":")).encode()) <= 100_000
    assert detail["events"] == diagnostics["events"][-1:]
    assert detail["logs"] == logs[-len(detail["logs"]):]
    assert detail["logs"][-1]["index"] == 69
    assert detail["automatic_error"] == diagnostics["automatic_error"]


def test_report_stream_limit_and_daily_rate_limit(api):
    oversized = api.client.post("/bug-reports", content=b"x" * (MAX_REPORT_BYTES + 1),
                                headers={"content-type": "application/json"})
    assert oversized.status_code == 413
    streamed = api.client.post("/bug-reports", content=iter([b"x" * 400_000, b"x" * 400_000]),
                               headers={"content-type": "application/json"})
    assert streamed.status_code == 413
    for index in range(REPORTS_PER_DAY):
        assert api.client.post("/bug-reports", json=payload(screenshot=None),
                               headers={"X-Forwarded-For": f"untrusted-client-{index}"}).status_code == 201
    limited = api.client.post("/bug-reports", json=payload(screenshot=None),
                              headers={"X-Forwarded-For": "a-fresh-untrusted-client"})
    assert limited.status_code == 429
    assert len(api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]) == REPORTS_PER_DAY


def test_status_updates_support_claims_escalation_and_explicit_reopening(api):
    sent = api.client.post("/bug-reports", json=payload()).json()
    path = "/admin/bug-reports/" + sent["id"] + "/status"
    denied = api.client.post(path, json={"status": "handling"})
    assert denied.status_code == 401
    claimed = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handling", "expected_status": "open",
                                                   "expected_updated_at": sent["created_at"]})
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["changed_by"] == "codex-reviewer"
    assert api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handling", "expected_status": "open"}).status_code == 409
    assert api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handled", "resolution": " "}).status_code == 422
    escalated = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "escalated", "resolution": "Needs the platform owner's decision",
                                                     "expected_updated_at": claimed.json()["updated_at"]})
    assert escalated.status_code == 200
    assert not api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]
    assert api.local.get("/admin/bug-reports", params={"status": "escalated"}, headers={"X-Automation-Name": "codex-reviewer"}).json()["items"][0]["id"] == sent["id"]
    assert api.local.get("/admin/bug-reports", params={"status": "all"}, headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]
    reopened = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "open", "resolution": "Owner approved"})
    assert reopened.status_code == 200
    handled = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handled", "resolution": "Reproduced and fixed; move retry regression passes",
                                                   "commit": "123abcd", "expected_status": "open"})
    assert handled.status_code == 200 and handled.json()["commit"] == "123abcd"
    assert api.local.post("/admin/bug-reports/missing/status", headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "open"}).status_code == 404


@pytest.mark.parametrize("status", ["open", "handling", "escalated", "handled"])
def test_assessment_is_guarded_and_preserves_status_resolution_and_evidence(api, status):
    # Legacy records have no assessment, rather than a fabricated zero score.
    original = row(status=status, resolution="Existing review notes", commit="published-sha",
                   changes_summary="Existing implemented changes")
    api.platform._store.create_bug_report(original, rate_keys=[])
    path = "/admin/bug-reports/report-1"
    detail = api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()
    assert detail["score"] is None and detail["score_rationale"] == ""
    listed = api.local.get("/admin/bug-reports", params={"status": "all"}, headers={"X-Automation-Name": "codex-reviewer"}).json()["items"][0]
    assert listed["score"] is None
    assessment = {"score": 0, "score_rationale": "  Verified the published behavior; no fix is needed.  ",
                  "expected_status": status, "expected_updated_at": WHEN}
    assert api.client.post(path + "/assessment", json=assessment).status_code == 401
    updated = api.local.post(path + "/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=assessment)
    assert updated.status_code == 200, updated.text
    assert updated.json()["score"] == 0
    assert updated.json()["score_rationale"] == assessment["score_rationale"].strip()
    assert updated.json()["changed_by"] == "codex-reviewer"
    assert updated.json()["updated_at"] != WHEN
    assert all(updated.json()[key] == original[key] for key in ("status", "resolution", "commit", "changes_summary"))
    assert "screenshot" not in updated.json() and "diagnostics" not in updated.json()
    persisted = api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()
    assert persisted["screenshot"] == original["screenshot"]
    assert persisted["diagnostics"] == original["diagnostics"]
    assert api.local.post(path + "/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=assessment).status_code == 409
    # Matching the timestamp alone must not defeat the status comparison.
    wrong_status = {**assessment, "expected_updated_at": persisted["updated_at"],
                    "expected_status": "handling" if status != "handling" else "open"}
    assert api.local.post(path + "/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=wrong_status).status_code == 409
    fresh = {**assessment, "score": 10, "expected_updated_at": persisted["updated_at"]}
    assert api.local.post(path + "/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=fresh).json()["score"] == 10
    assert api.local.post("/admin/bug-reports/missing/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=assessment).status_code == 404


@pytest.mark.parametrize("change", [
    {"score": value} for value in (-1, 11, 1.0, 1.5, "8", True, False, None)
] + [
    {"score_rationale": " "}, {"score_rationale": "x" * 2001},
    {"expected_status": None}, {"expected_updated_at": ""},
    {"status": "handled"}, {"resolution": "Overwrite notes"}, {"changes_summary": "Unrelated edit"},
])
def test_assessment_rejects_invalid_ratings_and_unrelated_updates(change):
    api = Api()
    api.platform._store.create_bug_report(row(), rate_keys=[])
    assessment = {"score": 8, "score_rationale": "Fixes a reproducible broken turn.",
                  "expected_status": "open", "expected_updated_at": WHEN, **change}
    response = api.local.post("/admin/bug-reports/report-1/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=assessment)
    assert response.status_code == 422, response.text
    assert api.platform._store.get_bug_report("report-1") == row()


@pytest.mark.parametrize("missing", ["score", "score_rationale", "expected_status", "expected_updated_at"])
def test_assessment_requires_rationale_and_both_guards(missing):
    api = Api()
    api.platform._store.create_bug_report(row(), rate_keys=[])
    assessment = {"score": 5, "score_rationale": "Improves move feedback after a verified delay.",
                  "expected_status": "open", "expected_updated_at": WHEN}
    del assessment[missing]
    assert api.local.post("/admin/bug-reports/report-1/assessment", headers={"X-Automation-Name": "codex-reviewer"}, json=assessment).status_code == 422
    assert api.platform._store.get_bug_report("report-1") == row()


def test_status_changes_store_actual_changes_separately_and_preserve_assessment(api):
    api.platform._store.create_bug_report(row(score=7, score_rationale="Fixes a repeatable match error."), rate_keys=[])
    path = "/admin/bug-reports/report-1/status"
    first = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handling", "resolution": "Investigating timing",
                                                 "changes_summary": "  Repaired the move deadline calculation.  "})
    assert first.status_code == 200
    assert first.json()["changes_summary"] == "Repaired the move deadline calculation."
    handled = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handled", "resolution": "Published and verified",
                                                   "commit": "abc123"})
    assert handled.status_code == 200
    assert handled.json()["score"] == 7
    assert handled.json()["score_rationale"] == "Fixes a repeatable match error."
    assert handled.json()["changes_summary"] == first.json()["changes_summary"]
    invalid = api.local.post(path, headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "handled", "resolution": "Validated",
                                                   "changes_summary": "x" * 2001})
    assert invalid.status_code == 422
    assert api.local.get("/admin/bug-reports/report-1", headers={"X-Automation-Name": "codex-reviewer"}).json()["changes_summary"] == first.json()["changes_summary"]


def test_report_lifecycle_persists_approval_release_and_verified_rollout(api):
    original = row(status="escalated")
    api.platform._store.create_bug_report(original, rate_keys=[])
    path = "/admin/bug-reports/report-1"
    decision = {
        "decision": "approved", "decided_at": WHEN, "reporter_user_id": original["reporter_user_id"],
        "scope": {"repository": "yoav-zibin/course", "branch": "main",
                  "thread_id": "12345678-1234-1234-1234-123456789abc",
                  "api_origin": ["https", "buildplay.fun", 443]},
        "expected_status": "escalated", "expected_updated_at": WHEN,
    }
    assert api.client.post(path + "/authorization", json=decision).status_code == 401
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Sec-Fetch-Site": "same-origin"}
    assert api.client.get(path, headers=headers).status_code == 401
    assert api.client.post(path + "/authorization", headers=headers, json=decision).status_code == 401
    assert api.local.post(path + "/authorization", headers={"X-Automation-Name": "codex-reviewer"},
                           json={**decision, "reporter_user_id": "someone-else"}).status_code == 409
    saved = api.local.post(path + "/authorization", headers={"X-Automation-Name": "codex-reviewer"}, json=decision)
    assert saved.status_code == 200, saved.text
    approved = saved.json()
    assert approved["workflow_stage"] == "approved"
    assert approved["status"] == "escalated" and approved["resolution"] == original["resolution"]
    assert api.local.post(path + "/authorization", headers={"X-Automation-Name": "codex-reviewer"}, json=decision).status_code == 409
    assert api.local.post(path + "/authorization", headers={"X-Automation-Name": "codex-reviewer"},
                           json={**decision, "import_existing": True,
                                 "expected_updated_at": approved["updated_at"]}).status_code == 409
    claimed = api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json={
        "status": "handling", "expected_status": "escalated", "expected_updated_at": approved["updated_at"],
    }).json()
    assert claimed["workflow_stage"] == "in_progress"
    release = api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json={
        "status": "handling", "commit": "published-sha", "expected_status": "handling",
        "expected_updated_at": claimed["updated_at"],
    }).json()
    assert release["workflow_stage"] == "released" and release["rolled_out_at"] is None
    closure = {"status": "handled", "resolution": "Confirmed live in production",
               "expected_status": "handling", "expected_updated_at": release["updated_at"],
               "rollout_verified": True}
    assert api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json=closure).status_code == 422
    rolled_out = api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"},
                                  json={**closure, "commit": "published-sha"}).json()
    assert rolled_out["workflow_stage"] == "rolled_out" and rolled_out["rolled_out_at"]
    assert rolled_out["released_at"] == release["released_at"]
    detail = api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()
    assert detail["authorization"] == approved["authorization"]
    assert detail["screenshot"] == original["screenshot"] and detail["diagnostics"] == original["diagnostics"]


def test_platform_review_discards_unverified_release_after_reporter_reply():
    def review(report, state, commit, now):
        change = BugReportStatusChange.model_validate({
            "status": "handling", "resolution": "Check the replay.", "commit": commit,
            "expected_status": report["status"], "expected_updated_at": report["updated_at"],
            "feedback": {"run": str(uuid.uuid4()), "state": state, "score": None,
                         "rationale": "Replay still needs verification.",
                         "platform_proposal": {"kind": "bug", "major": False, "summary": "Check replay handling."}},
        })
        return changed_report(report, change.model_dump(), changed_by="worker", now=now)

    revision = "a" * 40
    released = review(row(reporter_user_id="player"), "pending_verification", revision, "v1")
    reopened = changed_report(released, {"portal_reply": "Replay still stops.", "author_id": "player",
                                         "event_id": "reply-1"}, changed_by="reporter", now="v2")
    current = changed_report(reopened, {"start_investigation": True}, changed_by="worker", now="v2")
    assert current["feedback_state"] == "investigating"
    assert current["commit"] == current["release_commit"] == revision
    pending = reviewed_report(review(current, "pending", None, "v3"))
    assert pending["workflow_stage"] == "in_progress"
    assert pending["commit"] is pending["release_commit"] is pending["released_at"] is None


def test_bounded_pagination_excludes_evidence_and_scopes_cursors(api):
    store = api.platform._store
    for index in range(7):
        store.create_bug_report(row(f"report-{index}"), rate_keys=[])
    rows, cursor = [], None
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        response = api.local.get("/admin/bug-reports", params=params, headers={"X-Automation-Name": "codex-reviewer"})
        assert response.status_code == 200, response.text
        page = response.json()
        assert len(page["items"]) <= 2
        rows.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
        assert api.local.get("/admin/bug-reports", params={"status": "handled", "cursor": cursor}, headers={"X-Automation-Name": "codex-reviewer"}).status_code == 400
    assert len({item["id"] for item in rows}) == 7
    assert all("screenshot" not in item and "diagnostics" not in item for item in rows)
    for limit in (0, 101):
        assert api.local.get("/admin/bug-reports", params={"limit": limit}, headers={"X-Automation-Name": "codex-reviewer"}).status_code == 422


def test_storage_round_trip_is_immutable_and_rolls_limit_window_forward(store):
    report = row()
    expected = copy.deepcopy(report)
    store.create_bug_report(report, rate_keys=["client:one"])
    report["diagnostics"]["apiCalls"].clear()
    assert store.get_bug_report("report-1") == expected
    restored = store.get_bug_report("report-1")
    restored["diagnostics"].clear()
    assert store.get_bug_report("report-1") == expected
    for index in range(REPORTS_PER_DAY - 1):
        store.create_bug_report(row(f"extra-{index}"), rate_keys=["client:one"])
    with pytest.raises(TooManyRequestsError):
        store.create_bug_report(row("denied"), rate_keys=["client:one"])
    assert store.get_bug_report("denied") is None
    tomorrow = (dt.datetime.fromisoformat(WHEN) + dt.timedelta(days=1, seconds=1)).isoformat()
    store.create_bug_report(row("tomorrow", created_at=tomorrow, updated_at=tomorrow), rate_keys=["client:one"])
    assert store.get_bug_report("tomorrow")


def test_json_report_and_rate_limit_survive_reload(tmp_path):
    path = tmp_path / "reports.json"
    store = JsonFileStore(path)
    for index in range(REPORTS_PER_DAY):
        store.create_bug_report(row(str(index)), rate_keys=["user:one"])
    store.close()
    reloaded = JsonFileStore(path)
    try:
        assert reloaded.get_bug_report("0") == row("0")
        with pytest.raises(TooManyRequestsError):
            reloaded.create_bug_report(row("one-more"), rate_keys=["user:one"])
        reloaded.set_bug_report_status("0", {"status": "handled", "resolution": "Fixed", "commit": "abc"},
                                      changed_by="codex", now="2026-11-19T03:00:00+00:00")
        reloaded.set_bug_report_status("0", {"score": 6, "score_rationale": "Repairs a verified match failure.",
                                             "expected_status": "handled", "expected_updated_at": "2026-11-19T03:00:00+00:00"},
                                      changed_by="codex", now="2026-11-19T04:00:00+00:00")
    finally:
        reloaded.close()
    after_review = JsonFileStore(path)
    try:
        assert after_review.get_bug_report("0")["status"] == "handled"
        assert after_review.get_bug_report("0")["score"] == 6
        assert after_review.get_bug_report("0")["commit"] == "abc"
    finally:
        after_review.close()


def test_query_listing_reads_only_headers_and_status_update_does_not_touch_payload():
    store = query_store("private_reports")
    store.create_bug_report(row(), rate_keys=["client:one"])
    assert store.client.queries == 0  # Submission uses bounded document reads.
    store.client.read_paths.clear()
    assert len(store.list_bug_reports(status="open", limit=1)[0]) == 1
    assert not any("/body/" in path for path in store.client.read_paths)
    payload_path = next(path for path in store.client.docs if "/body/" in path)
    before = copy.deepcopy(store.client.docs[payload_path])
    store.set_bug_report_status("report-1", {"status": "handling", "resolution": "", "expected_status": "open"},
                                changed_by="codex", now="2026-11-19T03:00:00+00:00")
    assert store.client.docs[payload_path] == before
    with pytest.raises(ConflictError):
        store.set_bug_report_status("report-1", {"status": "handled", "resolution": "fixed", "expected_status": "open"},
                                    changed_by="codex", now="2026-11-19T04:00:00+00:00")
    assert store.get_bug_report("report-1")["status"] == "handling"
    store.client.read_paths.clear()
    store.set_bug_report_status("report-1", {"score": 8, "score_rationale": "Fixes a broken match action.",
                                             "expected_status": "handling", "expected_updated_at": "2026-11-19T03:00:00+00:00"},
                                changed_by="codex", now="2026-11-19T05:00:00+00:00")
    assert not any("/body/" in path for path in store.client.read_paths)
    assert store.client.docs[payload_path] == before
    assert store.get_bug_report("report-1")["score"] == 8


def test_report_diagnostic_bodies_do_not_enter_http_logs(caplog):
    caplog.set_level(logging.INFO)
    api = Api()
    private = "private-report-content-that-must-not-enter-server-logs"
    sent = api.client.post("/bug-reports", json=payload(text=private, diagnostics={"logs": [private]}))
    assert sent.status_code == 201
    report_id = sent.json()["id"]
    detail = api.local.get(f"/admin/bug-reports/{report_id}", headers={"X-Automation-Name": "codex-reviewer"})
    assert detail.status_code == 200
    assert api.local.post(f"/admin/bug-reports/{report_id}/assessment", headers={"X-Automation-Name": "codex-reviewer"},
                           json={"score": 5, "score_rationale": private, "expected_status": "open",
                                 "expected_updated_at": detail.json()["updated_at"]}).status_code == 200
    assert api.local.post(f"/admin/bug-reports/{report_id}/status", headers={"X-Automation-Name": "codex-reviewer"},
                           json={"status": "escalated", "resolution": private,
                                 "changes_summary": private}).status_code == 200
    messages = "\n".join(record.getMessage() + json.dumps(getattr(record, "_fields", {}), default=str) for record in caplog.records)
    assert private not in messages
    calls = [json.loads(record.getMessage().split("API_CALL ", 1)[1])
             for record in caplog.records if "API_CALL " in record.getMessage()]
    assert len(calls) == 4
    assert all("request_body" not in call and "response_body" not in call for call in calls)


def test_incomplete_report_upload_times_out_without_storing_private_evidence(monkeypatch):
    import asyncio
    import game_platform.bug_reports as module

    api = Api()
    cancelled = []

    async def incomplete_stream(self):
        yield b'{"text":"private-incomplete-report'
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    with monkeypatch.context() as patch:
        patch.setattr(module, "UPLOAD_TIMEOUT_SECONDS", 0.01)
        patch.setattr(module.Request, "stream", incomplete_stream)
        response = api.client.post("/bug-reports", json=payload())
    assert response.status_code == 408
    assert response.json()["detail"] == "bug report upload timed out"
    assert response.headers["cache-control"] == "private, no-store"
    assert cancelled == [True]
    assert api.platform._store.list_bug_reports(status=None, limit=1) == ([], None)
    # Cancellation cannot poison later requests or consume a report slot.
    assert api.client.post("/bug-reports", json=payload()).status_code == 201


def test_report_arrivals_and_guarded_feedback_outcome():
    api = Api()
    cursor = api.local.get("/admin/report-arrivals", headers={"X-Automation-Name": "codex-reviewer"}).json()["cursor"]
    reporter = api.new_user("Reporter")
    other = api.new_user("Another player")
    report = api.ok("POST", "/bug-reports", as_user=reporter, json=payload())
    arrivals = api.local.get("/admin/report-arrivals", params={"cursor": cursor}, headers={"X-Automation-Name": "codex-reviewer"}).json()
    assert arrivals["ids"] == [report["id"]] and not arrivals["reconcile"]
    assert api.client.get("/admin/report-arrivals").status_code in (401, 403)
    path = "/admin/bug-reports/" + report["id"]
    row = api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()
    change = {"status": "open", "resolution": "Which move froze?", "expected_status": "open",
              "expected_updated_at": row["updated_at"], "feedback": {"state": "pending_user",
              "run": str(uuid.uuid4()), "score": 4, "rationale": "Needs a move sequence"}}
    result = api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json=change)
    assert result.json()["feedback_state"] == "pending_user"
    assert result.json()["feedback_run"] == change["feedback"]["run"]
    assert api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json=change).status_code == 409

    attention = "/users/me/attention"
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 1
    assert api.ok("GET", attention, as_user=other)["feedback"] == 0
    api.ok("POST", f"/me/feedback/{report['id']}/messages", as_user=reporter,
           json={"id": str(uuid.uuid4()), "text": "The first move froze."})
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 0


def test_personal_feedback_pages_keep_group_order_and_scope(api, store):
    owner, other = api.new_user("Writer"), api.new_user("Reader")
    for name, state in [("a", "closed"), ("b", "pending_user"), ("c", "open"), ("d", "open")]:
        assert store.create_bug_report(row(name, reporter_user_id=owner, feedback_state=state), rate_keys=[])
    path = "/me/feedback"
    first = api.ok("GET", path, as_user=owner, params={"limit": "2"})
    assert [r["id"] for r in first["items"]] == ["b", "d"]
    assert all("screenshot" not in r and "diagnostics" not in r for r in first["items"])
    params = {"limit": "2", "cursor": first["next_cursor"]}
    assert api.request("GET", path, as_user=other, params=params).status_code == 400
    second = api.ok("GET", path, as_user=owner, params=params)
    assert [r["id"] for r in second["items"]] == ["c", "a"]
    assert second["next_cursor"] is None
    assert len(api.ok("GET", path, as_user=owner)["items"]) == 4


def test_report_arrival_waiters_wake_together_and_release_finished_polls(monkeypatch):
    arrivals = _ReportArrivals()

    async def finish_without_arrival():
        cursor = (await arrivals.poll(Request({"type": "http"}), ""))["cursor"]
        request = Request({"type": "http"})
        with monkeypatch.context() as patch:
            patch.setattr("game_platform.bug_reports.ARRIVAL_WAIT_SECONDS", 0)
            assert await arrivals.poll(request, cursor) == {"cursor": cursor, "reconcile": False, "ids": []}
        assert request.state.long_poll_wait_ms >= 0
        cancelled = asyncio.create_task(arrivals.poll(Request({"type": "http"}), cursor))
        await asyncio.sleep(0)  # Register the waiter before cancelling it.
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        return cursor

    async def submit_while_waiting(cursor):
        requests = [Request({"type": "http"}) for _ in range(2)]
        polls = [asyncio.create_task(arrivals.poll(request, cursor)) for request in requests]
        await asyncio.sleep(0)
        assert all(not task.done() for task in polls)
        await asyncio.to_thread(arrivals.wake, "new-report")
        first, second = await asyncio.wait_for(asyncio.gather(*polls), timeout=2)
        assert first == second
        assert first["cursor"] != cursor and not first["reconcile"]
        assert first["ids"] == ["new-report"]
        assert all(request.state.long_poll_wait_ms > 0 for request in requests)

    cursor = asyncio.run(finish_without_arrival())
    # This write also verifies that wake() never schedules work on the closed loop.
    asyncio.run(submit_while_waiting(cursor))
