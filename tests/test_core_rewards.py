"""Core bundle recreation tests: reasoned idempotent ledger, daily grant
reconciliation, match finish stats, streaks, daily challenges, leaderboards,
the avatar picker and store v1."""

import datetime as dt
from dataclasses import replace
from typing import cast

from game_platform import core_rewards
from game_platform.avatars import STORE_AVATARS, USER_AVATARS
from game_platform.models import LinkedAccount, Match, PlayerStats, Seat, User
from game_platform.service import GamePlatform
from game_platform.store import InMemoryStore, Store
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api, error

UTC = dt.timezone.utc


def _verified(platform: GamePlatform, name: str):
    user = platform.create_user(display_name=name)
    linked = LinkedAccount(kind="email", identifier=f"{name}@example.com", linked_at=user.created_at)
    platform._store.put_user(replace(user, linked_accounts=(linked,)))
    return platform.get_user(user.id)


def _finish(platform: GamePlatform, *, match_id: str, game_id: str, winner, loser,
            bet: int = 0, day: dt.datetime | None = None):
    """Save a finished two-human match through the platform finish path."""
    now = day or dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    seats = (
        Seat(player_index=0, kind="human", user_id=winner.id),
        Seat(player_index=1, kind="human", user_id=loser.id),
    )
    match = Match(
        id=match_id, game_id=game_id, owner_user_id=winner.id, game_version=1,
        status="over", seats=seats, state={"winner": winner.id},
        turn_of_player_indices=None, end_reason="finished", moves=(),
        hidden_for_user_ids=frozenset(), created_at=now, updated_at=now,
        outcome={"kind": "win", "winner_indices": [0]},
        bet_per_player=bet, token_pot=bet * 2, match_kind="multiplayer",
    )
    platform._store.put_match(replace(match, status="ongoing", end_reason=None))
    return platform._save(match)


def test_ledger_entry_id_is_deterministic():
    first = core_rewards.ledger_entry_id("u1", "match_win", "match:m1")
    assert first == core_rewards.ledger_entry_id("u1", "match_win", "match:m1")
    assert first != core_rewards.ledger_entry_id("u1", "match_win", "match:m2")
    assert len(first) == 64


def test_award_tokens_is_idempotent():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    user = _verified(platform, "alice")
    assert platform._award_tokens(user, 5, reason="match_win", source="match:m1") is True
    platform._store.put_user(replace(user, token_balance=user.token_balance + 5))
    user = platform._store.get_user(user.id)
    assert platform._award_tokens(user, 5, reason="match_win", source="match:m1") is False
    movements = [m for m in store.list_token_movements(limit=100) if m.reason == "match_win"]
    assert len(movements) == 1
    assert movements[0].source == "match:m1"
    assert movements[0].id == core_rewards.ledger_entry_id(user.id, "match_win", "match:m1")


def test_daily_grant_never_doubles_across_paths():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    user = _verified(platform, "bob")
    # The lazy verified-login grant and POST /auth/daily-login share one path:
    # claiming twice on the same day pays once, 10 tokens, cap bookkeeping intact.
    first = platform.claim_daily_login(caller_id=user.id)
    second = platform.claim_daily_login(caller_id=user.id)
    assert first.token_balance == second.token_balance == 10
    grants = [m for m in store.list_token_movements(limit=100) if m.amount > 0]
    assert len(grants) == 1


def test_finish_updates_stats_and_mints_win_and_challenge_rewards():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    alice = _verified(platform, "carol")
    bob = _verified(platform, "dave")
    _finish(platform, match_id="m1", game_id="g1", winner=alice, loser=bob)
    stats = store.get_player_stats(alice.id)
    assert (stats.wins, stats.losses, stats.matches_played) == (1, 0, 1)
    assert store.get_player_stats(bob.id).losses == 1
    # Win reward 5 plus the win-1 challenge reward 5, minted once each.
    assert store.get_user(alice.id).token_balance == 10
    assert store.get_user(alice.id).streak_count == 1
    panel = platform.daily_panel(caller_id=alice.id)
    win_challenge = next(c for c in panel["challenges"] if c["id"] == "win-1")
    assert win_challenge["completed"] is True and win_challenge["rewarded"] is True


def test_staked_match_accrues_stats_but_mints_nothing():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    alice = _verified(platform, "erin")
    bob = _verified(platform, "frank")
    _finish(platform, match_id="m2", game_id="g1", winner=alice, loser=bob, bet=10)
    assert store.get_player_stats(alice.id).wins == 1
    assert store.get_user(alice.id).token_balance == 0
    # Win 5 plus challenge 5 are deferred, not minted.
    assert store.get_user(alice.id).unminted_reward_tokens == 10
    assert not platform.leaderboard(metric="tokens")["entries"]


def test_guest_rewards_backfill_on_verification():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    guest = platform.create_user(display_name="guest")
    other = _verified(platform, "gina")
    _finish(platform, match_id="m3", game_id="g1", winner=guest, loser=other)
    saved_guest = store.get_user(guest.id)
    assert saved_guest.token_balance == 0
    assert saved_guest.unminted_reward_tokens == 10
    linked = LinkedAccount(kind="email", identifier="guest@example.com", linked_at=saved_guest.created_at)
    store.put_user(replace(saved_guest, linked_accounts=(linked,)))
    granted = platform.claim_daily_login(caller_id=guest.id)
    # Backfilled 10 plus the first verified daily grant of 10.
    assert granted.token_balance == 20
    assert granted.unminted_reward_tokens == 0
    again = platform.claim_daily_login(caller_id=guest.id)
    assert again.token_balance == 20


def test_play_three_different_games_challenge():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    alice = _verified(platform, "heidi")
    bob = _verified(platform, "ivan")
    for index, game_id in enumerate(("g1", "g2", "g3")):
        _finish(platform, match_id=f"mp{index}", game_id=game_id, winner=bob, loser=alice)
    panel = platform.daily_panel(caller_id=alice.id)
    challenge = next(c for c in panel["challenges"] if c["id"] == "play-3-games")
    assert challenge["progress"] == 3 and challenge["completed"] is True


def test_streak_spans_new_york_days_and_completes_keep_streak():
    store = InMemoryStore()
    moments = [dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)]
    platform = GamePlatform(store=store, clock=lambda: moments[0])
    alice = _verified(platform, "judy")
    bob = _verified(platform, "kyle")
    _finish(platform, match_id="s1", game_id="g1", winner=alice, loser=bob, day=moments[0])
    moments[0] = dt.datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
    _finish(platform, match_id="s2", game_id="g1", winner=alice, loser=bob, day=moments[0])
    saved = store.get_user(alice.id)
    assert saved.streak_count == 2 and saved.streak_best == 2
    assert saved.streak_last_play_day == core_rewards.day_ny(moments[0])
    panel = platform.daily_panel(caller_id=alice.id)
    assert panel["streak"]["count"] == 2
    keep = next(c for c in panel["challenges"] if c["id"] == "keep-streak")
    assert keep["completed"] is True
    # Both players earn the streak reward. Only Alice earns the two wins and daily win challenges.
    for period in ("all", "monthly", "weekly"):
        entries = platform.leaderboard(period=period, metric="tokens")["entries"]
        assert [(row["user_id"], row["tokens_earned"]) for row in entries] == [(alice.id, 25), (bob.id, 5)]


def test_single_human_match_is_not_competitive():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    alice = _verified(platform, "liam")
    now = dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    match = Match(
        id="solo1", game_id="g1", owner_user_id=alice.id, game_version=1,
        status="over", seats=(Seat(player_index=0, kind="human", user_id=alice.id),
                              Seat(player_index=1, kind="computer", user_id=None)),
        state={"winner": alice.id}, turn_of_player_indices=None,
        end_reason="finished", moves=(), hidden_for_user_ids=frozenset(),
        created_at=now, updated_at=now, match_kind="computer",
    )
    platform._store.put_match(replace(match, status="ongoing", end_reason=None))
    platform._save(match)
    assert store.get_player_stats(alice.id) is None


def test_leaderboard_global_and_friends_via_api():
    api = Api()
    alice = api.new_user("alice")
    bob = api.new_user("bob")
    carol = api.new_user("carol")
    store = api.platform._store
    store.put_player_stats(PlayerStats(user_id=alice, wins=3, losses=1, matches_played=4))
    store.put_player_stats(PlayerStats(user_id=bob, wins=5, losses=0, matches_played=5))
    store.put_player_stats(PlayerStats(user_id=carol, wins=1, losses=2, matches_played=3))
    board = api.ok("GET", "/leaderboard", as_user=alice)
    assert [row["user_id"] for row in board["entries"]] == [bob, alice, carol]
    # Friends scope: only the caller until a co-participant match links them.
    friends = api.ok("GET", "/leaderboard", as_user=alice, params={"scope": "friends"})
    assert [row["user_id"] for row in friends["entries"]] == [alice]
    now = dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    store.put_match(Match(
        id="link1", game_id="g1", owner_user_id=alice, game_version=1,
        status="over", seats=(Seat(player_index=0, kind="human", user_id=alice),
                              Seat(player_index=1, kind="human", user_id=bob)),
        state={}, turn_of_player_indices=None, end_reason="finished", moves=(),
        hidden_for_user_ids=frozenset(), created_at=now, updated_at=now,
        match_kind="multiplayer"))
    friends = api.ok("GET", "/leaderboard", as_user=alice, params={"scope": "friends"})
    assert [row["user_id"] for row in friends["entries"]] == [bob, alice]


def test_query_leaderboard_orders_before_limiting_and_includes_old_scores():
    store = query_store("ranked_players")
    api = Api(store=cast(Store, store))
    try:
        caller = api.new_user("Leader")
        with store.atomic():
            for index in range(115):
                store.put_user(replace(api.platform.get_user(caller), id=f"p{index:03}", user_code=""))
                store.put_player_stats(PlayerStats(user_id=f"p{index:03}", wins=index // 3,
                                                   draws=index % 3, losses=index % 2, tokens_earned=115-index))
            # Original documents contained the score only inside the JSON payload.
            store._put("player_stats", caller, PlayerStats(user_id=caller, wins=100))
        store.ensure_player_ranks()
        store.ensure_player_ranks()
        before = store.client.reads
        ranked = store.list_player_stats(limit=20)
        assert store.client.reads - before == 20
        expected = sorted(range(115), key=lambda i: (-(i // 3), -(i % 3), i))
        ids = [caller, *(f"p{i:03}" for i in expected[:19])]
        assert [row.user_id for row in ranked] == ids
        assert [row["user_id"] for row in api.ok("GET", "/leaderboard")["entries"]] == ids
        friends = api.ok("GET", "/leaderboard", as_user=caller, params={"scope": "friends"})
        assert [row["user_id"] for row in friends["entries"]] == [caller]
        store.put_user(replace(api.platform.get_user(caller), friend_ids=frozenset({"p001", "p000"})))
        friends = api.ok("GET", "/leaderboard", as_user=caller, params={"scope": "friends"})
        assert [row["user_id"] for row in friends["entries"]] == [caller, "p001"]  # p000 has no results
        tokens = api.ok("GET", "/leaderboard", params={"metric": "tokens"})
        assert [row["user_id"] for row in tokens["entries"]] == [f"p{i:03}" for i in range(20)]
        store.put_player_stats(PlayerStats(user_id="p000", wins=101))
        assert store.list_player_stats(limit=1)[0].user_id == "p000"
    finally:
        api.client.close()
        store.close()


def test_friends_leaderboard_checks_ranked_referrals_in_a_large_user_directory():
    store = query_store("friends_leaderboard")
    api = Api(store=store)
    try:
        caller = api.new_user("Inviter")
        referral = api.new_user("Referred player")
        unrelated = api.new_user("Unrelated player")
        store.put_user(replace(store.get_user(referral), invited_by_user_id=caller))
        store.put_player_stats(PlayerStats(user_id=caller, wins=1))
        store.put_player_stats(PlayerStats(user_id=referral, wins=2))
        store.put_player_stats(PlayerStats(user_id=unrelated, wins=3))
        now = dt.datetime(2026, 12, 9, tzinfo=UTC)
        with store.atomic():
            for index in range(100):
                store.put_user(User(id=f"unranked-{index}", display_name="Unranked",
                                    password="fixture", created_at=now, updated_at=now))

        board = api.ok("GET", "/leaderboard", as_user=caller, params={"scope": "friends"})
        assert [row["user_id"] for row in board["entries"]] == [referral, caller]
    finally:
        api.client.close()
        store.close()


def test_calendar_boards_roll_independently_and_count_multiplayer_ties():
    store = InMemoryStore()
    now = dt.datetime(2026, 12, 27, 23, 59, tzinfo=UTC)
    platform = GamePlatform(store=store, clock=lambda: now)
    alice, bob = _verified(platform, "first"), _verified(platform, "second")
    _finish(platform, match_id="sun", game_id="g", winner=alice, loser=bob, day=now)
    assert platform.my_record(caller_id=alice.id)["weekly"]["tokens_earned"] == 10
    now += dt.timedelta(minutes=1)
    assert platform.my_record(caller_id=alice.id)["weekly"] is None
    assert not platform.leaderboard(period="weekly")["entries"]
    assert not platform.leaderboard(period="weekly", metric="tokens")["entries"]
    mon = _finish(platform, match_id="mon", game_id="g", winner=bob, loser=alice, day=now)
    tied = replace(mon, id="tie", state={"winner": -1}, outcome={"kind": "draw"}, invite_code=None)
    store.put_match(replace(tied, status="ongoing", end_reason=None))
    platform._save(tied)
    finished = store.get_match(tied.id)
    assert finished is not None
    platform._save(finished)
    rows = platform.leaderboard(period="weekly")["entries"]
    assert [(r["user_id"], r["wins"], r["draws"], r["losses"]) for r in rows] == [
        (bob.id, 1, 1, 0), (alice.id, 0, 1, 1)]
    assert all(row["matches_played"] == 3 for row in platform.leaderboard(period="monthly")["entries"])
    now = dt.datetime(2027, 1, 1, tzinfo=UTC)
    assert not platform.leaderboard(period="monthly")["entries"]
    assert not platform.leaderboard(period="monthly", metric="tokens")["entries"]
    assert platform.leaderboard(period="weekly")["entries"] == rows
    assert platform.leaderboard(period="weekly", metric="tokens")["entries"][0]["user_id"] == bob.id
    assert all(row["matches_played"] == 3 for row in platform.leaderboard()["entries"])


def test_snapshot_rank_backfill_excludes_deferred_wallet_payouts_like_live_scoring():
    store = InMemoryStore()
    now = dt.datetime(2026, 12, 9, 15, tzinfo=UTC)
    platform = GamePlatform(store=store, clock=lambda: now)
    guest = platform.create_user(display_name="Guest")
    opponent = _verified(platform, "opponent")
    _finish(platform, match_id="guest-win", game_id="g", winner=guest, loser=opponent, day=now)
    _link(platform, guest.id)
    assert platform.claim_daily_login(caller_id=guest.id).token_balance == 20
    platform.claim_pass_tier(caller_id=guest.id, tier_id="first-match")
    _finish(platform, match_id="verified-win", game_id="g", winner=opponent, loser=guest, day=now)

    snapshot = store.snapshot()
    legacy = tuple(replace(row, weekly=None, monthly=None) for row in snapshot.player_stats)
    restored = GamePlatform(store=InMemoryStore.of_snapshot(replace(snapshot, player_stats=legacy)), clock=lambda: now)
    for period in ("weekly", "monthly"):
        live = platform.leaderboard(period=period, metric="tokens")
        assert [(row["user_id"], row["tokens_earned"]) for row in live["entries"]] == [
            (opponent.id, 10), (guest.id, 5)]
        assert restored.leaderboard(period=period, metric="tokens") == live


def test_query_rank_backfill_uses_completion_time_after_a_result_is_hidden():
    store = query_store("hidden_result")
    now = dt.datetime(2026, 12, 27, 23, 59, tzinfo=UTC)
    platform = GamePlatform(store=cast(Store, store), clock=lambda: now)
    try:
        alice, bob = _verified(platform, "alice"), _verified(platform, "bob")
        old = _finish(platform, match_id="sun", game_id="g", winner=alice, loser=bob, day=now)
        now += dt.timedelta(minutes=2)
        platform._save(replace(old, hidden_for_user_ids=frozenset({bob.id})))
        _finish(platform, match_id="mon", game_id="g", winner=bob, loser=alice, day=now)
        live = {period: platform.leaderboard(period=period) for period in ("weekly", "monthly")}
        assert [(row["user_id"], row["wins"], row["losses"]) for row in live["weekly"]["entries"]] == [
            (bob.id, 1, 0), (alice.id, 0, 1)]
        assert [row["matches_played"] for row in live["monthly"]["entries"]] == [2, 2]
        for player in (alice, bob):
            stats = store.get_player_stats(player.id)
            assert stats is not None
            store._put("player_stats", player.id, replace(stats, weekly=None, monthly=None))
        store.ensure_player_ranks(now.date())
        for period, expected in live.items():
            assert platform.leaderboard(period=period) == expected
    finally:
        store.close()


def test_query_backfill_uses_finished_matches_and_pending_or_flushed_rewards_once():
    store = query_store("period_backfill")
    now = dt.datetime(2026, 12, 9, 15, tzinfo=UTC)
    platform = GamePlatform(store=cast(Store, store), clock=lambda: now)
    try:
        alice, bob = _verified(platform, "one"), _verified(platform, "two")
        _finish(platform, match_id="played", game_id="g", winner=alice, loser=bob, day=now)
        store.flush_token_movements(limit=1)
        for player in (alice, bob):
            stats = store.get_player_stats(player.id)
            assert stats is not None
            store._put("player_stats", player.id, replace(stats, weekly=None, monthly=None),
                       leaderboard_order="legacy")
        store.ensure_player_ranks(now.date())
        store.ensure_player_ranks(now.date())
        for period in ("all", "monthly", "weekly"):
            rows = platform.leaderboard(period=period, metric="tokens")["entries"]
            assert [(row["user_id"], row["tokens_earned"]) for row in rows] == [(alice.id, 10)]
            rows = platform.leaderboard(period=period)["entries"]
            assert [(row["wins"], row["losses"]) for row in rows] == [(1, 0), (0, 1)]
    finally:
        store.close()


def test_daily_panel_endpoint_shape():
    api = Api()
    alice = api.new_user("alice")
    panel = api.ok("GET", "/me/daily-panel", as_user=alice)
    assert panel["token_balance"] == 0
    assert {c["id"] for c in panel["challenges"]} == {"win-1", "play-3-games", "keep-streak"}
    assert panel["streak"]["count"] == 0


def test_finish_accrues_per_game_breakdown():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    alice = _verified(platform, "alice")
    bob = _verified(platform, "bob")
    _finish(platform, match_id="pg1", game_id="tic-tac-toe", winner=alice, loser=bob)
    _finish(platform, match_id="pg2", game_id="tic-tac-toe", winner=alice, loser=bob)
    _finish(platform, match_id="pg3", game_id="fixture-b", winner=bob, loser=alice)
    alice_stats = store.get_player_stats(alice.id)
    assert (alice_stats.wins, alice_stats.losses, alice_stats.matches_played) == (2, 1, 3)
    assert [(row.game_id, row.wins, row.losses, row.draws) for row in alice_stats.per_game] == [
        ("fixture-b", 0, 1, 0),
        ("tic-tac-toe", 2, 0, 0),
    ]
    bob_stats = store.get_player_stats(bob.id)
    assert [(row.game_id, row.wins, row.losses, row.draws) for row in bob_stats.per_game] == [
        ("fixture-b", 1, 0, 0),
        ("tic-tac-toe", 0, 2, 0),
    ]


def test_my_record_endpoint_shape():
    api = Api()
    alice = api.new_user("alice")
    bob = api.new_user("bob")
    platform = api.platform
    store = platform._store
    alice_user = store.get_user(alice)
    bob_user = store.get_user(bob)
    _finish(platform, match_id="rec1", game_id="tic-tac-toe", winner=alice_user, loser=bob_user)
    _finish(platform, match_id="rec2", game_id="tic-tac-toe", winner=alice_user, loser=bob_user)
    _finish(platform, match_id="rec3", game_id="fixture-b", winner=bob_user, loser=alice_user)
    record = api.ok("GET", "/me/record", as_user=alice)
    assert record["user_id"] == alice
    assert record["display_name"] == "alice"
    assert (record["wins"], record["losses"], record["draws"], record["matches_played"]) == (2, 1, 0, 3)
    assert record["win_rate"] == 2 / 3
    assert record["streak"]["count"] == 1
    assert record["last_played_at"] is not None
    assert record["played_games"] == [
        {"game_id": "tic-tac-toe", "wins": 2, "losses": 0, "draws": 0, "matches": 2},
        {"game_id": "fixture-b", "wins": 0, "losses": 1, "draws": 0, "matches": 1},
    ]


def test_my_record_for_new_player_is_zeroed():
    api = Api()
    alice = api.new_user("alice")
    record = api.ok("GET", "/me/record", as_user=alice)
    assert (record["wins"], record["losses"], record["draws"], record["matches_played"]) == (0, 0, 0, 0)
    assert record["win_rate"] is None
    assert record["played_games"] == []
    assert record["streak"] == {"count": 0, "best": 0, "last_play_day": None}
    assert record["last_played_at"] is None


def test_player_stats_adapter_reads_records_without_per_game():
    import json

    from game_platform.query_store import ADAPTERS

    old_shape = {"user_id": "u1", "wins": 2, "losses": 1, "draws": 0,
                 "matches_played": 3, "tokens_earned": 5,
                 "played_game_ids": ["tic-tac-toe"], "last_played_at": None}
    stats = ADAPTERS["player_stats"].validate_json(json.dumps(old_shape))
    assert stats.per_game == ()
    assert (stats.wins, stats.losses, stats.matches_played) == (2, 1, 3)


def test_store_catalog_and_idempotent_purchase():
    api = Api()
    alice = api.new_user("alice", tokens=100)
    catalog = api.ok("GET", "/store/catalog", as_user=alice)
    avatars = [item for item in catalog["items"] if item["kind"] == "avatar"]
    frames = [item for item in catalog["items"] if item["kind"] == "frame"]
    assert avatars and all(item["price"] == 25 for item in avatars)
    assert len(frames) == 4
    item = avatars[0]
    bought = api.ok("POST", "/store/purchase", as_user=alice,
                    json={"item_id": item["id"], "idempotency_key": "order-1"})
    assert bought["token_balance"] == 75
    replay = api.ok("POST", "/store/purchase", as_user=alice,
                    json={"item_id": item["id"], "idempotency_key": "order-1"})
    assert replay["token_balance"] == 75
    store = api.platform._store
    charges = [m for m in store.list_token_movements(limit=100) if m.reason == "store_purchase"]
    assert len(charges) == 1 and charges[0].amount == -25


def test_store_purchase_needs_balance():
    api = Api()
    alice = api.new_user("alice")
    catalog = api.ok("GET", "/store/catalog", as_user=alice)
    response = api.request("POST", "/store/purchase", as_user=alice,
                           json={"item_id": catalog["items"][0]["id"], "idempotency_key": "k1"})
    assert error(response)[0] == 409


def test_avatar_picker_allow_list_and_persistence():
    api = Api()
    alice = api.new_user("alice")
    panel = api.ok("GET", "/me/avatar", as_user=alice)
    assert panel["picture_url"] in USER_AVATARS
    choice = USER_AVATARS[0]
    updated = api.ok("POST", "/me/avatar", as_user=alice, json={"picture_url": choice})
    assert updated["picture_url"] == choice
    rejected = api.request("POST", "/me/avatar", as_user=alice,
                           json={"picture_url": "https://example.com/photo.png"})
    assert error(rejected)[0] == 400
    # The choice survives a restart: the startup backfill must not overwrite it.
    GamePlatform(store=api.platform._store)
    assert api.platform._store.get_user(alice).picture_url == choice


def test_store_avatar_requires_ownership():
    api = Api()
    alice = api.new_user("alice", tokens=100)
    store_picture = STORE_AVATARS[0]
    rejected = api.request("POST", "/me/avatar", as_user=alice, json={"picture_url": store_picture})
    assert error(rejected)[0] == 409
    catalog = api.ok("GET", "/store/catalog", as_user=alice)
    item = next(i for i in catalog["items"] if i["picture"] == store_picture)
    api.ok("POST", "/store/purchase", as_user=alice,
           json={"item_id": item["id"], "idempotency_key": "buy-avatar"})
    updated = api.ok("POST", "/me/avatar", as_user=alice, json={"picture_url": store_picture})
    assert updated["picture_url"] == store_picture


def test_update_user_rejects_non_catalog_picture():
    api = Api()
    alice = api.new_user("alice")
    response = api.request("PATCH", f"/users/{alice}", as_user=alice,
                           json={"picture_url": "https://example.com/x.png"})
    assert error(response)[0] == 400


def test_snapshot_round_trip_keeps_stats_and_progress():
    store = InMemoryStore()
    # Pin the platform clock to the match day used by _finish: challenge
    # progress is recorded under the clock day, and this test queries the
    # 2026-12-09 rows explicitly. With the real clock the test fails on any
    # later date (verified failing on the unmerged core branch on 2026-12-10).
    platform = GamePlatform(store=store, clock=lambda: dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC))
    alice = _verified(platform, "mona")
    bob = _verified(platform, "noah")
    _finish(platform, match_id="snap1", game_id="g1", winner=alice, loser=bob)
    restored = InMemoryStore.of_snapshot(store.snapshot())
    assert restored.get_player_stats(alice.id).wins == 1
    rows = restored.list_daily_challenge_progress(user_id=alice.id, day=core_rewards.day_ny(dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)))
    assert any(row.challenge_id == "win-1" and row.completed for row in rows)
    assert restored.get_user(alice.id).streak_count == 1


def test_my_record_includes_daily_and_pass():
    api = Api()
    alice = api.new_user("alice")
    record = api.ok("GET", "/me/record", as_user=alice)
    assert record["daily"]["streak"] == 0
    assert record["daily"]["freezes"] == 0
    assert record["daily"]["freeze_price"] == 10
    assert record["daily"]["revive_price"] == 30
    assert {mission["id"] for mission in record["daily"]["missions"]} == {
        "moves", "games", "computer_finish", "people_finish", "challenge_finish"}
    assert record["pass"]["total"] == 13
    assert record["pass"]["claimed"] == 0
    first = record["pass"]["tiers"][0]
    assert first["id"] == "first-match"
    assert first["progress"] == 0 and first["done"] is False and first["claimed"] is False
    assert first["reward_name"] == "+5 tokens"
    assert record["pass"]["tiers"][-1]["id"] == "fifty-wins"
    assert record["pass"]["tiers"][-1]["reward_name"] == "Platinum frame"


def test_pass_progress_from_accrued_stats():
    from game_platform.models import PlayerStats

    stats = PlayerStats(user_id="u1", wins=5, losses=2, matches_played=7,
                        played_game_ids=("tic-tac-toe", "fixture-b", "fixture-c"))
    states = {row.id: row for row in core_rewards.pass_tier_states(stats, streak_best=3)}
    assert states["first-match"].progress == 1 and states["first-match"].done is True
    assert states["five-wins"].progress == 5 and states["five-wins"].done is True
    assert states["ten-wins"].progress == 5 and states["ten-wins"].done is False
    assert states["three-games"].done is True
    assert states["five-games"].progress == 3 and states["five-games"].done is False
    assert states["three-day-streak"].done is True
    assert states["seven-day-streak"].done is False
    # A claimed tier still shows its progress; only the flag changes.
    claimed = replace(stats, claimed_pass_tiers=("first-match",))
    again = {row.id: row for row in core_rewards.pass_tier_states(claimed, streak_best=3)}
    assert again["first-match"].claimed is True and again["first-match"].done is True


def _link(platform: GamePlatform, user_id: str):
    """Link an email to an Api-created guest, so rewards mint instead of deferring."""
    user = platform._store.get_user(user_id)
    linked = LinkedAccount(kind="email", identifier=f"{user.display_name}@example.com", linked_at=user.created_at)
    platform._store.put_user(replace(user, linked_accounts=(linked,)))
    return platform._store.get_user(user_id)


def test_pass_claim_pays_tokens_once():
    api = Api()
    alice = api.new_user("alice")
    bob = api.new_user("bob")
    platform = api.platform
    _link(platform, alice)
    _finish(platform, match_id="pc1", game_id="tic-tac-toe",
            winner=platform._store.get_user(alice), loser=platform._store.get_user(bob))
    # Win 5 plus the win-1 challenge 5 are already minted.
    assert platform._store.get_user(alice).token_balance == 10
    record = api.ok("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "first-match"})
    assert platform._store.get_user(alice).token_balance == 15
    assert record["tokens_earned"] == 15
    assert record["pass"]["claimed"] == 1
    tier = next(t for t in record["pass"]["tiers"] if t["id"] == "first-match")
    assert tier["claimed"] is True
    replay = api.ok("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "first-match"})
    assert platform._store.get_user(alice).token_balance == 15
    assert replay["pass"]["claimed"] == 1
    store = platform._store
    rewards = [m for m in store.list_token_movements(limit=100) if m.reason == "pass_reward"]
    assert len(rewards) == 1 and rewards[0].amount == 5


def test_pass_claim_before_done_is_conflict():
    api = Api()
    alice = api.new_user("alice")
    response = api.request("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "five-wins"})
    assert error(response)[0] == 409
    response = api.request("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "no-such-tier"})
    assert error(response)[0] == 404


def test_pass_claim_frame_grants_ownership():
    api = Api()
    alice = api.new_user("alice")
    bob = api.new_user("bob")
    platform = api.platform
    _link(platform, alice)
    for index in range(10):
        _finish(platform, match_id=f"pf{index}", game_id="tic-tac-toe",
                winner=platform._store.get_user(alice), loser=platform._store.get_user(bob))
    before = platform._store.get_user(alice).token_balance
    assert before == 55  # 10 wins of 5, plus the win-1 challenge 5.
    record = api.ok("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "ten-wins"})
    user = platform._store.get_user(alice)
    assert user.token_balance == before  # the frame is free, not bought.
    assert "frame-bronze" in user.owned_store_item_ids
    assert "frame-bronze" in user.owned_cosmetic_ids
    tier = next(t for t in record["pass"]["tiers"] if t["id"] == "ten-wins")
    assert tier["claimed"] is True and tier["reward_name"] == "Bronze frame"


def test_pass_claim_duplicate_item_pays_its_price():
    api = Api()
    alice = api.new_user("alice", tokens=100)
    bob = api.new_user("bob")
    platform = api.platform
    _link(platform, alice)
    api.ok("POST", "/store/purchase", as_user=alice,
           json={"item_id": "frame-bronze", "idempotency_key": "buy-bronze"})
    for index in range(10):
        _finish(platform, match_id=f"pd{index}", game_id="tic-tac-toe",
                winner=platform._store.get_user(alice), loser=platform._store.get_user(bob))
    balance = platform._store.get_user(alice).token_balance
    assert balance == 100 - 20 + 50 + 5
    api.ok("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "ten-wins"})
    # Already owned: the claim pays the frame's 20-token price instead.
    assert platform._store.get_user(alice).token_balance == balance + 20
    user = platform._store.get_user(alice)
    assert user.owned_store_item_ids.count("frame-bronze") == 1


def test_credit_receipt_combines_deferred_and_daily_tokens_only_when_paid():
    api = Api()
    alice = api.new_user("alice")
    store = api.platform._store
    store.put_user(replace(api.platform.get_user(alice), daily={"best": 14}))
    deferred = api.request("POST", "/me/pass/claim", as_user=alice, json={"tier_id": "fourteen-day-streak"})
    assert deferred.is_success and "X-BuildPlay-Tokens-Credited" not in deferred.headers
    _link(api.platform, alice)
    received = api.request("POST", "/auth/daily-login", as_user=alice)
    assert received.json()["token_balance"] == received.json()["token_credit_total"] == 90
    assert received.headers["X-BuildPlay-Tokens-Credited"] == "90"
    assert received.headers["X-BuildPlay-Token-Credit-Total"] == "90"
    replay = api.request("POST", "/auth/daily-login", as_user=alice)
    assert replay.is_success and "X-BuildPlay-Tokens-Credited" not in replay.headers


def test_streak_milestones_pay_once_at_each_daily_best():
    api = Api()
    alice = api.new_user("alice")
    store = api.platform._store
    _link(api.platform, alice)
    balance = 0
    for days, tokens in ((3, 20), (7, 40), (14, 80), (30, 160)):
        # A previous best qualifies even after the daily streak has ended.
        store.put_user(replace(api.platform.get_user(alice), daily={"best": days}))
        record = api.ok("GET", "/me/record", as_user=alice)
        streaks = [tier for tier in record["pass"]["tiers"] if "streak" in tier["id"]]
        assert [tier["target"] for tier in streaks] == [3, 7, 14, 30]
        assert all(tier["done"] == (tier["target"] <= days) for tier in streaks)
        tier = next(t for t in streaks if t["target"] == days)
        assert tier["progress"] == days and not tier["claimed"]
        assert tier["reward_tokens"] == tokens and not tier["reward_item_id"]
        assert tier["reward_name"] == f"+{tokens} tokens"
        balance += tokens
        for credited in (str(tokens), None):
            receipt = api.request("POST", "/me/pass/claim", as_user=alice, json={"tier_id": tier["id"]})
            assert receipt.is_success and receipt.headers.get("X-BuildPlay-Tokens-Credited") == credited
            record = receipt.json()
            assert api.platform.get_user(alice).token_balance == record["tokens_earned"] == balance
            assert next(t for t in record["pass"]["tiers"] if t["id"] == tier["id"])["claimed"]


def test_winner_derivation_matches_result_out_logic():
    now = dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    match = Match(
        id="w1", game_id="g1", owner_user_id="u1", game_version=1, status="over",
        seats=(Seat(player_index=0, kind="human", user_id="u1"),
               Seat(player_index=1, kind="human", user_id="u2")),
        state={"winner": "u2"}, turn_of_player_indices=None, end_reason="finished",
        moves=(), hidden_for_user_ids=frozenset(), created_at=now, updated_at=now)
    assert core_rewards.winner_seat_indices(match) == (1,)
    assert core_rewards.is_competitive_finish(match) is True


def test_ten_games_pass_grants_capybara_once_and_can_be_worn():
    api = Api()
    alice = api.new_user('Capybara collector')
    platform = api.platform
    platform._store.put_player_stats(PlayerStats(user_id=alice, played_game_ids=tuple(f'fixture-{i}' for i in range(10))))
    before = platform._store.get_user(alice).token_balance
    record = api.ok('POST', '/me/pass/claim', as_user=alice, json={'tier_id': 'ten-games'})
    tier = next(t for t in record['pass']['tiers'] if t['id'] == 'ten-games')
    assert tier['reward_name'] == 'Capybara'
    assert tier['reward_item_id'] == 'avatar-animal-capybara'
    assert tier['claimed'] is True
    user = platform._store.get_user(alice)
    assert user.token_balance == before
    assert 'avatar-animal-capybara' in user.owned_cosmetic_ids
    api.ok('POST', '/me/pass/claim', as_user=alice, json={'tier_id': 'ten-games'})
    assert platform._store.get_user(alice).owned_cosmetic_ids.count('avatar-animal-capybara') == 1
    api.ok('PUT', '/users/me/equipped/avatar-animal-capybara', as_user=alice)
    assert api.ok('GET', f'/users/{alice}')['picture_url'] == '/static/avatars/shop/capybara.png'


def test_rankings_use_the_visible_avatar_and_do_not_expose_the_original_picture():
    api = Api()
    player = api.new_user("Collector")
    store = api.platform._store
    avatar = "avatar-animal-capybara"
    user = store.get_user(player)
    store.put_user(replace(user, owned_cosmetic_ids=(avatar,), equipped_cosmetic_ids=(avatar,)))
    game = api.new_game(owner=player)
    store.put_player_stats(PlayerStats(user_id=player, wins=1, matches_played=1))
    store.put_leaderboard(game, [{"user_id": player, "rating": 1350, "matches": 5}])
    for path, key in (("/leaderboard", "entries"),
                      (f"/games/{game}/leaderboard", "entries")):
        entry, = api.ok("GET", path)[key]
        assert entry["picture_url"] == "/static/avatars/shop/capybara.png"
        assert "original_picture_url" not in entry
    assert api.ok("GET", f"/users/{player}", as_user=player)["original_picture_url"] == user.picture_url


def test_legacy_tester_rows_do_not_take_public_leaderboard_places():
    api = Api()
    player = api.new_user("Player")
    tester = api.platform.review_player("codex40")
    store = api.platform._store
    user = api.platform.get_user(player)
    store.put_user(replace(user, friend_ids=frozenset({tester.id})))
    game = api.new_game(owner=player)
    store.put_player_stats(PlayerStats(user_id=tester.id, wins=100))
    store.put_player_stats(PlayerStats(user_id=player, wins=1))
    store.put_leaderboard(game, [
        {"user_id": tester.id, "rating": 1700, "matches": 10},
        {"user_id": player, "rating": 1400, "matches": 5},
    ])

    for scope in ("global", "friends"):
        board = api.ok("GET", "/leaderboard", as_user=player, params={"scope": scope})
        assert [row["user_id"] for row in board["entries"]] == [player]
    board = api.ok("GET", f"/games/{game}/leaderboard", as_user=player)
    assert board["you"]["rank"] == 1
    assert [row["display_name"] for row in board["entries"]] == ["Player"]


def test_test_creators_earn_audience_without_public_rankings():
    from game_platform.engagement import PLACEMENT_MATCHES

    store = InMemoryStore()
    api = Api(store=store)
    platform = api.platform
    creator = platform.review_player("codex39")
    player = platform.review_player("codex40")
    game = api.new_game(owner=creator.id, allowed_player_counts=(2,))
    store._set_game_creator(game, creator.id)
    store.put_user(replace(creator, created_game_ids=(game,),
                           game_rated_counts={game: PLACEMENT_MATCHES - 1}))
    store.put_user(replace(player, game_rated_counts={game: PLACEMENT_MATCHES - 2}))

    _finish(platform, match_id="before-placement", game_id=game, winner=creator, loser=player)
    badges = {b["id"]: b for b in platform.my_record(caller_id=creator.id)["badges"]}
    assert not badges["audience"]["done"]

    _finish(platform, match_id="after-placement", game_id=game, winner=creator, loser=player)
    badges = {b["id"]: b for b in platform.my_record(caller_id=creator.id)["badges"]}
    assert badges["audience"]["done"] and badges["audience"]["earned_on"]
    assert store.get_leaderboard(game) == []


def test_badges_are_earned_before_claim_and_only_earned_badges_can_be_featured():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    platform = api.platform
    player = replace(platform._store.get_user(alice), friend_ids=frozenset({bob}))
    platform._store.put_user(player)
    _finish(platform, match_id="badge", game_id="tic-tac-toe", winner=player,
            loser=platform._store.get_user(bob))
    record = api.ok("GET", "/me/record", as_user=alice)
    badges = {b["id"]: b for b in record["badges"]}
    assert not any("streak" in key for key in badges)
    assert badges["first-match"]["done"] and not badges["first-match"]["claimed"]
    assert badges["play-friend"]["earned_on"]
    assert badges["ten-matches"]["progress"] == 1
    path = "/me/achievements/showcase"
    selected = ["first-win", "first-match", "play-friend"]
    assert api.ok("POST", path, as_user=alice, json={"badges": selected})["showcased_badges"] == selected
    for invalid in [["ten-matches"], selected + ["first-win"], ["first-match"] * 2]:
        assert api.request("POST", path, as_user=alice, json={"badges": invalid}).status_code == 400
    assert api.ok("GET", f"/users/{alice}?activity=true", as_user=bob)["showcased_badges"] == selected
    assert api.ok("POST", path, as_user=alice, json={"badges": []})["showcased_badges"] == []
