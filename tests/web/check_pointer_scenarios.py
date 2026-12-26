"""Exercise the real submission auditor with and without decorative occlusion."""

import json
import runpy
from pathlib import Path

from game_platform.pointer_scenarios import PointerScenario


ROOT = Path(__file__).resolve().parents[2]
AUDIT = runpy.run_path(str(ROOT / "audit/submission-browser.py"))


def step(seat, label, x=0.5, *, select=False):
    return {"seat": seat, "label": label, "x": x, "y": 0.5,
            "outcome": "select" if select else "move", **({} if select else {"move": {"add": 1}})}


def fixture(covered):
    candidate = AUDIT["smoke_candidate"]()
    candidate["pointer_scenarios"] = [PointerScenario.model_validate({"steps": steps}).model_dump() for steps in (
        [step(0, "Empty slot")],
        [step(0, "Empty slot", 0.25), step(1, "Occupied slot: Move", select=True), step(1, "Commit slot")],
    )]
    game = candidate["game"]
    game.update(version=7, allowed_player_counts=[2], supported_match_kinds=["multiplayer"])
    game["server_code"] = game["server_code"].replace("{state:{n},turn:[ctx.players[0].id]}",
                                                      "{state:{n},turn:[ctx.players[n % 2].id]}")
    game["declarative_ui"] = {
        "format": "buildplay-ui", "version": 1, "viewport": {"width": 360, "height": 120},
        "boards": [{"id": "board", "kind": "grid", "x": 0, "y": 0, "width": 360,
                    "height": 120, "rows": 1, "columns": 3}],
        "piece_types": {"token": {"shape": "rect", "width": 100, "height": 100, "color": "#f0a032"}},
        "motion": {"move_ms": 0},
        "ui_code": """const gameUI={reduce(input){
          const m=input.type==='ui_event'?input.state_changed:input;
          const n=(m.view||m.state).n;
          const active=m.status==='ongoing'&&m.acting_for_player_index!=null;
          // Every client sees the piece. Only the acting client receives its destination.
          const scene={pieces:n===1?[{id:'source',type:'token',board:'board',position:{cell:'0'},
            ...(active?{actions:['move'],move_targets:['commit']}:{actions:[]}),aria_label:'Occupied slot'}]:[],
            targets:!active?[]:n===0?[{id:'empty',board:'board',position:{cell:'0'},aria_label:'Empty slot'}]:
            [{id:'commit',board:'board',position:{cell:'2'},aria_label:'Commit slot'}],
            labels:COVERED&&n<2?[{id:'decor',text:'██',x:47,y:42,font_size:30,color:'#324453'}]:[]};
          return {scene,...(active&&input.type==='ui_event'&&
            (input.event.id==='empty'||input.event.id==='commit'||input.event.target_id==='commit')
            ?{make_move:{add:1}}:{})};
        }};""".replace("COVERED", json.dumps(covered)),
    }
    return candidate


def check():
    for covered in (True, False):
        report = AUDIT["browser_report"](fixture(covered))
        for run in report["pointer_runs"]:
            print(json.dumps({"covered": covered, **run}), flush=True)
            if covered:
                assert run["error"] and "is occluded" in run["error"], run
                assert len(run["points"]) == 1 + run["scenario"], run
                assert all(point["passed"] for point in run["points"][:-1]), run
                assert run["points"][-1]["point"] and not run["points"][-1]["hit"], run
            else:
                assert run["error"] is None, run
                assert len(run["points"]) == (3 if run["scenario"] else 1), run
                assert all(point["passed"] and point["hit"] for point in run["points"]), run


if __name__ == "__main__":
    check()
