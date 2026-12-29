"""Shared VM reference data must never reach into an account or fetch on demand."""
from dataclasses import replace
import json
from zipfile import ZipFile

import pytest

from game_platform import agent_reference as reference, app_content, deployment_cache, i18n
from game_platform.game_builder import BuildAgent
from game_platform.personal_agent import Companion
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9"><circle r="2"/></svg>'
PRIVATE = "private-sentinel"
RULES = "Play a turn. " + "棋" * reference.PAGE_CHARS


@pytest.fixture
def shared(tmp_path):
    store = query_store("shared")
    api = Api(store=store)
    try:
        owner = api.new_user("Player")
        game = store.get_game(api.new_game(owner=owner))
        package = {**game.import_package, "rules_text": RULES, "ui_text": "Select a square.",
                   "tutorial": {"text": "Begin here", "html": PRIVATE},
                   "images": [{"svg": SVG, "caption": "Board", "private": PRIVATE}, {"svg": PRIVATE}],
                   "translations": {"es": {"game_logic_rules": f"Juega a {PRIVATE}.", "extra": PRIVATE}},
                   "draft": PRIVATE, "unit_tests": {"text": PRIVATE}}
        store.put_game_version(replace(game, import_package=package, server_code=PRIVATE,
                                       hidden_alternative_names=(PRIVATE,)))
        store.clear_cache()
        catalog = store.game_catalog()
        assert "images" not in catalog.games[game.id].import_package
        builder = BuildAgent("fixture", "", cache_dir=tmp_path, namespace=store.namespace,
                             current_games=store.builder_games)
        builder.catalog.update(store.builder_games())
        player = Companion(api.platform, owner, builder.catalog, None, {}, {})
        yield api, store, game.id, builder.catalog, player
    finally:
        store.close()


def test_public_reference_has_no_private_fields_or_remote_reads(shared):
    api, store, game_id, catalog, player = shared
    before = store.client.reads, store.client.queries
    item, = player.call("search_catalog", {"queries": [PRIVATE]})["items"]
    assert item["id"] == game_id and PRIVATE not in str(item)
    assert PRIVATE not in catalog.path.read_text()
    for file in (*reference.GAME_FILES, *reference.APP_FILES):
        game = file in reference.GAME_FILES
        args = {"file": file, "locale": "es"}
        params = args.copy()
        if game:
            params["game_id"] = game_id
            args["ref"] = item["ref"]
        result = player.call("read_reference", args)
        assert result == catalog.reference(args)
        assert "text" in result and PRIVATE not in str(result)
        assert len(result["text"]) <= reference.PAGE_CHARS
        direct = api.builder.get("/agent-reference", params=params)
        assert direct.status_code == 200 and direct.headers["cache-control"] == "no-store"
        assert direct.json() == result
    assert PRIVATE not in api.builder.get("/agent-reference").text
    translated = catalog.reference({"file": "translation.json", "ref": 1, "locale": "es"})
    assert json.loads(translated["text"])["game_logic_rules"] == f"Juega a {item['name']}."
    assert catalog.reference({"file": "cover.svg", "ref": 1})["text"] == SVG
    first = catalog.reference({"file": "rules.txt", "ref": 1})
    last = catalog.reference({"file": "rules.txt", "ref": 1, "offset": first["next_offset"]})
    assert first["text"] + last["text"] == RULES and last["next_offset"] is None
    assert before == (store.client.reads, store.client.queries)


def test_no_host_paths_private_keys_or_write_access(shared):
    api, _, game_id, catalog, player = shared
    for args in ({"file": "../config.json"}, {"file": "users"}, {"file": "rules.txt"},
                 {"file": "cover.svg", "ref": True}, {"file": "game.json", "ref": 0},
                 {"file": "rules.txt", "ref": 2}, {"file": "rules.txt", "ref": 1, "text": "overwrite"},
                 {"file": "interface.json", "locale": "../en"}, {"file": "store.json", "offset": -1}):
        assert "error" in player.call("read_reference", args)
        assert "error" in catalog.reference(args)
    path = "/agent-reference"
    assert api.client.get(path).status_code == 401
    assert api.builder.get(path, headers={"Origin": "http://localhost"}).status_code == 401
    assert api.builder.post(path).status_code == 405
    assert api.builder.get(path, params={"file": "server_code", "game_id": game_id}).status_code == 404


@pytest.mark.parametrize("remove", ["unpublish", "delete", "hard_delete", "tombstone"])
def test_live_changes_recheck_pinned_refs(shared, remove):
    api, store, game_id, catalog, player = shared
    game = store.get_game(game_id)
    store.put_game_version(replace(game, import_package={**game.import_package, "rules_text": "New rules"}))
    args = {"file": "rules.txt", "ref": 1}
    assert catalog.reference(args)["text"] == "New rules"
    assert player.call("read_reference", args)["text"] == "New rules"
    if remove == "unpublish":
        store.set_game_published(game_id, False)
    elif remove == "delete":
        store.delete_game(game_id)
    elif remove == "hard_delete":
        with store.atomic():
            store.raw_put(store.ref("games", game_id), None)
    else:
        store._delete("games", game_id)
    before = store.client.reads, store.client.queries
    assert not catalog.search({"queries": []})["items"]
    assert "error" in catalog.reference(args)
    assert "error" in player.call("read_reference", args)
    assert api.builder.get("/agent-reference", params={"file": "rules.txt", "game_id": game_id}).status_code == 404
    assert before == (store.client.reads, store.client.queries)


def test_prepared_catalog_keeps_public_reference_without_package_or_code(shared, tmp_path, monkeypatch):
    api, store, game_id, catalog, _ = shared
    data = deployment_cache._catalog_games.dump_json(list(store.builder_games().values()))
    assert PRIVATE not in json.dumps(json.loads(data)[0]["import_package"])
    path = tmp_path / "prepared.zip"
    with ZipFile(path, "w") as writer:
        writer.writestr("manifest", json.dumps({"fingerprint": "same", "partial": []}))
        writer.writestr("catalog", data)
        writer.writestr("tables", "[]")
        for code in i18n.LOCALE_CODES:
            writer.writestr(code, code.encode())
    store.clear_cache()
    monkeypatch.setattr(deployment_cache, "_fingerprint", lambda *_: "same")
    with ZipFile(path) as reader:
        assert deployment_cache.restore(reader, api.platform, None, store.namespace)
    assert catalog.reference({"ref": 1, "file": "cover.svg"})["text"] == SVG
    assert catalog.reference({"ref": 1, "file": "rules.txt"})["text"] == RULES[:reference.PAGE_CHARS]
    assert store.builder_games()[game_id].server_code is None


def test_live_portal_settings_are_not_pinned_to_a_game_turn(monkeypatch):
    monkeypatch.setattr(app_content, "portal", app_content.Portal(menu=["games"], showRecent=False))
    settings = json.loads(reference.read("portal.json")["text"])
    assert settings["menu"] == ["games"] and not settings["showRecent"]


def test_public_reference_uses_the_permanent_game_code_for_tournament_links(shared):
    api, store, game_id, catalog, player = shared
    game = store.builder_games()[game_id]
    assert game.game_code
    item, = player.call("search_catalog", {"queries": []})["items"]
    entry, = api.builder.get("/agent-reference").json()["items"]
    details = json.loads(catalog.reference({"ref": 1, "file": "game.json"})["text"])
    for row in (item, entry, details):
        assert row["game_code"] == game.game_code
        assert row["tournament_url"] == f"https://buildplay.fun/tournament/{game.game_code}"
    solo = replace(game, rules=replace(game.rules, allowed_player_counts=(1,)))
    assert "tournament_url" not in reference.tournament_links(solo)
