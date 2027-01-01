"""End-to-end HTTP flow for the /game-test traces: submissions, the
server-check run, move rows, match verification, status, and the POST
/games gate, over a fake-Firestore QueryStore."""

import asyncio
import json
import pathlib

import pytest
from starlette.requests import Request

from game_platform import game_traces as gt
from game_platform import request_limits as limits
from game_platform.scaling_service import ScalablePlatform
from game_platform.tests.fake_firestore import FakeClient, query_store
from game_platform.tests.helpers import Api

BODY = json.loads(
    (
        pathlib.Path(__file__).resolve().parent.parent
        / "examples"
        / "agent-game.json"
    ).read_text()
)
PLAYERS = [
    {
        "id": "human-1",
        "kind": "human",
        "display_name": "Player 1",
        "picture_url": "",
        "max_loss": 0,
    }
]
STATES = [{"n": 0}, {"n": 1}, {"n": 2}, {"n": 3}]


@pytest.fixture
def api():
    store = query_store("tracens", FakeClient())
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(
        store=store, computer_move_delay_seconds=0
    )
    return api


def test_javascript_evaluates_isolated_snippets_before_submission(api):
    path = "/game-test/javascript"
    first = api.ok("POST", path, json={"source": """
        globalThis.scratch = 3;
        ({count: scratch * 4, network: typeof fetch, files: typeof require})
    """})
    assert first == {"ok": True, "result": {"count": 12, "network": "undefined", "files": "undefined"}}
    second = api.ok("POST", path, json={"source": "typeof scratch"})
    assert second == {"ok": True, "result": "undefined"}


def test_authoring_retries_share_rate_and_cpu_budget(api, monkeypatch):
    rate = api.client.app.state.game_validation_rate
    now = 0
    cpu = {"process_cpu_percent": 80, "machine_cpu_percent": 0}
    pressure = False
    monkeypatch.setattr(rate.buckets, "clock", lambda: now)
    monkeypatch.setattr(rate, "cpu_usage", lambda: cpu)
    monkeypatch.setattr(rate, "cpu_pressure", lambda: pressure)
    play_path = "/game-test/play"
    candidate = {"submission_id": "missing"}

    overloaded = api.builder.post(play_path, json=candidate)
    assert overloaded.status_code == 503
    assert overloaded.headers["Retry-After"] == "30"
    assert overloaded.headers["X-BuildPlay-Busy"] == "1"

    cpu["process_cpu_percent"] = 10
    pressure = True
    assert api.builder.post(play_path, json=candidate).status_code == 503

    pressure = False
    for _ in range(6):
        assert api.builder.post(play_path, json=candidate).status_code == 404
    javascript = "/game-test/javascript"
    limited = api.builder.post(javascript, json={"source": "1 + 1"})
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "1"
    assert limited.headers["X-BuildPlay-Busy"] == "1"
    assert limited.headers["Cache-Control"] == "private, no-store"

    now += 0.25
    assert api.builder.post(play_path, json=candidate).headers["Retry-After"] == "1"
    now += 0.25
    assert api.builder.post(javascript, json={"source": "1 + 1"}).json() == {"ok": True, "result": 2}
    assert api.builder.post(play_path, json=candidate).status_code == 429


def test_play_wait_requires_one_explicit_local_header(api, monkeypatch):
    path = "/game-test/play"
    body = {"submission_id": "missing"}
    header = "X-BuildPlay-Wait-For-Authoring"
    calls = []

    async def wait():
        calls.append("wait")

    def missing(store, submission_id):
        calls.append(submission_id)

    monkeypatch.setattr(api.client.app.state.game_validation_rate, "wait_for_authoring", wait)
    monkeypatch.setattr(gt, "submission_by_id", missing)
    assert api.client.post(path, json=body, headers={header: "1"}).status_code == 401
    assert calls == []
    for headers in ({}, {header: "0"}, [(header, "1"), (header, "1")]):
        assert api.builder.post(path, json=body, headers=headers).status_code == 404
    assert calls == ["missing"] * 3
    calls.clear()
    assert api.builder.post(path, json=body, headers={header: "1"}).status_code == 404
    assert calls == ["wait", "missing"]


def test_play_wait_observes_one_author_and_releases_on_cancellation(api, monkeypatch):
    request = Request({"type": "http", "app": api.client.app})
    rate = request.app.state.game_validation_rate
    monkeypatch.setattr(limits, "AUTHORING_WAIT_SECONDS", 30)

    async def check():
        with limits.acquire_game_validation(request):
            first = asyncio.create_task(rate.wait_for_authoring())
            await asyncio.sleep(0)
            second = asyncio.create_task(rate.wait_for_authoring())
            await asyncio.sleep(0)
            assert second.done() and not first.done()
            await second
            # The waiter leaves the shared permit available to a public probe.
            with limits.acquire_game_validation(request, public_probe=True):
                pass
            await asyncio.sleep(0)
            assert not first.done()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            replacement = asyncio.create_task(rate.wait_for_authoring())
            await asyncio.sleep(0)
            assert not replacement.done()
        # Release is a notification only. Another author may still win the slot.
        with limits.acquire_game_validation(request):
            await asyncio.wait_for(replacement, timeout=2)
        assert rate.authoring_waiter is None

    asyncio.run(check())


def test_play_wait_expiry_preserves_admission_and_busy_headers(api, monkeypatch):
    request = Request({"type": "http", "app": api.client.app})
    rate = request.app.state.game_validation_rate
    monkeypatch.setattr(limits, "AUTHORING_WAIT_SECONDS", 0)
    monkeypatch.setattr(rate.buckets, "clock", lambda: 0.)

    def play():
        return api.builder.post("/game-test/play", headers={"X-BuildPlay-Wait-For-Authoring": "1"},
                                json={"submission_id": "missing"})

    with limits.acquire_game_validation(request):
        busy = play()
        assert busy.status_code == 429 and busy.headers["Retry-After"] == "15"
        assert busy.headers["X-BuildPlay-Busy"] == "1"
        assert rate.authoring_waiter is None
    monkeypatch.setattr(rate, "cpu_pressure", lambda: True)
    pressured = play()
    assert pressured.status_code == 503 and pressured.headers["Retry-After"] == "30"
    monkeypatch.setattr(rate, "cpu_pressure", lambda: False)
    for _ in range(5):
        assert play().status_code == 404
    limited = play()
    assert limited.status_code == 429 and limited.headers["Retry-After"] == "1"


@pytest.mark.parametrize(("source", "profile", "error"), [
    ("while (true) {}", "server", "time limit"),
    ("({toJSON() { while (true) {} }})", "server", "time limit"),
    ("new ArrayBuffer(32 * 1024 * 1024)", "ui", "out of memory"),
    ("'x'.repeat(70000)", "scratch", "too large"),
])
def test_javascript_evaluation_enforces_sandbox_limits(api, source, profile, error):
    result = api.ok("POST", "/game-test/javascript",
                    json={"source": source, "profile": profile})
    assert result["ok"] is False
    assert error in result["error"]


def submit(api, body=BODY):
    response = api.request("POST",
        "/game-test/submissions",
        json={"game_name": body["name"], "body": body},
    )
    assert response.status_code == 201, response.text
    return response.json()["submission_id"]


def play_verified_match(
    api, submission_id, mode, resolution, orientation
):
    session = f"{mode}-{resolution}-{orientation}"
    config = {
        "num_players": 1,
        "resolution": resolution,
        "orientation": orientation,
        "human_player_index": None,
    }
    for i in range(3):
        response = api.request("POST",
            "/game-test/moves",
            json={
                "submission_id": submission_id,
                "session_id": session,
                "mode": mode,
                "config": config,
                "player_index": 0,
                "move_number": i,
                "state": STATES[i],
                "view": STATES[i],
                "move": {"add": 1},
            },
        )
        assert response.status_code == 201, response.text
        assert len(response.json()["md5"]) == 32
    response = api.request("POST",
        "/game-test/verify-match",
        json={
            "submission_id": submission_id,
            "session_id": session,
            "mode": mode,
            "config": config,
            "players": PLAYERS,
            "pot": 0,
            "match_seed": 7,
            "states": STATES,
            "moves": [{"player_index": 0, "move": {"add": 1}} for _ in range(3)],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["verified"] is True


def run_full_flow(api, body):
    """Drive the whole recorded /game-test flow for an import body over HTTP:
    step 1 submission, step 2 server check, steps 3+5 verified matches for
    every resolution/orientation, step 4 computer configs. Returns
    (submission_id, server-check report). Assumes the counter example's
    one-player shape (states {n:0..3}, moves {add: 1})."""
    submission_id = submit(api, body)
    response = api.request("POST",
        "/game-test/server-check",
        json={"submission_id": submission_id},
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["passed"], report
    for mode in (gt.MODE_PASS_AND_PLAY, gt.MODE_MULTIPLAYER):
        for resolution in gt.RESOLUTIONS:
            for orientation in gt.ORIENTATIONS:
                play_verified_match(
                    api,
                    submission_id,
                    mode,
                    resolution["label"],
                    orientation,
                )
    from game_platform.agent_import import GameImport

    pairs = gt.step4_required_pairs(GameImport.model_validate(body))
    for count, seat in pairs:
        config = {
            "num_players": count,
            "resolution": gt.RESOLUTIONS[0]["label"],
            "orientation": gt.ORIENTATIONS[0],
            "human_player_index": seat,
        }
        for j in range(gt.STEP4_MIN_MOVES_PER_CONFIG):
            response = api.request("POST",
                "/game-test/moves",
                json={
                    "submission_id": submission_id,
                    "session_id": f"computers-{count}-{seat}",
                    "mode": gt.MODE_AGAINST_COMPUTERS,
                    "config": config,
                    "player_index": seat,
                    "move_number": j,
                    "state": {"n": j},
                    "view": {"n": j},
                    "move": {"add": 1},
                },
            )
            assert response.status_code == 201, response.text
    return submission_id, report


def test_get_submission_roundtrip(api):
    submission_id = "0" * 32
    response = api.request("GET", "/game-test/submission", params={"submission_id": submission_id})
    assert response.status_code == 404
    submission_id = submit(api, {**BODY, "hidden_alternative_names": ["Former Counter"]})
    response = api.request("GET", "/game-test/submission", params={"submission_id": submission_id})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["submission_id"] == submission_id
    assert data["game_name"] == BODY["name"]
    from game_platform.agent_import import GameImport

    assert data["body"] == GameImport.model_validate(BODY).model_dump(exclude={"hidden_alternative_names"})


def test_submission_with_broken_code_is_rejected_and_not_stored(api):
    broken = {**BODY, "server_code": "const game = {};"}
    response = api.request("POST",
        "/game-test/submissions",
        json={"game_name": BODY["name"], "body": broken},
    )
    assert response.status_code == 422, response.text
    assert "erification" in response.text
    assert gt.matching_submission(api.platform._store, None, None) is None


def test_public_submission_rejects_projection_and_accepts_an_omitted_view(api):
    public = {**BODY, "all_state_public": True}
    response = api.request("POST",
        "/game-test/submissions",
        json={"game_name": BODY["name"], "body": public},
    )
    assert response.status_code == 422
    assert "omit viewFor" in response.json()["detail"]
    assert gt.matching_submission(api.platform._store, None, None) is None

    public["server_code"] += "\ndelete game.viewFor;"
    submission_id = submit(api, body=public)
    check = api.ok("POST", "/game-test/server-check", json={
        "submission_id": submission_id,
    })
    assert check["passed"], check


def test_submission_rejects_legacy_game_secret(api):
    response = api.client.post(
        "/game-test/submissions",
        json={"secret": "some-other-secret-0123", "game_name": "x", "body": BODY},
    )
    assert response.status_code == 401
    assert api.local.post("/game-test/submissions", json={
        "secret": "obsolete", "game_name": "x", "body": BODY,
    }).status_code == 422


def test_verify_match_rejects_a_tampered_state(api):
    submission_id = submit(api)
    config = {
        "num_players": 1,
        "resolution": gt.RESOLUTIONS[0]["label"],
        "orientation": "vertical",
        "human_player_index": None,
    }
    tampered = [dict(state) for state in STATES]
    tampered[2] = {"n": 99}
    response = api.request("POST",
        "/game-test/verify-match",
        json={
            "submission_id": submission_id,
            "session_id": "s1",
            "mode": "pass_and_play",
            "config": config,
            "players": PLAYERS,
            "pot": 0,
            "match_seed": 7,
            "states": tampered,
            "moves": [{"player_index": 0, "move": {"add": 1}} for _ in range(3)],
        },
    )
    assert response.status_code == 422


def test_verify_match_against_computers_allows_a_capped_end(api):
    # Step 4 sessions are verified by replay too, strict about the
    # single-player turn, but a session stopped at the move cap may end
    # mid-match — the same payload as pass-and-play must end terminally.
    submission_id = submit(api)
    config = {
        "num_players": 1,
        "resolution": gt.RESOLUTIONS[0]["label"],
        "orientation": "vertical",
        "human_player_index": 0,
    }
    payload = {
        "submission_id": submission_id,
        "session_id": "s1",
        "config": config,
        "players": PLAYERS,
        "pot": 0,
        "match_seed": 7,
        "states": STATES[:3],
        "moves": [{"player_index": 0, "move": {"add": 1}} for _ in range(2)],
    }
    response = api.request("POST",
        "/game-test/verify-match",
        json={**payload, "mode": "against_computers"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["verified"] is True
    response = api.request("POST",
        "/game-test/verify-match", json={**payload, "mode": "pass_and_play"}
    )
    assert response.status_code == 422


SESSION_CONFIG = {
    "num_players": 1,
    "resolution": gt.RESOLUTIONS[0]["label"],
    "orientation": "vertical",
    "human_player_index": None,
}


def start_session(api, submission_id, session_id="sess-1", mode="pass_and_play"):
    response = api.request("POST",
        "/game-test/sessions",
        json={
            "submission_id": submission_id,
            "session_id": session_id,
            "mode": mode,
            "config": SESSION_CONFIG,
            "players": PLAYERS,
            "pot": 0,
            "match_seed": 7,
            "initial_state": {"n": 0},
            "initial_turn": ["human-1"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def append_move(api, submission_id, session_id, n, state_after=None, turn_after="auto"):
    if turn_after == "auto":
        turn_after = ["human-1"] if n < 3 else None
    response = api.request("POST",
        f"/game-test/sessions/{session_id}/moves",
        json={
            "submission_id": submission_id,
            "player_index": 0,
            "move": {"add": 1},
            "view": {"n": n - 1},
            "state_after": state_after if state_after is not None else {"n": n},
            "turn_after": turn_after,
        },
    )
    return response


def test_session_records_moves_incrementally_and_finishes(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    for n in (1, 2):
        response = append_move(api, submission_id, "sess-1", n)
        assert response.status_code == 201, response.text
        assert response.json() == {"move_count": n, "finished": False}
    # Nothing is verified yet: the match is still in progress.
    status = api.request("GET", "/game-test/status", params={"submission_id": submission_id}).json()
    assert status["steps"]["step3"]["verified"] == 0
    # The terminal move finishes and verifies the match on the spot.
    response = append_move(api, submission_id, "sess-1", 3)
    assert response.status_code == 201, response.text
    assert response.json() == {"move_count": 3, "finished": True}
    status = api.request("GET", "/game-test/status", params={"submission_id": submission_id}).json()
    assert status["steps"]["step3"]["verified"] == 1
    assert status["steps"]["step3"]["missing"] == []
    # No open session remains to resume.
    data = api.request("GET", "/game-test/open-session", params={"submission_id": submission_id}).json()
    assert data["session"] is None


def test_session_open_session_returns_the_resume_payload(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    append_move(api, submission_id, "sess-1", 1)
    append_move(api, submission_id, "sess-1", 2)
    data = api.request("GET", "/game-test/open-session", params={"submission_id": submission_id}).json()
    session = data["session"]
    assert session["session_id"] == "sess-1"
    assert session["mode"] == "pass_and_play"
    assert session["move_count"] == 2
    assert session["states"] == [{"n": 0}, {"n": 1}, {"n": 2}]
    assert session["moves"] == [
        {"player_index": 0, "move": {"add": 1}},
        {"player_index": 0, "move": {"add": 1}},
    ]
    assert session["turns"] == [["human-1"], ["human-1"], ["human-1"]]
    assert session["match_seed"] == 7


def test_session_rejects_a_tampered_state_and_keeps_the_prefix(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    response = append_move(api, submission_id, "sess-1", 1, state_after={"n": 99})
    assert response.status_code == 422, response.text
    # The failed move recorded nothing; the correct move still lands.
    data = api.request("GET", "/game-test/open-session", params={"submission_id": submission_id}).json()
    assert data["session"]["move_count"] == 0
    response = append_move(api, submission_id, "sess-1", 1)
    assert response.status_code == 201, response.text


def test_session_append_is_idempotent_for_a_retried_move(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    response = append_move(api, submission_id, "sess-1", 1)
    assert response.status_code == 201
    # Same move posted again (its first response was lost on the wire):
    # it succeeds as a duplicate and is not recorded twice.
    response = append_move(api, submission_id, "sess-1", 1)
    assert response.status_code == 201, response.text
    assert response.json()["duplicate"] is True
    assert response.json()["move_count"] == 1


def test_session_close_finishes_a_capped_computer_session(api):
    submission_id = submit(api)
    config = {**SESSION_CONFIG, "human_player_index": 0}
    response = api.request("POST",
        "/game-test/sessions",
        json={
            "submission_id": submission_id,
            "session_id": "sess-4",
            "mode": "against_computers",
            "config": config,
            "players": PLAYERS,
            "pot": 0,
            "match_seed": 7,
            "initial_state": {"n": 0},
            "initial_turn": ["human-1"],
        },
    )
    assert response.status_code == 201, response.text
    for n in (1, 2):
        response = api.request("POST",
            "/game-test/sessions/sess-4/moves",
            json={
                "submission_id": submission_id,
                "player_index": 0,
                "move": {"add": 1},
                "view": {"n": n - 1},
                "state_after": {"n": n},
                "turn_after": ["human-1"],
            },
        )
        assert response.status_code == 201, response.text
    response = api.request("POST",
        "/game-test/sessions/sess-4/close",
        json={"submission_id": submission_id},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"finished": True, "moves_verified": 2}
    # Step 4 counts the pair from the session's move rows.
    status = api.request("GET", "/game-test/status", params={"submission_id": submission_id}).json()
    assert status["steps"]["step4"]["done"] is True


def test_new_session_abandons_the_previous_open_one(api):
    submission_id = submit(api)
    start_session(api, submission_id, session_id="sess-a")
    start_session(api, submission_id, session_id="sess-b")
    data = api.request("GET", "/game-test/open-session", params={"submission_id": submission_id}).json()
    assert data["session"]["session_id"] == "sess-b"
    response = api.request("POST",
        "/game-test/sessions/sess-b/abandon",
        json={"submission_id": submission_id},
    )
    assert response.status_code == 200, response.text
    data = api.request("GET", "/game-test/open-session", params={"submission_id": submission_id}).json()
    assert data["session"] is None


def play_counter_candidate(api, body=BODY, *, submission_id=None):
    if submission_id is None:
        submission_id = submit(api, body)
        report = api.ok("POST", "/game-test/server-check", json={"submission_id": submission_id})
        assert report["passed"], report
    common = {"submission_id": submission_id}
    result = api.ok("POST", "/game-test/play", json=common)
    for _ in range(5):
        if result["status"] == "published":
            break
        assert result["status"] == "playing", result
        result = api.ok("POST", "/game-test/play", json={
            **common, "revision": result["revision"], "events": [{"type": "tap", "id": "add"}] * 3,
        })
    assert result["status"] == "published", result
    assert len(result["completed"]) == len(gt.RESOLUTIONS)
    assert api.ok("POST", "/game-test/play", json=common)["game_id"] == result["game_id"]
    return submission_id, result


def test_full_flow_publishes_only_after_declarative_play(api):
    response = api.request("POST", "/games", json=BODY)
    assert response.status_code == 422
    assert "Game testing is incomplete" in response.text

    submission_id, report = run_full_flow(api, BODY)
    assert report["states_visited"] >= 4
    assert report["terminal_states"] >= 1
    assert api.request("POST", "/games", json=BODY).status_code == 422

    common = {"submission_id": submission_id}
    before = api.ok("POST", "/game-test/play", json=common)
    preview = api.ok("POST", "/game-test/play", json={**common, "suggest": True})
    assert preview["suggested_events"] == [{"type": "tap", "id": "add"}] * 3
    assert api.ok("POST", "/game-test/play", json=common) == before

    _, published = play_counter_candidate(api, submission_id=submission_id)
    game = api.ok("GET", "/games/" + published["game_id"])
    assert game["name"] == BODY["name"]
    assert game["published"]
    status = api.ok("GET", "/game-test/status", params={"submission_id": submission_id})
    assert status["complete"] and status["gaps"] == []


def test_declarative_play_checks_the_requested_winner_and_revision(api):
    package = json.loads((pathlib.Path(__file__).resolve().parents[1] /
                          "games" / "declarative" / "tictactoe.json").read_text())
    package.update(category="abstract-strategy", popularity_score=50)
    submission = submit(api, body=package)
    common = {"submission_id": submission}
    assert api.request("POST", "/game-test/play", json=common).status_code == 422
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    initial = api.ok("POST", "/game-test/play", json=common)
    assert initial["goal"] == {"type": "win", "player_index": 0}

    def events(cells):
        return [{"type": "tap", "id": f"cell_{cell}"} for cell in cells]

    assert api.request("POST", "/game-test/play", json={
        **common, "revision": initial["revision"], "events": events([0, 0]),
    }).status_code == 422
    assert api.ok("POST", "/game-test/play", json=common)["move_count"] == 0

    wrong = api.ok("POST", "/game-test/play", json={
        **common, "revision": initial["revision"], "events": events([0, 3, 1, 4, 8, 5]),
    })
    assert wrong["status"] == "restart_required"
    assert not wrong["completed"]
    retry = api.ok("POST", "/game-test/play", json={
        **common, "revision": initial["revision"], "events": events([0]),
    })
    assert retry["stale_revision"] and retry["move_count"] == 6
    restarted = api.ok("POST", "/game-test/play", json={**common, "revision": wrong["revision"], "restart": True})
    winner = api.ok("POST", "/game-test/play", json={
        **common, "revision": restarted["revision"], "events": events([0, 3, 1, 4, 2, 8]),
    })
    assert winner["events_applied"] == 5
    assert winner["goal"] == {"type": "win", "player_index": 1}
    assert winner["move_count"] == 0
    assert winner["completed"][0]["outcome"]["winner_ids"] == ["authoring-seat-0"]


def test_local_worker_can_complete_the_recorded_test_flow(api):
    from game_platform.agent_import import GameImport, prepare

    original = GameImport.model_validate(BODY)
    game = api.client.app.state.platform.import_agent_game(
        name=original.name, description=original.description,
        rules=original.game_rules(), code=original.client_code,
        server_code=original.server_code, game_schemas=original.game_schemas(),
        import_package=prepare(original, changed_fields=set()),
    )
    body = json.loads(json.dumps({**BODY, "game_id": game.id}))
    body["declarative_ui"]["piece_types"]["token"]["color"] = "#abcdef"
    submission_id, report = run_full_flow(api, body)
    assert report["passed"], report
    other = submit(api, {**body, "name": "A separate draft"})
    assert other != submission_id
    selection = {"submission_id": submission_id}
    assert api.ok("GET", "/game-test/status", params={"submission_id": other})["submission"]["id"] == other
    assert api.client.get("/game-test/status", params=selection, auth=("test", "unrelated")).status_code == 401
    stored = api.request("GET", "/game-test/submission", params=selection)
    assert stored.status_code == 200, stored.text
    assert stored.json()["submission_id"] == submission_id
    status = api.request("GET", "/game-test/status", params=selection)
    assert status.status_code == 200, status.text
    assert status.json()["complete"] is True, status.text

    # Sessions use the same submission, including persisted-body parsing.
    start_session(api, submission_id)
    opened = api.request("GET", "/game-test/open-session", params=selection)
    assert opened.status_code == 200, opened.text
    assert opened.json()["session"]["session_id"] == "sess-1"
    appended = api.request("POST", "/game-test/sessions/sess-1/moves", json={
        "submission_id": submission_id, "player_index": 0,
        "move": {"add": 1}, "view": STATES[0],
        "state_after": STATES[1], "turn_after": ["human-1"],
    })
    assert appended.status_code == 201, appended.text
    abandoned = api.request("POST", "/game-test/sessions/sess-1/abandon", json={
        "submission_id": submission_id,
    })
    assert abandoned.status_code == 200, abandoned.text
    start_session(api, submission_id, session_id="capped", mode="against_computers")
    capped_move = append_move(api, submission_id, "capped", 1)
    assert capped_move.status_code == 201, capped_move.text
    closed = api.request("POST", "/game-test/sessions/capped/close", json={
        "submission_id": submission_id,
    })
    assert closed.status_code == 200, closed.text
    updated = api.request("PATCH", f"/games/{game.id}", json={
        "declarative_ui": body["declarative_ui"],
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert updated.json()["declarative_ui"] == body["declarative_ui"]


@pytest.mark.parametrize("password", ["", "wrong", "long-former-game-secret-0123456789"])
def test_remote_credentials_cannot_record_or_read_traces(api, password):
    auth = ("test", password)
    for path in ("/game-test/submissions", "/game-test/play", "/game-test/javascript",
                 "/game-test/browser-audit/status", "/game-test/browser-audit/edits/id"):
        assert api.client.post(path, auth=auth, json={}).status_code == 401
    for path in ("/game-test/submission", "/game-test/status", "/game-test/open-session"):
        assert api.client.get(path, auth=auth, params={"submission_id": "0" * 32}).status_code == 401


def test_queued_browser_candidate_carries_the_recorded_lesson(api):
    from game_platform import game_browser_audit as browser

    lesson = {"examples": [1]}
    body = {**BODY, "interactive_tutorial": lesson}
    submission = submit(api, body)
    store = api.client.app.state.platform._store
    row = store.raw_get(store.ref(gt.TRACE_KIND, submission))
    browser.enqueue(store, row, body=body, version=1, runtime_schemas=None)
    job = store.raw_get(browser.audit_ref(store, submission))
    assert browser.candidate(store, job)["game"]["interactive_tutorial"] == lesson


def test_optional_browser_audit_binds_worker_evidence_to_exact_candidate(api, monkeypatch):
    from game_platform import agent_import, game_browser_audit as browser

    # Queue access and evidence binding remain available to explicit audit callers.
    monkeypatch.setattr(agent_import, "verify_submission", lambda *args, **kwargs: {})
    api.client.app.state.browser_audit_enabled = True
    submission = submit(api)
    base = "/game-test/browser-audit"
    assert api.client.get(base + "/queue").status_code == 401
    assert api.request("POST", base + "/status", json={"submission_id": "0" * 32}).json() == {"state": "missing"}
    assert api.request("POST", base + "/status", json={"submission_id": submission}).json() == {"state": "missing"}
    store = api.client.app.state.platform._store
    row = store.raw_get(store.ref(gt.TRACE_KIND, submission))
    browser.enqueue(store, row, body=BODY, version=1, runtime_schemas=None)
    assert api.request("POST", base + "/status", json={"submission_id": submission}).json()["state"] == "pending"
    assert "step 2" in api.request("POST", "/games/declarative", json=BODY).json()["detail"]

    api.client.app.dependency_overrides[browser.worker_identity] = lambda: "42"
    assert api.client.get(base + "/queue").json() == {"submissions": [submission]}
    route = base + "/jobs/" + submission
    job = api.client.get(route).json()
    assert "secret_hash" not in json.dumps(job)
    assert job["game"]["id"] == "submission-" + submission
    runs = [{"project": name, "players": 1, "actions": 8, "moves": 2, "failed": False}
            for name in ("chromium", "mobile")]
    report = {"inputs_hash": job["inputs_hash"], "seed": browser.SEED, "runs": runs, "replays": []}
    assert api.client.put(route, json={**report, "inputs_hash": "a" * 64}).status_code == 409
    assert api.client.put(route, json={**report, "runs": [runs[0], runs[0]]}).status_code == 422
    assert api.client.put(route, json=report).status_code == 204
    assert api.client.get(base + "/queue").json() == {"submissions": []}
    assert api.request("POST", base + "/status", json={"submission_id": submission}).json()["state"] == "passed"

    stale = api.request("POST", "/games/declarative", json={**BODY, "description": "Different candidate"})
    assert stale.status_code == 422
    assert "no test run" in stale.json()["detail"]
    # Optional browser evidence does not replace the required protocol traces.
    unverified = api.request("POST", "/games/declarative", json=BODY)
    assert unverified.status_code == 422
    assert "step 2" in unverified.json()["detail"]


def test_logic_edits_need_no_browser_verdict_and_explicit_audits_still_merge_candidates(api):
    from game_platform.agent_import import GameImport, prepare

    platform = api.client.app.state.platform
    original = GameImport.model_validate(BODY)
    game = platform.import_agent_game(
        name=original.name, description=original.description, rules=original.game_rules(),
        code=original.client_code, server_code=original.server_code, game_schemas=original.game_schemas(),
        import_package=prepare(original, changed_fields=set()),
    )
    api.client.app.state.browser_audit_enabled = True
    base = "/game-test/browser-audit"
    patch_path = f"/games/{game.id}"
    metadata = {"alternative_names": ["Another counter"], "popularity_score": 72.5}
    updated_metadata = api.ok("PATCH", patch_path, json=metadata)
    assert updated_metadata["popularity_score"] == 72.5
    assert api.request("POST", base + "/status", json={"submission_id": "0" * 32}).json() == {"state": "missing"}

    change = {"server_code": original.server_code + "\n// audited edit\n"}
    updated = api.request("PATCH", patch_path, json=change)
    assert updated.status_code == 200, updated.text
    assert api.request("POST", base + "/status", json={"submission_id": "0" * 32}).json() == {"state": "missing"}
    change = {"server_code": original.server_code + "\n// optional candidate\n"}
    response = api.request("POST", base + "/edits/" + game.id, json=change)
    assert response.status_code == 202, response.text
    assert response.json()["browser_audit"]["state"] == "pending"
    from game_platform.game_browser_audit import worker_identity
    api.client.app.dependency_overrides[worker_identity] = lambda: "43"
    candidate = api.client.get(base + "/jobs/" + response.json()["submission_id"]).json()["game"]
    assert (candidate["id"], candidate["version"]) == (game.id, updated.json()["version"] + 1)
    assert candidate["declarative_ui"] == original.declarative_ui
    assert candidate["server_code"] == change["server_code"]
    # A second edit to the same game must not hide this audit.
    second_change = {"server_code": original.server_code + "\n// another candidate\n"}
    second = api.request("POST", base + "/edits/" + game.id, json=second_change)
    assert second.status_code == 202, second.text
    first_job_path = base + "/jobs/" + response.json()["submission_id"]
    first_job = api.client.get(first_job_path).json()
    report = {
        "inputs_hash": first_job["inputs_hash"], "seed": 271828, "replays": [],
        "runs": [{"project": project, "players": 1, "actions": 8, "moves": 2, "failed": False}
                 for project in ("chromium", "mobile")],
    }
    assert api.client.put(first_job_path, json=report).status_code == 204
    submission_id = response.json()["submission_id"]
    assert api.request("POST", base + "/status", json={"submission_id": submission_id}).json()["state"] == "passed"
    assert api.client.post(base + "/status", auth=("test", "wrong"), json={"submission_id": submission_id}).status_code == 401
    assert api.request("PATCH", patch_path, json=second_change).status_code == 200
    assert api.request("PATCH", patch_path, json=change).status_code == 200


def test_creating_game_does_not_queue_or_require_browser_chaos(api):
    from game_platform import game_browser_audit as browser

    # Even an explicitly enabled optional audit API cannot gate publication.
    api.client.app.state.browser_audit_enabled = True
    submission_id, published = play_counter_candidate(api)
    status = api.request('GET', '/game-test/status', params={
        'submission_id': submission_id,
    })
    assert status.status_code == 200, status.text
    assert status.json()['complete'] is True
    assert 'browser_audit' not in status.json()['steps']
    store = api.client.app.state.platform._store
    assert store.raw_get(browser.audit_ref(store, submission_id)) is None
    assert published['status'] == 'published'


def test_requested_pointer_scenarios_gate_only_the_bound_deferred_edit(api, monkeypatch):
    from game_platform import agent_import, game_browser_audit as browser, ui_authoring

    monkeypatch.setattr(agent_import, "verify_submission", lambda body, **kw:
                        agent_import.prepare(body, changed_fields=kw.get("changed_fields") or set()))
    app = api.client.app
    app.state.pointer_audit_enabled = True
    platform = app.state.platform
    store = platform._store
    original = agent_import.GameImport.model_validate({
        **BODY, "allowed_player_counts": [2], "supported_match_kinds": ["multiplayer"],
    })
    game = platform.import_agent_game(
        name=original.name, description=original.description, rules=original.game_rules(),
        code=original.client_code, server_code=original.server_code, game_schemas=original.game_schemas(),
        import_package=agent_import.prepare(original, changed_fields=set()),
    )
    patch = agent_import.GameUpdate.model_validate({"description": "An audited edit."})
    body, _ = agent_import.merge_update(game, patch)
    scenarios = [{"steps": [{"seat": 0, "label": "Empty slot", "x": 0.5, "y": 0.5,
                            "outcome": "move", "move": {"add": 1}}]}]
    payload = {"game_name": body.name, "body": body.model_dump(),
               "defer_publication": True, "pointer_scenarios": scenarios}
    legacy = gt.record_submission(store, game_name=body.name, body_dict=body.model_dump(),
                                  browser_version=game.version + 1)
    base = "/game-test/browser-audit"
    assert api.client.get(base + "/queue").status_code == 401
    app.dependency_overrides[browser.worker_identity] = lambda: "42"
    assert api.client.get(base + "/jobs/" + legacy["id"]).status_code == 404
    app.state.browser_audit_enabled = True
    assert api.client.get(base + "/queue").json() == {"submissions": [legacy["id"]]}
    assert api.client.get(base + "/queue", params={"pointer_only": True}).json() == {"submissions": []}

    for passes in (False, True):
        receipt = api.ok("POST", "/game-test/submissions", json=payload)
        identifier = receipt["submission_id"]
        binding = {"submission_id": identifier, "inputs_hash": receipt["inputs_hash"]}
        store.raw_put(ui_authoring.progress_ref(store, identifier), {"complete": True})
        gt.record_row(store, {"kind": "server_check", "submission_id": identifier, "passed": True})
        assert api.client.get(base + "/queue", params={"pointer_only": True}).json() == {"submissions": [identifier]}
        job_path = base + "/jobs/" + identifier
        job = api.client.get(job_path).json()
        assert job["game"]["version"] == game.version + 1
        assert job["game"]["description"] == body.description
        assert job["pointer_scenarios"] == scenarios
        publish = "/game-test/publish"
        status = {"submission_id": identifier, "pointer_status": True}
        assert api.ok("POST", "/game-test/server-check", json=status)["state"] == "pending"
        denied = api.request("POST", publish, json=binding)
        assert denied.status_code == 409 and "pointer scenarios" in denied.json()["detail"]
        report = {"inputs_hash": receipt["inputs_hash"], "seed": browser.SEED, "runs": [], "replays": []}
        assert api.client.put(job_path, json=report).status_code == 422
        report["pointer_runs"] = [
            {"project": project, "scenario": 0, "error": None if passes else "Occluded",
             "points": [{"step": 0, "point": [30, 20], "hit": passes, "passed": passes}]}
            for project in ("chromium", "mobile")
        ]
        assert api.client.put(job_path, json=report).status_code == 204
        assert api.ok("POST", "/game-test/server-check", json=status)["state"] == ("passed" if passes else "failed")
        if passes:
            assert api.ok("POST", publish, json=binding)["status"] == "published"
            assert platform.find_game_by_id(game.id).description == body.description
        else:
            assert api.request("POST", publish, json=binding).status_code == 409


@pytest.mark.parametrize("changed", [False, True])
def test_deferred_build_records_a_game_version_only_when_it_publishes(api, monkeypatch, changed):
    from game_platform import agent_import, ui_authoring
    from game_platform.report_build import ReportBuild

    monkeypatch.setattr(agent_import, "verify_submission", lambda body, **kw:
                        agent_import.prepare(body, changed_fields=kw.get("changed_fields") or set()))
    platform = api.client.app.state.platform
    store = platform._store
    original = agent_import.GameImport.model_validate(BODY)
    game = platform.import_agent_game(
        name=original.name, description=original.description, rules=original.game_rules(),
        code=original.client_code, server_code=original.server_code, game_schemas=original.game_schemas(),
        import_package=agent_import.prepare(original, changed_fields=set()),
    )
    reporter = api.new_user("Builder")
    report = api.ok("POST", "/bug-reports", as_user=reporter, json={"text": "Update the game description."})
    build_id = report["id"]
    stored_report = store.get_bug_report(build_id)
    assert stored_report is not None
    version = stored_report["updated_at"]
    jobs = ReportBuild(store)
    assert jobs.poll(build_id, version)["stage"] == "running"
    job = jobs.claim(build_id)
    assert job is not None
    jobs.update(job, stage="designing", game_id=game.id, title=game.name)

    baseline, _ = agent_import.merge_update(game, agent_import.GameUpdate())
    patch = agent_import.GameUpdate.model_validate({"description": game.description + " Play again."} if changed else {})
    body, _ = agent_import.merge_update(game, patch, preserve_translations=True)
    receipt = api.ok("POST", "/game-test/submissions", json={
        "game_name": body.name, "body": body.model_dump(exclude_none=True),
        "build_id": build_id, "defer_publication": True,
    })
    submission_id = receipt["submission_id"]
    jobs.update(job, stage="play_tests", submission_id=submission_id, reviewed_hash=receipt["inputs_hash"],
                original_hash=gt._submission_hash(baseline.model_dump(), deferred=True))
    store.raw_put(ui_authoring.progress_ref(store, submission_id), {"complete": True})
    gt.record_row(store, {"kind": "server_check", "submission_id": submission_id, "passed": True})
    published = api.ok("POST", "/game-test/publish", json={
        "submission_id": submission_id, "inputs_hash": receipt["inputs_hash"],
    })
    assert published["status"] == "published"
    saved_game = platform.find_game_by_id(game.id)
    assert saved_game is not None
    assert saved_game.version == published["version"] == game.version
    assert saved_game.description == body.description
    if not changed:
        assert saved_game.updated_at == game.updated_at
    # Finalize after reclaiming the already-recorded publication, as on worker restart.
    active = store.raw_get(jobs.ref(build_id))
    assert active is not None
    with monkeypatch.context() as clock:
        clock.setattr("game_platform.report_build.time.time", lambda: active["lease_until"] + 1)
        restarted = jobs.claim(build_id)
    assert restarted is not None and restarted["stage"] == "ready"
    jobs.update(restarted, stage="ready", message="Build finished.")
    result = jobs.poll(build_id, version)
    assert result["version"] == version
    assert result["game_id"] == game.id
    assert result["published_game_version"] == (saved_game.version if changed else None)

    api.ok("POST", f"/me/feedback/{build_id}/messages", as_user=reporter,
           json={"id": "retry-build", "text": "Please try one more update."})
    latest = store.get_bug_report(build_id)
    assert latest is not None
    next_version = latest["updated_at"]
    assert next_version != version
    assert jobs.poll(build_id, next_version)["stage"] == "running"
    rerun = jobs.claim(build_id)
    assert rerun is not None
    jobs.update(rerun, stage="failed", message="Validation stopped publication.")
    failed = jobs.poll(build_id, next_version)
    assert failed["stage"] == "failed" and "published_game_version" not in failed


def test_multiplayer_only_authoring_scenarios_accept_a_shared_opening_turn():
    from game_platform.agent_import import GameImport
    from game_platform.ui_authoring import Play, scenarios

    code = BODY["server_code"].replace(
        "turn:[ctx.players[0].id]", "turn:ctx.players.map(player=>player.id)"
    )
    body = GameImport.model_validate({
        **BODY, "allowed_player_counts": [2], "supported_match_kinds": ["multiplayer"],
        "server_code": code,
    })
    plan = scenarios(body)
    assert {item["mode"] for item in plan} == {"multiplayer"}
    assert {item["viewport"]["label"] for item in plan} == gt.RESOLUTION_LABELS
    runner = Play(body, {"index": 0, "attempt": 0})
    runner.start()
    assert runner.progress["result"]["turn"] == ["authoring-seat-0", "authoring-seat-1"]

    default_modes = body.model_copy(update={"supported_match_kinds": None})
    with pytest.raises(ValueError, match="exactly one player"):
        Play(default_modes, {"index": 0, "attempt": 0}).start()
