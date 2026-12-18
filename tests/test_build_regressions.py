"""Builder repairs must exercise an old failing path as well as fresh play."""
from io import BytesIO
import json
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from game_platform import agent_import, game_builder, game_builder_materials, game_testing, game_traces
from game_platform.models import GameRules
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api, run_unrestricted_server_code
from game_platform.tests.test_agent_import import payload


# General two-branch fixture. A selector can hide a broken path by always
# choosing the short branch, even on the original seed.
SOURCE = """
const choices = [{long:false}, {long:true}];
const game = {
  newMatch(ctx) {
    return {state:{n:0,long:false,legal_moves:choices},turn:[ctx.players[0].id]};
  },
  applyMove(s, id, move, ctx) {
    if (id !== ctx.players[0].id || !move || typeof move.long !== 'boolean')
      throw new InvalidMove('Bad step');
    const n=s.n+1, long=s.long||move.long;
    const state={n,long,legal_moves:choices};
    if(n >= (long ? 7 : 4))
      return {state,turn:null,payouts:{[id]:ctx.pot},outcome:{kind:'win',winner_ids:[id]}};
    if(long && n===5) state.legal_moves=[];
    return {state,turn:[id]};
  },
  viewFor(s) {return s;},
  computerMove() {return choices[0];},
  randomMove() {return choices[1];}
};
"""
RULES = GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False, allows_join_mid_match=False)


def test_short_walkthrough_does_not_hide_later_dead_end_across_repairs():
    paths = []
    draft = {
        "server_code": SOURCE, "all_state_public": True, "allowed_player_counts": [2],
        "unit_tests": {name + "_schema": True for name in ("state", "move", "view")},
    }
    with pytest.raises(ValueError, match="empty legal_moves array after 5 moves .*seed 66"):
        game_builder_materials.rehearse(draft, regressions=paths)
    assert len(paths) == 1 and paths[0]["seed"] == 66
    assert len(paths[0]["moves"]) == 5
    draft["server_code"] = SOURCE.replace("return choices[1]", "return choices[0]")
    with pytest.raises(ValueError, match="empty legal_moves"):
        game_builder_materials.rehearse(draft, regressions=paths)
    assert len(paths) == 1
    draft["server_code"] = draft["server_code"].replace("state.legal_moves=[]", "state.legal_moves=choices")
    result = game_builder_materials.rehearse(draft, regressions=paths)
    assert result["seed"] == 21 and len(result["turns"]) == 4


def test_random_walk_replays_failing_action_even_if_bot_changes():
    paths = []

    def check(source):
        return run_unrestricted_server_code(
            source, rules=RULES, run_seed=123, max_walks=1, build_regressions=paths,
        )

    broken = SOURCE.replace("state.legal_moves=[]", "throw Error('broken branch')")
    initial = check(broken.replace("return choices[0]", "return choices[1]"))
    assert not initial.passed and initial.failed_seeds == (paths[0]["seed"],)
    assert len(paths[0]["moves"]) == 5
    masked = broken.replace("return choices[1]", "return choices[0]")
    replay = check(masked)
    assert not replay.passed and "broken branch" in replay.failures[0].message
    assert replay.moves_made == 4  # Only the *fresh* walk earns credit.
    fixed = check(masked.replace("throw Error('broken branch')", "state.legal_moves=choices"))
    assert fixed.passed and fixed.walks_completed == 1 and fixed.moves_made == 4


def test_regression_steps_do_not_replace_fresh_exploration():
    paths = [{"seed": 12, "moves": [{"player_id": "human-1", "move": {"long": False}}] * 4}]
    broken = SOURCE.replace("state.legal_moves=[]", "throw Error('broken branch')")
    report = run_unrestricted_server_code(
        broken.replace("return choices[0]", "return choices[1]"),
        rules=RULES, max_walks=1, run_seed=123, build_regressions=paths,
    )
    assert not report.passed and any(seed != 12 for seed in report.failed_seeds)
    assert report.walks_completed == 1


def test_replay_evidence_is_bounded_and_only_sent_to_requested_validation(monkeypatch):
    paths = []
    game_testing.remember_path(paths, 123, [{"player_id": "a", "move": "x" * game_testing.MAX_PATH_BYTES}])
    assert paths == [{"seed": 123, "moves": []}]
    store = query_store("build_replay")
    api = Api(store=store)
    requested = []

    def check(body, *, regressions):
        requested.append(regressions)
        return {"passed": False, "regressions": regressions}

    monkeypatch.setattr("game_platform.agent_import.verify_submission", lambda body: {})
    monkeypatch.setattr(game_traces, "run_server_checks_subprocess", check)
    try:
        game = payload()
        response = api.builder.post("/game-test/submissions", json={"game_name": game["name"], "body": game})
        assert response.is_success, response.text
        submission_id = response.json()["submission_id"]

        def send(regressions):
            return api.builder.post("/game-test/server-check",
                                    json={"submission_id": submission_id, "regressions": regressions})

        assert send(paths * (game_testing.MAX_REGRESSIONS + 1)).status_code == 422
        assert send([{"seed": -1, "moves": []}]).status_code == 422
        paths[0]["moves"].append({"player_id": "human-1", "move": "x" * game_testing.MAX_PATH_BYTES})
        assert send(paths).status_code == 422
        paths[0]["moves"][0]["move"] = "private-replay-evidence"
        assert send(paths).json()["regressions"] == paths
        assert requested == [paths]
        assert "private-replay-evidence" not in json.dumps(store.client.docs, default=str)
    finally:
        api.client.close()
        store.close()


def test_initial_import_failure_captures_reproducible_walk_before_server_check(monkeypatch):
    store = query_store("build_import_regression")
    api = Api(store=store)
    try:
        game = payload()
        game["server_code"] = game["server_code"].replace(
            "const n=state.n+1", "if(state.n===1)throw Error('failed transition');const n=state.n+1",
        )
        path = "/game-test/submissions"
        response = api.builder.post(path, json={
            "game_name": game["name"], "body": game, "defer_publication": True,
        })
        assert response.status_code == 422

        def failed(*args, **kwargs):
            raise HTTPError(path, 422, "Invalid", {}, BytesIO(response.content))

        monkeypatch.setattr(game_builder, "request_json", failed)
        agent = game_builder.BuildAgent("builder", "http://127.0.0.1")
        with pytest.raises(game_builder.BuildError) as error:
            agent.game_api(path, body={})
        assert "regressions" not in str(error.value)
        paths = error.value.regressions
        assert paths and len(paths[0]["moves"]) == 2
        assert paths[0]["moves"][-1] == {"player_id": "human-1", "move": {"add": 1}}
    finally:
        api.client.close()
        store.close()


def test_only_deferred_import_errors_return_repair_paths(monkeypatch):
    from game_platform import ui_authoring

    paths = [{"seed": 1, "moves": [{"player_id": "human-1", "move": {"add": 1}}]}]
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        result = {"package": {}} if len(commands) == 2 else {"error": "failed", "regressions": paths}
        return SimpleNamespace(returncode=0, stdout=json.dumps(result))

    monkeypatch.setattr(agent_import, "subprocess", SimpleNamespace(run=run))
    store = query_store("build_publish_regression")
    api = Api(store=store)
    try:
        game = payload()
        body = {"game_name": game["name"], "body": game}
        path = "/game-test/submissions"
        manual = api.builder.post(path, json=body)
        assert manual.status_code == 422 and "regressions" not in manual.text
        deferred = api.builder.post(path, json={**body, "defer_publication": True})
        assert deferred.status_code == 201
        candidate = {k: deferred.json()[k] for k in ("submission_id", "inputs_hash")}
        store.raw_put(ui_authoring.progress_ref(store, candidate["submission_id"]), {"complete": True})
        game_traces.record_row(store, {"kind": "server_check", "submission_id": candidate["submission_id"],
                                       "passed": True})
        failed = api.builder.post("/game-test/publish", json=candidate)
        assert failed.status_code == 422
        assert game_testing.import_failure(failed.text) == ("failed", paths)
        assert ["--build-regressions" in command for command in commands] == [False, True, True]
    finally:
        api.client.close()
        store.close()


def test_malformed_evidence_cannot_enter_repair_history():
    raw = json.dumps({"detail": {"error": "failure", "regressions": [{"seed": -1, "moves": []}]}})
    message, paths = game_testing.import_failure(raw)
    assert not paths and "Invalid repair evidence" in message
