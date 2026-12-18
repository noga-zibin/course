"""Builder repairs must exercise an old failing path as well as fresh play."""
import json

import pytest

from game_platform import game_builder_materials, game_testing, game_traces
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
