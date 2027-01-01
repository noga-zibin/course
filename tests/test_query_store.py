"""Real Firestore emulator tests; never connect to a production database."""

import os
import json
import uuid
from dataclasses import replace
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="requires Firestore emulator"
)

from google.cloud import firestore
from game_platform.query_store import QueryStore
from game_platform.service import ConflictError
from game_platform.tests.helpers import Api, local_client
from game_platform.scaling_service import ScalablePlatform


def api_for(store):
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(
        store=store, computer_move_delay_seconds=0
    )
    return api


def test_admin_token_grant_is_private_and_idempotent(store):
    api = api_for(store)
    user = api.new_user("Player")
    initial_balance = store.get_user(user).token_balance
    path = f"/admin/users/{user}/token-grants"
    grant = {"amount": 500, "reference": "support-case-1"}
    with local_client(api.client.app, admin=False) as unprivileged:
        assert unprivileged.post(path, json=grant).status_code == 401
    with local_client(api.client.app) as admin:
        assert admin.post(path, json=grant).json() == {
            "credited": True, "token_balance": initial_balance + 500,
        }
        assert admin.post(path, json=grant).json() == {
            "credited": False, "token_balance": initial_balance + 500,
        }
        assert admin.post(path, json={**grant, "amount": 600}).status_code == 409
    store.flush_token_movements()
    movement, = (entry for entry in store.list_token_movements() if entry.reason == "admin_grant")
    assert (movement.user_id, movement.reason, movement.amount, movement.balance_before) == (
        user, "admin_grant", 500, initial_balance,
    )


def test_game_attribution_cleanup_preserves_real_firestore_content_and_typed_backup(store, tmp_path):
    from game_platform.platform_game_cleanup import cleanup, digest
    from game_platform.tests.test_platform_game_cleanup import legacy

    # Exercise retired artifacts as well as active version headers; no models
    # are loaded or rewritten by the maintenance operation.
    records = [legacy(store, kind, "legacy-game")
               for kind in ("games", "game_versions", "game_drafts", "game_test_sessions")]
    directory = tmp_path / "private-cleanup"
    result = cleanup(store, directory, apply=True, page_size=1)
    assert result["complete"]
    assert all(counts["updated"] == 1 for counts in result["counts"].values())
    backups = [json.loads(path.read_text()) for path in (directory / "preimages").glob("*.json")]
    assert len(backups) == 4
    for ref, before in records:
        after = ref.get().to_dict()
        assert after["revision"] == before["revision"]
        assert after["unknown_metadata"] == before["unknown_metadata"]
        assert after["timestamp"] == before["timestamp"]
        assert "owner_user_id" not in after
        assert "owner_user_id" not in json.loads(after["json"])
        assert json.loads(after["json"])["unknown"]["owner_user_id"] == "part of game data"
        assert ref.collection("body").document("000000").get().to_dict() == {"text": "exact code and server_code"}
        assert next(b for b in backups if b["path"] == ref.path)["after_sha256"] == digest(after)
    verified = cleanup(store, tmp_path / "fresh-verification", page_size=1)
    assert verified["complete"] and all(c["legacy"] == 0 for c in verified["counts"].values())


def test_notification_inbox_rolls_back_and_reloads_without_collection_queries(store):
    api = api_for(store)
    platform = api.client.app.state.platform
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game)
    match = store.get_match(match_id)
    with pytest.raises(RuntimeError):
        with store.atomic():
            platform._notify_match_event("notify.turn", match=match,
                                         recipient_ids=[bob], tag_suffix="turn")
            raise RuntimeError("rollback match change")
    cold = QueryStore(store.client, namespace=store.namespace)
    assert cold.get_user(bob).notifications == ()
    with store.atomic():
        platform._notify_match_event("notify.turn", match=match,
                                     recipient_ids=[bob], tag_suffix="turn")
    assert cold.get_user(bob).notifications == ()
    api.client.app.state.platform = ScalablePlatform(store=cold)
    with patch.object(cold, "_query", side_effect=AssertionError("inbox queried a collection")):
        rpc = cold.client._firestore_api
        with (
            patch.object(rpc, "batch_get_documents", wraps=rpc.batch_get_documents) as read_docs,
            patch.object(rpc, "begin_transaction", wraps=rpc.begin_transaction) as begin,
        ):
            page = api.ok("GET", "/users/me/notifications", as_user=bob)
            read_docs.assert_called_once()
            begin.assert_called_once()
        assert page["unread_count"] == 1
        entry, = page["items"]
        assert entry["event"] == "turn"
        read = api.ok("POST", f"/users/me/notifications/{entry['id']}/read", as_user=bob)
        assert read["read_at"] is not None
        assert api.ok("GET", "/users/me/notifications", as_user=bob)["unread_count"] == 0


def test_account_sharing_survives_query_merge_and_cold_read(store):
    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    choice = {"purpose": "report", "allow": True}
    api.ok("PATCH", "/me/consents", as_user=alice, json={**choice, "allow": False})
    granted = api.ok("PATCH", "/me/consents", as_user=bob, json=choice)
    api.ok("POST", f"/users/{bob}/merge", as_user=bob,
           json={"into_user_id": alice, "into_password": api.passwords_by_user_id[alice]})
    cold = QueryStore(store.client, namespace=store.namespace)
    assert cold.get_user(alice).sharing_consents == granted
    assert api.ok("GET", "/me/consents", as_user=bob) == granted


def test_notification_opt_out_history_and_directed_invites_survive_query_merge(store):
    from game_platform.tests.test_notification_inbox import legacy_directed_invite

    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game)
    invite = legacy_directed_invite(api, match, sender=alice, recipient=bob)
    assert invite.recipient_user_id == bob
    api.ok("PATCH", f"/users/{bob}", as_user=bob,
           json={"notifications_enabled": False, "notification_prompt_seen": True, "message_previews_enabled": False})
    merged = api.ok("POST", f"/users/{bob}/merge", as_user=bob,
                    json={"into_user_id": alice, "into_password": api.passwords_by_user_id[alice]})
    assert merged["notifications_enabled"] is False
    assert merged["message_previews_enabled"] is False
    assert merged["notification_prompt_seen"] is True
    cold = QueryStore(store.client, namespace=store.namespace)
    assert cold.get_user(alice).notifications[0].event == "invite_request"
    assert cold.get_user(bob).notifications == ()
    assert cold.get_invite(invite.token).recipient_user_id == alice
    page = api.ok("GET", "/users/me/notifications", as_user=bob)
    assert page["items"][0]["match_id"] == match
    assert page == api.ok("GET", "/users/me/notifications", as_user=alice)


def test_store_cosmetics_and_refunds_survive_query_merge(store):
    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    store.put_user(replace(store.get_user(alice), token_balance=100))
    store.put_user(replace(store.get_user(bob), token_balance=100))
    for user in (alice, bob):
        api.ok("POST", "/users/me/cosmetics/frame-silver", as_user=user)
    api.ok("POST", "/users/me/cosmetics/name-aqua", as_user=bob)
    api.ok("PUT", "/users/me/equipped/name-aqua", as_user=bob)
    api.ok("POST", f"/users/{bob}/merge", as_user=bob,
           json={"into_user_id": alice, "into_password": api.passwords_by_user_id[alice]})
    # Alice: 100 - 50 (silver) = 50. Bob: 100 - 50 - 30 (aqua) = 20. The silver both
    # bought is refunded, so the survivor holds 50 + 20 + 50.
    survivor = api.ok("GET", "/users/me/store", as_user=alice)
    assert survivor["token_balance"] == 120
    assert survivor["owned_cosmetic_ids"] == ["frame-silver", "name-aqua"]
    assert survivor["equipped_cosmetic_ids"] == ["name-aqua"]
    cold = QueryStore(store.client, namespace=store.namespace)
    assert cold.get_user(bob).owned_cosmetic_ids == ()
    assert cold.get_user(bob).equipped_cosmetic_ids == ()


def test_native_delivery_receipt_survives_restart_and_removes_invalid_token(store, monkeypatch):
    import datetime as dt
    from game_platform.config import PushConfig
    from game_platform.push import ExpoPushDelivery
    from game_platform.tests.test_native_push_delivery import setup_message, fake_gateway

    fixture, message = setup_message()
    store.put_user(fixture.get_user("alice"))
    store.put_push_subscription(message.subscription)
    dead = {"status": "error", "details": {"error": "DeviceNotRegistered"}}
    calls = fake_gateway(monkeypatch, [
        {"status": "ok", "id": "receipt-device-1"},
        {"receipt-device-1": dead},
    ])
    first = ExpoPushDelivery(config=PushConfig(), store=store)
    first.deliver(message)
    receipt_ref = store.ref("push_receipts", "receipt-device-1")
    saved = store.raw_get(receipt_ref)
    assert saved["endpoint"] == message.subscription.endpoint
    # Make the durable receipt due, then use a new client and notifier instance.
    store.raw_put(receipt_ref, {**saved, "due_at": dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)})
    restarted_store = QueryStore(store.client, namespace=store.namespace)
    restarted = ExpoPushDelivery(config=PushConfig(), store=restarted_store)
    restarted.run_receipts()
    assert calls[1][1]["json"] == {"ids": ["receipt-device-1"]}
    assert restarted_store.get_push_subscription_by_endpoint(message.subscription.endpoint) is None
    assert restarted_store.raw_get(receipt_ref) is None
    assert list(restarted_store.collection("push_receipts").stream()) == []


@pytest.mark.parametrize("change", ["opt_out", "reassigned", "removed"])
def test_queued_native_delivery_rechecks_cross_process_changes_without_cached_consent(store, change):
    from unittest.mock import Mock
    from game_platform.config import PushConfig
    from game_platform.push import RoutedPushNotifier
    from game_platform.tests.test_native_push_delivery import setup_message

    fixture, message = setup_message()
    store.put_user(fixture.get_user("alice"))
    store.put_push_subscription(message.subscription)
    stale = QueryStore(store.client, namespace=store.namespace)
    assert stale.get_user("alice").notifications_enabled
    assert stale.get_push_subscription_by_endpoint(message.subscription.endpoint).user_id == "alice"
    if change == "opt_out":
        store.put_user(replace(store.get_user("alice"), notifications_enabled=False))
    elif change == "reassigned":
        store.put_push_subscription(replace(message.subscription, user_id="other"))
    else:
        store.delete_push_subscription_by_endpoint(message.subscription.endpoint)
    # Ordinary reads can retain another process's old value during the cache's
    # refresh window. A delivery decision must use the transactional fresh view.
    assert stale.get_user("alice").notifications_enabled
    notifier = RoutedPushNotifier(config=PushConfig(), store=stale, browser=Mock())
    try:
        notifier.native.deliver = Mock()
        notifier.deliver(message)
        notifier.native.deliver.assert_not_called()
    finally:
        notifier.close()


def test_native_subscription_reassignment_keeps_query_mode_cap(store):
    api = api_for(store)
    api.client.app.state.platform._max_push_subscriptions_per_user = 2
    alice, bob = api.new_user("alice"), api.new_user("bob")

    def register(user, token):
        return api.ok("POST", "/push/native-subscriptions", as_user=user,
                      json={"token": f"ExpoPushToken[{token}]", "platform": "ios"})

    old = register(alice, "older-device")
    register(bob, "bob-device-1")
    register(bob, "bob-device-2")
    assert register(bob, "older-device")["id"] == old["id"]
    cold = QueryStore(store.client, namespace=store.namespace)
    subscriptions = cold.list_push_subscriptions(user_id=bob)
    assert len(subscriptions) == 2
    assert old["id"] in {item.id for item in subscriptions}
    assert cold.list_push_subscriptions(user_id=alice) == []


def test_legacy_catalog_uses_metadata_without_transactions_or_code_reads(store):
    api = api_for(store)
    owner = api.new_user('catalog reader')
    game_id = api.new_game(owner=owner)
    store.clear_cache()
    with patch.object(store.client, 'transaction', side_effect=AssertionError('read opened transaction')):
        with patch.object(store, '_read_doc', wraps=store._read_doc) as reads:
            rows = api.ok('GET', '/games')
            assert [row['id'] for row in rows] == [game_id]
            assert 'code' not in rows[0] and 'server_code' not in rows[0]
            assert all('/body/' not in call.args[0].path for call in reads.call_args_list)


@pytest.fixture
def store():
    assert os.environ["FIRESTORE_EMULATOR_HOST"].startswith(
        ("127.0.0.1:", "localhost:")
    )
    return QueryStore.initialize(
        firestore.Client(project="demo-game-platform"),
        namespace="query_" + uuid.uuid4().hex,
    )


def test_cover_reads_only_metadata_and_warm_reads_use_cache(store):
    from game_platform.tests.test_game_covers import create_cover

    api = api_for(store)
    _, game_id, url = create_cover(api)
    store.clear_cache()
    with patch.object(store, "_read_doc", wraps=store._read_doc) as read:
        with patch.object(store.client, "transaction", side_effect=AssertionError("cover opened a transaction")):
            first = api.request("GET", url)
            assert first.status_code == 200
            assert first.headers["cache-control"] == "public, max-age=3600"
            assert [call.args[0].path for call in read.call_args_list] == [
                store.ref("game_versions", f"{game_id}@1").path, store.ref("games", game_id).path]
            read.reset_mock()
            assert api.request("GET", url).status_code == 200
            assert read.call_count == 0


@pytest.mark.parametrize("with_handler", [True, False])
def test_leave_payout_contract_is_atomic_and_survives_restart(store, with_handler):
    from game_platform.tests.test_leave_result_contract import test_leave_uses_game_distribution_and_pays_exactly_once
    api = api_for(store)
    if with_handler:
        test_leave_uses_game_distribution_and_pays_exactly_once(api)
    else:
        from game_platform.tests.test_server_leaving import test_maybe_leave_previews_the_equal_split_without_player_left
        test_maybe_leave_previews_the_equal_split_without_player_left(api)
    second = QueryStore(store.client, namespace=store.namespace)
    records = list(store._query("matches", [], limit=10))
    assert len(records) == 1
    match = store._decode("matches", records[0].to_dict(), records[0].reference)
    saved = second.get_match(match.id)
    assert saved.status == "over" and saved.token_pot == 0
    assert saved.seats[1].active is False
    assert sum(saved.token_payouts.values()) == 20
    assert saved.moves[-1].move == {"type": "player_left"}


def test_query_multiplayer_rejects_computers(store):
    from game_platform.tests.test_leave_result_contract import test_bots_cannot_be_added_to_multiplayer_or_joined_via_invite
    test_bots_cannot_be_added_to_multiplayer_or_joined_via_invite(api_for(store))


def test_query_legacy_roster_refund_is_idempotent(store):
    from game_platform.tests.test_leave_result_contract import test_legacy_mixed_match_ends_and_refunds_once
    test_legacy_mixed_match_ends_and_refunds_once(api_for(store))


def test_restart_and_second_instance_read_committed_move_without_loading_history(store):
    from game_platform.schemas import MatchOut

    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    assert (
        api.move(
            match, as_user=alice, next_turn=1, state={"board": [[1, 2], [3, 4]]}
        ).status_code
        == 201
    )
    second = QueryStore(store.client, namespace=store.namespace)
    with patch.object(
        second, "_read_moves", side_effect=AssertionError("must not read history")
    ):
        record = second.get_match(match)
        assert len(record.moves) == 1
        assert record.state == {"board": [[1, 2], [3, 4]]}
        assert MatchOut.of(record).last_move_player_index == 0
    assert second.get_match(match).moves[0].new_state == record.state


def test_recent_experiment_variant_deletion_is_atomic_when_legacy_limit_is_exceeded(
    store,
):
    import datetime as dt
    from game_platform.models import ExperimentAssignment

    api = api_for(store)
    platform = api.client.app.state.platform
    platform.list_experiments()
    before = store._get("experiments", "ad-campaigns")
    variant = before.variants[0]
    for index in range(101):
        store.put_experiment_assignment(
            ExperimentAssignment(
                user_id=f"variant-limit-{index}",
                experiment_id=before.id,
                variant_id=variant.id,
                assigned_at=dt.datetime.now(dt.timezone.utc),
            )
        )
    response = api.request(
        "DELETE", f"/admin/experiments/{before.id}/variants/{variant.id}"
    )
    assert response.status_code == 409
    assert store._get("experiments", before.id) == before
    assert store.get_experiment_assignment(
        user_id="variant-limit-0", experiment_id=before.id
    )


def test_history_page_uses_one_batch_and_preserves_move_order(store):
    from game_platform.scaling_tools import seed

    seed(
        store,
        run_id="batch-history",
        users=1,
        games=1,
        matches=1,
        moves_per_match=5,
        max_writes=1000,
    )
    # Measure with a cold store (empty read cache): seeding wrote the moves
    # through the seeding store's own cache, which would serve them itself.
    cold = QueryStore(store.client, namespace=store.namespace)
    match = cold.get_match("synthetic-batch-history-match-0")
    with patch.object(store.client, "get_all", wraps=store.client.get_all) as batch:
        assert [move.move_number for move in match.moves[:5]] == [1, 2, 3, 4, 5]
        assert batch.call_count == 1
        # A repeat read is served by the read cache: still one batch total.
        assert [move.move_number for move in match.moves[:5]] == [1, 2, 3, 4, 5]
        assert batch.call_count == 1


def test_operation_rolls_back_all_writes(store):
    api = api_for(store)
    alice = api.new_user("alice")
    original = store.get_user(alice)
    with pytest.raises(RuntimeError):
        with store.atomic():
            store.put_user(replace(original, token_balance=123))
            store.raw_put(store.ref("jobs", "test"), {"due": True})
            raise RuntimeError("failed move")
    assert store.get_user(alice) == original
    assert store.raw_get(store.ref("jobs", "test")) is None


def test_cursor_pages_are_complete_and_bound_to_query(store):
    api = api_for(store)
    ids = {api.new_user(str(i)) for i in range(7)}
    first = store.page("users", limit=3, scope="admin")
    second = store.page("users", limit=3, cursor=first.next_cursor, scope="admin")
    third = store.page("users", limit=3, cursor=second.next_cursor, scope="admin")
    assert {u.id for u in first.items + second.items + third.items} == ids
    assert third.next_cursor is None
    with pytest.raises(ValueError):
        store.page("users", cursor=first.next_cursor, scope="someone-else")


def test_referred_users_paginate_and_bind_cursor_to_caller(store):
    api = api_for(store)
    owner = api.new_user("owner")
    other = api.new_user("other")
    invited = [api.new_user(f"invited {i}") for i in range(3)]
    for uid in invited:
        store.put_user(replace(store.get_user(uid), invited_by_user_id=owner))
    path = "/v2/users/me/referred-users?limit=2"
    first = api.ok("GET", path, as_user=owner)
    second = api.ok("GET", path, as_user=owner, params={"cursor": first["next_cursor"]})
    assert {u["id"] for u in first["items"] + second["items"]} == set(invited)
    assert second["next_cursor"] is None
    assert (
        api.request(
            "GET", path, as_user=other, params={"cursor": first["next_cursor"]}
        ).status_code
        == 400
    )
    assert all("password" not in user for user in first["items"])


def test_invite_pages_are_scoped_to_creator(store):
    import datetime as dt
    from game_platform.models import Invite

    api = api_for(store)
    owner, other = api.new_user("owner"), api.new_user("other")
    now = dt.datetime.now(dt.timezone.utc)
    for i in range(3):
        store.put_invite(
            Invite(
                token=f"owner-invite-{i}",
                match_id="match",
                created_by_user_id=owner,
                created_at=now,
            )
        )
    store.put_invite(
        Invite(
            token="other-invite",
            match_id="match",
            created_by_user_id=other,
            created_at=now,
        )
    )
    path = "/v2/users/me/invites?limit=2"
    first = api.ok("GET", path, as_user=owner)
    second = api.ok("GET", path, as_user=owner, params={"cursor": first["next_cursor"]})
    assert {x["token"] for x in first["items"] + second["items"]} == {
        f"owner-invite-{i}" for i in range(3)
    }
    assert (
        api.request(
            "GET", path, as_user=other, params={"cursor": first["next_cursor"]}
        ).status_code
        == 400
    )


def test_match_recruitment_and_linked_identity_survive_restart(store):
    from game_platform.models import LinkedAccount

    api = api_for(store)
    alice = api.new_user("alice")
    user = store.get_user(alice)
    store.put_user(replace(user, linked_accounts=(LinkedAccount(kind="google", identifier="alice-subject", linked_at=user.created_at),)))
    match = api.new_match(owner=alice, game_id=api.new_game(owner=alice))
    invited = api.ok("POST", "/users", json={"display_name": "Bob", "invite_match_id": match})
    second = QueryStore(store.client, namespace=store.namespace)
    assert second.get_user(invited["id"]).invited_by_user_id == alice
    assert second.get_user(invited["id"]).invited_via_match_id == match
    assert second.find_linked_account("google", "alice-subject").id == alice
    assert "referral_code" not in json.loads(second.raw_get(second.ref("users", alice))["json"])
    assert list(second.collection("referrals").limit(1).stream()) == []


def test_list_matches_for_game_returns_only_that_games_matches(store):
    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    first = api.new_match(owner=alice, game_id=game_id)
    second_match = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    other_game = api.new_game(owner=bob)
    api.new_match(owner=bob, game_id=other_game)

    assert [m.id for m in store.list_matches_for_game(game_id)] == [
        first,
        second_match,
    ]
    assert store.list_matches_for_game("no-such-game") == []


def test_ram_write_back_move_round_trips_through_firestore_emulator(store):
    from game_platform.write_back_firestore import WriteBackFirestore

    client = WriteBackFirestore(store.client)
    ram_store = QueryStore(client, namespace=store.namespace)
    api = api_for(ram_store)
    platform = api.client.app.state.platform
    try:
        alice, bob = api.new_user("alice"), api.new_user("bob")
        match = api.new_match(
            owner=alice, game_id=api.new_game(owner=alice), joiners=[bob], start=True,
        )
        args = dict(caller_id=alice, match_id=match, expected_move_count=0,
                    move={"state": {"n": 1}, "turn_indices": [1]}, request_id="move-in-ram")
        assert len(platform.make_move(**args).moves) == 1
        assert len(platform.make_move(**args).moves) == 1
        ram_store.flush()
        assert len(store.get_match(match).moves) == 1
        assert store.counts()["moves_total"] == 1
    finally:
        platform.close_workers()
        ram_store.close()
        client.close()


def test_idempotent_move_does_not_append_or_pay_twice(store):
    from game_platform.tests.test_match_pot_refunds import paid_match

    api = api_for(store)
    match, alice, bob = paid_match(api)
    platform = api.client.app.state.platform
    args = dict(
        caller_id=alice,
        match_id=match,
        move={"turn_indices": None, "payouts": {alice: 10}},
        expected_move_count=0,
        request_id="first",
    )
    first = platform.make_move(**args)
    again = platform.make_move(**args)
    assert len(first.moves) == len(again.moves) == 1
    with pytest.raises(ConflictError):
        platform.make_move(**{**args, "move": {"state": {"n": 2}, "turn_indices": [1]}})
    assert store.counts()["moves_total"] == 1
    for user_id, balance, rating in ((alice, 15, 1516), (bob, 5, 1484)):
        user = store.get_user(user_id)
        assert user.token_balance == balance
        assert user.game_ratings == {first.game_id: rating}


def test_paginated_http_api_does_not_return_source_or_other_users_matches(store):
    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    api.new_match(owner=alice, game_id=game)
    result = api.ok("GET", "/v2/games")
    assert len(result["items"]) == 1
    assert "code" not in result["items"][0]
    assert api.ok("GET", "/v2/matches", as_user=bob)["items"] == []
    assert len(api.ok("GET", "/v2/matches", as_user=alice)["items"]) == 1


def test_verification_attempts_persist_and_second_instance_can_finish_login(store):
    first = ScalablePlatform(store=store)
    identity, code, _ = first.start_verification(
        kind="email", identifier="test@example.com"
    )
    from game_platform.service import InvalidRequestError

    with pytest.raises(InvalidRequestError):
        first.verify_code(verification_id=identity, code="wrong")
    assert store.raw_get(store.ref("verifications", identity))["attempts"] == 1
    second = ScalablePlatform(store=QueryStore(store.client, namespace=store.namespace))
    api = api_for(second._store)
    response = api.client.post("/auth/email/verify", json={"verification_id": identity, "code": code},
                               headers={"X-Campaign-Code": "pilot-a"})
    assert response.status_code == 200, response.text
    user = second._store.get_user(response.json()["user_id"])
    assert user.linked_accounts[0].identifier == "test@example.com"
    # The second instance deleted the record; this store's read cache may
    # serve its copy for up to a refresh window (~1s), then it converges.
    import time

    deadline = time.monotonic() + 5
    while store.raw_get(store.ref("verifications", identity)) is not None:
        assert time.monotonic() < deadline
        time.sleep(0.05)


@pytest.mark.parametrize("provider", ["email", "google"])
def test_http_signup_preserves_match_invites_in_firestore(store, provider, monkeypatch):
    from game_platform.tests.test_auth_match_invites import signup_api, assert_invited_signup

    api, sender = signup_api(store)
    assert_invited_signup(api, sender, provider, monkeypatch)


def test_external_phone_http_verification_uses_firestore_challenges(store):
    from game_platform.tests.test_auth_match_invites import assert_external_phone_signup

    assert_external_phone_signup(store)


def test_two_instances_can_claim_a_game_proposal_only_once(store):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    from game_platform import game_proposals as gp

    proposal = gp.create_proposal(
        store, game_name="Azul", description="", rules_url="", proposer_name=""
    )
    barrier = threading.Barrier(2)

    def claim(_):
        other = QueryStore(store.client, namespace=store.namespace)
        try:
            # Both processes have already observed the shared queue entry.
            assert other.raw_get(other.ref(gp.PROPOSAL_KIND, proposal["id"]))
            barrier.wait(timeout=5)
            try:
                return "claimed" if gp.delete_proposal(other, proposal["id"]) else "unavailable"
            except ConflictError:
                return "conflict"
        finally:
            other.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, range(2)))
    assert results.count("claimed") <= 1, results
    assert all(result in ("claimed", "unavailable", "conflict") for result in results)
    if "claimed" not in results:
        # Firestore may abort both contending read-then-delete transactions.
        # The claim API permits 409s: neither agent owns the proposal until
        # a retry commits. An unclaimed proposal must remain available.
        assert results == ["conflict", "conflict"], results
        assert gp.delete_proposal(store, proposal["id"]) is True
    # The creator still has its cached copy; even that retry must lose.
    assert gp.delete_proposal(store, proposal["id"]) is False


def test_concurrent_rematch_requests_reuse_one_match(store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    api = api_for(store)
    first = api.client.app.state.platform
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    cold = QueryStore(store.client, namespace=store.namespace)
    second = ScalablePlatform(store=cold, computer_move_delay_seconds=0)
    try:
        game = api.new_game(owner=alice)
        match_id = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
        assert api.move(match_id, as_user=alice, next_turn=None).status_code == 201
        assert cold.get_match(match_id).rematch_match_id is None
        barrier = Barrier(2)

        def play_again(platform, user_id):
            barrier.wait(timeout=5)
            return platform.request_rematch(caller_id=user_id, match_id=match_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            alice_request = pool.submit(play_again, first, alice)
            bob_request = pool.submit(play_again, second, bob)
            rematch = alice_request.result()
            assert bob_request.result().id == rematch.id

        assert rematch.status == "ongoing"
        assert set(rematch.human_user_ids) == {alice, bob}
        assert rematch.rematch_match_id is None
        assert first.get_match(match_id).rematch_match_id == rematch.id
        assert {match.id for match in store.list_all_matches()} == {match_id, rematch.id}
        # Either worker can commit the rematch. Verify the persisted thread,
        # even when the first worker still has its pre-rematch feed cached.
        store.clear_cache()
        room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
        for user in (alice, bob):
            events = api.ok("GET", "/messenger/rooms/" + room["id"], as_user=user)["items"]
            assert [(e["match_id"], e["match_event"]) for e in events] == [
                (match_id, "joined"), (rematch.id, "rematch")]
            assert all(e["game_name"] == store.get_game(game).name for e in events)
    finally:
        second.close_workers()
        cold.close()
        first.close_workers()


def test_concurrent_random_matchmaking_claims_a_turn_once_and_replays_request(store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    api = api_for(store)
    first = api.client.app.state.platform
    alice, bob, carol = [api.new_user(name) for name in ("Alice", "Bob", "Carol")]
    with first._lock:
        first._ensure_bundled_game(2)
    cold = QueryStore(store.client, namespace=store.namespace)
    second = ScalablePlatform(store=cold, computer_move_delay_seconds=0)
    barrier = Barrier(2)

    def find(platform, user_id):
        return platform.match_random_opponent(
            caller_id=user_id, game_id="bundled-tictactoe", target_player_count=2,
            request_id="find-a-match",
        )

    def concurrent_find(platform, user_id):
        barrier.wait(timeout=5)
        return find(platform, user_id)

    try:
        opening = find(first, alice)
        assert first.match_random_opponent(
            caller_id=alice, game_id="bundled-tictactoe", target_player_count=2,
        ).id == opening.id
        first.make_move(caller_id=alice, match_id=opening.id,
                        move={"cell": 0}, expected_move_count=0)
        with ThreadPoolExecutor(max_workers=2) as pool:
            b = pool.submit(concurrent_find, first, bob)
            c = pool.submit(concurrent_find, second, carol)
            bob_match, carol_match = b.result(), c.result()
        assert bob_match.id != carol_match.id
        assert opening.id in {bob_match.id, carol_match.id}
        joined = bob_match if bob_match.id == opening.id else carol_match
        assert len(joined.moves) == 1 and joined.turn_of_player_indices == frozenset({1})
        assert not joined.vacant_random_seats
        assert find(second, alice).id == opening.id
        assert find(second, bob).id == bob_match.id
        assert find(first, carol).id == carol_match.id
        assert {match.id for match in store.list_all_matches()} == {bob_match.id, carol_match.id}
    finally:
        second.close_workers()
        cold.close()
        first.close_workers()


def test_legacy_game_codes_are_backfilled_once_and_remain_reserved(store):
    api = Api(store=store)
    owner = api.new_user("Game code owner")
    first = api.new_game(owner=owner)
    second = api.new_game(owner=owner)
    assert store.get_game(first).game_code == "amber"
    assert store.get_game(second).game_code == "amber-2"
    archived = store.add_game_version(replace(store.get_game(first), id="archived-game", name="Archived Game"))
    store.delete_game(archived.id)
    with store.atomic():
        store.raw_put(store.ref("migration", "game-codes-v1"), {"complete": True})
        for game_id, code in ((first, "amber"), (second, "amber-2")):
            ref = store.ref("games", game_id)
            row = store.raw_get(ref)
            metadata = json.loads(row["json"])
            metadata.pop("game_code")
            store.raw_put(ref, {**row, "json": json.dumps(metadata)})
            store.raw_put(store.ref("game_codes", code), None)

    assert store.ensure_game_codes() == 2
    assert store.ensure_game_codes() == 0
    assert store.get_game(archived.id).game_code is None
    assert store.game_id_by_code("archived-game") is None
    assert {store.game_id_by_code("amber"), store.game_id_by_code("amber-2")} == {first, second}
    code = store.get_game(first).game_code
    api.platform.update_game(game_id=first, name="Renamed Amber")
    assert store.get_game(first).game_code == code
    assert store.get_game_version(first, 1).game_code == code
    store.delete_game(first)
    assert store.game_id_by_code(code) == first
    assert store.get_game(api.new_game(owner=owner)).game_code == "amber-3"


def test_community_round_and_first_move_are_shared_across_instances(store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    api = api_for(store)
    first = api.client.app.state.platform
    with patch.object(first, "_new_id", side_effect=["alice", "eve", "carol"]):
        alice, eve, carol = (api.new_user(name) for name in ("Alice", "Eve", "Carol"))
    cold = QueryStore(store.client, namespace=store.namespace)
    second = ScalablePlatform(store=cold, computer_move_delay_seconds=0)
    game_id = "bundled-tictactoe"
    join_body = {"game_id": game_id, "target_player_count": 2}

    def race(left, right):
        barrier = Barrier(2)

        def attempt(action):
            barrier.wait(timeout=10)
            return action()

        with ThreadPoolExecutor(max_workers=2) as pool:
            left_result = pool.submit(attempt, left)
            right_result = pool.submit(attempt, right)
            return left_result.result(), right_result.result()

    def join(platform, user_id):
        return platform.match_community(caller_id=user_id, **join_body)

    try:
        with first._lock:
            first._ensure_bundled_game(2)
        unsupported = api.request("POST", "/matches/community", as_user=alice, json={
            **join_body, "target_player_count": 3,
        })
        assert unsupported.status_code == 400
        assert unsupported.json()["code"] == "unsupported_target_player_count"
        opened, joined = race(lambda: join(first, alice), lambda: join(second, carol))
        assert opened.id == joined.id
        assert opened.turn_of_player_indices == frozenset({0})
        assert {match.id for match in store.list_all_matches()} == {opened.id}
        path = f"/matches/{opened.id}"

        assert api.ok("GET", path, as_user=alice)["community_player_index"] == 0
        assert api.ok("GET", path, as_user=carol)["community_player_index"] == 0
        assert api.ok("GET", path, as_user=eve)["community_player_index"] == 1
        assert "community_player_index" not in api.ok("GET", path)
        missing_move_count = api.request("POST", path + "/moves", as_user=alice, json={
            "move": {"cell": 0},
        })
        assert missing_move_count.status_code == 400
        assert missing_move_count.json()["code"] == "community_move_count_required"
        assert api.request("POST", path + "/moves", as_user=eve, json={
            "move": {"cell": 0}, "expected_move_count": 0,
        }).status_code == 403

        def move(platform, user_id, cell, count):
            return platform.make_move(
                caller_id=user_id, match_id=opened.id,
                move={"cell": cell}, expected_move_count=count,
            )

        left, right = race(lambda: move(first, alice, 0, 0), lambda: move(second, carol, 2, 0))
        assert len(left.moves) == len(right.moves) == 1
        assert left.state == right.state
        assert left.state["board"].count(0) == 1

        # A delayed proposal must also be ignored when the same seat has the turn again.
        move(first, eve, 3, 1)
        stale = move(second, carol, 1, 0)
        assert len(stale.moves) == 2 and stale.state["board"][1] == -1
        move(second, carol, 1, 2)
        move(first, eve, 4, 3)
        final_cell = 2 if left.state["board"][0] == 0 else 0
        finished = move(first, alice, final_cell, 4)
        assert finished.status == "over"

        next_round, rematch = race(
            lambda: join(first, eve),
            lambda: second.request_rematch(caller_id=carol, match_id=opened.id),
        )
        assert next_round.id == rematch.id != opened.id
        assert api.ok("POST", path + "/join", as_user=alice)["id"] == next_round.id
        assert api.ok("GET", path, as_user=alice)["rematch_match_id"] == next_round.id
        assert {match.id for match in store.list_all_matches()} == {opened.id, next_round.id}
        result = next_round
        for index, cell in enumerate([0, 3, 1, 4, 2]):
            result = first.make_move(
                caller_id=eve if index % 2 else alice, match_id=next_round.id,
                move={"cell": cell}, expected_move_count=index,
            )
        assert result.status == "over"
        latest = first.request_rematch(caller_id=alice, match_id=opened.id)
        assert latest.id not in (opened.id, next_round.id)
        assert latest.status == "ongoing"
        assert second.request_rematch(caller_id=eve, match_id=next_round.id).id == latest.id
    finally:
        second.close_workers()
        cold.close()
        first.close_workers()


def test_invite_accept_retries_aborted_join_without_duplicate_admission(store, monkeypatch):
    from typing import cast

    from fastapi import FastAPI
    from google.api_core.exceptions import Aborted

    api = api_for(store)
    owner, guest = api.new_user("Owner"), api.new_user("Guest")
    platform = cast(FastAPI, api.client.app).state.platform
    match = platform.create_match(caller_id=owner, game_id=api.new_game(owner=owner))
    token = match.invite_code
    assert token is not None
    put_invite = store.put_invite
    attempts = 0

    def abort_once(invite):
        nonlocal attempts
        put_invite(invite)
        attempts += 1
        if attempts == 1:
            raise ConflictError("concurrent update; reload and retry") from Aborted("test contention")

    monkeypatch.setattr(store, "put_invite", abort_once)
    path = f"/invites/{token}/accept"
    assert api.ok("POST", path, as_user=guest)["id"] == match.id
    assert store.get_match(match.id).human_user_ids.count(guest) == 1
    assert attempts == 2

    assert api.ok("POST", path, as_user=guest)["id"] == match.id
    assert attempts == 2
    saved = store.get_invite(token)
    assert [entry.user_id for entry in saved.acceptances] == [guest]


def test_two_instances_cannot_allocate_the_same_invite_code(store):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    api = api_for(store)
    alice = api.new_user("alice")
    game = api.new_game(owner=alice)
    barrier = threading.Barrier(2)

    def attempt(_):
        other = QueryStore(store.client, namespace=store.namespace)
        platform = ScalablePlatform(store=other, new_invite_token=lambda: "race")
        original = other.get_invite

        def read_code(code):
            invite = original(code)
            if invite is None:
                barrier.wait(timeout=10)
            return invite

        other.get_invite = read_code
        try:
            return platform.create_match(caller_id=alice, game_id=game).id
        except ConflictError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [1, 2]))
    committed = [result for result in results if result is not None]
    assert len(committed) <= 1
    cold = QueryStore(store.client, namespace=store.namespace)
    assert len(cold.list_matches_involving(alice)) == len(committed)
    # Pessimistic locking can abort both contenders. A fresh semantic retry must
    # still be able to reserve the code without any orphaned match or stake.
    if not committed:
        retry = ScalablePlatform(store=cold, new_invite_token=lambda: "race")
        committed.append(retry.create_match(caller_id=alice, game_id=game).id)
    winner, = committed
    invite = cold.get_invite("race")
    assert invite.match_id == winner
    assert cold.get_match(winner).invite_code == "race"
    assert cold.counts()["invites_codes_total"] == 1
    assert [match.id for match in cold.list_matches_involving(alice)] == [winner]


def test_two_instances_racing_a_move_commit_only_once(store):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    match = api.new_match(
        owner=alice, game_id=api.new_game(owner=alice), joiners=[bob], start=True
    )
    barrier = threading.Barrier(2)
    conflicts = []

    def attempt(n):
        other = QueryStore(store.client, namespace=store.namespace)
        platform = ScalablePlatform(store=other)
        barrier.wait(timeout=5)
        try:
            platform.make_move(
                caller_id=alice,
                match_id=match,
                move={"state": {"winner": n}, "turn_indices": [1]},
                expected_move_count=0,
                request_id=str(n),
            )
            return "committed"
        except ConflictError as error:
            conflicts.append((str(error), repr(error.__cause__)))
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [1, 2]))
    assert sorted(results) == ["committed", "conflict"], conflicts
    # The winning instance committed the move; this store's cached copy of
    # the match converges within a refresh window (~1s).
    import time

    deadline = time.monotonic() + 5
    while len(store.get_match(match).moves) != 1:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert store.counts()["moves_total"] == 1


def test_quickjs_computer_turn_survives_restart_and_duplicate_job(store):
    from pathlib import Path
    import datetime as dt

    api = api_for(store)
    owner = api.new_user("owner")
    source = json.loads((Path(__file__).parent.parent / "games" / "declarative" / "tictactoe.json").read_text())["server_code"]
    game = api.create_game(
        {
            "name": "Tic tac toe",
            "code": "<div></div>",
            "server_code": source,
            "allowed_player_counts": [2],
        },
        owner,
    )
    match = {"id": api.new_match(owner=owner, game_id=game["id"], num_computer_opponents=1)}
    api.ok("POST", f"/matches/{match['id']}/start", as_user=owner, json={})
    api.ok(
        "POST",
        f"/matches/{match['id']}/moves",
        as_user=owner,
        json={"move": {"cell": 0}, "expected_move_count": 0},
    )
    ref = store.ref("jobs", match["id"])
    row = store.raw_get(ref)
    assert row is not None
    # Make the scheduled turn due without a timing-dependent sleep.
    store.raw_put(
        ref,
        {**row, "due_at": dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)},
    )
    restarted = ScalablePlatform(
        store=QueryStore(store.client, namespace=store.namespace)
    )
    restarted.run_due_jobs()
    # The restarted instance committed the computer's move; this store's
    # cached copy of the match converges within a refresh window (~1s).
    import time

    deadline = time.monotonic() + 5
    after = store.get_match(match["id"])
    while len(after.moves) != 2:
        assert time.monotonic() < deadline
        time.sleep(0.05)
        after = store.get_match(match["id"])
    assert after.state["board"][0] == 0
    restarted.run_due_jobs()
    assert len(store.get_match(match["id"]).moves) == 2


@pytest.mark.parametrize("finish_at", [5, 10])
def test_one_durable_job_advances_consecutive_computers_and_stops_at_a_human_or_game_over(store, finish_at):
    import datetime as dt

    from game_platform.tests.test_server_matches import COUNTER_GAME

    api = api_for(store)
    owner = api.new_user("local chain owner")
    game = api.create_game({
        "name": "Local computer chain", "code": "<div>counter</div>",
        "server_code": COUNTER_GAME.replace("count >= 10", f"count >= {finish_at}")
            .replace("{[playerId]: ctx.pot}", "{[ctx.players[0].id]: ctx.pot}"),
        "allowed_player_counts": [4],
    }, owner)
    match = {"id": api.new_match(owner=owner, game_id=game["id"], num_computer_opponents=3)}
    api.ok("POST", f"/matches/{match['id']}/start", as_user=owner, json={})
    api.ok("POST", f"/matches/{match['id']}/moves", as_user=owner,
           json={"move": {"add": 3}, "expected_move_count": 0})
    job_ref = store.ref("jobs", match["id"])
    job = store.raw_get(job_ref)
    store.raw_put(job_ref, {**job, "due_at": dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)})
    platform = api.client.app.state.platform
    with patch.object(platform, "_run_computer_moves", wraps=platform._run_computer_moves) as run:
        platform.run_due_jobs()
    run.assert_called_once_with(match["id"])
    fresh = QueryStore(store.client, namespace=store.namespace)
    saved = fresh.get_match(match["id"])
    terminal = finish_at == 5
    assert saved.state["count"] == (5 if terminal else 6)
    assert len(saved.moves) == (3 if terminal else 4)
    assert saved.status == ("over" if terminal else "ongoing")
    assert saved.turn_of_player_indices == (None if terminal else frozenset({0}))
    assert fresh.raw_get(job_ref) is None
    platform.run_due_jobs()
    assert len(fresh.get_match(match["id"]).moves) == len(saved.moves)


def test_speed_match_deadline_job_ends_the_match_without_a_read(store):
    """A speed match's turn deadline is a durable job: when it comes due, the
    worker ends the match on its own — no read or move has to happen — and
    the pot goes to the player who was left waiting."""
    import datetime as dt

    class ManualClock:
        def __init__(self) -> None:
            self.now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)

        def __call__(self) -> dt.datetime:
            return self.now

    clock = ManualClock()
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(
        store=store, computer_move_delay_seconds=0, clock=clock
    )
    alice = api.new_user("alice", tokens=10)
    bob = api.new_user("bob", tokens=10)
    game_id = api.new_game(owner=alice, allowed_player_counts=(2,))
    match = api.ok(
        "POST",
        "/matches",
        as_user=alice,
        json={"game_id": game_id, "bet_per_player": 2, "turn_seconds": 60},
    )
    api.ok("POST", f"/matches/{match['id']}/join", as_user=bob)

    # Starting the match armed one durable job, due at the turn deadline.
    ref = store.ref("jobs", match["id"])
    job = store.raw_get(ref)
    assert job is not None
    started = store.get_match(match["id"])
    assert started.turn_deadline is not None
    assert job["due_at"] == started.turn_deadline

    # The deadline passes with nobody reading or moving in the match; a
    # fresh platform instance (a restarted server) runs the due jobs.
    clock.now += dt.timedelta(seconds=61)
    restarted = ScalablePlatform(
        store=QueryStore(store.client, namespace=store.namespace),
        computer_move_delay_seconds=0,
        clock=clock,
    )
    restarted.run_due_jobs()

    # Another process wrote the result. Read a fresh transaction rather than
    # this store's intentionally stale-while-revalidate non-transactional cache.
    with store.atomic():
        saved = store.get_match(match["id"])
        pending_job = store.raw_get(ref)
    assert (saved.status, saved.end_reason) == ("over", "timed_out")
    assert [t.user_id for t in saved.timeouts] == [bob]
    # Bob held the turn, so the whole 4-token pot went to Alice.
    assert saved.token_pot == 0
    assert sorted(saved.token_payouts.values()) == [4]
    assert pending_job is None


@pytest.mark.parametrize("mode", ["expire-check-in", "start-and-expire-bank"])
def test_friend_match_configured_clock_is_durable(store, mode):
    import datetime as dt
    from typing import cast

    from fastapi import FastAPI

    now = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    api = api_for(store)
    platform = cast(FastAPI, api.client.app).state.platform
    platform._clock = lambda: now
    alice = api.new_user("alice", tokens=10)
    bob = api.new_user("bob", tokens=10)
    game_id = api.new_game(owner=alice, allowed_player_counts=(2,))
    options = {"ready_seconds": 20, "turn_seconds": 60, "bank_seconds": 5, "delay_seconds": 2}
    match = api.ok("POST", "/matches", as_user=alice,
                   json={"game_id": game_id, "bet_per_player": 2, "timing": options})
    path = f"/matches/{match['id']}"
    waiting = api.ok("POST", f"{path}/join", as_user=bob)
    assert waiting["status"] == "waiting_for_players"
    assert waiting["ready_by"] == "2026-01-01T00:00:20Z"
    assert waiting["turn_deadline"] is None
    checked_in = api.ok("POST", f"{path}/ready", as_user=alice)
    assert checked_in["status"] == "waiting_for_players"
    assert checked_in["ready_player_indices"] == [1]
    assert api.request("POST", f"{path}/start", as_user=alice).status_code == 403
    job_ref = store.ref("jobs", match["id"])
    if mode == "start-and-expire-bank":
        now += dt.timedelta(seconds=4)
        playing = api.ok("POST", f"{path}/ready", as_user=bob)
        assert playing["status"] == "ongoing" and "ready_by" not in playing
        assert playing["turn_deadline"] == "2026-01-01T00:00:11Z"
        assert playing["time_banks_ms"] == [5000, 5000]
        now += dt.timedelta(seconds=7)
    else:
        now += dt.timedelta(seconds=20)
    assert store.raw_get(job_ref)["due_at"] == now

    restarted = ScalablePlatform(store=QueryStore(store.client, namespace=store.namespace), clock=lambda: now)
    restarted.run_due_jobs()
    with store.atomic():
        finished = store.get_match(match["id"])
        assert store.raw_get(job_ref) is None
    assert finished is not None and finished.end_reason == "timed_out"
    assert finished.outcome == {"kind": "win", "winner_indices": [1]}
    assert finished.timeouts[0].user_id == bob
    expected = [4] if mode == "start-and-expire-bank" else [2, 2]
    assert finished.token_payouts and sorted(finished.token_payouts.values()) == expected


def test_seed_resume_is_idempotent_and_budget_is_checked_before_writes(store):
    from game_platform.scaling_tools import seed

    with pytest.raises(ValueError):
        seed(
            store,
            run_id="budget",
            users=2,
            games=1,
            matches=5,
            moves_per_match=3,
            max_writes=1,
        )
    assert store.counts() == {}
    args = dict(
        run_id="tiny", users=2, games=1, matches=5, moves_per_match=3, max_writes=1000
    )
    seed(store, **args)
    counts = store.counts()
    assert counts["matches_total"] == 5 and counts["moves_total"] == 15
    seed(store, **args)
    assert store.counts() == counts


def test_seed_resume_does_not_reset_existing_user(store):
    from game_platform.scaling_tools import seed

    args = dict(
        run_id="resume-user",
        users=2,
        games=1,
        matches=0,
        moves_per_match=0,
        max_writes=1000,
    )
    seed(store, **args)
    user = store.get_user("synthetic-resume-user-user-1")
    store.put_user(replace(user, token_balance=17))
    # Simulate an older checkpoint left behind after this user was written.
    manifest = store.ref("seed_runs", "resume-user")
    saved = store.raw_get(manifest)
    store.raw_put(manifest, {**saved, "users_done": 1, "complete": False})
    seed(store, **args)
    assert store.get_user(user.id).token_balance == 17


def test_match_writes_remove_obsolete_audience_and_matchmaking_metadata(store):
    api = api_for(store)
    owner = api.new_user("owner")
    match_id = api.new_match(owner=owner, game_id=api.new_game(owner=owner))
    ref = store.ref("matches", match_id)

    def assert_metadata():
        raw = ref.get().to_dict()
        payload = json.loads(raw["json"])
        for record in (raw, payload):
            assert not {"private", "joinable", "matchmaking_player_count"} & record.keys()

    assert_metadata()
    raw = ref.get().to_dict()
    payload = {**json.loads(raw["json"]), "private": True, "matchmaking_player_count": 2}
    ref.set({**raw, "private": True, "joinable": False, "json": json.dumps(payload)})
    cold = QueryStore(store.client, namespace=store.namespace)
    try:
        legacy = cold.get_match(match_id)
        assert not hasattr(legacy, "private")
        cold.put_match(legacy)
        assert_metadata()
        restarted = api_for(cold)
        restarted.passwords_by_user_id = api.passwords_by_user_id
        match = restarted.ok("GET", f"/matches/{match_id}")
        assert match["id"] == match_id and "private" not in match
    finally:
        cold.close()


def test_payout_ledger_and_lost_response_retry_are_atomic(store):
    from game_platform.tests.test_server_matches import _create_game, _start, _move

    api = api_for(store)
    alice, bob = api.new_user("alice", tokens=10), api.new_user("bob", tokens=10)
    match = _start(api, alice, _create_game(api, alice), joiner=bob, max_loss=10)
    for user, add in [(alice, 3), (bob, 3), (alice, 1), (bob, 1)]:
        assert _move(api, match, as_user=user, add=add).status_code == 201
    platform = api.client.app.state.platform
    args = dict(
        caller_id=alice,
        match_id=match,
        move={"add": 2},
        expected_move_count=4,
        request_id="winning-move",
    )
    platform.make_move(**args)
    platform.make_move(**args)
    assert store.get_user(alice).token_balance == 20
    assert store.get_user(bob).token_balance == 0
    platform.run_token_ledger()
    ledger = [doc.to_dict() for doc in store.collection("token_ledger").stream()]
    assert 10 + sum(row["amount"] for row in ledger if row["user_id"] == alice) == 20
    assert all(row["match_id"] == match for row in ledger)
    assert len(store.get_match(match).moves) == 5


def test_private_history_is_view_filtered_and_v1_routes_serve_the_same_match(store):
    from game_platform.tests.test_server_matches import _create_game, _start, _move

    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    match = _start(api, alice, _create_game(api, alice), joiner=bob)
    assert _move(api, match, as_user=alice, add=1).status_code == 201
    history = api.ok("GET", f"/v2/matches/{match}/history?limit=1", as_user=bob)
    assert history["items"][0]["new_state"] == {
        "count": 1,
        "your_secret": "secret-of-" + bob,
    }
    assert "secrets" not in history["initial_state"]
    # The plain routes serve the same one-match history (moves are read
    # in bounded chunks behind the lazy history), view-filtered the same
    # way: Bob's new_state below is his view, never the full state.
    moves = api.ok("GET", f"/matches/{match}/moves", as_user=bob)
    assert [move["new_state"]["count"] for move in moves] == [1]
    full = api.ok("GET", f"/matches/{match}/history", as_user=bob)
    assert [move["new_state"]["count"] for move in full["moves"]] == [1]


def test_export_resume_validation_and_cleanup_are_bounded(store, tmp_path):
    from game_platform.scaling_tools import seed
    from game_platform.scaling_maintenance import (
        export_namespace,
        validate_matches,
        cleanup,
    )

    seed(
        store,
        run_id="maintenance",
        users=2,
        games=1,
        matches=3,
        moves_per_match=2,
        max_writes=1000,
    )
    result = validate_matches(store, limit=2)
    assert result["matches"] == 2 and result["moves"] == 4 and result["next_cursor"]
    assert (
        validate_matches(store, limit=2, cursor=result["next_cursor"])["matches"] == 1
    )
    exported = export_namespace(store, tmp_path)
    assert exported == export_namespace(store, tmp_path)
    match = store.page("matches", limit=1).items[0]
    store.delete_match(match.id)
    assert store.get_match(match.id) is None
    cleanup(store, limit=1)
    cleanup(store, limit=1)
    assert list(store.ref("matches", match.id).collection("moves").stream()) == []
    assert store.counts()["matches_total"] == 2


def test_outbox_rollback_does_not_deliver_notifications(store):
    from game_platform.scaling_service import OutboxNotifier
    from game_platform.push import PushMessage
    from game_platform.models import WebPushSubscription
    import datetime as dt
    from unittest.mock import Mock

    target = Mock()
    notifier = OutboxNotifier(store, target)
    now = dt.datetime.now(dt.timezone.utc)
    subscription = WebPushSubscription(
        id="sub",
        user_id="user",
        endpoint="https://example.invalid/push",
        p256dh="public",
        auth="auth",
        created_at=now,
        updated_at=now,
    )
    message = PushMessage(
        subscription=subscription,
        title="Your turn",
        body="Play",
        url="/portal",
        tag="match",
    )
    # The store buffers outbox records exactly like the state change.
    with pytest.raises(RuntimeError):
        with store.atomic():
            notifier.enqueue([message])
            raise RuntimeError("failed game update")
    assert list(store.collection("outbox").stream()) == []
    target.enqueue.assert_not_called()
    platform = ScalablePlatform(store=store, push_notifier=target)
    notifier.enqueue([message])
    platform.run_outbox()
    platform.run_outbox()
    target.deliver.assert_called_once_with(message)
    assert list(store.collection("outbox").stream()) == []


def test_export_does_not_include_an_overlapping_namespace(store, tmp_path):
    from game_platform.scaling_maintenance import export_namespace

    other = QueryStore.initialize(store.client, namespace=store.namespace + "_team")
    other.raw_put(other.ref("users", "private"), {"secret": "must-not-export"})
    export_namespace(store, tmp_path)
    assert not any(
        "must-not-export" in path.read_text(encoding="utf-8")
        for path in tmp_path.glob("*.jsonl")
    )


def test_completed_export_detects_same_size_corruption(store, tmp_path):
    from game_platform.scaling_maintenance import export_namespace

    api_for(store).new_user("export user")
    export_namespace(store, tmp_path)
    path = tmp_path / (store.namespace + "_users.jsonl")
    data = path.read_bytes()
    assert data
    path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(ValueError, match="checksum"):
        export_namespace(store, tmp_path)


def test_dashboard_rebuild_resumes_and_publishes_only_complete_report(store):
    from game_platform.scaling_dashboard import rebuild, current
    from game_platform.scaling_tools import seed

    seed(
        store,
        run_id="dashboard",
        users=2,
        games=1,
        matches=3,
        moves_per_match=2,
        max_writes=1000,
    )
    with patch.object(store, "_read_moves", side_effect=AssertionError("history scan")):
        result = rebuild(store, run_id="first", max_records=2)
        assert not result["complete"] and current(store) is None
        for _ in range(10):
            result = rebuild(store, run_id="first", max_records=2)
            assert result["processed"] <= 2
            if result["complete"]:
                break
        assert result["complete"]
        snapshot = current(store)
        assert snapshot["counts"]["users"] == 2
        assert snapshot["counts"]["matches"] == 3
        assert snapshot["counts"]["moves"] == 6
        assert rebuild(store, run_id="first", max_records=2)["processed"] == 0
        rebuild(store, run_id="second", max_records=1)
        assert current(store) == snapshot


def test_historical_activity_runs_quickjs_and_resumes_without_duplicates(store):
    from game_platform.scaling_activity import generate

    args = dict(run_id="played", users=8, games=2, matches=20, max_writes=20000)
    result = generate(store, **args)
    assert result["complete"]
    counts = store.counts()
    assert counts["matches_total"] == 20 and counts["moves_total"] > 0
    assert counts["matches_over"] > 0
    generate(store, **args)
    assert store.counts() == counts
    page = store.page("matches", limit=100)
    assert all(match.created_at.month == 9 for match in page.items)
    for match in page.items:
        assert match.match_kind == "multiplayer"
        assert len(match.seats) >= 2 and all(seat.kind == "human" for seat in match.seats)
        if match.moves:
            assert all(move.move is not None for move in match.moves)
            assert match.moves[-1].new_state == match.state


def test_dashboard_historical_window_keeps_anchor_on_resume(store):
    import datetime as dt
    from game_platform.scaling_dashboard import rebuild, current

    api = api_for(store)
    uid = api.new_user("historical")
    store.put_user(
        replace(
            store.get_user(uid),
            created_at=dt.datetime(2026, 9, 15, tzinfo=dt.timezone.utc),
        )
    )
    assert not rebuild(store, run_id="september", max_records=1, as_of="2026-09-30")[
        "complete"
    ]
    with pytest.raises(ValueError, match="date changed"):
        rebuild(store, run_id="september", as_of="2026-10-01")
    assert rebuild(store, run_id="september", as_of="2026-09-30")["complete"]
    assert current(store)["anchor"] == "2026-09-30"
    assert current(store)["days"]["2026-09-15"]["users"] == 1


def _run_until_complete(fn, **kwargs):
    result = None
    for _ in range(1000):
        result = fn(**kwargs)
        if result.get("complete") or result.get("failed"):
            return result
    raise AssertionError(f"job did not finish: {result}")


def test_merge_job_resumes_and_rewrites_everything(store):
    import datetime as dt

    from game_platform.models import LinkedAccount
    from game_platform.scaling_accounts import merge_users

    api = api_for(store)
    alice, bob, carol = (
        api.new_user("alice"),
        api.new_user("bob"),
        api.new_user("carol"),
    )
    game = api.new_game(owner=alice)
    versions_before = store.list_all_game_versions()
    match = api.new_match(owner=alice, game_id=game, joiners=[carol], start=True)
    assert (
        api.move(match, as_user=alice, next_turn=1, state={"pot": 1}).status_code == 201
    )
    source = store.get_user(alice)
    store.put_user(replace(store.get_user(bob), token_balance=11,
                           game_ratings={game: 1600, "other": 1620}))
    store.put_user(
        replace(
            source,
            token_balance=17,
            game_ratings={game: 1616, "other": 1400},
            invited_by_user_id=carol,
            invited_via_match_id="carol-recruitment-match",
            linked_accounts=(
                LinkedAccount(
                    kind="email",
                    identifier="alice@example.com",
                    linked_at=dt.datetime.now(dt.timezone.utc),
                ),
            ),
        )
    )
    from game_platform.recruitment_history import record_attribution
    record_attribution(store, alice, carol, via_match_id="carol-recruitment-match",
                       at=dt.datetime.now(dt.timezone.utc))
    calls = 0
    result = None
    for _ in range(1000):
        calls += 1
        result = merge_users(
            store, run_id="merge-1", source_id=alice, into_id=bob, max_records=1
        )
        if result["complete"]:
            break
    assert result and result["complete"] and calls > 1  # resumable, not one shot
    assert not hasattr(store.get_game(game), "owner_user_id")
    assert store.list_all_game_versions() == versions_before
    merged = store.get_match(match)
    seat = merged.seat_of(bob)
    assert seat is not None and seat.logic_player_id == alice
    assert merged.seat_of(alice) is None and merged.owner_user_id == bob
    assert [move.made_by_user_id for move in merged.moves] == [bob]
    assert store.get_user(alice).replaced_by_user_id == bob
    assert store.get_user(alice).linked_accounts == ()
    survivor = store.get_user(bob)
    assert survivor.token_balance == 28
    assert survivor.game_ratings == {game: 1616, "other": 1620}
    assert store.get_user(alice).token_balance == 0
    assert store.get_user(alice).game_ratings == {}
    assert [a.identifier for a in survivor.linked_accounts] == ["alice@example.com"]
    assert survivor.invited_by_user_id == carol
    assert store.find_linked_account("email", "alice@example.com").id == bob
    # A completed job is a no-op when re-run.
    assert merge_users(store, run_id="merge-1", max_records=1)["processed"] == 0


def test_online_merge_preserves_signin_balances_library_and_logic_ids_without_global_scans(
    store,
):
    import datetime as dt
    from game_platform.models import LinkedAccount

    api = api_for(store)
    alice, bob, carol = (api.new_user(x) for x in ("alice", "bob", "carol"))
    game = api.new_game(owner=alice)
    versions_before = store.list_all_game_versions()
    match = api.new_match(owner=alice, game_id=game, joiners=[carol], start=True)
    assert (
        api.move(match, as_user=alice, next_turn=1, state={"turn": 1}).status_code
        == 201
    )
    now = dt.datetime.now(dt.timezone.utc)
    store.put_user(
        replace(
            store.get_user(alice),
            token_balance=17,
            linked_accounts=(
                LinkedAccount(
                    kind="email", identifier="alice@example.com", linked_at=now
                ),
            ),
        )
    )
    store.put_user(
        replace(
            store.get_user(bob),
            token_balance=11,
            linked_accounts=(
                LinkedAccount(kind="google", identifier="google-bob", linked_at=now),
            ),
        )
    )
    api.request("PUT", f"/v2/users/me/saved-games/{game}", as_user=alice)
    with (
        patch.object(
            store,
            "list_all_game_versions",
            side_effect=AssertionError("global versions"),
        ),
        patch.object(
            store, "list_all_matches", side_effect=AssertionError("global matches")
        ),
        patch.object(store, "list_users", side_effect=AssertionError("global users")),
    ):
        merged = api.ok(
            "POST", f"/users/{alice}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=alice
        )
    assert merged["id"] == bob
    assert store.get_user(bob).token_balance == 28
    assert store.get_user(alice).token_balance == 0
    assert store.get_user(bob).friend_ids == {carol}
    assert not store.get_user(alice).previous_opponent_ids
    assert store.find_linked_account("email", "alice@example.com").id == bob
    assert not hasattr(store.get_game(game), "owner_user_id")
    assert store.list_all_game_versions() == versions_before
    result = store.get_match(match)
    assert result.seat_of(bob).logic_player_id == alice
    assert result.moves[0].made_by_user_id == bob
    assert api.ok("GET", "/auth/me", as_user=alice)["user_id"] == bob
    store.put_user(replace(store.get_user(carol), previous_opponent_ids=frozenset({alice})))
    lobby = api.ok("POST", "/matches", as_user=carol, json={"game_id": game, "target_player_count": 2})
    lobby_path = f"/matches/{lobby['id']}"
    listed = api.ok("GET", f"{lobby_path}/previous-opponents", as_user=carol)
    assert [user["user_id"] for user in listed] == [bob]
    started = api.ok("POST", f"{lobby_path}/invite-opponent", as_user=carol, json={"user_id": bob})
    assert [player["user_id"] for player in started["players"]] == [carol, bob]
    assert started["turn_of_player_indices"] == [0]
    assert (
        api.ok("GET", "/v2/users/me/saved-games", as_user=bob)["items"][0]["id"] == game
    )


def test_link_history_includes_hidden_matches_but_skips_deleted_records(store):
    api = api_for(store)
    platform = api.client.app.state.platform
    owner = api.new_user("Player")
    match_id = api.new_match(owner=owner, game_id=api.new_game(owner=owner))
    with store.atomic():
        store.put_match(replace(store.get_match(match_id), hidden_for_user_ids=frozenset({owner})))
    with store.atomic():
        assert platform._has_link_history(owner)
        store.delete_match(match_id)
    with store.atomic():
        assert not platform._has_link_history(owner)


def test_online_merge_waits_for_shared_live_match_before_any_changes(store):
    api = api_for(store)
    alice, bob = (api.new_user(x) for x in ("alice", "bob"))
    game = api.new_game(owner=alice)
    api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    response = api.request(
        "POST", f"/users/{alice}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=alice
    )
    assert response.status_code == 409
    assert "wait until shared matches end" in response.json()["detail"]
    assert store.get_user(alice).replaced_by_user_id is None
    assert not hasattr(store.get_game(game), "owner_user_id")


def test_merge_job_waits_for_shared_active_match_without_mutating(store):
    from game_platform.scaling_accounts import merge_users

    api = api_for(store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    result = _run_until_complete(
        merge_users,
        store=store,
        run_id="merge-2",
        source_id=alice,
        into_id=bob,
        max_records=3,
    )
    assert result["failed"] == "shared_active_match"
    assert not hasattr(store.get_game(game), "owner_user_id")
    assert store.get_user(alice).replaced_by_user_id is None


def test_delete_job_resumes_and_removes_the_user(store):
    from game_platform.scaling_accounts import delete_user

    api = api_for(store)
    carol, dave, erin = (
        api.new_user("carol"),
        api.new_user("dave"),
        api.new_user("erin"),
    )
    game = api.new_game(owner=carol)
    owned_match = api.new_match(owner=carol, game_id=game)
    other_game = api.new_game(owner=erin)
    versions_before = store.list_all_game_versions()
    shared_match = api.new_match(
        owner=erin, game_id=other_game, joiners=[carol], start=True
    )
    store.put_user(replace(store.get_user(dave), invited_by_user_id=carol))
    platform = ScalablePlatform(store=store, computer_move_delay_seconds=0)
    result = _run_until_complete(
        delete_user,
        store=store,
        run_id="delete-1",
        user_id=carol,
        max_records=2,
        platform=platform,
    )
    assert result["complete"]
    assert store.get_user(carol) is None
    assert not store.get_game(game).deleted
    assert store.list_all_game_versions() == versions_before
    assert store.get_match(owned_match) is None
    # Carol leaving Erin's live match ends it (the game forbids mid-match
    # leaves), exactly as the snapshot admin deletion does via leave_match.
    assert store.get_match(shared_match).status == "over"
    assert store.get_user(dave).invited_by_user_id == carol
    assert delete_user(store, run_id="delete-1", max_records=1)["processed"] == 0
    assert not any(x.user_id == carol for x in store.list_experiment_assignments())
    assert not any(x.user_id == carol for x in store.list_experiment_events())


def test_online_account_deletion_preserves_platform_game_versions(store):
    api = api_for(store)
    creator = api.new_user("Former creator")
    game_id = api.new_game(owner=creator)
    first = store.get_game(game_id)
    store.add_game_version(replace(first, version=2, name="Updated platform game"))
    versions_before = store.list_all_game_versions()
    platform = api.client.app.state.platform
    with patch.object(store, "list_games", side_effect=AssertionError("account queried games")):
        platform.admin_delete_user(creator)
    assert store.get_user(creator) is None
    assert not store.get_game(game_id).deleted
    assert store.list_all_game_versions() == versions_before


def test_experiment_hooks_do_not_scan_all_users_or_events(store):
    api = api_for(store)
    with (
        patch.object(
            store, "list_users", side_effect=AssertionError("global users scan")
        ),
        patch.object(
            store,
            "list_experiment_events",
            side_effect=AssertionError("global events scan"),
        ),
    ):
        owner = api.new_user("owner")
        other = api.new_user("other")
        api.new_match(
            owner=owner, game_id=api.new_game(owner=owner), joiners=[other], start=True
        )


def test_campaign_signup_metadata_is_queryable_for_match_attribution(store):
    from game_platform.service import CAMPAIGN_EXPERIMENT_ID

    api = api_for(store)
    user = api.new_user("campaign user")
    platform = api.client.app.state.platform
    campaign = platform._active_experiment(CAMPAIGN_EXPERIMENT_ID)
    platform.record_new_user(user_id=user, campaign_code=campaign.variants[0].key)
    events = store.experiment_signups({user}, CAMPAIGN_EXPERIMENT_ID)
    assert len(events) == 1 and events[0].user_id == user


def test_large_library_pages_do_not_grow_the_user_record(store):
    api = api_for(store)
    owner, other = api.new_user("library owner"), api.new_user("other")
    game = store.get_game(api.new_game(owner=owner))
    ids = set()
    for i in range(105):
        gid = f"library-game-{i}"
        store.add_game_version(replace(game, id=gid))
        assert (
            api.request(
                "PUT", f"/v2/users/me/saved-games/{gid}", as_user=owner
            ).status_code
            == 204
        )
        ids.add(gid)
    assert store.get_user(owner).saved_game_ids == ()
    # The v1 list serves the whole library too: entries are read in bounded
    # pages behind it, however many games the user saved.
    saved = api.ok("GET", "/users/me/saved-games", as_user=owner)
    assert {game["id"] for game in saved} == ids
    found, cursor = set(), None
    while True:
        result = api.ok(
            "GET",
            "/v2/users/me/saved-games",
            as_user=owner,
            params={"cursor": cursor} if cursor else None,
        )
        assert len(result["items"]) <= 50
        assert all("code" not in game for game in result["items"])
        found.update(game["id"] for game in result["items"])
        cursor = result["next_cursor"]
        if not cursor:
            break
    assert found == ids
    assert api.ok("GET", "/v2/users/me/saved-games", as_user=other)["items"] == []
    api.request("DELETE", "/v2/users/me/saved-games/library-game-0", as_user=owner)
    assert store.counts()["libraries_total"] == 104


def test_library_normalization_and_account_jobs_preserve_saved_games(store):
    from game_platform.scaling_library import normalize
    from game_platform.scaling_accounts import merge_users, delete_user

    api = api_for(store)
    owner, target = api.new_user("owner"), api.new_user("target")
    game = api.new_game(owner=owner)
    store.put_user(replace(store.get_user(owner), saved_game_ids=(game,)))
    # The first read normalizes the legacy library lazily — no offline job
    # and no refusal — and the offline command afterwards is a no-op.
    assert (
        api.ok("GET", "/v2/users/me/saved-games", as_user=owner)["items"][0]["id"]
        == game
    )
    assert store.get_user(owner).saved_game_ids == ()
    _run_until_complete(normalize, store=store, run_id="normalize", max_records=1)
    assert (
        api.ok("GET", "/v2/users/me/saved-games", as_user=owner)["items"][0]["id"]
        == game
    )
    _run_until_complete(
        merge_users,
        store=store,
        run_id="library-merge",
        source_id=owner,
        into_id=target,
        max_records=2,
    )
    assert (
        api.ok("GET", "/v2/users/me/saved-games", as_user=target)["items"][0]["id"]
        == game
    )
    assert (
        api.ok("GET", "/v2/users/me/saved-games", as_user=owner)["items"][0]["id"]
        == game
    )
    _run_until_complete(
        delete_user, store=store, run_id="library-delete", user_id=target, max_records=2
    )
    assert store.counts()["libraries_total"] == 0


def test_offline_experiment_report_matches_legacy_metrics_and_resumes(store):
    from game_platform.scaling_experiment_report import rebuild, current
    from game_platform.service import GamePlatform, CAMPAIGN_EXPERIMENT_ID
    from game_platform.models import Experiment, ExperimentAssignment, ExperimentEvent, ExperimentVariant
    import datetime as dt

    api = api_for(store)
    owner, other = api.new_user("owner"), api.new_user("other")
    platform = api.client.app.state.platform
    campaign = platform._active_experiment(CAMPAIGN_EXPERIMENT_ID)
    platform.record_campaign_click(campaign_code=campaign.variants[0].key)
    platform.record_campaign_click(campaign_code=campaign.variants[0].key)
    platform.record_new_user(user_id=owner, campaign_code=campaign.variants[0].key)
    api.new_match(
        owner=owner, game_id=api.new_game(owner=owner), joiners=[other], start=True
    )
    now = dt.datetime.now(dt.timezone.utc)
    retired = Experiment(
        id="ui-skins", name="Historical experiment", kind="skin", active=True,
        variants=(ExperimentVariant(id="old", name="Old", key="old"),),
        created_at=now, updated_at=now,
    )
    store.put_experiment(retired)
    store.put_experiment_assignment(ExperimentAssignment(
        user_id=owner, experiment_id=retired.id, variant_id="old", assigned_at=now,
    ))
    store.put_experiment_event(ExperimentEvent(
        id="historical-signup", experiment_id=retired.id, variant_id="old",
        kind="signup", user_id=owner, occurred_at=now,
    ))
    expected = GamePlatform(store=store).experiment_stats()
    assert current(store) is None
    assert rebuild(store, run_id="metrics", max_records=1)["complete"] is False
    assert current(store) is None
    _run_until_complete(rebuild, store=store, run_id="metrics", max_records=2)
    actual = current(store)
    assert actual["campaign_experiment"] == expected["campaign_experiment"]
    assert "skin_experiment" not in actual
    assert store._get("experiments", retired.id) == retired
    assert store.get_experiment_assignment(user_id=owner, experiment_id=retired.id) is not None
    assert store._get("experiment_events", "historical-signup") is not None
    assert rebuild(store, run_id="metrics", max_records=1)["processed"] == 0
    with (
        patch.object(
            store, "list_users", side_effect=AssertionError("global users scan")
        ),
        patch.object(
            store,
            "list_experiment_events",
            side_effect=AssertionError("global events scan"),
        ),
    ):
        assert platform.experiment_stats() == actual


def test_generic_worker_wakes_for_work_without_half_second_idle_polling(store):
    import threading, time

    platform = ScalablePlatform(store=store)
    ran = threading.Event()
    with (
        patch.object(platform, "run_due_jobs", side_effect=lambda: ran.set()) as jobs,
        patch.object(platform, "run_outbox"),
    ):
        platform.resume_computer_moves()
        try:
            assert ran.wait(3)
            time.sleep(0.8)
            assert jobs.call_count == 1
            ran.clear()
            platform._wake_after(0.1)
            assert ran.wait(3)
            assert jobs.call_count == 2
        finally:
            platform.close_workers()


def test_offline_metrics_use_live_experiment_configuration_after_admin_changes(store):
    from game_platform.scaling_experiment_report import rebuild, current

    api = api_for(store)
    api.new_user("existing")
    _run_until_complete(rebuild, store=store, run_id="live-config", max_records=20)
    old = store._get("experiments", "ad-campaigns")
    added = replace(
        old.variants[0], id="new-variant", key="new-variant", name="New variant"
    )
    store.put_experiment(
        replace(
            old, name="Updated name", active=False, variants=(*old.variants[1:], added)
        )
    )
    result = current(store)
    campaign = result["campaign_experiment"]
    assert campaign["name"] == "Updated name"
    assert campaign["active"] is False
    assert old.variants[0].id not in {v["variant_id"] for v in campaign["variants"]}
    assert (
        next(v for v in campaign["variants"] if v["variant_id"] == added.id)["assigned"]
        == 0
    )
    assert result["configuration_consistency"] == "live"


def test_translation_bundles_on_the_emulator_merge_entries_and_load_in_one_query(store):
    import datetime as dt
    from game_platform.models import Translation
    from game_platform.translation import text_hash

    def row(source, text="", locale="es"):
        return Translation(
            locale=locale,
            source_hash=text_hash(source),
            source=source,
            text=text or f"[{locale}] {source}",
            provider="google",
            created_at=dt.datetime.now(dt.timezone.utc),
        )

    other = QueryStore(store.client, namespace=store.namespace)
    store.put_translations([row("One"), row("Two")])
    other.put_translations([row("Three")])  # a merge: it must not erase One and Two
    store.delete_translation("es", text_hash("Two"))
    store.delete_translation("fr", text_hash("never there"))  # no document: no error
    fresh = QueryStore(store.client, namespace=store.namespace)
    with patch.object(fresh.client, "get_all", side_effect=AssertionError("no per-text reads")):
        found = fresh.list_translations("es")
    assert {item.source for item in found} == {"One", "Three"}
    document = store.client.collection(store.namespace + "_translation_bundles").document("es-000").get()
    assert set(document.to_dict()["entries"]) == {text_hash("One"), text_hash("Three")}


def _counting_firestore_reads():
    """Patches the Firestore client so every read round trip is counted: a document
    get, a query, or a batched get."""
    import contextlib

    from google.cloud.firestore_v1.client import Client
    from google.cloud.firestore_v1.document import DocumentReference
    from google.cloud.firestore_v1.query import Query

    reads = []

    @contextlib.contextmanager
    def counting():
        patches = []
        for cls, name in ((DocumentReference, "get"), (Query, "stream"), (Client, "get_all")):
            original = getattr(cls, name)

            def counted(self, *args, _original=original, _name=name, **kwargs):
                reads.append(_name)
                return _original(self, *args, **kwargs)

            patches.append(patch.object(cls, name, counted))
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            yield

    return reads, counting


def test_every_feedback_call_reads_firestore_at_most_twice_and_is_fast(store):
    import time

    api = api_for(store)
    ann, bob = api.new_user("ann"), api.new_user("bob")
    game = api.new_game(owner=bob)
    match = api.new_match(owner=bob, game_id=game, joiners=[ann], start=True)
    reads, counting = _counting_firestore_reads()
    calls = [
        ("POST", "/feedback", {"kind": "problem", "target_type": "user", "target_id": bob, "text": "bad name"}),
        ("POST", "/feedback", {"kind": "bug", "target_type": "game", "target_id": game, "text": "it flickers"}),
        ("POST", "/feedback", {"kind": "suggestion", "target_type": "match", "target_id": match, "text": "an undo"}),
        ("POST", "/feedback", {"kind": "bug", "target_type": "platform", "text": "the menu is slow"}),
        # A repeat (an update) and a refusal cost the same.
        ("POST", "/feedback", {"kind": "bug", "target_type": "game", "target_id": game, "text": "it still flickers"}),
        ("POST", "/feedback", {"kind": "bug", "target_type": "user", "target_id": ann, "text": "me, myself"}),
        ("GET", "/admin/feedback", None),
        ("GET", "/admin/feedback", {"kind": "bug", "target_type": "game"}),
    ]
    for method, path, body in calls:
        reads.clear()
        with counting():
            started = time.perf_counter()
            if method == "POST":
                response = api.request(method, path, as_user=ann, json=body)
            else:
                response = api.request(method, path, params=body)
            took = time.perf_counter() - started
        assert response.status_code in (200, 201, 400), response.text
        # A POST is the login check plus one batch; the admin listing is two queries.
        assert len(reads) <= 2, (method, path, body, reads)
        assert took < 1, (method, path, took)
    assert api.ok("GET", "/admin/feedback")["count"] == 4


def test_the_daily_feedback_limit_spans_midnight_in_query_mode(store):
    import datetime as dt

    from game_platform.service import TooManyRequestsError

    now = [dt.datetime(2026, 1, 1, 23, 0, tzinfo=dt.timezone.utc)]
    platform = ScalablePlatform(store=store, clock=lambda: now[0], computer_move_delay_seconds=0)
    ann = platform.create_user(display_name="ann").id
    targets = [platform.create_user(display_name=f"user {n}").id for n in range(21)]

    def send(target, text="spam account"):
        return platform.send_feedback(
            caller_id=ann, kind="problem", target_type="user", target_id=target, text=text
        )

    for target in targets[:20]:
        send(target)
        now[0] += dt.timedelta(minutes=1)
    now[0] = dt.datetime(2026, 1, 2, 2, 0, tzinfo=dt.timezone.utc)  # the next day
    with pytest.raises(TooManyRequestsError):
        send(targets[20])
    updated, created = send(targets[0], "still spam")
    assert not created and updated.text == "still spam"
    now[0] = dt.datetime(2026, 1, 2, 23, 0, tzinfo=dt.timezone.utc)  # 24 hours after the first
    assert send(targets[20])[1]
    # The limit document keeps only the last 24 hours.
    entries = store.raw_get(store.ref("feedback_limits", ann))["entries"]
    assert len(entries) == 20


def test_agent_import_roundtrips_query_store(store):
    from game_platform.tests.test_agent_import import payload
    from game_platform.tests.test_game_test_api import play_counter_candidate
    api = api_for(store)
    body = payload()
    _, published = play_counter_candidate(api, body)
    game = api.ok("GET", "/games/" + published["game_id"])
    assert game['published'] is True
    restarted = QueryStore(store.client, namespace=store.namespace)
    saved = restarted.get_game(game['id'])
    assert saved is not None
    assert not hasattr(saved, "owner_user_id")
    assert saved.code == body['client_code']
    assert saved.published is True
    assert saved.import_package is not None
    assert saved.import_package['translations']['es']['display_name'] == body['translations']['es']['display_name']


def test_history_move_privacy_on_query_backend(store):
    from game_platform.tests.test_security_audit import test_history_redacts_private_move_payloads
    test_history_redacts_private_move_payloads(api_for(store))


@pytest.mark.parametrize("phase", ["start", "join"])
def test_lifecycle_payout_settlement_on_query_backend(store, phase):
    from game_platform.tests.test_security_audit import test_game_lifecycle_payouts_are_applied_exactly_once
    test_game_lifecycle_payouts_are_applied_exactly_once(api_for(store), phase)


def test_view_rejection_privacy_on_query_backend(store):
    from game_platform.tests.test_daily_match_security import test_invalid_move_from_view_for_never_exposes_its_diagnostic
    api = api_for(store)
    api.platform = api.client.app.state.platform
    test_invalid_move_from_view_for_never_exposes_its_diagnostic(api)


@pytest.mark.parametrize("seed_version", [1, 2])
@pytest.mark.parametrize("action", ["join", "leave", "preview"])
def test_legacy_lifecycle_rekey_on_query_backend(store, seed_version, action):
    from game_platform.tests.test_daily_match_security import test_legacy_random_stream_is_rekeyed_before_lifecycle_callbacks
    api = api_for(store)
    api.platform = api.client.app.state.platform
    test_legacy_random_stream_is_rekeyed_before_lifecycle_callbacks(api, seed_version, action)


def test_partial_payout_delete_retries_conserve_tokens_on_query_backend(store):
    from game_platform.tests.test_daily_match_security import test_partial_payout_cannot_be_replaced_by_a_player_refund
    api = api_for(store)
    api.platform = api.client.app.state.platform
    test_partial_payout_cannot_be_replaced_by_a_player_refund(api)


@pytest.mark.parametrize("reason", ["revoked", "expired", "started"])
def test_invite_lifecycle_keeps_public_spectator_view_on_query_backend(store, reason):
    from game_platform.tests.test_daily_match_security import test_invite_lifecycle_preserves_private_card_views
    api = api_for(store)
    api.platform = api.client.app.state.platform
    test_invite_lifecycle_preserves_private_card_views(api, reason)


def test_native_firestore_attempts_are_logged_asynchronously(monkeypatch):
    import hashlib
    import queue
    import threading

    from game_platform import firestore_logging
    from game_platform.observability import REQUEST_ID

    emitted = queue.Queue()
    monkeypatch.setattr(firestore_logging.logger, "handle",
                        lambda record: emitted.put((record, threading.get_ident())))
    client = firestore_logging.LoggedFirestoreClient(project="demo-game-platform")
    collection = client.collection("logging_" + uuid.uuid4().hex)
    documents = [collection.document("first"), collection.document("second")]
    token = REQUEST_ID.set("firestore-correlation")
    try:
        batch = client.batch()
        for ref in documents:
            batch.set(ref, {"value": "private"})
        batch.commit()
        assert len(list(client.get_all(documents))) == 2
        assert len(list(collection.stream())) == 2
    finally:
        REQUEST_ID.reset(token)
        client.close()

    for event, rpc, count in [("firestore_write", "Commit", 2),
                              ("firestore_read", "BatchGetDocuments", 2),
                              ("firestore_read", "RunQuery", None)]:
        record, thread = emitted.get(timeout=5)
        assert thread != threading.get_ident()
        assert record._event == event
        expected = {"rpc": rpc, "request_id": "firestore-correlation"}
        if count is not None:
            expected["document_count"] = count
            expected["documents"] = [
                {"collection": collection.id, "path_sha256": hashlib.sha256(ref.path.encode()).hexdigest()}
                for ref in documents
            ]
            expected["documents"].sort(key=lambda item: item["path_sha256"])
            fields = dict(record._fields, documents=sorted(record._fields["documents"],
                                                            key=lambda item: item["path_sha256"]))
        else:
            expected["collections"] = [collection.id]
            fields = record._fields
        assert fields == expected


def test_private_media_survives_migration_and_new_worker(store, tmp_path):
    import hashlib
    import runpy
    from pathlib import Path
    from game_platform import chat_media

    api = api_for(store)
    owner = api.new_user("Owner")
    key = hashlib.sha256(owner.encode()).hexdigest()
    directory = tmp_path / store.namespace / key
    directory.mkdir(parents=True)
    data = b"original" * 90000
    digest = hashlib.sha256(data).hexdigest()
    (directory / digest).write_bytes(data)
    store.raw_put(store.ref("messenger_receipts", "legacy"), {"owner": owner, "attachment_digest": digest})
    migrate = runpy.run_path(str(Path(__file__).parents[1] / "scripts/migrate-chat-media.py"))["migrate"]
    for _ in range(2):
        assert migrate(store.client, store.namespace, tmp_path, apply=True)["verified"] == 1
    assert migrate(store.client, store.namespace, tmp_path, retire=True)["retired"] == 1
    assert not list(directory.iterdir())
    new = b"abcdefgh" * 700000
    chat_media.publish(store, owner, new, lambda _: None)
    cold = QueryStore(store.client, namespace=store.namespace)
    assert chat_media.read(cold, owner, digest)[0] == data
    assert chat_media.read(cold, owner, hashlib.sha256(new).hexdigest())[0] == new
    assert cold.raw_get(cold.ref("storage_usage", owner))["media_bytes"] == len(new) + len(data)


@pytest.fixture
def legacy_tournament_format(monkeypatch):
    from game_platform import tournament

    create = tournament.new_edition

    def new_edition(*args, **kwargs):
        row = create(*args, **kwargs)
        row.pop("medium_bots")
        row.pop("single_winner")
        return row

    monkeypatch.setattr(tournament, "new_edition", new_edition)


@pytest.mark.parametrize("mode", [
    "default", "increment", "delay", "simultaneous", "one-no-show", "both-no-show",
    "resign", "missing-game", "missing-game-resume", "zero-move",
])
def test_tournament_entry_clock_bracket_and_private_prize(store, monkeypatch, mode, caplog, legacy_tournament_format):
    """Use a two-place edition to exercise the entire paid flow in one round."""
    import datetime as dt

    from typing import cast

    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from google.api_core.exceptions import Aborted
    from pydantic import SecretStr

    from game_platform import app_content, game_builder_responses, observability, tournament
    from game_platform.match_timing import MatchTiming
    from game_platform.models import LinkedAccount
    from game_platform.store import Store

    api = api_for(store)
    app = cast(FastAPI, api.client.app)
    platform: ScalablePlatform = app.state.platform
    platform._store = cast(Store, observability.TimedStore(store, app.state.monitor))
    now = dt.datetime(2026, 7, 4, 16, 59, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    monkeypatch.setattr(platform, "_tournament_review_key", "test", raising=False)
    monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(tournament, "CAPACITY", 2)
    monkeypatch.setattr(game_builder_responses, "run_responses", lambda *a, **kw: '{"findings":[]}')
    guest = api.new_user("guest")

    def entrant(name):
        user = platform.create_user(display_name=name, linked_accounts=(
            LinkedAccount(kind="email", identifier=name + "@example.test", linked_at=now),
        ))
        store.put_user(replace(user, token_balance=400))
        api.passwords_by_user_id[user.id] = user.password
        return user

    a, b = entrant("Anna"), entrant("Beth")
    game = platform.get_game(api.new_game(owner=guest, allowed_player_counts=(2,)))
    code = game.game_code
    assert code
    discovery = api.ok("GET", f"/tournaments/{code}")
    assert discovery["status"] == "closed"
    gift = SecretStr("TEST-TOURNAMENT-PRIZE")
    denomination = 35 if mode == "default" else 20
    fee = 350 if mode == "default" else tournament.ENTRY
    monkeypatch.setattr(app_content, "tournaments",
                        app_content.TournamentSettings(gift_card_usd=denomination, entry_tokens=fee))
    pending_prize = mode == "default"
    if not pending_prize:
        assert tournament.load_cards(store, [gift, gift], denomination) == {"added": 1, "available": 1}
    timing = None
    if mode == "increment":
        timing = MatchTiming(bank_seconds=9, increment_seconds=10)
    if mode == "delay":
        timing = MatchTiming(bank_seconds=9, delay_seconds=10, turn_seconds=None)
    if mode == "simultaneous":
        timing = MatchTiming(bank_seconds=None)
    opened = tournament.open_tournament(platform, game, code, tournament.OpenTournament(
        rules="Players agree to compete fairly and play each turn.", timing=timing,
        allow_pending_prize=pending_prize,
    ))
    assert opened
    edition = opened["id"]
    entry_url = f"/tournaments/{code}/enter"
    legacy_body = {"tournament_id": edition, "accept_rules": True}
    response = api.request("POST", entry_url, as_user=guest, json=legacy_body)
    assert response.status_code == 403
    if fee != tournament.ENTRY:
        response = api.request("POST", entry_url, as_user=a.id, json=legacy_body)
        assert response.status_code == 409
        assert "The entry fee changed" in response.json()["detail"]
        unchanged_account = store.get_user(a.id)
        assert unchanged_account and unchanged_account.token_balance == 400
        assert api.ok("GET", f"/tournaments/{code}")["entrant_count"] == 0
    body = tournament.EntryRequest(tournament_id=edition, accept_rules=True,
                                   entry_tokens=fee if fee != tournament.ENTRY else None)
    assert api.ok("POST", entry_url, as_user=a.id, json=body.model_dump(exclude_none=True)) == {"entered": True}
    assert tournament.registration(platform, code, a.id, body) == {"entered": True}
    first_entry = api.ok("GET", f"/tournaments/{code}", as_user=a.id)
    left = api.ok("POST", f"/tournaments/{code}/leave", as_user=a.id, json={
        "tournament_id": edition, "entry_id": first_entry["withdrawal_entry_id"],
    })
    assert not left["entered"] and left["entrant_count"] == 0
    assert store.get_user(a.id).token_balance == 400
    assert tournament.registration(platform, code, a.id, body) == {"entered": True}
    assert tournament.registration(platform, code, b.id, body) == {"entered": True}
    for entrant_id in (a.id, b.id):
        account = store.get_user(entrant_id)
        assert account and account.token_balance == 400 - fee
    ref = store.ref("tournaments", edition)
    row = store.raw_get(ref)
    assert "operator" not in row
    assert row["gift_card_usd"] == denomination
    personal = api.ok("GET", "/v2/users/me/tournaments", as_user=a.id)
    rewarded, = personal["active"]
    assert (rewarded["id"], rewarded["tier"], rewarded["gift_card_usd"]) == (edition, "gift_card", denomination)
    assert "card" not in rewarded
    assert rewarded["withdrawal_entry_id"] is None
    assert api.ok("GET", f"/tournaments/{code}", as_user=a.id)["withdrawal_entry_id"] is None
    assert row["status"] == "scheduled"
    assert row["start"] == dt.datetime(2026, 7, 5, 17, 0, tzinfo=dt.UTC)
    platform.run_due_jobs()
    assert not store.raw_get(ref)["rounds"]

    now = row["start"] - dt.timedelta(seconds=1)
    platform.run_due_jobs()
    assert not any(getattr(record, "_event", None) == "tournament_needs_attention"
                   for record in caplog.records)

    now = row["start"]
    platform.run_due_jobs()
    start_alerts = [record for record in caplog.records
                    if getattr(record, "_event", None) == "tournament_needs_attention"]
    assert [record.getMessage() for record in start_alerts] == ([
        f"Tournament started without a prize: Upload a ${denomination} gift card "
        f"for {row['name']} before prize settlement."
    ] if pending_prize else [])
    pair = store.raw_get(ref)["rounds"][0]["pairs"][0]
    match = store.get_match(pair["matches"][0]["id"])
    assert match
    assert match.status == "waiting_for_players" and match.turn_deadline is None
    assert match.tournament_id == edition
    assert api.request("GET", f"/invites/{match.invite_code}").json()["usable"] is False
    assert api.request("POST", f"/matches/{match.id}/join", as_user=guest).status_code == 403
    winner, other = (a, b) if match.seats[0].user_id == a.id else (b, a)
    assert api.request("POST", f"/matches/{match.id}/start",
                       as_user=winner.id, password=winner.password).status_code == 403
    path = f"/tournaments/{code}/ready"
    ready = {"tournament_id": edition, "match_code": match.invite_code}
    assert api.request("POST", path, as_user=guest, json=ready).status_code == 403
    assert pair["matches"][0]["ready_by"] == now + dt.timedelta(seconds=300)
    assert row["timing"]["bank_seconds"] == (timing.bank_seconds if timing else 600)
    now += dt.timedelta(seconds=299)
    if mode != "both-no-show":
        for _ in range(2):
            checked_in = api.ok("POST", path, as_user=winner.id, json=ready)
            assert checked_in["rounds"][0]["pairs"][0]["games"][0]["checked_in"]
    assert store.get_match(match.id).status == "waiting_for_players"

    if mode.endswith("no-show"):
        now += dt.timedelta(seconds=1)
        late = api.request("POST", path, as_user=other.id, password=other.password, json=ready)
        assert late.status_code == 409
        platform.run_due_jobs()
        platform.run_due_jobs()
        finished = store.raw_get(ref)["rounds"][0]["pairs"][0]
        assert len(finished["matches"]) == 1 and finished["matches"][0]["result"] == "no_show"
        if mode == "one-no-show":
            assert finished["winner"] == winner.id
            assert tournament.match_winner(store.get_match(match.id)) == winner.id
            platform.run_due_jobs()
            assert store.raw_get(ref)["status"] == "awarded"
        else:
            assert finished["done"] and not finished["winner"]
            for _ in range(3):
                platform.run_due_jobs()
            assert store.raw_get(ref)["status"] == "cancelled"
            assert all(store.get_user(uid).token_balance == 400 for uid in (a.id, b.id))
            assert len(store.raw_get(tournament.inventory_ref(store, denomination))["available"]) == 1
        assert not any(getattr(record, "_event", None) == "tournament_needs_attention"
                       for record in caplog.records)
        return

    api.ok("POST", path, as_user=other.id, json=ready)
    if mode in ("missing-game", "missing-game-resume"):
        with monkeypatch.context() as unavailable:
            unavailable.setattr(store, "get_game_version", lambda *_args, **_kwargs: None)
            platform.run_due_jobs()
        paused = store.raw_get(ref)
        assert paused["status"] == "paused"
        assert paused["rounds"][0]["pairs"][0]["matches"][0]["result"] == "missing"
        if mode == "missing-game-resume":
            now += dt.timedelta(seconds=2)
            response = api.local.post(f"/admin/tournaments/{edition}/resume")
            assert response.status_code == 200, response.text
            assert response.json() == {"queued": True}
            platform.run_due_jobs()
            resumed = store.raw_get(ref)
            assert resumed["status"] == "playing"
            record, = resumed["rounds"][0]["pairs"][0]["matches"]
            assert record["id"] == match.id and record["started"] and record["result"] is None
            started = store.get_match(match.id)
            assert started is not None and started.status == "ongoing"
            assert started.turn_deadline == now + dt.timedelta(seconds=60)
            return
        assert tournament.resolve(platform, edition, tournament.ResolvePair(
            pair=0, winner_index=0, reason="Game version unavailable",
        )) == {"resolved": True}
        resolved = store.raw_get(ref)
        assert resolved["rounds"][0]["pairs"][0]["winner"] == winner.id
        return
    expected_version = match.game_version
    if mode == "default":
        previous = store.get_game(match.game_id)
        assert previous is not None
        updated = store.add_game_version(replace(previous, version=previous.version + 1))
        expected_version = updated.version
        begin_match = tournament.begin_match
        attempts = []

        def abort_once(platform, pending_match, game):
            assert game.version == updated.version
            begin_match(platform, pending_match, game)
            attempts.append(pending_match.id)
            if len(attempts) == 1:
                raise ConflictError("concurrent update; reload and retry") from Aborted("test contention")

        # Simulate a conflict after staging the board and start notification.
        # A single worker pass must retry while the original lease is valid.
        with monkeypatch.context() as contention:
            contention.setattr(tournament, "begin_match", abort_once)
            platform.run_due_jobs()
        assert attempts == [match.id, match.id]
        for entrant_id in (winner.id, other.id):
            player = store.get_user(entrant_id)
            assert player is not None
            starts = [notice for notice in player.notifications
                      if notice.match_id == match.id and notice.event == "tournament_started"]
            assert len(starts) == 1
    else:
        platform.run_due_jobs()
    match = store.get_match(match.id)
    assert match is not None and match.status == "ongoing"
    assert match.game_version == expected_version
    if mode == "resign":
        path = f"/matches/{match.id}"
        api.ok("POST", path + "/maybeLeave", as_user=other.id)
        api.ok("POST", path + "/playerLeft", as_user=other.id)
        resigned = platform.get_match(match.id)
        assert resigned is not None and tournament.match_winner(resigned) == winner.id
        notices = api.ok("GET", "/users/me/notifications", as_user=winner.id)["items"]
        finished, = (notice for notice in notices
                     if notice["event"] == "match_over" and notice.get("match_id") == match.id)
        assert finished["url"].endswith(f"/match/{match.invite_code}")
        return
    if mode == "zero-move":
        assert match.turn_deadline is not None
        now = match.turn_deadline
        winner, other = other, winner
        monkeypatch.setattr(game_builder_responses, "run_responses",
                            lambda *a, **kw: pytest.fail("A forfeit should settle without integrity review"))
    else:
        turn_limit = {"increment": 9, "delay": 19}.get(mode, 60)
        assert match.turn_deadline == now + dt.timedelta(seconds=turn_limit)
        now += dt.timedelta(seconds=4)
        next_turn = [0, 1] if mode == "simultaneous" else [1]
        moved = platform.make_move(
            caller_id=winner.id, match_id=match.id,
            move={"turn_indices": next_turn}, expected_move_count=0,
        )
        assert moved is not None
        deadline = now + dt.timedelta(seconds=turn_limit)
        if mode == "simultaneous":
            now += dt.timedelta(seconds=4)
            moved = platform.make_move(
                caller_id=winner.id, match_id=match.id, move={"turn_indices": [0, 1]}, expected_move_count=1,
            )
            assert moved is not None
            assert moved.turn_deadline == deadline
        else:
            assert moved.time_banks_ms[0] == {"default": 596000, "increment": 15000, "delay": 9000}[mode]
        now = deadline
    # Read-time enforcement must agree with the durable timeout worker.
    timed_out = platform.get_match(match.id)
    assert timed_out is not None
    assert tournament.match_winner(timed_out) == winner.id
    platform.run_due_jobs()
    platform.run_due_jobs()
    if pending_prize:
        assert store.raw_get(ref)["status"] == "held"
        assert tournament.approve(platform, edition) == {"awarded": False}
        assert tournament.load_cards(store, [gift, gift], denomination) == {"added": 1, "available": 1}
        assert tournament.approve(platform, edition) == {"awarded": True}
        assert store.raw_get(tournament.inventory_ref(store, denomination))["available"] == []
    assert store.raw_get(ref)["status"] == "awarded"

    room = tournament.prize_room_id(edition)
    chat = f"/messenger/rooms/{room}"
    assert api.request("GET", chat, as_user=guest).status_code == 404
    headers = {"X-User-Id": winner.id, "X-User-Password": winner.password}
    response = api.client.get(chat, headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["items"][0]["text"] == (
        f"You won a ${denomination} Amazon.com Gift Card. Claim code: {gift.get_secret_value()}\n"
        "Redeem on Amazon: https://www.amazon.com/g/TESTTOURNAMENTPRIZE?t=SvL"
    )
    inbox = api.client.get("/messenger/inbox", headers=headers).text
    assert gift.get_secret_value() not in inbox and "TESTTOURNAMENTPRIZE" not in inbox
    assert gift.get_secret_value() not in api.request("GET", f"/tournaments/{code}").text
    archive = api.request("GET", "/v2/users/me/tournaments?history=true", as_user=winner.id)
    assert archive.status_code == 200 and archive.json()["items"][0]["id"] == edition
    assert gift.get_secret_value() not in archive.text
    assert tournament.approve(platform, edition) == {"awarded": True}
    assert len(api.client.get(chat, headers=headers).json()["items"]) == 1


def test_four_player_tournament_advances_table_winners_and_awards_the_final(store, monkeypatch, legacy_tournament_format):
    import datetime as dt
    from typing import cast

    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from pydantic import JsonValue, SecretStr

    from game_platform import app_content, game_builder_responses, tournament
    from game_platform.models import GameRules, LinkedAccount
    from game_platform.tests.helpers import ECHO_SERVER_CODE, TEST_DECLARATIVE_UI, TEST_GAME_SCHEMAS

    api = api_for(store)
    app = cast(FastAPI, api.client.app)
    platform: ScalablePlatform = app.state.platform
    now = dt.datetime(2026, 12, 25, 15, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    monkeypatch.setattr(platform, "_tournament_review_key", "test")
    monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(game_builder_responses, "run_responses", lambda *args, **kwargs: '{"findings":[]}')
    game = platform.create_game(
        name="Four-seat tournament fixture", description="",
        rules=GameRules(allowed_player_counts=(4,), allows_join_mid_match=False, allows_leave_mid_match=False),
        code="<div></div>", game_schemas=dict[str, JsonValue](TEST_GAME_SCHEMAS),
        import_package={"declarative_ui": TEST_DECLARATIVE_UI},
        server_code=ECHO_SERVER_CODE.replace(
            "if (m.payouts) result.payouts = m.payouts;",
            """if (m.win) result.outcome = {kind: "win", winner_ids: [playerId]};
    if (m.payouts) result.payouts = m.payouts;""",
        ),
    )
    assert game.game_code
    path = f"/tournaments/{game.game_code}"
    standard = api.ok("GET", path)
    assert (standard["table_size"], standard["minimum"], standard["capacity"]) == (4, 64, 64)
    assert api.ok("GET", path, params={"tier": "regular"})["capacity"] == 16
    assert api.client.get(f"/tournament/{game.game_code}").status_code == 200
    monkeypatch.setattr(tournament, "CAPACITY", 16)
    with local_client(app) as admin:
        opened = admin.post(f"/admin/tournaments/games/{game.game_code}", json={
            "rules": "Play fairly. One player advances from each table.",
            "allow_pending_prize": True,
        })
    assert opened.status_code == 201, opened.text
    edition = opened.json()["id"]
    ref = store.ref("tournaments", edition)
    job_ref = store.ref("jobs", f"tournament:{edition}")

    for index in range(17):
        user = platform.create_user(display_name=f"Player {index}", linked_accounts=(
            LinkedAccount(kind="email", identifier=f"table-player-{index}@example.test", linked_at=now),
        ))
        store.put_user(replace(user, token_balance=1000))
        api.passwords_by_user_id[user.id] = user.password
        response = api.request("POST", path + "/enter", as_user=user.id, json={
            "tournament_id": edition, "accept_rules": True, "entry_tokens": tournament.ENTRY,
        })
        assert response.status_code == (409 if index == 16 else 200), response.text
        if index == 16:
            assert store.get_user(user.id).token_balance == 1000
    assert api.ok("GET", path)["can_enter"] is False

    def drain_jobs():
        for _ in range(24):
            job = store.raw_get(job_ref)
            if not job or job["due_at"] > now:
                return
            platform.run_due_jobs()
        pytest.fail("Four-player tournament jobs did not settle")

    def check_in(record, players):
        for uid in players:
            api.ok("POST", path + "/ready", as_user=uid, json={
                "tournament_id": edition, "match_code": record["code"],
            })

    def finish_match(record):
        match = store.get_match(record["id"])
        assert match.status == "ongoing" and match.target_player_count == 4
        first = record["players"][0]
        winner = record["players"][3]
        platform.make_move(caller_id=first, match_id=match.id, expected_move_count=0, move={"turn_indices": [3]})
        platform.make_move(caller_id=winner, match_id=match.id, expected_move_count=1, move={"win": True})
        return winner

    now = store.raw_get(ref)["start"]
    drain_jobs()
    opening = store.raw_get(ref)["rounds"][0]["pairs"]
    assert len(opening) == 4 and all(len(table["players"]) == 4 for table in opening)
    for table in opening:
        record = table["matches"][0]
        check_in(record, record["players"][1:])
    drain_jobs()
    assert all(store.get_match(table["matches"][0]["id"]).status == "waiting_for_players" for table in opening)
    for table in opening[:3]:
        record = table["matches"][0]
        check_in(record, record["players"][:1])
    drain_jobs()
    winners = [finish_match(table["matches"][0]) for table in opening[:3]]
    last = opening[-1]["matches"][0]
    now = last["ready_by"]
    drain_jobs()
    assert store.raw_get(ref)["status"] == "paused"
    with local_client(app) as admin:
        resolve = f"/admin/tournaments/{edition}/resolve"
        assert admin.post(resolve, json={
            "pair": 3, "winner_index": 0, "reason": "Missed check-in",
        }).status_code == 422
        assert admin.post(resolve, json={
            "pair": 3, "winner_index": 3, "reason": "Adjudicated among checked-in players",
        }).status_code == 200
    winners.append(last["players"][3])
    drain_jobs()
    final = store.raw_get(ref)["rounds"][-1]
    assert len(final["pairs"]) == 1 and final["pairs"][0]["players"] == winners
    now = final["start"]
    drain_jobs()
    match = store.raw_get(ref)["rounds"][-1]["pairs"][0]["matches"][0]
    check_in(match, match["players"])
    drain_jobs()
    champion = finish_match(match)
    now += dt.timedelta(seconds=11)
    drain_jobs()
    assert store.raw_get(ref)["status"] == "held"
    prize = SecretStr("TEST-FOUR-PLAYER-PRIZE")
    tournament.load_cards(store, [prize], app_content.tournaments.gift_card_usd)
    assert tournament.approve(platform, edition) == {"awarded": True}
    assert tournament.reveal(platform, edition, champion)[0] == prize.get_secret_value()
    assert api.ok("GET", path)["runner_up"] is None


def test_facebook_promotion_waives_only_one_entry_and_reports_the_first_group(store, monkeypatch):
    import datetime as dt
    from typing import cast

    from cryptography.fernet import Fernet
    from fastapi import FastAPI

    from game_platform import app_content
    from game_platform.models import LinkedAccount

    api = api_for(store)
    app = cast(FastAPI, api.client.app)
    platform: ScalablePlatform = app.state.platform
    now = dt.datetime(2026, 12, 29, 15, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings())
    guest = api.new_user("Guest")
    games = [platform.get_game(api.new_game(owner=guest, allowed_player_counts=(2,))) for _ in range(2)]
    editions = {}
    with local_client(app) as admin:
        for game in games:
            assert game.game_code
            response = admin.post(f"/admin/tournaments/games/{game.game_code}", json={
                "rules": "Play fairly and accept the tournament rules.",
                "allow_pending_prize": True,
            })
            assert response.status_code == 201, response.text
            editions[game.game_code] = response.json()["id"]
    monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings(facebook_promotions=editions))
    user = platform.create_user(display_name="Facebook Player", linked_accounts=(
        LinkedAccount(kind="email", identifier="campaign@example.test", linked_at=now),
    ))
    store.put_user(replace(user, token_balance=0))
    api.passwords_by_user_id[user.id] = user.password
    first, second = (f"/tournaments/{game.game_code}" for game in games)
    groups = {"facebook_group": "Table Game Group"}
    assert api.request("POST", first + "/facebook-visit", as_user=guest, json=groups).status_code == 403
    for group in (groups, {"facebook_group": "Another Group"}):
        api.ok("POST", first + "/facebook-visit", as_user=user.id, json=group)
    assert store.get_user(user.id).saved_game_ids == (games[0].id,)
    ordinary = api.ok("GET", first)
    promoted = api.ok("GET", first, as_user=user.id)
    assert ordinary["entry_tokens"] == 300
    assert promoted["facebook_waiver_available"] and promoted["entry_tokens"] == 0

    def enter(path, edition, quoted):
        return api.request("POST", path + "/enter", as_user=user.id, json={
            "tournament_id": edition, "entry_tokens": quoted, "accept_rules": True,
        })

    assert enter(first, promoted["id"], 300).status_code == 409
    assert enter(first, promoted["id"], 0).status_code == 200
    entered = api.ok("GET", first, as_user=user.id)
    assert entered["entry_tokens"] == 0 and entered["facebook_waiver_used"]
    api.ok("POST", first + "/leave", as_user=user.id, json={
        "tournament_id": entered["id"], "entry_id": entered["withdrawal_entry_id"],
    })
    assert store.get_user(user.id).token_balance == 0
    assert enter(first, promoted["id"], 0).status_code == 409

    api.ok("POST", second + "/facebook-visit", as_user=user.id, json=groups)
    later = api.ok("GET", second, as_user=user.id)
    assert not later["facebook_waiver_available"] and later["entry_tokens"] == 300
    assert enter(second, later["id"], 0).status_code == 409
    store.put_user(replace(store.get_user(user.id), token_balance=300))
    assert enter(second, later["id"], 300).status_code == 200
    assert store.get_user(user.id).token_balance == 0
    report_path = f"/admin/tournament-promotions/{promoted['id']}"
    with local_client(app, admin=False) as unprivileged:
        assert unprivileged.get(report_path).status_code == 401
    with local_client(app) as admin:
        report = admin.get(report_path)
    assert report.status_code == 200, report.text
    assert report.json()["groups"] == [{
        "facebook_group": "Table Game Group", "verified_accounts": 1,
        "registrations": 1, "free_entries": 1,
    }]

    visitor = platform.create_user(display_name="Visitor", linked_accounts=(
        LinkedAccount(kind="email", identifier="visitor@example.test", linked_at=now),
    ))
    api.passwords_by_user_id[visitor.id] = visitor.password
    api.ok("POST", first + "/facebook-visit", as_user=visitor.id, json=groups)
    assert api.ok("GET", first, as_user=visitor.id)["facebook_waiver_available"]
    with local_client(app) as admin:
        assert admin.post(f"/admin/tournaments/{promoted['id']}/cancel").status_code == 200
    platform.run_due_jobs()
    closed = api.ok("GET", first, as_user=visitor.id)
    assert closed["status"] == "cancelled" and not closed["can_enter"]
    assert not closed["facebook_waiver_available"] and not closed["facebook_waiver_used"]
    assert closed["entry_tokens"] == closed["standard_entry_tokens"] == 300


def test_tournament_history_pages_by_start_and_keeps_prize_details_private(store):
    import datetime as dt

    api = api_for(store)
    start = dt.datetime(2026, 12, 25, 17, tzinfo=dt.UTC)
    code = "tournament-history"
    expected = []
    undated = []
    with store.atomic():
        for index in range(14):
            identity = f"{index:032x}"
            ref = store.ref("tournaments", identity)
            begun = start + dt.timedelta(days=index // 2)
            expected.append((begun, ref.id, identity))
            awarded = index >= 12
            store.raw_put(ref, {
                "id": identity, "code": code, "tier": "regular", "status": "awarded" if awarded else "cancelled",
                "start": begun, "entrants": [{"id": "winner-id", "name": "Winner"}],
                **({"winner": "winner-id", "card": "private-prize"} if awarded else {}),
            })
        store.raw_put(store.ref("tournaments", "current"), {
            "code": code, "tier": "regular", "status": "playing", "start": start + dt.timedelta(days=10),
        })
        other_tier = "00000000000000000000000000000013"
        store.raw_put(store.ref("tournaments", other_tier), {
            "id": other_tier, "code": code, "tier": "gift_card", "status": "cancelled",
        })
        for index in range(20, 31):
            identity = f"{index:032x}"
            ref = store.ref("tournaments", identity)
            undated.append((ref.id, identity))
            store.raw_put(ref, {
                "id": identity, "code": code, "tier": "regular", "status": "cancelled", "entrants": [],
            })
    path = f"/tournaments/{code}/history"
    editions = [identity for _, _, identity in sorted(expected, reverse=True)]
    page = api.ok("GET", path, params={"tier": "regular"})
    assert [item["id"] for item in page["items"]] == editions[:12]
    assert all(set(item) == {"id", "status", "start", "champion"} for item in page["items"])
    assert page["items"][0]["champion"] == "Winner"
    older = api.ok("GET", path, params={"tier": "regular", "cursor": page["next_cursor"]})
    cancellations = [identity for _, identity in sorted(undated)]
    assert [item["id"] for item in older["items"]] == [*editions[12:], *cancellations[:10]]
    oldest = api.ok("GET", path, params={"tier": "regular", "cursor": older["next_cursor"]})
    assert oldest["items"] == [
        {"id": cancellations[-1], "start": None, "status": "cancelled", "champion": None},
    ]
    assert oldest["next_cursor"] is None


def test_tournament_history_has_no_next_page_after_a_full_page_of_dated_cancellations(store):
    import datetime as dt

    api = api_for(store)
    code = "dated-tournament-cancellations"
    start = dt.datetime(2026, 12, 25, 17, tzinfo=dt.UTC)
    editions = [f"{index:032x}" for index in range(12)]
    with store.atomic():
        for index, edition in enumerate(editions):
            store.raw_put(store.ref("tournaments", edition), {
                "id": edition, "code": code, "tier": "regular", "status": "cancelled",
                "start": start + dt.timedelta(days=index),
            })

    page = api.ok("GET", f"/tournaments/{code}/history", params={"tier": "regular"})
    assert [item["id"] for item in page["items"]] == editions[::-1]
    assert page["next_cursor"] is None


def test_tournament_history_includes_an_edition_cancelled_before_scheduling(store, monkeypatch):
    import datetime as dt
    from typing import cast

    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from pydantic import SecretStr

    from game_platform import app_content, tournament

    api = api_for(store)
    platform: ScalablePlatform = cast(FastAPI, api.client.app).state.platform
    monkeypatch.setattr(platform, "_clock", lambda: dt.datetime(2026, 12, 25, 16, tzinfo=dt.UTC))
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())
    game = platform.get_game(api.new_game(owner=api.new_user("Organizer"), allowed_player_counts=(2,)))
    code = game.game_code
    assert code
    tournament.load_cards(store, [SecretStr("TEST-GIFT-CARD")], app_content.tournaments.gift_card_usd)
    opened = tournament.open_tournament(platform, game, code, tournament.OpenTournament(
        rules="Players agree to compete fairly and play each turn.",
    ))
    assert opened is not None
    edition = opened["id"]
    tournament.cancel(platform, edition)
    platform.run_due_jobs()

    bracket = api.ok("GET", f"/tournaments/{code}", params={"edition": edition})
    assert bracket["status"] == "cancelled" and bracket["start"] is None
    history = api.ok("GET", f"/tournaments/{code}/history")
    assert history == {
        "items": [{"id": edition, "start": None, "status": "cancelled", "champion": None}],
        "next_cursor": None,
    }


@pytest.mark.parametrize("keep_current", [False, True], ids=["adopt-legacy", "keep-current"])
def test_review_accounts_can_enter_the_regular_bracket_and_legacy_entries_are_preserved(
    store, monkeypatch, keep_current,
):
    import datetime as dt
    from typing import cast

    from fastapi import FastAPI

    from game_platform import tournament
    from game_platform.models import LinkedAccount
    from game_platform.tournament_migration import LEGACY_RULES, normalize_review_editions

    api = api_for(store)
    platform: ScalablePlatform = cast(FastAPI, api.client.app).state.platform
    now = dt.datetime(2026, 12, 25, 15, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    owner = api.new_user("guest")
    game = platform.get_game(api.new_game(owner=owner, allowed_player_counts=(2,)))
    code = game.game_code
    assert code

    def linked_player(name):
        player = platform.create_user(display_name=name, linked_accounts=(
            LinkedAccount(kind="email", identifier=f"{name}@example.test", linked_at=now),
        ))
        store.put_user(replace(player, token_balance=1000))
        return player

    reviewers = [platform.review_player(f"codex{number}") for number in range(17, 20)]
    participant, newcomer = linked_player("participant"), linked_player("newcomer")
    for player in [*reviewers, participant, newcomer]:
        api.passwords_by_user_id[player.id] = player.password

    path = f"/tournaments/{code}"
    params = {"tier": "regular"}
    body = {"tier": "regular", "accept_rules": True}
    assert api.ok("GET", path, params=params, as_user=reviewers[0].id)["registered_account"]
    assert not api.ok("GET", path, as_user=reviewers[0].id)["registered_account"]
    assert api.request("POST", path + "/enter", as_user=reviewers[0].id,
                       json={"accept_rules": True}).status_code == 403
    for player in [participant, *reviewers]:
        api.ok("POST", path + "/enter", as_user=player.id, json=body)
    original = api.ok("GET", path, params=params)
    edition = original["id"]
    ref = store.ref("tournaments", edition)
    pointer = tournament.pointer_ref(store, code, "regular")
    row = store.raw_get(ref)
    with store.atomic():
        store.raw_put(ref, {**row, "minimum": 10, "rules": LEGACY_RULES,
                            "live_review_ids": [entry["id"] for entry in row["entrants"]]})
        store.raw_put(pointer, None)
    current_edition = edition
    if keep_current:
        api.ok("POST", path + "/enter", as_user=newcomer.id, json=body)
        current_edition = api.ok("GET", path, params=params)["id"]
        assert current_edition != edition
    normalize_review_editions(store)
    normalize_review_editions(store)
    converted = store.raw_get(ref)
    assert converted == row
    assert (store.raw_get(pointer) or {})["id"] == current_edition
    assert store.get_user(participant.id).token_balance == 700
    personal = api.ok("GET", "/v2/users/me/tournaments", as_user=reviewers[0].id)
    assert [item["id"] for item in personal["active"]] == [edition]

    if keep_current:
        current = api.ok("GET", path, params=params)
        assert current["id"] == current_edition and current["can_enter"]
        legacy_params = {**params, "edition": edition}
        legacy = api.ok("GET", path, params=legacy_params, as_user=newcomer.id)
        assert not legacy["entered"] and not legacy["can_enter"]
        assert api.ok("GET", path, params=legacy_params, as_user=participant.id)["entered"]
        denied = api.request("POST", path + "/enter", as_user=newcomer.id,
                             json={**body, "tournament_id": edition})
        assert denied.status_code == 409
        return

    assert api.ok("GET", path, params=params) == original
    api.ok("POST", path + "/enter", as_user=newcomer.id, json={**body, "tournament_id": edition})
    updated = api.ok("GET", path, params=params)
    assert updated["entrant_count"] == 5 and updated["start"] == original["start"]
    assert updated["capacity"] == tournament.MAX_ENTRANTS


def test_regular_tournament_notice_late_entry_and_token_payout(store, monkeypatch, legacy_tournament_format):
    import datetime as dt
    from typing import cast

    from fastapi import FastAPI, HTTPException

    from game_platform import app_content, game_builder_responses, tournament
    from game_platform.match_timing import MatchTiming
    from game_platform.models import LinkedAccount

    api = api_for(store)
    platform: ScalablePlatform = cast(FastAPI, api.client.app).state.platform
    now = dt.datetime(2026, 12, 25, 15, 59, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    monkeypatch.setattr(platform, "_tournament_review_key", "test", raising=False)
    monkeypatch.setattr(game_builder_responses, "run_responses",
                        lambda *a, **kw: pytest.fail("Regular tournaments should settle without integrity review"))
    monkeypatch.setattr(app_content, "tournaments",
                        app_content.TournamentSettings(entry_tokens=250, timing=MatchTiming(ready_seconds=90)))
    monkeypatch.delenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", raising=False)
    guest = api.new_user("guest")
    game = platform.get_game(api.new_game(owner=guest, allowed_player_counts=(2,)))
    code = game.game_code
    assert code
    path = f"/tournaments/{code}"
    preview = api.ok("GET", path, params={"tier": "regular"})
    assert preview["can_enter"] and preview["minimum"] == 4 and preview["entry_tokens"] == 250

    entrants = []
    for index in range(6):
        user = platform.create_user(display_name=f"Player {index}", linked_accounts=(
            LinkedAccount(kind="email", identifier=f"player-{index}@example.test", linked_at=now),
        ))
        store.put_user(replace(user, token_balance=1000))
        api.passwords_by_user_id[user.id] = user.password
        entrants.append(user.id)

    body = {"tier": "regular", "entry_tokens": 250, "accept_rules": True}
    first, spectator = entrants[:2]
    api.ok("POST", path + "/enter", as_user=first, json=body)
    first_view = api.ok("GET", path, params={"tier": "regular"}, as_user=first)
    first_edition = first_view["id"]
    first_ref = store.ref("tournaments", first_edition)
    legacy = store.raw_get(first_ref)
    legacy_entry = {key: value for key, value in legacy["entrants"][0].items() if key != "entry_id"}
    store.raw_put(first_ref, {**legacy, "entrants": [legacy_entry]})

    def status(uid):
        return api.ok("GET", path, params={"edition": first_edition}, as_user=uid)

    legacy_leave = {"tournament_id": first_edition, "entry_id": status(first)["withdrawal_entry_id"]}
    assert status(spectator)["withdrawal_entry_id"] is None
    assert api.ok("POST", path + "/leave", as_user=spectator, json=legacy_leave)["entrant_count"] == 1
    assert store.get_user(spectator).token_balance == 1000
    monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings(entry_tokens=400))
    left = api.ok("POST", path + "/leave", as_user=first, json=legacy_leave)
    assert not left["entered"] and left["withdrawal_entry_id"] is None
    assert left["can_enter"] and left["entrant_count"] == left["winner_tokens"] == left["runner_up_tokens"] == 0
    assert store.get_user(first).token_balance == 1000
    api.ok("POST", path + "/leave", as_user=first, json=legacy_leave)
    assert store.get_user(first).token_balance == 1000

    api.ok("POST", path + "/enter", as_user=first, json={**body, "tournament_id": first_edition})
    first_membership = tournament.membership_collection(store, first).document(first_ref.id)
    assert store.raw_get(first_membership) == {"entered": True}
    new_leave = {**legacy_leave, "entry_id": status(first)["withdrawal_entry_id"]}
    assert new_leave != legacy_leave
    assert api.request("POST", path + "/leave", as_user=first, json=legacy_leave).status_code == 409
    assert store.get_user(first).token_balance == 750
    api.ok("POST", path + "/leave", as_user=first, json=new_leave)
    assert store.get_user(first).token_balance == 1000
    assert store.raw_get(first_membership) is None

    api.ok("POST", path + "/enter", as_user=first, json=body)
    scheduled_leave = {**legacy_leave, "entry_id": status(first)["withdrawal_entry_id"]}
    for uid in entrants[1:4]:
        api.ok("POST", path + "/enter", as_user=uid, json=body)
    current = api.ok("GET", path, params={"tier": "regular"})
    edition = current["id"]
    assert current["can_enter"]
    personal_path = "/v2/users/me/tournaments"
    def personal(uid):
        return api.ok("GET", personal_path, as_user=uid)["active"]

    ref = store.ref("tournaments", edition)
    start_job = store.ref("jobs", "tournament:" + edition)
    scheduled_job = store.raw_get(start_job)
    assert [item["id"] for item in personal(first)] == [edition]
    assert personal(entrants[5]) == []
    assert status(first)["withdrawal_entry_id"] is personal(first)[0]["withdrawal_entry_id"] is None
    assert api.request("POST", path + "/leave", as_user=first, json=scheduled_leave).status_code == 409
    assert store.get_user(first).token_balance == 750
    with pytest.raises(HTTPException, match="A scheduled tournament cannot be cancelled") as error:
        tournament.cancel(platform, edition)
    assert error.value.status_code == 409
    assert store.raw_get(start_job) == scheduled_job
    assert status(first)["status"] == "scheduled"
    assert dt.datetime.fromisoformat(current["start"]) == dt.datetime(2026, 12, 25, 17, 0, tzinfo=dt.UTC)
    assert current["winner_tokens"] == 1000 and current["runner_up_tokens"] == 100
    for _ in range(3):
        platform.run_due_jobs()
    for user_id in entrants[:4]:
        confirmations = [notice for notice in store.get_user(user_id).notifications
                         if "has reached its minimum" in notice.body]
        assert len(confirmations) == 1
        assert "2026-12-25 12:00 EST" in confirmations[0].body
        assert "within 90 sec" in confirmations[0].body
        assert "lose your 250 entry tokens" in confirmations[0].body
        assert confirmations[0].tournament_starts_at == dt.datetime.fromisoformat(current["start"])
        inbox = api.ok("GET", "/users/me/notifications", as_user=user_id)["items"]
        notice = next(item for item in inbox if item["id"] == confirmations[0].id)
        assert dt.datetime.fromisoformat(notice["tournament_starts_at"]) == confirmations[0].tournament_starts_at
    now = dt.datetime(2026, 12, 25, 15, 59, 59, tzinfo=dt.UTC)
    platform.run_due_jobs()
    assert not store.raw_get(ref)["noticed"]
    assert not store.raw_get(ref)["rounds"]
    monkeypatch.setattr(app_content, "tournaments", app_content.TournamentSettings(entry_tokens=400))
    api.ok("POST", path + "/enter", as_user=entrants[4], json={**body, "tournament_id": edition})
    last_entrant = store.get_user(entrants[4])
    assert last_entrant and last_entrant.token_balance == 750
    assert f"edition={edition}" in (last_entrant.notifications[0].url or "")
    current = api.ok("GET", path, params={"edition": edition})
    assert current["winner_tokens"] == 1250 and current["runner_up_tokens"] == 125

    assert status(first)["withdrawal_entry_id"] is personal(first)[0]["withdrawal_entry_id"] is None
    extra = entrants[4]
    assert status(extra)["withdrawal_entry_id"] is personal(extra)[0]["withdrawal_entry_id"] is None
    assert any("within 90 sec" in notice.body for notice in last_entrant.notifications)
    start_job_before_leave = store.raw_get(start_job)
    assert api.request("POST", path + "/leave", as_user=extra,
                       json=scheduled_leave).status_code == 409
    assert status(extra)["entered"] and status(extra)["entrant_count"] == 5
    assert store.raw_get(start_job) == start_job_before_leave
    assert store.get_user(extra).token_balance == 750
    assert status(first)["withdrawal_entry_id"] is personal(first)[0]["withdrawal_entry_id"] is None
    assert api.request("POST", path + "/leave", as_user=first, json=scheduled_leave).status_code == 409
    assert store.get_user(first).token_balance == 750

    now += dt.timedelta(seconds=1)
    assert not status(first)["can_enter"]
    late = api.request("POST", path + "/enter", as_user=entrants[5], json=body)
    assert late.status_code == 409
    assert store.get_user(entrants[5]).token_balance == 1000
    platform.run_due_jobs()
    locked = store.raw_get(ref)
    opening = locked["rounds"][0]
    assert locked["status"] == "scheduled"
    assert all(not pair["matches"] for pair in opening["pairs"])
    round_one_players = {uid for pair in opening["pairs"] if not pair.get("done") for uid in pair["players"]}
    assert len(round_one_players) == 2
    assert set(locked["noticed"]) == set(entrants[:5])
    names = {entry["id"]: entry["name"] for entry in locked["entrants"]}
    play_in = next(pair["players"] for pair in opening["pairs"] if len(pair["players"]) == 2)
    for uid in entrants[:5]:
        item = personal(uid)[0]
        assert item["first_round_finalized"]
        assert item["first_round_bye"] == (uid not in round_one_players)
        assert bool(item["next_start"]) == (uid in round_one_players)
        notice = store.get_user(uid).notifications[0]
        if uid in round_one_players:
            opponent = next(player for player in play_in if player != uid)
            assert f"You play {names[opponent]} at 2026-12-25 12:00 EST" in notice.body
            assert notice.tournament_starts_at == locked["start"]
            assert item["next_match"]["round"] == 1
            assert item["next_match"]["players"] == [names[player] for player in play_in]
        else:
            assert "You have a bye" in notice.body
            assert notice.tournament_starts_at is None
            assert item["next_match"] is None

    now = locked["start"] - dt.timedelta(minutes=1)
    assert store.raw_get(start_job)["due_at"] == now
    platform.run_due_jobs()
    assert set(store.raw_get(ref)["rounds"][0]["final_noticed"]) == round_one_players
    for uid in entrants[:5]:
        body = store.get_user(uid).notifications[0].body
        assert body.startswith("Final reminder:") == (uid in round_one_players)

    now = locked["start"]
    assert status(first)["withdrawal_entry_id"] is None
    assert personal(first)[0]["withdrawal_entry_id"] is None
    assert api.request("POST", path + "/leave", as_user=first, json=scheduled_leave).status_code == 409
    for round_index in range(3):
        for _ in range(4):
            platform.run_due_jobs()
        round_row = store.raw_get(ref)["rounds"][round_index]
        if round_index == 0:
            assert [pair["players"] for pair in round_row["pairs"]] == [pair["players"] for pair in opening["pairs"]]
            assert sum(len(pair["players"]) == 1 for pair in round_row["pairs"]) == 3
        matches = []
        for pair in round_row["pairs"]:
            if len(pair["players"]) == 1:
                continue
            record = pair["matches"][0]
            for uid in pair["players"]:
                api.ok("POST", path + "/ready", as_user=uid,
                       json={"tournament_id": edition, "match_code": record["code"]})
            matches.append(record["id"])
        for _ in matches:
            platform.run_due_jobs()
        for identity in matches:
            match = store.get_match(identity)
            assert match and match.status == "ongoing"
            caller = match.seats[0].user_id
            assert caller
            platform.make_move(caller_id=caller, match_id=identity,
                               move={"turn_indices": [1]}, expected_move_count=0)
        now += dt.timedelta(seconds=60)
        for identity in matches:
            platform.get_match(identity)
        platform.run_due_jobs()
        row = store.raw_get(ref)
        if round_index < 2:
            for pair in row["rounds"][round_index]["pairs"]:
                for eliminated in set(pair["players"]) - {pair["winner"]}:
                    shortcut, = personal(eliminated)
                    assert shortcut["id"] == edition
                    assert shortcut["eliminated_round"] == round_index + 1
                    assert status(eliminated)["eliminated_round"] == round_index + 1
                    assert shortcut["current_match"] is shortcut["next_match"] is shortcut["next_start"] is None
            now = row["rounds"][-1]["start"]

    platform.run_due_jobs()
    awarded = store.raw_get(ref)
    assert awarded["status"] == "awarded"
    assert not awarded.get("review_findings")
    history = api.ok("GET", personal_path + "?history=true", as_user=first)
    assert history["active"] == []
    archived, = history["items"]
    assert archived["id"] == edition and archived["matches"]
    assert all(match["status"] == "over" for match in archived["matches"])
    assert "entrants" not in archived and "card" not in archived
    store.raw_put(store.ref("meta", "tournament-memberships-v1"), {"complete": True})
    membership = tournament.membership_collection(store, first).document(ref.id)
    assert store.raw_get(membership) == {"entered": True}
    store.raw_put(membership, None)
    while not tournament.backfill_memberships(store):
        pass
    assert store.raw_get(membership) == {"entered": True}
    assert api.ok("GET", personal_path + "?history=true", as_user=first) == history
    winner, runner_up = (store.get_user(awarded[key]) for key in ("winner", "runner_up"))
    assert winner and winner.token_balance == 2000
    assert runner_up and runner_up.token_balance == 875
    assert tournament.approve(platform, edition) == {"awarded": True}
    upcoming = api.ok("GET", path, params={"tier": "regular"})
    assert upcoming["can_enter"] and "id" not in upcoming and upcoming["entry_tokens"] == 400


@pytest.mark.parametrize(("size", "result"), [
    (2, "human"), (2, "computer"), (2, "all absent"),
    (4, "human"), (4, "computer"), (4, "all absent"), (3, "human"), (5, "computer"),
])
def test_tournament_bots_keep_the_server_authoritative(store, monkeypatch, size, result):
    import datetime as dt
    from typing import cast

    from fastapi import FastAPI
    from pydantic import JsonValue

    from game_platform import tournament
    from game_platform.app_content import TournamentSettings
    from game_platform.match_timing import MatchTiming
    from game_platform.models import GameRules
    from game_platform.tests.helpers import ECHO_SERVER_CODE, TEST_DECLARATIVE_UI, TEST_GAME_SCHEMAS

    api = api_for(store)
    platform: ScalablePlatform = cast(FastAPI, api.client.app).state.platform
    now = dt.datetime(2026, 12, 25, 17, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda _: None)
    code = ECHO_SERVER_CODE.replace(
        "if (m.payouts) result.payouts = m.payouts;",
        """if (turn === null) {
          const winner = m.lose ? ctx.players.find(p => p.kind === 'computer').id : playerId;
          const ranked = [winner, ...ctx.players.map(p => p.id).filter(id => id !== winner)];
          result.outcome = {kind: 'win', winner_ids: [winner]};
          result.ranked_ids = ranked;
        }
        if (m.payouts) result.payouts = m.payouts;""",
    ).replace(
        "if (ctx.move_count >= 25)",
        """if (ctx.computer_difficulty === 'medium') {
          const human = ctx.players.findIndex(p => p.kind === 'human' && p.active);
          return human === -1 ? {} : {turn_indices: [human]};
        }
        if (ctx.move_count >= 25)""",
    )
    game = platform.create_game(
        name=f"Tournament fixture for {size} seats", description="",
        rules=GameRules(allowed_player_counts=(size,), allows_join_mid_match=False, allows_leave_mid_match=False),
        code="<div></div>", game_schemas=dict[str, JsonValue](TEST_GAME_SCHEMAS),
        import_package={"declarative_ui": TEST_DECLARATIVE_UI}, server_code=code,
    )
    assert game.game_code is not None
    preview = api.ok("GET", f"/tournaments/{game.game_code}")
    assert preview["tier"] == "gift_card" and preview["table_size"] == size
    assert preview["single_winner"]
    assert api.client.get(f"/tournament/{game.game_code}").status_code == 200

    entrants = [api.new_user(f"Player {index}") for index in range(size)]
    row = tournament.new_edition(game, game.game_code, "regular", TournamentSettings(), MatchTiming())
    # Leave the last seat empty at check-in. The four-seat case also
    # exercises two mid-game forfeits followed by a human-versus-bots finish.
    pair = tournament.pairing(*entrants)
    row["rounds"].append({"start": now, "pairs": [pair]})
    with store.atomic():
        tournament.start_match(platform, row, pair, 0)
    record, = pair["matches"]
    record["ready"] = [] if result == "all absent" else entrants[:-1]
    now = record["ready_by"]
    with store.atomic():
        tournament.start_checked_in_match(platform, store.get_match(record["id"]), record)
        row.update(status="playing", entrants=[{"id": uid, "name": uid} for uid in entrants])
        store.raw_put(store.ref("tournaments", row["id"]), row)
    match = store.get_match(record["id"])
    assert match and match.effective_match_kind == "multiplayer"
    assert match.active_human_user_ids == tuple(record["ready"])
    assert match.seats[-1].kind == "computer"
    assert match.seats[-1].logic_player_id == f"{match.id}:seat:{size - 1}"
    if result != "all absent":
        platform.make_move(caller_id=entrants[0], match_id=match.id, expected_move_count=0,
                           move={"turn_indices": [size - 1]})
        now += dt.timedelta(seconds=2)
        platform.run_due_jobs()
        match = store.get_match(match.id)
        assert match and len(match.moves) == 2 and match.turn_of_player_indices == {0}
        if size == 4:
            platform.leave_match(caller_id=entrants[1], match_id=match.id)
            match = store.get_match(match.id)
            assert match and match.status == "ongoing" and match.seats[1].kind == "computer"
            platform.make_move(caller_id=entrants[0], match_id=match.id, expected_move_count=2,
                               move={"turn_indices": [2]})
            now += dt.timedelta(seconds=61)
            platform.run_due_jobs()
            now += dt.timedelta(seconds=2)
            platform.run_due_jobs()
            match = store.get_match(match.id)
            assert match and match.status == "ongoing" and match.active_human_user_ids == (entrants[0],)
            assert match.turn_of_player_indices == {0} and len(match.moves) == 4
        platform.make_move(caller_id=entrants[0], match_id=match.id, expected_move_count=len(match.moves),
                           move={"lose": result == "computer"})
    else:
        now += dt.timedelta(seconds=2)
        platform.run_due_jobs()
    match = store.get_match(match.id)
    assert match and match.status == "over" and match.end_reason == "finished"
    tournament.resolve_knockout_table(pair, record, match, attempt_limit=False)
    assert pair["done"]
    assert pair["advancing"] == ([entrants[0]] if result == "human" else [])
    if size == 2 and result == "computer":
        assert record["runner_up"] == entrants[0]

    next_round = tournament.pairs_for_round(row)
    if result == "human":
        next_table, = next_round
        assert next_table["players"] == entrants[:1]
        assert tournament.table_slots(row, next_table, 0) == [entrants[0], *([None] * (size - 1))]
    else:
        assert next_round == []
    if result == "all absent":
        with store.atomic():
            tournament.advance_bot_round(platform, store.ref("tournaments", row["id"]), row, row["rounds"][0], now)
        assert row["status"] == "awarded" and row["winner"] is None
    assert record["computer_won"] == (result != "human")
    assert record["no_shows"] == (entrants if result == "all absent" else entrants[-1:])


def test_tournament_computer_champion_keeps_first_prize_unawarded(store):
    import datetime as dt
    from typing import cast

    from fastapi import FastAPI

    from game_platform import tournament
    from game_platform.models import LinkedAccount

    api = api_for(store)
    platform: ScalablePlatform = cast(FastAPI, api.client.app).state.platform
    runner_up = platform.create_user(display_name="Runner-up", linked_accounts=(
        LinkedAccount(kind="email", identifier="runner-up@example.test", linked_at=dt.datetime.now(dt.UTC)),
    ))
    row = {
        "id": "computer-final", "code": "tournament", "name": "Tournament", "start": platform.now(),
        "medium_bots": True, "champion_is_computer": True, "winner": None,
        "tier": "regular", "runner_up": runner_up.id, "entry_tokens": 300,
        "entrants": [{"id": runner_up.id}, {"id": "absent"}],
    }
    with store.atomic():
        tournament.award(platform, row)
        store.raw_put(store.ref("tournaments", row["id"]), row)
    assert row["status"] == "awarded"
    assert row["winner"] is None
    assert store.get_user(runner_up.id).token_balance == runner_up.token_balance + 60
    history = api.ok("GET", "/tournaments/tournament/history", params={"tier": "regular"})
    archived, = history["items"]
    assert archived["champion"] is None and archived["champion_is_computer"] is True

    card = "unused-test-card"
    gift = {**row, "tier": "gift_card", "card": card, "gift_card_usd": 20}
    with store.atomic():
        tournament.award(platform, gift)
    assert gift["status"] == "awarded" and "card" not in gift and "prize_recipient" not in gift
    assert store.raw_get(tournament.inventory_ref(store, 20)) == {"available": [card]}


@pytest.mark.parametrize(("counts", "chosen"), [
    ((1,), None), ((1, 2, 4, 6), 4), ((2, 3, 6), 3), ((2, 7), 2), ((1, 5, 8), 5), ((6, 9), 6),
])
def test_tournament_prefers_largest_supported_table_through_four(counts, chosen):
    import datetime as dt

    from game_platform import tournament
    from game_platform.models import Game, GameRules

    now = dt.datetime.now(dt.UTC)
    game = Game(id="table-sizes", name="Table sizes", description="", version=1,
                code="", server_code="const game = {};", import_package={"declarative_ui": {}},
                rules=GameRules(allowed_player_counts=counts, allows_join_mid_match=False, allows_leave_mid_match=False),
                created_at=now, updated_at=now)
    assert tournament.table_size(game) == chosen


def test_club_worker_starts_and_scores_without_visits(store, monkeypatch):
    import datetime as dt
    from typing import cast
    from fastapi import FastAPI
    from game_platform.tests.test_clubs import setup_club, post, read

    api = api_for(store)
    platform = cast(FastAPI, api.client.app).state.platform
    now = dt.datetime(2027, 1, 1, tzinfo=dt.UTC)
    monkeypatch.setattr(platform, "_clock", lambda: now)
    monkeypatch.setattr(platform, "_wake_after", lambda *_: None)
    owner, other, game = setup_club(api, "public")
    post(api, other, "join")
    post(api, owner, "event", game=game, text="League", start=int(now.timestamp())+3600,
         format="league", clock=60, repeat="monthly")
    event, = read(api, owner)["events"]
    for uid in [owner, other]:
        post(api, uid, "register", target=event["id"])
    now += dt.timedelta(hours=1)
    platform.run_due_jobs()
    now += dt.timedelta(minutes=2)
    platform.run_due_jobs()
    platform.run_due_jobs()
    result = read(api, owner)
    assert result["analytics"]["completed"] == 1
    assert result["rankings"][game][0]["wins"] == 1
    assert result["events"][0]["start"] > now.timestamp()
