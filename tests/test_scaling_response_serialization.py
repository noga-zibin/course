"""Paginated responses keep their JSON contract on the native serialization path."""

import datetime as dt
import json
from dataclasses import replace
from unittest.mock import patch

import pytest
from fastapi.encoders import jsonable_encoder
from google.api_core.exceptions import DeadlineExceeded
from starlette.requests import Request
from starlette.responses import Response

from game_platform.scaling_service import ScalablePlatform
from game_platform.schemas import GameOut, GameSummaryOut
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api, FakeClock
from game_platform.tests.test_server_matches import COUNTER_GAME


@pytest.fixture
def paginated_api():
    store = query_store("response_serialization")
    api = Api(store=store)
    api.platform = ScalablePlatform(
        store=store, clock=FakeClock(), computer_move_delay_seconds=0,
    )
    api.client.app.state.platform = api.platform
    owner = api.new_user("owner")
    other = api.new_user("other")
    games = [api.new_game(owner=owner) for _ in range(2)]
    schemas = {
        "state": {
            "type": "object",
            "properties": {
                f"field_{index}": {
                    "description": "Unicode café, quotes \" and a newline\n",
                    "default": {"nested": [None, True, 1.25, 2**60]},
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                }
                for index in range(32)
            },
        },
        "move": True,
        "view": True,
    }
    for game_id in games:
        store.put_game_version(replace(store.get_game(game_id), game_schemas=schemas))
        api.ok("PUT", f"/v2/users/me/saved-games/{game_id}", as_user=owner)
    match_id = api.new_match(owner=owner, game_id=games[0])
    # Match responses include server_time; hold it constant for encoder parity.
    api.platform._clock = lambda: dt.datetime(2026, 1, 2, tzinfo=dt.timezone.utc)
    try:
        yield api, store, owner, other, games, match_id
    finally:
        api.platform.close_workers()
        api.client.close()
        store.close()


@pytest.mark.parametrize(
    "path",
    [
        "/v2/games",
        "/v2/builder/games",
        "/v2/users/me/saved-games",
        "/v2/matches",
    ],
)
def test_pages_keep_encoder_json_without_python_response_traversal(paginated_api, path):
    api, _, owner, _, _, _ = paginated_api
    route = next(route for route in api.client.app.routes if getattr(route, "path", None) == path)
    arguments = {"platform": api.platform, "limit": 1, "cursor": None}
    if path == "/v2/games":
        arguments["q"] = ""
    elif path != "/v2/builder/games":
        arguments["caller_id"] = owner
    if path == "/v2/matches":
        arguments.update(status=None, game_id=None)
    if path in ("/v2/games", "/v2/builder/games"):
        arguments["request"] = Request({"type": "http", "method": "GET", "path": path, "headers": []})
    result = route.endpoint(**arguments)
    expected = json.loads(result.body) if isinstance(result, Response) else jsonable_encoder(result)
    assert expected["items"]
    with patch(
        "fastapi.routing.jsonable_encoder",
        side_effect=AssertionError("page fell back to Python JSON traversal"),
    ):
        response = api.ok("GET", path, as_user=owner, params={"limit": "1"})
    assert response == expected
    assert all("code" not in item and "server_code" not in item for item in response["items"])


def test_saved_page_batches_headers_in_library_order_and_keeps_cover_and_schemas(paginated_api):
    api, store, owner, _, games, _ = paginated_api
    game = store.get_game(games[0])
    store.put_game_version(replace(game, import_package={
        **game.import_package, "images": [{"svg": "<svg/>"}], "unit_tests": [{"input": 1}],
    }))
    ref = store.ref("games", game.id)
    store.raw_put(ref, {**store.raw_get(ref), "carousel_placement": {
        "category": "miscellaneous", "popularity_score": 42, "home_category_while_new": True,
    }})
    entries = store.page("libraries", filters=[("user_id", "==", owner)], scope=owner).items
    expected = [GameSummaryOut.of(store.get_game_without_code(entry.game_id)).model_dump(mode="json")
                for entry in entries]
    store.clear_cache()
    store.client.read_paths.clear()
    get_all = store.client.get_all
    paths = [store.ref("games", entry.game_id).path for entry in entries]
    header_batches = []

    def reversed_batch(refs, transaction=None):
        refs = list(refs)
        if any(ref.path in paths for ref in refs):
            header_batches.append([ref.path for ref in refs])
        return reversed(get_all(refs, transaction=transaction))

    with patch.object(store.client, "get_all", reversed_batch):
        page = api.ok("GET", "/v2/users/me/saved-games", as_user=owner)
    assert page == {"items": expected, "next_cursor": None}
    assert header_batches == [paths]
    assert not any("/body/" in path for path in store.client.read_paths)


def test_saved_summaries_keep_cached_data_isolated_and_observe_transaction_writes(paginated_api):
    _, store, _, _, games, _ = paginated_api
    first, second = games
    summary, = store.public_game_summaries(["missing", first])
    assert summary.import_package["declarative_ui"] == {}
    summary.game_schemas["state"]["properties"].clear()
    summary.import_package["declarative_ui"]["changed"] = True
    full = store.get_game_without_code(first)
    assert full.game_schemas["state"]["properties"]
    assert "changed" not in full.import_package["declarative_ui"]
    with pytest.raises(RuntimeError, match="rollback"):
        with store.atomic():
            store.set_game_published(first, False)
            with patch.object(store, "_prefetch_refs", side_effect=AssertionError("outside transaction")):
                assert [game.id for game in store.public_game_summaries(games)] == [second]
            raise RuntimeError("rollback")
    assert [game.id for game in store.public_game_summaries(games)] == games


def test_saved_page_refreshes_visibility_in_one_batch_after_external_unpublish(paginated_api):
    _, store, _, _, games, _ = paginated_api
    other = query_store(store.namespace, store.client)
    jobs = []
    store.clear_cache()
    try:
        with patch.object(store._cache, "_clock", return_value=0) as clock, \
                patch.object(store._cache, "_submit", side_effect=jobs.append):
            assert [game.id for game in store.public_game_summaries(games)] == games
            other.set_game_published(games[0], False)
            clock.return_value = 2
            # Current headers use the short document refresh interval, even
            # when their version metadata remains in the catalog cache.
            assert [game.id for game in store.public_game_summaries(games)] == games
            refresh, = jobs
            with patch.object(store.client, "get_all", wraps=store.client.get_all) as fetch:
                refresh()
                fetch.assert_called_once()
            assert [game.id for game in store.public_game_summaries(games)] == games[1:]
    finally:
        other.close()


def test_catalog_alias_preserves_public_visibility_and_shared_cursors(paginated_api):
    api, store, owner, other, games, _ = paginated_api
    assert api.ok("GET", "/v2/builder/games")["items"]
    first = api.ok("GET", "/v2/builder/games", as_user=owner, params={"limit": "1"})
    assert first["next_cursor"]
    second = api.ok(
        "GET", "/v2/builder/games", as_user=owner,
        params={"limit": "1", "cursor": first["next_cursor"]},
    )
    assert {item["id"] for item in first["items"] + second["items"]} == set(games)
    assert second["next_cursor"] is None
    assert api.ok(
        "GET", "/v2/builder/games", as_user=other,
        params={"cursor": first["next_cursor"]},
    )["items"] == second["items"]
    assert api.ok(
        "GET", "/v2/games", params={"cursor": first["next_cursor"]},
    )["items"] == second["items"]

    # Warm public and library reads must still reflect a committed unpublish.
    api.ok("GET", "/v2/games")
    api.ok("PUT", f"/v2/users/me/saved-games/{games[0]}", as_user=other)
    api.ok("GET", "/v2/users/me/saved-games", as_user=other)
    store.put_game_version(replace(store.get_game(games[0]), published=False))
    assert [item["id"] for item in api.ok("GET", "/v2/games")["items"]] == [games[1]]
    assert api.ok("GET", "/v2/users/me/saved-games", as_user=other)["items"] == []
    assert [item["id"] for item in api.ok("GET", "/v2/builder/games", as_user=owner)["items"]] == [games[1]]


@pytest.mark.parametrize("recovers", [True, False])
def test_public_catalog_retries_firestore_deadline_once(paginated_api, recovers):
    api, store, _, _, games, _ = paginated_api
    deadline = DeadlineExceeded("catalog query timed out")
    result = store.page("games", filters=[("deleted", "==", False), ("published", "==", True)],
                        limit=50, cursor=None, scope="public") if recovers else deadline
    with patch.object(store, "page", side_effect=[deadline, result]) as page:
        response = api.request("GET", "/v2/games")
    assert page.call_count == 2
    if recovers:
        assert response.status_code == 200
        assert {item["id"] for item in response.json()["items"]} == set(games)
    else:
        assert response.status_code == 503
        assert response.headers["Retry-After"] == "1"


def test_catalog_indexes_alternative_name_prefixes(paginated_api):
    api, store, _, _, games, _ = paginated_api
    game = store.get_game(games[0])
    store.add_game_version(replace(game, version=game.version + 1,
                                   alternative_names=("Cristal", "Éclat", "Former Counter Deluxe"),
                                   description="A round of Former Counter.",
                                   hidden_alternative_names=("Former Counter",)))

    for query in ("CRIS", "e\u0301cl", "form"):
        results = api.ok("GET", "/v2/games", params={"q": query})["items"]
        assert [result["id"] for result in results] == [game.id]
        assert results[0]["alternative_names"] == ["Cristal", "Éclat"]
        assert "hidden_alternative_names" not in results[0]

    for query in ("f", "Former Cou", "ormer Coun", "counter"):
        response = api.request("GET", "/games/suggestions", params={"q": query})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "private, no-store"
        assert game.id in [result["id"] for result in response.json()]
        assert "Former Counter" not in response.text
        assert "hidden_alternative_names" not in response.text
    assert api.ok("GET", "/games/suggestions", params={"q": "Former Cristal"}) == []

    for path in ("/games", "/v2/games", f"/games/{game.id}", f"/games/{game.id}/versions/{game.version + 1}"):
        response = api.request("GET", path)
        assert response.status_code == 200
        assert "hidden_alternative_names" not in response.text
        assert "Former Counter" not in response.text


def test_public_game_copy_keeps_translations_after_redacting_aliases(api):
    owner = api.new_user("Owner")
    game = api.platform.find_game_by_id(api.new_game(owner=owner))
    assert game is not None
    tutorial = "Welcome to Former Counter."
    caption = "This is the first move in Former Counter."
    move = {"add": 1}
    package = {**(game.import_package or {}),
               "tutorial": {"text": tutorial},
               "walkthrough": {"steps": [{"text": caption, "move": move}]},
               "translations": {"es": {
                   "game_logic_rules": "Juega a Former Counter.",
                   "tutorial_strings": {tutorial: "Bienvenido a Former Counter.", caption: "Primera jugada."},
                   "client_strings": {"title": "Former Counter"},
               }}}
    stored = replace(game, name="Current Counter", import_package=package,
                     hidden_alternative_names=("Former Counter",))
    public = GameOut.of(stored)
    localized = public.translations["es"]
    assert public.tutorial_text == "Welcome to Current Counter."
    assert public.walkthrough == {"steps": [{"text": "This is the first move in Current Counter.", "move": move}]}
    assert localized == {
        "game_logic_rules": "Juega a Current Counter.",
        "tutorial_strings": {public.tutorial_text: "Bienvenido a Current Counter.",
                             "This is the first move in Current Counter.": "Primera jugada."},
        "client_strings": {"title": "Current Counter"},
    }
    assert package["tutorial"]["text"] == tutorial
    assert caption in package["translations"]["es"]["tutorial_strings"]


def test_public_interactive_tutorial_renames_copy_and_translation_keys_only(api):
    game = api.platform.find_game_by_id(api.new_game(owner=api.new_user("Owner")))
    assert game is not None
    exercise = {"view": {"id": "Former Counter"}, "answer": {"pick": "Former Counter"},
                "events": [{"type": "tap", "id": "Former Counter"}]}
    lesson = {
        "steps": [{**exercise, "text": "Play Former Counter", "hint": "Try Former Counter",
                   "success": "You won Former Counter"}],
        "declarative_ui": {"strings": {"title": "Former Counter"}},
        "translations": {"es": {"Play Former Counter": "Juega a Former Counter",
                                "Former Counter": "Título de Former Counter"}},
    }
    original = json.dumps(lesson)
    stored = replace(game, name="Current Counter", hidden_alternative_names=("Former Counter",),
                     import_package={"interactive_tutorial": lesson})
    assert GameOut.of(stored).interactive_tutorial == {
        "steps": [{**exercise, "text": "Play Current Counter", "hint": "Try Current Counter",
                   "success": "You won Current Counter"}],
        "declarative_ui": {"strings": {"title": "Current Counter"}},
        "translations": {"es": {"Play Current Counter": "Juega a Current Counter",
                                "Current Counter": "Título de Current Counter"}},
    }
    assert json.dumps(lesson) == original


def test_match_pages_preserve_membership_and_player_state_views(paginated_api):
    api, store, owner, other, _, _ = paginated_api
    outsider = api.new_user("outsider")
    game_id = api.create_game({
        "name": "Counter", "code": "<div></div>",
        "allowed_player_counts": [2], "server_code": COUNTER_GAME,
    }, owner)["id"]
    match_id = api.new_match(owner=owner, game_id=game_id, joiners=[other])

    assert api.request("GET", "/v2/matches").status_code == 401
    for caller in (owner, other):
        page = api.ok("GET", "/v2/matches", as_user=caller, params={"game_id": game_id})
        assert page["next_cursor"] is None
        assert len(page["items"]) == 1
        match = page["items"][0]
        assert match["id"] == match_id and "private" not in match
        assert match["state"] == {"count": 0, "your_secret": f"secret-of-{caller}"}
        assert not {"seed", "initial_state", "moves", "pending_leave_state"} & match.keys()
    assert api.ok("GET", "/v2/matches", as_user=outsider)["items"] == []
    spectator = api.ok("GET", f"/matches/{match_id}", as_user=outsider)
    assert spectator["state"] == {"count": 0}
