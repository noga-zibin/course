"""Web push notifications: subscriptions, the /push API and match-event fan-out.

Delivery itself is faked: [FakeNotifier] captures enqueued PushMessages, so no network
is involved. Real delivery is pywebpush's job; the WebPushNotifier's worker is covered
by the log-provider default everywhere else.
"""

import base64
import datetime as dt
import os
from collections.abc import Sequence

from game_platform.config import PushConfig
from game_platform.models import WebPushSubscription
from game_platform.push import PushMessage, WebPushNotifier, generate_vapid_keys
from game_platform.store import InMemoryStore
from game_platform.tests.helpers import Api, validation_errors


class FakeNotifier:
    """Captures enqueued PushMessages instead of delivering them."""

    def __init__(self) -> None:
        self.messages: list[PushMessage] = []

    def enqueue(self, messages: Sequence[PushMessage]) -> None:
        self.messages.extend(messages)

    def close(self) -> None:
        pass


def _keys() -> dict[str, str]:
    """A plausible browser key pair: 65-byte P-256 point and 16-byte auth secret."""
    return {
        "p256dh": base64.urlsafe_b64encode(os.urandom(65)).rstrip(b"=").decode(),
        "auth": base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode(),
    }


def _body(endpoint: str, keys: dict[str, str] | None = None) -> dict:
    return {"endpoint": endpoint, "keys": keys or _keys(), "expiration_time": None}


def _subscribe(api: Api, user: str, endpoint: str):
    return api.request("POST", "/push/subscriptions", as_user=user, json=_body(endpoint))


def _subscribe_ok(api: Api, user: str, endpoint: str) -> dict:
    response = _subscribe(api, user, endpoint)
    assert response.status_code == 201, response.text
    return response.json()


def _api_with_notifier() -> tuple[Api, FakeNotifier]:
    notifier = FakeNotifier()
    return Api(push_notifier=notifier), notifier


def _messages_to(notifier: FakeNotifier, user_id: str) -> list[PushMessage]:
    return [m for m in notifier.messages if m.subscription.user_id == user_id]


# Configuration


def test_push_config_is_public_and_disabled_by_default(api: Api) -> None:
    assert api.ok("GET", "/push/config") == {"enabled": False, "native_enabled": True, "vapid_public_key": ""}


def test_push_config_reports_the_public_key_of_the_configured_pair() -> None:
    private_key, public_key = generate_vapid_keys()
    api = Api(
        push_config=PushConfig(
            provider="webpush",
            vapid_private_key=private_key,
            vapid_subject="mailto:ops@example.com",
        )
    )
    assert api.ok("GET", "/push/config") == {
        "enabled": True,
        "native_enabled": True,
        "vapid_public_key": public_key,
    }


def test_webpush_provider_requires_key_and_subject() -> None:
    from game_platform.push import make_push_notifier

    store = InMemoryStore()
    for config in (
        PushConfig(provider="webpush", vapid_subject="mailto:ops@example.com"),
        PushConfig(provider="webpush", vapid_private_key=generate_vapid_keys()[0]),
    ):
        try:
            make_push_notifier(config, store=store)
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {config}")


# Subscribing


def test_subscribe_and_list(api: Api) -> None:
    alice = api.new_user("alice")
    subscription = _subscribe_ok(api, alice, "https://push.example.com/s/1")
    assert subscription["endpoint"] == "https://push.example.com/s/1"
    assert "keys" not in subscription and "auth" not in subscription
    assert api.ok("GET", "/push/subscriptions", as_user=alice) == [subscription]


def test_push_endpoints_require_auth(api: Api) -> None:
    assert (
        api.request(
            "POST", "/push/subscriptions", json=_body("https://push.example.com/s/1")
        ).status_code
        == 401
    )
    assert api.request("GET", "/push/subscriptions").status_code == 401
    assert (
        api.request(
            "DELETE", "/push/subscriptions", params={"endpoint": "https://x"}
        ).status_code
        == 401
    )


def test_resubscribing_an_endpoint_updates_in_place(api: Api) -> None:
    alice = api.new_user("alice")
    first = _subscribe_ok(api, alice, "https://push.example.com/s/1")
    response = _subscribe(api, alice, "https://push.example.com/s/1")
    assert response.status_code == 200, response.text
    assert response.json()["id"] == first["id"]
    assert len(api.ok("GET", "/push/subscriptions", as_user=alice)) == 1


def test_a_new_login_on_the_same_browser_takes_over_its_endpoint(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, alice, "https://push.example.com/s/shared")
    # A known endpoint is updated, not created: 200, same id.
    response = _subscribe(api, bob, "https://push.example.com/s/shared")
    assert response.status_code == 200, response.text
    assert api.ok("GET", "/push/subscriptions", as_user=alice) == []
    assert api.ok("GET", "/push/subscriptions", as_user=bob) == [response.json()]
    assert api.request("DELETE", "/push/subscriptions", as_user=alice,
                       params={"endpoint": response.json()["endpoint"]}).status_code == 403
    assert api.ok("GET", "/push/subscriptions", as_user=bob) == [response.json()]


def test_subscribe_validates_the_browser_values(api: Api) -> None:
    alice = api.new_user("alice")
    cases = [
        _body("http://push.example.com/s/1"),  # not https
        _body("https://push.example.com/s/1", keys={"p256dh": "AAAA", "auth": _keys()["auth"]}),
        _body(
            "https://push.example.com/s/1",
            keys={"p256dh": _keys()["p256dh"], "auth": "dG9vLXNob3J0"},
        ),
    ]
    for body in cases:
        response = api.request("POST", "/push/subscriptions", as_user=alice, json=body)
        assert validation_errors(response), body
    assert api.ok("GET", "/push/subscriptions", as_user=alice) == []


def test_localhost_endpoints_are_allowed_for_development(api: Api) -> None:
    alice = api.new_user("alice")
    _subscribe_ok(api, alice, "http://localhost:8888/push/1")


def test_subscriptions_per_user_are_capped() -> None:
    api = Api(max_push_subscriptions_per_user=2)
    alice = api.new_user("alice")
    first = _subscribe_ok(api, alice, "https://push.example.com/s/1")
    _subscribe_ok(api, alice, "https://push.example.com/s/2")
    _subscribe_ok(api, alice, "https://push.example.com/s/3")
    remaining = api.ok("GET", "/push/subscriptions", as_user=alice)
    assert [s["endpoint"] for s in remaining] == [
        "https://push.example.com/s/2",
        "https://push.example.com/s/3",
    ]
    assert first["id"] not in [s["id"] for s in remaining]


def test_account_reassignment_cannot_bypass_subscription_cap() -> None:
    api = Api(max_push_subscriptions_per_user=2)
    alice, bob, cy = (api.new_user(name) for name in ("alice", "bob", "cy"))
    # Create the endpoints before Bob's existing devices: reassignment must
    # retain the device being enabled even when its creation date is older.
    old = _subscribe_ok(api, alice, "https://push.example.com/s/old")
    another = _subscribe_ok(api, cy, "https://push.example.com/s/another")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob1")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob2")
    for subscription in (old, another):
        response = _subscribe(api, bob, subscription["endpoint"])
        assert response.status_code == 200
        remaining = api.ok("GET", "/push/subscriptions", as_user=bob)
        assert len(remaining) == 2
        assert subscription["id"] in {item["id"] for item in remaining}


# Unsubscribing


def test_delete_by_id(api: Api) -> None:
    alice = api.new_user("alice")
    subscription = _subscribe_ok(api, alice, "https://push.example.com/s/1")
    api.ok("DELETE", f"/push/subscriptions/{subscription['id']}", as_user=alice)
    assert api.ok("GET", "/push/subscriptions", as_user=alice) == []
    assert (
        api.request(
            "DELETE", f"/push/subscriptions/{subscription['id']}", as_user=alice
        ).status_code
        == 404
    )


def test_delete_by_endpoint_is_idempotent(api: Api) -> None:
    alice = api.new_user("alice")
    _subscribe_ok(api, alice, "https://push.example.com/s/1")
    api.ok(
        "DELETE",
        "/push/subscriptions",
        as_user=alice,
        params={"endpoint": "https://push.example.com/s/1"},
    )
    assert api.ok("GET", "/push/subscriptions", as_user=alice) == []
    # Unknown endpoint: still 204.
    api.ok(
        "DELETE",
        "/push/subscriptions",
        as_user=alice,
        params={"endpoint": "https://push.example.com/s/1"},
    )


def test_users_cannot_delete_each_others_subscriptions(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    subscription = _subscribe_ok(api, alice, "https://push.example.com/s/1")
    assert (
        api.request(
            "DELETE", f"/push/subscriptions/{subscription['id']}", as_user=bob
        ).status_code
        == 403
    )
    assert (
        api.request(
            "DELETE",
            "/push/subscriptions",
            as_user=bob,
            params={"endpoint": "https://push.example.com/s/1"},
        ).status_code
        == 403
    )
    assert len(api.ok("GET", "/push/subscriptions", as_user=alice)) == 1


# Account lifecycle


def test_merging_accounts_moves_subscriptions_to_the_survivor(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    subscription = _subscribe_ok(api, alice, "https://push.example.com/s/1")
    api.ok("POST", f"/users/{alice}/merge", as_user=alice, json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]})
    assert api.ok("GET", "/push/subscriptions", as_user=bob) == [subscription]


def test_admin_deleting_a_user_removes_subscriptions() -> None:
    store = InMemoryStore()
    api = Api(store=store)
    alice = api.new_user("alice")
    _subscribe_ok(api, alice, "https://push.example.com/s/1")
    api.ok("DELETE", f"/admin/users/{alice}")
    assert store.list_push_subscriptions(user_id=alice) == []


# Match events


def test_a_move_notifies_the_players_who_gained_the_turn() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    # Subscribe after the join, so the join notification isn't part of the capture.
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")

    assert api.move(match_id, as_user=alice, next_turn=1).is_success
    (message,) = _messages_to(notifier, bob)
    assert (message.title, message.body) == ("Amber", "alice moved. Your turn in Amber")
    assert message.url == f"/match/{api.platform._store.get_match(match_id).invite_code}"
    assert message.tag == f"match-{match_id}-turn"
    assert _messages_to(notifier, alice) == []


def test_starting_a_match_notifies_nobody() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")
    game_id = api.new_game(owner=alice)
    # The join does notify alice (she has no subscription) — but start must not.
    api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    assert notifier.messages == []


def test_a_player_who_already_held_the_turn_is_not_told_again() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    api.move(match_id, as_user=alice, next_turn=[0, 1])  # bob gains the turn
    assert len(_messages_to(notifier, bob)) == 1
    api.move(match_id, as_user=bob, next_turn=[0, 1])  # both keep it
    api.move(match_id, as_user=alice, next_turn=[0, 1])
    assert len(_messages_to(notifier, bob)) == 1


def test_ending_a_match_notifies_the_other_players() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    api.move(match_id, as_user=alice, next_turn=None)
    (message,) = _messages_to(notifier, bob)
    assert message.body == "The match in Amber is over"
    assert message.tag == f"match-{match_id}-over"


def test_solo_client_does_not_notify_itself_after_a_computer_move() -> None:
    api, notifier = _api_with_notifier()
    alice = api.new_user("alice")
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")
    game_id = api.new_game(owner=alice, allowed_player_counts=(3,))
    match_id = api.new_match(
        owner=alice, game_id=game_id, num_computer_opponents=2, start=True
    )

    before = api.platform._store.get_user(alice).notifications
    assert before == ()
    # A legacy computer still takes its turn, but this private single-owner
    # match must not generate opponent alerts, turn pushes or inbox messages.
    api.move(match_id, as_user=alice, next_turn=2)
    saved = api.ok("GET", f"/matches/{match_id}", as_user=alice)
    assert saved["match_kind"] == "computer"
    assert saved["turn_of_player_indices"] == [0] and saved["move_count"] == 2
    assert notifier.messages == []
    assert api.platform._store.get_user(alice).notifications == before
    api.move(match_id, as_user=alice, next_turn=None)
    assert notifier.messages == []
    assert api.platform._store.get_user(alice).notifications == before


def test_every_subscription_of_a_user_is_notified() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob-phone")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob-laptop")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    api.move(match_id, as_user=alice, next_turn=1)
    assert len(_messages_to(notifier, bob)) == 2


def test_notifications_are_localized_for_the_recipient() -> None:
    api, notifier = _api_with_notifier()
    alice = api.new_user("alice")
    account = api.ok("POST", "/users", json={"display_name": "bob", "locale": "es"})
    bob = account["id"]
    api.passwords_by_user_id[bob] = account["password"]
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    api.move(match_id, as_user=alice, next_turn=1)
    (message,) = _messages_to(notifier, bob)
    assert message.body == "alice ha jugado. Tu turno en Amber"


def test_joining_a_match_notifies_the_players_already_in_it() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id)

    api.ok("POST", f"/matches/{match_id}/join", as_user=bob)
    (message,) = _messages_to(notifier, alice)
    assert message.body == "bob joined your match in Amber"


def test_leaving_mid_match_notifies_the_remaining_players() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice, allows_leave_mid_match=True)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")

    api.ok("POST", f"/matches/{match_id}/leave", as_user=bob)
    (message,) = _messages_to(notifier, alice)
    assert message.body == "The match in Amber is over"


def test_leaving_that_ends_the_match_sends_match_over() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)  # leaving mid-match not allowed
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")

    api.ok("POST", f"/matches/{match_id}/leave", as_user=bob)
    (message,) = _messages_to(notifier, alice)
    assert message.body == "The match in Amber is over"


def test_leaving_the_waiting_room_tells_nobody() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob])
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")

    api.ok("POST", f"/matches/{match_id}/leave", as_user=bob)
    assert notifier.messages == []


def test_users_without_subscriptions_get_nothing() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)

    api.move(match_id, as_user=alice, next_turn=1)
    assert notifier.messages == []


# Test notification


def test_push_test_requires_a_subscription(api: Api) -> None:
    alice = api.new_user("alice")
    assert api.request("POST", "/push/test", as_user=alice).status_code == 404


def test_push_test_notifies_the_callers_subscriptions() -> None:
    api, notifier = _api_with_notifier()
    alice = api.new_user("alice")
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")
    assert api.request("POST", "/push/test", as_user=alice).status_code == 202
    (message,) = _messages_to(notifier, alice)
    assert message.body == "Test notification from BuildPlay"
    assert message.url == "/static/portal.html"


def test_admin_custom_push_targets_one_enabled_account_and_uses_its_inbox() -> None:
    api, notifier = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")
    path = "/admin/push/send"
    payload = {"user_id": alice, "title": "Ready to play? ♟", "body": "Come back for a round.",
               "url": "/community/tic-tac-toe/2"}

    player_headers = {"X-User-Id": alice, "X-User-Password": api.passwords_by_user_id[alice]}
    assert api.client.post(path, headers=player_headers, json=payload).status_code == 401
    assert api.builder.post(path, json=payload).status_code == 401
    assert api.local.post(path, json=payload).status_code == 404
    _subscribe_ok(api, alice, "https://push.example.com/s/alice")

    for url in ("https://other.test/portal", "//other.test/portal", "/admin",
                "/community/tic--tac-toe/2", "/tournament/" + "a" * 65,
                "/portal#link-email=token", "/portal?incoming=1", "/auth/app-login#app-login=token"):
        assert api.local.post(path, json={**payload, "url": url}).status_code == 422, url
    assert not notifier.messages

    response = api.local.post(path, json=payload)
    assert response.status_code == 202, response.text
    (message,) = notifier.messages
    assert message.subscription.user_id == alice
    assert (message.title, message.body, message.url) == (payload["title"], payload["body"], payload["url"])
    assert message.notification_id == response.json()["notification_id"]
    item, = api.ok("GET", "/users/me/notifications", as_user=alice)["items"]
    assert (item["id"], item["event"], item["url"]) == (message.notification_id, "announcement", message.url)

    api.ok("PATCH", f"/users/{alice}", as_user=alice, json={"notifications_enabled": False})
    assert api.local.post(path, json=payload).status_code == 409
    assert notifier.messages == [message]


def test_admin_announcement_linked_to_a_match_keeps_its_own_inbox_entry() -> None:
    api, _ = _api_with_notifier()
    alice, bob = api.new_user("alice"), api.new_user("bob")
    _subscribe_ok(api, bob, "https://push.example.com/s/bob")
    game = api.new_game(owner=alice)
    match = api.new_match(owner=alice, game_id=game, joiners=[bob], start=True)
    assert api.move(match, as_user=alice, next_turn=1).status_code == 201
    path = "/users/me/notifications"
    turn, = api.ok("GET", path, as_user=bob)["items"]
    assert (turn["event"], turn["match_id"]) == ("turn", match)

    response = api.local.post("/admin/push/send", json={
        "user_id": bob, "title": "Announcement", "body": "Check out this match.", "url": turn["url"],
    })
    assert response.status_code == 202, response.text
    announcement = response.json()["notification_id"]
    inbox = api.ok("GET", path, as_user=bob)
    assert inbox["unread_count"] == 2
    assert {item["id"]: item.get("match_id") for item in inbox["items"]} == {
        announcement: None, turn["id"]: match,
    }

    api.ok("POST", f"{path}/{announcement}/read", as_user=bob)
    remaining, = api.ok("GET", path, as_user=bob)["items"]
    assert remaining["id"] == turn["id"]


# Real delivery (WebPushNotifier)


def test_webpush_notifier_hands_pywebpush_a_text_key(monkeypatch) -> None:
    """Regression: the notifier used to hand pywebpush the VAPID key as PEM
    bytes; its Vapid.from_string calls .encode() on the key (and only accepts
    the base64url form besides), so every real delivery died with
    AttributeError before anything reached a push service. The notifier must
    pass the configured base64url key through as a string."""
    from py_vapid import Vapid

    import game_platform.push as push_module

    sent: dict = {}
    monkeypatch.setattr(push_module, "webpush", lambda **kwargs: sent.update(kwargs))
    private_key, _public_key = generate_vapid_keys()
    notifier = WebPushNotifier(
        config=PushConfig(
            provider="webpush",
            vapid_private_key=private_key,
            vapid_subject="mailto:ops@example.com",
        ),
        store=InMemoryStore(),
    )
    keys = _keys()
    now = dt.datetime.now(dt.timezone.utc)
    message = PushMessage(
        subscription=WebPushSubscription(
            id="sub-1",
            user_id="user-1",
            endpoint="https://fcm.googleapis.com/fcm/send/test",
            p256dh=keys["p256dh"],
            auth=keys["auth"],
            created_at=now,
            updated_at=now,
        ),
        title="Your turn in Amber",
        body="Test",
        url="/static/portal.html",
        tag="match-1-turn",
    )
    try:
        notifier.deliver(message)
    finally:
        notifier.close()
    key = sent["vapid_private_key"]
    assert isinstance(key, str)
    assert key == private_key
    # The exact call that used to crash: py_vapid must accept what we hand over.
    Vapid.from_string(private_key=key)
