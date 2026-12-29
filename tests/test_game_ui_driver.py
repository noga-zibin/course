"""Reviewed release tooling exercises the local authoring protocol only."""

import io
import json
import stat
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

from game_platform.agent_import import GameImport
from game_platform.game_contract import ContractLogic
from game_platform.game_traces import replay_match
from game_platform.game_ui_actions import replay_actions
from game_platform.game_ui_actions import scene_event
from game_platform.tests.game_cases import game_cases
from game_platform.tools.declarative_demo import DEMO_KINDS
from game_platform.tools import game_ui_driver as release


PACKAGES = Path(__file__).resolve().parents[1] / "games" / "declarative"


@pytest.mark.parametrize("kind", game_cases(DEMO_KINDS))
def test_every_packaged_ui_trace_agrees_with_authoring_replay(kind):
    body = GameImport.model_validate(json.loads((PACKAGES / f"{kind}.json").read_text()))
    index = DEMO_KINDS.index(kind) % 5
    mode, human_seat = [("pass_and_play", None), ("multiplayer", None),
                        ("against_computers", 0), ("against_computers", 1),
                        ("multiplayer", None)][index]
    trace, observations = release.play_trace(body, seed=903 + index, mode=mode, human_seat=human_seat,
                                             find_event=scene_event)
    assert trace["moves"] and len(observations) == len(trace["moves"])
    assert len(trace["states"]) == len(trace["moves"]) + 1
    initial = ContractLogic(body.server_code, body.unit_tests).call(
        "newMatch", ctx={"players": trace["players"], "pot": 0, "move_count": 0}, seed=trace["match_seed"])
    assert initial["state"] == trace["states"][0]
    verified, failure = replay_match(body, **trace, strict_single_turn=mode != "multiplayer")
    assert verified, failure
    if human_seat is not None:
        assert trace["players"][human_seat]["kind"] == "human"
        assert any(row["player_index"] == human_seat for row in observations)


def test_private_state_is_atomic_and_mode_0600(tmp_path, monkeypatch):
    path = tmp_path / "private-state.json"
    release.save_private(path, {"secret": "first"})
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    def interrupted(data, stream, **kwargs):
        stream.write('{"partially_written":')
        raise OSError("interrupted write")

    monkeypatch.setattr(release.json, "dump", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        release.save_private(path, {"secret": "replacement"})
    assert json.loads(path.read_text()) == {"secret": "first"}
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("method,path", [(None, "/games/declarative"), ("PATCH", "/games/published-game")])
def test_publication_retries_a_concurrent_catalog_update(monkeypatch, method, path):
    requests = []

    def opening(request, **kwargs):
        requests.append((request.get_method(), request.data))
        if len(requests) == 1:
            raise urllib.error.HTTPError(request.full_url, 409, "concurrent update", {}, io.BytesIO(b'{}'))
        return io.BytesIO(b'{"id":"same-publication"}')

    monkeypatch.setattr(release.urllib.request.OpenerDirector, "open", lambda self, req, **kw: opening(req, **kw))
    monkeypatch.setattr(release.time, "sleep", lambda _: None)
    result = release.request("https://example.test", path,
                             {"name": "Test"},
                             method=method)
    assert result == {"id": "same-publication"}
    assert len(requests) == 2 and requests[0] == requests[1]
    assert requests[0][0] == (method or "POST")


@pytest.mark.parametrize("busy", [True, False])
def test_authoring_write_retries_only_a_marked_cpu_busy_response(monkeypatch, busy):
    requests = []
    delays = []

    def opening(request, **kwargs):
        requests.append((request.get_method(), request.data))
        if len(requests) == 1:
            headers = Message()
            headers["Retry-After"] = "7"
            if busy:
                headers["X-BuildPlay-Busy"] = "1"
            raise urllib.error.HTTPError(request.full_url, 503, "Service unavailable", headers, io.BytesIO(b'{}'))
        return io.BytesIO(b'{"passed":true}')

    monkeypatch.setattr(release.urllib.request.OpenerDirector, "open", lambda self, req, **kw: opening(req, **kw))
    monkeypatch.setattr(release.time, "sleep", delays.append)
    payload = {"submission_id": "reviewed-candidate"}
    expected = ("POST", json.dumps(payload).encode())
    if busy:
        assert release.request("http://127.0.0.1:8003", "/game-test/server-check", payload) == {"passed": True}
        assert requests == [expected, expected]
        assert delays == [7]
    else:
        with pytest.raises(RuntimeError, match="HTTP 503"):
            release.request("http://127.0.0.1:8003", "/game-test/server-check", payload)
        assert requests == [expected]
        assert delays == []


def test_online_tap_plan_counts_duplicate_accessible_names_in_paint_order(api):
    from game_platform.audit.online_taps import plan
    from game_platform.tests.helpers import ECHO_SERVER_CODE
    from game_platform.tests.test_declarative_ui import spec

    host, guest = api.new_user("Host"), api.new_user("Guest")
    ui = spec("""
        const gameUI = {reduce(input) {
          const scene = {pieces: [
            {id:'top', type:'token', board:'board', position:{cell:'1'}, z:2,
             actions:['tap'], aria_label:'Pick one'},
            {id:'implicit', type:'token', board:'board', position:{cell:'2'}, aria_label:'Pick one'},
            {id:'child', parent:'bottom', type:'token', board:'board', position:{x:5,y:5},
             actions:[], aria_label:'Pick one'},
            {id:'passive', type:'token', board:'board', position:{cell:'3'}, actions:[], aria_label:'Pick one'},
            {id:'bottom', type:'token', board:'board', position:{cell:'0'}, z:1,
             actions:['tap'], aria_label:'Pick  one'}
          ]};
          return input.type === 'ui_event' ? {scene, make_move:{pick:input.event.id}} : {scene};
        }};
    """)
    code = ECHO_SERVER_CODE.replace("return { state: state, turn_indices: [0] };", "return {pick:'top'};")
    game = api.create_game({"name": "Tap fixture", "allowed_player_counts": [2], "code": "<div></div>",
                            "server_code": code, "declarative_ui": ui}, host)
    match = api.new_match(owner=host, game_id=game["id"], joiners=[guest])
    turn = plan(api.platform, match)
    assert turn["move"] == {"pick": "top"}
    # The implicit tap, the child inheriting bottom's tap and bottom itself
    # precede top. The explicitly passive piece has no Select button.
    assert turn["taps"] == [{"label": "Pick one", "index": 3}]


def test_explicit_scene_path_checks_each_input_and_plays_the_expected_move():
    class UI:
        def reduce(self, event, local):
            if event["event"]["type"] == "change":
                return {"scene": {"controls": [{"id": "confirm"}]}, "local_state": event["event"]["value"]}
            return {"scene": {}, "make_move": {"text": local}}

    frame = {"scene": {"controls": [{"id": "input", "kind": "text"}]}}
    actions = [{"id": "input", "type": "change", "value": "one"}, {"id": "confirm", "type": "tap"}]
    move = {"text": "one"}
    assert replay_actions(UI(), {}, frame, move, actions)["make_move"] == move
    with pytest.raises(ValueError, match="event is not offered"):
        replay_actions(UI(), {}, frame, move, list(reversed(actions)))
    with pytest.raises(ValueError, match="end by emitting"):
        replay_actions(UI(), {}, frame, {"text": "two"}, actions)
