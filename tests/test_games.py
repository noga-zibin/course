from typing import Any
from dataclasses import replace

from game_platform.tests.helpers import Api, ECHO_SERVER_CODE, TEST_GAME_SCHEMAS, TEST_DECLARATIVE_UI, error, validation_errors

AMBER: dict[str, Any] = {
    "name": "Amber",
    "description": "Player's choice",
    "allowed_player_counts": [6, 2, 3],
    "allows_leave_mid_match": True,
    "allows_join_mid_match": False,
    "code": "<div id='table'></div>",
}


def test_create_and_get_a_game(api: Api) -> None:
    alice = api.new_user("alice")
    game = api.create_game(AMBER, alice)
    # Player counts are stored sorted.
    assert game == {
        "id": game["id"],
        "game_code": "amber",
        "version": 1,
        "name": "Amber",
        "alternative_names": [],
        "description": "Player's choice",
        "allowed_player_counts": [2, 3, 6],
        "allows_leave_mid_match": True,
        "allows_join_mid_match": False,
        "all_state_public": False,
        "code": "<div id='table'></div>",
        "client_code": "<div id='table'></div>",
        "server_code": ECHO_SERVER_CODE,
        "match_display": None,
        "game_schemas": TEST_GAME_SCHEMAS,
        "game_logic_rules": "",
        "game_ui_rules": "",
        "tutorial_html": "",
        "tutorial_text": "",
        "translations": {},
        "created_at": "2026-01-01T00:02:00Z",
        "updated_at": "2026-01-01T00:02:00Z",
        "deleted": False,
        "published": True,
        "supports_local_practice": True,
        "cover_url": "",
        "renderer_type": "declarative",
        "declarative_ui": TEST_DECLARATIVE_UI,
    }
    assert api.ok("GET", f"/games/{game['id']}") == game


def test_optional_game_fields_have_defaults(api: Api) -> None:
    alice = api.new_user("alice")
    game = api.create_game(
        {"name": "Quartz", "allowed_player_counts": [2], "code": ""}, alice
    )
    assert {
        key: game[key]
        for key in ("description", "allows_leave_mid_match", "allows_join_mid_match", "all_state_public")
    } == {
        "description": "",
        "allows_leave_mid_match": False,
        "allows_join_mid_match": False,
        "all_state_public": False,
    }


def test_game_catalog_has_no_user_owner_filter(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    for owner, name in [(alice, "Amber"), (bob, "Quartz"), (alice, "Pearl")]:
        api.create_game({**AMBER, "name": name}, owner)

    def names(params: dict[str, str]) -> list[str]:
        return [game["name"] for game in api.ok("GET", "/games", params=params)]

    assert names({}) == ["Amber", "Quartz", "Pearl"]
    assert names({"owner_user_id": alice}) == ["Amber", "Quartz", "Pearl"]
    assert names({"owner_user_id": bob}) == ["Amber", "Quartz", "Pearl"]


def test_unknown_game_is_not_found(api: Api) -> None:
    alice = api.new_user("alice")
    assert error(api.request("GET", "/games/nope")) == (404, "game not found")
    assert error(
        api.request("PATCH", "/games/nope", as_user=alice,
                    json={"name": "x"})
    ) == (404, "game not found")
    assert error(api.local.delete("/games/nope")) == (
        404,
        "game not found",
    )


def test_metadata_update_keeps_the_version_changing_only_the_given_fields(
    api: Api,
) -> None:
    alice = api.new_user("alice")
    before = api.create_game(AMBER, alice)
    after = api.ok(
        "PATCH",
        f"/games/{before['id']}",
        as_user=alice,
        json={"name": "Amber 2", "description": "Updated rules description"},
    )
    changed = {
        key: (before[key], after[key]) for key in before if before[key] != after[key]
    }
    assert changed == {
        "name": ("Amber", "Amber 2"),
        "description": ("Player's choice", "Updated rules description"),
        "updated_at": ("2026-01-01T00:02:00Z", "2026-01-01T00:03:00Z"),
    }
    # Metadata updates the current version without creating a gameplay version.
    game_id = before["id"]
    assert api.ok("GET", f"/games/{game_id}") == after
    assert after["version"] == before["version"] == 1
    assert api.ok("GET", f"/games/{game_id}/versions/1") == after
    assert error(api.request("GET", f"/games/{game_id}/versions/2")) == (
        404,
        "game version not found",
    )


def test_an_update_that_changes_nothing_keeps_the_version(api: Api) -> None:
    alice = api.new_user("alice")
    before = api.create_game(AMBER, alice)
    after = api.ok(
        "PATCH", f"/games/{before['id']}", as_user=alice,
        json={"name": "Amber"}
    )
    assert after == before


def test_update_validates_its_input(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice)
    response = api.request(
        "PATCH",
        f"/games/{game_id}",
        as_user=alice,
        json={"allowed_player_counts": [0]},
    )
    assert validation_errors(response) == [
        "allowed_player_counts.0: Input should be greater than or equal to 1"
    ]
    response = api.request(
        "PATCH", f"/games/{game_id}", as_user=alice,
        json={"name": None}
    )
    assert response.status_code == 422
    assert "name" in response.text


def test_other_users_cannot_update_or_delete_without_admin_access(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    patch = api.client.patch(f"/games/{game_id}", json={"name": "x"},
                             headers={"X-User-Id": bob, "X-User-Password": api.passwords_by_user_id[bob]})
    delete = api.request("DELETE", f"/games/{game_id}", as_user=bob)
    assert error(patch) == (401, "Direct loopback access is required.")
    assert error(delete) == (401, "Direct loopback access is required.")
    assert api.ok("GET", f"/games/{game_id}")["name"] == "Amber"


def test_a_deleted_game_is_unlisted_but_kept(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice)
    response = api.request("DELETE", f"/games/{game_id}", as_user=alice)
    assert (response.status_code, response.content) == (204, b"")

    assert api.ok("GET", "/games") == []
    assert api.ok("GET", "/games", params={"owner_user_id": alice}) == []
    assert api.ok("GET", f"/games/{game_id}")["deleted"] is True
    assert api.ok("GET", f"/games/{game_id}/versions/1")["deleted"] is True

    # It can no longer be changed or used for new matches.
    patch = api.request("PATCH", f"/games/{game_id}", as_user=alice,
                        json={"name": "x"})
    delete = api.request("DELETE", f"/games/{game_id}", as_user=alice)
    new_match = api.request(
        "POST", "/matches", as_user=alice, json={"game_id": game_id}
    )
    assert error(patch) == (404, "game not found")
    assert error(delete) == (409, "the game has been deleted")
    assert error(new_match) == (409, "the game has been deleted")


def test_only_started_matches_keep_the_earlier_game_version(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice, allowed_player_counts=[2, 3])
    started_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    waiting_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    original = api.platform._store.get_game(game_id)
    api.platform.import_agent_game(
         existing_game_id=game_id, name=original.name,
        description=original.description,
        rules=replace(original.rules, allowed_player_counts=(3,)),
        code=original.code, server_code=original.server_code,
        game_schemas=original.game_schemas, import_package=original.import_package,
    )
    new_match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])

    def start(match_id: str) -> tuple[int, int]:
        game_version = api.ok("GET", f"/matches/{match_id}")["game_version"]
        response = api.request("POST", f"/matches/{match_id}/start", as_user=alice)
        return game_version, response.status_code

    # Two players is only allowed by version 1. The started match can
    # continue while both waiting rooms must obey the current player count.
    assert start(waiting_id) == (1, 409)
    assert start(new_match_id) == (2, 409)
    moved = api.move(started_id, as_user=alice, next_turn=None)
    assert moved.status_code == 201
    assert moved.json()["game_version"] == 1


def test_matches_keep_working_after_their_game_is_deleted(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    api.ok("DELETE", f"/games/{game_id}", as_user=alice)
    assert api.move(match_id, as_user=alice, next_turn=None).status_code == 201
    # Clients can still load the code of the match's game version.
    assert api.ok("GET", f"/games/{game_id}/versions/1")["code"] == "<div>amber</div>"


def test_games_can_be_searched_by_name_and_description(api: Api) -> None:
    alice = api.new_user("alice")
    for name, description in [
        ("Amber", "Player's choice"),
        ("Quartz", "Classic strategy"),
        ("Speed Quartz", "Five-minute strategy"),
    ]:
        api.create_game({**AMBER, "name": name, "description": description}, alice)

    def search(q: str) -> list[str]:
        return [g["name"] for g in api.ok("GET", "/games", params={"q": q})]

    assert search("quartz") == ["Quartz", "Speed Quartz"]
    assert search("STRATEGY five") == ["Speed Quartz"]
    assert search("er's") == ["Amber"]
    assert search("go") == []
    assert search("") == ["Amber", "Quartz", "Speed Quartz"]


def test_the_game_list_never_includes_the_code(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice)
    (summary,) = api.ok("GET", "/games")
    (with_param,) = api.ok("GET", "/games", params={"include_code": "true"})
    full = api.ok("GET", f"/games/{game_id}")
    assert summary == with_param
    assert full["code"] == "<div>amber</div>"
    assert summary == {
        key: value
        for key, value in full.items()
        if key not in ("code", "client_code", "server_code", "game_logic_rules", "game_ui_rules", "tutorial_html", "tutorial_text", "declarative_ui", "translations", "match_display")
    }
    assert summary["id"] == game_id
