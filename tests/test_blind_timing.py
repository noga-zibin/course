"""Shared deadline and attribution checks for the disposable browser fixture."""

from hashlib import sha256
from io import StringIO
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from game_platform.e2e import blind_timing


@pytest.fixture
def fixture_server(monkeypatch):
    state = SimpleNamespace(now=10, elapsed=1, calls=0)
    monkeypatch.setattr(blind_timing, "monotonic_ns", lambda: state.now)

    def mutate(*, caller_id):
        state.calls += 1
        state.now += state.elapsed
        return SimpleNamespace(id="private-match", moves=(1,))

    platform = SimpleNamespace(create_match=mutate, join_match=mutate, accept_invite=mutate, make_move=mutate)
    app = FastAPI()
    log = StringIO()
    app.add_middleware(blind_timing._Timing, platform=platform, deadline_ns=20, output=log)

    @app.post("/matches/example/moves")
    def move():
        platform.make_move(caller_id="private-player")
        return {"ok": True}

    with TestClient(app) as client:
        state.post = lambda key: client.post("/matches/example/moves", headers={"x-blind-request-id": key})
        state.rows = lambda: [json.loads(line) for line in log.getvalue().splitlines()]
        yield state


def test_private_receipt_binds_one_worker_call(fixture_server):
    server = fixture_server
    key = "a" * 32
    assert server.post("bad").status_code == 400
    assert server.post(key).json() == {"ok": True}
    assert server.post(key).status_code == 400
    assert server.calls == 1
    assert server.rows() == [{}, {
        "id": key, "operation": "move", "moves": 1,
        "account": sha256(b"private-player").hexdigest()[:20],
        "match": sha256(b"private-match").hexdigest()[:20],
        "start_ns": "10", "end_ns": "11",
    }, {}]


def test_deadline_crossing_invalidates_receipt_and_stops_new_calls(fixture_server):
    server = fixture_server
    server.elapsed = 10
    assert server.post("b" * 32).status_code == 408
    assert server.post("c" * 32).status_code == 408
    assert server.calls == 1
    assert server.rows() == [{}, {}]
