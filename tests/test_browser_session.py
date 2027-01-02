"""The optional browser backup must never override an explicit logout."""
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from game_platform.tests.helpers import Api

ORIGIN = "https://example.test"
HEADERS = {"origin": ORIGIN, "x-buildplay-session": "1"}
BINDING = "a" * 32
BASE = "/auth/browser-session/"


def create_browser(behind_proxy=False):
    api = Api()
    user = api.new_user("Returning player")
    app = api.client.app
    headers = HEADERS
    if behind_proxy:
        upstream = ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1")

        async def app(scope, receive, send):
            # Model TLS termination with the original Host and a loopback
            # HTTP connection carrying the edge's forwarded scheme.
            scope = {**scope, "scheme": "http", "client": ("127.0.0.1", 12345)}
            await upstream(scope, receive, send)

        headers = {**HEADERS, "x-forwarded-proto": "https", "sec-fetch-site": "same-origin"}
    client = TestClient(app, base_url=ORIGIN, headers=headers)
    client.cookies.set("__Host-bp-browser", BINDING)
    auth = {"X-User-Id": user, "X-User-Password": api.passwords_by_user_id[user]}
    return api, user, client, auth


@pytest.mark.parametrize("behind_proxy", [False, True])
def test_same_origin_recovery_and_logout(behind_proxy):
    api, user, client, auth = create_browser(behind_proxy)
    assert client.post(BASE + "restore").json() is None
    unauthenticated = client.post(BASE + "save")
    assert unauthenticated.status_code == 401
    assert "x-buildplay-recovery-rejected" not in unauthenticated.headers
    saved = client.post(BASE + "save", headers=auth)
    assert saved.status_code == 200
    cookie = saved.headers["set-cookie"]
    assert all(part in cookie for part in ("__Host-bp-recovery=", "Secure", "HttpOnly", "SameSite=strict", "Path=/"))
    assert auth["X-User-Password"] not in cookie
    assert "set-cookie" not in client.post(BASE + "save", headers=auth).headers
    replay = client.cookies.get("__Host-bp-recovery")
    assert replay.split(".")[1] not in str(api.platform._store.get_user(user).browser_sessions)
    for headers in ({"origin": "https://other.test"}, {"sec-fetch-site": "cross-site"}, {"x-buildplay-session": ""}):
        refused = client.post(BASE + "restore", headers=headers)
        assert refused.status_code == 403
        assert refused.headers["x-buildplay-recovery-rejected"] == "browser-context"
    if behind_proxy:
        refused = client.post(BASE + "save", headers={**auth, "x-forwarded-proto": "http"})
        assert refused.status_code == 403
        assert refused.headers["x-buildplay-recovery-rejected"] == "browser-context"
    result = client.post(BASE + "restore")
    assert "no-store" in result.headers["cache-control"]
    assert result.json()["id"] == user
    assert result.json()["password"] == auth["X-User-Password"]
    assert "browser_sessions" not in result.json()
    client.cookies.delete("__Host-bp-browser")
    assert client.post(BASE + "restore").json() is None
    assert client.post(BASE + "forget", headers={"x-buildplay-browser": BINDING}).is_success
    client.cookies.set("__Host-bp-browser", BINDING)
    client.cookies.set("__Host-bp-recovery", replay)
    assert client.post(BASE + "restore").json() is None


def test_recovery_expires_and_is_invalid_after_password_rotation():
    api, user, client, auth = create_browser()
    assert client.post(BASE + "save", headers=auth).is_success
    api.platform._clock._now += timedelta(days=91)
    assert client.post(BASE + "restore").json() is None
    assert client.post(BASE + "save", headers=auth).is_success
    assert client.post(BASE + "restore").json()["id"] == user
    with api.platform._lock:
        account = api.platform._store.get_user(user)
        api.platform._store.put_user(replace(account, password="rotated"))
    assert client.post(BASE + "restore").json() is None


def test_clubs_cannot_replace_regular_recovery():
    api, regular, client, auth = create_browser()
    assert client.post(BASE + "save", headers=auth).status_code == 200
    club = api.ok("POST", "/api/clubs/auth/guest", json={"display_name": "Clubs guest"})
    response = client.post(BASE + "save", headers={"X-User-Id": club["id"], "X-User-Password": club["password"]})
    assert response.status_code == 401
    assert client.post(BASE + "restore").json()["id"] == regular
