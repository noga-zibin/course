import datetime as dt
import json
from dataclasses import replace
from unittest.mock import patch

import pytest

from game_platform.json_file_store import JsonFileStore
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


@pytest.mark.parametrize("query_backend", [False, True])
def test_popular_endpoints_share_the_weekly_ranking_and_paginate_beyond_the_carousel(query_backend):
    api = Api(store=query_store() if query_backend else None)
    store = api.platform._store
    try:
        owner = api.new_user("catalog owner")
        template = store.get_game(api.new_game(owner=owner))
        now = template.created_at
        api.platform._clock = lambda: now
        today = now.date().isoformat()
        yesterday = (now.date() - dt.timedelta(days=1)).isoformat()
        oldest = (now.date() - dt.timedelta(days=6)).isoformat()
        expired = (now.date() - dt.timedelta(days=7)).isoformat()
        ranked = [f"weekly-{i:02}" for i in range(12)]
        for game_id in [*ranked, "hidden", "expired"]:
            store.add_game_version(replace(template, id=game_id))
        store.set_game_published("hidden", False)
        for game_id in ranked:
            store.put_weekly_players(game_id, {today: ["alice"], yesterday: ["alice"]})
        store.put_weekly_players(ranked[-1], {oldest: ["alice", "bob"]})
        store.put_weekly_players("hidden", {today: ["alice", "bob", "charlie"]})
        store.put_weekly_players("expired", {expired: ["alice", "bob", "charlie"]})
        expected = [ranked[-1], *ranked[:-1]]

        legacy = api.ok("GET", "/games/popular?limit=12")
        assert [item["id"] for item in legacy] == expected
        first = api.ok("GET", "/v2/games/popular?limit=8")
        assert [item["id"] for item in first["items"]] == expected[:8]
        tail = api.ok("GET", "/v2/games/popular", params={"limit": 4, "cursor": first["next_cursor"]})
        assert [item["id"] for item in tail["items"]] == expected[8:]
        assert tail["next_cursor"] is None
        carousel = api.ok("GET", "/v2/games/carousels/popular")
        assert [item["id"] for item in carousel["items"]] == expected[:10]
    finally:
        api.client.close()
        if query_backend:
            store.close()


def test_popular_summaries_share_metadata_reads_and_respect_unpublishing():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user("popular metadata owner")
        game_id = api.new_game(owner=owner)
        store.put_weekly_players(game_id, {api.platform._utc_today().isoformat(): ["player"]})
        store.clear_cache()
        store.client.read_paths.clear()
        with patch.object(store.client, "transaction", side_effect=AssertionError("unexpected transaction")):
            games = api.ok("GET", "/games/popular")
            cold_reads = store.client.reads
            cold_queries = store.client.queries
            modern = api.ok("GET", "/v2/games/popular")
            assert [game["id"] for game in games] == [game_id]
            assert [game["id"] for game in modern["items"]] == [game_id]
            assert "code" not in games[0]
            assert store.client.reads == cold_reads
            assert store.client.queries == cold_queries
            assert not any("/body/" in path for path in store.client.read_paths)
        store.set_game_published(game_id, False)
        assert api.ok("GET", "/games/popular") == []
        assert api.ok("GET", "/v2/games/popular")["items"] == []
    finally:
        api.client.close()
        store.close()


def test_snapshot_with_retired_popularity_field_still_loads_weekly_players(tmp_path):
    path = tmp_path / "data.json"
    days = {"2026-12-12": ["player"]}
    path.write_text(json.dumps({"format_version": 1, "data": {
        "users": [], "game_versions": [], "deleted_game_ids": [], "matches": [],
        "game_popularity": [{"game_id": "game", "matches_started": 2, "score": 4}],
        "weekly_players": {"game": days},
    }}))
    store = JsonFileStore(path)
    try:
        assert store.get_weekly_players("game") == days
    finally:
        store.close()
