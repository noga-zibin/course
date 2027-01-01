"""Tests for third-party login, login codes, and account merging."""
from game_platform.oauth import ProviderProfile
from game_platform.tests.helpers import TEST_DECLARATIVE_UI

import datetime as dt
import re
from dataclasses import replace
from unittest.mock import patch

import httpx
import pytest

from pathlib import Path

import game_platform.api as api_module
from game_platform import senders
from game_platform.config import (
    AuthConfig,
    EmailAuthConfig,
    GoogleAuthConfig,
    SmsAuthConfig,
)
from game_platform.json_file_store import JsonFileStore
from game_platform.models import GameRules
from game_platform.senders import QueuedEmailSender
from game_platform.service import (
    ConflictError,
    GamePlatform,
    InvalidRequestError,
    NotFoundError,
)
from game_platform.store import InMemoryStore
from game_platform.tests.helpers import Api, ECHO_SERVER_CODE, TEST_GAME_SCHEMAS, error


class Clock:
    def __init__(self) -> None:
        self.now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kwargs: int) -> None:
        self.now += dt.timedelta(**kwargs)


class RecordingSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_login_code(self, destination: str, code: str) -> None:
        self.sent.append((destination, code))


def _google_api(
    monkeypatch: pytest.MonkeyPatch, subject: str = "sub-1", name: str = "Gina"
) -> Api:
    api = Api(auth_config=AuthConfig(google=GoogleAuthConfig(client_id="g-client")))
    monkeypatch.setattr(
        api_module,
        "verify_google_id_token",
        lambda token, client_id: ProviderProfile(
            subject,
            name,
            "gina@example.com",
            "https://pic/gina",
        ),
    )
    return api


def _track(api: Api, response: dict) -> str:
    """Registers an /auth/* response's credentials with the test helper."""
    api.passwords_by_user_id[response["user_id"]] = response["password"]
    return response["user_id"]


def _sms_api() -> tuple[Api, RecordingSender]:
    sender = RecordingSender()
    api = Api(
        auth_config=AuthConfig(sms=SmsAuthConfig(provider="twilio")),
        sms_sender=sender,
    )
    return api, sender


# /auth/config


def test_auth_config_reports_the_enabled_login_methods() -> None:
    api = Api(
        auth_config=AuthConfig(
            google=GoogleAuthConfig(client_id="g-client"),
            sms=SmsAuthConfig(provider="twilio"),
            email=EmailAuthConfig(provider="smtp"),
        )
    )
    assert api.ok("GET", "/auth/config") == {
        "google_client_id": "g-client",
        "google_redirect_origins": [],
        "phone_login_enabled": True,
        "phone_call_enabled": False,
        "email_login_enabled": True,
        "oauth_providers": [],
    }


def test_auth_config_is_all_disabled_by_default() -> None:
    assert Api().ok("GET", "/auth/config") == {
        "google_client_id": "",
        "google_redirect_origins": [],
        "phone_login_enabled": False,
        "phone_call_enabled": False,
        "email_login_enabled": False,
        "oauth_providers": [],
    }


# Google login


@pytest.mark.parametrize("link", [False, True])
def test_google_redirect_returns_a_one_time_tab_bound_login(monkeypatch, link):
    origin = "https://testserver"
    api = Api(auth_config=AuthConfig(
        google=GoogleAuthConfig(client_id="g-client", redirect_origins=(origin,)),
    ))
    assert api.ok("GET", "/auth/config")["google_redirect_origins"] == [origin]
    nonce = "a" * 32
    verifier_calls = []

    def verify(token, client_id):
        verifier_calls.append((token, client_id))
        return ProviderProfile("google-subject", "Google Player", "player@example.com", ""), nonce

    monkeypatch.setattr(api_module, "verify_google_redirect_token", verify)
    headers = {"Cookie": "g_csrf_token=fixture-csrf"}
    callback = origin + "/auth/google/redirect"
    refused = api.client.post(callback, headers=headers, data={
        "credential": "google-credential", "g_csrf_token": "different",
    })
    assert "ticket: null" in refused.text
    assert not verifier_calls

    def issue_ticket():
        returned = api.client.post(callback, headers=headers, data={
            "credential": "google-credential", "g_csrf_token": "fixture-csrf",
        })
        assert returned.status_code == 200
        assert returned.headers["cache-control"] == "private, no-store"
        assert "google-credential" not in returned.text
        assert "player@example.com" not in returned.text
        return re.search(r'ticket: "([A-Za-z0-9_-]{43})"', returned.text)[1]

    ticket = issue_ticket()
    guest = api.new_user("Guest") if link else None
    path = "/auth/google/redirect/exchange"
    assert api.request("POST", path, as_user=guest, json={
        "ticket": ticket, "nonce": "b" * 32,
    }).status_code == 400
    assert verifier_calls == [("google-credential", "g-client")]

    proof = {"ticket": issue_ticket(), "nonce": nonce}
    result = api.ok("POST", path, as_user=guest, json=proof)
    assert result["linked_accounts"][0]["kind"] == "google"
    assert result["linked_accounts"][0]["identifier"] == "google-subject"
    if guest:
        assert result["user_id"] == guest
    assert api.request("POST", path, as_user=guest, json=proof).status_code == 400


def test_google_login_creates_a_user_on_first_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    first = api.ok("POST", "/auth/google", json={"id_token": "token"})
    assert first["display_name"] == "Gina"
    assert first["password"]
    assert first["merged_from_user_id"] is None
    assert [
        (account["kind"], account["identifier"]) for account in first["linked_accounts"]
    ] == [("google", "sub-1")]
    # The same Google account logs back into the same user.
    second = api.ok("POST", "/auth/google", json={"id_token": "token"})
    assert second["user_id"] == first["user_id"]


def test_google_login_saves_profile_details(monkeypatch: pytest.MonkeyPatch) -> None:
    api = _google_api(monkeypatch)
    response = api.ok("POST", "/auth/google", json={"id_token": "token"})
    assert response["display_name"] == "Gina"
    assert response["email"] == "gina@example.com"
    assert response["picture_url"].startswith("/static/avatars/users/")
    # The public user profile exposes the picture but not the email.
    profile = api.ok("GET", f"/users/{response['user_id']}")
    assert profile["picture_url"] == response["picture_url"]
    assert "email" not in profile


def test_google_keeps_private_profile_and_falls_back_to_given_and_family_names(monkeypatch):
    api = Api(auth_config=AuthConfig(google=GoogleAuthConfig(client_id="g-client")))
    claims = {"sub": "google-id", "given_name": "Ana", "family_name": "Díaz", "picture": "https://pic/ana",
              "email": "ana@example.test", "email_verified": True, "locale": "es", "nonce": "private"}
    monkeypatch.setattr("game_platform.oauth._verified_google_claims", lambda *a: claims)
    first = api.ok("POST", "/auth/google", json={"id_token": "token"})
    assert first["display_name"] == "Ana Díaz"
    uid = first["user_id"]
    link = api.platform.get_user(uid).linked_accounts[0]
    assert link.identifier == "google-id"
    assert link.provider_profile == {
        "display_name": "Ana Díaz", "given_name": "Ana", "family_name": "Díaz", "locale": "es",
        "picture_url": "https://pic/ana", "email": "ana@example.test", "email_verified": True,
    }
    claims.clear()
    claims["sub"] = "google-id"
    assert api.ok("POST", "/auth/google", json={"id_token": "token"})["display_name"] == "Ana Díaz"
    assert api.platform.get_user(uid).linked_accounts[0].provider_profile == link.provider_profile
    api.platform.update_user(caller_id=uid, user_id=uid, display_name="Chosen")
    claims["name"] = "Updated"
    assert api.ok("POST", "/auth/google", json={"id_token": "token"})["display_name"] == "Chosen"
    assert api.platform.get_user(uid).linked_accounts[0].provider_profile["display_name"] == "Updated"


def test_google_login_refreshes_changed_profile_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    first = api.ok("POST", "/auth/google", json={"id_token": "token"})
    monkeypatch.setattr(
        api_module,
        "verify_google_id_token",
        lambda token, client_id: ProviderProfile(
            "sub-1",
            "Gina Smith",
            "gina.smith@example.com",
            "https://pic/new",
        ),
    )
    second = api.ok("POST", "/auth/google", json={"id_token": "token"})
    assert second["user_id"] == first["user_id"]
    assert second["display_name"] == "Gina Smith"
    assert second["email"] == "gina.smith@example.com"
    assert second["picture_url"] == first["picture_url"]


def test_google_login_needs_configuration() -> None:
    assert error(Api().request("POST", "/auth/google", json={"id_token": "x"})) == (
        501,
        "Google login is not configured",
    )


def test_google_login_rejects_bad_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    api = _google_api(monkeypatch)
    monkeypatch.setattr(
        api_module,
        "verify_google_id_token",
        lambda token, client_id: (_ for _ in ()).throw(
            api_module.ProviderError("Google rejected the token")
        ),
    )
    assert error(api.request("POST", "/auth/google", json={"id_token": "bad"})) == (
        502,
        "Google rejected the token",
    )


# Apple login


@pytest.mark.parametrize("saved_email", ["", "guest@example.test"])
def test_apple_login_after_link_preserves_guest_profile(saved_email: str) -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    guest = platform.create_user(display_name="Custom guest", email=saved_email)
    relay = "hidden@privaterelay.appleid.com"
    linked, _ = platform.login_with_linked_account(
        kind="apple", identifier="apple-sub", display_name="Player", email=relay, as_user_id=guest.id
    )
    assert (linked.display_name, linked.email) == (guest.display_name, saved_email)

    signed_in, _ = platform.login_with_linked_account(
        kind="apple", identifier="apple-sub", display_name="Player", email=relay
    )
    assert signed_in.id == guest.id
    assert signed_in.display_name == guest.display_name
    assert signed_in.email == (saved_email or relay)
    stored = platform.get_user(guest.id)
    assert (stored.display_name, stored.email) == (signed_in.display_name, signed_in.email)


def test_apple_relink_keeps_custom_name_and_refreshes_shared_email() -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    user, _ = platform.login_with_linked_account(
        kind="apple", identifier="apple-sub", display_name="Player", email="hidden@privaterelay.appleid.com"
    )
    platform.update_user(caller_id=user.id, user_id=user.id, display_name="Custom name")
    linked, _ = platform.login_with_linked_account(
        kind="apple", identifier="apple-sub", display_name="Another placeholder",
        email="shared@example.test", as_user_id=user.id,
    )
    assert linked.display_name == "Custom name"
    assert linked.email == "shared@example.test"


# Phone and email codes


def test_phone_login_sends_and_verifies_a_code() -> None:
    api, sender = _sms_api()
    started = api.ok(
        "POST", "/auth/phone/start", json={"phone_number": "+1 (555) 123-4567"}
    )
    assert started["expires_in_seconds"] == 600
    assert len(sender.sent) == 1
    destination, code = sender.sent[0]
    assert destination == "+15551234567"
    response = api.ok(
        "POST",
        "/auth/phone/verify",
        json={
            "verification_id": started["verification_id"],
            "code": code,
            "display_name": "Tex",
        },
    )
    assert response["display_name"] == "Tex"
    assert [
        (account["kind"], account["identifier"])
        for account in response["linked_accounts"]
    ] == [("phone", "+15551234567")]
    # Codes are single-use.
    assert error(
        api.request(
            "POST",
            "/auth/phone/verify",
            json={"verification_id": started["verification_id"], "code": code},
        )
    ) == (404, "verification not found or expired")


@pytest.mark.parametrize(
    ("provider_response", "expected_status"),
    [
        (httpx.Response(400, json={"code": 60200, "message": "Invalid parameter: To"}), 400),
        (httpx.Response(400, json={"code": 60200, "message": "Invalid parameter: Channel"}), 502),
        (httpx.Response(503, text="Provider temporarily unavailable"), 502),
    ],
)
def test_phone_start_distinguishes_a_rejected_number_from_provider_errors(
    monkeypatch, provider_response, expected_status
) -> None:
    api = Api(auth_config=AuthConfig(sms=SmsAuthConfig(provider="verify")))
    api.client.app.state.verify_client = senders.TwilioVerifyClient(
        account_sid="local-account", auth_token="local-token", service_sid="local-service"
    )
    monkeypatch.setattr(senders.httpx, "post", lambda *args, **kwargs: provider_response)
    response = api.request("POST", "/auth/phone/start", json={"phone_number": "+15551234567"})
    assert response.status_code == expected_status, response.text


def test_email_login_normalizes_the_address() -> None:
    sender = RecordingSender()
    api = Api(
        auth_config=AuthConfig(email=EmailAuthConfig(provider="smtp")),
        email_sender=sender,
    )
    started = api.ok(
        "POST", "/auth/email/start", json={"email": "  Player@Example.COM "}
    )
    destination, code = sender.sent[0]
    assert destination == "player@example.com"
    response = api.ok(
        "POST",
        "/auth/email/verify",
        json={"verification_id": started["verification_id"], "code": code},
    )
    # Without a display name, the address's local part is used.
    assert response["display_name"] == "player"


def test_phone_login_needs_configuration() -> None:
    assert error(
        Api().request(
            "POST", "/auth/phone/start", json={"phone_number": "+15551234567"}
        )
    ) == (501, "phone login is not configured")


def test_email_login_needs_configuration() -> None:
    assert error(
        Api().request("POST", "/auth/email/start", json={"email": "a@b.c"})
    ) == (501, "email login is not configured")


@pytest.mark.parametrize("route", ["/auth/email/start", "/auth/email/magic/start"])
def test_email_requests_enqueue_before_returning(route) -> None:
    sender = QueuedEmailSender()
    api = Api(auth_config=AuthConfig(email=EmailAuthConfig(provider="resend")), email_sender=sender)
    with patch.object(sender.outbox, "enqueue", return_value={"id": "mail", "status": "queued"}) as enqueue:
        response = api.request("POST", route, json={"email": "player@example.test"})
    assert response.status_code == 200
    assert enqueue.call_args.args[1]["to"] == ["player@example.test"]
    if route == "/auth/email/start":
        payload = enqueue.call_args.args[1]
        assert payload["subject"] == "BuildPlay — Sign-in code"
        assert "buildplay.fun" not in payload["text"] and "://" not in payload["text"]
        code = payload["text"].split("\n\n")[1]
        assert code.isdigit() and len(code) == 6
    assert enqueue.call_args.kwargs["ttl"] == (600 if route == "/auth/email/start" else 900)


def test_bad_phone_numbers_and_emails_are_rejected() -> None:
    api, _ = _sms_api()
    assert (
        error(
            api.request("POST", "/auth/phone/start", json={"phone_number": "555-1234"})
        )[0]
        == 400
    )
    email_api = Api(auth_config=AuthConfig(email=EmailAuthConfig(provider="smtp")))
    assert (
        error(email_api.request("POST", "/auth/email/start", json={"email": "nope"}))[0]
        == 400
    )


def test_wrong_codes_are_rejected_then_locked_out() -> None:
    api, sender = _sms_api()
    started = api.ok("POST", "/auth/phone/start", json={"phone_number": "+15551234567"})
    body = {"verification_id": started["verification_id"], "code": "000000"}
    for _ in range(5):
        assert error(api.request("POST", "/auth/phone/verify", json=body)) == (
            400,
            "wrong code",
        )
    assert error(api.request("POST", "/auth/phone/verify", json=body)) == (
        409,
        "too many wrong codes; request a new one",
    )


def test_a_new_code_invalidates_the_previous_one() -> None:
    api, sender = _sms_api()
    first = api.ok("POST", "/auth/phone/start", json={"phone_number": "+15551234567"})
    second = api.ok("POST", "/auth/phone/start", json={"phone_number": "+15551234567"})
    _, first_code = sender.sent[0]
    _, second_code = sender.sent[1]
    assert error(
        api.request(
            "POST",
            "/auth/phone/verify",
            json={"verification_id": first["verification_id"], "code": first_code},
        )
    ) == (404, "verification not found or expired")
    response = api.ok(
        "POST",
        "/auth/phone/verify",
        json={"verification_id": second["verification_id"], "code": second_code},
    )
    assert response["user_id"]


def test_too_many_code_requests_are_rate_limited() -> None:
    clock = Clock()
    platform = GamePlatform(
        store=InMemoryStore(), clock=clock, new_verification_code=lambda: "123456"
    )
    for _ in range(5):
        platform.start_verification(kind="email", identifier="a@b.c")
    with pytest.raises(ConflictError):
        platform.start_verification(kind="email", identifier="a@b.c")


def test_expired_codes_are_rejected() -> None:
    clock = Clock()
    platform = GamePlatform(
        store=InMemoryStore(), clock=clock, new_verification_code=lambda: "123456"
    )
    verification_id, code, _ = platform.start_verification(
        kind="phone", identifier="+15551234567"
    )
    clock.advance(minutes=11)
    with pytest.raises(NotFoundError):
        platform.verify_code(verification_id=verification_id, code=code)


def test_unknown_verification_ids_are_rejected() -> None:
    api, _ = _sms_api()
    assert error(
        api.request(
            "POST",
            "/auth/phone/verify",
            json={"verification_id": "nope", "code": "123456"},
        )
    ) == (404, "verification not found or expired")


# Linking and merging


def test_linking_a_login_to_the_current_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    bob = api.new_user("bob")
    assert api.ok("GET", "/auth/me", as_user=bob)["verified_login_bonus_granted"] is False
    response = api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=bob)
    assert response["verified_login_bonus_granted"] is True
    assert response["tokens_credited"] == 10
    assert response["user_id"] == bob
    assert response["merged_from_user_id"] is None
    assert ("google", "sub-1") in [
        (account["kind"], account["identifier"])
        for account in response["linked_accounts"]
    ]
    # /auth/me shows the same linked logins.
    me = api.ok("GET", "/auth/me", as_user=bob)
    assert me["verified_login_bonus_granted"] is True
    assert me["tokens_credited"] == 0
    assert me["user_id"] == bob
    assert ("google", "sub-1") in [
        (account["kind"], account["identifier"]) for account in me["linked_accounts"]
    ]


def test_auth_me_remembers_bonus_after_tokens_are_spent(monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    api = _google_api(monkeypatch)
    user_id = _track(api, api.ok("POST", "/auth/google", json={"id_token": "token"}))
    store = api.platform._store
    store.put_user(replace(store.get_user(user_id), token_balance=0))
    assert api.ok("GET", "/auth/me", as_user=user_id)["verified_login_bonus_granted"] is True
    assert "verified_login_bonus_granted" not in api.ok("GET", f"/users/{user_id}")


def test_linking_a_login_owned_by_someone_else_merges_the_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    google_id = _track(api, api.ok("POST", "/auth/google", json={"id_token": "token"}))
    game_id = api.new_game(owner=google_id)
    match_id = api.new_match(game_id=game_id, owner=google_id)
    bob = api.new_user("bob")
    # Bob is a guest, so the Google account survives and Bob is replaced by it.
    decision = api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=bob)
    assert set(decision) == {"merge_ticket", "display_name", "token_balance"}
    assert api.platform.get_user(bob).id == bob
    proof = {"ticket": decision["merge_ticket"], "action": "merge"}
    assert api.request("POST", "/auth/link/resolve", json=proof, as_user=google_id).status_code == 409
    response = api.ok("POST", "/auth/link/resolve", json=proof, as_user=bob)
    assert api.request("POST", "/auth/link/resolve", json=proof, as_user=bob).status_code == 409
    assert response["user_id"] == google_id
    assert response["merged_from_user_id"] == bob
    # Bob's account was not deleted: every use of it resolves to the survivor.
    assert api.ok("GET", f"/users/{bob}")["id"] == google_id
    assert api.ok("GET", "/auth/me", as_user=bob)["user_id"] == google_id
    assert "owner_user_id" not in api.ok("GET", f"/games/{game_id}")
    assert api.ok("GET", f"/matches/{match_id}")["owner_user_id"] == google_id
    assert ("google", "sub-1") in [
        (account["kind"], account["identifier"])
        for account in response["linked_accounts"]
    ]


@pytest.mark.parametrize("action", ["keep", "switch", "merge"])
def test_spent_wallet_with_matches_requires_choice(monkeypatch, action):
    api = _google_api(monkeypatch)
    other = _track(api, api.ok("POST", "/auth/google", json={"id_token": "token"}))
    match = api.new_match(game_id=api.new_game(owner=other), owner=other)
    store = api.platform._store
    store.put_user(replace(store.get_user(other), token_balance=0))
    current = api.new_user("Current", tokens=7)
    decision = api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=current)
    assert decision["token_balance"] == 0
    assert store.get_user(current).token_balance == 7
    result = api.ok("POST", "/auth/link/resolve", as_user=current,
                    json={"ticket": decision["merge_ticket"], "action": action})
    if action == "merge":
        assert result["merged_from_user_id"] == current
        assert store.get_user(other).token_balance == 7
    else:
        assert store.get_user(other).token_balance == 0
        assert store.get_user(current).token_balance == 7
        assert api.platform.get_user(current).id == current
        if action == "keep":
            assert result is None
        else:
            assert result["user_id"] == other
            assert result["merged_from_user_id"] is None
    assert store.get_match(match).owner_user_id == other


def test_browser_link_proves_control_and_unlink_invalidates_pending_merge(monkeypatch):
    api = _google_api(monkeypatch)
    current = api.new_user("Current")
    other = _track(api, api.ok("POST", "/auth/google", json={"id_token": "token"}))
    body = {"user_id": other, "password": "wrong"}
    assert api.request("POST", "/auth/link/browser", as_user=current, json=body).status_code == 401
    body["password"] = api.passwords_by_user_id[other]
    decision = api.ok("POST", "/auth/link/browser", as_user=current, json=body)
    unlink = {"kind": "google", "identifier": "sub-1"}
    assert api.request("POST", "/auth/unlink", as_user=current, json=unlink).status_code == 404
    assert not api.ok("POST", "/auth/unlink", as_user=other, json=unlink)["is_verified"]
    assert api.request("POST", "/auth/link/resolve", as_user=current,
                       json={"ticket": decision["merge_ticket"], "action": "merge"}).status_code == 409
    assert api.platform.get_user(other).token_balance == 10
    fresh = api.ok("POST", "/auth/google", json={"id_token": "token"})
    assert fresh["user_id"] not in (current, other)


def test_merge_moves_everything_and_marks_the_source_replaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    ann = api.new_user("ann")
    bob = api.new_user("bob")
    # Ann links a Google login and owns a game and a match she plays in.
    ann_auth = api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=ann)
    assert ann_auth["user_id"] == ann
    game_id = api.new_game(owner=ann)
    match_id = api.new_match(game_id=game_id, owner=ann)
    bob_game_id = api.new_game(owner=bob)
    # Bob is a guest, so he is the one merged away (into Ann), whatever the URL.
    merged = api.ok(
        "POST", f"/users/{bob}/merge", json={"into_user_id": ann, "into_password": api.passwords_by_user_id[ann]}, as_user=bob
    )
    assert merged["id"] == ann
    # Bob's account was not deleted: it resolves to Ann and his stuff moved over.
    assert api.ok("GET", f"/users/{bob}")["id"] == ann
    assert api.ok("GET", "/auth/me", as_user=bob)["user_id"] == ann
    assert "owner_user_id" not in api.ok("GET", f"/games/{game_id}")
    assert "owner_user_id" not in api.ok("GET", f"/games/{bob_game_id}")
    match = api.ok("GET", f"/matches/{match_id}")
    assert match["owner_user_id"] == ann
    assert match["players"][0]["user_id"] == ann
    assert ("google", "sub-1") in [
        (account["kind"], account["identifier"])
        for account in api.ok("GET", "/auth/me", as_user=ann)["linked_accounts"]
    ]


def test_merge_requires_authenticating_as_the_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    ann = api.new_user("ann")
    bob = api.new_user("bob")
    # Bob can't absorb Ann's account.
    assert error(
        api.request(
            "POST", f"/users/{ann}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=bob
        )
    ) == (403, "only the source user can request the merge")
    # Nobody can merge a user into itself.
    assert error(
        api.request(
            "POST", f"/users/{ann}/merge", json={"into_user_id": ann, "into_password": api.passwords_by_user_id[ann]}, as_user=ann
        )
    ) == (400, "cannot merge a user into itself")
    # The target has to exist.
    assert error(
        api.request(
            "POST", f"/users/{ann}/merge", json={"into_user_id": "nobody", "into_password": "x"}, as_user=ann
        )
    ) == (404, "user not found")
    # Anonymous callers can't merge at all.
    assert (
        error(api.request("POST", f"/users/{ann}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}))[0]
        == 401
    )
    # Either direction works with both credentials. Survivor rank still applies.
    api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=ann)
    assert api.request("POST", f"/users/{ann}/merge", as_user=bob,
                       json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}).status_code == 403
    merged = api.ok("POST", f"/users/{ann}/merge", as_user=ann,
                    json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]})
    assert merged["id"] == ann


def test_merge_into_someone_elses_account_needs_their_password() -> None:
    # Regression: a fresh guest used to merge itself into any public user id and
    # then act as that user (and read its password from /auth/me).
    api = Api()
    victim = api.new_user("victim")
    attacker = api.new_user("attacker")
    for body in (
        {"into_user_id": victim, "into_password": api.passwords_by_user_id[attacker]},
        {"into_user_id": victim, "into_password": "guess"},
    ):
        assert error(
            api.request("POST", f"/users/{attacker}/merge", json=body, as_user=attacker)
        ) == (403, "into_password is not the target account's password")
    # Leaving the password out is a validation error.
    assert api.request(
        "POST", f"/users/{attacker}/merge", json={"into_user_id": victim}, as_user=attacker
    ).status_code == 422
    # Nothing was merged: the attacker is still only themselves.
    me = api.ok("GET", "/auth/me", as_user=attacker)
    assert me["user_id"] == attacker
    assert me["password"] != api.passwords_by_user_id[victim]
    assert api.ok("GET", f"/users/{attacker}")["replaced_by_user_id"] is None


def test_merge_rewrites_match_seats_and_hidden_flags() -> None:
    api = Api()
    ann = api.new_user("ann")
    bob = api.new_user("bob")
    carol = api.new_user("carol")
    game_id = api.new_game(owner=ann, allowed_player_counts=(2, 3))
    match_id = api.new_match(game_id=game_id, owner=carol, joiners=[ann], start=True)
    # End the match, then have Ann hide it from her own list.
    turn = api.match_summary(match_id)["turn"]
    api.move(match_id, as_user=carol if 0 in turn else ann, next_turn=None)
    api.ok("DELETE", f"/matches/{match_id}", as_user=ann)
    api.ok("POST", f"/users/{ann}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=ann)
    match = api.ok("GET", f"/matches/{match_id}")
    assert match["players"][1]["user_id"] == bob
    # Bob's own list hides it now; Ann's old credentials keep working as Bob.
    assert match_id not in [m["id"] for m in api.ok("GET", "/matches", as_user=bob)]
    assert [m["id"] for m in api.ok("GET", "/matches", as_user=ann)] == [
        m["id"] for m in api.ok("GET", "/matches", as_user=bob)
    ]


def test_merge_does_not_duplicate_an_already_linked_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    ann = api.new_user("ann")
    bob = api.new_user("bob")
    api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=ann)
    # Bob links a *different* Google account first.
    monkeypatch.setattr(
        api_module,
        "verify_google_id_token",
        lambda token, cid: ProviderProfile("sub-2", "Bea", "bea@example.com", ""),
    )
    api.ok("POST", "/auth/google", json={"id_token": "token"}, as_user=bob)
    # Merge Ann into Bob: Bob keeps both logins, no duplicates; Ann is replaced.
    api.ok("POST", f"/users/{ann}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=ann)
    kinds = [
        (account["kind"], account["identifier"])
        for account in api.ok("GET", "/auth/me", as_user=bob)["linked_accounts"]
    ]
    assert sorted(kinds) == [("google", "sub-1"), ("google", "sub-2")]
    assert api.ok("GET", f"/users/{ann}")["id"] == bob


def test_merge_works_through_the_file_backed_store(tmp_path: Path) -> None:
    """The file-backed store must implement every store method the merge uses
    (regression test: it once missed two)."""
    store = JsonFileStore(tmp_path / "data.json")
    try:
        platform = GamePlatform(store=store, clock=Clock())
        ann = platform.create_user(display_name="ann")
        bob = platform.create_user(display_name="bob")
        game = platform.create_game(

            name="g",
            description="",
            rules=GameRules(
                allowed_player_counts=(2,),
                allows_leave_mid_match=True,
                allows_join_mid_match=False,
            ),
            code="<div/>",
            server_code=ECHO_SERVER_CODE,
            game_schemas=TEST_GAME_SCHEMAS,
            import_package={"declarative_ui": TEST_DECLARATIVE_UI},
        )
        store.put_user(replace(ann, game_ratings={game.id: 1600, "source-only": 1450}))
        store.put_user(replace(bob, game_ratings={game.id: 1400, "target-only": 1480}))
        merged = platform.merge_users(
            caller_id=ann.id, from_user_id=ann.id, into_user_id=bob.id,
        into_password=bob.password
        )
        assert merged.id == bob.id
        assert store.get_game(game.id) == game  # Platform games do not move on account merges.
        raw_ann = store.get_user(ann.id)
        assert raw_ann is not None
        assert raw_ann.replaced_by_user_id == bob.id
        assert raw_ann.replaced_user_ids == ()
        assert raw_ann.linked_accounts == ()
        assert raw_ann.game_ratings == {}
        raw_bob = store.get_user(bob.id)
        assert raw_bob is not None
        assert raw_bob.replaced_user_ids == (ann.id,)
        assert raw_bob.game_ratings == {game.id: 1600, "source-only": 1450, "target-only": 1480}
    finally:
        store.close()


# Replacement (never-delete) semantics


def test_authenticate_as_replaced_user_returns_the_survivor() -> None:
    api = Api()
    ann = api.new_user("ann")
    bob = api.new_user("bob")
    api.ok("POST", f"/users/{ann}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=ann)
    # Ann's old credentials still work, acting as Bob everywhere.
    me = api.ok("GET", "/auth/me", as_user=ann)
    assert me["user_id"] == bob
    assert api.ok("GET", f"/users/{ann}")["id"] == bob


def test_merge_preserves_server_game_player_identity_and_private_view() -> None:
    from game_platform.tests.test_server_matches import _create_game, _start, _move

    api = Api()
    source, target, opponent = (
        api.new_user(name) for name in ("source", "target", "opponent")
    )
    match = _start(api, source, _create_game(api, source), joiner=opponent)
    before = api.ok("GET", f"/matches/{match}", as_user=source)["state"]
    api.ok(
        "POST", f"/users/{source}/merge", as_user=source, json={"into_user_id": target, "into_password": api.passwords_by_user_id[target]}
    )
    assert api.ok("GET", f"/matches/{match}", as_user=target)["state"] == before
    assert _move(api, match, as_user=target, add=1).status_code == 201
    assert _move(api, match, as_user=opponent, add=1).status_code == 201


def test_merge_waits_for_shared_active_match_without_changing_accounts() -> None:
    from game_platform.tests.test_server_matches import _create_game, _start

    api = Api()
    source, target = api.new_user("source"), api.new_user("target")
    _start(api, source, _create_game(api, source), joiner=target)
    response = api.request(
        "POST", f"/users/{source}/merge", as_user=source, json={"into_user_id": target, "into_password": api.passwords_by_user_id[target]}
    )
    assert response.status_code == 409
    assert api.ok("GET", f"/users/{source}")["id"] == source


def test_replacement_is_flattened_to_one_hop() -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    ann = platform.create_user(display_name="ann")
    bob = platform.create_user(display_name="bob")
    cat = platform.create_user(display_name="cat")
    ann_password = ann.password
    platform.merge_users(caller_id=ann.id, from_user_id=ann.id, into_user_id=bob.id,
        into_password=bob.password)
    platform.merge_users(caller_id=bob.id, from_user_id=bob.id, into_user_id=cat.id,
        into_password=cat.password)
    # No chain: Ann points directly at Cat in one hop, and Cat lists both.
    raw_ann = platform._store.get_user(ann.id)
    raw_bob = platform._store.get_user(bob.id)
    raw_cat = platform._store.get_user(cat.id)
    assert raw_ann is not None and raw_ann.replaced_by_user_id == cat.id
    assert raw_bob is not None and raw_bob.replaced_by_user_id == cat.id
    assert raw_cat is not None and raw_cat.replaced_by_user_id is None
    assert raw_cat.replaced_user_ids == (bob.id, ann.id)
    assert platform.get_user(ann.id).id == cat.id
    assert platform.authenticate(user_id=ann.id, password=ann_password).id == cat.id
    # Merging an already-replaced user merges its survivor instead; the caller
    # must authenticate as that survivor (the replaced party).
    dan = platform.create_user(display_name="dan")
    merged = platform.merge_users(
        caller_id=cat.id, from_user_id=ann.id, into_user_id=dan.id,
        into_password=dan.password
    )
    assert merged.id == dan.id
    assert platform.get_user(ann.id).id == dan.id
    assert platform.get_user(bob.id).id == dan.id
    assert platform.get_user(cat.id).id == dan.id
    raw_dan = platform._store.get_user(dan.id)
    assert raw_dan is not None
    assert raw_dan.replaced_user_ids == (cat.id, bob.id, ann.id)
    # Once everything resolves to the same user, merging is a self-merge (400).
    with pytest.raises(InvalidRequestError):
        platform.merge_users(caller_id=dan.id, from_user_id=ann.id, into_user_id=bob.id,
        into_password=bob.password)


def test_replaced_user_holds_no_data_but_keeps_working_credentials() -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    ann = platform.create_user(display_name="ann")
    bob = platform.create_user(display_name="bob")
    ann_password, ann_name = ann.password, ann.display_name
    platform.merge_users(caller_id=ann.id, from_user_id=ann.id, into_user_id=bob.id,
        into_password=bob.password)
    raw = platform._store.get_user(ann.id)
    assert raw is not None
    assert raw.replaced_by_user_id == bob.id
    assert raw.replaced_user_ids == ()
    assert raw.linked_accounts == ()
    assert raw.password == ann_password
    assert raw.display_name == ann_name
    assert all(
        not hasattr(game, "owner_user_id")
        for game in platform._store.list_all_game_versions()
    )
    assert not any(
        match.owner_user_id == ann.id
        or any(seat.user_id == ann.id for seat in match.seats)
        for match in platform._store.list_all_matches()
    )


def test_guest_merging_with_google_user_always_replaces_the_guest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _google_api(monkeypatch)
    gina = _track(api, api.ok("POST", "/auth/google", json={"id_token": "token"}))
    guest = api.new_user("guest")
    # Explicit merge, Google user named first: the rank rule still replaces the guest.
    merged = api.ok(
        "POST", f"/users/{gina}/merge", json={"into_user_id": guest, "into_password": api.passwords_by_user_id[guest]}, as_user=gina
    )
    assert merged["id"] == gina
    assert api.ok("GET", f"/users/{guest}")["id"] == gina
    assert api.ok("GET", "/auth/me", as_user=guest)["user_id"] == gina


def test_email_user_merging_with_google_user_replaces_the_email_user() -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    google_user = platform.login_with_linked_account(
        kind="google", identifier="sub-1", display_name="Gina"
    )[0]
    email_user = platform.login_with_linked_account(
        kind="email", identifier="em@example.com", display_name="Em"
    )[0]
    # The email user links the Google credential owned by the Google user.
    decision, _ = platform.login_with_linked_account(
        kind="google",
        identifier="sub-1",
        display_name="Gina",
        as_user_id=email_user.id,
    )
    survivor, merged_from = platform.resolve_link(
        caller_id=email_user.id, ticket=decision.merge_ticket, action="merge")
    assert survivor.id == google_user.id
    assert merged_from == email_user.id
    assert platform.get_user(email_user.id).id == google_user.id
    assert ("email", "em@example.com") in [
        (account.kind, account.identifier)
        for account in platform.get_user(google_user.id).linked_accounts
    ]


def test_equal_rank_merge_keeps_the_requested_direction() -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    ann = platform.create_user(display_name="ann")
    bob = platform.create_user(display_name="bob")
    merged = platform.merge_users(
        caller_id=ann.id, from_user_id=ann.id, into_user_id=bob.id,
        into_password=bob.password
    )
    assert merged.id == bob.id
    assert platform.get_user(ann.id).id == bob.id


def test_login_with_an_invalid_kind_is_rejected() -> None:
    platform = GamePlatform(store=InMemoryStore(), clock=Clock())
    with pytest.raises(InvalidRequestError):
        platform.start_verification(kind="oauth", identifier="x")  # type: ignore[arg-type]


def test_review_aliases_have_separate_wallets_and_never_link(monkeypatch):
    import hashlib
    from game_platform import review_accounts

    expected = {"appstore": 1000, "playstore": 1000}
    for number, balance in enumerate([0] * 4 + [10] * 4 + [100] * 4 + [500] * 4 + [1000] * 4, 1):
        expected[f"dot{number}"] = balance
        expected[f"muse{number}"] = balance
        expected[f"codex{number}"] = balance
        expected[f"codex{number + 20}"] = balance
    assert review_accounts.DIGESTS.keys() == expected.keys()
    assert review_accounts.NAMES.keys() | set(review_accounts.MUSE_KEYS) == expected.keys()
    assert len(set(review_accounts.DIGESTS.values())) == len(expected)
    aliases = {name: name + "-fixture" + review_accounts.DOMAIN for name in expected}
    monkeypatch.setattr(review_accounts, "DIGESTS", {
        name: hashlib.sha256(address.encode()).hexdigest() for name, address in aliases.items()
    })
    names = {key: f"Shared fixture {i}" for i, key in enumerate(review_accounts.MUSE_KEYS, 1)}
    sender = RecordingSender()
    api = Api(auth_config=AuthConfig(email=EmailAuthConfig(provider="smtp")), email_sender=sender,
              muse_review_names=names)
    platform = api.platform
    same_name_guest = platform.create_user(display_name=names[review_accounts.MUSE_KEYS[0]])
    logins = []
    for key, address in aliases.items():
        route = "/auth/review/muse" if key.startswith("muse") else "/auth/email/start"
        seeded = platform.review_player(key)
        response = api.ok("POST", route, json={"email": " " + address.upper() + " "})
        assert response["is_verified"] and response["user_id"] == seeded.id
        assert response["password"] == seeded.password
        assert address not in str(response)
        assert seeded.is_tester
        assert seeded.token_balance == seeded.free_tokens_granted == expected[key]
        assert platform.claim_daily_login(caller_id=seeded.id).token_balance == expected[key]
        assert not platform.daily_panel(caller_id=seeded.id)["daily_grant"]["can_claim"]
        logins.append(seeded)
        remaining = max(0, expected[key] - 1)
        platform._store.put_user(replace(seeded, token_balance=remaining))
        again = api.ok("POST", route, json={"email": address})
        assert again["user_id"] == seeded.id
        assert platform.claim_daily_login(caller_id=seeded.id).token_balance == remaining
        guest_name = names[key] if key in names else review_accounts.NAMES[key]
        guest = api.ok("POST", "/users", json={"display_name": guest_name})
        if key in names:
            assert guest["id"] == seeded.id and guest["password"] == seeded.password
            assert guest["linked_accounts"][0]["identifier"] == key
            assert guest["token_balance"] == remaining
        else:
            assert guest["id"] != seeded.id and guest["linked_accounts"] == []
    assert len({user.id for user in logins}) == len(expected)
    assert not same_name_guest.is_tester
    result = api.ok("GET", "/users", params={"ids": ",".join([same_name_guest.id, *(u.id for u in logins)])})
    assert [user["id"] for user in result] == [same_name_guest.id]
    seeded = logins[0]
    assert api.request("GET", f"/users/{seeded.id}").status_code == 404
    response = api.client.get(f"/users/{seeded.id}", headers={
        "X-User-Id": seeded.id, "X-User-Password": seeded.password,
    })
    assert response.status_code == 200
    assert same_name_guest.id not in {user.id for user in logins}
    movements = platform._store.list_token_movements(limit=100)
    assert sorted((m.user_id, m.amount) for m in movements) == sorted(
        (user.id, user.token_balance) for user in logins if user.token_balance
    )
    player = platform.create_user(display_name="Personal player")
    alias = aliases["playstore"]
    page = api.request("GET", "/auth/review/muse")
    assert page.status_code == 200
    assert "no-store" in page.headers["cache-control"].split(", ")
    assert page.headers["referrer-policy"] == "no-referrer"
    for invalid in (alias, "muse1" + review_accounts.DOMAIN, "person@example.org"):
        rejected = api.request("POST", "/auth/review/muse", json={"email": invalid})
        assert rejected.status_code == 401 and invalid not in rejected.text
    assert api.request("POST", "/auth/email/start", json={"email": alias},
                       as_user=player.id, password=player.password).status_code == 400
    assert api.request("POST", "/auth/email/start", json={"email": "other" + review_accounts.DOMAIN}).status_code == 400
    assert api.request("POST", "/auth/email/magic/start", json={"email": alias}).status_code == 400
    assert sender.sent == []
    shared = logins[0]
    with pytest.raises(InvalidRequestError):
        platform.login_with_linked_account(kind="email", identifier="person@example.org",
                                           display_name="Person", as_user_id=shared.id)
    with pytest.raises(ConflictError):
        platform.merge_users(caller_id=player.id, from_user_id=player.id,
                             into_user_id=shared.id, into_password=shared.password)
    with pytest.raises(ConflictError):
        platform.request_account_deletion(caller_id=shared.id, confirmed=True)
    normal = api.ok("POST", "/auth/email/start", json={"email": "person@example.org"})
    assert normal["verification_id"] and "password" not in normal and len(sender.sent) == 1
