"""Regression tests for the daily API security review, with explicit credentials."""

from game_platform.tests.helpers import TEST_MASTER, local_client
from dataclasses import replace
import hashlib

import pytest
from fastapi.testclient import TestClient

from game_platform.api import create_app
from game_platform.tests.helpers import Api

MASTER = "daily-audit-master-password"
SECRET = "daily-audit-game-secret-0123456789"


def game_fixture():
    api = Api()
    owner = api.new_user("owner")
    other = api.new_user("other")
    game_id = api.new_game(owner=owner)
    stored = api.platform._store.get_game(game_id)
    package = {**stored.import_package, "game_addition_request_secret_hash": hashlib.sha256(SECRET.encode()).hexdigest()}
    api.platform._store.put_game_version(replace(stored, import_package=package))
    return api, owner, other, game_id


def credentials(api, user):
    return {"X-User-Id": user, "X-User-Password": api.passwords_by_user_id[user]}


@pytest.mark.parametrize("method,suffix,body", [("PATCH", "", {"name": "Changed"}), ("DELETE", "", None), ("POST", "/unpublish", None)])
def test_account_ownership_does_not_authorize_global_game_changes(method, suffix, body):
    api, owner, other, game_id = game_fixture()
    path = f"/games/{game_id}{suffix}"
    for user in (owner, other):
        result = api.client.request(method, path, headers=credentials(api, user), json=body)
        assert result.status_code == 401
    wrong = {**body, "game_addition_request_id_and_secret": SECRET} if method == "PATCH" else body
    result = api.client.request(method, path, headers={"X-Game-Secret": SECRET}, json=wrong)
    assert result.status_code == 401
    assert api.platform._store.get_game(game_id).published
    assert not api.platform._store.get_game(game_id).deleted
    assert api.platform._store.get_game(game_id).name == "Amber"


@pytest.mark.parametrize("method,suffix,body,expected", [("PATCH", "", {"name": "Changed"}, 200), ("DELETE", "", None, 204), ("POST", "/unpublish", None, 200)])
def test_game_changes_require_direct_loopback(method, suffix, body, expected):
    api, _, _, game_id = game_fixture()
    response = api.local.request(method, f"/games/{game_id}{suffix}", json=body)
    assert response.status_code == expected, response.text
    assert response.headers["cache-control"] == "private, no-store"


def test_local_worker_can_edit_but_legacy_game_password_cannot():
    api, _, _, game_id = game_fixture()
    path = f"/games/{game_id}"
    response = api.builder.patch(path, json={"name": "Changed locally"})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert api.client.patch(path, auth=("builder", SECRET), json={"name": "Rejected"}).status_code == 401


@pytest.mark.parametrize("path,method", [("/admin/stats", "GET"), ("/game-proposals", "GET"), ("/game-proposals/anything", "DELETE")])
def test_remote_requests_cannot_use_protected_operations(path, method):
    client = TestClient(create_app())
    for auth in (None, ("admin", ""), ("admin", "anything")):
        assert client.request(method, path, auth=auth).status_code == 401


def test_disabled_admin_page_never_accepts_basic_or_redirects_to_signin():
    client = TestClient(create_app())
    for auth in (None, ("admin", ""), ("admin", MASTER)):
        response = client.get("/console", auth=auth, follow_redirects=False)
        assert response.status_code == 404
        assert "location" not in response.headers
        assert "www-authenticate" not in response.headers


def test_batch_cannot_access_private_admin_collections():
    api = Api()
    user = api.new_user("player")
    import json
    response = api.client.get("/batch", params={"requests": json.dumps(["/admin/stats", "/v2/admin/users"])}, headers=credentials(api, user))
    assert [row["status"] for row in response.json()] == [401, 404]


def test_credentials_private_profiles_and_admin_errors_are_never_http_cached():
    api = Api()
    created = api.client.post("/users", json={"display_name": "new user"})
    assert created.headers["cache-control"] == "private, no-store"
    user = created.json()
    private = api.client.get("/auth/me", headers={"X-User-Id": user["id"], "X-User-Password": user["password"]})
    assert private.headers["cache-control"] == "private, no-store"
    assert private.json()["password"] == user["password"]
    for path in ("/matches/unknown", "/v2/matches/unknown/history", "/game-test/status", "/admin/stats", "/v2/admin/users"):
        assert api.client.get(path).headers["cache-control"] == "private, no-store"


def test_user_api_rejects_client_wallet_balances_and_cross_user_changes():
    api = Api()
    owner, other = api.new_user("owner"), api.new_user("other")
    assert api.client.post("/users", json={"display_name": "attacker", "token_balance": 1000000}).status_code == 422
    for field in ("token_balance", "verified_login_bonus_granted", "password", "replaced_by_user_id"):
        response = api.client.patch(f"/users/{owner}", headers=credentials(api, owner), json={field: 1000000})
        assert response.status_code == 422
    assert api.client.patch(f"/users/{other}", headers=credentials(api, owner), json={"display_name": "stolen"}).status_code == 403
    assert api.platform.get_user(owner).token_balance == 0
    assert api.platform.get_user(other).display_name == "other"


def test_game_test_submission_cannot_bypass_expensive_validation_limit():
    api = Api()
    slots = api.client.app.state.import_slots
    assert slots.acquire(blocking=False)
    assert slots.acquire(blocking=False)
    try:
        response = api.local.post("/game-test/submissions", json={"game_name": "Bounded", "body": {}})
        assert response.status_code == 429
        assert response.headers["retry-after"] == "15"
    finally:
        slots.release()
        slots.release()


@pytest.mark.parametrize("query_backend", [False, True])
def test_new_game_import_cannot_overwrite_another_games_translations(query_backend):
    from game_platform.tests.test_agent_import import payload
    from game_platform.translation import text_hash
    from unittest.mock import patch

    from game_platform.tests.fake_firestore import FakeClient, query_store
    store = query_store("translation-auth", FakeClient()) if query_backend else None
    api = Api(store=store)
    owner = api.new_user("victim owner")
    author = api.new_user("other author")
    body = payload()
    victim = api.create_game({"name": body["name"], "description": body["description"],
        "allowed_player_counts": [2], "code": body["client_code"]}, owner)["id"]
    api.platform.set_translation(locale="es", source=body["name"], text="Protected game name")
    api.platform.set_translation(locale="es", source="Add one", text="Protected action")
    api.platform._bundle_games_ttl_seconds = 0
    if query_backend:
        from game_platform import game_traces
        from game_platform.agent_import import GameImport
        from game_platform.tests.test_game_traces import complete_run
        parsed = GameImport.model_validate(body)
        submission = game_traces.record_submission(store,
            game_name=body["name"], body_dict=parsed.model_dump())
        complete_run(store, parsed, submission["id"])
    with patch.object(api.platform, "set_translations", side_effect=AssertionError("imports must not change global translations")):
        imported = api.ok("POST", "/games", as_user=author, json=body)
    authored = body["translations"]
    authored["es"]["client_strings"]["add"] = "Only this game's updated action"
    updated = api.local.patch(f"/games/{imported['id']}", json={
        "translations": authored,
    })
    assert updated.status_code == 200, updated.text
    # Imports must preserve reviewed translations shared by other games.
    assert api.platform._store.get_translations("es", [text_hash(body["name"])])[text_hash(body["name"])].text == "Protected game name"
    names = api.ok("GET", "/i18n/games/es")["games"]
    assert names[victim]["name"] == "Protected game name"
    assert names[imported["id"]]["name"] == body["translations"]["es"]["display_name"]
    bundle = api.ok("GET", "/i18n/bundle/es")["games"]
    assert bundle[victim]["strings"]["add"] == "Protected action"
    assert bundle[imported["id"]]["strings"]["add"] == authored["es"]["client_strings"]["add"]
    assert updated.json()["version"] == imported["version"]
    assert api.ok("GET", f"/games/{imported['id']}/versions/{imported['version']}/strings", params={"lang": "es"})["strings"]["add"] == authored["es"]["client_strings"]["add"]


@pytest.mark.parametrize("headers", [
    {"Origin": "http://127.0.0.1:8003"}, {"Origin": "null"},
    {"Sec-Fetch-Mode": "cors"}, {"Referer": "https://buildplay.fun"},
    {"Forwarded": "for=127.0.0.1"}, {"X-Forwarded-For": "127.0.0.1"},
    {"X-Real-IP": "127.0.0.1"}, {"Host": "untrusted.example"}, {"Accept": "text/html"},
])
def test_browser_or_proxy_cannot_inherit_local_privileges(headers):
    api, _, _, game_id = game_fixture()
    assert api.local.post(f"/games/{game_id}/unpublish", headers=headers).status_code == 401
    assert api.local.get("/admin/stats", headers=headers).status_code == 401


def test_only_the_private_listener_and_loopback_peer_can_author_games():
    app = create_app(automation_port=8003, master_password=TEST_MASTER)
    for port, peer in [(8001, "127.0.0.1"), (8002, "127.0.0.1"), (8003, "203.0.113.1")]:
        client = TestClient(app, base_url=f"http://127.0.0.1:{port}", client=(peer, 55001))
        headers = {"Host": "127.0.0.1:8003", "Authorization": f"Bearer {TEST_MASTER}"}
        assert client.post("/games", headers=headers, json={}).status_code == 401
        assert client.get("/admin/stats", headers=headers).status_code == 401
    assert local_client(app).get("/admin/stats").status_code == 200


@pytest.mark.parametrize("method,path", [
    ("DELETE", "/games/fixture"), ("POST", "/games/fixture/unpublish"),
    ("GET", "/admin/maintenance"), ("POST", "/admin/maintenance/account-deletions"),
    ("POST", "/admin/maintenance/match-codes"), ("DELETE", "/admin/users/fixture"),
    ("DELETE", "/admin/games/fixture"), ("GET", "/admin/bug-reports"),
    ("GET", "/admin/stats"),
    ("GET", "/game-proposals"), ("DELETE", "/game-proposals/fixture"),
])
def test_local_builder_cannot_administer_the_platform(method, path):
    api = Api()
    for headers in ({}, {"X-Automation-Name": "maintenance"}, {"Authorization": "Bearer wrong"},
                    {"X-Game-Secret": TEST_MASTER}):
        assert api.builder.request(method, path, headers=headers).status_code == 401
    assert api.client.request(method, path, headers={"Authorization": f"Bearer {TEST_MASTER}"}).status_code == 401


def test_admin_automation_fails_closed_without_configuration():
    client = local_client(create_app())
    assert client.get("/admin/stats").status_code == 401
    assert client.get("/admin/maintenance").status_code == 401


def test_profile_details_require_matching_credentials_even_in_lists_and_batches():
    import json

    api = Api()
    owner = api.new_user("Owner", tokens=27)
    visitor = api.new_user("Visitor")
    api.ok("PATCH", f"/users/{owner}", as_user=owner, json={"locale": "de", "theme": "gamenight"})
    paths = [f"/users/{owner}", f"/users?ids={owner},{visitor}", "/auth/me"]
    for headers in ({}, {"X-User-Id": owner}, credentials(api, visitor),
                    {**credentials(api, visitor), "X-User-Id": owner}, credentials(api, owner)):
        own = headers == credentials(api, owner)
        batch = api.client.get("/batch", params={"requests": json.dumps(paths)}, headers=headers)
        assert batch.headers["cache-control"] == "private, no-store"
        single, many, session = batch.json()
        assert single["status"] == many["status"] == 200
        profile = api.client.get(paths[0], headers=headers).json()
        assert profile == single["body"] == many["body"][0]
        assert profile["display_name"] == "Owner"
        assert "password" not in profile and "linked_accounts" not in profile
        assert profile["locale"] == ("de" if own else "")
        assert profile["theme"] == ("gamenight" if own else "")
        assert profile["token_balance"] == (27 if own else None)
        assert bool(profile["user_code"]) is own
        assert bool(profile["created_at"]) is own
        assert bool(profile["updated_at"]) is own
        if headers in (credentials(api, owner), credentials(api, visitor)):
            assert session["status"] == 200
            assert session["body"]["user_id"] == headers["X-User-Id"]
            assert session["body"]["password"] == headers["X-User-Password"]
        else:
            assert session["status"] == 401
