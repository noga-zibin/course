"""Direct invites use the normal multiplayer roster and stake rules."""

from dataclasses import replace

import pytest

from game_platform.ratings import INITIAL_RATING


def lobby(api, owner, game_id, **settings):
    match = api.ok("POST", "/matches", as_user=owner, json={"game_id": game_id, **settings})
    return f"/matches/{match['id']}", match


@pytest.mark.parametrize("target", [2, 3])
def test_direct_add_keeps_the_hosts_first_turn_and_supports_starting_early(api, target):
    host, opponent = api.new_user("Host"), api.new_user("Opponent")
    game_id = api.new_game(owner=host, allowed_player_counts=(2, 3))
    api.new_match(owner=host, game_id=game_id, joiners=[opponent], start=True)
    path, match = lobby(api, host, game_id, target_player_count=target)
    listed = api.ok("GET", path + "/previous-opponents", as_user=host)
    assert [(row["user_id"], row["display_name"], row["rating"]) for row in listed] == [
        (opponent, "Opponent", INITIAL_RATING),
    ]
    started = api.ok("POST", path + "/invite-opponent", as_user=host, json={"user_id": opponent})
    assert [row["user_id"] for row in started["players"]] == [host, opponent]
    notifications = api.ok("GET", "/users/me/notifications", as_user=host)["items"]
    assert not any(item["match_id"] == match["id"] and item["event"] == "player_joined" for item in notifications)
    notifications = api.ok("GET", "/users/me/notifications", as_user=opponent)["items"]
    assert any(item["match_id"] == match["id"] and item["event"] == "opponent_added" for item in notifications)
    if target == 3:
        assert started["status"] == "waiting_for_players"
        started = api.ok("POST", path + "/start", as_user=host)
    assert started["status"] == "ongoing"
    assert started["turn_of_player_indices"] == [0]
    assert api.move(match["id"], as_user=host, next_turn=1).status_code == 201


@pytest.mark.parametrize("check_in", [False, True])
def test_guest_filling_lobby_during_opponent_lookup_leaves_no_invite_targets(api, monkeypatch, check_in):
    host, guest, other = (api.new_user(name) for name in ("Host", "Guest", "Other"))
    game_id = api.new_game(owner=host, allowed_player_counts=(2,))
    api.new_match(owner=host, game_id=game_id, joiners=[other])
    path, match = lobby(api, host, game_id, timing={"ready_seconds": 60} if check_in else None)
    if check_in:
        # FakeClock advances a full check-in window on each read.
        now = api.platform._clock()
        monkeypatch.setattr(api.platform, "_clock", lambda: now)
    backfill = api.platform._backfill_previous_opponents

    def join_during_lookup(caller_id):
        backfill(caller_id)
        api.platform.join_match(caller_id=guest, match_id=match["id"])

    with monkeypatch.context() as patch:
        patch.setattr(api.platform, "_backfill_previous_opponents", join_during_lookup)
        assert api.ok("GET", path + "/previous-opponents", as_user=host) == []
    filled = api.ok("GET", path, as_user=host)
    if check_in:
        assert filled["status"] == "waiting_for_players" and filled["ready_by"]
    else:
        assert filled["status"] == "ongoing"
    assert api.ok("GET", path + "/previous-opponents", as_user=host) == []
    assert api.request("GET", path + "/previous-opponents", as_user=guest).status_code == 403
    assert api.request("POST", path + "/invite-opponent", as_user=host, json={"user_id": other}).status_code == 409


@pytest.mark.parametrize("settings", [{"bet_per_player": 5}, {"turn_seconds": 60}])
def test_paid_and_speed_invites_require_explicit_acceptance(api, settings):
    host, opponent = api.new_user("Host", tokens=20), api.new_user("Opponent", tokens=20)
    game_id = api.new_game(owner=host, allowed_player_counts=(2,))
    api.new_match(owner=host, game_id=game_id, joiners=[opponent])
    path, match = lobby(api, host, game_id, **settings)
    for _ in range(2):
        waiting = api.ok("POST", path + "/invite-opponent", as_user=host, json={"user_id": opponent})
        assert [row["user_id"] for row in waiting["players"]] == [host]
    assert api.ok("GET", path + "/previous-opponents", as_user=host)[0]["invited"]
    assert api.ok("GET", path, as_user=opponent)["can_accept_opponent_invite"]
    assert "can_accept_opponent_invite" not in api.ok("GET", path)
    assert api.ok("POST", f"/invites/{match['invite_code']}/accept", as_user=opponent)["status"] == "waiting_for_players"
    assert api.ok("GET", f"/users/{opponent}", as_user=opponent)["token_balance"] == 20
    notifications = api.ok("GET", "/users/me/notifications", as_user=opponent)["items"]
    assert any(item["match_id"] == match["id"] and item["event"] == "opponent_invited" for item in notifications)
    started = api.ok("POST", path + "/join", as_user=opponent)
    assert started["status"] == "ongoing"
    notifications = api.ok("GET", "/users/me/notifications", as_user=host)["items"]
    assert any(item["match_id"] == match["id"] and item["event"] == "player_joined" for item in notifications)
    assert started["token_pot"] == 2 * settings.get("bet_per_player", 0)
    assert "can_accept_opponent_invite" not in started


def test_backfill_and_invite_resolve_aliases_and_skip_missing_accounts(api):
    host, alias, survivor, stranger = (api.new_user(name) for name in ("Host", "Alias", "Survivor", "Stranger"))
    game_id = api.new_game(owner=host, allowed_player_counts=(2,))
    api.new_match(owner=host, game_id=game_id, joiners=[alias])
    api.ok("POST", f"/users/{alias}/merge", as_user=alias,
           json={"into_user_id": survivor, "into_password": api.passwords_by_user_id[survivor]})
    store = api.platform._store
    stored_host = store.get_user(host)
    store.put_user(replace(stored_host, previous_opponent_ids=frozenset({alias, host, "missing"})))
    stored_survivor = store.get_user(survivor)
    store.put_user(replace(stored_survivor, game_ratings={game_id: 1430}))
    path, _ = lobby(api, host, game_id)

    assert api.request("GET", path + "/previous-opponents", as_user=stranger).status_code == 403
    assert api.request("POST", path + "/invite-opponent", as_user=host, json={"user_id": stranger}).status_code == 404
    assert api.ok("GET", path + "/previous-opponents", as_user=host) == [
        {"user_id": survivor, "display_name": "Survivor", "picture_url": stored_survivor.picture_url,
         "frame": "", "name_color": "", "name_effect": "", "background": "",
         "user_code": stored_survivor.user_code, "rating": 1430, "invited": False, "is_friend": True},
    ]
    assert alias in store.get_user(host).friend_ids
    joined = api.ok("POST", path + "/invite-opponent", as_user=host, json={"user_id": alias})
    assert [row["user_id"] for row in joined["players"]] == [host, survivor]


def test_friend_code_promotes_random_opponent_and_survives_repeated_open(api):
    host, other = (api.new_user(name) for name in ("Host", "Other"))
    game_id = api.new_game(owner=host, allowed_player_counts=(2,))
    options = {"game_id": game_id, "target_player_count": 2}
    opening = api.ok("POST", "/matches/random-opponent", as_user=host, json=options)
    api.ok("POST", f"/matches/{opening['id']}/moves", as_user=host,
           json={"move": {"turn_indices": [1]}, "expected_move_count": 0})
    assert api.ok("POST", "/matches/random-opponent", as_user=other, json=options)["id"] == opening["id"]
    path, _ = lobby(api, host, game_id)
    [opponent] = api.ok("GET", path + "/previous-opponents", as_user=host)
    assert opponent["user_id"] == other and not opponent["is_friend"]
    for _ in range(2):
        result = api.ok("PUT", "/friends/" + opponent["user_code"], as_user=host)
        assert result["id"] == other
    [friend] = api.ok("GET", path + "/previous-opponents", as_user=host)
    assert friend["is_friend"] and friend["user_code"] == opponent["user_code"]
    host_account = api.platform.get_user(host)
    assert other in host_account.friend_ids and other not in host_account.previous_opponent_ids


def test_user_code_collisions_grow_in_length_and_retired_codes_stay_reserved(api, monkeypatch):
    api.platform._new_user_code = lambda: "same"
    monkeypatch.setattr("game_platform.service.secrets.choice", lambda alphabet: "z")
    store = api.platform._store
    for code in ("same", "samez", "samezz"):
        uid = api.new_user("Player")
        assert store.get_user(uid).user_code == code
        assert store.user_id_for_code(code) == uid
        store.delete_user(uid)
        assert store.user_code_is_claimed(code) and store.user_id_for_code(code) is None
