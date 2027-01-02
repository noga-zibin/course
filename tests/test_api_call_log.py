"""The per-call API_CALL log line: every API call, with its route template,
result, timings, sizes, bodies and external-service calls."""

import asyncio
import json
import logging
import threading

import pytest

from game_platform import observability
from game_platform.observability import (
    REQUEST_ID,
    begin_call_stats,
    end_call_stats,
    timed_external,
)
from game_platform.tests.helpers import Api


def _api_calls(caplog) -> list[dict]:
    calls = []
    for record in caplog.records:
        message = record.getMessage()
        if "API_CALL " in message:
            calls.append(json.loads(message.split("API_CALL ", 1)[1]))
    return calls


@pytest.fixture(autouse=True)
def _capture_api_calls(caplog):
    caplog.set_level(logging.INFO, logger="game_platform.events")


def test_request_diagnostics_do_not_block_the_event_loop(monkeypatch, caplog):
    loop_thread = threading.get_ident()
    reads = []
    writes = []
    original_info = observability.logger.info

    def read_rss():
        reads.append(threading.get_ident())
        return 1024 * len(reads)

    def info(*args, **kwargs):
        writes.append((threading.get_ident(), REQUEST_ID.get()))
        original_info(*args, **kwargs)

    monkeypatch.setattr(observability, "_read_rss", read_rss)
    monkeypatch.setattr(observability.logger, "info", info)

    async def app(scope, receive, send):
        assert threading.get_ident() == loop_thread
        with timed_external("fixture"):
            await send({"type": "http.response.start", "status": 200})
            await send({"type": "http.response.body", "body": b"ok"})

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        if message["type"] == "http.response.start":
            assert dict(message["headers"])[b"server-timing"].startswith(b"app;dur=")

    async def run():
        monitor = observability.Monitor()
        middleware = observability.RequestLogMiddleware(app, monitor=lambda: monitor)
        for path in ("/", "/static/app/main.js", "/favicon.ico"):
            scope = {"type": "http", "method": "GET", "path": path}
            await middleware(scope, receive, send)
            assert REQUEST_ID.get() is None
            assert end_call_stats(scope["state"]["request_id"]) is None

    asyncio.run(run())
    [call] = _api_calls(caplog)
    assert "API_CALL " + json.dumps(call, ensure_ascii=False, separators=(",", ":")) in caplog.messages
    assert len(reads) == 2 and loop_thread not in reads
    [(writer, request_id)] = writes
    assert writer != loop_thread
    assert request_id == call["request_id"]
    assert call["external_calls"]["fixture"]["calls"] == 1
    assert call["memory_rss_before_bytes"] == 1024
    assert call["memory_rss_after_bytes"] == 2048
    assert call["memory_rss_delta_bytes"] == 1024


def test_every_api_call_is_logged_with_its_route_template(api: Api, caplog):
    user_id = api.new_user("Alice")
    api.request("GET", f"/users/{user_id}", as_user=user_id)

    calls = _api_calls(caplog)
    by_route = {(call["method"], call["route"]): call for call in calls}
    assert ("POST", "/users") in by_route
    assert ("GET", "/users/<user_id>") in by_route

    call = by_route[("GET", "/users/<user_id>")]
    assert call["status"] == 200
    assert call["result"] == "ok"
    assert call["handler"] == "get_user"
    assert call["path"] == f"/users/{user_id}"
    assert call["duration_s"] >= 0
    assert call["duration_ms"] >= 0
    assert call["cpu_s"] >= 0
    assert call["request_arrived_at"].endswith("Z")
    assert call["response_sent_at"].endswith("Z")
    assert call["response_sent_at"] >= call["request_arrived_at"]
    assert isinstance(call["request_bytes"], int)
    assert call["response_bytes"] > 0
    assert call["external_calls"] == {}
    assert call["request_id"]


def test_request_and_response_bodies_are_logged_redacted(api: Api, caplog):
    user_id = api.new_user("Bob")

    calls = _api_calls(caplog)
    created = [call for call in calls if (call["method"], call["route"]) == ("POST", "/users")][
        -1
    ]
    assert created["request_body"]["display_name"] == "Bob"
    # The created user's password comes back in the response: it must not
    # land in the log in the clear.
    assert created["response_body"]["password"] == "<redacted>"
    assert created["response_body"]["id"] == user_id


def test_failed_call_logs_error_status_and_route_template(api: Api, caplog):
    response = api.request("GET", "/users/no-such-user")
    assert response.status_code == 404

    calls = _api_calls(caplog)
    failed = [call for call in calls if call["route"] == "/users/<user_id>"][-1]
    assert failed["status"] == 404
    assert failed["result"] == "error"


def test_push_device_endpoint_is_redacted_from_request_query_and_bodies(api: Api, caplog):
    user = api.new_user("Phone owner")
    endpoint = "expo:ExponentPushToken[private-device]"
    response = api.request("POST", "/push/native-subscriptions", as_user=user,
                           json={"token": endpoint.removeprefix("expo:"), "platform": "ios"})
    assert response.status_code == 201
    api.ok("GET", "/push/subscriptions", as_user=user)
    api.ok("DELETE", "/push/subscriptions", as_user=user, params={"endpoint": endpoint})
    calls = [call for call in _api_calls(caplog)
             if call["route"] in {"/push/subscriptions", "/push/native-subscriptions"}]
    assert len(calls) == 3
    assert calls[0]["request_body"]["token"] == "<redacted>"
    assert calls[0]["response_body"]["endpoint"] == "<redacted>"
    assert calls[1]["response_body"][0]["endpoint"] == "<redacted>"
    assert calls[2]["query"]["endpoint"] == "<redacted>"
    assert "private-device" not in caplog.text
    invalid = api.request("POST", "/push/subscriptions", as_user=user,
                          json={"endpoint": endpoint, "keys": {"p256dh": "invalid", "auth": "invalid"}})
    assert invalid.status_code == 422
    failed = _api_calls(caplog)[-1]
    assert failed["response_body"]["detail"][0]["loc"] == ["body", "endpoint"]
    assert failed["response_body"]["detail"][0]["input"] == "<redacted>"
    assert "private-device" not in caplog.text


@pytest.mark.parametrize("path", ["/me/legacy-clubs", "/api/clubs/auth/transfer"])
def test_club_transfer_proofs_are_omitted_on_both_legs(path):
    for root in ("", "/api"):
        assert observability._omit_request_bodies({"path": root + path, "root_path": root})


def test_static_requests_are_not_logged(api: Api, caplog):
    api.client.get("/static/does-not-exist.js")

    assert not any(
        call["route"].startswith("/static") for call in _api_calls(caplog)
    )


def test_push_auth_and_rejected_verification_codes_do_not_reach_logs(api: Api, caplog):
    user = api.new_user("Browser owner")
    auth = "private-browser-auth"
    invalid = api.request("POST", "/push/subscriptions", as_user=user,
        json={"endpoint": "https://push.example.com/private-browser",
              "keys": {"p256dh": "invalid", "auth": auth}})
    assert invalid.status_code == 422
    call = _api_calls(caplog)[-1]
    assert call["request_body"]["keys"]["auth"] == "<redacted>"
    errors = call["response_body"]["detail"]
    assert next(row for row in errors if row["loc"][-1] == "auth")["input"] == "<redacted>"
    assert auth not in caplog.text
    for code in (739251, [739251]):
        invalid = api.request("POST", "/auth/email/verify",
                              json={"verification_id": "fake", "code": code})
        assert invalid.status_code == 422
        errors = _api_calls(caplog)[-1]["response_body"]["detail"]
        assert next(row for row in errors if row["loc"][-1] == "code")["input"] == "<redacted>"
    assert "739251" not in caplog.text


def test_timed_external_records_on_the_current_request():
    token = REQUEST_ID.set("test-request")
    try:
        begin_call_stats("test-request")
        with timed_external("firestore"):
            pass
        with timed_external("firestore"):
            pass
        with timed_external("model_api"):
            pass
        stats = end_call_stats("test-request")
    finally:
        REQUEST_ID.reset(token)
    assert stats is not None
    snapshot = stats.snapshot()
    assert snapshot["firestore"]["calls"] == 2
    assert snapshot["firestore"]["seconds"] >= 0
    assert snapshot["model_api"]["calls"] == 1
    assert end_call_stats("test-request") is None


def test_timed_external_is_a_no_op_without_a_request():
    token = REQUEST_ID.set(None)
    try:
        with timed_external("firestore"):
            pass
    finally:
        REQUEST_ID.reset(token)
