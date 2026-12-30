"""Daily missions, streaks, leaderboards and weekly popularity.

Deliberately small: one test per rule area, and API checks on the production
storage (the main flow also runs on the in-memory store).
"""

import datetime as dt
from dataclasses import replace

import pytest

from game_platform import engagement
from game_platform.models import LinkedAccount
from game_platform.scaling_service import ScalablePlatform
from game_platform.tests import helpers
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api

DAY = dt.date(2026, 3, 2)  # a Monday


def later(days: int) -> dt.date:
    return DAY + dt.timedelta(days=days)


def streak_of(days: int) -> dict:
    state = None
    for index in range(days):
        state, _ = engagement.record(state, later(index), {"moves": 5})
    return state


def test_revive_adds_previous_streak_to_current_streak():
    state, _ = engagement.record(streak_of(2), later(3), {"moves": 5})
    state, _ = engagement.record(state, later(4), {"moves": 5})
    daily = engagement.view(state, later(4))
    assert daily["streak"] == daily["lost_streak"] == 2
    restored = engagement.view(engagement.revive(state, later(4)), later(4))
    assert restored["streak"] == 4 and restored["lost_streak"] == 0


def test_daily_game_ids_reset_with_mission_progress():
    state, _ = engagement.record(None, DAY, {"games": 1})
    state["played"] = ["first"]
    assert engagement.view(state, later(1))["played_game_ids"] == []


def test_streaks_freezes_and_revival():
    state, _ = engagement.record(None, DAY, {"people_finish": 1})
    assert state["streak"] == 0  # a win that lands while away is not a visit
    week = streak_of(7)
    assert engagement.view(week, later(8))["activity"] == [later(i).isoformat() for i in range(7)]
    assert week["streak"] == 7 and week["freezes"] == 1
    assert engagement.view(week, later(8))["streak"] == 7  # the freeze covers a day
    lost = engagement.view(streak_of(3), later(4))
    assert lost["streak"] == 0 and lost["lost_streak"] == 3
    assert engagement.revive(streak_of(3), later(4))["streak"] == 3
    with pytest.raises(ValueError):
        engagement.revive(streak_of(3), later(7))


def test_tokens_and_the_all_missions_bonus():
    people = {"moves": 5, "games": 2, "people_finish": 1}
    solo = {"computer_finish": 1, "challenge_finish": 1}
    state, earned = engagement.record(None, DAY, people)
    assert earned == 1
    state, earned = engagement.record(state, DAY, solo, pays=False)
    assert earned == engagement.ALL_MISSIONS_BONUS
    assert engagement.record(state, DAY, {**people, **solo})[1] == 0
    assert engagement.record(None, DAY, {**people, **solo}, pays=False)[1] == 0


def test_previous_missions_keep_earned_rewards_and_computer_completion():
    old, _ = engagement.record(None, DAY, {"moves": 5, "people_finish": 1})
    old["progress"].update(computer_win=1, people_win=1)
    old["paid"].append("people_win")
    old["points"] += 2
    old["bonus"] = True
    state, earned = engagement.record(old, DAY, {"challenge_finish": 1}, pays=False)
    assert set(state["done"]) == {"moves", "computer_finish", "people_finish", "challenge_finish"}
    assert state["points"] == 5 and state["streak"] == 1
    assert state["bonus"] and earned == 0


def test_weekly_points_ties_and_popularity():
    state, _ = engagement.record(None, DAY, {"moves": 5}, seconds=100)
    state, _ = engagement.record(state, later(1), {"moves": 5, "computer_finish": 1}, seconds=50)
    assert (state["points"], state["seconds"]) == (3, 200)
    assert engagement.roll(state, later(7))["points"] == 0  # a new week
    rows = engagement.ranked_week([], "slow", 3, 900)
    rows = engagement.ranked_week(rows, "fast", 3, 200)
    rows = engagement.ranked_week(rows, "more", 4, 9000)
    assert [row["user_id"] for row in rows] == ["more", "fast", "slow"]
    days = engagement.add_player(None, DAY, "ann")
    assert engagement.add_player(days, DAY, "ann") is None
    games = {"one": days, "two": {DAY.isoformat(): ["bob", "cat"]}}
    assert engagement.popular_ranking(games, DAY) == ["two", "one"]
    assert engagement.popular_ranking(games, later(7)) == []


def make_api(monkeypatch, storage: str) -> Api:
    # The pass-through game, extended so a move can name the winner.
    monkeypatch.setattr(helpers, "ECHO_SERVER_CODE", helpers.ECHO_SERVER_CODE.replace(
        "if (m.payouts)",
        'if (m.winner != null) result.outcome = {kind: "win", winner_ids: [ctx.players[m.winner].id]};\n'
        "    if (m.payouts)"))
    if storage == "memory":
        return Api()
    store = query_store()
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(store=store, clock=api.client.app.state.platform._clock)
    return api


@pytest.fixture
def api(monkeypatch) -> Api:
    return make_api(monkeypatch, "firestore")


def verify(api: Api, user_id: str) -> None:
    store = api.client.app.state.platform._store
    user = store.get_user(user_id)
    account = LinkedAccount(kind="google", identifier="subject-" + user_id, linked_at=user.created_at)
    if hasattr(store, "atomic"):
        with store.atomic():
            store.put_user(replace(user, linked_accounts=(account,)))
    else:
        store.put_user(replace(user, linked_accounts=(account,)))


def play(api: Api, game: str, first: str, second: str, winner: str) -> None:
    """A two-player match of six alternating moves that [winner] wins."""
    match = api.new_match(owner=first, game_id=game, joiners=[second])
    for number in range(6):
        current = api.ok("GET", f"/matches/{match}", as_user=first)
        seats = [player["user_id"] for player in current["players"]]
        turn = current["turn_of_player_indices"][0]
        body = {"turn_indices": [1 - turn]} if number < 5 else {"turn_indices": None, "winner": seats.index(winner)}
        response = api.request("POST", f"/matches/{match}/moves", as_user=seats[turn], json={"move": body})
        assert response.status_code == 201, response.text


def daily(api: Api, user: str) -> dict:
    return api.ok("GET", "/users/me/daily", as_user=user)


def test_streak_badge_tracks_the_first_qualifying_mission_each_day(api, monkeypatch):
    user = api.new_user("Player")
    platform = api.client.app.state.platform
    store = platform._store
    today = DAY
    monkeypatch.setattr(platform, "_utc_today", lambda: today)

    def badge():
        return api.ok("GET", "/users/me/attention", as_user=user)["streak"]

    def move(count):
        with store.atomic():
            player = store.get_user(user)
            state, _ = engagement.record(player.daily, today, {"moves": count})
            store.put_user(replace(player, daily=state))

    assert badge() == 0
    move(5)
    assert badge() == 0
    today = later(1)
    assert badge() == 1
    move(4)
    assert badge() == 1
    move(1)
    assert badge() == 0
    today = later(2)
    assert badge() == 1
    today = later(3)
    assert badge() == 0


@pytest.mark.parametrize("storage", ["memory", "firestore"])
def test_a_match_against_people_fills_missions_boards_and_popularity(monkeypatch, storage):
    api = make_api(monkeypatch, storage)
    ann, bob = api.new_user("ann"), api.new_user("bob")
    verify(api, ann)
    verify(api, bob)
    game = api.new_game(owner=ann, allowed_player_counts=(2,))
    play(api, game, ann, bob, winner=ann)
    status = daily(api, ann)
    # Both players finish the same mission. The winner also earns the separate
    # core win and win-1 challenge rewards.
    assert status["streak"] == 1 and status["token_balance"] == 11
    assert [m["progress"] for m in status["missions"]] == [3, 1, 0, 1, 0]
    loser = daily(api, bob)
    assert [m["progress"] for m in loser["missions"]] == [3, 1, 0, 1, 0]
    assert loser["streak"] == 1 and loser["weekly_social"]["progress"] == 1
    weekly = api.ok("GET", "/leaderboards/weekly", as_user=bob)
    for rows in (weekly["everyone"], weekly["friends"]):
        assert {row["display_name"]: row["points"] for row in rows} == {"ann": 1, "bob": 1}
    assert weekly["you"]["points"] == 1
    public = api.ok("GET", "/leaderboards/weekly", as_user=bob, params={"include_friends": "false"})
    assert public == {**weekly, "friends": None}
    assert api.ok("GET", "/leaderboards/weekly")["friends"] is None
    platform = api.client.app.state.platform
    if hasattr(platform._store, "clear_cache"):
        platform._store.clear_cache()  # the server refreshes its catalog every few minutes
    assert [g.id for g in platform.page_game_category("popular", limit=5, cursor=None).items] == [game]


def test_friends_leaderboard_includes_opponents_from_before_groups_were_recorded(api: Api):
    ann, bob = api.new_user("ann"), api.new_user("bob")
    game = api.new_game(owner=ann, allowed_player_counts=(2,))
    play(api, game, ann, bob, winner=ann)
    store = api.platform._store
    # A legacy account still has the match, but neither opponent group.
    store.put_user(replace(api.platform.get_user(bob), friend_ids=frozenset(),
                           previous_opponent_ids=frozenset(), opponent_groups_backfilled=False))
    board = api.ok("GET", "/leaderboard", as_user=bob, params={"scope": "friends"})
    assert [row["user_id"] for row in board["entries"]] == [ann, bob]


@pytest.mark.parametrize("size", [2, 4])
def test_friends_leaderboard_recovers_tournament_opponents_without_befriending_them(api: Api, size: int):
    from game_platform import tournament
    from game_platform.app_content import TournamentSettings
    from game_platform.match_timing import MatchTiming

    ann, bob, cam = [api.new_user(name) for name in ("Ann", "Bob", "Cam")]
    play(api, api.new_game(owner=bob, allowed_player_counts=(2,)), bob, cam, winner=bob)
    game_id = api.new_game(owner=ann, allowed_player_counts=(size,))
    platform = api.platform
    game = platform.get_game(game_id)
    row = tournament.new_edition(game, game.game_code, "regular", TournamentSettings(), MatchTiming(ready_seconds=0))
    pair = tournament.pairing(ann, bob)
    row["rounds"].append({"start": platform.now(), "pairs": [pair]})
    with platform._lock:
        tournament.start_match(platform, row, pair, 0)
    # The larger table fills its two spare seats with bots.
    user = platform.get_user(ann)
    assert user.previous_opponent_ids == {bob} and not user.friend_ids
    platform._store.put_user(replace(user, previous_opponent_ids=frozenset(), opponent_groups_backfilled=False))

    board = api.ok("GET", "/leaderboard", as_user=ann, params={"scope": "friends"})
    assert [entry["user_id"] for entry in board["entries"]] == [bob]
    restored = platform.get_user(ann)
    assert restored.previous_opponent_ids == {bob} and not restored.friend_ids


def test_different_games_and_friends_count_once_each(api: Api):
    ann, bob, cam, dan = [api.new_user(name) for name in ("ann", "bob", "cam", "dan")]
    for user in (ann, bob, cam, dan):
        verify(api, user)
    first = api.new_game(owner=ann, allowed_player_counts=(2,))
    second = api.new_game(owner=ann, allowed_player_counts=(2,))
    for _ in range(2):
        play(api, first, ann, bob, winner=bob)
    status = daily(api, ann)
    assert status["played_game_ids"] == [first]
    assert status["missions"][1]["progress"] == status["weekly_social"]["progress"] == 1
    play(api, second, ann, cam, winner=cam)
    status = daily(api, ann)
    assert status["played_game_ids"] == [first, second]
    assert status["missions"][1]["done"] and status["weekly_social"]["progress"] == 2
    balance = status["token_balance"]
    play(api, first, ann, dan, winner=dan)
    status = daily(api, ann)
    assert status["token_balance"] == balance + 30
    assert status["weekly_social"] == {"progress": 3, "target": 3, "reward": 30, "paid": True}


def test_weekly_social_requires_verified_moves_and_resets_on_monday():
    move = {"moves": 1}
    friends = frozenset({"a", "b"})
    state, earned = engagement.record(None, DAY, move, pays=False, friend_ids=friends)
    assert earned == 0 and not state["weekly_friends"]
    state, earned = engagement.record(state, DAY, move, friend_ids=friends)
    assert earned == 0
    state, earned = engagement.record(state, later(1), move, friend_ids=friends)
    assert earned == 0 and len(state["weekly_friends"]) == 2
    state, earned = engagement.record(state, later(6), move, friend_ids=frozenset({"b", "c"}))
    assert earned == 30 and state["social_paid"]
    assert state["points"] == state["streak"] == 0 and not state["bonus"]
    assert engagement.record(state, later(6), move, friend_ids=frozenset({"d"}))[1] == 0
    assert engagement.view(state, later(7))["weekly_social"] == {
        "progress": 0, "target": 3, "reward": 30, "paid": False}
    assert engagement.record(state, later(7), move, friend_ids=frozenset("abc"))[1] == 30


def test_previous_weekly_payout_keeps_its_amount_until_reset():
    state = engagement.roll(None, DAY)
    state.pop("social_reward")
    state.update(weekly_friends=["a", "b", "c"], social_paid=True)
    assert engagement.view(state, later(1))["weekly_social"]["reward"] == 5
    assert engagement.record(state, later(1), {"moves": 1}, friend_ids=frozenset("abc"))[1] == 0
    assert engagement.view(state, later(7))["weekly_social"]["reward"] == 30


def test_synced_computer_matches_count_but_never_pay(api: Api):
    ann = api.new_user("ann")
    verify(api, ann)
    game = api.new_game(owner=ann, allowed_player_counts=(2,))
    moves = [{"move_number": n + 1, "player_index": n % 2,
              "next_turn_player_indices": None if n == 9 else [(n + 1) % 2]} for n in range(10)]
    snapshot = {
        "id": "local-engagement-1", "game_id": game, "game_version": api.ok("GET", f"/games/{game}")["version"],
        "match_kind": "computer", "players": [{"player_index": 0, "id": "me", "kind": "human", "user_id": ann},
                                              {"player_index": 1, "id": "bot", "kind": "computer"}],
        "status": "over", "state": {}, "logicState": {}, "initialState": {}, "initialTurn": [0],
        "turn_of_player_indices": None, "outcome": {"kind": "win", "winner_indices": [0]},
        "moves": moves, "move_count": 10, "practiceSeed": 1, "created_at": "2026-01-01T00:00:00+00:00",
    }
    for _ in range(2):  # a retry adds nothing
        api.ok("POST", "/matches/single-player-sync", as_user=ann, json={"match": snapshot, "expected_revision": 0})
    status = daily(api, ann)
    assert status["played_game_ids"] == [game]
    assert [m["progress"] for m in status["missions"]] == [5, 1, 1, 0, 0] and status["token_balance"] == 0


def test_buying_freezes_and_ranking_after_placement(api: Api):
    ann, bob = api.new_user("ann", tokens=25), api.new_user("bob")
    for expected in (200, 200, 409):
        assert api.request("POST", "/users/me/daily/freeze", as_user=ann).status_code == expected
    assert daily(api, ann)["token_balance"] == 5
    assert api.request("POST", "/users/me/daily/revive", as_user=ann).status_code == 409
    game = api.new_game(owner=ann, allowed_player_counts=(2,))
    for number in range(engagement.PLACEMENT_MATCHES):
        assert api.ok("GET", f"/games/{game}/leaderboard")["entries"] == [], number
        play(api, game, ann, bob, winner=ann)
    board = api.ok("GET", f"/games/{game}/leaderboard", as_user=bob)
    assert [row["display_name"] for row in board["entries"]] == ["ann", "bob"] and board["you"]["rank"] == 2

    block = "/messenger/blocks/" + ann
    api.ok("PUT", block, as_user=bob)
    filtered = api.ok("GET", f"/games/{game}/leaderboard", as_user=bob)
    assert [row["display_name"] for row in filtered["entries"]] == ["bob"]
    assert filtered["you"]["rank"] == filtered["entries"][0]["rank"] == 1
    assert len(api.ok("GET", f"/games/{game}/leaderboard")["entries"]) == 2
    api.ok("PUT", block + "?blocked=false", as_user=bob)
    assert api.ok("GET", f"/games/{game}/leaderboard", as_user=bob) == board


def test_top_twenty_counts_visible_players_and_preserves_personal_standing():
    api = Api()
    caller = api.new_user("Caller")
    game = api.new_game(owner=caller)
    platform = api.platform
    store = platform._store
    players = [platform.create_user(display_name=f"Player {i}") for i in range(21)]
    today = platform._utc_today()
    rated, weekly = [], []
    for i, user in enumerate([*players, platform.get_user(caller)]):
        state, _ = engagement.record(None, today, {"moves": 5}, seconds=i)
        store.put_user(replace(user, daily=state, game_ratings={game: 1600 - i}, game_rated_counts={game: 5}))
        rated = engagement.ranked(rated, user.id, 1600 - i, 5)
        weekly = engagement.ranked_week(weekly, user.id, state["points"], state["seconds"])
    store.put_leaderboard(game, rated)
    store.put_leaderboard("weekly:" + engagement.week_of(today), weekly)
    store.put_user(replace(platform.get_user(caller), blocked_user_ids=frozenset({players[0].id}),
                           friend_ids=frozenset(user.id for user in players)))

    board = api.ok("GET", f"/games/{game}/leaderboard", as_user=caller)
    week = api.ok("GET", "/leaderboards/weekly", as_user=caller)
    for rows in (board["entries"], week["everyone"], week["friends"]):
        assert [row["display_name"] for row in rows] == [user.display_name for user in players[1:]]
        assert [row["rank"] for row in rows] == list(range(1, 21))
    assert board["you"]["rank"] == week["you"]["rank"] == 21


def test_weekly_friend_outside_full_site_board_outranks_inactive_friends():
    api = Api()
    caller = api.new_user("Caller")
    platform = api.platform
    store = platform._store
    peers = [platform.create_user(display_name=f"Friend {i}") for i in range(21)]
    store.put_user(replace(platform.get_user(caller), friend_ids=frozenset(user.id for user in peers)))
    # Put the only active friend last in ID order and below the storage cutoff.
    active = max(peers, key=lambda user: user.id)
    today = platform._utc_today()
    weekly = []
    for i in range(engagement.LEADERBOARD_STORED):
        other = platform.create_user(display_name=f"Other {i}")
        weekly = engagement.ranked_week(weekly, other.id, 2, i)
    store.put_leaderboard("weekly:" + engagement.week_of(today), weekly)
    platform._record_daily(active.id, {"moves": 5}, match_id="match", pays=False, game_id=api.new_game(owner=caller))

    board = api.ok("GET", "/leaderboards/weekly", as_user=caller)
    assert len(board["friends"]) == 20
    assert board["friends"][0]["display_name"] == active.display_name
    assert board["friends"][0]["points"] == 1


def test_still_revivable_longer_streak_survives_second_lapse():
    first = streak_of(10)
    first["freezes"] = 0
    # Lose ten days, start a one-day streak, then miss the following day.
    one_day, _ = engagement.record(first, later(11), {"moves": 5})
    overlapping = engagement.roll(one_day, later(13))
    assert engagement.view(overlapping, later(13))["lost_streak"] == 10
    assert engagement.revive(overlapping, later(13))["streak"] == 10
    assert engagement.view(overlapping, later(14))["lost_streak"] == 1
    assert engagement.view(overlapping, later(16))["lost_streak"] == 0


def test_eligible_play_can_pay_missions_already_completed_against_guests():
    state, earned = engagement.record(None, DAY, {
        "moves": 5, "games": 2, "people_finish": 1, "challenge_finish": 1, "computer_finish": 1,
    }, pays=False)
    assert earned == 0
    state, earned = engagement.record(state, DAY, {"people_finish": 1})
    assert earned == 1 + engagement.ALL_MISSIONS_BONUS
    assert state["points"] == 5
    assert engagement.record(state, DAY, {"people_finish": 1})[1] == 0


@pytest.mark.parametrize("storage", ["memory", "firestore"])
def test_merge_reindexes_game_and_week_and_combines_daily_progress(monkeypatch, storage):
    api = make_api(monkeypatch, storage)
    platform = api.client.app.state.platform
    store = platform._store
    if storage == "firestore":
        store.raw_put(store.collection("meta").document("account_lookups"), {"ready": True})
    source, survivor = api.new_user("source"), api.new_user("survivor")
    today = platform._utc_today()
    first, _ = engagement.record(None, today, {"moves": 3, "computer_finish": 1}, pays=False)
    second, _ = engagement.record(None, today, {"moves": 2, "people_finish": 1}, pays=False)
    for uid, state, count in [(source, first, 3), (survivor, second, 2)]:
        store.put_user(replace(store.get_user(uid), daily=state, game_ratings={"rated": 1550},
                               game_rated_counts={"rated": count}))
    api.ok("POST", f"/users/{source}/merge", as_user=source,
           json={"into_user_id": survivor, "into_password": api.passwords_by_user_id[survivor]})
    user = store.get_user(survivor)
    assert user.daily["points"] == 3 and user.daily["streak"] == 1
    assert set(user.daily["done"]) == {"moves", "computer_finish", "people_finish"}
    assert store.get_leaderboard("rated") == [{"user_id": survivor, "rating": 1550, "matches": 5}]
    board = store.get_leaderboard("weekly:" + engagement.week_of(today))
    assert [(row["user_id"], row["points"]) for row in board] == [(survivor, 3)]
