"""Random-opponent lobbies and the retired public matchmaking routes."""

from dataclasses import replace

import pytest

from game_platform.tests.helpers import Api, ECHO_SERVER_CODE


def test_random_opponents_use_game_player_count_and_elo(api: Api) -> None:
    alice, bob, carol, dave = [api.new_user(name) for name in ("Alice", "Bob", "Carol", "Dave")]
    game = api.new_game(owner=alice, allowed_player_counts=(2, 3))
    other_game = api.new_game(owner=alice)
    store = api.platform._store
    for user_id, rating in [(bob, 1599), (carol, 1600)]:
        user = store.get_user(user_id)
        store.put_user(replace(user, game_ratings={game: rating}))

    bracket = "/matches/random-opponent/bracket"
    assert api.request("GET", bracket, params={"game_id": game}).status_code == 401
    for user_id, game_id, lower in [
        (alice, game, 1500), (bob, game, 1500), (carol, game, 1600), (carol, other_game, 1500),
    ]:
        assert api.ok("GET", bracket, as_user=user_id, params={"game_id": game_id}) == {
            "lower": lower, "upper": lower + 99,
        }

    def find(user_id, players=2, game_id=game):
        return api.ok("POST", "/matches/random-opponent", as_user=user_id,
                      json={"game_id": game_id, "target_player_count": players})

    lobby = find(alice)
    match_id = lobby["id"]
    path = f"/matches/{match_id}"
    assert lobby["random_opponent"] and lobby["invite_code"]
    assert lobby["status"] == "ongoing"
    assert lobby["players"][0]["user_id"] == alice
    assert lobby["players"][1]["vacant"]
    assert lobby["turn_of_player_indices"] == [0]
    assert find(alice)["id"] == match_id
    assert find(alice, 3)["id"] != match_id
    assert find(alice, game_id=other_game)["id"] != match_id
    assert find(carol)["id"] != match_id
    assert api.ok("GET", path, as_user=alice)["invite_code"] == lobby["invite_code"]
    assert api.ok("POST", path + "/invites", as_user=alice)["token"] == lobby["invite_code"]
    assert api.request("POST", path + "/share", as_user=alice, json={"channel": "share_link"}).status_code == 204
    assert api.request("POST", path + "/join", as_user=dave).status_code == 404
    assert api.request("POST", path + "/start", as_user=alice).status_code == 409
    for suffix in ("", "/history", "/game", "/moves"):
        assert api.request("GET", path + suffix, as_user=dave).status_code == 200
        assert api.request("GET", path + suffix).status_code == 200

    opening = api.ok("POST", path + "/moves", as_user=alice, json={
        "move": {"state": {"opening": True}, "turn_indices": [1]}, "expected_move_count": 0,
    })
    assert opening["turn_of_player_indices"] == [1]
    started = find(bob)
    assert started["id"] == match_id and started["status"] == "ongoing"
    assert [player["user_id"] for player in started["players"]] == [alice, bob]
    assert [player["rating"] for player in started["players"]] == [1500, 1599]
    assert started["move_count"] == 1 and started["state"] == {"opening": True}
    assert started["players"][1]["id"] == lobby["players"][1]["id"]
    assert started["invite_code"] == lobby["invite_code"]
    notifications = api.ok("GET", "/users/me/notifications", as_user=alice)["items"]
    assert any(row["event"] == "player_joined" and row["match_id"] == match_id
               for row in notifications)
    assert api.ok("POST", path + "/moves", as_user=bob, json={
        "move": {"turn_indices": [0]}, "expected_move_count": 1,
    })["move_count"] == 2
    assert api.request("GET", path, as_user=dave).status_code == 200
    assert find(dave)["id"] != match_id


def test_random_opener_claims_the_first_turn_chosen_by_the_game(api: Api) -> None:
    alice, bob = [api.new_user(name) for name in ("Alice", "Bob")]
    server_code = ECHO_SERVER_CODE.replace(
        "state: { pot: 0 }, turn: [ctx.players[0].id]",
        "state: { opener: ctx.players[1].id }, turn: [ctx.players[1].id]",
        1,
    )
    game = api.create_game({
        "name": "Second seat opens", "code": "<div></div>", "allowed_player_counts": [2],
        "server_code": server_code,
    }, alice)["id"]
    options = {"game_id": game, "target_player_count": 2}

    opening = api.ok("POST", "/matches/random-opponent", as_user=alice, json=options)
    first_seat = opening["players"][1]
    assert opening["owner_user_id"] == alice
    assert opening["turn_of_player_indices"] == [1]
    assert first_seat["user_id"] == alice and first_seat["id"] == opening["state"]["opener"]
    assert opening["players"][0]["vacant"]

    path = f"/matches/{opening['id']}"
    api.ok("POST", path + "/moves", as_user=alice,
           json={"move": {"turn_indices": [0]}, "expected_move_count": 0})
    joined = api.ok("POST", "/matches/random-opponent", as_user=bob, json=options)
    assert joined["id"] == opening["id"] and joined["move_count"] == 1
    assert joined["players"][0]["user_id"] == bob and joined["turn_of_player_indices"] == [0]
    assert joined["state"]["opener"] == joined["players"][1]["id"] == first_seat["id"]
    assert api.ok("POST", path + "/moves", as_user=bob, json={
        "move": {"turn_indices": [1]}, "expected_move_count": 1,
    })["turn_of_player_indices"] == [1]


def test_random_lobby_rechecks_elo_and_keeps_remaining_players(api: Api) -> None:
    alice, bob, carol, dave, eve = [api.new_user(name) for name in ("Alice", "Bob", "Carol", "Dave", "Eve")]
    game = api.create_game({
        "name": "Simultaneous turns", "code": "<div></div>", "allowed_player_counts": [3],
        "server_code": ECHO_SERVER_CODE.replace(
            "turn: [ctx.players[0].id]", "turn: ctx.players.map(player => player.id)", 1),
    }, alice)["id"]

    def find(user_id):
        return api.ok("POST", "/matches/random-opponent", as_user=user_id,
                      json={"game_id": game, "target_player_count": 3})

    match_id = find(alice)["id"]
    assert find(bob)["id"] == match_id
    path = f"/matches/{match_id}"
    assert api.request("POST", path + "/start", as_user=alice).status_code == 409
    store = api.platform._store
    owner = store.get_user(alice)
    store.put_user(replace(owner, game_ratings={game: 1499}))

    waiting = find(carol)
    assert waiting["id"] == match_id and waiting["status"] == "waiting_for_players"
    assert waiting["owner_user_id"] == bob
    assert api.request("GET", path, as_user=alice).status_code == 200
    api.ok("POST", path + "/leave", as_user=bob)
    assert find(dave)["owner_user_id"] == carol
    started = find(eve)
    assert started["id"] == match_id and started["status"] == "ongoing"
    assert {player["user_id"] for player in started["players"]} == {carol, dave, eve}


@pytest.mark.parametrize("next_turn", [[1], [0, 1]])
def test_random_opening_follows_the_game_turn_and_pauses_for_multiple_players(api: Api, next_turn) -> None:
    alice, bob, carol, dave = [api.new_user(name) for name in ("Alice", "Bob", "Carol", "Dave")]
    game = api.new_game(owner=alice, allowed_player_counts=(4,))

    def find(user_id):
        return api.ok("POST", "/matches/random-opponent", as_user=user_id,
                      json={"game_id": game, "target_player_count": 4})

    opening = find(alice)
    path = f"/matches/{opening['id']}/moves"

    def move(user_id, count, turn):
        return api.ok("POST", path, as_user=user_id,
                      json={"move": {"turn_indices": turn}, "expected_move_count": count})

    move(alice, 0, [2])
    joined = find(bob)
    assert joined["id"] == opening["id"]
    assert joined["players"][2]["user_id"] == bob
    assert joined["players"][2]["id"] == opening["players"][2]["id"]
    assert joined["turn_of_player_indices"] == [2]
    pending = move(bob, 1, next_turn)
    if len(next_turn) > 1:
        assert pending["matchmaking_paused"]
        assert api.request("POST", path, as_user=alice, json={
            "move": {"turn_indices": [3]}, "expected_move_count": 2,
        }).status_code == 409
    third = find(carol)
    assert third["id"] == opening["id"] and third["players"][1]["user_id"] == carol
    if len(next_turn) == 1:
        move(carol, 2, [3])
    else:
        assert third["matchmaking_paused"]
    fourth = find(dave)
    assert fourth["id"] == opening["id"]
    assert fourth["players"][3]["user_id"] == dave
    assert not fourth.get("matchmaking_paused")
    assert all(not player.get("vacant") for player in fourth["players"])
    if len(next_turn) > 1:
        move(carol, 2, [3])
    assert move(dave, 3, [0])["turn_of_player_indices"] == [0]


def test_leaving_an_opening_removes_it_from_random_matchmaking(api: Api) -> None:
    alice, bob = [api.new_user(name) for name in ("Alice", "Bob")]
    game = api.create_game({
        "name": "Leave with spare seats", "code": "<div></div>", "allowed_player_counts": [3],
        "allows_leave_mid_match": True,
        "server_code": ECHO_SERVER_CODE + """
            game.playerLeft = (state, playerId, ctx) => ({
                state, turn: [ctx.players.find(player => player.id !== playerId).id],
            });
        """,
    }, alice)["id"]
    options = {"game_id": game, "target_player_count": 3}
    opening = api.ok("POST", "/matches/random-opponent", as_user=alice, json=options)
    api.ok("POST", f"/matches/{opening['id']}/moves", as_user=alice,
           json={"move": {"turn_indices": [1]}, "expected_move_count": 0})
    left = api.ok("POST", f"/matches/{opening['id']}/leave", as_user=alice)
    assert left["status"] == "over" and left["end_reason"] == "player_left"
    assert api.ok("POST", "/matches/random-opponent", as_user=bob, json=options)["id"] != opening["id"]


@pytest.mark.parametrize("path", ["/matches/open", "/v2/matches/open"])
def test_open_match_listing_is_removed(api: Api, path: str) -> None:
    assert api.request("GET", path).status_code == 404
    assert path not in api.client.app.openapi()["paths"]


def test_quick_match_is_removed(api: Api) -> None:
    owner = api.new_user("owner")
    game = api.new_game(owner=owner)
    response = api.request("POST", "/matchmaking/quick-match", as_user=owner,
                           json={"game_id": game})
    assert response.status_code == 404
    assert "/matchmaking/quick-match" not in api.client.app.openapi()["paths"]


def test_online_computer_configuration_is_removed(api: Api) -> None:
    owner = api.new_user("owner")
    match_id = api.new_match(owner=owner, game_id=api.new_game(owner=owner))
    response = api.request("PATCH", f"/matches/{match_id}", as_user=owner,
                           json={"num_computer_opponents": 1})
    assert response.status_code == 405
    assert "patch" not in api.client.app.openapi()["paths"]["/matches/{match_id}"]
