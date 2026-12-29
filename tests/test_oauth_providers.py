"""Tests for the generic OAuth provider framework and email magic links."""

import base64
import json
import re
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

import game_platform.api as api_module
import game_platform.oauth_providers as oauth_providers
from game_platform.config import (
    AuthConfig,
    EmailAuthConfig,
    OAuthProviderConfig,
)
from game_platform.magic_links import (
    MagicLinkError,
    MagicLinkRateLimitError,
    MagicLinkStore,
)
from game_platform.oauth import ProviderError
from game_platform.oauth_providers import (
    PROVIDERS,
    OAuthStateStore,
    apple_client_secret,
    build_authorize_url,
    exchange_code,
    generate_pkce,
)
from game_platform.tests.helpers import Api


class RecordingSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_login_code(self, destination: str, code: str) -> None:
        self.sent.append((destination, code))


def _oauth_api(**providers: OAuthProviderConfig) -> Api:
    return Api(
        auth_config=AuthConfig(
            oauth={name: cfg for name, cfg in providers.items()},
            email=EmailAuthConfig(provider="smtp"),
        )
    )


GITHUB = OAuthProviderConfig(client_id="gh-id", client_secret="gh-secret")


# Registry and /auth/config gating


def test_registry_covers_all_providers() -> None:
    assert set(PROVIDERS) == {
        "instagram", "apple", "microsoft", "github",
        "x", "discord", "tiktok", "linkedin", "wechat",
    }
    assert PROVIDERS["x"].pkce_required is True
    for provider in PROVIDERS.values():
        assert provider.authorize_url.startswith("https://")
        assert provider.token_url.startswith("https://")
        assert provider.scopes


def test_auth_config_lists_only_configured_providers() -> None:
    api = _oauth_api(github=GITHUB, discord=OAuthProviderConfig())
    config = api.ok("GET", "/auth/config")
    assert config["oauth_providers"] == ["github"]


def test_auth_config_lists_no_providers_by_default() -> None:
    assert Api().ok("GET", "/auth/config")["oauth_providers"] == []


def test_start_for_unconfigured_provider_is_an_error_not_a_redirect() -> None:
    api = _oauth_api()
    response = api.client.get("/auth/oauth/github/start", follow_redirects=False)
    assert response.status_code == 501


def test_retired_facebook_config_cannot_enable_login() -> None:
    api = _oauth_api(facebook=OAuthProviderConfig(client_id="retired-app", client_secret="fixture"))
    assert api.ok("GET", "/auth/config")["oauth_providers"] == []
    response = api.client.get("/auth/oauth/facebook/start", follow_redirects=False)
    assert response.status_code == 404


def test_start_for_unknown_provider_is_404() -> None:
    api = _oauth_api(github=GITHUB)
    response = api.client.get("/auth/oauth/myspace/start", follow_redirects=False)
    assert response.status_code == 404


# Start route, state nonce, PKCE


def test_start_redirects_with_state_and_pkce_for_x() -> None:
    api = _oauth_api(x=OAuthProviderConfig(client_id="x-id", client_secret="x-secret"))
    response = api.client.get("/auth/oauth/x/start", follow_redirects=False)
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("https://twitter.com/i/oauth2/authorize?")
    query = parse_qs(urlparse(location).query)
    assert query["state"]
    assert query["code_challenge"]
    assert query["code_challenge_method"] == ["S256"]


def test_start_redirect_for_github_has_no_pkce() -> None:
    api = _oauth_api(github=GITHUB)
    response = api.client.get("/auth/oauth/github/start", follow_redirects=False)
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["client_id"] == ["gh-id"]
    assert "code_challenge" not in query


def test_state_store_is_single_use_and_provider_bound() -> None:
    store = OAuthStateStore(clock=lambda: 100.0)
    token = store.issue("github", "https://example.test/cb", None)
    with pytest.raises(ProviderError):
        store.consume(token, "discord")
    # The failed consume above already removed the token (fail closed).
    with pytest.raises(ProviderError):
        store.consume(token, "github")
    token2 = store.issue("github", "https://example.test/cb", "verifier")
    state = store.consume(token2, "github")
    assert state.code_verifier == "verifier"
    with pytest.raises(ProviderError):
        store.consume(token2, "github")


def test_state_store_rejects_expired_tokens() -> None:
    now = [0.0]
    store = OAuthStateStore(clock=lambda: now[0])
    token = store.issue("github", "https://example.test/cb", None)
    now[0] += OAuthStateStore.TTL_SECONDS + 1
    with pytest.raises(ProviderError):
        store.consume(token, "github")


def test_generate_pkce_challenge_matches_verifier() -> None:
    import hashlib

    verifier, challenge = generate_pkce()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected


def test_callback_rejects_a_bogus_state() -> None:
    api = _oauth_api(github=GITHUB)
    response = api.client.get(
        "/auth/oauth/github/callback",
        params={"code": "abc", "state": "bogus"},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 400


# WeChat authorize builder


def test_wechat_authorize_url_uses_qrconnect() -> None:
    url = build_authorize_url(
        PROVIDERS["wechat"],
        client_id="wx-app",
        redirect_uri="https://buildplay.fun/auth/oauth/wechat/callback",
        state="s1",
    )
    assert url.startswith("https://open.weixin.qq.com/connect/qrconnect?")
    assert url.endswith("#wechat_redirect")
    query = parse_qs(urlparse(url.split("#")[0]).query)
    assert query["appid"] == ["wx-app"]
    assert query["scope"] == ["snsapi_login"]


# Apple client secret


def _throwaway_apple_key() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def test_apple_client_secret_is_an_es256_jwt() -> None:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    pem = _throwaway_apple_key()
    token = apple_client_secret(
        client_id="fun.buildplay.service",
        team_id="TEAM123",
        key_id="KEY123",
        private_key_pem=pem,
        now=1_700_000_000,
    )
    header_b64, claims_b64, signature_b64 = token.split(".")

    def decode(part: str) -> dict:
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))

    assert decode(header_b64) == {"alg": "ES256", "kid": "KEY123", "typ": "JWT"}
    claims = decode(claims_b64)
    assert claims["iss"] == "TEAM123"
    assert claims["sub"] == "fun.buildplay.service"
    assert claims["aud"] == "https://appleid.apple.com"
    assert claims["exp"] - claims["iat"] == 600
    # The signature verifies against the throwaway public key.
    public_key = serialization.load_pem_private_key(pem.encode(), None).public_key()
    raw = base64.urlsafe_b64decode(signature_b64 + "=" * (-len(signature_b64) % 4))
    r, s = int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
    public_key.verify(
        encode_dss_signature(r, s),
        f"{header_b64}.{claims_b64}".encode(),
        ec.ECDSA(hashes.SHA256()),
    )


def test_apple_client_secret_rejects_a_bad_key() -> None:
    with pytest.raises(ProviderError):
        apple_client_secret(
            client_id="x", team_id="t", key_id="k", private_key_pem="not a key"
        )


# Code exchange with mocked HTTP, and linked account creation


class _FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        return self._payload


def test_exchange_code_github_uses_numeric_id(monkeypatch: pytest.MonkeyPatch) -> None:
    posts: list = []
    gets: list = []

    def fake_post(url, data=None, **kwargs):
        posts.append((url, data))
        return _FakeResponse({"access_token": "tok"})

    def fake_get(url, **kwargs):
        gets.append(url)
        if url.endswith("/user/emails"):
            return _FakeResponse([{"email": "gina@example.com", "primary": True, "verified": True}])
        return _FakeResponse({"id": 4242, "login": "gina", "name": "", "avatar_url": "https://pic/g",
                              "email": None, "location": "Example City"})

    monkeypatch.setattr(oauth_providers.httpx, "post", fake_post)
    monkeypatch.setattr(oauth_providers.httpx, "get", fake_get)
    profile = exchange_code(
        PROVIDERS["github"],
        client_id="gh-id",
        client_secret="gh-secret",
        code="code-1",
        redirect_uri="https://example.test/cb",
    )
    assert profile.identifier == "4242"
    assert profile.display_name == "gina"
    assert profile.email == "gina@example.com"
    assert profile.fields["login"] == "gina"
    assert "location" not in profile.fields
    assert profile.fields["emails"] == [{"email": "gina@example.com", "primary": True, "verified": True}]
    assert posts[0][1]["client_secret"] == "gh-secret"


def test_exchange_code_wechat_prefers_unionid(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url, **kwargs):
        if "oauth2/access_token" in url:
            return _FakeResponse({"access_token": "tok", "openid": "oid-1", "unionid": "uni-1"})
        return _FakeResponse({"openid": "oid-1", "unionid": "uni-1", "nickname": "Wei", "headimgurl": "https://pic/w"})

    monkeypatch.setattr(oauth_providers.httpx, "get", fake_get)
    profile = exchange_code(
        PROVIDERS["wechat"],
        client_id="wx-app",
        client_secret="wx-secret",
        code="code-1",
        redirect_uri="https://example.test/cb",
    )
    assert profile.identifier == "uni-1"
    assert profile.display_name == "Wei"


def test_callback_creates_a_linked_account(monkeypatch: pytest.MonkeyPatch) -> None:
    api = _oauth_api(github=GITHUB)
    start = api.client.get("/auth/oauth/github/start", follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    monkeypatch.setattr(
        oauth_providers,
        "exchange_code",
        lambda provider, **kwargs: oauth_providers.ProviderProfile(
            identifier="777", display_name="Gina", email="gina@example.com", picture_url=""
        ),
    )
    response = api.client.get(
        "/auth/oauth/github/callback",
        params={"code": "code-1", "state": state},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Gina"
    assert [(a["kind"], a["identifier"]) for a in body["linked_accounts"]] == [("github", "777")]
    # The state nonce is single use: replaying the callback fails.
    replay = api.client.get(
        "/auth/oauth/github/callback",
        params={"code": "code-1", "state": state},
        headers={"Accept": "application/json"},
    )
    assert replay.status_code == 400


@pytest.mark.parametrize("provider,full_name,handle", [
    ("github", "name", "login"), ("discord", "global_name", "username"),
])
def test_provider_profile_saved_privately_and_custom_name_survives(monkeypatch, provider, full_name, handle):
    api = _oauth_api(**{provider: GITHUB})
    payload = {"id": "777", full_name: "  Taylor Smith ", handle: "tsmith", "email": "t@example.test",
               "verified": True, "avatar": "abc", "avatar_url": "https://example.test/pic",
               "access_token": "never-save", "two_factor_authentication": True}
    monkeypatch.setattr(oauth_providers, "_http_post_form", lambda *a, **kw: {"access_token": "private-token"})
    monkeypatch.setattr(oauth_providers, "_http_get_json", lambda *a, **kw: payload)

    def login():
        start = api.client.get(f"/auth/oauth/{provider}/start", follow_redirects=False)
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        return api.client.get(f"/auth/oauth/{provider}/callback", params={"code": "code", "state": state},
                              headers={"Accept": "application/json"}).json()

    first = login()
    uid = first["user_id"]
    assert first["display_name"] == "Taylor Smith"
    link = api.platform.get_user(uid).linked_accounts[0]
    assert link.identifier == "777"
    assert link.provider_profile[handle] == "tsmith"
    assert link.provider_profile["email"] == "t@example.test"
    assert link.provider_profile["picture_url"].startswith("https://")
    assert "provider_profile" not in first["linked_accounts"][0]
    assert not {"access_token", "two_factor_authentication"} & link.provider_profile.keys()
    api.platform.update_user(caller_id=uid, user_id=uid, display_name="Chosen")
    payload[full_name] = " "
    assert login()["display_name"] == "Chosen"
    assert api.platform.get_user(uid).linked_accounts[0].provider_profile["display_name"] == "tsmith"
    payload["id"] = "778"
    assert login()["display_name"] == "tsmith"


@pytest.mark.parametrize("provider", ["github", "discord"])
@pytest.mark.parametrize("already_registered", [False, True])
def test_oauth_link_preserves_verified_account(monkeypatch, already_registered, provider):
    api = _oauth_api(**{provider: OAuthProviderConfig(client_id="client", client_secret="secret")})
    owner = api.new_user("Original player")
    for kind in ("google", "email"):
        api.platform.login_with_linked_account(
            kind=kind, identifier="original@example.test", display_name="Original player", as_user_id=owner
        )
    profile = oauth_providers.ProviderProfile(identifier="777", display_name="Provider player")
    monkeypatch.setattr(oauth_providers, "exchange_code", lambda *args, **kwargs: profile)
    if already_registered:
        separate, _ = api.platform.login_with_linked_account(
            kind=provider, identifier="777", display_name="Provider player"
        )

    path = f"/auth/oauth/{provider}/link"
    assert api.request("POST", path).status_code == 401
    start = api.ok("POST", path, as_user=owner)
    state = parse_qs(urlparse(start["url"]).query)["state"][0]
    callback = api.client.get(f"/auth/oauth/{provider}/callback",
                              params={"code": "code", "state": state}, follow_redirects=False)
    assert callback.status_code == 303
    target = urlparse(callback.headers["location"])
    assert (target.netloc, target.path, target.query) == ("", "/portal", "")
    result = parse_qs(target.fragment, strict_parsing=True)
    assert result["link-oauth"] == [provider]
    proof = {"ticket": result["ticket"][0]}
    auth = api.ok("POST", path + "/complete", as_user=owner, json=proof)
    if already_registered:
        assert "password" not in auth
        auth = api.ok("POST", "/auth/link/resolve", as_user=owner,
                      json={"ticket": auth["merge_ticket"], "action": "merge"})
    assert auth["user_id"] == owner
    assert auth["display_name"] == "Original player"
    assert {a["kind"] for a in auth["linked_accounts"]} == {"google", "email", provider}
    assert auth["merged_from_user_id"] == (separate.id if already_registered else None)
    link = next(a for a in api.platform.get_user(owner).linked_accounts if a.kind == provider)
    assert link.provider_profile["display_name"] == "Provider player"
    assert api.request("POST", path + "/complete", as_user=owner, json=proof).status_code == 400


def test_github_link_retries_aborted_commit_with_one_ticket(monkeypatch):
    from google.api_core.exceptions import Aborted
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.fake_firestore import Transaction, query_store

    store = query_store("github_link_contention")
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.client.app.state.platform = platform
    try:
        owner = api.new_user("Original player")
        states = api.client.app.state.oauth_state_store
        state = states.issue("github", "", None, link_user_id=owner)
        ticket = states.verified_link(states.consume(state, "github"),
                                      oauth_providers.ProviderProfile(identifier="777", display_name="Player"))
        commit = Transaction._commit
        user_path = store.ref("users", owner).path
        attempts = 0

        def commit_with_contention(transaction):
            nonlocal attempts
            if user_path in transaction._staged:
                attempts += 1
                if attempts == 1:
                    raise Aborted("concurrent account update")
            return commit(transaction)

        monkeypatch.setattr(Transaction, "_commit", commit_with_contention)
        path = "/auth/oauth/github/link/complete"
        auth = api.ok("POST", path, as_user=owner, json={"ticket": ticket})
        assert auth["user_id"] == owner
        assert [account["kind"] for account in auth["linked_accounts"]] == ["github"]
        assert store.get_user(owner).linked_accounts[0].provider_profile["display_name"] == "Player"
        assert attempts == 2
        assert api.request("POST", path, as_user=owner, json={"ticket": ticket}).status_code == 400
    finally:
        platform.close_workers()
        api.client.close()
        store.close()


@pytest.mark.parametrize(("origin", "destination"), [
    ("https://www.buildplay.fun", "www.buildplay.fun"),
    ("https://elsewhere.example", ""),
])
def test_web_link_returns_only_to_a_buildplay_portal(origin, destination, monkeypatch):
    api = _oauth_api(github=OAuthProviderConfig(client_id="client", client_secret="secret",
                     redirect_uri="https://buildplay.fun/auth/oauth/github/callback"))
    owner = api.new_user("Original")
    start = api.request("POST", "/auth/oauth/github/link", as_user=owner, headers={"Origin": origin})
    state = parse_qs(urlparse(start.json()["url"]).query)["state"][0]
    monkeypatch.setattr(oauth_providers, "exchange_code", lambda *args, **kwargs: oauth_providers.ProviderProfile(identifier="777"))
    callback = api.client.get("/auth/oauth/github/callback", params={"state": state, "code": "code"}, follow_redirects=False)
    target = urlparse(callback.headers["location"])
    assert (target.netloc, target.path) == (destination, "/portal")


def test_native_link_proof_is_bound_to_initiating_account(monkeypatch):
    api = _oauth_api(github=GITHUB)
    owner, other = api.new_user("Original"), api.new_user("Other")
    path = "/auth/oauth/github/link"
    start = api.ok("POST", path + "?native=true", as_user=owner)
    state = parse_qs(urlparse(start["url"]).query)["state"][0]
    monkeypatch.setattr(oauth_providers, "exchange_code", lambda *args, **kwargs: oauth_providers.ProviderProfile(identifier="777"))
    callback = api.client.get("/auth/oauth/github/callback", params={"state": state, "code": "code"}, follow_redirects=False)
    url = urlparse(callback.headers["location"])
    assert (url.scheme, url.netloc) == ("buildplay", "oauth-link")
    query = parse_qs(url.query)
    assert query["state"] == [state]
    assert api.request("POST", path + "/complete", as_user=other, json={"ticket": query["ticket"][0]}).status_code == 400
    assert api.ok("GET", "/auth/me", as_user=owner)["linked_accounts"] == []


def test_callback_html_handoff_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    api = _oauth_api(github=GITHUB)
    start = api.client.get("/auth/oauth/github/start", follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    monkeypatch.setattr(
        oauth_providers,
        "exchange_code",
        lambda provider, **kwargs: oauth_providers.ProviderProfile(identifier="778", display_name="Gina"),
    )
    response = api.client.get(
        "/auth/oauth/github/callback", params={"code": "c", "state": state}
    )
    assert response.status_code == 200
    assert "buildplay-auth" in response.text
    assert "game-platform.auth-response" in response.text
    assert response.headers["referrer-policy"] == "no-referrer"
    policy = response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in policy and "default-src 'none'" in policy
    nonce = policy.split("'nonce-")[1].split("'")[0]
    assert response.text.count(f'nonce="{nonce}"') == 2


# Magic links: store level


def test_magic_link_store_round_trip_and_single_use() -> None:
    store = MagicLinkStore(secret=b"s" * 32, clock=lambda: 1000.0)
    token = store.issue("gina@example.com")
    assert store.consume(token) == "gina@example.com"
    with pytest.raises(MagicLinkError):
        store.consume(token)


def test_magic_link_store_rejects_wrong_and_expired_tokens() -> None:
    now = [1000.0]
    store = MagicLinkStore(secret=b"s" * 32, clock=lambda: now[0])
    token = store.issue("gina@example.com")
    with pytest.raises(MagicLinkError):
        store.consume(token[:-2] + "xx")
    now[0] += 901
    with pytest.raises(MagicLinkError):
        store.consume(token)


def test_magic_link_store_rate_limits_per_identifier() -> None:
    store = MagicLinkStore(secret=b"s" * 32, clock=lambda: 1000.0)
    for _ in range(5):
        store.issue("gina@example.com")
    with pytest.raises(MagicLinkRateLimitError):
        store.issue("gina@example.com")


# Magic links: API level


def _magic_api() -> tuple[Api, RecordingSender]:
    sender = RecordingSender()
    api = Api(
        auth_config=AuthConfig(email=EmailAuthConfig(provider="smtp")),
        email_sender=sender,
    )
    return api, sender


def _token_from_sent(sender: RecordingSender) -> str:
    assert sender.sent
    link = sender.sent[-1][1]
    return parse_qs(urlparse(link).query)["token"][0]


def test_magic_link_issue_and_consume_creates_an_email_account() -> None:
    api, sender = _magic_api()
    started = api.ok("POST", "/auth/email/magic/start", json={"email": "Gina@Example.com"})
    assert started == {"expires_in_seconds": 900}
    assert sender.sent[0][0] == "gina@example.com"
    token = _token_from_sent(sender)
    body = api.ok("POST", "/auth/email/magic/consume", json={"token": token})
    assert body["email"] == "gina@example.com"
    assert [(a["kind"], a["identifier"]) for a in body["linked_accounts"]] == [
        ("email", "gina@example.com")
    ]
    # Single use at the API level too.
    response = api.client.post("/auth/email/magic/consume", json={"token": token})
    assert response.status_code == 400


def test_magic_link_get_consume_returns_the_session() -> None:
    api, sender = _magic_api()
    api.ok("POST", "/auth/email/magic/start", json={"email": "gina@example.com"})
    token = _token_from_sent(sender)
    response = api.client.get(
        "/auth/email/magic/consume",
        params={"token": token},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["email"] == "gina@example.com"


def test_emailed_link_joins_accounts_only_with_the_requesting_session() -> None:
    api, sender = _magic_api()
    owner = api.new_user("Original")
    api.platform.login_with_linked_account(kind="google", identifier="subject", display_name="Original", as_user_id=owner)
    secondary, _ = api.platform.login_with_linked_account(kind="email", identifier="player@example.test", display_name="Second")
    api.ok("POST", "/auth/email/magic/start", as_user=owner, json={"email": "player@example.test"})
    url = urlparse(sender.sent[-1][1])
    assert url.path == "/portal"
    token = parse_qs(url.fragment)["link-email"][0]
    path = "/auth/email/magic/consume?link=true"
    assert api.client.get("/auth/email/magic/consume", params={"token": token}).status_code == 400
    assert api.request("POST", path, as_user=api.new_user("Different account"), json={"token": token}).status_code == 400
    decision = api.ok("POST", path, as_user=owner, json={"token": token})
    result = api.ok("POST", "/auth/link/resolve", as_user=owner,
                    json={"ticket": decision["merge_ticket"], "action": "merge"})
    assert result["user_id"] == owner
    assert result["merged_from_user_id"] == secondary.id
    assert {item["kind"] for item in result["linked_accounts"]} == {"email", "google"}
    assert api.request("POST", path, as_user=owner, json={"token": token}).status_code == 400


def test_plain_sign_in_token_cannot_complete_a_portal_account_link() -> None:
    api, sender = _magic_api()
    api.ok("POST", "/auth/email/magic/start", json={"email": "player@example.test"})
    proof = {"token": _token_from_sent(sender)}
    response = api.request("POST", "/auth/email/magic/consume?link=true", as_user=api.new_user("Original"), json=proof)
    assert response.status_code == 400
    assert api.ok("POST", "/auth/email/magic/consume", json=proof)["email"] == "player@example.test"


def test_magic_link_wrong_token_is_rejected() -> None:
    api, _sender = _magic_api()
    response = api.client.post(
        "/auth/email/magic/consume", json={"token": "aaaa.bbbb"}
    )
    assert response.status_code == 400


def test_magic_link_start_requires_email_configuration() -> None:
    api = Api()
    response = api.client.post(
        "/auth/email/magic/start", json={"email": "gina@example.com"}
    )
    assert response.status_code == 501


def test_magic_link_start_rejects_a_bad_email() -> None:
    api, _sender = _magic_api()
    response = api.client.post("/auth/email/magic/start", json={"email": "nope"})
    assert response.status_code == 400


# Merge ranks for the new kinds


def test_new_provider_kinds_rank_for_merges() -> None:
    from game_platform.service import _account_rank
    from game_platform.models import LinkedAccount, User
    import datetime as dt

    def user_with(kind: str) -> User:
        now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
        return User(
            id="u", display_name="P", password="pw", created_at=now, updated_at=now,
            linked_accounts=(LinkedAccount(kind=kind, identifier="x", linked_at=now),),  # type: ignore[arg-type]
        )

    assert _account_rank(user_with("apple")) == 3
    assert _account_rank(user_with("microsoft")) == 3
    assert _account_rank(user_with("google")) == 3
    assert _account_rank(user_with("github")) == 2
    assert _account_rank(user_with("wechat")) == 2
    assert _account_rank(user_with("phone")) == 2
    assert _account_rank(user_with("email")) == 1


@pytest.mark.parametrize("wrong_verifier", [True, False])
def test_apple_native_return_is_bound_to_the_app_and_single_use(monkeypatch, wrong_verifier):
    import hashlib

    api = _oauth_api(apple=_apple_config())
    path = "/auth/oauth/apple/native"
    verifier = "a" * 64
    start = api.client.post(path, json={"challenge": hashlib.sha256(verifier.encode()).hexdigest()})
    params = parse_qs(urlparse(start.json()["url"]).query)
    assert params["response_mode"] == ["form_post"]
    state = params["state"][0]
    monkeypatch.setattr(oauth_providers, "exchange_code", lambda provider, **kwargs:
                        oauth_providers.ProviderProfile("apple-test"))
    callback = api.client.post("/auth/oauth/apple/callback",
                               data={"code": "fixture", "state": state,
                                     "user": json.dumps({"name": {"firstName": "Taylor"}})},
                               follow_redirects=False)
    assert callback.status_code == 303
    redirect = urlparse(callback.headers["location"])
    assert (redirect.scheme, redirect.netloc) == ("buildplay", "oauth-login")
    query = parse_qs(redirect.query)
    assert set(query) == {"state", "provider", "ticket"} and query["state"] == [state]
    body = {"ticket": query["ticket"][0], "verifier": "b" * 64 if wrong_verifier else verifier}
    result = api.client.post(path + "/exchange", json=body)
    if wrong_verifier:
        assert result.status_code == 400
    else:
        assert result.status_code == 200 and result.json()["display_name"] == "Taylor"
        user = api.platform.get_user(result.json()["user_id"])
        assert user.linked_accounts[0].provider_profile["first_name"] == "Taylor"
    assert api.client.post(path + "/exchange", json=body).status_code == 400


def _apple_config():
    from cryptography.fernet import Fernet
    return OAuthProviderConfig(client_id="example-service", team_id="example-team", key_id="test-key",
                               private_key=_throwaway_apple_key(), grant_encryption_key=Fernet.generate_key().decode())


def test_apple_partial_config_never_offers_login():
    api = _oauth_api(apple=OAuthProviderConfig(client_id="example-service"), github=GITHUB)
    assert api.ok("GET", "/auth/config")["oauth_providers"] == ["github"]
    assert api.client.get("/auth/oauth/apple/start", follow_redirects=False).status_code == 501


@pytest.mark.parametrize("raw", ["invalid", "[]", '{"name": 3}', '{"name":{"firstName":"<script>"}}'])
def test_malformed_apple_name_is_optional(raw):
    profile = oauth_providers.ProviderProfile("subject")
    assert oauth_providers.with_apple_name(profile, raw) == profile


@pytest.mark.parametrize("link", [False, True])
def test_apple_consent_persists_names_and_signed_contact_across_logins(monkeypatch, link):
    cfg = _apple_config()
    api = _oauth_api(apple=cfg)
    email = "relay@icloud.com"
    claims = {"sub": "real-subject", "aud": cfg.client_id, "iss": "https://appleid.apple.com",
              "exp": int(time.time()) + 600, "email": email, "email_verified": "true",
              "is_private_email": "true", "nonce": "do-not-keep"}
    monkeypatch.setattr(oauth_providers, "_apple_claims", lambda *a: claims)
    monkeypatch.setattr(oauth_providers, "_http_post_form", lambda *a, **kw:
                        {"id_token": "fixture", "refresh_token": "refresh-fixture"})
    path = "/auth/oauth/apple"
    if link:
        guest = api.platform.create_user(display_name="Guest name", email="saved@example.test")
        api.passwords_by_user_id[guest.id] = guest.password
        url = api.ok("POST", path + "/link", as_user=guest.id)["url"]
    else:
        url = api.client.get(path + "/start", follow_redirects=False).headers["location"]

    def callback(url, **extra):
        state = parse_qs(urlparse(url).query)["state"][0]
        return api.client.post(path + "/callback", data={"state": state, "code": "code", **extra},
                               headers={"Accept": "application/json"}, follow_redirects=False)

    response = callback(url, user=json.dumps({"name": {"firstName": "  Jo  Ann ", "lastName": "O’Neill"},
                                              "email": "untrusted@example.test", "sub": "bogus"}))
    if link:
        ticket = parse_qs(urlparse(response.headers["location"]).fragment)["ticket"][0]
        first = api.ok("POST", path + "/link/complete", as_user=guest.id, json={"ticket": ticket})
        assert first["user_id"] == guest.id
        assert first["display_name"] == "Guest name"
    else:
        first = response.json()
        assert first["display_name"] == "Jo Ann O’Neill"
    uid = first["user_id"]
    assert first["email"] == ("saved@example.test" if link else email)
    account = api.platform.get_user(uid).linked_accounts[0]
    assert account.identifier == "real-subject"
    assert account.provider_profile == {
        "first_name": "Jo Ann", "last_name": "O’Neill", "display_name": "Jo Ann O’Neill",
        "email": email, "email_verified": "true", "is_private_email": "true",
    }
    assert "provider_profile" not in first["linked_accounts"][0]
    if not link:
        api.platform.update_user(caller_id=uid, user_id=uid, display_name="Chosen")
    for omit_email in (False, True):
        if omit_email:
            for key in ("email", "email_verified", "is_private_email"):
                claims.pop(key)
        again = callback(api.client.get(path + "/start", follow_redirects=False).headers["location"]).json()
        assert again["user_id"] == uid
        assert again["display_name"] == ("Guest name" if link else "Chosen")
        assert again["email"] == first["email"]
        assert api.platform.get_user(uid).linked_accounts[0].provider_profile == account.provider_profile


def test_apple_signed_exchange_encrypts_grant_and_rejects_wrong_signature(monkeypatch):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    cfg = _apple_config()
    api = _oauth_api(apple=cfg)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    monkeypatch.setattr(oauth_providers, "_http_get_json", lambda url: {"keys": [dict(jwk, kid="test")]})
    def callback(signing_key):
        start = api.client.get("/auth/oauth/apple/start", follow_redirects=False)
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        now = int(time.time())
        claims = {"sub": "apple-user", "aud": cfg.client_id, "iat": now, "exp": now + 120,
                  "iss": "https://appleid.apple.com", "email": "unverified@example.test", "email_verified": False}
        identity = jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "test"})
        monkeypatch.setattr(oauth_providers, "_http_post_form", lambda *args, **kwargs:
                            {"id_token": identity, "refresh_token": "refresh-fixture"})
        return api.client.post("/auth/oauth/apple/callback", data={"state": state, "code": "code"},
                               headers={"Accept": "application/json"}, follow_redirects=False)
    assert callback(rsa.generate_private_key(public_exponent=65537, key_size=2048)).status_code == 502
    response = callback(key)
    assert response.status_code == 200
    assert "refresh-fixture" not in response.text and "apple_grant" not in response.text
    assert response.json()["email"] == "" and response.json()["display_name"] == "Player"
    account = api.platform.get_user(response.json()["user_id"]).linked_accounts[0]
    assert account.apple_grant and "refresh-fixture" not in account.apple_grant
    def revoke(url, *, data, timeout):
        assert url == "https://appleid.apple.com/auth/revoke"
        assert data["token"] == "refresh-fixture" and data["token_type_hint"] == "refresh_token"
        return httpx.Response(200)
    monkeypatch.setattr(httpx, "post", revoke)
    oauth_providers.revoke_apple_grant(cfg, account)
