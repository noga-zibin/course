"""A paid rematch requires explicit consent from each original player."""

from dataclasses import replace

import pytest

from game_platform.tests.helpers import Api


@pytest.fixture
def paid_match(api: Api):
    alice, bob = api.new_user("alice", tokens=20), api.new_user("bob", tokens=20)
    game_id = api.new_game(owner=alice, allowed_player_counts=(2, 3))
    original = api.ok("POST", "/matches", as_user=alice,
                      json={"game_id": game_id, "bet_per_player": 5})
    match_id = original["id"]
    api.ok("POST", f"/matches/{match_id}/join", as_user=bob)
    api.ok("POST", f"/matches/{match_id}/start", as_user=alice)
    assert api.move(match_id, as_user=alice, next_turn=None).status_code == 201
    return match_id, alice, bob


def balance(api, user_id):
    return api.ok("GET", f"/users/{user_id}", as_user=user_id)["token_balance"]


def test_deleted_rematch_retries_from_the_last_played_round_on_both_boards(api: Api):
    alice, bob = api.new_user("alice"), api.new_user("bob")
    first = api.new_match(owner=alice, game_id=api.new_game(owner=alice), joiners=[bob], start=True)
    assert api.move(first, as_user=alice, next_turn=None).status_code == 201
    path = f"/matches/{first}/rematch"
    second = api.ok("POST", path, as_user=bob)["id"]
    assert api.move(second, as_user=bob, next_turn=None).status_code == 201
    third = api.ok("POST", path, as_user=alice)["id"]
    api.ok("DELETE", f"/matches/{third}", as_user=alice)

    retry = api.ok("POST", path, as_user=alice)
    assert [p["user_id"] for p in retry["players"]] == [alice, bob]
    assert api.ok("POST", f"/matches/{second}/rematch", as_user=bob)["id"] == retry["id"]
    assert api.ok("GET", f"/matches/{first}")["rematch_match_id"] == retry["id"]


def test_declined_rematch_has_one_replacement_stake_across_finished_boards(api: Api, paid_match):
    first, alice, bob = paid_match
    path = f"/matches/{first}/rematch"
    second = api.ok("POST", path, as_user=alice)["id"]
    assert api.ok("POST", path, as_user=bob)["status"] == "ongoing"
    assert api.move(second, as_user=bob, next_turn=None).status_code == 201
    third = api.ok("POST", path, as_user=alice)["id"]
    api.ok("POST", f"/matches/{third}/decline-rematch", as_user=bob)

    before = balance(api, alice)
    retry = api.ok("POST", f"/matches/{second}/rematch", as_user=alice)
    assert api.ok("POST", path, as_user=alice)["id"] == retry["id"]
    assert balance(api, alice) == before - 5
    assert api.ok("GET", f"/matches/{first}", as_user=alice)["rematch_match_id"] == retry["id"]
    assert api.ok("GET", f"/matches/{first}")["rematch_match_id"] is None
    started = api.ok("POST", path, as_user=bob)
    assert started["id"] == retry["id"] and started["status"] == "ongoing"
    assert [p["user_id"] for p in started["players"]] == [alice, bob]


def test_free_rematch_completes_a_legacy_lobby_in_place(api: Api):
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice, allowed_player_counts=(2,))
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    assert api.move(match_id, as_user=bob, next_turn=None).status_code == 201
    lobby = api.ok("POST", "/matches", as_user=alice, json={"game_id": game_id})
    store = api.platform._store
    store.put_match(replace(store.get_match(match_id), rematch_match_id=lobby["id"]))
    store.put_match(replace(store.get_match(lobby["id"]), reserved_for_user_ids=frozenset((alice, bob))))

    started = api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)
    assert started["id"] == lobby["id"]
    assert started["status"] == "ongoing"
    assert started["invite_code"] == lobby["invite_code"]
    assert [p["user_id"] for p in started["players"]] == [alice, bob]


def test_paid_rematch_preserves_stake_but_waits_for_original_players(api: Api, paid_match):
    match_id, alice, bob = paid_match
    alice_before, bob_before = balance(api, alice), balance(api, bob)
    rematch = api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)
    path = f"/matches/{rematch['id']}"
    assert rematch["status"] == "waiting_for_players"
    assert (rematch["bet_per_player"], rematch["token_pot"]) == (5, 5)
    assert not api.ok("GET", f"/invites/{rematch['invite_code']}", as_user=bob)["usable"]
    assert api.ok("POST", f"/invites/{rematch['invite_code']}/accept", as_user=bob)["status"] == "waiting_for_players"
    assert [p["user_id"] for p in rematch["players"]] == [alice]
    assert not rematch["can_respond_to_rematch"]
    assert api.ok("GET", f"/matches/{match_id}")["rematch_match_id"] is None
    assert balance(api, alice) == alice_before - 5
    assert balance(api, bob) == bob_before
    assert api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)["id"] == rematch["id"]
    assert api.request("POST", f"{path}/start", as_user=alice).status_code == 409
    stranger = api.new_user("stranger", tokens=20)
    assert api.request("POST", f"{path}/join", as_user=stranger).status_code == 403
    assert api.request("POST", f"{path}/decline-rematch", as_user=stranger).status_code == 403
    assert api.ok("GET", path, as_user=bob)["can_respond_to_rematch"]
    assert balance(api, bob) == bob_before

    started = api.ok("POST", f"/matches/{match_id}/rematch", as_user=bob)
    assert started["id"] == rematch["id"]
    assert started["status"] == "ongoing"
    assert [p["user_id"] for p in started["players"]] == [bob, alice]
    assert started["token_pot"] == 10
    assert balance(api, alice) == alice_before - 5
    assert balance(api, bob) == bob_before - 5


def test_paid_rematch_rotates_independently_of_acceptance_order(api: Api):
    alice, bob, carol = (api.new_user(name, tokens=20) for name in ("alice", "bob", "carol"))
    game_id = api.new_game(owner=alice, allowed_player_counts=(3, 4))
    original = api.ok("POST", "/matches", as_user=alice,
                      json={"game_id": game_id, "bet_per_player": 5})
    path = f"/matches/{original['id']}"
    for user in (bob, carol):
        api.ok("POST", f"{path}/join", as_user=user)
    api.ok("POST", f"{path}/start", as_user=alice)
    assert api.move(original["id"], as_user=alice, next_turn=None).status_code == 201

    waiting = api.ok("POST", f"{path}/rematch", as_user=bob)
    assert api.ok("POST", f"{path}/rematch", as_user=alice)["status"] == "waiting_for_players"
    started = api.ok("POST", f"{path}/rematch", as_user=carol)
    assert started["id"] == waiting["id"]
    assert started["status"] == "ongoing"
    assert [p["user_id"] for p in started["players"]] == [bob, carol, alice]
    assert api.move(started["id"], as_user=bob, next_turn=None).status_code == 201


def test_paid_rematch_keeps_the_rotated_seat_after_the_requester_merges(api: Api, paid_match):
    match_id, alice, bob = paid_match
    path = f"/matches/{match_id}/rematch"
    waiting = api.ok("POST", path, as_user=bob)
    assert waiting["status"] == "waiting_for_players"
    survivor = api.new_user("survivor")
    merged = api.ok("POST", f"/users/{bob}/merge", as_user=bob, json={
        "into_user_id": survivor,
        "into_password": api.passwords_by_user_id[survivor],
    })
    assert merged["id"] == survivor
    lobby = api.ok("GET", f"/matches/{waiting['id']}", as_user=survivor)
    assert [player["user_id"] for player in lobby["players"]] == [survivor]

    started = api.ok("POST", path, as_user=alice)
    assert started["id"] == waiting["id"]
    assert started["status"] == "ongoing"
    assert [player["user_id"] for player in started["players"]] == [survivor, alice]
    assert api.move(started["id"], as_user=survivor, next_turn=None).status_code == 201


def test_declining_refunds_the_requester_without_charging_the_opponent(api: Api, paid_match):
    match_id, alice, bob = paid_match
    alice_before, bob_before = balance(api, alice), balance(api, bob)
    rematch = api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)
    path = f"/matches/{rematch['id']}"
    api.ok("POST", f"{path}/decline-rematch", as_user=bob)
    declined = api.ok("GET", path, as_user=alice)
    assert (declined["status"], declined["end_reason"], declined["token_pot"]) == ("over", "rematch_declined", 0)
    assert balance(api, alice) == alice_before
    assert balance(api, bob) == bob_before
    assert api.request("POST", f"{path}/decline-rematch", as_user=bob).status_code == 409
    retry = api.ok("POST", f"/matches/{match_id}/rematch", as_user=bob)
    assert retry["id"] != rematch["id"]
    assert retry["awaiting_rematch_confirmation"]
    assert [p["user_id"] for p in retry["players"]] == [bob]
    assert api.ok("GET", path, as_user=alice)["end_reason"] == "rematch_declined"
    assert balance(api, alice) == alice_before
    assert balance(api, bob) == bob_before - 5
