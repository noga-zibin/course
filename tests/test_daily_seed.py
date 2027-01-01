"""Daily Seed: the seeded daily challenge (daily_seed.py + the platform
integration in service.py).

The end-to-end tests play a real declarative game through GameLogic
exactly as the portal client plays a local computer match (same ctx, call
seed (practiceSeed + move_count) mod 2**32, time frozen at creation), sync
the resulting save through the real sync endpoint, and check what the
server records — including that a tampered save is rejected.
"""

import datetime as dt
import itertools
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from google.api_core.exceptions import DeadlineExceeded

from game_platform import daily_seed
from game_platform.api import create_app
from game_platform.game_logic import GameLogic
from game_platform.models import DailySeedResult, Game, GameRules
from game_platform.service import GamePlatform, InvalidRequestError
from game_platform.store import InMemoryStore

UTC = dt.timezone.utc
# 2026-06-15 16:00 UTC is noon in New York: the challenge day is 2026-06-15.
START = dt.datetime(2026, 6, 15, 16, 0, tzinfo=UTC)

RACE_CODE = """
const game = {
  newMatch(ctx) {
    return { state: { count: 0, scores: [0, 0] }, turn: [ctx.players[0].id] };
  },
  viewFor(state, playerId, ctx) {
    return { count: state.count, scores: state.scores.slice(), you: playerId };
  },
  computerMove(state, playerId, ctx) {
    return { add: 1 };
  },
  applyMove(state, playerId, move, ctx) {
    if (!move || !Number.isInteger(move.add) || move.add < 0 || move.add > 3) {
      throw new InvalidMove("add must be 0..3");
    }
    const seat = ctx.players.findIndex((p) => p.id === playerId);
    const scores = state.scores.slice();
    scores[seat] += move.add;
    const next = { count: state.count + move.add, scores };
    if (next.count >= 10) {
      if (scores[0] === scores[1]) {
        return { state: next, turn: null, outcome: { kind: "draw" } };
      }
      const winner = scores[0] > scores[1] ? ctx.players[0].id : ctx.players[1].id;
      return { state: next, turn: null, outcome: { kind: "win", winner_ids: [winner] } };
    }
    return { state: next, turn: [ctx.players[1 - seat].id] };
  },
};
"""

SCHEMAS = {"state": True, "move": True, "view": True}


class Clock:
    def __init__(self, start: dt.datetime) -> None:
        self.now = start

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += dt.timedelta(**kwargs)


def make_platform(*, seeds=(123456789,)):
    store = InMemoryStore()
    clock = Clock(START)
    seed_iter = itertools.chain(seeds, itertools.count(987654321))
    ids = itertools.count(1)
    platform = GamePlatform(
        store=store,
        clock=clock,
        new_id=lambda: f"test-id-{next(ids)}",
        new_seed=lambda: next(seed_iter),
    )
    return platform, store, clock


def add_game(store, game_id, *, counts=(2,), published=True, declarative=True):
    now = dt.datetime(2026, 1, 1, tzinfo=UTC)
    game = Game(
        id=game_id,
        version=1,
        name=game_id,
        description="test game",
        rules=GameRules(
            allowed_player_counts=counts,
            allows_leave_mid_match=True,
            allows_join_mid_match=False,
        ),
        code="",
        server_code=RACE_CODE,
        game_schemas=SCHEMAS,
        import_package={"declarative_ui": {}} if declarative else {},
        created_at=now,
        updated_at=now,
    )
    store.add_game_version(game)
    if not published:
        store.set_game_published(game_id, False)
    return game


def play_challenge(game, *, match_id, user_id, user_name, seed, human_adds):
    """Plays a local computer match exactly as the portal client does and
    returns the snapshot the client would sync."""
    logic = GameLogic(
        game.server_code,
        game_schemas=game.game_schemas,
        game_id=game.id,
        game_version=game.version,
    )
    players = [
        {"player_index": 0, "id": "local-player-0", "kind": "human",
         "user_id": user_id, "active": True, "name": user_name},
        {"player_index": 1, "id": "local-player-1", "kind": "computer",
         "user_id": None, "active": True, "name": "Computer 2"},
    ]
    ids = [player["id"] for player in players]
    created_at = dt.datetime(2026, 6, 15, 16, 5, tzinfo=UTC)

    def ctx(move_count):
        return {
            "players": [
                {"id": p["id"], "kind": p["kind"], "active": True,
                 "display_name": p["name"], "picture_url": "", "max_loss": 0}
                for p in players
            ],
            "pot": 0,
            "move_count": move_count,
        }

    def call(function, args, move_count):
        return logic.call(
            function, *args, ctx=ctx(move_count),
            seed=(seed + move_count) & 0xFFFFFFFF, now=created_at,
        )

    def indices(turn):
        return None if turn is None else [ids.index(pid) for pid in turn]

    result = call("newMatch", [], 0)
    state, turn = result["state"], result["turn"]
    initial_state = call("viewFor", [state, ids[0]], 0)
    initial_turn = indices(turn)
    moves = []
    move_count = 0
    adds = iter(human_adds)
    while turn is not None:
        seat = ids.index(turn[0])
        if players[seat]["kind"] == "computer":
            move = call("computerMove", [state, ids[seat]], move_count)
        else:
            move = {"add": next(adds)}
        result = call("applyMove", [state, ids[seat], move], move_count)
        state, turn = result["state"], result["turn"]
        move_count += 1
        frame = {
            "move_number": move_count,
            "player_index": seat,
            "new_state": call("viewFor", [state, ids[0]], move_count),
            "next_turn_player_indices": indices(turn),
        }
        if players[seat]["kind"] == "human":
            frame["move"] = move
        moves.append(frame)
    raw_outcome = result.get("outcome")
    if raw_outcome is None:
        outcome = None
    elif raw_outcome["kind"] == "win":
        outcome = {
            "kind": "win",
            "winner_indices": [ids.index(pid) for pid in raw_outcome["winner_ids"]],
        }
    else:
        outcome = {"kind": raw_outcome["kind"]}
    return {
        "id": match_id,
        "game_id": game.id,
        "game_version": game.version,
        "owner_user_id": user_id,
        "match_kind": "computer",
        "localMode": "computer",
        "players": players,
        "status": "over",
        "state": moves[-1]["new_state"] if moves else initial_state,
        "logicState": state,
        "practiceSeed": seed,
        "moves": moves,
        "initialState": initial_state,
        "initialTurn": initial_turn,
        "turn_of_player_indices": None,
        "move_count": move_count,
        "created_at": "2026-06-15T16:05:00.000Z",
        "outcome": outcome,
        "awaitingHandoff": False,
    }


def start_and_play(platform, game, user, *, human_adds):
    """Reserves the user's ranked attempt and plays it to completion."""
    start = platform.daily_seed_start(caller_id=user.id)
    snapshot = play_challenge(
        game,
        match_id=start["match_id"],
        user_id=user.id,
        user_name=user.display_name,
        seed=start["seed"],
        human_adds=human_adds,
    )
    platform.sync_single_player(caller_id=user.id, snapshot=snapshot)
    return start, snapshot


# --- Pure ranking / prize / streak logic ---------------------------------


def _result(user, kind, margin, moves, day="2026-06-15"):
    return DailySeedResult(
        date=day, user_id=user, match_id=f"m-{user}", kind=kind,
        margin=margin, moves=moves,
        recorded_at=dt.datetime(2026, 6, 15, 18, 0, tzinfo=UTC),
    )


def test_rank_results_orders_by_result_margin_then_moves():
    entries = daily_seed.rank_results(
        [
            _result("loss-low", "loss", 3, 4),
            _result("win-slow", "win", 5, 9),
            _result("draw", "draw", 99, 2),
            _result("win-fast", "win", 5, 6),
            _result("win-big", "win", 8, 12),
            _result("win-nomargin", "win", None, 3),
        ],
        prizes=False,
    )
    assert [e.result.user_id for e in entries] == [
        "win-big", "win-fast", "win-slow", "win-nomargin", "draw", "loss-low",
    ]
    assert [e.rank for e in entries] == [1, 2, 3, 4, 5, 6]


def test_rank_results_ties_share_rank_and_split_prizes():
    entries = daily_seed.rank_results(
        [
            _result("a", "win", 8, 5),
            _result("b", "win", 8, 5),
            _result("c", "win", 2, 5),
            _result("d", "loss", 0, 5),
        ],
        prizes=True,
    )
    by_user = {e.result.user_id: e for e in entries}
    assert (by_user["a"].rank, by_user["b"].rank) == (1, 1)
    assert by_user["c"].rank == 3
    assert by_user["d"].rank == 4
    # Tied firsts split the 30 + 20 of the places they occupy.
    assert by_user["a"].prize_tokens == by_user["b"].prize_tokens == 25
    assert by_user["c"].prize_tokens == 10
    assert by_user["d"].prize_tokens == 0


def test_next_streak():
    base = dict(current=3, best=5, last_day="2026-06-13")
    assert daily_seed.next_streak(day="2026-06-14", yesterday="2026-06-13", **base) == (4, 5)
    assert daily_seed.next_streak(day="2026-06-13", yesterday="2026-06-12", **base) == (3, 5)
    assert daily_seed.next_streak(day="2026-06-15", yesterday="2026-06-14", **base) == (1, 5)
    assert daily_seed.next_streak(
        current=0, best=0, last_day=None, day="2026-06-15", yesterday="2026-06-14"
    ) == (1, 1)


def test_extract_margin_shapes():
    state = {"scores": [7, 3]}
    assert daily_seed.extract_margin(state, seat_index=1, player_id="p1") == 3
    state = {"points": {"p0": 4, "p1": 9}}
    assert daily_seed.extract_margin(state, seat_index=0, player_id="p0") == 4
    state = {"players": [{"score": 2}, {"score": 6}]}
    assert daily_seed.extract_margin(state, seat_index=1, player_id="p1") == 6
    assert daily_seed.extract_margin({"board": []}, seat_index=0, player_id="p0") is None
    assert daily_seed.extract_margin(None, seat_index=0, player_id="p0") is None


def test_result_kind():
    win = {"kind": "win", "winner_indices": [1]}
    assert daily_seed.result_kind(win, seat_index=1, margins=[3, 9]) == "win"
    assert daily_seed.result_kind(win, seat_index=0, margins=[3, 9]) == "loss"
    assert daily_seed.result_kind({"kind": "draw"}, seat_index=0, margins=[5, 5]) == "draw"
    assert daily_seed.result_kind({"kind": "loss"}, seat_index=0, margins=[0, 9]) == "loss"
    finished = {"kind": "finished"}
    assert daily_seed.result_kind(finished, seat_index=0, margins=[9, 3]) == "win"
    assert daily_seed.result_kind(finished, seat_index=0, margins=[5, 5]) == "draw"
    assert daily_seed.result_kind(finished, seat_index=0, margins=[3, 9]) == "loss"
    assert daily_seed.result_kind(finished, seat_index=0, margins=[None, None]) == "draw"


# --- Day creation, pinning, rotation --------------------------------------


def test_day_is_created_once_with_pinned_game_and_seed():
    platform, store, _clock = make_platform(seeds=(0x1_0000_0007,))
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    first = platform.daily_seed_today(caller_id=user.id)
    second = platform.daily_seed_today(caller_id=user.id)
    assert first == second
    assert first["date"] == "2026-06-15"
    assert first["game_id"] == "race"
    assert first["game_version"] == game.version
    # The day seed is the injected seed reduced to a uint32.
    assert first["seed"] == 7
    assert first["status"] == "not_played"
    assert first["prize_pool_tokens"] == 60
    assert first["prizes"] == [30, 20, 10]
    assert first["participants"] == 0
    assert first["reset_at"] == "2026-06-16T00:00:00-04:00"


def test_no_eligible_game_raises():
    platform, store, _clock = make_platform()
    add_game(store, "solo", counts=(1,))
    add_game(store, "hidden", published=False)
    add_game(store, "plain", declarative=False)
    user = platform.create_user(display_name="alice")
    with pytest.raises(InvalidRequestError):
        platform.daily_seed_today(caller_id=user.id)


def test_rotation_never_repeats_within_14_days():
    platform, store, clock = make_platform(seeds=(7,))
    for index in range(15):
        add_game(store, f"game-{index:02d}")
    user = platform.create_user(display_name="alice")
    picked = []
    for _day in range(16):
        view = platform.daily_seed_today(caller_id=user.id)
        picked.append(view["game_id"])
        clock.advance(days=1)
    # Fifteen distinct games in the first fifteen days (14-day exclusion),
    # then the first game becomes eligible again on day 16.
    assert len(set(picked[:15])) == 15
    assert picked[15] == picked[0]


# --- Ranked attempts and verified results ---------------------------------


def test_start_reserves_one_ranked_attempt():
    platform, store, _clock = make_platform()
    add_game(store, "race")
    user = platform.create_user(display_name="alice")
    first = platform.daily_seed_start(caller_id=user.id)
    second = platform.daily_seed_start(caller_id=user.id)
    assert first["match_id"] == second["match_id"]
    assert first["ranked"] is True
    view = platform.daily_seed_today(caller_id=user.id)
    assert view["status"] == "started"
    assert view["attempt_match_id"] == first["match_id"]


def test_verified_results_rank_streak_and_board():
    platform, store, _clock = make_platform()
    game = add_game(store, "race")
    strong = platform.create_user(display_name="strong")
    draw = platform.create_user(display_name="draw")
    weak = platform.create_user(display_name="weak")
    start_and_play(platform, game, strong, human_adds=[3, 3, 2])
    start_and_play(platform, game, draw, human_adds=[1, 1, 1, 1, 1])
    start_and_play(platform, game, weak, human_adds=[0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    for player in (strong, draw, weak):
        status = platform.daily_status(caller_id=player.id)
        assert status["counted_today"]
        done = {mission["id"] for mission in status["missions"] if mission["done"]}
        assert "challenge_finish" in done
        assert "computer_finish" not in done

    board = platform.daily_seed_leaderboard(caller_id=strong.id, day="today")
    assert [(e["display_name"], e["kind"], e["rank"]) for e in board["entries"]] == [
        ("strong", "win", 1),
        ("draw", "draw", 2),
        ("weak", "loss", 3),
    ]
    assert board["entries"][0]["margin"] == 8
    assert board["entries"][0]["moves"] == 5
    view = platform.daily_seed_today(caller_id=strong.id)
    assert view["status"] == "ranked"
    assert view["result"]["kind"] == "win"
    assert view["participants"] == 3
    assert view["result"]["rank"] == 1
    assert view["streak"] == {"current": 1, "best": 1}
    # A used-up attempt no longer counts as ranked when started again.
    again = platform.daily_seed_start(caller_id=strong.id)
    assert again["ranked"] is False


def test_tester_daily_challenge_result_is_private_and_does_not_take_a_prize():
    platform, store, clock = make_platform()
    game = add_game(store, "race")
    tester = platform.review_player("playstore")
    player = platform.create_user(display_name="Player")
    start_and_play(platform, game, tester, human_adds=[3, 3, 2])
    start_and_play(platform, game, player, human_adds=[1, 1, 1, 1, 1])

    own_result = platform.daily_seed_today(caller_id=tester.id)
    assert own_result["result"]["kind"] == "win"
    assert own_result["result"]["rank"] is None
    assert own_result["participants"] == 1
    clock.advance(days=1)
    entry, = platform.daily_seed_leaderboard(caller_id=player.id, day="yesterday")["entries"]
    assert (entry["user_id"], entry["rank"], entry["prize_tokens"]) == (player.id, 1, 30)
    result = store.get_daily_seed_result("2026-06-15", tester.id)
    assert result is not None and result.prize_tokens == 0


@pytest.mark.parametrize(("mode", "expected"), [
    ("computer", "computer_finish"),
    ("practice", "challenge_finish"),
    ("expired", None),
    ("resigned", None),
])
def test_daily_missions_credit_finished_solo_play_once(mode, expected):
    platform, store, _clock = make_platform()
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    day = platform.daily_seed_today(caller_id=user.id)["date"]
    snapshot = play_challenge(game, match_id="practice", user_id=user.id, user_name="alice",
                              seed=7, human_adds=[1, 1, 1, 1, 1])
    if mode in ("practice", "expired", "resigned"):
        snapshot["dailySeed"] = {"date": day if mode != "expired" else "2026-06-14", "ranked": False}
    if mode == "resigned":
        snapshot.update(end_reason="player_left", outcome={"kind": "loss"})
    platform.sync_single_player(caller_id=user.id, snapshot=snapshot)
    status = platform.daily_status(caller_id=user.id)
    done = {mission["id"] for mission in status["missions"] if mission["done"]}
    assert done & {"computer_finish", "challenge_finish"} == ({expected} if expected else set())
    assert store.get_daily_seed_attempt_by_user_day(user.id, day) is None
    assert store.get_daily_seed_result(day, user.id) is None
    assert status["token_balance"] == user.token_balance
    platform.sync_single_player(caller_id=user.id, snapshot=snapshot)
    assert platform.daily_status(caller_id=user.id) == status


def test_tampered_save_syncs_but_is_rejected():
    platform, store, _clock = make_platform()
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    start = platform.daily_seed_start(caller_id=user.id)
    snapshot = play_challenge(
        game, match_id=start["match_id"], user_id=user.id,
        user_name="alice", seed=start["seed"], human_adds=[3, 3, 2],
    )
    snapshot["moves"][0]["new_state"]["count"] = 999
    match = platform.sync_single_player(caller_id=user.id, snapshot=snapshot)
    assert match.status == "over"  # the save itself is accepted
    assert store.get_daily_seed_result("2026-06-15", user.id) is None
    assert store.get_daily_seed_attempt(start["match_id"]).status == "rejected"
    view = platform.daily_seed_today(caller_id=user.id)
    assert view["status"] == "rejected"
    status = platform.daily_status(caller_id=user.id)
    assert not any(mission["done"] for mission in status["missions"] if mission["id"] == "challenge_finish")
    assert view["streak"] == {"current": 0, "best": 0}
    assert platform.daily_seed_start(caller_id=user.id)["ranked"] is False


def test_save_after_midnight_does_not_change_yesterdays_ranking():
    platform, store, clock = make_platform()
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    start = platform.daily_seed_start(caller_id=user.id)
    snapshot = play_challenge(
        game, match_id=start["match_id"], user_id=user.id,
        user_name="alice", seed=start["seed"], human_adds=[3, 3, 2],
    )

    clock.advance(days=1)
    match = platform.sync_single_player(caller_id=user.id, snapshot=snapshot)

    assert match.status == "over"
    assert store.get_daily_seed_attempt(start["match_id"]).status == "rejected"
    board = platform.daily_seed_leaderboard(caller_id=user.id, day="yesterday")
    assert board["finalized"] is True
    assert board["entries"] == []


def test_wrong_seed_is_rejected():
    platform, store, _clock = make_platform()
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    start = platform.daily_seed_start(caller_id=user.id)
    snapshot = play_challenge(
        game, match_id=start["match_id"], user_id=user.id,
        user_name="alice", seed=start["seed"] + 1, human_adds=[3, 3, 2],
    )
    platform.sync_single_player(caller_id=user.id, snapshot=snapshot)
    assert store.get_daily_seed_result("2026-06-15", user.id) is None
    assert store.get_daily_seed_attempt(start["match_id"]).status == "rejected"


def test_unreserved_match_is_never_scored():
    platform, store, _clock = make_platform()
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    platform.daily_seed_today(caller_id=user.id)  # the day exists
    snapshot = play_challenge(
        game, match_id="some-other-match", user_id=user.id,
        user_name="alice", seed=123456789, human_adds=[3, 3, 2],
    )
    platform.sync_single_player(caller_id=user.id, snapshot=snapshot)
    assert store.list_daily_seed_results("2026-06-15") == []


# --- Rollover: prizes and streaks ------------------------------------------


def test_rollover_pays_top_three_once_and_splits_ties():
    platform, store, clock = make_platform()
    game = add_game(store, "race")
    first = platform.create_user(display_name="first")
    second = platform.create_user(display_name="second")
    third = platform.create_user(display_name="third")
    # Identical winning plays tie for first; the loss takes third place.
    start_and_play(platform, game, first, human_adds=[3, 3, 2])
    start_and_play(platform, game, second, human_adds=[3, 3, 2])
    start_and_play(platform, game, third, human_adds=[0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
    balances = {
        user.id: store.get_user(user.id).token_balance
        for user in (first, second, third)
    }
    clock.advance(days=1)
    platform.daily_seed_today(caller_id=first.id)  # triggers finalization
    platform.daily_seed_today(caller_id=first.id)  # must not pay twice
    deltas = {
        user.id: store.get_user(user.id).token_balance - balances[user.id]
        for user in (first, second, third)
    }
    assert deltas == {first.id: 25, second.id: 25, third.id: 10}
    movements = [
        m for m in store.list_token_movements(limit=100)
        if m.reason == "daily_seed_prize"
    ]
    assert sorted(m.amount for m in movements) == [10, 25, 25]
    board = platform.daily_seed_leaderboard(caller_id=first.id, day="yesterday")
    assert board["finalized"] is True
    assert [e["prize_tokens"] for e in board["entries"]] == [25, 25, 10]


def test_streak_increments_then_resets_after_a_gap():
    platform, store, clock = make_platform()
    game = add_game(store, "race")
    user = platform.create_user(display_name="alice")
    start_and_play(platform, game, user, human_adds=[3, 3, 2])
    clock.advance(days=1)
    start_and_play(platform, game, user, human_adds=[3, 3, 2])
    streak = store.get_daily_seed_streak(user.id)
    assert (streak.current, streak.best) == (2, 2)
    clock.advance(days=2)  # a day is skipped
    start_and_play(platform, game, user, human_adds=[3, 3, 2])
    streak = store.get_daily_seed_streak(user.id)
    assert (streak.current, streak.best) == (1, 2)


# --- Theme preference -------------------------------------------------------


@pytest.mark.parametrize("theme", ["gamenight", "fun"])
def test_theme_update_round_trips_and_validates(theme):
    platform, _store, _clock = make_platform()
    user = platform.create_user(display_name="alice")
    assert user.theme == ""
    updated = platform.update_user(
        caller_id=user.id, user_id=user.id, theme=theme
    )
    assert updated.theme == theme
    cleared = platform.update_user(
        caller_id=user.id, user_id=user.id, theme=""
    )
    assert cleared.theme == ""
    with pytest.raises(InvalidRequestError):
        platform.update_user(caller_id=user.id, user_id=user.id, theme="bogus")


# --- HTTP surface ------------------------------------------------------------


def test_api_daily_seed_flow_and_auth():
    platform, store, _clock = make_platform()
    add_game(store, "race")
    client = TestClient(create_app(platform))
    assert client.get("/daily-seed/today").status_code == 401
    created = client.post("/users", json={"display_name": "alice"})
    assert created.status_code == 201
    body = created.json()
    headers = {"X-User-Id": body["id"], "X-User-Password": body["password"]}
    today = client.get("/daily-seed/today", headers=headers)
    assert today.status_code == 200
    payload = today.json()
    assert payload["game_id"] == "race"
    assert payload["has_cover"] is False
    assert payload["seed"] == 123456789
    assert payload["status"] == "not_played"
    stale = client.post("/daily-seed/start", headers=headers, params={"expected_date": "2000-01-01"})
    assert stale.status_code == 409
    assert client.get("/daily-seed/today", headers=headers).json()["status"] == "not_played"
    started = client.post("/daily-seed/start", headers=headers, params={"expected_date": payload["date"]})
    assert started.status_code == 200
    assert started.json()["ranked"] is True
    board = client.get(
        "/daily-seed/leaderboard", headers=headers, params={"day": "yesterday"}
    )
    assert board.status_code == 200
    assert board.json()["entries"] == []
    patched = client.patch(
        f"/users/{body['id']}", headers=headers, json={"theme": "gamenight"}
    )
    assert patched.status_code == 200
    assert patched.json()["theme"] == "gamenight"


def test_empty_catalog_omits_the_card_without_reporting_a_client_error():
    platform, _store, _clock = make_platform()
    client = TestClient(create_app(platform))
    user = client.post("/users", json={"display_name": "alice"}).json()
    headers = {"X-User-Id": user["id"], "X-User-Password": user["password"]}
    response = client.get("/daily-seed/today", headers=headers)
    assert response.status_code == 200 and response.json() is None
    assert client.post("/daily-seed/start", headers=headers).status_code == 400


@pytest.mark.parametrize("recover", [True, False])
def test_daily_seed_today_retries_a_firestore_attempt_lookup_timeout(recover):
    platform, store, _clock = make_platform()
    add_game(store, "race")
    user = platform.create_user(display_name="Player")
    headers = {"X-User-Id": user.id, "X-User-Password": user.password}
    attempts = [DeadlineExceeded("attempt lookup expired"),
                None if recover else DeadlineExceeded("attempt lookup still unavailable")]
    with patch.object(store, "get_daily_seed_attempt_by_user_day", side_effect=attempts) as lookup:
        response = TestClient(create_app(platform)).get("/daily-seed/today", headers=headers)
    assert lookup.call_count == 2
    if recover:
        assert response.status_code == 200
        assert response.json()["status"] == "not_played"
        assert response.json()["game_id"] == "race"
    else:
        assert response.status_code == 503
        assert response.headers["Retry-After"] == "1"
