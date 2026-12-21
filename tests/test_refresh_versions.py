"""Versioned Portal refreshes still authorize requests and execute heartbeats."""
import datetime as dt
import json

from game_platform.refresh_versions import CLOCK, VERSION
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def test_board_ignores_wall_time_but_tracks_joins_reactions_and_expiry(api: Api):
    now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    api.platform._clock = lambda: now
    host, guest = api.new_user("Host"), api.new_user("Guest")
    match = api.new_match(owner=host, game_id=api.new_game(owner=host, allowed_player_counts=(2,)))
    path = f"/matches/{match}"

    def read(version="0"):
        return api.request("GET", path, as_user=host, headers={VERSION: version})

    first = read()
    now += dt.timedelta(seconds=1)
    empty = read(first.headers[VERSION])
    assert empty.status_code == 204 and empty.content == b""
    assert empty.headers[CLOCK] != first.headers[CLOCK]
    assert "no-store" in empty.headers["cache-control"]
    api.ok("POST", path + "/join", as_user=guest)
    joined = read(first.headers[VERSION])
    assert joined.json()["status"] == "ongoing"
    api.ok("POST", path + "/reactions", as_user=host, json={"emote": "laugh"})
    reacted = read(joined.headers[VERSION])
    assert reacted.json()["recent_reactions"]
    now += dt.timedelta(minutes=1)
    assert not read(reacted.headers[VERSION]).json()["recent_reactions"]
    assert api.request("GET", path, as_user=host).status_code == 200


def test_batch_only_returns_changed_rows_and_retains_errors(api: Api):
    user, friend = api.new_user("Me"), api.new_user("Friend")
    paths = ["/matches", "/users/me/notifications", f"/users/{friend}"]

    def read(version, password=None):
        return api.request("GET", "/batch", params={"requests": json.dumps(paths)},
                           as_user=user, password=password, headers={VERSION: version})

    first = read("0,0,0")
    version = first.headers[VERSION]
    assert all(row["status"] == 200 for row in first.json())
    empty = read(version)
    assert empty.status_code == 204 and not empty.content
    assert read(version, "bad").json()[1]["status"] == 401
    api.new_match(owner=user, game_id=api.new_game(owner=user))
    updated = read(version)
    assert updated.json()[0]["body"][0]["status"] == "waiting_for_players"
    assert updated.json()[2] == {"status": 204, "body": None}
    assert read(updated.headers[VERSION]).status_code == 204


def test_versioned_presence_keeps_heartbeats_and_match_cursor_returns_only_changes():
    store = query_store()
    api = Api(store=store)
    user, guest = api.new_user("Host"), api.new_user("Guest")
    def presence(version):
        return api.request("POST", "/messenger/presence", as_user=user,
                           json={"players": []}, headers={VERSION: version})
    first = presence("0")
    ref = store.ref("messenger_discovery", "presence/" + user)
    store.raw_put(ref, {"owner": user, "seen": 0})
    assert presence(first.headers[VERSION]).status_code == 204
    assert store.raw_get(ref)["seen"] > 0
    game = api.new_game(owner=user, allowed_player_counts=(2,))
    api.new_match(owner=user, game_id=game)
    second = api.new_match(owner=user, game_id=game)
    path = "/messenger/match-changes"
    cursor = api.ok("GET", path, as_user=user)["latest"]
    def changes(tag):
        return api.request("GET", path, as_user=user, params={"after": cursor}, headers={VERSION: tag})
    version = changes("0").headers[VERSION]
    assert changes(version).status_code == 204
    api.ok("POST", f"/matches/{second}/join", as_user=guest)
    delta = changes(version).json()
    assert [item["id"] for item in delta["items"]] == [second]
    assert delta["cursor"] > cursor
