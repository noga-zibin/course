"""Build sends no credentials and only uses local authoring routes."""

import json

import pytest

from game_platform import game_builder, game_traces
from game_platform.agent_import import GameSubmission
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api
from game_platform.tests.test_agent_import import payload


def test_builder_stages_over_loopback_without_credentials(monkeypatch):
    store = query_store("private_trace_credentials")
    api = Api(store=store)
    agent = game_builder.BuildAgent("builder", "http://127.0.0.1")
    body = GameSubmission.model_validate(payload())
    requests = []

    def send(origin, path, *, body, method, timeout):
        requests.append((path, body))
        result = api.builder.request(method or "POST", path, json=body)
        assert result.is_success, result.text
        return result.json()

    monkeypatch.setattr(game_builder, "request_json", send)
    monkeypatch.setattr("game_platform.agent_import.verify_submission", lambda body, **kwargs: {})
    monkeypatch.setattr(game_traces, "run_server_checks_subprocess", lambda body: {"passed": True})
    try:
        common = agent.stage_tests(body, lambda stage: None)
        row = game_traces.submission_by_id(store, common["submission_id"])
        assert row["ui_required"]
        assert game_traces.load_submission_body(store, row) == body.model_dump()
        assert set(common) == {"submission_id"}
        assert api.client.get("/game-test/submission", params=common).status_code == 401
        response = api.builder.get("/game-test/submission", params=common)
        assert response.json()["body"] == body.model_dump(exclude={"hidden_alternative_names"})
        recorded = json.dumps([requests, store.client.docs, response.json()], ensure_ascii=False, default=str)
        assert "game_addition_request_id_and_secret" not in recorded
    finally:
        api.client.close()
        store.close()


def test_old_submission_is_not_publishable_and_audit_read_strips_plaintext():
    store = query_store("legacy_trace_credentials")
    try:
        submission_id = "b" * 32
        ref = store.ref(game_traces.TRACE_KIND, submission_id)
        legacy = {"kind": "submission", "chunks": 1, "secret_hash": "legacy"}
        store.raw_put(ref, legacy)
        body = {"name": "Legacy", "game_addition_request_id_and_secret": "legacy-game-secret"}
        store.raw_put(ref.collection("chunks").document("000000"), {"text": game_traces.canonical_json(body)})
        assert game_traces.submission_by_id(store, submission_id) is None
        assert game_traces.load_submission_body(store, {"id": submission_id, **legacy}) == {"name": "Legacy"}
    finally:
        store.close()


@pytest.mark.parametrize("stored", [False, True])
def test_invalid_authoring_payload_is_rejected(stored):
    store = query_store("trace_invalid_credential")
    api = Api(store=store)
    try:
        if stored:
            row = game_traces.record_submission(store, game_name="Invalid", body_dict={})
            response = api.builder.post("/game-test/server-check", json={"submission_id": row["id"]})
        else:
            response = api.builder.post("/game-test/submissions", json={"game_name": "Invalid", "body": {}})
        assert response.status_code == 422
    finally:
        api.client.close()
        store.close()


@pytest.mark.parametrize("method,path", [
    ("GET", "/admin/maintenance"), ("GET", "/game-proposals"), ("DELETE", "/games/a"),
    ("POST", "/games"), ("POST", "/games/declarative"), ("PATCH", "/games/a"),
    ("POST", "/games/a/unpublish"), ("PATCH", "/games/../admin/users"),
    ("PATCH", "/games/%2e%2e%2fadmin"), ("GET", "//example.test/games/schema"),
])
def test_builder_transport_rejects_unrelated_requests(monkeypatch, method, path):
    monkeypatch.setattr(game_builder.HTTP, "open", lambda *a, **kw: pytest.fail("unexpected network call"))
    with pytest.raises(game_builder.BuildError):
        game_builder.request_json("http://127.0.0.1:8003", path, method=method)
    with pytest.raises(game_builder.BuildError):
        game_builder.request_json("https://example.test", "/games/schema")


def test_build_check_worker_has_no_inherited_credentials_or_network(monkeypatch):
    import subprocess
    import sys

    from game_platform.game_builder_worker import environment

    monkeypatch.setenv("TEST_SERVICE_TOKEN", "sentinel")
    assert "TEST_SERVICE_TOKEN" not in environment()
    if sys.platform != "linux":
        pytest.skip("Linux process policy")
    code = """
import os, socket, resource
from game_platform.game_builder_worker import restrict
restrict(cpu_seconds=20)
from game_platform.game_builder_javascript import plan_events
source = "function planUiEvents(){return [{type:'tap', id:'target'}]}"
assert plan_events(source, '[{}, {}, null]', 0.05, 16 * 1024**2, 256 * 1024) == '[{"type":"tap","id":"target"}]'
assert 'TEST_SERVICE_TOKEN' not in os.environ
assert os.geteuid() != 0
assert resource.getrlimit(resource.RLIMIT_FSIZE) == (0, 0)
assert resource.getrlimit(resource.RLIMIT_AS)[0] <= 768 * 1024**2
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise AssertionError('socket opened')
"""
    subprocess.run([sys.executable, "-c", code], env=environment(), timeout=30, check=True)

@pytest.mark.parametrize("body", [
    {}, {"defer_publication": True}, {"build_id": "a" * 32},
    {"build_id": "other", "defer_publication": True},
    {"build_id": "a" * 32, "defer_publication": 1},
])
def test_builder_transport_requires_a_deferred_conversation(monkeypatch, body):
    monkeypatch.setattr(game_builder.HTTP, "open", lambda *a, **kw: pytest.fail("unexpected network call"))
    with pytest.raises(game_builder.BuildError, match="deferred"):
        game_builder.request_json("http://127.0.0.1:8003", "/game-test/submissions", body=body)
