"""End-to-end HTTP flow for the /game-test traces: submissions, the
server-check run, move rows, match verification, status, and the POST
/games gate, over a fake-Firestore QueryStore."""

import json
import pathlib

import pytest

from game_platform import game_traces as gt
from game_platform.scaling_service import ScalablePlatform
from game_platform.tests.fake_firestore import FakeClient, query_store
from game_platform.tests.helpers import Api

SECRET = "api-trace-secret-0123456789"
EXAMPLE = json.loads(
    (
        pathlib.Path(__file__).resolve().parent.parent
        / "examples"
        / "agent-game.json"
    ).read_text()
)
BODY = {**EXAMPLE, "game_addition_request_id_and_secret": SECRET}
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
    first = api.ok("POST", path, json={"secret": SECRET, "source": """
        globalThis.scratch = 3;
        ({count: scratch * 4, network: typeof fetch, files: typeof require})
    """})
    assert first == {"ok": True, "result": {"count": 12, "network": "undefined", "files": "undefined"}}
    second = api.ok("POST", path, json={"secret": SECRET, "source": "typeof scratch"})
    assert second == {"ok": True, "result": "undefined"}


@pytest.mark.parametrize(("source", "profile", "error"), [
    ("while (true) {}", "server", "time limit"),
    ("({toJSON() { while (true) {} }})", "server", "time limit"),
    ("new ArrayBuffer(32 * 1024 * 1024)", "ui", "out of memory"),
    ("'x'.repeat(70000)", "scratch", "too large"),
])
def test_javascript_evaluation_enforces_sandbox_limits(api, source, profile, error):
    result = api.ok("POST", "/game-test/javascript",
                    json={"secret": SECRET, "source": source, "profile": profile})
    assert result["ok"] is False
    assert error in result["error"]


def submit(api, secret=SECRET, body=BODY):
    response = api.client.post(
        "/game-test/submissions",
        json={"secret": secret, "game_name": body["name"], "body": body},
    )
    assert response.status_code == 201, response.text
    return response.json()["submission_id"]


def play_verified_match(
    api, submission_id, mode, resolution, orientation, secret=SECRET
):
    session = f"{mode}-{resolution}-{orientation}"
    config = {
        "num_players": 1,
        "resolution": resolution,
        "orientation": orientation,
        "human_player_index": None,
    }
    for i in range(3):
        response = api.client.post(
            "/game-test/moves",
            json={
                "secret": secret,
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
    response = api.client.post(
        "/game-test/verify-match",
        json={
            "secret": secret,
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


def run_full_flow(api, secret, body):
    """Drive the whole recorded /game-test flow for an import body over HTTP:
    step 1 submission, step 2 server check, steps 3+5 verified matches for
    every resolution/orientation, step 4 computer configs. Returns
    (submission_id, server-check report). Assumes the counter example's
    one-player shape (states {n:0..3}, moves {add: 1})."""
    submission_id = submit(api, secret, body)
    response = api.client.post(
        "/game-test/server-check",
        json={"secret": secret, "submission_id": submission_id},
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
                    secret=secret,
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
            response = api.client.post(
                "/game-test/moves",
                json={
                    "secret": secret,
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
    response = api.client.get("/game-test/submission", params={"secret": SECRET})
    assert response.status_code == 404
    submission_id = submit(api)
    response = api.client.get("/game-test/submission", params={"secret": SECRET})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["submission_id"] == submission_id
    assert data["game_name"] == BODY["name"]
    from game_platform.agent_import import GameImport

    assert data["body"] == GameImport.model_validate(BODY).model_dump()


def test_submission_with_broken_code_is_rejected_and_not_stored(api):
    broken = {**BODY, "server_code": "const game = {};"}
    response = api.client.post(
        "/game-test/submissions",
        json={"secret": SECRET, "game_name": BODY["name"], "body": broken},
    )
    assert response.status_code == 422, response.text
    assert "erification" in response.text
    response = api.client.get("/game-test/submission", params={"secret": SECRET})
    assert response.status_code == 404


def test_public_submission_rejects_projection_and_accepts_an_omitted_view(api):
    public = {**BODY, "all_state_public": True}
    response = api.client.post(
        "/game-test/submissions",
        json={"secret": SECRET, "game_name": BODY["name"], "body": public},
    )
    assert response.status_code == 422
    assert "omit viewFor" in response.json()["detail"]
    assert api.client.get("/game-test/submission", params={"secret": SECRET}).status_code == 404

    public["server_code"] += "\ndelete game.viewFor;"
    submission_id = submit(api, body=public)
    check = api.ok("POST", "/game-test/server-check", json={
        "secret": SECRET, "submission_id": submission_id,
    })
    assert check["passed"], check


def test_submission_rejects_a_mismatched_secret(api):
    response = api.client.post(
        "/game-test/submissions",
        json={"secret": "some-other-secret-0123", "game_name": "x", "body": BODY},
    )
    assert response.status_code == 422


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
    response = api.client.post(
        "/game-test/verify-match",
        json={
            "secret": SECRET,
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
        "secret": SECRET,
        "submission_id": submission_id,
        "session_id": "s1",
        "config": config,
        "players": PLAYERS,
        "pot": 0,
        "match_seed": 7,
        "states": STATES[:3],
        "moves": [{"player_index": 0, "move": {"add": 1}} for _ in range(2)],
    }
    response = api.client.post(
        "/game-test/verify-match",
        json={**payload, "mode": "against_computers"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["verified"] is True
    response = api.client.post(
        "/game-test/verify-match", json={**payload, "mode": "pass_and_play"}
    )
    assert response.status_code == 422


SESSION_CONFIG = {
    "num_players": 1,
    "resolution": gt.RESOLUTIONS[0]["label"],
    "orientation": "vertical",
    "human_player_index": None,
}


def start_session(api, submission_id, session_id="sess-1", mode="pass_and_play", secret=SECRET):
    response = api.client.post(
        "/game-test/sessions",
        json={
            "secret": secret,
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


def append_move(api, session_id, n, secret=SECRET, state_after=None, turn_after="auto", *, submission_id=None):
    if turn_after == "auto":
        turn_after = ["human-1"] if n < 3 else None
    response = api.client.post(
        f"/game-test/sessions/{session_id}/moves",
        json={
            "secret": secret,
            "submission_id": submission_id if submission_id is not None else api_submission(api, secret),
            "player_index": 0,
            "move": {"add": 1},
            "view": {"n": n - 1},
            "state_after": state_after if state_after is not None else {"n": n},
            "turn_after": turn_after,
        },
    )
    return response


def api_submission(api, secret=SECRET):
    response = api.client.get("/game-test/submission", params={"secret": secret})
    assert response.status_code == 200, response.text
    return response.json()["submission_id"]


def test_session_records_moves_incrementally_and_finishes(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    for n in (1, 2):
        response = append_move(api, "sess-1", n)
        assert response.status_code == 201, response.text
        assert response.json() == {"move_count": n, "finished": False}
    # Nothing is verified yet: the match is still in progress.
    status = api.client.get("/game-test/status", params={"secret": SECRET}).json()
    assert status["steps"]["step3"]["verified"] == 0
    # The terminal move finishes and verifies the match on the spot.
    response = append_move(api, "sess-1", 3)
    assert response.status_code == 201, response.text
    assert response.json() == {"move_count": 3, "finished": True}
    status = api.client.get("/game-test/status", params={"secret": SECRET}).json()
    assert status["steps"]["step3"]["verified"] == 1
    assert status["steps"]["step3"]["missing"] == []
    # No open session remains to resume.
    data = api.client.get("/game-test/open-session", params={"secret": SECRET}).json()
    assert data["session"] is None


def test_session_open_session_returns_the_resume_payload(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    append_move(api, "sess-1", 1)
    append_move(api, "sess-1", 2)
    data = api.client.get("/game-test/open-session", params={"secret": SECRET}).json()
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
    response = append_move(api, "sess-1", 1, state_after={"n": 99})
    assert response.status_code == 422, response.text
    # The failed move recorded nothing; the correct move still lands.
    data = api.client.get("/game-test/open-session", params={"secret": SECRET}).json()
    assert data["session"]["move_count"] == 0
    response = append_move(api, "sess-1", 1)
    assert response.status_code == 201, response.text


def test_session_append_is_idempotent_for_a_retried_move(api):
    submission_id = submit(api)
    start_session(api, submission_id)
    response = append_move(api, "sess-1", 1)
    assert response.status_code == 201
    # Same move posted again (its first response was lost on the wire):
    # it succeeds as a duplicate and is not recorded twice.
    response = append_move(api, "sess-1", 1)
    assert response.status_code == 201, response.text
    assert response.json()["duplicate"] is True
    assert response.json()["move_count"] == 1


def test_session_close_finishes_a_capped_computer_session(api):
    submission_id = submit(api)
    config = {**SESSION_CONFIG, "human_player_index": 0}
    response = api.client.post(
        "/game-test/sessions",
        json={
            "secret": SECRET,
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
        response = api.client.post(
            "/game-test/sessions/sess-4/moves",
            json={
                "secret": SECRET,
                "submission_id": submission_id,
                "player_index": 0,
                "move": {"add": 1},
                "view": {"n": n - 1},
                "state_after": {"n": n},
                "turn_after": ["human-1"],
            },
        )
        assert response.status_code == 201, response.text
    response = api.client.post(
        "/game-test/sessions/sess-4/close",
        json={"secret": SECRET, "submission_id": submission_id},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"finished": True, "moves_verified": 2}
    # Step 4 counts the pair from the session's move rows.
    status = api.client.get("/game-test/status", params={"secret": SECRET}).json()
    assert status["steps"]["step4"]["done"] is True


def test_new_session_abandons_the_previous_open_one(api):
    submission_id = submit(api)
    start_session(api, submission_id, session_id="sess-a")
    start_session(api, submission_id, session_id="sess-b")
    data = api.client.get("/game-test/open-session", params={"secret": SECRET}).json()
    assert data["session"]["session_id"] == "sess-b"
    response = api.client.post(
        "/game-test/sessions/sess-b/abandon",
        json={"secret": SECRET, "submission_id": submission_id},
    )
    assert response.status_code == 200, response.text
    data = api.client.get("/game-test/open-session", params={"secret": SECRET}).json()
    assert data["session"] is None


def play_counter_candidate(api, secret=SECRET, body=BODY, *, submission_id=None):
    if submission_id is None:
        submission_id = submit(api, secret, body)
        report = api.ok("POST", "/game-test/server-check", json={"secret": secret, "submission_id": submission_id})
        assert report["passed"], report
    common = {"secret": secret, "submission_id": submission_id}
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
    response = api.client.post("/games", json=BODY)
    assert response.status_code == 422
    assert "Game testing is incomplete" in response.text

    submission_id, report = run_full_flow(api, SECRET, BODY)
    assert report["states_visited"] >= 4
    assert report["terminal_states"] >= 1
    assert api.client.post("/games", json=BODY).status_code == 422

    common = {"secret": SECRET, "submission_id": submission_id}
    before = api.ok("POST", "/game-test/play", json=common)
    preview = api.ok("POST", "/game-test/play", json={**common, "suggest": True})
    assert preview["suggested_events"] == [{"type": "tap", "id": "add"}] * 3
    assert api.ok("POST", "/game-test/play", json=common) == before

    _, published = play_counter_candidate(api, submission_id=submission_id)
    game = api.ok("GET", "/games/" + published["game_id"])
    assert game["name"] == BODY["name"]
    assert game["published"]
    status = api.ok("GET", "/game-test/status", params={"secret": SECRET})
    assert status["complete"] and status["gaps"] == []


def test_declarative_play_checks_the_requested_winner_and_revision(api):
    package = json.loads((pathlib.Path(__file__).resolve().parents[1] /
                          "games" / "declarative" / "tictactoe.json").read_text())
    package.update(category="abstract-strategy", popularity_score=50, game_addition_request_id_and_secret=SECRET)
    submission = submit(api, body=package)
    common = {"secret": SECRET, "submission_id": submission}
    assert api.client.post("/game-test/play", json=common).status_code == 422
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    initial = api.ok("POST", "/game-test/play", json=common)
    assert initial["goal"] == {"type": "win", "player_index": 0}

    def events(cells):
        return [{"type": "tap", "id": f"cell_{cell}"} for cell in cells]

    assert api.client.post("/game-test/play", json={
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


@pytest.mark.parametrize("master", ["admin", "管理员"])
def test_short_master_can_complete_the_recorded_test_flow(api, master):
    from game_platform.agent_import import GameImport, prepare

    api.client.app.state.master_password = master
    original = GameImport.model_validate(BODY)
    game = api.client.app.state.platform.import_agent_game(
         name=original.name, description=original.description,
        rules=original.game_rules(), code=original.client_code,
        server_code=original.server_code, game_schemas=original.game_schemas(),
        import_package=prepare(original, changed_fields=set()), request_id=SECRET,
    )
    body = json.loads(json.dumps({**BODY, "game_addition_request_id_and_secret": master}))
    body["declarative_ui"]["piece_types"]["token"]["color"] = "#abcdef"
    submission_id, report = run_full_flow(api, master, body)
    assert report["passed"], report
    other = submit(api, master, {**body, "name": "A separate draft"})
    assert other != submission_id
    selection = {"secret": master, "submission_id": submission_id}
    assert api.client.get("/game-test/status", params={"secret": master}).json()["submission"]["id"] == other
    assert api.client.get("/game-test/status", params={
        "secret": "unrelated-test-credential", "submission_id": submission_id,
    }).status_code == 404
    stored = api.client.get("/game-test/submission", params=selection)
    assert stored.status_code == 200, stored.text
    assert stored.json()["submission_id"] == submission_id
    status = api.client.get("/game-test/status", params=selection)
    assert status.status_code == 200, status.text
    assert status.json()["complete"] is True, status.text

    # Sessions use the same short credential, including persisted-body parsing.
    start_session(api, submission_id, secret=master)
    opened = api.client.get("/game-test/open-session", params=selection)
    assert opened.status_code == 200, opened.text
    assert opened.json()["session"]["session_id"] == "sess-1"
    appended = api.client.post("/game-test/sessions/sess-1/moves", json={
        "secret": master, "submission_id": submission_id, "player_index": 0,
        "move": {"add": 1}, "view": STATES[0],
        "state_after": STATES[1], "turn_after": ["human-1"],
    })
    assert appended.status_code == 201, appended.text
    abandoned = api.client.post("/game-test/sessions/sess-1/abandon", json={
        "secret": master, "submission_id": submission_id,
    })
    assert abandoned.status_code == 200, abandoned.text
    start_session(api, submission_id, session_id="capped", mode="against_computers", secret=master)
    capped_move = append_move(api, "capped", 1, secret=master, submission_id=submission_id)
    assert capped_move.status_code == 201, capped_move.text
    closed = api.client.post("/game-test/sessions/capped/close", json={
        "secret": master, "submission_id": submission_id,
    })
    assert closed.status_code == 200, closed.text
    updated = api.client.patch(f"/games/{game.id}", json={
        "game_addition_request_id_and_secret": master,
        "declarative_ui": body["declarative_ui"],
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert updated.json()["declarative_ui"] == body["declarative_ui"]


@pytest.mark.parametrize("configured,secret", [("", "admin"), ("admin", "wrong"), ("admin", "")])
def test_short_non_master_credentials_cannot_record_or_read_traces(api, configured, secret):
    api.client.app.state.master_password = configured
    body = {**BODY, "game_addition_request_id_and_secret": secret}
    submission = api.client.post("/game-test/submissions", json={
        "secret": secret, "game_name": body["name"], "body": body,
    })
    assert submission.status_code == 422, submission.text
    for path in ("/game-test/submission", "/game-test/status", "/game-test/open-session"):
        response = api.client.get(path, params={"secret": secret})
        assert response.status_code == 422, response.text


def test_optional_browser_audit_binds_worker_evidence_to_exact_candidate(api, monkeypatch):
    from game_platform import agent_import, game_browser_audit as browser

    # Queue access and evidence binding remain available to explicit audit callers.
    monkeypatch.setattr(agent_import, "verify_submission", lambda *args, **kwargs: {})
    api.client.app.state.browser_audit_enabled = True
    submission = submit(api)
    base = "/game-test/browser-audit"
    assert api.client.get(base + "/queue").status_code == 401
    assert api.client.post(base + "/status", json={"secret": "different-secret"}).json() == {"state": "missing"}
    assert api.client.post(base + "/status", json={"secret": SECRET}).json() == {"state": "missing"}
    store = api.client.app.state.platform._store
    row = store.raw_get(store.ref(gt.TRACE_KIND, submission))
    browser.enqueue(store, row, body=BODY, version=1, runtime_schemas=None)
    assert api.client.post(base + "/status", json={"secret": SECRET}).json()["state"] == "pending"
    assert "step 2" in api.client.post("/games/declarative", json=BODY).json()["detail"]

    api.client.app.dependency_overrides[browser.worker_identity] = lambda: "42"
    assert api.client.get(base + "/queue").json() == {"submissions": [submission]}
    route = base + "/jobs/" + submission
    job = api.client.get(route).json()
    assert SECRET not in json.dumps(job)
    assert job["game"]["id"] == "submission-" + submission
    runs = [{"project": name, "players": 1, "actions": 8, "moves": 2, "failed": False}
            for name in ("chromium", "mobile")]
    report = {"inputs_hash": job["inputs_hash"], "seed": browser.SEED, "runs": runs, "replays": []}
    assert api.client.put(route, json={**report, "inputs_hash": "a" * 64}).status_code == 409
    assert api.client.put(route, json={**report, "runs": [runs[0], runs[0]]}).status_code == 422
    assert api.client.put(route, json=report).status_code == 204
    assert api.client.get(base + "/queue").json() == {"submissions": []}
    assert api.client.post(base + "/status", json={"secret": SECRET}).json()["state"] == "passed"

    stale = api.client.post("/games/declarative", json={**BODY, "description": "Different candidate"})
    assert stale.status_code == 422
    assert "no test run" in stale.json()["detail"]
    # Optional browser evidence does not replace the required protocol traces.
    unverified = api.client.post("/games/declarative", json=BODY)
    assert unverified.status_code == 422
    assert "step 2" in unverified.json()["detail"]


def test_logic_edits_need_no_browser_verdict_and_explicit_audits_still_merge_candidates(api):
    from game_platform.agent_import import GameImport, prepare

    platform = api.client.app.state.platform
    original = GameImport.model_validate(BODY)
    game = platform.import_agent_game(
        name=original.name, description=original.description, rules=original.game_rules(),
        code=original.client_code, server_code=original.server_code, game_schemas=original.game_schemas(),
        import_package=prepare(original, changed_fields=set()), request_id=SECRET,
    )
    api.client.app.state.browser_audit_enabled = True
    base = "/game-test/browser-audit"
    patch_path = f"/games/{game.id}"
    credential = {"game_addition_request_id_and_secret": SECRET}
    metadata = {**credential, "alternative_names": ["Another counter"], "popularity_score": 72.5}
    updated_metadata = api.ok("PATCH", patch_path, json=metadata)
    assert updated_metadata["popularity_score"] == 72.5
    assert api.client.post(base + "/status", json={"secret": SECRET}).json() == {"state": "missing"}

    change = {**credential, "server_code": original.server_code + "\n// audited edit\n"}
    updated = api.client.patch(patch_path, json=change)
    assert updated.status_code == 200, updated.text
    assert api.client.post(base + "/status", json={"secret": SECRET}).json() == {"state": "missing"}
    change = {**credential, "server_code": original.server_code + "\n// optional candidate\n"}
    response = api.client.post(base + "/edits/" + game.id, json=change)
    assert response.status_code == 202, response.text
    assert response.json()["browser_audit"]["state"] == "pending"
    from game_platform.game_browser_audit import worker_identity
    api.client.app.dependency_overrides[worker_identity] = lambda: "43"
    candidate = api.client.get(base + "/jobs/" + response.json()["submission_id"]).json()["game"]
    assert (candidate["id"], candidate["version"]) == (game.id, updated.json()["version"] + 1)
    assert candidate["declarative_ui"] == original.declarative_ui
    assert candidate["server_code"] == change["server_code"]
    # A second edit with the same credential must not hide this audit.
    second_change = {**credential, "server_code": original.server_code + "\n// another candidate\n"}
    second = api.client.post(base + "/edits/" + game.id, json=second_change)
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
    assert api.client.post(base + "/status", json={"secret": SECRET, "submission_id": submission_id}).json()["state"] == "passed"
    assert api.client.post(base + "/status", json={"secret": "wrong-secret", "submission_id": submission_id}).json() == {"state": "missing"}
    assert api.client.patch(patch_path, json=second_change).status_code == 200
    assert api.client.patch(patch_path, json=change).status_code == 200


def test_creating_game_does_not_queue_or_require_browser_chaos(api):
    from game_platform import game_browser_audit as browser

    # Even an explicitly enabled optional audit API cannot gate publication.
    api.client.app.state.browser_audit_enabled = True
    submission_id, published = play_counter_candidate(api)
    status = api.client.get('/game-test/status', params={
        'secret': SECRET, 'submission_id': submission_id,
    })
    assert status.status_code == 200, status.text
    assert status.json()['complete'] is True
    assert 'browser_audit' not in status.json()['steps']
    store = api.client.app.state.platform._store
    assert store.raw_get(browser.audit_ref(store, submission_id)) is None
    assert published['status'] == 'published'
