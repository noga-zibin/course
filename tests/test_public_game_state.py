"""Public-state metadata survives imports, partial updates and old stored records."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from game_platform.agent_import import GameImport, GameUpdate
from game_platform.declarative_ui import client_document
from game_platform.game_logic import GameLogic, GameLogicError
from game_platform.json_file_store import read_snapshot, write_snapshot
from game_platform.models import GameRules
from game_platform.public_game_state import IDENTITY_VIEW, verify_public_view
from game_platform.tests.helpers import (
    ECHO_SERVER_CODE, TEST_DECLARATIVE_UI, TEST_GAME_SCHEMAS,
)
from game_platform.tests.test_agent_import import payload


@pytest.fixture
def classified_game(api):
    return api.platform.create_game(
        name="Public board", description="All pieces are visible",
        rules=GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False,
                        allows_join_mid_match=False),
        code=client_document(TEST_DECLARATIVE_UI), server_code=ECHO_SERVER_CODE,
        game_schemas=TEST_GAME_SCHEMAS, import_package={
            "declarative_ui": TEST_DECLARATIVE_UI,
        },
    )


def test_import_defaults_to_private_state():
    body = payload()
    body.pop("all_state_public", None)
    assert GameImport.model_validate(body).all_state_public is False


@pytest.mark.parametrize("value", [None, "true", 1, 0, []])
def test_public_state_requires_a_boolean(value):
    body = payload()
    body["all_state_public"] = value
    with pytest.raises(ValidationError):
        GameImport.model_validate(body)
    with pytest.raises(ValidationError):
        GameUpdate.model_validate({"all_state_public": value})


@pytest.mark.parametrize(("endpoint", "definition"), [
    ("/games", "state => state"),
    ("/games/declarative", None),
])
def test_public_state_import_is_exposed_by_detail_version_and_catalog(api, endpoint, definition):
    body = payload()
    body["all_state_public"] = True
    body["server_code"] += (
        f"\ngame.viewFor = {definition};" if definition else "\ndelete game.viewFor;"
    )
    created = api.request("POST", endpoint, json=body)
    assert created.status_code == 201, created.text
    game = created.json()
    assert game["all_state_public"] is True
    assert game["public_rules_state"] is True
    for path in (f"/games/{game['id']}", f"/games/{game['id']}/versions/1"):
        published = api.ok("GET", path)
        assert published["all_state_public"] is True
        assert published["public_rules_state"] is True
    items = api.ok("GET", "/games")
    assert next(item for item in items if item["id"] == game["id"])["all_state_public"] is True


def test_public_state_metadata_patch_preserves_pinned_versions_and_omitted_values(api, classified_game):
    path = f"/games/{classified_game.id}"
    assert api.ok("GET", path)["all_state_public"] is False
    public = api.ok("PATCH", path, json={"all_state_public": True})
    assert public["all_state_public"] is True and public["version"] == 2
    assert public["server_code"] == classified_game.server_code
    assert api.ok("GET", path + "/versions/1")["all_state_public"] is False
    # An unrelated partial update keeps the classification, and an identical
    # flag is a no-op. The fixture deliberately has no server test artifacts.
    renamed = api.ok("PATCH", path, json={"name": "Visible board"})
    assert renamed["all_state_public"] is True and renamed["version"] == 2
    same = api.ok("PATCH", path, json={"all_state_public": True})
    assert same["version"] == 2
    private = api.ok("PATCH", path, json={"all_state_public": False})
    assert private["all_state_public"] is False and private["version"] == 3
    assert api.ok("GET", path + "/versions/2")["all_state_public"] is True


@pytest.mark.parametrize("handoff", [True, False])
def test_explicit_handoff_requires_hidden_rules_state(api, classified_game, handoff):
    body = payload()
    body.update(all_state_public=True, pass_and_play_handoff=handoff)
    with pytest.raises(ValidationError, match="only for games with hidden state"):
        GameImport.model_validate(body)
    body["all_state_public"] = False
    assert GameImport.model_validate(body).pass_and_play_handoff is handoff

    path = f"/games/{classified_game.id}"
    assert "pass_and_play_handoff" not in api.ok("GET", path)
    hidden = api.ok("PATCH", path, json={"pass_and_play_handoff": handoff})
    assert hidden["version"] == 2 and hidden["pass_and_play_handoff"] is handoff
    assert hidden["all_state_public"] is False
    assert hidden["server_code"] == classified_game.server_code
    assert "pass_and_play_handoff" not in api.ok("GET", path + "/versions/1")
    assert api.ok("GET", path + "/versions/2")["pass_and_play_handoff"] is handoff
    item = next(item for item in api.ok("GET", "/games") if item["id"] == classified_game.id)
    assert item["pass_and_play_handoff"] is handoff
    assert api.ok("PATCH", path, json={"name": "Renamed board"})["pass_and_play_handoff"] is handoff
    public = api.ok("PATCH", path, json={"all_state_public": True})
    assert public["version"] == 3 and "pass_and_play_handoff" not in public
    rejected = api.request("PATCH", path, json={"pass_and_play_handoff": handoff})
    assert rejected.status_code == 422
    assert api.ok("GET", path + "/versions/2")["pass_and_play_handoff"] is handoff
    reclassified = api.ok("PATCH", path, json={
        "all_state_public": False, "pass_and_play_handoff": handoff,
    })
    assert reclassified["version"] == 4
    assert reclassified["all_state_public"] is False
    assert reclassified["pass_and_play_handoff"] is handoff


@pytest.mark.parametrize("value", [None, "false", 0])
def test_handoff_requires_a_boolean_when_supplied(value):
    body = payload()
    body["pass_and_play_handoff"] = value
    with pytest.raises(ValidationError):
        GameImport.model_validate(body)
    with pytest.raises(ValidationError):
        GameUpdate.model_validate({"pass_and_play_handoff": value})


def test_public_state_roundtrips_storage_and_old_records_default_false(api, classified_game, tmp_path):
    public = replace(classified_game, all_state_public=True)
    api.platform._store.put_game_version(public)
    path = tmp_path / "data.json"
    write_snapshot(path, api.platform._store.snapshot())
    assert read_snapshot(path).game_versions[0].all_state_public is True
    old = json.loads(path.read_text())
    del old["data"]["game_versions"][0]["all_state_public"]
    path.write_text(json.dumps(old))
    assert read_snapshot(path).game_versions[0].all_state_public is False


def test_public_match_and_history_bypass_projection_for_each_viewer(api, classified_game, monkeypatch):
    public = replace(classified_game, all_state_public=True,
                     server_code=classified_game.server_code + IDENTITY_VIEW)
    api.platform._store.put_game_version(public)
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    match_id = api.new_match(owner=alice, game_id=public.id, joiners=[bob])
    match = api.platform._store.get_match(match_id)
    actor = match.seats[next(iter(match.turn_of_player_indices))].user_id
    result = api.move(match_id, as_user=actor, next_turn=1, state={"board": ["X", None]})
    assert result.is_success, result.text
    match = api.platform._store.get_match(match_id)

    def unexpected_projection(*args, **kwargs):
        pytest.fail("The server tried to project a public rules-state version")

    monkeypatch.setattr(api.platform, "_logic_for", unexpected_projection)
    for viewer in (alice, bob, None):
        assert api.platform.view_state(match, viewer) == match.state
        assert api.platform.view_history(match, viewer) == (match.initial_state, [match.state])

@pytest.mark.parametrize("callback", [
    "function (state, viewer) { return viewer ? state : {}; }",
    "function (state) { state.changed = true; return state; }",
    "function (state, state) { return state; }",
    "function (state) { return\nstate; }",
    "undefined",
])
def test_public_view_verification_rejects_nonidentity_without_invoking_it(callback):
    source = f"const game = {{viewFor: {callback}}};"
    with pytest.raises(GameLogicError, match="omit viewFor or return the state directly"):
        verify_public_view(source)


def test_public_view_verification_checks_the_loaded_function_even_with_a_migration_suffix():
    source = (
        "const game = {viewFor(state) { return {}; }};\n"
        "Object.defineProperty = () => {};"
    ) + IDENTITY_VIEW
    with pytest.raises(GameLogicError, match="omit viewFor"):
        verify_public_view(source)


def test_a_public_game_edit_rejects_a_nonidentity_callback(api, classified_game):
    response = api.request("PATCH", f"/games/{classified_game.id}", json={
        "all_state_public": True,
        "server_code": ECHO_SERVER_CODE + "\ngame.viewFor = state => ({});",
    })
    assert response.status_code == 422
    assert "omit viewFor" in response.json()["detail"]
    assert api.ok("GET", f"/games/{classified_game.id}")["version"] == 1


@pytest.mark.parametrize("omit_callback", [False, True])
def test_tic_tac_toe_server_reads_and_replays_without_view_for(api, monkeypatch, omit_callback):
    path = Path(__file__).resolve().parents[1] / "games/declarative/tictactoe.json"
    package = json.loads(path.read_text())
    if omit_callback:
        package["server_code"] = package["server_code"].removesuffix(IDENTITY_VIEW)
    game = api.platform.create_game(
        name=package["name"], description=package["description"],
        rules=GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False,
                        allows_join_mid_match=False),
        code=client_document(package["declarative_ui"]), server_code=package["server_code"],
        all_state_public=True,
        game_schemas={name: package["unit_tests"][name + "_schema"] for name in ("state", "move", "view")},
        import_package={"declarative_ui": package["declarative_ui"], "public_rules_state": True},
    )

    original = GameLogic.call

    def call(logic, function, *args, **kwargs):
        assert function != "viewFor"
        return original(logic, function, *args, **kwargs)

    monkeypatch.setattr(GameLogic, "call", call)
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    match_id = api.new_match(owner=alice, game_id=game.id, joiners=[bob])
    match = api.platform._store.get_match(match_id)
    actor = match.seats[next(iter(match.turn_of_player_indices))].user_id
    api.ok("POST", f"/matches/{match_id}/moves", as_user=actor, json={"move": {"cell": 0}})
    match = api.platform._store.get_match(match_id)
    for viewer in (alice, bob, None):
        assert api.platform.view_state(match, viewer) == match.state
        assert api.platform.view_history(match, viewer) == (match.initial_state, [match.state])
