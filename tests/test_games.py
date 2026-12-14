from typing import Any
from dataclasses import replace

from game_platform.tests.helpers import Api, ECHO_SERVER_CODE, TEST_GAME_SCHEMAS, TEST_DECLARATIVE_UI, TEST_GAME_SECRET, error, validation_errors

POKER: dict[str, Any] = {
    "name": "Poker",
    "description": "Texas hold'em",
    "allowed_player_counts": [6, 2, 3],
    "allows_leave_mid_match": True,
    "allows_join_mid_match": False,
    "code": "<div id='table'></div>",
}


def test_create_and_get_a_game(api: Api) -> None:
    alice = api.new_user("alice")
    game = api.create_game(POKER, alice)
    # Player counts are stored sorted.
    assert game == {
        "id": game["id"],
        "version": 1,
        "name": "Poker",
        "alternative_names": [],
        "description": "Texas hold'em",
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
        {"name": "Chess", "allowed_player_counts": [2], "code": ""}, alice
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
    for owner, name in [(alice, "Poker"), (bob, "Chess"), (alice, "Go")]:
        api.create_game({**POKER, "name": name}, owner)

    def names(params: dict[str, str]) -> list[str]:
        return [game["name"] for game in api.ok("GET", "/games", params=params)]

    assert names({}) == ["Poker", "Chess", "Go"]
    assert names({"owner_user_id": alice}) == ["Poker", "Chess", "Go"]
    assert names({"owner_user_id": bob}) == ["Poker", "Chess", "Go"]


def test_unknown_game_is_not_found(api: Api) -> None:
    alice = api.new_user("alice")
    assert error(api.request("GET", "/games/nope")) == (404, "game not found")
    assert error(
        api.request("PATCH", "/games/nope", as_user=alice,
                    json={"name": "x", "game_addition_request_id_and_secret": TEST_GAME_SECRET})
    ) == (404, "game not found")
    assert error(api.client.delete("/games/nope", auth=("admin", api.client.app.state.master_password))) == (
        404,
        "game not found",
    )


def test_metadata_update_keeps_the_version_changing_only_the_given_fields(
    api: Api,
) -> None:
    alice = api.new_user("alice")
    before = api.create_game(POKER, alice)
    after = api.ok(
        "PATCH",
        f"/games/{before['id']}",
        as_user=alice,
        json={"name": "Poker 2", "description": "Updated rules description",
              "game_addition_request_id_and_secret": TEST_GAME_SECRET},
    )
    changed = {
        key: (before[key], after[key]) for key in before if before[key] != after[key]
    }
    assert changed == {
        "name": ("Poker", "Poker 2"),
        "description": ("Texas hold'em", "Updated rules description"),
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
    before = api.create_game(POKER, alice)
    after = api.ok(
        "PATCH", f"/games/{before['id']}", as_user=alice,
        json={"name": "Poker", "game_addition_request_id_and_secret": TEST_GAME_SECRET}
    )
    assert after == before


def test_update_validates_its_input(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice)
    response = api.request(
        "PATCH",
        f"/games/{game_id}",
        as_user=alice,
        json={"allowed_player_counts": [0], "game_addition_request_id_and_secret": TEST_GAME_SECRET},
    )
    assert validation_errors(response) == [
        "allowed_player_counts.0: Input should be greater than or equal to 1"
    ]
    response = api.request(
        "PATCH", f"/games/{game_id}", as_user=alice,
        json={"name": None, "game_addition_request_id_and_secret": TEST_GAME_SECRET}
    )
    assert response.status_code == 422
    assert "name" in response.text


def test_other_users_cannot_update_or_delete_without_a_game_secret(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    patch = api.request("PATCH", f"/games/{game_id}", as_user=bob,
                        json={"name": "x", "game_addition_request_id_and_secret": "incorrect-secret-0123456789"})
    delete = api.request("DELETE", f"/games/{game_id}", as_user=bob)
    assert error(patch) == (403, "a game secret or master password is required")
    assert error(delete) == (401, "a game secret or master password is required")
    assert api.ok("GET", f"/games/{game_id}")["name"] == "Poker"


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
                        json={"name": "x", "game_addition_request_id_and_secret": TEST_GAME_SECRET})
    delete = api.request("DELETE", f"/games/{game_id}", as_user=alice)
    new_match = api.request(
        "POST", "/matches", as_user=alice, json={"game_id": game_id}
    )
    assert error(patch) == (404, "game not found")
    assert error(delete) == (409, "the game has been deleted")
    assert error(new_match) == (409, "the game has been deleted")


def test_matches_follow_the_game_version_they_were_created_with(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice, allowed_player_counts=[2, 3])
    old_match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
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

    # Two players is only allowed by version 1.
    assert {"old": start(old_match_id), "new": start(new_match_id)} == {
        "old": (1, 200),
        "new": (2, 409),
    }


def test_matches_keep_working_after_their_game_is_deleted(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    api.ok("DELETE", f"/games/{game_id}", as_user=alice)
    assert api.move(match_id, as_user=alice, next_turn=None).status_code == 201
    # Clients can still load the code of the match's game version.
    assert api.ok("GET", f"/games/{game_id}/versions/1")["code"] == "<div>poker</div>"


def test_games_can_be_searched_by_name_and_description(api: Api) -> None:
    alice = api.new_user("alice")
    for name, description in [
        ("Poker", "Texas hold'em"),
        ("Chess", "Classic strategy"),
        ("Speed Chess", "Five-minute strategy"),
    ]:
        api.create_game({**POKER, "name": name, "description": description}, alice)

    def search(q: str) -> list[str]:
        return [g["name"] for g in api.ok("GET", "/games", params={"q": q})]

    assert search("chess") == ["Chess", "Speed Chess"]
    assert search("STRATEGY five") == ["Speed Chess"]
    assert search("hold'em") == ["Poker"]
    assert search("go") == []
    assert search("") == ["Poker", "Chess", "Speed Chess"]


def test_the_game_list_never_includes_the_code(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice)
    (summary,) = api.ok("GET", "/games")
    (with_param,) = api.ok("GET", "/games", params={"include_code": "true"})
    full = api.ok("GET", f"/games/{game_id}")
    assert summary == with_param
    assert full["code"] == "<div>poker</div>"
    assert summary == {
        key: value
        for key, value in full.items()
        if key not in ("code", "client_code", "server_code", "game_logic_rules", "game_ui_rules", "tutorial_html", "tutorial_text", "declarative_ui", "translations", "match_display")
    }
    assert summary["id"] == game_id
