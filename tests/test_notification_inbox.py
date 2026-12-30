"""Notification delivery preferences, inbox, directed invites and native registration."""

import datetime as dt
from dataclasses import replace

import pytest

from game_platform.config import PushConfig
from game_platform.json_file_store import JsonFileStore
from game_platform.tests.helpers import Api
from game_platform.tests.test_push import FakeNotifier, _subscribe_ok


def _feed(api, user, **params):
    return api.ok("GET", "/users/me/notifications", as_user=user,
                  params={key: str(value) for key, value in params.items()})


def legacy_directed_invite(api, match_id, *, sender, recipient):
    """Seed a historical directed invite; new clients only share match URLs."""
    platform = api.client.app.state.platform
    with platform._lock:
        store = platform._store
        match = store.get_match(match_id)
        invite = replace(store.get_invite(match.invite_code), recipient_user_id=recipient)
        store.put_invite(invite)
        platform._notify_match_event("notify.invite_request", match=match,
            recipient_ids=[recipient], actor_name=store.get_user(sender).display_name,
            tag_suffix="invite", url=f"/i/{invite.token}")
        return invite


def test_inbox_works_without_push_and_is_private_and_idempotently_read():
    api = Api()
    alice, bob, other = (api.new_user(name) for name in ("alice", "bob", "other"))
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    api.move(match, as_user=alice, next_turn=1)
    page = _feed(api, bob)
    assert page["unread_count"] == 1
    entry, = page["items"]
    assert entry["event"] == "turn"
    assert entry["match_id"] == match
    assert entry["body"] == "alice moved. Your turn in Amber"
    assert entry["url"] == "/match/" + api.platform._store.get_match(match).invite_code
    assert entry["read_at"] is None
    assert _feed(api, other)["items"] == []
    assert api.request("GET", "/users/me/notifications").status_code == 401
    path = f"/users/me/notifications/{entry['id']}/read"
    assert api.request("POST", path, as_user=other).status_code == 404
    assert api.ok("GET", "/users/me/attention", as_user=bob)["matches"] == 1
    read = api.ok("POST", path, as_user=bob)
    assert read["read_at"] is not None
    assert api.ok("POST", path, as_user=bob) == read
    assert _feed(api, bob)["unread_count"] == 0
    assert _feed(api, bob)["items"] == []
    attention = "/users/me/attention"
    assert api.request("GET", attention).status_code == 401
    assert api.ok("GET", attention, as_user=bob) == {
        "matches": 0, "build": 0, "feedback": 0, "chats": 0, "calls": 0, "streak": 0,
    }
    assert api.ok("GET", attention, as_user=alice)["matches"] == 0
    assert api.move(match, as_user=bob, next_turn=None).status_code == 201
    assert api.ok("GET", attention, as_user=bob)["matches"] == 0
    assert "notifications" not in api.ok("GET", f"/users/{bob}", as_user=other)


@pytest.mark.parametrize("action", ["clear", "read", "dismiss"])
def test_acknowledging_a_match_update_only_silences_the_current_turn(action):
    api = Api()
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    attention = "/users/me/attention"
    assert api.move(match, as_user=alice, next_turn=1).status_code == 201
    assert api.ok("GET", attention, as_user=bob)["matches"] == 1
    snapshot = _feed(api, bob)["items"][0]["id"]
    acknowledge = f"/users/me/notifications/{snapshot}/{action}"
    api.ok("POST", acknowledge, as_user=bob)
    assert api.ok("GET", attention, as_user=bob)["matches"] == 0
    assert api.move(match, as_user=bob, next_turn=0).status_code == 201
    assert api.move(match, as_user=alice, next_turn=1).status_code == 201
    api.ok("POST", acknowledge, as_user=bob)
    assert api.ok("GET", attention, as_user=bob)["matches"] == 1


def test_declining_a_match_reminder_snoozes_the_account_for_seven_days():
    api = Api()
    user = api.new_user("Player")
    path = f"/users/{user}"
    profile = api.ok("PATCH", path, as_user=user, json={"snooze_notification_reminder": True})
    expires = dt.datetime.fromisoformat(profile["updated_at"]) + dt.timedelta(days=7)
    assert api.ok("GET", path, as_user=user)["notification_reminder_after_ms"] == int(expires.timestamp() * 1000)
    assert profile["notification_prompt_seen"] is True
    assert profile["notifications_enabled"] is True
    assert api.ok("GET", path)["notification_reminder_after_ms"] is None


def test_profile_opt_out_suppresses_push_but_keeps_inbox():
    notifier = FakeNotifier()
    api = Api(push_notifier=notifier)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    profile = api.ok("GET", f"/users/{bob}", as_user=bob)
    assert profile["notifications_enabled"] is True
    assert profile["notification_prompt_seen"] is False
    assert api.ok("GET", f"/users/{bob}", as_user=alice)["notifications_enabled"] is None
    _subscribe_ok(api, bob, "https://push.example.com/bob")
    off = {"notifications_enabled": False, "notification_prompt_seen": True}
    assert api.request("PATCH", f"/users/{bob}", as_user=alice, json=off).status_code == 403
    profile = api.ok("PATCH", f"/users/{bob}", as_user=bob, json=off)
    assert profile["notifications_enabled"] is False
    assert profile["notification_prompt_seen"] is True
    for invalid in (None, "false", 0):
        assert api.request("PATCH", f"/users/{bob}", as_user=bob,
                           json={"notifications_enabled": invalid}).status_code == 422
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    api.move(match, as_user=alice, next_turn=1)
    assert notifier.messages == []
    assert _feed(api, bob)["items"][0]["event"] == "turn"
    api.ok("PATCH", f"/users/{bob}", as_user=bob, json={"notifications_enabled": True})
    api.move(match, as_user=bob, next_turn=0)
    api.move(match, as_user=alice, next_turn=1)
    message, = notifier.messages
    assert message.notification_id == _feed(api, bob)["items"][0]["id"]


def test_deleting_a_match_removes_its_notifications_but_keeps_other_inbox_entries():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    old = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    other = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    api.move(old, as_user=alice, next_turn=1)
    api.move(other, as_user=alice, next_turn=1)
    assert old in {entry["match_id"] for entry in _feed(api, bob)["items"]}
    assert api.request("DELETE", f"/matches/{old}", as_user=alice).status_code == 204
    assert [entry["match_id"] for entry in _feed(api, bob)["items"]] == [other]


def test_hiding_a_finished_match_clears_only_the_callers_notifications():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    api.move(match_id, as_user=alice, next_turn=1)
    platform = api.platform
    with platform._lock:
        match = platform._store.get_match(match_id)
        match = replace(match, status="over", turn_of_player_indices=None)
        platform._store.put_match(match)
        platform._notify_match_event("notify.match_over", match=match, recipient_ids=[bob, alice], tag_suffix="over")
    assert api.request("DELETE", f"/matches/{match_id}", as_user=bob).status_code == 204
    assert _feed(api, bob)["items"] == []
    assert [entry["match_id"] for entry in _feed(api, alice)["items"]] == [match_id]


def test_targeted_invites_are_rejected_without_notifications_or_code_changes():
    notifier = FakeNotifier()
    api = Api(push_notifier=notifier)
    alice, bob, outsider = (api.new_user(name) for name in ("alice", "bob", "outsider"))
    _subscribe_ok(api, bob, "https://push.example.com/bob")
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game)
    original = api.ok("GET", f"/matches/{match}")["invite_code"]
    for recipient in (bob, alice, "nobody"):
        response = api.request("POST", f"/matches/{match}/invites", as_user=alice,
                               json={"recipient_user_id": recipient})
        assert response.status_code == 400
        assert response.json()["detail"] == "targeted invites are no longer supported; share the match URL"
    assert notifier.messages == []
    assert _feed(api, bob)["items"] == []
    shared = api.ok("POST", f"/matches/{match}/invites", as_user=alice)
    assert shared["token"] == original
    assert shared["recipient_user_id"] is None
    assert api.ok("GET", f"/invites/{original}")["match"]["id"] == match
    assert api.ok("POST", f"/invites/{original}/accept", as_user=bob)["id"] == match
    assert _feed(api, outsider)["items"] == []
    assert api.request("POST", f"/matches/{match}/invites", as_user=outsider,
                       json={"recipient_user_id": bob}).status_code == 403


def test_rematch_request_only_notifies_once_and_recipient_can_accept():
    api = Api()
    alice, bob = api.new_user("alice", tokens=20), api.new_user("bob", tokens=20)
    game = api.new_game(owner=alice, allowed_player_counts=(2, 3))
    match = api.ok("POST", "/matches", as_user=alice, json={"game_id": game, "bet_per_player": 5})["id"]
    api.ok("POST", f"/matches/{match}/join", as_user=bob)
    api.ok("POST", f"/matches/{match}/start", as_user=alice)
    assert api.move(match, as_user=alice, next_turn=None).status_code == 201
    path = f"/matches/{match}/rematch"
    rematch = api.ok("POST", path, as_user=alice)
    first = _feed(api, bob)
    entry = first["items"][0]
    assert entry["event"] == "rematch_request"
    assert entry["url"] == "/match/" + rematch["invite_code"]
    assert api.ok("POST", path, as_user=alice)["id"] == rematch["id"]
    assert _feed(api, bob) == first
    assert api.ok("POST", path, as_user=bob)["id"] == rematch["id"]
    assert api.ok("GET", f"/matches/{rematch['id']}", as_user=bob)["id"] == rematch["id"]


def test_inbox_is_bounded_and_pages_without_duplicates():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game)
    match = api.platform._store.get_match(match_id)
    for number in range(105):
        api.platform._notify_match_event("notify.turn", match=replace(match, id=f"match-{number}"),
                                        recipient_ids=[bob, bob], tag_suffix="turn")
    assert len(api.platform.get_user(bob).notifications) == 100
    first = _feed(api, bob, limit=60)
    assert first["unread_count"] == 100
    second = _feed(api, bob, limit=60, cursor=first["next_cursor"])
    assert len(first["items"]) == 60
    assert len(second["items"]) == 40
    assert second["next_cursor"] is None
    assert len({item["id"] for item in first["items"] + second["items"]}) == 100
    assert api.request("GET", "/users/me/notifications", as_user=bob,
                       params={"limit": "101"}).status_code == 422
    assert api.request("GET", "/users/me/notifications", as_user=bob,
                       params={"cursor": "foreign"}).status_code == 400


def test_inbox_groups_latest_match_update_across_pages_and_dismisses_older_updates():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    first = api.platform._store.get_match(api.new_match(owner=alice, game_id=game))
    second = api.platform._store.get_match(api.new_match(owner=alice, game_id=game))
    for match, event in ((first, "turn"), (second, "turn"), (first, "match_over")):
        api.platform._notify_match_event(f"notify.{event}", match=match,
                                        recipient_ids=[bob], tag_suffix=event)
    all_entries = api.platform.get_user(bob).notifications
    page = _feed(api, bob, limit=1)
    latest, = page["items"]
    assert latest["match_id"] == first.id
    assert latest["event"] == "match_over"
    assert page["unread_count"] == 2
    next_page = _feed(api, bob, limit=1, cursor=page["next_cursor"])
    assert [item["match_id"] for item in next_page["items"]] == [second.id]
    assert next_page["next_cursor"] is None

    read = api.ok("POST", f"/users/me/notifications/{latest['id']}/read", as_user=bob)
    assert set(read["dismissed_notification_ids"]) == {
        item.id for item in all_entries if item.match_id == first.id
    }
    assert _feed(api, bob)["unread_count"] == 1
    assert [item["match_id"] for item in _feed(api, bob)["items"]] == [second.id]
    # A cursor remains usable after its row is dismissed.
    assert _feed(api, bob, cursor=page["next_cursor"])["items"] == next_page["items"]


def test_reading_older_snapshot_preserves_newer_same_match_with_equal_timestamp():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match = api.platform._store.get_match(api.new_match(owner=alice, game_id=game))
    now = api.platform._clock()
    api.platform._clock = lambda: now
    snapshots = []
    for _ in range(3):
        api.platform._notify_match_event("notify.turn", match=match,
                                        recipient_ids=[bob], tag_suffix="turn")
        snapshots.append(_feed(api, bob)["items"][0])
    assert len({item["created_at"] for item in snapshots}) == 1
    clicked = snapshots[1]
    read = api.ok("POST", f"/users/me/notifications/{clicked['id']}/read", as_user=bob)
    assert set(read["dismissed_notification_ids"]) == {item["id"] for item in snapshots[:2]}
    remaining, = _feed(api, bob)["items"]
    assert remaining["id"] == snapshots[2]["id"]
    assert _feed(api, bob)["unread_count"] == 1


def test_legacy_invites_and_match_links_group_and_dismiss_without_match_id(monkeypatch):
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game)
    for _ in range(2):
        legacy_directed_invite(api, match_id, sender=alice, recipient=bob)
    match = api.platform._store.get_match(match_id)
    api.platform._notify_match_event("notify.turn", match=match,
                                    recipient_ids=[bob], tag_suffix="turn")
    user = api.platform.get_user(bob)
    rematch_entry = replace(user.notifications[0], id="legacy-rematch",
                            event="rematch_request", url=f"/portal#rematch={match_id}",
                            match_id=None)
    api.platform._store.put_user(replace(user, notifications=tuple(
        replace(item, match_id=None) for item in (rematch_entry, *user.notifications)
    )))
    entry, = _feed(api, bob)["items"]
    assert entry["match_id"] == match_id
    assert _feed(api, bob)["unread_count"] == 1
    read = api.ok("POST", f"/users/me/notifications/{entry['id']}/read", as_user=bob)
    assert len(read["dismissed_notification_ids"]) == 4
    assert _feed(api, bob)["items"] == []
    # Already-read legacy history must not perform invite lookups on each poll.
    user = api.platform.get_user(bob)
    api.platform._store.put_user(replace(user, notifications=tuple(
        replace(item, match_id=None) for item in user.notifications
    )))
    monkeypatch.setattr(api.platform._store, "get_invite", lambda token: pytest.fail("read history fetched an invite"))
    assert _feed(api, bob)["items"] == []


def test_notification_preferences_inbox_and_native_subscription_survive_disk_and_merge(tmp_path):
    path = tmp_path / "accounts.json"
    store = JsonFileStore(path, min_write_interval_seconds=0)
    api = Api(store=store)
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game)
    legacy_directed_invite(api, match, sender=alice, recipient=bob)
    api.ok("PATCH", f"/users/{bob}", as_user=bob,
           json={"notifications_enabled": False, "notification_prompt_seen": True, "message_previews_enabled": False})
    _native(api, bob)
    store.close()
    restored = JsonFileStore(path, min_write_interval_seconds=0)
    try:
        account = restored.get_user(bob)
        assert account.notification_prompt_seen is True
        assert account.notifications_enabled is False
        assert account.notifications[0].event == "invite_request"
        api.platform._store = restored
        # Merge into the survivor, retaining source history and its opt-out.
        merged = api.ok("POST", f"/users/{bob}/merge", as_user=bob,
                        json={"into_user_id": alice, "into_password": api.passwords_by_user_id[alice]})
        assert merged["notifications_enabled"] is False
        assert merged["message_previews_enabled"] is False
        assert merged["notification_prompt_seen"] is True
        assert _feed(api, alice)["items"][0]["event"] == "invite_request"
        assert restored.get_user(bob).notifications == ()
        assert restored.list_push_subscriptions(user_id=alice)[0].delivery == "expo"
    finally:
        restored.close()


def _native(api, user, token="ExponentPushToken[abc_123-DEF]"):
    return api.request("POST", "/push/native-subscriptions", as_user=user,
                       json={"token": token, "platform": "android"})


def test_native_tokens_upsert_move_accounts_and_unsubscribe():
    api = Api()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    first = _native(api, alice)
    assert first.status_code == 201
    subscription = first.json()
    assert subscription["delivery"] == "expo"
    assert subscription["platform"] == "android"
    assert subscription["endpoint"] == "expo:ExponentPushToken[abc_123-DEF]"
    updated = _native(api, bob)
    assert updated.status_code == 200
    assert updated.json()["id"] == subscription["id"]
    assert api.ok("GET", "/push/subscriptions", as_user=alice) == []
    assert api.request("DELETE", "/push/subscriptions", as_user=alice,
                       params={"endpoint": subscription["endpoint"]}).status_code == 403
    api.ok("DELETE", "/push/subscriptions", as_user=bob,
           params={"endpoint": subscription["endpoint"]})
    assert api.ok("GET", "/push/subscriptions", as_user=bob) == []
    assert api.request("POST", "/push/native-subscriptions",
                       json={"token": "ExpoPushToken[valid]", "platform": "ios"}).status_code == 401


@pytest.mark.parametrize("token", ["https://arbitrary.example", "expo:ExpoPushToken[abc]",
                                    "ExpoPushToken[]", "ExpoPushToken[abc]tail", "abc"])
def test_native_tokens_are_validated(token):
    api = Api()
    user = api.new_user("alice")
    assert _native(api, user, token).status_code == 422


def test_native_push_can_be_disabled_on_server():
    api = Api(push_config=PushConfig(native_enabled=False))
    user = api.new_user("alice")
    assert _native(api, user).status_code == 503
    assert api.ok("GET", "/push/config")["native_enabled"] is False


def test_custom_tournament_push_only_targets_devices_that_can_open_the_link():
    notifier = FakeNotifier()
    api = Api(push_notifier=notifier)
    user = api.new_user("recipient")
    assert _native(api, user).status_code == 201
    path = "/admin/push/send"
    payload = {"user_id": user, "title": "Tournament", "body": "Registration is open.",
               "url": "/tournament/tic-tac-toe"}
    assert api.local.post(path, json=payload).status_code == 404
    assert not notifier.messages and not _feed(api, user)["items"]

    _subscribe_ok(api, user, "https://push.example.com/recipient")
    for suffix, deliveries in (("", ["webpush"]), ("?utm_content=tier=regular", ["webpush"]),
                               ("?tier=regular", ["expo", "webpush"])):
        response = api.local.post(path, json={**payload, "url": payload["url"] + suffix})
        assert response.status_code == 202
        assert sorted(message.subscription.delivery for message in notifier.messages) == deliveries
        notifier.messages.clear()
    native = api.request("GET", "/users/me/notifications", as_user=user, headers={"X-Portal-Platform": "ios"})
    assert [item["url"] for item in native.json()["items"]] == [payload["url"] + "?tier=regular"]
    assert _feed(api, user)["unread_count"] == 3


def test_custom_tournament_notices_follow_the_linked_edition_when_tier_is_missing_or_wrong():
    from typing import cast

    from game_platform import app_content, tournament
    from game_platform.store import Store
    from game_platform.tests.fake_firestore import query_store

    store = query_store()
    notifier = FakeNotifier()
    api = Api(store=cast(Store, store), push_notifier=notifier)
    try:
        user = api.new_user("recipient")
        game = api.platform.get_game(api.new_game(owner=user, allowed_player_counts=(2,)))
        assert game.game_code
        assert _native(api, user).status_code == 201
        _subscribe_ok(api, user, "https://push.example.com/recipient")
        headers = {"X-Portal-Platform": "android"}
        settings = app_content.tournaments

        def edition_link(tier, suffix, status):
            row = tournament.new_edition(game, game.game_code, tier, settings, settings.timing)
            store.raw_put(store.ref("tournaments", row["id"]), row)
            target = f"/{game.game_code}?edition={row['id']}{suffix}"
            assert api.request("GET", "/tournaments" + target, headers=headers).status_code == status
            return "/tournament" + target

        prize_link = edition_link("gift_card", "&tier=regular", 404)
        regular_link = edition_link("regular", "", 200)
        campaign = regular_link + "&utm_source=facebook&utm_campaign=tournament_promotion&facebook_group="
        promotion = campaign + "Players"
        # Portal trims a leading BOM, but rejects a group containing U+0085.
        copied_promotion = campaign + "%EF%BB%BFPlayers"
        invalid_group = campaign + "%C2%85Players"
        for url, channels in ((prize_link, ["webpush"]), (promotion, ["webpush"]),
                              (copied_promotion, ["webpush"]), (invalid_group, ["expo", "webpush"]),
                              (regular_link, ["expo", "webpush"])):
            response = api.local.post("/admin/push/send", json={
                "user_id": user, "title": "Tournament", "body": "Check in.", "url": url,
            })
            assert response.status_code == 202
            assert sorted(message.subscription.delivery for message in notifier.messages) == channels
            notifier.messages.clear()

        items = _feed(api, user)["items"]
        assert [item["url"] for item in items] == [regular_link, invalid_group, copied_promotion, promotion, prize_link]
        regular, invalid, copied, promoted, prize = items
        inbox = "/users/me/notifications"
        assert api.request("GET", inbox, as_user=user, headers=headers).json()["items"] == [regular, invalid]
        cleared = api.request("POST", f"{inbox}/{regular['id']}/clear", as_user=user, headers=headers)
        assert cleared.json() == [regular["id"], invalid["id"]]
        assert _feed(api, user)["items"] == [copied, promoted, prize]
    finally:
        store.close()


def test_clearing_native_inbox_preserves_web_only_tournament_confirmations():
    from game_platform import tournament

    api = Api(push_notifier=FakeNotifier())
    user = api.new_user("recipient")
    for tier, key in (("gift_card", "a"), ("regular", "b")):
        row = {"id": key * 32, "code": "tic-tac-toe", "name": "Tic-tac-toe",
               "tier": tier, "start": api.platform.now() + dt.timedelta(days=1)}
        tournament.notify_confirmation(api.platform, row, api.platform.get_user(user))
    inbox = "/users/me/notifications"
    headers = {"X-Portal-Platform": "android"}
    regular, prize = _feed(api, user)["items"]
    page = api.request("GET", inbox, as_user=user, headers=headers).json()
    assert page["items"] == [regular] and page["unread_count"] == 1
    cleared = api.request("POST", f"{inbox}/{regular['id']}/clear", as_user=user, headers=headers)
    assert cleared.json() == [regular["id"]]
    assert api.request("GET", inbox, as_user=user, headers=headers).json()["unread_count"] == 0
    assert _feed(api, user)["items"] == [prize]
    assert api.ok("POST", f"{inbox}/{prize['id']}/clear", as_user=user) == [prize["id"]]


def test_inbox_groups_chat_by_conversation_and_preserves_newer_messages_and_calls():
    from game_platform.models import UserNotification
    api = Api()
    user_id = api.new_user("recipient")
    def item(name, room, kind="text"):
        return UserNotification(id=name, event=kind, title=name, body=name,
                                url=f"/portal#chat={room * 64}", created_at=api.platform._clock())
    entries = [item("first", "a"), item("other", "b"), item("photo", "a", "photo"),
               item("ring", "a", "video"), item("last", "a")]
    user = api.platform._store.get_user(user_id)
    api.platform._store.put_user(replace(user, notifications=tuple(reversed(entries))))
    feed = _feed(api, user_id, limit=1)
    assert feed["unread_count"] == 3 and feed["items"][0]["id"] == "last"
    seen = api.ok("POST", "/users/me/notifications/photo/read", as_user=user_id)
    assert set(seen["dismissed_notification_ids"]) == {"first", "photo"}
    assert [row["id"] for row in _feed(api, user_id)["items"]] == ["last", "ring", "other"]


def test_feedback_groups_by_report_and_clear_preserves_new_arrivals():
    from game_platform.models import UserNotification

    api = Api()
    user_id, other = api.new_user("recipient"), api.new_user("other")
    platform = api.platform
    user = platform.get_user(user_id)

    def feedback(key, report):
        return UserNotification(id=key, event="feedback", title=key, body=key,
                                url="/portal#feedback=" + report * 32, created_at=platform._clock())

    entries = (feedback("latest", "a"), feedback("separate", "b"), feedback("older", "a"))
    platform._store.put_user(replace(user, notifications=entries))
    assert _feed(api, user_id)["unread_count"] == 2
    first = _feed(api, user_id, limit=1)
    assert [row["id"] for row in first["items"]] == ["latest"]
    assert [row["id"] for row in _feed(api, user_id, cursor=first["next_cursor"])["items"]] == ["separate"]
    arrival = feedback("arrival", "a")
    platform._store.put_user(replace(user, notifications=(arrival, *entries)))
    path = "/users/me/notifications/latest/clear"
    assert api.request("POST", path).status_code == 401
    assert api.request("POST", path, as_user=other).status_code == 400
    for _ in range(2):
        assert api.ok("POST", path, as_user=user_id) == ["latest", "separate", "older"]
        assert [row["id"] for row in _feed(api, user_id)["items"]] == ["arrival"]
    read = api.ok("POST", "/users/me/notifications/arrival/read", as_user=user_id)
    assert set(read["dismissed_notification_ids"]) == {"arrival", "latest", "older"}
