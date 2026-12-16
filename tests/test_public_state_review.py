"""Reviewed catalog flags cover every fixture and publish only guarded metadata."""
import hashlib
import json
from pathlib import Path

import pytest

from game_platform.tools import publish_public_state_flags as publisher
from game_platform.agent_import import GameImport
from game_platform.game_logic import GameLogic
from game_platform.public_game_state import uses_public_rules_state

ROOT = Path(__file__).resolve().parents[1]
def test_starter_uses_public_rules_state():
    source = json.loads((ROOT / "games/declarative/tictactoe.json").read_text())
    assert uses_public_rules_state(source["all_state_public"], source["server_code"])
    contract = source["unit_tests"]
    assert contract["view_schema"] == contract["state_schema"]
    for case in contract["cases"]:
        assert case["view_of_mover"] == case["view_of_other"] == case["state"]
    bundled = json.loads((ROOT / "frontends/portal/src/core/bundled-tictactoe.json").read_text())
    assert bundled["all_state_public"] is True


def row_and_current(public=True):
    digest = hashlib.sha256(b"reviewed rules").hexdigest()
    row = {"id": "existing", "version": 7, "name": "Existing game",
           "server_code_sha256": digest, "all_state_public": public,
           "reason": "Shared board."}
    game = {"id": "existing", "version": 7, "renderer_type": "declarative",
            "server_code": "reviewed rules", "all_state_public": False}
    return row, game


def test_private_manifest_preserves_both_visibility_classes(tmp_path):
    rows = [row_and_current()[0], dict(row_and_current(False)[0], id="other")]
    path = tmp_path / "review.json"
    path.write_text(json.dumps({"games": rows}))
    assert publisher.reviewed_games(path) == rows


def test_publisher_only_patches_the_boolean_and_secret_then_accepts_reruns(monkeypatch):
    row, game = row_and_current()
    writes = []

    def request(base, path, body=None):
        assert path == "/games/existing"
        if body is not None:
            writes.append(body)
            game.update(all_state_public=body["all_state_public"], version=8)
        return dict(game)

    monkeypatch.setattr(publisher, "request", request)
    result = publisher.publish("https://example.test", [row], secret="private")
    assert writes == [{"all_state_public": True,
                       "game_addition_request_id_and_secret": "private"}]
    assert result[0]["action"] == "updated"
    assert publisher.publish("https://example.test", [row], secret="private")[0]["action"] == "already_current"
    assert len(writes) == 1


@pytest.mark.parametrize("changed", [{"version": 8}, {"server_code": "edited rules"},
                                     {"renderer_type": "html"}])
def test_whole_plan_is_guarded_before_any_writes(monkeypatch, changed):
    row, current = row_and_current()
    other = {**row, "id": "changed"}
    writes = []

    def request(base, path, body=None):
        if body is not None:
            writes.append(body)
        return {**current, **({"id": "changed", **changed} if path.endswith("changed") else {})}

    monkeypatch.setattr(publisher, "request", request)
    with pytest.raises(ValueError, match="changed since review"):
        publisher.publish("https://example.test", [row, other], secret="private")
    assert writes == []


def test_publisher_refuses_applying_against_an_undeployed_api(monkeypatch):
    row, current = row_and_current()
    current.pop("all_state_public")
    monkeypatch.setattr(publisher, "request", lambda *args: current)
    with pytest.raises(ValueError, match="Deploy"):
        publisher.publish("https://example.test", [row], secret="private")
