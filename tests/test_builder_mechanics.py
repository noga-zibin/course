"""Acceptance checks must exercise the actual rules and presentation."""

import json
from pathlib import Path
import subprocess

import pytest

from game_platform.game_builder_mechanics import validate_cases, validate_mechanics, verify


CHECKLIST = ["A legal placement changes ownership and passes the turn", "A complete line ends the match"]


@pytest.fixture
def draft():
    source = Path(__file__).parents[1] / "games" / "declarative" / "tictactoe.json"
    return json.loads(source.read_text())


@pytest.fixture
def cases():
    base = {"players": 2, "seed": 66, "mechanic": 1}
    return [
        {**base, "kind": "positive", "script": """
            const r = yield {move:{cell:4}};
            return r.state.board[4]===0 && r.seat===1 && start.state.board[4]===-1;
        """},
        {**base, "kind": "negative", "script": """
            const r = yield {move:{cell:4}};
            const same = yield {reject:{cell:4}};
            return r.ply===same.ply && same.state.board[4]===0;
        """},
        {**base, "kind": "edge", "mechanic": 2, "script": """
            let r=start;
            for (const cell of [0,3,1,4,2]) r=yield {move:{cell}};
            return r.turn===null && r.outcome.winner_ids[0]===start.player;
        """},
    ]


@pytest.mark.parametrize("code,status", [(-9, "signal 9"), (1, "status 1")])
def test_worker_failure_returns_only_numeric_status(monkeypatch, draft, cases, code, status):
    def fail(command, **kwargs):
        raise subprocess.CalledProcessError(code, command, output=b"private", stderr=b"private")

    monkeypatch.setattr(subprocess, "run", fail)
    report = verify(draft, CHECKLIST, cases)
    assert report == {"ok": False, "error": f"Mechanic verification worker stopped with {status}."}


def test_verification_plays_from_initial_state_and_matches_ui_events(draft, cases):
    cases[0]["events"] = [{"type": "tap", "id": "cell_4"}]
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    assert report["coverage"] == [{"positive": 1, "negative": 1, "edge": 0, "ui": 1},
                                  {"positive": 0, "negative": 0, "edge": 1, "ui": 1}]
    assert report["steps"] == 8
    assert report["repeated_steps"] == 1
    assert report["evidence"][1]["ply"] == 1
    assert report["evidence"][2]["terminal"]
    assert report["evidence"][2]["settlement_checks"] == [
        {"pot": 101, "human_seats": [0, 1], "payouts_by_seat": [101, 0]},
        {"pot": 101, "human_seats": [1], "payouts_by_seat": [0, 101]},
    ]
    assert "cell_2" in report["evidence"][2]["path"]
    assert len(json.loads(report["evidence"][0]["enabled_before_each_event"])) == 1


def test_repeated_prefixes_get_a_bounded_allowance_and_still_execute(monkeypatch, draft, cases):
    from game_platform import game_builder_mechanics as mechanics
    from game_platform.game_contract import ContractLogic

    moves = []
    call = ContractLogic.call

    def observe(self, function, *args, **kwargs):
        if function == "applyMove":
            moves.append(args[2]["cell"])
        return call(self, function, *args, **kwargs)

    monkeypatch.setattr(ContractLogic, "call", observe)
    monkeypatch.setattr(mechanics, "MAX_STEPS", 7)
    report = mechanics._run(draft, CHECKLIST, cases, ui=False)
    assert report["ok"] and report["steps"] == 8 and report["repeated_steps"] == 1
    assert moves[:3] == [4, 4, 4]
    # A different seed or earlier query makes this a separate path even if
    # the requested move happens to be the same.
    for change in ({"seed": 67}, {"script": "yield {view_for:0};" + cases[1]["script"]}):
        altered = [cases[0], {**cases[1], **change}, cases[2]]
        result = mechanics._run(draft, CHECKLIST, altered, ui=False)
        assert not result["ok"] and "Too many mechanic actions" in result["error"], result
    repeated = [cases[0]] * 7 + cases[1:]
    full = mechanics._run(draft, CHECKLIST, repeated, ui=False)
    assert full["ok"] and full["steps"] == 14 and full["repeated_steps"] == 7
    exhausted = mechanics._run(draft, CHECKLIST, [*repeated, cases[0]], ui=False)
    assert not exhausted["ok"] and "Too many mechanic actions" in exhausted["error"]


def test_case_trace_binds_requests_independently_of_final_assertion(draft, cases):
    def trace(script):
        cases[0]["script"] = script
        report = verify(draft, CHECKLIST, cases)
        assert report["ok"], report
        return report["evidence"][0]["requests_hash"]

    original = cases[0]["script"]
    assert trace(original) == trace(original.replace("r.seat===1", "r.seat!==0"))
    assert trace(original) != trace(original.replace("4", "3"))
    assert trace(original) != trace("yield {view_for:null};" + original)
    expected = trace(original)
    cases[0]["script"] = original.replace("r.seat===1", "r.seat===0")
    failed = verify(draft, CHECKLIST, cases)
    assert not failed["ok"] and failed["failed_requests_hash"] == expected
    assert failed["assertion_failed"] is True
    cases[0]["script"] = "yield {move:{cell:4}}; throw Error('assertion failed');"
    thrown = verify(draft, CHECKLIST, cases)
    assert thrown["failed_requests_hash"] == expected and "assertion_failed" not in thrown


def test_edge_action_identity_includes_setup_queries_actor_and_move(draft, cases):
    prefix = "yield {move:{cell:4}};"

    def run(script):
        cases[2]["script"] = script + "return true;"
        return verify(draft, CHECKLIST, cases)

    accepted = run(prefix + "yield {reject:{cell:0}};")
    assert not accepted["ok"]
    key = accepted["accepted_rejection_key"]
    assert run(prefix + "yield {move:{cell:0}};")["evidence"][2]["target_key"] == key
    assert run(prefix + "yield {move:{cell:1}};")["evidence"][2]["target_key"] != key
    assert run(prefix + "yield {view_for:null};yield {move:{cell:0}};")["evidence"][2]["target_key"] != key
    assert run("yield {move:{cell:3}};yield {move:{cell:0}};")["evidence"][2]["target_key"] != key
    other = run(prefix + "yield {reject:{cell:0},seat:0};yield {move:{cell:0}};")
    assert len(other["evidence"][2]["rejection_keys"]) == 1
    assert key not in other["evidence"][2]["rejection_keys"]
    assert other["evidence"][2]["target_key"] != key


def test_terminal_replay_rejects_a_diverted_balance_even_when_totals_match(draft, cases):
    draft["server_code"] = draft["server_code"].replace(
        "payouts:payout(s,ctx)", "payouts:{[ctx.players[1].id]:ctx.pot}")
    report = verify(draft, CHECKLIST, cases)
    assert not report["ok"] and "standard platform settlement" in report["error"], report


def test_supplemental_path_must_emit_the_first_move_only_at_the_end(draft, cases):
    cases[0]["script"] = """
        const tap={type:"tap",id:"cell_4"};
        const r=yield {move:{cell:4},events:[tap,tap]};
        return r.state.board[4]===0;
    """
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert not report["ok"] and report["case"] == 1
    assert "must end by emitting" in report["error"]


def test_unlisted_fixture_setup_needs_exact_ui_replay_even_before_final_move(monkeypatch, draft, cases):
    from game_platform import game_builder_mechanics as mechanics

    # Model a non-exhaustive suggestion list without changing the rules or UI.
    observe = mechanics._observe

    def suggestions(*args):
        observation = observe(*args)
        if observation["ply"] == 3:
            observation["moves"] = [{"cell": 5}]
        return observation

    monkeypatch.setattr(mechanics, "_observe", suggestions)
    script = """
        const state={...start.state,board:[0,0,-1,1,-1,-1,-1,-1,-1],turn:1,turns:3};
        yield {fixture:{state,seat:1,ply:3,reason:'Before the fourth placement'}};
        const r=yield {move:{cell:4},events:[{type:'tap',id:'cell_4'}]};
        const end=yield {move:{cell:2}};
        return r.state.board[4]===1 && end.turn===null;
    """
    cases[2]["script"] = script
    result = mechanics._run(draft, CHECKLIST, cases, ui=True)
    assert result["ok"], result
    assert result["evidence"][2]["explicit_paths"][0]["ply"] == 3
    cases[2]["script"] = script.replace("cell_4", "cell_5")
    result = mechanics._run(draft, CHECKLIST, cases, ui=True)
    assert not result["ok"] and "must end by emitting" in result["error"], result
    cases[2]["script"] = script.replace(",events:[{type:'tap',id:'cell_4'}]", "")
    result = mechanics._run(draft, CHECKLIST, cases, ui=True)
    assert not result["ok"] and "suggestions" in result["error"], result


def test_bot_setup_and_private_view_obey_the_game_contract(draft, cases):
    # Use the starter's identity viewFor through the projected-state path.
    draft["all_state_public"] = False
    cases[0]["script"] = """
        if (typeof game!=='undefined' || typeof process!=='undefined' ||
            typeof require!=='undefined' || typeof fetch!=='undefined') return false;
        const r=yield {bot:'randomMove'};
        const cell=r.view.board.indexOf(-1);
        const after=yield {move:{cell}};
        return after.view.board[cell]===1;
    """
    cases[1]["script"] = "yield {reject:{cell:0},seat:1}; return true;"
    report = verify(draft, CHECKLIST, cases)
    assert report["ok"], report
    assert report["evidence"][0]["ply"] == 2
    assert report["evidence"][1]["seat"] == 1
    assert all(item["ui"] == 0 for item in report["coverage"])


@pytest.mark.parametrize("index,script,reason", [
    (0, "return true;", "explicit"),
    (0, "yield {bot:'computerMove'}; return true;", "explicit"),
    (0, "yield {move:{cell:4}}; return false;", "assertion failed"),
    (0, "yield {move:{cell:4}}; start.state.board[4]=-1; yield {move:{cell:4}}; return true;", "rejected"),
    (1, "yield {reject:{cell:0}}; return true;", "accepted"),
    (1, "yield {reject:{other:1}}; return true;", "schema"),
    (1, "yield {move:{cell:1}}; return true;", "explicit"),
])
def test_script_cannot_forge_a_pass(draft, cases, index, script, reason):
    cases[index]["script"] = script
    report = verify(draft, CHECKLIST, cases)
    assert not report["ok"] and reason in report["error"], report
    assert report["case"] == index + 1 and report["mechanic"] == 1
    assert report["seed"] == 66 and len(report["excerpt"]) <= 3000


def test_exploration_can_branch_from_a_real_position_without_awarding_coverage(draft, cases):
    from game_platform.game_builder_mechanics import explore_position

    script = """
        let r=start;
        for (const cell of [0,3,1,4,2]) r=yield {move:{cell}};
        if(r.turn!==null) return false;
        r=yield {rewind:1};
        if(r.ply!==4 || r.state.board[2]!==-1 || r.player!==start.player) return false;
        r=yield {move:{cell:8}};
        return r.ply===5 && r.state.board[8]===0 && r.turn!==null;
    """
    probe = explore_position(draft, players=2, seed=66, script=script)
    assert probe["sample"] == "true"
    for distance in (0, 1, 9, True):
        probe = explore_position(draft, players=2, seed=66,
                                 script="yield {rewind:" + json.dumps(distance) + "};")
        assert "Rewind" in probe["error"]
    cases[0]["script"] = "yield {move:{cell:4}}; yield {rewind:1}; yield {move:{cell:3}}; return true;"
    assert not verify(draft, CHECKLIST, cases)["ok"]


def test_checkpoint_cannot_seed_a_formal_case(draft, cases):
    from game_platform.game_builder_mechanics import _execute

    report = _execute(draft, CHECKLIST, cases, ui=False, explore=False, checkpoint={})
    assert not report["ok"] and "single-seed exploration" in report["error"]


def test_branch_probe_reports_replayable_indices_after_backtracking():
    from game_platform.game_builder_mechanics import BRANCH_SEARCH, _generator

    step = _generator("return yield* findBranch(start,2,(b,m,a)=>a.outcome==='hit');" + BRANCH_SEARCH)
    opening = {"turn": ["a"], "moves": ["left", "right"], "ply": 0}
    assert step(opening) == [False, {"move": "left"}]
    assert step({"turn": None, "outcome": "miss", "ply": 1}) == [False, {"rewind": 1}]
    assert step(opening) == [False, {"move": "right"}]
    assert step({"turn": ["b"], "moves": ["finish"], "ply": 1}) == [False, {"move": "finish"}]
    assert step({"turn": None, "outcome": "hit", "ply": 2}) == [
        True, {"indices": [1, 0], "move": "finish", "ply": 2, "outcome": "hit"}]


def test_ui_cannot_substitute_a_different_legal_move(draft, cases):
    cases[0]["events"] = [{"type": "tap", "id": "cell_3"}]
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert not report["ok"] and "must end by emitting" in report["error"], report
    assert "cell_4" in report["offered_events"] and report["case"] == 1


def test_missing_and_duplicate_requirements_are_rejected(cases):
    with pytest.raises(ValueError, match="distinct"):
        validate_mechanics(["Trade", " trade "])
    with pytest.raises(ValueError, match="distinct"):
        validate_mechanics([str(i) for i in range(31)])
    with pytest.raises(ValueError, match="3–60"):
        validate_cases(CHECKLIST, cases * 21)
    with pytest.raises(ValueError, match="Missing positive or edge"):
        validate_cases([*CHECKLIST, "Another essential action"], cases)
    cases[1]["kind"] = "positive"
    with pytest.raises(ValueError, match="negative"):
        validate_cases(CHECKLIST, cases)
    cases[1]["mechanic"] = True
    with pytest.raises(ValueError, match="Invalid mechanic case 2"):
        validate_cases(CHECKLIST, cases)


def test_supplemental_probe_replays_ui_without_granting_acceptance(draft):
    from game_platform.game_builder_mechanics import explore_position

    def probe(events):
        return explore_position(draft, players=2, seed=66, ui=True,
                                script="yield {move:{cell:4},events:" + json.dumps(events) + "}; return true;")

    tap = {"type": "tap", "id": "cell_4"}
    result = probe([tap])
    assert json.loads(result["ui_path"]) == [tap]
    assert len(json.loads(result["enabled_before_each_event"])) == 1
    assert "coverage" not in result and "evidence" not in result
    assert "must end by emitting" in probe([tap, tap])["error"]


def test_opening_evidence_replays_numeric_setup_without_replacing_real_moves(draft, cases):
    from game_platform.game_builder_mechanics import explore_position

    draft["server_code"] = draft["server_code"].replace(
        "return {state:fresh(),turn:", """
        const state=fresh();
        for(let i=0;i<24;i++){
          const x=ctx.random();
          if(i===2) state.roll=Math.floor(x*6)+1;
        }
        return {state,turn:""")
    script = """
        const draws=yield {opening_draws:true};
        if(draws.length!==16 || start.state.roll!==1+Math.floor(draws[2]*6)) return false;
    """
    cases[0]["script"] = script + cases[0]["script"]
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    probe = explore_position(draft, players=2, seed=66, script=script+"return true;")
    assert probe["opening_draws"] == report["evidence"][0]["opening_draws"]
    assert "opening_draws" not in report["evidence"][1]
    cases[0]["script"] = script + "return true;"
    assert "explicit" in verify(draft, CHECKLIST, cases)["error"]
    cases[0]["script"] = script + "yield {fixture:{}};"
    assert "seeded opening" in verify(draft, CHECKLIST, cases)["error"]


def test_explorations_observe_only_synthetic_play_and_never_grant_coverage(draft):
    from game_platform.game_builder_mechanics import explore_position

    probe = explore_position(draft, players=2, seed=66, script="""
        const r = yield {move:{cell:4}};
        return [r.seat, r.state.board[4]];
    """)
    assert probe == {"seed": 66, "ply": 1, "sample": "[1,0]"}
    assert "error" in explore_position(draft, players=2, seed=66, script="return process.env;")
    assert "error" in explore_position(draft, players=2, seed=-1, script="return true;")


def test_exploration_misses_advance_the_seed_within_the_same_budget(draft):
    from game_platform.game_builder_mechanics import explore_position

    result = explore_position(draft, players=2, seed=66, seeds=3, script="return null;")
    assert result == {"seed": 68, "ply": 0, "sample": "null"}
    assert "error" in explore_position(draft, players=2, seed=0, seeds=33, script="return true;")


def test_schema_checked_fixture_must_exercise_rules_and_original_renderer(draft, cases):
    cases[2]["script"] = """
        const state={...start.state,board:[0,0,-1,1,1,-1,-1,-1,-1],turns:4};
        const before=yield {fixture:{state,seat:0,ply:4,reason:'Two marks for each side'}};
        const after=yield {move:{cell:2}};
        return before.turn[0]===start.player && before.ply===4 && after.ply===5 &&
            after.turn===null && after.outcome.winner_ids[0]===start.player;
    """
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    assert "fixture" not in report["evidence"][0]
    last = report["evidence"][2]
    assert last["fixture"]["ply"] == 4
    assert last["terminal"] and "cell_2" in last["path"]
    cases[2]["events"] = [{"type": "tap", "id": "cell_5"}]
    assert not verify(draft, CHECKLIST, cases, ui=True)["ok"]


@pytest.mark.parametrize("index,script", [
    (0, "yield {fixture:f}; yield {move:{cell:1}};"),
    (1, "yield {fixture:f}; yield {reject:{cell:0}};"),
    (2, "yield {fixture:{...f,state:{}}}; yield {move:{cell:0}};"),
    (2, "yield {fixture:{...f,seat:2}}; yield {move:{cell:0}};"),
    (2, "yield {fixture:{...f,outcome:{kind:'draw'}}}; yield {move:{cell:0}};"),
    (2, "yield {fixture:f};"),
    (2, "yield {fixture:f}; yield {fixture:f}; yield {move:{cell:0}};"),
    (2, "yield {move:{cell:4}}; yield {fixture:f}; yield {move:{cell:0}};"),
])
def test_fixtures_cannot_replace_opening_cases_or_inject_results(draft, cases, index, script):
    cases[index]["script"] = ("const f={state:start.state,seat:0,ply:0,reason:'setup'};"
                              + script + "return true;")
    report = verify(draft, CHECKLIST, cases)
    assert not report["ok"] and report["case"] == index + 1, report


def test_edge_rejections_require_real_setup_and_a_playable_continuation(draft, cases):
    from game_platform.game_builder_mechanics import explore_position

    setup = """
        const state={...start.state,board:[0,0,-1,1,-1,-1,-1,-1,-1],turn:1,turns:3};
        yield {fixture:{state,seat:1,ply:3,reason:'Before the fourth placement'}};
    """
    move = "const before=yield {move:{cell:4}};"
    reject = "const same=yield {reject:{cell:4}};"
    finish = """
        const after=yield {move:{cell:2}};
        return same.ply===before.ply && same.state.board[4]===1 && after.turn===null;
    """
    cases[2]["script"] = setup + move + reject + finish
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    last = report["evidence"][2]
    assert last["rejected"] == [{"seat": 0, "ply": 4, "move": '{"cell":4}'}]
    assert last["terminal"] and "cell_2" in last["path"]
    probe = explore_position(draft, players=2, seed=66, script=cases[2]["script"])
    assert probe["sample"] == "true"
    for bad, error in (
        (setup + reject + move + finish, "legal setup move"),
        (setup + move + reject + "return true;", "explicit"),
        (setup + move + "yield {reject:{cell:2}};" + finish, "accepted"),
        (setup + move + "yield {reject:{bogus:4}};" + finish, "schema"),
    ):
        cases[2]["script"] = bad
        result = verify(draft, CHECKLIST, cases)
        assert not result["ok"] and error in result["error"], result


def test_private_alternate_is_checked_without_changing_the_played_state(draft, cases):
    from game_platform.public_game_state import IDENTITY_VIEW

    draft["all_state_public"] = False
    draft["server_code"] = draft["server_code"].replace(
        IDENTITY_VIEW.strip(), "game.viewFor = s => ({...s, scores:[0,0]});")
    original = cases[2]["script"]
    compare = "yield {view_for:0,same_view_with:{...start.state,scores:[1,0]}};"
    cases[2]["script"] = (compare + "const first=yield {move:{cell:0}};"
                          "return first.state.scores[0]===0;")
    report = verify(draft, CHECKLIST, cases)
    assert report["ok"], report
    assert report["steps"] == 6
    assert json.loads(report["evidence"][2]["views_checked"][0]["same_view_checked"]) == ["scores"]
    for replacement, error in [("scores:[0,0]", "different private state"),
                               ("turns:1", 'Changed view fields: ["turns"]'),
                               ("scores:[-1,0]", "state_schema")]:
        cases[2]["script"] = compare.replace("scores:[1,0]", replacement) + original
        result = verify(draft, CHECKLIST, cases)
        assert not result["ok"] and error in result["error"], result
    cases[2]["script"] = original
    cases[0]["script"] = compare + cases[0]["script"]
    assert verify(draft, CHECKLIST, cases)["ok"]
    cases[0]["script"] = compare + "return true;"
    assert "explicit" in verify(draft, CHECKLIST, cases)["error"]


def test_synthetic_views_use_same_position_and_cannot_replace_moves(draft, cases):
    from game_platform.public_game_state import IDENTITY_VIEW

    draft["all_state_public"] = False
    draft["server_code"] = draft["server_code"].replace(IDENTITY_VIEW.strip(), """
        game.viewFor = (state,id,ctx) => ({...state,
            scores:[ctx.players.findIndex(p=>p.id===id)+1, state.turns]});
    """)
    cases[0]["script"] = """
        const r=yield {move:{cell:4}};
        const owner=yield {view_for:0};
        const other=yield {view_for:1};
        const spectator=yield {view_for:null};
        return owner.scores[0]===1 && other.scores[0]===2 && spectator.scores[0]===0 &&
            [owner,other,spectator].every(v=>v.scores[1]===r.ply && v.board[4]===0);
    """
    report = verify(draft, CHECKLIST, cases)
    assert report["ok"], report
    assert report["evidence"][0]["views_checked"] == [{"ply": 1, "seat": i} for i in (0, 1, None)]
    assert report["steps"] == 11
    for script, message in (
        ("yield {view_for:null}; return true;", "explicit"),
        ("yield {view_for:'id'}; return true;", "synthetic seat"),
        ("yield {view_for:true}; return true;", "synthetic seat"),
        ("yield {view_for:2}; return true;", "synthetic seat"),
        ("for(let i=0;i<33;i++) yield {view_for:0}; return true;", "Too many view"),
    ):
        cases[0]["script"] = script
        result = verify(draft, CHECKLIST, cases)
        assert not result["ok"] and message in result["error"], result


def test_view_checks_render_the_real_waiting_and_spectator_scenes(draft, cases):
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        if(input.my_player_index===null && input.move_count===1)
          result.timeline={key:'first',steps:[[{piece_id:'piece_4',from:{opacity:0},duration_ms:160}]]};
        return result;
      }
    }
    """
    cases[0]["script"] = """
        const r=yield {move:{cell:4}};
        const other=yield {view_for:0};
        const observer=yield {view_for:null};
        return r.seat===1 && other.board[4]===0 && observer.board[4]===0;
    """
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    waiting, spectator = report["evidence"][0]["views_checked"]
    assert waiting["seat"] == 0 and spectator["seat"] is None
    assert "timeline" not in waiting
    assert json.loads(spectator["timeline"])["steps"][0][0]["piece_id"] == "piece_4"
    for view in (waiting, spectator):
        assert view["acting"] is None and view["ply"] == 1
        assert view["actionable_pieces"] == view["drop_choices"] == 0
        assert json.loads(view["piece_types"])


def test_local_navigation_and_unavailable_tap_never_replace_a_real_move(draft, cases):
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        result.scene.controls=[{id:'inspect',kind:'button',label:'Inspect',local_only:true}];
        for(const p of result.scene.pieces){
          p.actions=['tap'];
          if(input.event?.id===p.id || input.event?.id==='inspect'){
            p.id='detail';
            result.scene.labels=[{id:'status',text:'Detail',x:10,y:15}];
          }
        }
        return result;
      }
    }
    """
    cases[0]["script"] = """
        const r=yield {move:{cell:4}};
        for(const viewer of [0,1,null]){
          const view=yield {view_for:viewer, events:[{type:'tap',id:viewer===1?'piece_4':'inspect'}],
                            visible:['detail'], labels:{status:'Detail'}, unavailable_tap:'cell_4'};
          if(view.board[4]!==0) return false;
        }
        return r.seat===1;
    """
    assert verify(draft, CHECKLIST, cases)["ok"]
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    evidence = report["evidence"][0]
    assert evidence["ui_events"] == 1 and evidence["ply"] == 1
    for record in evidence["views_checked"]:
        assert record["unavailable_tap_checked"] == "cell_4"
        assert json.loads(record["visible_checked"])[0]["id"] == "detail"
        assert record["labels_checked"] == {"status": "Detail"}
        if record["seat"] != 1:
            assert json.loads(record["offered_taps"]) == ["inspect"]
            assert record["actionable_pieces"] == 0
    for viewer in ("null", "0"):
        cases[0]["script"] = ("yield {move:{cell:4}}; yield {view_for:" + viewer +
                              ",events:[{type:'tap',id:'piece_4'}]}; return true;")
        assert "local_only" in verify(draft, CHECKLIST, cases, ui=True)["error"]
    cases[0]["script"] = "yield {view_for:null,unavailable_tap:'cell_4'}; return true;"
    assert "explicit" in verify(draft, CHECKLIST, cases, ui=True)["error"]


def test_finished_navigation_checks_each_control_against_the_rendered_scene(draft, cases):
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        result.scene.controls=[{id:'next',kind:'button',label:'Next',local_only:!input.event}];
        return result;
      }
    }
    """
    cases[2]["script"] = cases[2]["script"].replace(
        "return r.turn", "yield {view_for:0,events:Array(2).fill({type:'tap',id:'next'})}; return r.turn")
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert not report["ok"] and "local_only" in report["error"], report
    draft["declarative_ui"]["ui_code"] = draft["declarative_ui"]["ui_code"].replace(
        "local_only:!input.event", "local_only:true")
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report


def test_local_only_control_cannot_prove_a_submission_even_on_turn():
    from types import SimpleNamespace
    from game_platform.game_ui_actions import replay_actions, scene_event

    control = {"id": "next", "kind": "button", "local_only": True}
    frame = {"scene": {"controls": [control]}}
    ui = SimpleNamespace(reduce=lambda *_: {"make_move": "finish"})
    message = {"status": "ongoing", "acting_for_player_index": 0}
    with pytest.raises(ValueError, match="local_only"):
        scene_event(ui, message, frame, "finish")
    with pytest.raises(ValueError, match="local_only"):
        replay_actions(ui, message, frame, "finish", [{"type": "tap", "id": "next"}])


def test_saved_viewers_observe_the_terminal_frame_independently(draft, cases):
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        const frame=input.state_changed??input;
        const panel=input.event?.id??local?.panel??'fresh';
        result.scene.controls=['history','details'].map(id=>({id,kind:'button',local_only:true,label:id}));
        result.scene.labels=[{id:'panel',text:panel+' '+frame.status,x:5,y:10}];
        result.local_state={panel};
        return result;
      }
    }
    """
    cases[2]["script"] = """
        for (const cell of [0,3,1,4]) yield {move:{cell}};
        yield {view_for:null,events:[{type:'tap',id:'history'}],keep_ui:true};
        yield {view_for:1,events:[{type:'tap',id:'details'}],keep_ui:true};
        const r=yield {move:{cell:2}};
        yield {view_for:1,continue_ui:true,labels:{panel:'details over'}};
        yield {view_for:null,labels:{panel:'fresh over'}};
        yield {view_for:null,continue_ui:true,labels:{panel:'history over'}};
        return r.turn===null && r.outcome.winner_ids[0]===start.player;
    """
    rules = verify(draft, CHECKLIST, cases)
    assert rules["ok"], rules
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    evidence = report["evidence"][-1]
    assert evidence["requests_hash"] == rules["evidence"][-1]["requests_hash"]
    views = evidence["views_checked"]
    assert views[0]["keep_ui"] and views[1]["keep_ui"]
    assert views[2]["continued_from_ply"] == views[4]["continued_from_ply"] == 4
    assert "continued_from_ply" not in views[3]


def test_waiting_view_state_cannot_cross_seats_plies_rewinds_or_enter_play(draft):
    from game_platform.game_builder_mechanics import explore_position

    save = "yield {view_for:1,keep_ui:true};"
    move = "yield {move:{cell:4}};"
    resume = "yield {view_for:1,continue_ui:true};"
    for script in [save + resume, save + move + "yield {view_for:null,continue_ui:true};",
                   save + move + "yield {view_for:0,continue_ui:true};",
                   save + move + "yield {move:{cell:3}};" + resume,
                   save + move + "yield {rewind:1};" + move + resume,
                   save + move + "yield {move:{cell:3},events:[{type:'tap',id:'cell_3'}],continue_ui:true};"]:
        result = explore_position(draft, players=2, seed=66, ui=True, script=script)
        assert "same seat" in result["error"], result
    for script in ["yield {view_for:0,keep_ui:true};", "yield {view_for:null,keep_ui:1};"]:
        result = explore_position(draft, players=2, seed=66, script=script)
        assert "waiting seat or spectator" in result["error"]


def test_explicit_path_can_continue_only_its_own_seats_previous_submission(draft):
    from game_platform.game_builder_mechanics import explore_position

    draft["server_code"] = draft["server_code"].replace("s.turn=1-seat;", "s.turn=seat;")
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        if(input.type==='state_changed'){
          result.scene.labels=[{id:'previous',text:local?.tap??'New',x:5,y:10}];
          result.local_state=local;
        }else if(result.make_move){
          if(input.event.id==='cell_3' && local?.tap!=='cell_4') delete result.make_move;
          result.local_state={tap:input.event.id};
        }
        return result;
      }
    }
    """
    def probe(script):
        return explore_position(draft, players=2, seed=66, ui=True, script=script)

    first = "yield {move:{cell:4},events:[{type:'tap',id:'cell_4'}]};"
    second = "yield {move:{cell:3},events:[{type:'tap',id:'cell_3'}],continue_ui:true};"
    result = probe(first + """
        yield {view_for:0,labels:{previous:'New'}};
        yield {view_for:0,continue_ui:true,labels:{previous:'cell_4'}};
    """ + second + "return true;")
    assert result["sample"] == "true", result
    assert result["views_checked"][1]["continued_from_ply"] == 0
    assert result["explicit_paths"][1]["continued_from_ply"] == 0
    assert "must end by emitting" in probe(first + second.replace(",continue_ui:true", ""))["error"]
    for script in ["yield {view_for:0,continue_ui:true};",
                   first + "yield {view_for:1,continue_ui:true};",
                   first + "yield {view_for:null,continue_ui:true};",
                   first + "yield {rewind:1};" + second,
                   "yield {move:{cell:4}};" + second]:
        assert "same seat" in probe(script)["error"]


def test_view_can_assert_scene_text_before_and_after_a_real_move(draft, cases):
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        result.scene.labels=[{id:'progress',text:'Turn '+(input.move_count??0),x:5,y:10}];
        return result;
      }
    }
    """
    cases[0]["script"] = """
        yield {view_for:0,labels:{progress:'Turn 0'}};
        const r=yield {move:{cell:4}};
        yield {view_for:null,labels:{progress:'Turn 1'}};
        return r.state.board[4]===0;
    """
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert report["ok"], report
    before, after = report["evidence"][0]["views_checked"]
    assert json.loads(before["labels"]) == before["labels_checked"] == {"progress": "Turn 0"}
    assert after["labels_checked"] == {"progress": "Turn 1"}
    cases[0]["script"] = cases[0]["script"].replace("Turn 1", "Turn 2")
    error = verify(draft, CHECKLIST, cases, ui=True)["error"]
    assert "label mismatch at ply 1 for viewer None" in error
    assert '"expected":"Turn 2"' in error and '"actual":"Turn 1"' in error


@pytest.mark.parametrize("query,reason", [
    ("unavailable_tap:'cell_4'", "is offered"),
    ("events:[{type:'tap',id:'cell_4'}]", "cannot submit"),
    ("events:[{type:'tap',id:'missing'}]", "not offered"),
    ("visible:['missing']", "missing"),
    ("labels:{missing:'expected'}", "label mismatch"),
    ("labels:{missing:null}", "label IDs"),
    ("labels:{status:'x'.repeat(1201)}", "1200 bytes"),
    ("events:Array(33).fill({type:'tap',id:'cell_4'})", "1–32"),
])
def test_local_view_checks_fail_closed(draft, cases, query, reason):
    cases[0]["script"] = "yield {view_for:0," + query + "};" + cases[0]["script"]
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert not report["ok"] and reason in report["error"], report


def test_unavailable_tap_cannot_emit_a_move(draft, cases):
    draft["declarative_ui"]["ui_code"] += """
    {
      const original=gameUI.reduce;
      gameUI.reduce=function(input,local){
        const result=original.call(this,input,local);
        if(input.event?.id==='disabled') result.make_move={cell:4};
        return result;
      }
    }
    """
    cases[0]["script"] = "yield {view_for:0,unavailable_tap:'disabled'};" + cases[0]["script"]
    report = verify(draft, CHECKLIST, cases, ui=True)
    assert not report["ok"] and "unavailable tap emitted" in report["error"], report


def test_late_repair_probe_never_substitutes_for_full_replay(draft, cases):
    from game_platform.game_builder_mechanics import diagnose_repair

    cases[0]["script"] = 'throw Error("earlier failure")'
    good = cases[-1]["script"]
    cases[-1]["script"] = 'throw Error("later failure")'
    failure = diagnose_repair(draft, CHECKLIST, cases, 2, ui=True)
    assert failure["case"] == 3 and not failure["ok"] and "later failure" in failure["error"]
    assert "evidence" not in failure and "coverage" not in failure
    cases[-1]["script"] = good
    assert diagnose_repair(draft, CHECKLIST, cases, 2, ui=True) is None
    full = verify(draft, CHECKLIST, cases, ui=True)
    assert not full["ok"] and full["case"] == 1 and "earlier failure" in full["error"]


def test_empty_fixture_diagnostic_identifies_the_selected_seat(draft, cases):
    for field in ("state_schema", "view_schema"):
        draft["unit_tests"][field]["properties"]["legal_moves"] = {"type": "array", "items": {"type": "integer"}}
    cases[2]["script"] = """
        const state={...start.state,legal_moves:[]};
        yield {fixture:{state,seat:1,ply:1,reason:'No projected choices'}};
        yield {move:{cell:1}};
        return true;
    """
    report = verify(draft, CHECKLIST, cases)
    assert not report["ok"] and "Fixture seat 1 has an empty legal move list" in report["error"]
