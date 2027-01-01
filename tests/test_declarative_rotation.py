"""Rotation in both directions, flipping and target placement previews."""

import subprocess
import sys

import pytest

from game_platform import game_builder_javascript
from game_platform.declarative_ui import (
    SCHEMA, DeclarativeLogic, DeclarativeUIError, PlannerError, validate_response,
)
from game_platform.tests.test_declarative_ui import spec, state_changed


def tile(**updates):
    return {"id": "tile", "type": "token", "board": "board",
            "position": {"cell": "0"}, **updates}


def target(**updates):
    return {"id": "place", "board": "board", "position": {"cell": "4"}, **updates}


@pytest.mark.parametrize("actions", [["flip"], ["rotate", "flip"],
                                     ["tap", "move", "rotate", "flip", "scale"]])
def test_flip_is_a_portable_piece_action(actions):
    properties = {"actions": actions}
    if "move" in actions:
        properties["move_targets"] = ["place"]
    result = {"scene": {"pieces": [tile(**properties)], "targets": [target()]}}
    assert validate_response(spec(), result) == result


def test_flip_cannot_repeat_or_be_misspelled():
    for actions in (["flip", "flip"], ["mirror"]):
        with pytest.raises(DeclarativeUIError):
            validate_response(spec(), {"scene": {"pieces": [tile(actions=actions)]}})


REDUCER = """
const gameUI={reduce(message,localState){
  const m=message.type==='ui_event'?message.state_changed:message;
  const state=Object.assign({rotation:0,flipped:false},localState||{});
  if(message.type==='ui_event'){
    if(message.event.type==='rotate')state.rotation=((state.rotation+message.event.delta)%360+360)%360;
    if(message.event.type==='flip')state.flipped=!state.flipped;
  }
  const cells=state.rotation%180===0?['3','4']:['1','4'];
  return {scene:{pieces:[{id:'tile',type:'token',board:'board',position:{cell:'0'},
    rotation:state.rotation,actions:['rotate','flip'],move_targets:['place']}],
    targets:[{id:'place',board:'board',position:{cell:'4'},
      preview:cells.map(cell=>({position:{cell},color:state.flipped?'#ff0000':'#00ff00'}))}]},
    local_state:state};
}};
"""


@pytest.mark.parametrize("events,expected", [
    ([{"type": "rotate", "id": "tile", "delta": -90}], {"rotation": 270, "flipped": False}),
    ([{"type": "rotate", "id": "tile", "delta": 90}], {"rotation": 90, "flipped": False}),
    ([{"type": "flip", "id": "tile"}], {"rotation": 0, "flipped": True}),
    ([{"type": "flip", "id": "tile"}, {"type": "flip", "id": "tile"}], {"rotation": 0, "flipped": False}),
])
def test_counterclockwise_rotation_and_flip_reach_the_reducer_as_json(events, expected):
    logic = DeclarativeLogic(spec(REDUCER))
    local = logic.reduce(state_changed())["local_state"]
    for event in events:
        result = logic.reduce({"type": "ui_event", "state_changed": state_changed(),
                               "event": event}, local)
        local = result["local_state"]
        assert "make_move" not in result
    assert local == expected
    preview = result["scene"]["targets"][0]["preview"]
    assert len(preview) == 2 and preview[1]["position"] == {"cell": "4"}


@pytest.mark.parametrize("event", [
    {"type": "flip", "id": "tile", "delta": 90},
    {"type": "flip", "id": "tile", "factor": 1.1},
    {"type": "flip"},
])
def test_flip_events_take_no_parameters(event):
    with pytest.raises(DeclarativeUIError):
        DeclarativeLogic(spec(REDUCER)).reduce({"type": "ui_event", "event": event,
                                              "state_changed": state_changed()})


def test_target_previews_accept_cells_points_colors_rotation_and_text():
    preview = [{"position": {"cell": "4"}, "color": "#4f8cff", "rotation": 90, "text": "2"},
               {"position": {"x": 300, "y": 500}}]
    result = {"scene": {"targets": [target(preview=preview)]}}
    assert validate_response(spec(), result) == result
    assert "preview" in SCHEMA["$defs"]["target"]["properties"]


@pytest.mark.parametrize("preview", [
    [],
    [{"position": {"cell": "9"}}],
    [{"position": {"cell": "1"}, "asset": "missing"}],
    [{"position": {"cell": "1"}, "color": "blue"}],
    [{"position": {"cell": "1"}, "opacity": 0.5}],
    [{"position": {"cell": "1"}, "text": "x" * 41}],
    [{"color": "#4f8cff"}],
    [{"position": {"cell": "1"}}] * 65,
])
def test_invalid_target_previews_are_rejected(preview):
    with pytest.raises(DeclarativeUIError):
        validate_response(spec(), {"scene": {"targets": [target(preview=preview)]}})


PLACING = REDUCER.replace(
    "    local_state:state};",
    "    local_state:state,...(message.type==='ui_event'&&message.event.type==='drop'?"
    "{make_move:{place:message.event.target_id,rotation:state.rotation,flipped:state.flipped}}:{})};")


@pytest.mark.parametrize("move", [
    {"place": "place", "rotation": 0, "flipped": False},
    {"place": "place", "rotation": 270, "flipped": False},
    {"place": "place", "rotation": 180, "flipped": True},
])
def test_publisher_reaches_moves_that_need_rotation_and_flip_through_offered_tools(move):
    from game_platform.game_ui_actions import scene_event
    logic = DeclarativeLogic(spec(PLACING))
    frame = logic.reduce(state_changed())
    answer = scene_event(logic, state_changed(), frame, move)
    assert answer["make_move"] == move


def test_publisher_search_is_bounded_when_no_offered_action_matches():
    from game_platform.game_ui_actions import scene_event
    logic = DeclarativeLogic(spec(PLACING))
    with pytest.raises(ValueError, match="no offered UI action"):
        scene_event(logic, state_changed(), logic.reduce(state_changed()),
                    {"place": "elsewhere", "rotation": 0, "flipped": False}, budget=60)


@pytest.mark.parametrize("event_type", ["tap", "drop"])
@pytest.mark.parametrize("hidden", [False, True])
def test_publisher_cannot_play_hidden_pieces(event_type, hidden):
    from game_platform.game_ui_actions import scene_event
    code = """const gameUI={reduce(m){return {
      scene:{pieces:[{id:'tile',type:'token',board:'board',position:{cell:'0'},
        hidden:HIDDEN,actions:['tap'],move_targets:['place']}],
        targets:[{id:'place',board:'board',position:{cell:'4'}}]},
      ...(m.type==='ui_event'&&m.event.id==='tile'&&m.event.type==='EVENT'
        ?{make_move:{place:'place'}}:{})};}};"""
    code = code.replace("HIDDEN", "true" if hidden else "false").replace("EVENT", event_type)
    logic = DeclarativeLogic(spec(code))
    message = state_changed()
    frame = logic.reduce(message)
    if hidden:
        with pytest.raises(ValueError, match="no offered UI action"):
            scene_event(logic, message, frame, {"place": "place"}, budget=10)
    else:
        assert scene_event(logic, message, frame, {"place": "place"})["make_move"] == {"place": "place"}


def test_planner_checkpoints_are_json_whitespace_and_ignore_unexpected_output(monkeypatch):
    import json
    import signal

    run = subprocess.run
    outputs = []

    def record(*args, **kwargs):
        result = run(*args, **kwargs)
        outputs.append(result.stdout)
        return result

    monkeypatch.setattr(subprocess, "run", record)
    logic = DeclarativeLogic(spec(PLACING + "\nfunction planUiEvents(){return null;}"))
    assert logic.plan_events({}, state_changed(), None) is None
    output, = outputs
    assert output.startswith(b"\t" * 5 + b'"')
    assert json.loads(output) == "null"
    assert output.endswith(b"\n\t")
    for raw, expected in ((b"", "no_checkpoint"), (output, "after_reply"),
                          (b"\tprivate", None), (b"\t" * 6, None), (output[:-1], None)):
        failure = subprocess.CalledProcessError(-signal.SIGABRT, ["private"], output=raw)
        assert game_builder_javascript.aborted_planner_phase(failure) == expected


@pytest.mark.parametrize("flags", [(), ("--plan",)])
def test_root_javascript_launch_drops_privileges_after_exec_and_fails_closed(monkeypatch, flags):
    calls = []

    def missing_launcher(command, **kwargs):
        calls.append(command)
        assert not {"user", "group", "extra_groups", "preexec_fn"} & kwargs.keys()
        assert kwargs["env"] == {} and kwargs["check"] is True
        assert kwargs["input"] == b"private"
        raise FileNotFoundError

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(game_builder_javascript.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(subprocess, "run", missing_launcher)
    with pytest.raises(FileNotFoundError):
        game_builder_javascript._run_worker(b"private", 0.05, 16777216, 262144, *flags)
    command, = calls
    assert command[:9] == ["/usr/bin/setpriv", "--reuid=nobody", "--regid=nogroup",
                           "--clear-groups", "--no-new-privs", "--", sys.executable, "-I", "-B"]
    assert command[9].endswith("game_builder_javascript.py")
    assert command[10:] == ["0.05", "16777216", "262144", *flags]


def test_planner_does_not_inherit_the_service_environment_on_macos(monkeypatch):
    logic = DeclarativeLogic(spec(PLACING + "\nfunction planUiEvents(){return null;}"))
    clean_environments = []

    def run(command, **kwargs):
        assert command[-1] == "--plan"
        clean_environments.append(kwargs.get("env") == {})
        return subprocess.CompletedProcess(command, 0, stdout=b'"null"')

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", run)
    assert logic.plan_events({}, state_changed(), None) is None
    assert clean_environments == [True]


@pytest.mark.parametrize("error,reason", [
    (subprocess.CalledProcessError(-11, "planner"), "worker_exit"),
    (subprocess.TimeoutExpired("planner", 3), "worker_timeout"),
    (OSError("private path"), "worker_os"),
])
def test_planner_failure_never_runs_the_hint_in_the_api(monkeypatch, error, reason):
    logic = DeclarativeLogic(spec(PLACING + "\nfunction planUiEvents(){return null;}"))

    def fail(command, **kwargs):
        assert command[-1] == "--plan"
        assert kwargs["check"] and kwargs["timeout"] == 3
        raise error

    with monkeypatch.context() as worker:
        worker.setattr(subprocess, "run", fail)
        worker.setattr(game_builder_javascript, "_plan_in_worker", lambda *args: pytest.fail("in-process planner"))
        for _ in range(3):
            with pytest.raises(PlannerError, match="planUiEvents failed") as failure:
                logic.plan_events({}, state_changed(), None)
            assert failure.value.__cause__ is error
            assert failure.value.reason == reason
    assert logic.plan_events({}, state_changed(), None) is None


@pytest.mark.parametrize("code,reason", [
    ("throw Error('private source'); function planUiEvents(){}", "source"),
    ("function planUiEvents(){throw Error('private move')}", "invocation"),
])
def test_planner_phase_never_reveals_javascript_errors(code, reason):
    logic = DeclarativeLogic(spec(PLACING + "\n" + code))
    with pytest.raises(PlannerError) as failure:
        logic.plan_events({}, state_changed(), None)
    assert str(failure.value) == "planUiEvents failed or exceeded its execution limits"
    assert failure.value.reason == reason


def test_authoring_plan_replays_real_actions_in_fresh_reducer_contexts():
    from game_platform.game_ui_actions import scene_event

    code = PLACING + """
    function planUiEvents(move,frame,local) {
      if(!move.flipped) return null;
      if(frame.type!=='state_changed' || local.rotation!==0) throw Error('wrong input');
      gameUI.reduce=()=>({scene:{},make_move:'forged'});
      local.rotation=90;
      return [{type:'rotate',id:'tile',delta:-90},{type:'flip',id:'tile'},
              {type:'drop',id:'tile',piece_id:'tile',target_id:move.place}];
    }"""
    logic = DeclarativeLogic(spec(code))
    frame = logic.reduce(state_changed())
    move = {"place": "place", "rotation": 270, "flipped": True}
    path = scene_event(logic, state_changed(), frame, move, budget=1, return_path=True)
    assert [event["type"] for event in path] == ["rotate", "flip", "drop"]
    assert scene_event(logic, state_changed(), frame, move, budget=1)["make_move"] == move
    assert frame["local_state"]["rotation"] == 0
    simple = {"place": "place", "rotation": 0, "flipped": False}
    assert scene_event(logic, state_changed(), frame, simple)["make_move"] == simple


@pytest.mark.parametrize("path,problem", [
    ("[{type:'tap',id:'missing'}]", "not offered by the current scene at step 1"),
    ("[{type:'drop',id:'tile',piece_id:'tile',target_id:'place'}]", "must end by emitting"),
    ("[{type:'flip',id:'tile'}]", "must end by emitting"),
    ("[{type:'flip',id:'tile'},{type:'drop',id:'tile',piece_id:'tile',target_id:'place'},"
     "{type:'flip',id:'tile'}]", "Step 2 of 3"),
    ("{make_move:move}", "1–16"),
    ("Array(17).fill({type:'flip',id:'tile'})", "1–16"),
    ("[{type:'tap',id:'x'.repeat(8193)}]", "8192"),
])
def test_planning_hints_cannot_forge_an_action_or_a_move(path, problem):
    from game_platform.game_ui_actions import scene_event

    logic = DeclarativeLogic(spec(PLACING + "\nfunction planUiEvents(move){return " + path + ";}"))
    with pytest.raises(ValueError, match=problem):
        scene_event(logic, state_changed(), logic.reduce(state_changed()),
                    {"place": "place", "rotation": 0, "flipped": True})
