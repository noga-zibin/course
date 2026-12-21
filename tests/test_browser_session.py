"""The optional browser backup must never override an explicit logout."""
from datetime import timedelta
from dataclasses import replace

from fastapi.testclient import TestClient

from game_platform.tests.helpers import Api

ORIGIN = "https://example.test"
HEADERS = {"origin": ORIGIN, "x-buildplay-session": "1"}
BINDING = "a" * 32
BASE = "/auth/browser-session/"


def create_browser():
    api = Api()
    user = api.new_user("Returning player")
    client = TestClient(api.client.app, base_url=ORIGIN, headers=HEADERS)
    client.cookies.set("__Host-bp-browser", BINDING)
    auth = {"X-User-Id": user, "X-User-Password": api.passwords_by_user_id[user]}
    return api, user, client, auth


def test_same_origin_recovery_and_logout():
    api, user, client, auth = create_browser()
    assert client.post(BASE + "restore").json() is None
    assert client.post(BASE + "save").status_code == 401
    saved = client.post(BASE + "save", headers=auth)
    assert saved.status_code == 200
    cookie = saved.headers["set-cookie"]
    assert all(part in cookie for part in ("__Host-bp-recovery=", "Secure", "HttpOnly", "SameSite=strict", "Path=/"))
    assert auth["X-User-Password"] not in cookie
    assert "set-cookie" not in client.post(BASE + "save", headers=auth).headers
    replay = client.cookies.get("__Host-bp-recovery")
    assert replay.split(".")[1] not in str(api.platform._store.get_user(user).browser_sessions)
    for headers in ({"origin": "https://other.test"}, {"sec-fetch-site": "cross-site"}, {"x-buildplay-session": ""}):
        assert client.post(BASE + "restore", headers=headers).status_code == 403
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
