"""Reviewed release tooling exercises the public authoring protocol only."""

import io
import json
from pathlib import Path
import stat
import urllib.error

import pytest

from game_platform.agent_import import GameImport
from game_platform.game_contract import ContractLogic
from game_platform.game_traces import replay_match
from game_platform.game_ui_actions import replay_actions
from game_platform.tests.fixture_game_actions import scene_event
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


@pytest.mark.parametrize("in_query", [False, True])
def test_publication_http_errors_redact_private_secrets(monkeypatch, in_query):
    secret = "private-release-secret-0123456789"
    path = "/game-test/status?secret=" + secret if in_query else "/games/declarative"
    body = None if in_query else {"game_addition_request_id_and_secret": secret}

    def failure(request, **kwargs):
        raise urllib.error.HTTPError(request.full_url, 422, "rejected", {}, io.BytesIO(secret.encode()))

    monkeypatch.setattr(release.urllib.request, "urlopen", failure)
    with pytest.raises(RuntimeError) as error:
        release.request("https://example.test", path, body)
    assert secret not in str(error.value)
    assert "private secret" in str(error.value)


@pytest.mark.parametrize("prefix", ["This secret already belongs to a game", "game already exists"])
def test_creation_conflict_retains_resource_id_for_interrupted_publication(monkeypatch, prefix):
    attempts = []
    monkeypatch.setattr(release.time, "sleep", lambda delay: None)

    def already_created(request, **kwargs):
        attempts.append(request)
        detail = {"detail": prefix + "; use PATCH /games/published-game"}
        raise urllib.error.HTTPError(request.full_url, 409, "conflict", {},
                                     io.BytesIO(json.dumps(detail).encode()))

    monkeypatch.setattr(release.urllib.request, "urlopen", already_created)
    with pytest.raises(RuntimeError) as caught:
        release.request("https://example.test", "/games/declarative",
            {"game_addition_request_id_and_secret": "private-release-secret-0123456789"})
    assert getattr(caught.value, "existing_game_id", None) == "published-game"
    assert len(attempts) == 1


@pytest.mark.parametrize("method,path", [(None, "/games/declarative"), ("PATCH", "/games/published-game")])
def test_publication_retries_a_concurrent_catalog_update(monkeypatch, method, path):
    requests = []

    def opening(request, **kwargs):
        requests.append((request.get_method(), request.data))
        if len(requests) == 1:
            raise urllib.error.HTTPError(request.full_url, 409, "concurrent update", {}, io.BytesIO(b'{}'))
        return io.BytesIO(b'{"id":"same-publication"}')

    monkeypatch.setattr(release.urllib.request, "urlopen", opening)
    monkeypatch.setattr(release.time, "sleep", lambda _: None)
    result = release.request("https://example.test", path,
                             {"game_addition_request_id_and_secret": "private-release-secret"},
                             method=method)
    assert result == {"id": "same-publication"}
    assert len(requests) == 2 and requests[0] == requests[1]
    assert requests[0][0] == (method or "POST")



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
