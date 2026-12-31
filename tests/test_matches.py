import datetime as dt
from dataclasses import replace

import httpx
import pytest

from game_platform.tests.helpers import Api, ECHO_SERVER_CODE, error


def test_create_a_human_match(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice)
    response = api.request(
        "POST",
        "/matches",
        as_user=alice,
        json={"game_id": game_id},
    )
    assert response.status_code == 201
    match = response.json()
    assert match == {
        "id": match["id"],
        "game_id": game_id,
        "game_version": 1,
        "owner_user_id": alice,
        "match_kind": "multiplayer",
        "target_player_count": None,
        "cloud_revision": 0,
        "single_player_state": None,
        "status": "waiting_for_players",
        "invite_code": match["invite_code"],
        "end_reason": None,
        "outcome": None,
        "players": [
            {"player_index": 0, "kind": "human", "user_id": alice, "id": alice, "active": True,
             "rating": 1500},
        ],
        "turn_of_player_indices": None,
        "state": None,
        "move_count": 0,
        "last_move_player_index": None,
        "bet_per_player": 0,
        "max_loss": 0,
        "pending_leave_player_id": None,
        "pending_leave_payout": None,
        "pending_leave_ends_match": None,
        "token_pot": 0,
        "token_payouts": None,
        "rematch_match_id": None,
        "awaiting_rematch_confirmation": False,
        "can_respond_to_rematch": False,
        "created_at": "2026-01-01T00:03:00Z",
        "updated_at": "2026-01-01T00:03:00Z",
        "turn_seconds": None,
        "turn_deadline": None,
        "timeouts": [],
        "recent_reactions": [],
        "server_time": "2026-01-01T00:04:00Z",
    }


def test_elo_uses_outcome_before_payout_and_tracks_each_game(api: Api) -> None:
    alice = api.new_user("alice", tokens=20)
    bob = api.new_user("bob", tokens=20)
    code = ECHO_SERVER_CODE.replace(
        "    if (m.payouts)",
        '    if (m.draw) result.outcome = {kind: "draw"};\n'
        '    else if (turn === null) result.outcome = {kind: "win", winner_ids: [playerId]};\n'
        "    if (m.payouts)",
    )
    game = api.create_game({
        "name": "Outcome fixture", "allowed_player_counts": [2, 3],
        "code": "<div></div>", "server_code": code,
    }, alice)["id"]
    match = api.ok("POST", "/matches", as_user=alice, json={"game_id": game, "max_loss": 5})
    path = f"/matches/{match['id']}"
    api.ok("POST", path + "/join", as_user=bob)
    started = api.ok("POST", path + "/start", as_user=alice)
    assert [p["rating"] for p in started["players"]] == [1500, 1500]
    result = api.ok("POST", path + "/moves", as_user=alice, json={
        "move": {"turn_indices": None, "payouts": {bob: 10}},
    })
    assert result["token_payouts"] == {"1": 10}
    assert [p["rating"] for p in result["players"]] == [1516, 1484]
    assert [p["rating"] for p in api.ok("GET", path)["players"]] == [1516, 1484]

    other_game = api.new_game(owner=alice)
    other_match = api.new_match(game_id=other_game, owner=alice, joiners=[bob], start=True)
    assert [p["rating"] for p in api.ok("GET", f"/matches/{other_match}")["players"]] == [1500, 1500]

    drawn_match = api.new_match(game_id=game, owner=alice, joiners=[bob], start=True)
    draw = api.ok("POST", f"/matches/{drawn_match}/moves", as_user=alice, json={
        "move": {"turn_indices": None, "draw": True},
    })
    assert [p["rating"] for p in draw["players"]] == [1515, 1485]
    # Finished match details show the current rating in the match's game.
    assert [p["rating"] for p in api.ok("GET", path)["players"]] == [1515, 1485]


def test_free_rematch_starts_with_original_roster_and_latest_game_version(
    api: Api,
) -> None:
    alice, bob, carol, dave = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
        api.new_user("dave"),
    )
    game_id = api.new_game(owner=alice, allowed_player_counts=[2, 3, 4])
    match_id = api.new_match(
        owner=alice, game_id=game_id, joiners=[bob, carol], start=True
    )
    store = api.platform._store
    game = store.get_game(game_id)
    assert game is not None
    store.add_game_version(replace(game, version=2))
    assert api.ok("GET", f"/matches/{match_id}")["game_version"] == 1
    api.move(match_id, as_user=alice, next_turn=None, state={"winner": 0})

    rematch = api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)
    rematch_id = rematch["id"]
    assert rematch["game_id"] == game_id
    assert rematch["game_version"] == 2
    assert rematch["status"] == "ongoing"
    assert [player["user_id"] for player in rematch["players"]] == [bob, carol, alice]
    assert api.ok("GET", f"/matches/{match_id}")["rematch_match_id"] == rematch_id
    assert api.ok("GET", f"/matches/{rematch_id}")["id"] == rematch_id

    assert api.ok("POST", f"/matches/{match_id}/rematch", as_user=bob)["id"] == rematch_id
    assert api.request("POST", f"/matches/{rematch_id}/join", as_user=dave).status_code == 409

    # Repeated requests by an already accepted player are idempotent.
    assert (
        api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)["id"]
        == rematch_id
    )
    assert api.move(rematch_id, as_user=bob, next_turn=None).status_code == 201
    assert api.ok("GET", f"/matches/{match_id}", as_user=dave)["rematch_match_id"] is None
    next_round = api.ok("POST", f"/matches/{match_id}/rematch", as_user=carol)
    assert next_round["status"] == "ongoing"
    assert next_round["id"] not in (match_id, rematch_id)
    assert api.ok("GET", f"/matches/{match_id}")["rematch_match_id"] == next_round["id"]
    assert api.ok("GET", f"/matches/{rematch_id}")["status"] == "over"
    assert api.ok("POST", f"/matches/{rematch_id}/rematch", as_user=alice)["id"] == next_round["id"]
    assert [player["user_id"] for player in next_round["players"]] == [carol, alice, bob]
    assert api.move(next_round["id"], as_user=carol, next_turn=None).status_code == 201
    final_round = api.ok("POST", f"/matches/{next_round['id']}/rematch", as_user=bob)
    assert [player["user_id"] for player in final_round["players"]] == [alice, bob, carol]
    assert api.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)["id"] == final_round["id"]
    original = api.ok("GET", f"/matches/{match_id}", as_user=dave)
    assert original["rematch_match_id"] == final_round["id"]
    preview = api.ok("GET", f"/invites/{original['invite_code']}", as_user=dave)
    assert preview["match"]["rematch_match_id"] == final_round["id"]
    assert api.request("POST", f"/matches/{match_id}/rematch", as_user=dave).status_code == 403


def test_departed_player_can_rematch_and_replace_a_deleted_round(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    match_id = api.new_match(owner=alice, game_id=api.new_game(owner=alice), joiners=[bob], start=True)
    path = f"/matches/{match_id}"
    api.ok("POST", path + "/maybeLeave", as_user=bob)
    finished = api.ok("POST", path + "/playerLeft", as_user=bob)
    assert finished["status"] == "over"
    assert not finished["players"][1]["active"]
    first = api.ok("POST", path + "/rematch", as_user=bob)
    assert [p["user_id"] for p in first["players"]] == [bob, alice]
    assert all(p["active"] for p in first["players"])
    api.ok("DELETE", f"/matches/{first['id']}", as_user=bob)
    replacement = api.ok("POST", path + "/rematch", as_user=alice)
    assert replacement["id"] != first["id"]
    assert replacement["status"] == "ongoing"


@pytest.mark.parametrize("auto_start", [False, True])
def test_waiting_lobby_uses_latest_game_when_started(api: Api, auto_start: bool) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice, allowed_player_counts=(2, 3))
    if auto_start:
        lobby = api.ok("POST", "/matches", as_user=alice,
                       json={"game_id": game_id, "target_player_count": 2})
        match_id = lobby["id"]
    else:
        match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    store = api.platform._store
    game = store.get_game(game_id)
    assert game is not None
    store.add_game_version(replace(game, version=2))

    path = f"/matches/{match_id}"
    started = (api.ok("POST", f"{path}/join", as_user=bob)
               if auto_start else api.ok("POST", f"{path}/start", as_user=alice))
    assert (started["status"], started["game_version"]) == ("ongoing", 2)


@pytest.mark.parametrize("size", [2, 4])
def test_tournament_check_in_uses_rules_published_while_waiting(size: int, monkeypatch) -> None:
    from typing import cast

    from game_platform import tournament
    from game_platform.app_content import TournamentSettings
    from game_platform.match_timing import MatchTiming
    from game_platform.store import Store
    from game_platform.tests.fake_firestore import query_store

    store = query_store()
    api = Api(store=cast(Store, store))
    try:
        players = [api.new_user(f"Player {i}") for i in range(size)]
        game_id = api.new_game(owner=players[0], allowed_player_counts=(size,))
        game = api.platform.get_game(game_id)
        row = tournament.new_edition(game, game.game_code, "regular", TournamentSettings(), MatchTiming())
        pair = tournament.pairing(*players)
        row["rounds"].append({"start": api.platform.now(), "pairs": [pair]})
        with store.atomic():
            tournament.start_match(api.platform, row, pair, 0)
        record, = pair["matches"]
        waiting = store.get_match(record["id"])
        assert waiting and waiting.status == "waiting_for_players" and waiting.game_version == 1

        store.add_game_version(replace(game, version=2))
        record["ready"] = players[:-1]
        monkeypatch.setattr(api.platform, "_clock", lambda: record["ready_by"])
        with store.atomic():
            tournament.start_checked_in_match(api.platform, waiting, record)
        started = store.get_match(waiting.id)
        assert started and started.status == "ongoing" and started.game_version == 2
        assert started.seats[-1].kind == "computer"
    finally:
        api.client.close()


def test_rematch_requires_a_finished_match_and_an_original_player(api: Api) -> None:
    alice, bob, stranger = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("stranger"),
    )
    game_id = api.new_game(owner=alice)
    waiting_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    assert error(
        api.request("POST", f"/matches/{waiting_id}/rematch", as_user=alice)
    ) == (409, "a rematch can only be requested after the match ends")

    api.ok("POST", f"/matches/{waiting_id}/start", as_user=alice)
    api.move(waiting_id, as_user=alice, next_turn=None, state={"winner": 0})
    assert error(
        api.request("POST", f"/matches/{waiting_id}/rematch", as_user=stranger)
    ) == (403, "you are not a player in this match")


def test_legacy_computer_match_cannot_become_a_shared_rematch(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice, allowed_player_counts=[2, 3])
    match_id = api.new_match(
        owner=alice, game_id=game_id, num_computer_opponents=2, start=True
    )
    api.move(match_id, as_user=alice, next_turn=None, state={"winner": 0})
    assert api.request("POST", f"/matches/{match_id}/rematch", as_user=alice).status_code == 409
    assert api.ok("GET", f"/matches/{match_id}", as_user=alice)["match_kind"] == "computer"


def test_create_match_checks_the_game(api: Api) -> None:
    alice = api.new_user("alice")
    game_id = api.new_game(owner=alice, allowed_player_counts=[2, 3])
    unknown_game = api.request(
        "POST", "/matches", as_user=alice, json={"game_id": "nope"}
    )
    too_many_computers = api.request(
        "POST",
        "/matches",
        as_user=alice,
        json={"game_id": game_id, "num_computer_opponents": 3},
    )
    assert error(unknown_game) == (404, "game not found")
    assert too_many_computers.status_code == 422


def test_multiplayer_target_can_auto_start_below_game_maximum(api: Api) -> None:
    host, guest, extra = (api.new_user(name) for name in ("host", "guest", "extra"))
    game_id = api.new_game(owner=host, allowed_player_counts=[2, 4], allows_join_mid_match=True)
    payload = {"game_id": game_id, "client_match_id": "two-player-lobby", "target_player_count": 2}
    lobby = api.ok("POST", "/matches", as_user=host, json=payload)
    match_id = lobby["id"]
    assert lobby["target_player_count"] == 2
    assert lobby["status"] == "waiting_for_players"
    assert api.ok("POST", "/matches", as_user=host, json=payload)["id"] == match_id
    assert api.request("POST", "/matches", as_user=host,
                       json={**payload, "target_player_count": 4}).status_code == 409
    assert api.request("POST", "/matches", as_user=host, json={
        "game_id": game_id, "target_player_count": 3,
    }).status_code == 400
    started = api.ok("POST", f"/matches/{match_id}/join", as_user=guest)
    assert started["status"] == "ongoing"
    assert started["target_player_count"] == 2
    assert len(started["players"]) == 2
    assert error(api.request("POST", f"/matches/{match_id}/join",
                             as_user=extra)) == (409, "the match is full")


def test_host_can_start_before_the_multiplayer_target_is_full(api: Api) -> None:
    host, guest = (api.new_user(name) for name in ("host", "guest"))
    game_id = api.new_game(owner=host, allowed_player_counts=[2, 4])
    lobby = api.ok("POST", "/matches", as_user=host,
                   json={"game_id": game_id, "target_player_count": 4})
    match_id = lobby["id"]
    waiting = api.ok("POST", f"/matches/{match_id}/join", as_user=guest)
    assert waiting["status"] == "waiting_for_players"
    started = api.ok("POST", f"/matches/{match_id}/start", as_user=host)
    assert started["status"] == "ongoing"
    assert len(started["players"]) == 2


def test_cannot_join_twice_or_join_a_full_match(api: Api) -> None:
    alice, bob, carol = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
    )
    game_id = api.new_game(owner=alice, allowed_player_counts=[2], allows_join_mid_match=True)
    match_id = api.new_match(owner=alice, game_id=game_id)
    api.ok("POST", f"/matches/{match_id}/join", as_user=bob)

    again = api.request("POST", f"/matches/{match_id}/join", as_user=bob)
    full = api.request("POST", f"/matches/{match_id}/join", as_user=carol)
    assert error(again) == (409, "you are already a player in this match")
    assert error(full) == (409, "the match is full")



def test_start_a_match(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    match = api.ok("POST", f"/matches/{match_id}/start", as_user=alice)
    # The game's newMatch decides the initial state and the first turn:
    # the echo game starts at seat 0 with an empty pot.
    assert api.summary(match) == {
        "status": "ongoing",
        "players": ["alice", "bob"],
        "turn": [0],
        "state": {"pot": 0},
    }


def test_start_is_rejected_when_it_does_not_make_sense(api: Api) -> None:
    alice, bob, carol = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
    )
    game_id = api.new_game(owner=alice, allowed_player_counts=[2, 4])

    def start(match_id: str, *, as_user: str = alice) -> httpx.Response:
        return api.request("POST", f"/matches/{match_id}/start", as_user=as_user)

    alone = api.new_match(owner=alice, game_id=game_id)
    assert error(start(alone)) == (
        409,
        "multiplayer matches need at least two human players",
    )

    three = api.new_match(owner=alice, game_id=game_id, joiners=[bob, carol])
    assert error(start(three)) == (
        409,
        "the match has 3 players but the game allows [2, 4]",
    )

    two = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    assert error(start(two, as_user=bob)) == (403, "only the match's owner can do this")
    assert start(two).status_code == 200
    assert error(start(two)) == (409, "the match has already started")


def test_spectators_can_watch_a_computer_match_without_the_owner_save(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(
        owner=alice, game_id=game_id, num_computer_opponents=1, start=True
    )
    api.move(match_id, as_user=alice, next_turn=1, state={"pot": 5})
    # The computer took its turn at once and handed it back to alice.

    assert api.request("GET", f"/matches/{match_id}", as_user=bob).json()["single_player_state"] is None
    assert api.request("GET", f"/matches/{match_id}").json()["single_player_state"] is None
    assert api.summary(api.ok("GET", f"/matches/{match_id}", as_user=alice)) == {
        "status": "ongoing",
        "players": ["alice", "computer"],
        "turn": [0],
        "state": {"pot": 5},
    }
    assert api.request("GET", f"/matches/{match_id}/moves").status_code == 200
    # Alice, seated, sees her views of both states.
    assert [
        move["new_state"]
        for move in api.ok("GET", f"/matches/{match_id}/moves", as_user=alice)
    ] == [{"pot": 5}, {"pot": 5}]
    assert error(api.request("GET", "/matches/nope")) == (404, "match not found")


def test_list_my_matches_with_filters(api: Api) -> None:
    alice, bob, carol = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
    )
    amber = api.new_game(owner=alice)
    quartz = api.new_game(owner=alice)
    matches = {
        "alice's waiting amber": api.new_match(owner=alice, game_id=amber),
        "alice's ongoing quartz with bob": api.new_match(
            owner=alice, game_id=quartz, joiners=[bob], start=True
        ),
        "bob's amber joined by alice": api.new_match(
            owner=bob, game_id=amber, joiners=[alice]
        ),
        "carol's amber": api.new_match(
            owner=carol, game_id=amber, num_computer_opponents=1
        ),
    }
    names_by_id = {match_id: name for name, match_id in matches.items()}

    def listed(*, as_user: str, **params: str) -> list[str]:
        response = api.ok("GET", "/matches", as_user=as_user, params=params)
        return [names_by_id[match["id"]] for match in response]

    assert listed(as_user=alice) == [
        "alice's waiting amber",
        "alice's ongoing quartz with bob",
        "bob's amber joined by alice",
    ]
    assert listed(as_user=alice, status="ongoing") == ["alice's ongoing quartz with bob"]
    assert listed(as_user=alice, game_id=amber) == [
        "alice's waiting amber",
        "bob's amber joined by alice",
    ]
    assert listed(as_user=bob) == [
        "alice's ongoing quartz with bob",
        "bob's amber joined by alice",
    ]
    assert listed(as_user=carol) == ["carol's amber"]
    assert error(api.request("GET", "/matches")) == (
        401,
        "missing or invalid X-User-Id / X-User-Password headers",
    )


def test_a_player_deletes_a_match_for_everyone(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    response = api.request("DELETE", f"/matches/{match_id}", as_user=alice)
    assert (response.status_code, response.content) == (204, b"")
    assert error(api.request("GET", f"/matches/{match_id}")) == (404, "match not found")
    assert api.ok("GET", "/matches", as_user=bob) == []


def test_match_delete_retries_aborted_commit_and_refunds_stake_once(monkeypatch) -> None:
    from google.api_core.exceptions import Aborted
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.fake_firestore import Transaction, query_store

    store = query_store("match_delete_contention")
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.client.app.state.platform = platform
    try:
        owner = api.new_user("Owner", tokens=10)
        game_id = api.new_game(owner=owner, allowed_player_counts=(2,))
        match = api.ok(
            "POST", "/matches", as_user=owner,
            json={"game_id": game_id, "bet_per_player": 3},
        )
        assert store.get_user(owner).token_balance == 7
        commit = Transaction._commit
        attempts = 0

        def commit_with_contention(transaction):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise Aborted("concurrent update during match deletion")
            return commit(transaction)

        monkeypatch.setattr(Transaction, "_commit", commit_with_contention)
        response = api.request("DELETE", f"/matches/{match['id']}", as_user=owner)

        assert response.status_code == 204
        assert attempts == 2
        assert store.get_match(match["id"]) is None
        assert store.get_user(owner).token_balance == 10
    finally:
        platform.close_workers()
        api.client.close()
        store.close()


def test_bulk_remove_keeps_match_specific_permissions_and_rejects_stale_selections(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    hosted = api.new_match(owner=alice, game_id=game_id)
    joined = api.new_match(owner=bob, game_id=game_id, joiners=[alice])
    outsider = api.new_match(owner=bob, game_id=game_id)
    ongoing = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    finished = api.new_match(owner=bob, game_id=game_id, joiners=[alice], start=True)
    api.move(finished, as_user=bob, next_turn=None)
    ids = [hosted, joined, outsider, ongoing, finished]
    matches = [{"id": i, "updated_at": api.ok("GET", f"/matches/{i}")["updated_at"]} for i in ids]
    stale = {"id": hosted, "updated_at": "2000-01-01T00:00:00Z"}
    assert api.ok("POST", "/matches/bulk-remove", as_user=alice, json={"matches": [stale]}) == [
        {"id": hosted, "removed": False, "hide_permanently": False},
    ]
    rows = api.ok("POST", "/matches/bulk-remove", as_user=alice, json={"matches": matches})
    assert [(r["id"], r["removed"], r["hide_permanently"]) for r in rows] == [
        (hosted, True, True), (joined, True, False), (outsider, False, False),
        (ongoing, False, False), (finished, True, True),
    ]
    assert api.request("GET", f"/matches/{hosted}").status_code == 404
    assert api.ok("GET", f"/matches/{ongoing}")["status"] == "ongoing"
    assert {row["id"] for row in api.ok("GET", "/matches", as_user=bob)} == {
        joined, outsider, ongoing, finished,
    }
    assert {row["id"] for row in api.ok("GET", "/matches", as_user=alice)} == {ongoing}


def test_remove_ongoing_category_preserves_paid_and_tournament_matches(api: Api) -> None:
    alice, bob = api.new_user("Alice", tokens=10), api.new_user("Bob", tokens=10)
    game = api.new_game(owner=alice, allowed_player_counts=(2,))
    free = api.new_match(owner=alice, game_id=game, joiners=[bob])
    tournament_match = api.new_match(owner=alice, game_id=game, joiners=[bob])
    paid = api.ok(
        "POST", "/matches", as_user=alice,
        json={"game_id": game, "bet_per_player": 2, "target_player_count": 2},
    )["id"]
    api.ok("POST", f"/matches/{paid}/join", as_user=bob)
    waiting = api.new_match(owner=alice, game_id=game)

    category = "your-turn"
    for match_id in (free, paid, tournament_match):
        match = api.platform._store.get_match(match_id)
        assert match is not None and match.status == "ongoing"
        alice_seat = match.seat_of(alice)
        assert alice_seat is not None
        api.platform._store.put_match(replace(
            match,
            turn_of_player_indices=frozenset({alice_seat.player_index}),
            tournament_id="fixture-tournament" if match_id == tournament_match else None,
        ))

    result = api.ok("POST", "/matches/remove-category", as_user=alice, json={"category": category})
    assert result == {"removed_ids": [free], "failures": 1}
    assert {row["id"] for row in api.ok("GET", "/matches", as_user=alice)} == {paid, waiting, tournament_match}
    assert {row["id"] for row in api.ok("GET", "/matches", as_user=bob)} == {free, paid, tournament_match}
    assert api.ok("GET", f"/matches/{paid}", as_user=alice)["token_pot"] == 4


def test_only_players_delete_and_players_only_hide_an_ended_match(api: Api) -> None:
    alice, bob, carol = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
    )
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    def delete(as_user: str) -> httpx.Response:
        return api.request("DELETE", f"/matches/{match_id}", as_user=as_user)

    assert error(delete(carol)) == (
        403,
        "only a player in the match can delete it",
    )

    api.move(match_id, as_user=alice, next_turn=None)
    assert error(delete(carol)) == (403, "you are not a player in this match")
    assert delete(bob).status_code == 204

    def listed(as_user: str) -> int:
        return len(api.ok("GET", "/matches", as_user=as_user))

    assert {"alice": listed(alice), "bob": listed(bob)} == {"alice": 1, "bob": 0}
    assert api.ok("GET", f"/matches/{match_id}")["status"] == "over"


def test_departed_player_can_hide_finished_match_without_changing_it_for_others(
    api: Api,
) -> None:
    alice = api.new_user("alice", tokens=10)
    bob = api.new_user("bob", tokens=10)
    outsider = api.new_user("outsider")
    game_id = api.new_game(owner=alice, allows_leave_mid_match=True)
    match = api.ok(
        "POST", "/matches", as_user=alice,
        json={"game_id": game_id, "max_loss": 10},
    )
    match_id = match["id"]
    api.ok("POST", f"/matches/{match_id}/join", as_user=bob)
    api.ok("POST", f"/matches/{match_id}/start", as_user=alice)
    assert api.move(match_id, as_user=alice, next_turn=1).status_code == 201
    api.ok("POST", f"/matches/{match_id}/maybeLeave", as_user=bob)
    ended = api.ok("POST", f"/matches/{match_id}/playerLeft", as_user=bob)
    assert ended["status"] == "over"
    assert ended["players"][1]["active"] is False
    assert ended["token_pot"] == 0

    def listed(user_id: str) -> list[str]:
        return [item["id"] for item in api.ok("GET", "/matches", as_user=user_id)]

    def balances() -> dict[str, int]:
        return {
            user_id: api.ok("GET", f"/users/{user_id}", as_user=user_id)["token_balance"]
            for user_id in (alice, bob)
        }

    history = api.ok("GET", f"/matches/{match_id}/history", as_user=bob)
    assert len(history["moves"]) == 2
    settled_balances = balances()
    assert settled_balances == {alice: 10, bob: 10}
    assert listed(alice) == listed(bob) == [match_id]
    assert error(api.request("DELETE", f"/matches/{match_id}", as_user=outsider)) == (
        403, "you are not a player in this match",
    )

    assert api.request("DELETE", f"/matches/{match_id}", as_user=bob).status_code == 204
    assert listed(bob) == []
    assert listed(alice) == [match_id]
    remaining = api.ok("GET", f"/matches/{match_id}", as_user=alice)
    assert remaining["status"] == "over"
    assert remaining["players"] == ended["players"]
    assert remaining["token_payouts"] == ended["token_payouts"]
    assert api.ok("GET", f"/matches/{match_id}/history", as_user=bob) == history
    assert balances() == settled_balances


# A minimal v2 race game whose playerLeft hands the turn to another
# player, so a leaver's seat is taken over and the match plays on.
_LEAVE_AND_PLAY_ON_GAME = r"""
const game = {
  newMatch(ctx) {
    return {state: {count: 0}, turn: [ctx.players[0].id]};
  },
  applyMove(state, playerId, move, ctx) {
    const ids = ctx.players.map(p => p.id);
    const next = ids[(ids.indexOf(playerId) + 1) % ids.length];
    return {state: {count: state.count + 1}, turn: [next]};
  },
  computerMove(state, playerId, ctx) { return {}; },
  randomMove(state, playerId, ctx) { return {}; },
  viewFor(state, playerId, ctx) { return {count: state.count}; },
  playerLeft(state, playerId, ctx) {
    const others = ctx.players.map(p => p.id).filter(id => id !== playerId);
    return {state: state, turn: [others[0]], payouts: {}};
  },
};
"""


@pytest.mark.parametrize("bank_seconds", [None, 10], ids=["move-limit", "time-bank"])
def test_clock_starts_for_the_player_who_inherits_a_leavers_turn(
    api: Api, bank_seconds: int | None
) -> None:
    now = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    api.platform._clock = lambda: now
    alice, bob, carol = (api.new_user(name) for name in ("Alice", "Bob", "Carol"))
    game = api.create_game({
        "name": "Timed leave fixture",
        "allowed_player_counts": [3],
        "allows_leave_mid_match": True,
        "code": "<div></div>",
        "server_code": _LEAVE_AND_PLAY_ON_GAME,
    }, alice)
    match = api.ok("POST", "/matches", as_user=alice, json={
        "game_id": game["id"],
        "timing": {
            "ready_seconds": 0,
            "turn_seconds": 10 if bank_seconds is None else None,
            "bank_seconds": bank_seconds,
            "increment_seconds": 2 if bank_seconds is not None else 0,
        },
    })
    path = f"/matches/{match['id']}"
    api.ok("POST", f"{path}/join", as_user=bob)
    started = api.ok("POST", f"{path}/join", as_user=carol)
    assert started["turn_of_player_indices"] == [0]
    assert started["turn_deadline"] == "2026-01-01T00:00:10Z"
    leaver, successor = started["players"][:2]

    now += dt.timedelta(seconds=3)
    api.ok("POST", f"{path}/maybeLeave", as_user=leaver["user_id"])
    left = api.ok("POST", f"{path}/playerLeft", as_user=leaver["user_id"])

    assert left["status"] == "ongoing"
    assert left["turn_of_player_indices"] == [successor["player_index"]]
    assert left["turn_deadline"] == "2026-01-01T00:00:13Z"
    if bank_seconds is not None:
        assert left["time_banks_ms"] == [7000, 10000, 10000]
    now += dt.timedelta(seconds=10)
    finished = api.ok("GET", path, as_user=successor["user_id"])
    assert finished["end_reason"] == "timed_out"
    assert [timeout["player_index"] for timeout in finished["timeouts"]] == [successor["player_index"]]


@pytest.mark.parametrize("leave_throws", [False, True], ids=["invalid-continuation", "throw"])
def test_remove_ongoing_category_continues_after_a_game_leave_failure(api: Api, leave_throws: bool) -> None:
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    code = _LEAVE_AND_PLAY_ON_GAME
    if leave_throws:
        code = code.replace(
            "return {state: state, turn: [others[0]], payouts: {}};",
            'throw new Error("Broken leave hook");',
        )
    # The unmodified hook works with three players but cannot continue a
    # two-player match after one leaves.
    broken_game = api.create_game({
        "name": "Leave failure fixture",
        "allowed_player_counts": [2],
        "code": "<div></div>",
        "server_code": code,
    }, alice)["id"]
    broken = api.new_match(owner=alice, game_id=broken_game, joiners=[bob])
    healthy_game = api.new_game(owner=alice, allowed_player_counts=(2,))
    healthy = api.new_match(owner=alice, game_id=healthy_game, joiners=[bob])
    for match_id in (broken, healthy):
        match = api.platform._store.get_match(match_id)
        assert match is not None and match.status == "ongoing"
        seat = match.seat_of(alice)
        assert seat is not None
        api.platform._store.put_match(replace(match, turn_of_player_indices=frozenset({seat.player_index})))

    result = api.ok("POST", "/matches/remove-category", as_user=alice, json={"category": "your-turn"})

    assert result == {"removed_ids": [healthy], "failures": 1}
    assert {row["id"] for row in api.ok("GET", "/matches", as_user=alice)} == {broken}
    assert api.ok("GET", f"/matches/{broken}", as_user=alice)["status"] == "ongoing"
    ended = api.ok("GET", f"/matches/{healthy}", as_user=bob)
    assert ended["status"] == "over"
    assert ended["move_count"] == 1


def test_the_creator_who_left_cannot_delete_the_match(api: Api) -> None:
    alice, bob, carol = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
    )
    game = api.create_game(
        {
            "name": "Counter race",
            "allowed_player_counts": [3, 4],
            "allows_leave_mid_match": True,
            "code": "<div>counter</div>",
            "server_code": _LEAVE_AND_PLAY_ON_GAME,
        },
        alice,
    )
    match_id = api.new_match(
        owner=alice, game_id=game["id"], joiners=[bob, carol], start=True
    )

    api.ok("POST", f"/matches/{match_id}/maybeLeave", as_user=alice)
    left = api.ok("POST", f"/matches/{match_id}/playerLeft", as_user=alice)
    assert left["status"] == "ongoing"

    assert error(api.request("DELETE", f"/matches/{match_id}", as_user=alice)) == (
        403,
        "only a player in the match can delete it",
    )
    assert api.ok("GET", f"/matches/{match_id}")["status"] == "ongoing"
    assert api.request("DELETE", f"/matches/{match_id}", as_user=bob).status_code == 204
    assert error(api.request("GET", f"/matches/{match_id}")) == (404, "match not found")


def test_multiplayer_only_version_accepts_each_opening_seat_and_rejects_stale_moves(api: Api) -> None:
    alice = api.new_user("alice")
    bob = api.new_user("bob")
    code = ECHO_SERVER_CODE.replace(
        "turn: [ctx.players[0].id]", "turn: ctx.players.map(player => player.id)"
    )
    game = api.create_game({
        "name": "Simultaneous eligibility fixture", "allowed_player_counts": [2],
        "supported_match_kinds": ["multiplayer"], "code": "<div></div>", "server_code": code,
    }, alice)
    assert game["supported_match_kinds"] == ["multiplayer"]
    assert not game["supports_local_practice"]
    for first, second in ((alice, bob), (bob, alice)):
        match = api.ok("POST", "/matches", as_user=alice, json={"game_id": game["id"]})
        path = f"/matches/{match['id']}"
        started = api.ok("POST", path + "/join", as_user=bob)
        assert sorted(started["turn_of_player_indices"]) == [0, 1]
        # Both seats remain eligible, so the stale competing move must fail
        # independently of seat validation.
        move = {"move": {"turn_indices": [0, 1]}, "expected_move_count": 0}
        accepted = api.ok("POST", path + "/moves", as_user=first, json=move)
        assert accepted["move_count"] == 1
        assert api.request("POST", path + "/moves", as_user=second, json=move).status_code == 409
        assert api.ok("GET", path)["move_count"] == 1

    for kind in ("computer", "pass_and_play"):
        response = api.request("POST", "/matches/single-player-sync", as_user=alice, json={
            "match": {"id": "local-unsupported", "game_id": game["id"],
                      "game_version": game["version"], "match_kind": kind},
        })
        assert response.status_code == 400
        assert "does not support this single-player match kind" in response.text


def test_local_only_version_rejects_both_multiplayer_launches(api: Api) -> None:
    owner = api.new_user("owner")
    game = api.create_game({
        "name": "Local modes fixture", "allowed_player_counts": [2],
        "supported_match_kinds": ["pass_and_play"], "code": "<div></div>",
    }, owner)
    for path in ("/matches", "/matches/random-opponent"):
        response = api.request("POST", path, as_user=owner, json={
            "game_id": game["id"], "target_player_count": 2,
        })
        assert response.status_code == 400
        assert "does not support multiplayer" in response.text
