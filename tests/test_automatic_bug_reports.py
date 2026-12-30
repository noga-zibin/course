"""Automatic errors are labelled, deduplicated and cannot spend manual quota."""

import pytest

from game_platform.bug_reports import REPORTS_PER_DAY
from game_platform.json_file_store import JsonFileStore
from game_platform.store import InMemoryStore
from game_platform.tests.helpers import Api
from game_platform.tests.test_bug_reports import SCREENSHOT, api, store, payload, row


def test_automatic_metadata_identity_and_evidence_are_server_controlled(api):
    user = api.new_user("Reporter")
    sent = api.request("POST", "/bug-reports", as_user=user, json=payload(
        automatic=True, text="Automatic error: password=private-auto-password",
        diagnostics={"automatic_error": {"kind": "error", "message": "Authorization: Bearer private-auto-token",
                                         "stack": "at render (/portal:4:2)", "url": "/portal"},
                     "user": {"id": "somebody-else"}}))
    assert sent.status_code == 201
    detail = api.local.get("/admin/bug-reports/" + sent.json()["id"], headers={"X-Automation-Name": "codex-reviewer"}).json()
    assert detail["automatic"] is True
    assert detail["screenshot"] is None
    assert detail["reporter_user_id"] == detail["user"]["id"] == user
    assert "private-auto-password" not in detail["text"]
    assert "private-auto-token" not in str(detail["diagnostics"])
    assert detail["diagnostics"]["automatic_error"]["stack"] == "at render (/portal:4:2)"
    header = api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"][0]
    assert header["automatic"] is True
    assert "diagnostics" not in header and "screenshot" not in header


def test_old_and_new_manual_reports_default_to_manual(api):
    api.platform._store.create_bug_report(row("historical"), rate_keys=[])
    response = api.client.post("/bug-reports", json=payload())
    assert response.status_code == 201
    assert set(response.json()) == {"id", "status", "created_at"}
    for report_id in ["historical", response.json()["id"]]:
        detail = api.local.get("/admin/bug-reports/" + report_id, headers={"X-Automation-Name": "codex-reviewer"}).json()
        assert detail["automatic"] is False
        assert detail["screenshot"] == SCREENSHOT
    assert all(item["automatic"] is False for item in api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"])


@pytest.mark.parametrize("automatic", ["true", "false", 0, 1, None, []])
def test_automatic_flag_requires_a_boolean(api, automatic):
    assert api.client.post("/bug-reports", json=payload(automatic=automatic)).status_code == 422


def test_repeated_automatic_error_is_suppressed_without_spending_slots(api):
    automatic = payload(automatic=True, diagnostics={"automatic_error": {
        "kind": "error", "message": "Board render failed", "stack": "at render (/portal:4:2)", "url": "/portal"},
        "session": "first", "logs": [{"at": 1}]})
    first = api.client.post("/bug-reports", json=automatic)
    assert first.status_code == 201
    for index in range(REPORTS_PER_DAY + 2):
        automatic["diagnostics"]["session"] = str(index)
        automatic["diagnostics"]["logs"] = [{"at": index}]
        duplicate = api.client.post("/bug-reports", json=automatic)
        assert duplicate.status_code == 200
        assert duplicate.json() == {"status": "duplicate"}
    assert len(api.local.get("/admin/bug-reports", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]) == 1
    for index in range(REPORTS_PER_DAY):
        assert api.client.post("/bug-reports", json=payload(text=f"Manual report number {index}")).status_code == 201
    assert api.client.post("/bug-reports", json=payload()).status_code == 429


def test_web_game_failure_stages_are_allowlisted_and_deduplicate_independently(api):
    report = payload(automatic=True, text="Automatic client error (game_error): TypeError", diagnostics={
        "automatic_error": {"kind": "game_error", "message": "TypeError", "stack": "12:34"},
        "context": {"platform": "web", "portalBundle": "a" * 32},
    })
    error = report["diagnostics"]["automatic_error"]
    for stage in ("presentation_evaluation", "scene_preparation", "move_handling", "private-stage", None):
        if stage is None:
            error.pop("gameFailureStage")
        else:
            error["gameFailureStage"] = stage
        result = api.client.post("/bug-reports", json=report)
        if stage is None:
            assert result.json() == {"status": "duplicate"}
            continue
        assert result.status_code == 201
        detail = api.local.get("/admin/bug-reports/" + result.json()["id"],
                               headers={"X-Automation-Name": "codex-reviewer"}).json()
        stored_error = detail["diagnostics"]["automatic_error"]
        if stage == "private-stage":
            assert "gameFailureStage" not in stored_error
        else:
            assert stored_error["gameFailureStage"] == stage
        assert api.client.post("/bug-reports", json=report).json() == {"status": "duplicate"}


def test_automatic_and_manual_daily_quotas_are_independent(api):
    for automatic in (True, False):
        for index in range(REPORTS_PER_DAY):
            response = api.client.post("/bug-reports", json=payload(automatic=automatic, text=f"Report {automatic} number {index}"))
            assert response.status_code == 201, response.text
        assert api.client.post("/bug-reports", json=payload(automatic=automatic, text=f"Extra report {automatic}")).status_code == 429
    assert len(api.local.get("/admin/bug-reports", params={"limit": 100}, headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]) == 2 * REPORTS_PER_DAY


def test_manual_unlimited_policy_does_not_exempt_automatic_error_storms(api):
    from game_platform.tests.test_bug_report_quotas import configured, verified_user

    owner = verified_user(api, "Approved reporter", "google")
    enabled = configured(api, [owner])
    for index in range(REPORTS_PER_DAY):
        assert enabled.request("POST", "/bug-reports", as_user=owner,
                               json=payload(automatic=True, text=f"Unexpected exception {index}")).status_code == 201
    assert enabled.request("POST", "/bug-reports", as_user=owner,
                           json=payload(automatic=True, text="Unexpected overflow exception")).status_code == 429
    assert enabled.request("POST", "/bug-reports", as_user=owner,
                           json=payload(text="A considered manual report after automatic errors")).status_code == 201


def test_automatic_dedupe_expires_and_identity_is_part_of_fingerprint(store):
    initial = row("initial", automatic=True, reporter_user_id="alice")
    assert store.create_bug_report(initial, rate_keys=["client:shared", "user:alice"]) is True
    later = row("duplicate", automatic=True, reporter_user_id="alice",
                created_at="2026-11-19T02:04:59+00:00")
    assert store.create_bug_report(later, rate_keys=["client:shared", "user:alice"]) is False
    assert store.get_bug_report("duplicate") is None
    assert store.create_bug_report(row("bob", automatic=True, reporter_user_id="bob"),
                                   rate_keys=["client:shared", "user:bob"]) is True
    expired = row("expired", automatic=True, reporter_user_id="alice", created_at="2026-11-19T02:05:00+00:00")
    assert store.create_bug_report(expired, rate_keys=["client:shared", "user:alice"]) is True


def test_automatic_dedupe_and_independent_quota_survive_json_restart(tmp_path):
    path = tmp_path / "automatic.json"
    initial = JsonFileStore(path)
    try:
        assert initial.create_bug_report(row("first", automatic=True), rate_keys=["client:shared"]) is True
    finally:
        initial.close()
    restarted = JsonFileStore(path)
    try:
        assert restarted.create_bug_report(row("same-again", automatic=True), rate_keys=["client:shared"]) is False
        assert restarted.get_bug_report("same-again") is None
        for index in range(REPORTS_PER_DAY):
            assert restarted.create_bug_report(row(f"manual-{index}"), rate_keys=["client:shared"]) is True
        assert restarted.create_bug_report(row("same-after-manual", automatic=True), rate_keys=["client:shared"]) is False
        assert restarted.create_bug_report(row("different-auto", automatic=True, text="A separate unexpected exception"),
                                           rate_keys=["client:shared"]) is True
    finally:
        restarted.close()


def test_query_automatic_dedupe_is_shared_and_failed_report_does_not_claim_fingerprint(monkeypatch):
    from game_platform.query_store import QueryStore
    from game_platform.tests.fake_firestore import query_store

    store = query_store("automatic_report_recovery")
    report = row("auto-retry", automatic=True)
    header = store.ref("bug_reports", report["id"])
    original = store.raw_put

    def fail_header(ref, data):
        if ref.path == header.path:
            raise RuntimeError("simulated automatic report-header failure")
        return original(ref, data)

    with monkeypatch.context() as patch:
        patch.setattr(store, "raw_put", fail_header)
        with pytest.raises(RuntimeError, match="simulated automatic report-header failure"):
            store.create_bug_report(report, rate_keys=["client:shared"])
    assert not header.get().exists
    assert not header.collection("body").document("report").get().exists
    assert store.create_bug_report(report, rate_keys=["client:shared"]) is True
    other_process = QueryStore(store.client, namespace=store.namespace)
    store.client.read_paths.clear()
    assert other_process.create_bug_report(row("auto-duplicate", automatic=True), rate_keys=["client:shared"]) is False
    assert not any("/body/" in path for path in store.client.read_paths)
    assert store.client.queries == 0
    assert other_process.get_bug_report("auto-duplicate") is None


@pytest.mark.parametrize("error", [
    *({"kind": "http_error", "message": f"HTTP {status} GET /health"}
      for status in (408, 502, 503, 504)),
    {"kind": "unhandled_rejection", "message": "Network request failed"},
    {"kind": "script_error", "message": "Script error. (/:0:0)", "stack": "Script error. (/:0:0)"},
    {"kind": "script_error", "message": "script_error", "stack": "0:0\n0:0"},
    {"kind": "script_error", "message": "Script error."},
])
def test_old_automatic_noise_is_acknowledged_without_queueing_or_spending_quota(api, error):
    body = payload(automatic=True, diagnostics={"automatic_error": error})
    response = api.client.post("/bug-reports", json=body)
    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert not api.platform._store.list_bug_reports(status=None, limit=1)[0]
    assert api.client.post("/bug-reports", json={**body, "automatic": False}).status_code == 201


def test_automatic_filter_preserves_actionable_errors_and_ignores_incidental_gateway_history(api):
    for error in ({"kind": "script_error", "message": "script_error", "stack": "0:0\n35:0"},
                  {"kind": "script_error", "message": "Script error.", "stack": "at render (/portal:12:3)"},
                  {"kind": "http_error", "message": "HTTP 500 GET /health"}):
        body = payload(automatic=True, diagnostics={"automatic_error": error, "apiCalls": [{"status": 504}]})
        assert api.client.post("/bug-reports", json=body).status_code == 201


def test_forbidden_write_operations_survive_review_and_deduplicate_per_operation(api):
    message = "HTTP 403 POST"
    text = f"Automatic client error (http_error): {message}"
    for operation, expected in (("matches", "matches"), ("messaging", "messaging"),
                                ({"route": "/fixture-private-path"}, "unknown")):
        error = {"kind": "http_error", "message": message, "stack": "", "method": "POST", "status": 403,
                 "operation": operation}
        body = payload(automatic=True, text=text, diagnostics={"automatic_error": error})
        sent = api.client.post("/bug-reports", json=body)
        assert sent.status_code == 201
        detail = api.local.get("/admin/bug-reports/" + sent.json()["id"],
                               headers={"X-Automation-Name": "codex-reviewer"}).json()
        assert detail["diagnostics"]["automatic_error"] == {**error, "operation": expected}
        assert api.client.post("/bug-reports", json=body).json() == {"status": "duplicate"}


def test_get_conflict_reports_store_safe_correlation_and_deduplicate_by_operation():
    api = Api(store=InMemoryStore())
    user = api.new_user("Reporter")
    caller_id = "fedcba9876543210"
    header = "X-BuildPlay-Conflict-Id"
    caller_response = api.client.get("/v2/games", headers={"X-Request-Id": caller_id})
    assert caller_response.status_code == 409
    assert caller_response.headers["X-Request-Id"] == caller_id
    assert header not in caller_response.headers

    catalog = api.client.get("/v2/builder/games")
    matches = api.request("GET", "/v2/match-rows", as_user=user)
    assert catalog.status_code == matches.status_code == 409
    assert catalog.headers[header] == catalog.headers["X-Request-Id"]
    assert matches.headers[header] == matches.headers["X-Request-Id"]
    message = "HTTP 409 GET"
    error = {"kind": "http_error", "message": message, "stack": "", "method": "GET", "status": 409}
    for operation, request_id, expected_operation, expected_id in (
        ("game_catalog", catalog.headers[header], "game_catalog", catalog.headers[header]),
        ("matches", matches.headers[header], "matches", matches.headers[header]),
        ("account", "private-header", "account", None),
        ("/private-route", catalog.headers[header], "unknown", None),
    ):
        report = payload(automatic=True, text=f"Automatic client error (http_error): {message}",
                         diagnostics={"automatic_error": {
                             **error, "operation": operation, "requestId": request_id,
                             "url": "/private-path?q=private-query", "detail": "private-body",
                         }})
        sent = api.client.post("/bug-reports", json=report)
        assert sent.status_code == 201
        stored = api.platform._store.get_bug_report(sent.json()["id"])
        assert stored is not None
        expected = {**error, "operation": expected_operation}
        if expected_id:
            expected["requestId"] = expected_id
        assert stored["diagnostics"]["automatic_error"] == expected
        report["diagnostics"]["automatic_error"]["requestId"] = caller_id
        assert api.client.post("/bug-reports", json=report).json() == {"status": "duplicate"}


def test_sign_in_failures_keep_only_allowed_steps_and_request_ids(api):
    message = "HTTP 403 POST"
    text = f"Automatic client error (http_error): {message}"
    error = {"kind": "http_error", "message": message, "stack": "", "method": "POST", "status": 403,
             "operation": "sign_in"}
    for fields, expected in (
        ({"signInStep": "email_verify", "requestId": "0123456789abcdef"},
         {"signInStep": "email_verify", "requestId": "0123456789abcdef"}),
        ({"signInStep": "email_start", "requestId": "https://example.test/?token=private"},
         {"signInStep": "email_start"}),
        ({"signInStep": "/auth/private-account", "requestId": "0123456789abcdef"}, {}),
    ):
        body = payload(automatic=True, text=text, diagnostics={"automatic_error": {**error, **fields}})
        sent = api.client.post("/bug-reports", json=body)
        assert sent.status_code == 201
        detail = api.local.get("/admin/bug-reports/" + sent.json()["id"],
                               headers={"X-Automation-Name": "codex-reviewer"}).json()
        assert detail["diagnostics"]["automatic_error"] == {**error, **expected}
        body["diagnostics"]["automatic_error"]["requestId"] = "fedcba9876543210"
        assert api.client.post("/bug-reports", json=body).json() == {"status": "duplicate"}


def test_stale_web_entry_reports_from_old_clients_are_acknowledged(api, tmp_path, monkeypatch):
    manifest = tmp_path / "entry.json"
    monkeypatch.setattr("game_platform.bug_reports.PORTAL_ENTRY", manifest)
    current = f"/static/app/_expo/static/js/web/index-{'b' * 32}.js"
    old = f"/static/app/_expo/static/js/web/index-{'a' * 32}.js"
    manifest.write_text('{"scripts":["' + current + '"]}')
    legacy = payload(automatic=True, text=f"Automatic client error (resource_error): {old}", diagnostics={})
    queued = payload(automatic=True, diagnostics={
        "automatic_error": {"kind": "resource_error", "message": "resource_error"},
        "context": {"platform": "web", "portalBundle": "a" * 32},
    })
    for body in (legacy, queued):
        assert api.client.post("/bug-reports", json=body).json() == {"status": "ignored"}
    assert not api.platform._store.list_bug_reports(status=None, limit=1)[0]
    assert api.client.post("/bug-reports", json={**legacy, "automatic": False}).status_code == 201
    for url in (current, "/static/unrelated.js"):
        error = {"kind": "resource_error", "message": url, "url": url}
        body = payload(automatic=True, diagnostics={"automatic_error": error, "context": queued["diagnostics"]["context"]})
        assert api.client.post("/bug-reports", json=body).status_code == 201
    manifest.unlink()
    assert api.client.post("/bug-reports", json=queued).status_code == 201
