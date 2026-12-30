"""Public human-only match behavior against persisted query-store records."""

import json

import pytest

from game_platform.query_store import QueryStore
from game_platform.scaling_service import ScalablePlatform
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api, FakeClock
from game_platform.tests.test_server_matches import _create_game


def _api_for(store, previous=None):
    api = Api(store=store)
    api.platform = ScalablePlatform(store=store, clock=FakeClock(),
                                    computer_move_delay_seconds=0)
    api.client.app.state.platform = api.platform
    if previous is not None:
        api.passwords_by_user_id = previous.passwords_by_user_id
    return api


@pytest.mark.parametrize("paid_entry", [False, True])
def test_query_merge_preserves_the_used_tournament_waiver_and_first_group(monkeypatch, paid_entry):
    from dataclasses import replace

    from cryptography.fernet import Fernet

    from game_platform import app_content, tournament, tournament_campaign
    from game_platform.models import LinkedAccount

    store = query_store()
    store.raw_put(store.collection("meta").document("account_lookups"), {"ready": True})
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        game = platform.get_game(api.new_game(owner=api.new_user("Host"), allowed_player_counts=(2,)))
        assert game.game_code
        monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
        opened = tournament.open_tournament(platform, game, game.game_code, tournament.OpenTournament(
            rules="Play fairly and accept the tournament rules.", allow_pending_prize=True,
        ))
        assert opened is not None
        edition = opened["id"]
        monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings(
            facebook_promotions={game.game_code: edition},
        ))
        path = f"/tournaments/{game.game_code}"

        def visit(group, *, enter_first=False):
            user = platform.create_user(display_name=group, linked_accounts=(
                LinkedAccount(kind="email", identifier=group + "@example.test", linked_at=platform.now()),
            ))
            api.passwords_by_user_id[user.id] = user.password
            if enter_first:
                store.put_user(replace(user, token_balance=300))
                api.ok("POST", path + "/enter", as_user=user.id, json={
                    "tournament_id": edition, "entry_tokens": 300, "accept_rules": True,
                })
            api.ok("POST", path + "/facebook-visit", as_user=user.id, json={"facebook_group": group})
            return user

        source = visit("First")
        api.ok("POST", path + "/enter", as_user=source.id, json={
            "tournament_id": edition, "entry_tokens": 0, "accept_rules": True,
        })
        target = visit("Later", enter_first=paid_entry)
        merged = platform.merge_users(caller_id=source.id, from_user_id=source.id,
                                      into_user_id=target.id, into_password=target.password)
        assert merged.id == target.id
        entered = api.ok("GET", path, as_user=target.id)
        refund = 300 if paid_entry else 0
        assert entered["entry_tokens"] == 0 and entered["withdrawal_tokens"] == refund
        row = tournament.find(store, game.game_code, edition)
        assert row is not None
        personal = tournament.personal_view(store, row, {merged.id, *merged.replaced_user_ids}, platform.now())
        assert personal["withdrawal_tokens"] == refund
        before = platform.get_user(target.id).token_balance
        left = api.ok("POST", path + "/leave", as_user=target.id, json={
            "tournament_id": edition, "entry_id": entered["withdrawal_entry_id"],
        })
        assert platform.get_user(target.id).token_balance == before + refund
        assert left["facebook_waiver_used"] and not left["facebook_waiver_available"]
        assert left["entry_tokens"] == 300
        cold = QueryStore(store.client, namespace=store.namespace)
        replaced = cold.get_user(source.id)
        assert replaced is not None and not replaced.tournament_campaign_visits
        assert tournament_campaign.report(cold, edition)["groups"] == [{
            "facebook_group": "First", "verified_accounts": 1, "registrations": 1, "free_entries": 1,
        }]
    finally:
        platform.close_workers()
        api.client.close()


def test_cancelled_bracket_closes_failed_replay_and_keeps_other_table_result(monkeypatch):
    from game_platform import app_content, tournament
    from game_platform.match_timing import MatchTiming
    from game_platform.models import LinkedAccount
    from game_platform.service import PlatformError

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        monkeypatch.setattr(platform, "_wake_after", lambda _: None)
        monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings(
            entry_tokens=0, timing=MatchTiming(ready_seconds=0),
        ))
        game = platform.get_game(api.new_game(owner=api.new_user("Host"), allowed_player_counts=(2,)))
        assert game.game_code
        request = tournament.EntryRequest(tier="regular", entry_tokens=0, accept_rules=True)
        for index in range(4):
            user = platform.create_user(display_name=f"Player {index}", linked_accounts=(
                LinkedAccount(kind="email", identifier=f"player{index}@example.test", linked_at=platform.now()),
            ))
            tournament.registration(platform, game.game_code, user.id, request, game)
        row = tournament.find(store, game.game_code, tier="regular")
        assert row and row["status"] == "scheduled"
        start = row["start"]
        monkeypatch.setattr(platform, "_clock", lambda: start)
        # Drain the pending confirmations and start one table per transaction.
        for _ in range(3):
            platform.run_due_jobs()
        playing = tournament.find(store, game.game_code, row["id"])
        assert playing and playing["status"] == "playing"
        first, second = playing["rounds"][0]["pairs"]
        for pair in (first, second):
            record, = pair["matches"]
            finished = platform.make_move(caller_id=record["players"][0], match_id=record["id"],
                                          expected_move_count=0, move={})
            assert finished is not None and finished.status == "over"
        platform.run_due_jobs()  # The first draw needs a replay.

        def fail_start(*args, **kwargs):
            raise PlatformError("Failed to initialize replay")

        monkeypatch.setattr(platform, "_begin_match", fail_start)
        platform.run_due_jobs()
        for _ in range(5):  # Refund four entrants and finalize cancellation.
            platform.run_due_jobs()
        bracket = api.ok("GET", f"/tournaments/{game.game_code}", params={"edition": row["id"]})
        assert bracket["status"] == "cancelled"
        first, second = bracket["rounds"][0]["pairs"]
        assert [game["result"] for game in first["games"]] == ["draw", "missing"]
        assert [game["result"] for game in second["games"]] == ["draw"]
    finally:
        platform.close_workers()
        api.client.close()


@pytest.mark.parametrize("opening_draws", [0, 2])
def test_computer_qualifier_leaves_a_full_playoff_for_the_second_place(monkeypatch, opening_draws):
    from game_platform import app_content, tournament
    from game_platform.match_timing import MatchTiming
    from game_platform.tests.helpers import ECHO_SERVER_CODE

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        monkeypatch.setattr(platform, "_wake_after", lambda _: None)
        now = platform.now()
        monkeypatch.setattr(platform, "_clock", lambda: now)
        players = [api.new_user(f"Player {i}") for i in range(3)]
        code = ECHO_SERVER_CODE.replace("ctx.players[0].id", "ctx.players.find(p => p.kind === 'human').id").replace(
            "return result;",
            """if (m.winner) {
              const id = m.winner === 'computer' ? ctx.players.find(p => p.kind === 'computer').id : playerId;
              result.outcome = {kind: 'win', winner_ids: [id]};
            }
            return result;""",
        )
        game_id = api.create_game({"name": "Playoff", "allowed_player_counts": [4],
                                   "code": "<div></div>", "server_code": code}, players[0])["id"]
        game = platform.get_game(game_id)
        assert game.game_code
        row = tournament.new_edition(game, game.game_code, "regular", app_content.tournaments,
                                     MatchTiming(ready_seconds=0))
        # Only editions saved before single-winner brackets have a second qualifying place.
        row.pop("single_winner")
        pair = tournament.pairing(*players)
        row.update(status="playing", entrants=[{"id": uid, "name": uid} for uid in players],
                   rounds=[{"start": platform.now(), "pairs": [pair]}])
        ref = store.ref("tournaments", row["id"])
        store.raw_put(ref, row)

        def current_pair():
            saved = store.raw_get(ref)
            assert saved and saved["status"] == "playing"
            return saved["rounds"][0]["pairs"][0]

        def play(winner):
            with store.atomic():
                tournament.advance(platform, row["id"])
            record = current_pair()["matches"][-1]
            mover = record["players"][0]
            platform.make_move(caller_id=mover, match_id=record["id"], expected_move_count=0,
                               move={"winner": winner})
            with store.atomic():
                tournament.advance(platform, row["id"])
            return current_pair(), mover

        for _ in range(opening_draws):
            play(None)
        pair, _ = play("computer")
        assert pair["advancing"] == [None] and not pair.get("done")
        for _ in range(2):
            pair, _ = play(None)
            assert not pair.get("done")
        pair, qualifier = play("human")
        assert pair["done"] and pair["advancing"] == [None, qualifier]
    finally:
        platform.close_workers()
        api.client.close()


@pytest.mark.parametrize("computer_won", [False, True])
def test_refunded_final_has_no_computer_prize_placements(monkeypatch, computer_won):
    from game_platform import tournament

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        monkeypatch.setattr(platform, "_wake_after", lambda _: None)
        row = {"id": "unavailable-finalist", "tier": "regular", "medium_bots": True,
               "winner": None if computer_won else "missing", "champion_is_computer": computer_won,
               "runner_up": "missing" if computer_won else None, "runner_up_is_computer": not computer_won}
        with store.atomic():
            tournament.award(platform, row)
        assert row["status"] == "cancelling"
        terms = tournament.terms(row)
        assert not terms["champion_is_computer"] and not terms["runner_up_is_computer"]
    finally:
        platform.close_workers()
        api.client.close()


def test_legacy_regular_review_keeps_the_refund_job_when_the_winner_is_unavailable():
    from dataclasses import replace

    from game_platform import app_content, tournament
    from game_platform.models import LinkedAccount

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        game = platform.get_game(api.new_game(owner=api.new_user("Host"), allowed_player_counts=(2,)))
        assert game.game_code
        fee = app_content.tournaments.entry_tokens
        request = tournament.EntryRequest(tier="regular", entry_tokens=fee, accept_rules=True)
        players = []
        for index in range(4):
            user = platform.create_user(display_name=f"Player {index}", linked_accounts=(
                LinkedAccount(kind="email", identifier=f"player{index}@example.test", linked_at=platform.now()),
            ))
            store.put_user(replace(user, token_balance=fee))
            tournament.registration(platform, game.game_code, user.id, request, game)
            players.append(user.id)
        row = tournament.find(store, game.game_code, tier="regular")
        assert row and row["status"] == "scheduled"
        # Older editions queued a review before paying the two finalists.
        row.pop("medium_bots")
        row.update(status="review", winner=players[0], runner_up=players[1])
        ref = store.ref("tournaments", row["id"])
        store.raw_put(ref, row)
        winner = platform.get_user(players[0])
        assert winner.token_balance == 0
        store.put_user(replace(winner, deletion_requested_at=platform.now()))
        tournament.resume(platform, row["id"])
        platform.run_due_jobs()
        cancelling = store.raw_get(ref)
        assert cancelling and cancelling["status"] == "cancelling"
        job = store.raw_get(store.ref("jobs", "tournament:" + row["id"]))
        assert job and job["kind"] == "tournament" and job["lease"] is None
        for _ in range(len(players) + 1):
            platform.run_due_jobs()
        cancelled = store.raw_get(ref)
        assert cancelled and cancelled["status"] == "cancelled"
        assert all(platform.get_user(uid).token_balance == fee for uid in players)
    finally:
        platform.close_workers()
        api.client.close()


def test_query_reload_ignores_old_audience_flags_and_preserves_player_projection():
    store = query_store()
    api = _api_for(store)
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    game_id = _create_game(api, alice)
    match_id = api.new_match(owner=alice, game_id=game_id)

    # Older deployments persisted the options in both the JSON and query header.
    ref = store.ref("matches", match_id)
    row = ref.get().to_dict()
    record = json.loads(row["json"])
    record.update(private=True, matchmaking_player_count=2)
    row.update(json=json.dumps(record), private=True,
               matchmaking_player_count=2, joinable=False)
    ref.set(row)
    cold = QueryStore(store.client, namespace=store.namespace)
    restarted = _api_for(cold, api)
    try:
        for caller in (None, alice, bob):
            visible = restarted.ok("GET", f"/matches/{match_id}", as_user=caller)
            assert visible["id"] == match_id and "private" not in visible
        joined = restarted.ok("POST", f"/matches/{match_id}/join", as_user=bob)
        assert joined["status"] == "waiting_for_players"
        assert all(player["kind"] == "human" for player in joined["players"])
        restarted.ok("POST", f"/matches/{match_id}/start", as_user=alice)
        restarted.ok("POST", f"/matches/{match_id}/moves", as_user=alice,
                     json={"move": {"add": 1}})
        for path in (f"/matches/{match_id}", f"/matches/{match_id}/history",
                     f"/v2/matches/{match_id}/history"):
            response = restarted.request("GET", path)
            assert response.status_code == 200
            assert "secret-of-" not in response.text
        batch = restarted.ok("GET", "/batch", params={"requests": json.dumps([
            f"/matches/{match_id}", f"/matches/{match_id}/history", f"/v2/matches/{match_id}/history"])})
        assert [row["status"] for row in batch] == [200, 200, 200]
        assert "secret-of-" not in json.dumps(batch)
        own = restarted.ok("GET", f"/matches/{match_id}", as_user=bob)
        assert own["state"]["your_secret"] == f"secret-of-{bob}"
        persisted = ref.get().to_dict()
        assert "private" not in persisted
        assert "private" not in json.loads(persisted["json"])
        assert not {"matchmaking_player_count", "joinable"} & persisted.keys()
        assert "matchmaking_player_count" not in json.loads(persisted["json"])
        outsider = restarted.new_user("Outsider")
        assert restarted.request("POST", f"/matches/{match_id}/moves", as_user=outsider,
                                 json={"move": {"add": 1}}).status_code == 403
        for caller, amount in ((bob, 3), (alice, 3), (bob, 3)):
            ended = restarted.ok("POST", f"/matches/{match_id}/moves", as_user=caller,
                                 json={"move": {"add": amount}})
        assert ended["status"] == "over"
        for path in (f"/matches/{match_id}", f"/matches/{match_id}/history",
                     f"/v2/matches/{match_id}/history"):
            response = restarted.request("GET", path)
            assert response.status_code == 200
            assert "secret-of-" not in response.text
        rematch = restarted.ok("POST", f"/matches/{match_id}/rematch", as_user=alice)
        assert "private" not in rematch
        assert restarted.ok("GET", f"/matches/{rematch['id']}")["id"] == rematch["id"]
    finally:
        api.platform.close_workers()
        restarted.platform.close_workers()


def test_query_creation_and_rematches_are_human_only_but_old_computer_matches_continue():
    store = query_store()
    api = _api_for(store)
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    game_id = _create_game(api, alice)
    try:
        blocked = api.request("POST", "/matches", as_user=alice,
                              json={"game_id": game_id, "num_computer_opponents": 1})
        assert blocked.status_code == 422
        assert "human players only" in blocked.text
        assert store.list_matches_involving(alice) == []
        created = api.ok("POST", "/matches", as_user=alice, json={"game_id": game_id})
        assert [(p["kind"], p["user_id"]) for p in created["players"]] == [("human", alice)]

        legacy_id = api.new_match(owner=alice, game_id=game_id,
                                  num_computer_opponents=1, start=True)
        api.ok("POST", f"/matches/{legacy_id}/moves", as_user=alice,
               json={"move": {"add": 1}})
        api.platform.run_due_jobs()
        cold = QueryStore(store.client, namespace=store.namespace)
        legacy = cold.get_match(legacy_id)
        assert legacy.num_computer_opponents == 1
        assert len(legacy.moves) == 2
        assert [move.player_index for move in legacy.moves] == [0, 1]
        for amount in (3, 2, 1):
            api.ok("POST", f"/matches/{legacy_id}/moves", as_user=alice,
                   json={"move": {"add": amount}})
            api.platform.run_due_jobs()
        assert store.get_match(legacy_id).status == "over"
        assert api.request("POST", f"/matches/{legacy_id}/rematch", as_user=alice).status_code == 409
        assert api.request("GET", f"/matches/{legacy_id}", as_user=bob).json()["single_player_state"] is None
    finally:
        api.platform.close_workers()


@pytest.mark.parametrize("query", [False, True])
@pytest.mark.parametrize("retirement", ["unpublish", "delete"])
def test_public_matches_keep_their_pinned_renderer_after_game_retirement(query, retirement):

    api = _api_for(query_store()) if query else Api()
    try:
        alice, bob = api.new_user("Alice"), api.new_user("Bob")
        game_id = _create_game(api, alice)
        match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
        api.ok("PATCH", f"/games/{game_id}", as_user=alice, json={
            "name": "Updated counter game",
            "pass_and_play_handoff": True,
            })
        api.ok("POST", f"/games/{game_id}/unpublish", as_user=alice)
        if retirement == "delete":
            api.ok("DELETE", f"/games/{game_id}", as_user=alice)
        assert api.request("GET", f"/games/{game_id}").status_code == 404
        assert api.request("GET", f"/games/{game_id}/versions/2").status_code == 404
        assert api.request("GET", f"/games/{game_id}/versions/1").status_code == 404
        public = api.ok("GET", f"/matches/{match_id}")
        assert public["id"] == match_id and public["game_version"] == 1
        assert "secret-of-" not in json.dumps(public)
        for suffix in ("/history", "/moves"):
            response = api.request("GET", f"/matches/{match_id}{suffix}")
            assert response.status_code == 200 and "secret-of-" not in response.text
        renderer = api.ok("GET", f"/matches/{match_id}/game")
        assert (renderer["id"], renderer["version"], renderer["name"]) == (game_id, 1, "Counter race")
        assert renderer["declarative_ui"] and renderer["server_code"]
        assert not {"seed", "pending_leave", "import_package"} & renderer.keys()
        assert api.request("GET", "/matches/missing/game").status_code == 404
    finally:
        if query:
            api.platform.close_workers()


def test_complimentary_gift_entry_is_private_web_only_and_cannot_pay_a_refund(monkeypatch):
    from cryptography.fernet import Fernet
    from game_platform import app_content, tournament
    from game_platform.models import LinkedAccount
    from game_platform.tests.helpers import local_client

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    try:
        monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
        monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings())
        game = platform.get_game(api.new_game(owner=api.new_user("Host"), allowed_player_counts=(2,)))
        assert game.game_code
        user = platform.create_user(display_name="Player", linked_accounts=(
            LinkedAccount(kind="email", identifier="entrant@example.test", linked_at=platform.now()),
        ))
        api.passwords_by_user_id[user.id] = user.password
        path = f"/tournaments/{game.game_code}"
        with local_client(api.client.app) as admin:
            edition = admin.post("/admin/tournaments/games/" + game.game_code, json={
                "rules": "The human champion wins the gift card.", "allow_pending_prize": True,
            }).json()["id"]
            entry_path = f"/admin/tournaments/{edition}/complimentary-entry"
            body = {"user_id": user.id, "accept_rules": True}
            with local_client(api.client.app, admin=False) as guest:
                assert guest.post(entry_path, json=body).status_code == 401
            assert admin.post(entry_path, json={**body, "accept_rules": False}).status_code == 422
            assert api.request("POST", path + "/enter", as_user=user.id, json={
                "tournament_id": edition, "entry_tokens": 0, "accept_rules": True,
            }).status_code == 409
            for _ in range(2):
                assert admin.post(entry_path, json=body).json() == {"entered": True}
        while not tournament.backfill_memberships(store):
            pass
        mine = "/v2/users/me/tournaments"
        item, = api.ok("GET", mine, as_user=user.id)["active"]
        assert item["id"] == edition and item["entry_tokens"] == item["withdrawal_tokens"] == 0
        assert not api.ok("GET", path, as_user=user.id)["facebook_waiver_used"]
        public = api.ok("GET", path)
        assert public["entry_tokens"] == 300 and public["entrant_count"] == 1
        for client in ("ios", "android"):
            headers = {"X-Portal-Platform": client}
            assert api.request("GET", mine, as_user=user.id, headers=headers).json()["active"] == []
            assert api.request("GET", path + "?edition=" + edition, headers=headers).status_code == 404
            assert api.request("GET", path + "?tier=regular", headers=headers).status_code == 200
        api.ok("POST", path + "/leave", as_user=user.id, json={
            "tournament_id": edition, "entry_id": item["withdrawal_entry_id"],
        })
        assert platform.get_user(user.id).token_balance == user.token_balance
        assert api.ok("GET", mine, as_user=user.id)["active"] == []
    finally:
        store.close()


@pytest.mark.parametrize("complimentary", [False, True])
def test_gift_entry_requires_current_rules_and_withdrawal_keeps_them_locked(monkeypatch, complimentary):
    from dataclasses import replace
    from cryptography.fernet import Fernet
    from game_platform import app_content
    from game_platform.models import LinkedAccount
    from game_platform.tests.helpers import local_client

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
        monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings())
        game = platform.get_game(api.new_game(owner=api.new_user("Host"), allowed_player_counts=(2,)))
        assert game.game_code
        player = platform.create_user(display_name="Player", linked_accounts=(
            LinkedAccount(kind="email", identifier="entrant@example.test", linked_at=platform.now()),
        ))
        store.put_user(replace(player, token_balance=300))
        api.passwords_by_user_id[player.id] = player.password
        path = f"/tournaments/{game.game_code}"
        with local_client(api.client.app) as admin:
            initial = "The human champion wins a gift card."
            edition = admin.post("/admin/tournaments/games/" + game.game_code, json={
                "rules": initial, "allow_pending_prize": True,
            }).json()["id"]
            rules_path = f"/admin/tournaments/{edition}/rules"
            updated = initial + " Prize delivery may follow the final."
            original = api.ok("GET", path, as_user=player.id)
            assert admin.patch(rules_path, json={"previous": initial, "rules": updated}).json() == {"updated": True}

            def enter(**quote):
                body = {"accept_rules": True, **quote}
                if complimentary:
                    return admin.post(f"/admin/tournaments/{edition}/complimentary-entry",
                                      json={**body, "user_id": player.id})
                return api.request("POST", path + "/enter", as_user=player.id, json={
                    **body, "tournament_id": edition, "entry_tokens": original["entry_tokens"],
                })

            assert enter().status_code == 409
            assert enter(rules_revision=original["rules_revision"]).status_code == 409
            assert platform.get_user(player.id).token_balance == 300
            current = api.ok("GET", path, as_user=player.id)
            assert current["rules"] == updated and not current["entered"]
            assert enter(rules_revision=current["rules_revision"]).json() == {"entered": True}
            entered = api.ok("GET", path, as_user=player.id)
            left = api.ok("POST", path + "/leave", as_user=player.id, json={
                "tournament_id": edition, "entry_id": entered["withdrawal_entry_id"],
            })
            assert left["entrant_count"] == 0 and left["status"] == "registration"
            assert admin.patch(rules_path, json={"previous": updated, "rules": initial}).status_code == 409
    finally:
        platform.close_workers()
        api.client.close()


def test_missing_card_does_not_cancel_play_or_erase_a_human_win(monkeypatch):
    from dataclasses import replace
    from cryptography.fernet import Fernet
    from pydantic import SecretStr
    from game_platform import app_content, tournament
    from game_platform.models import LinkedAccount
    from game_platform.tests.helpers import local_client

    store = query_store()
    api = _api_for(store)
    platform = api.platform
    assert isinstance(platform, ScalablePlatform)
    try:
        monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
        monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings())
        monkeypatch.setattr(tournament, "CAPACITY", 2)
        monkeypatch.setattr(platform, "_wake_after", lambda _: None)
        game = platform.get_game(api.new_game(owner=api.new_user("Host"), allowed_player_counts=(2,)))
        code = game.game_code
        assert code
        with local_client(api.client.app) as admin:
            initial = "The human champion wins a gift card."
            edition = admin.post("/admin/tournaments/games/" + code, json={
                "rules": initial, "allow_pending_prize": True,
            }).json()["id"]
            path = f"/admin/tournaments/{edition}/rules"
            updated = initial + " Prize delivery may follow the final."
            change = {"previous": initial, "rules": updated}
            assert admin.patch(path, json=change).json() == {"updated": True}
            assert admin.patch(path, json=change).json() == {"updated": False}
            revision = api.ok("GET", f"/tournaments/{code}")["rules_revision"]
            for index in range(2):
                player = platform.create_user(display_name=f"Player {index}", linked_accounts=(
                    LinkedAccount(kind="email", identifier=f"final{index}@example.test", linked_at=platform.now()),
                ))
                store.put_user(replace(player, token_balance=300))
                tournament.registration(platform, code, player.id, tournament.EntryRequest(
                    tournament_id=edition, entry_tokens=300, accept_rules=True, rules_revision=revision,
                ), game)
                assert admin.patch(path, json={"previous": updated, "rules": initial}).status_code == 409
        ref = store.ref("tournaments", edition)
        start = store.raw_get(ref)["start"]
        monkeypatch.setattr(platform, "_clock", lambda: start)
        platform.run_due_jobs()  # Pending confirmations.
        platform.run_due_jobs()  # Actual match creation with an empty inventory.
        row = store.raw_get(ref)
        assert row["status"] == "playing" and "card" not in row
        day, = row["rounds"]
        pair, = day["pairs"]
        record, = pair["matches"]
        winner, other = pair["players"]
        match = store.get_match(record["id"])
        assert match is not None and match.status == "waiting_for_players"
        # Supply a resolved table and exercise normal final settlement.
        record.update(result="win", winner=winner, computer_won=False, runner_up=other)
        pair.update(done=True, winner=winner, advancing=[winner])
        with store.atomic():
            tournament.advance_bot_round(platform, ref, row, day, start)
        assert tournament.approve(platform, edition) == {"awarded": False}
        held = store.raw_get(ref)
        assert held["status"] == "held" and held["winner"] == winner and held["rounds"] == [day]
        for entrant in (winner, other):
            account = store.get_user(entrant)
            assert account is not None and account.token_balance == 0
        card = SecretStr("EXAMPLE-GIFT-CARD")
        tournament.load_cards(store, [card])
        for _ in range(2):
            assert tournament.approve(platform, edition) == {"awarded": True}
        assert tournament.reveal(platform, edition, winner) == (card.get_secret_value(), 20)
        assert store.raw_get(tournament.inventory_ref(store, 20))["available"] == []
    finally:
        platform.close_workers()
        api.client.close()
