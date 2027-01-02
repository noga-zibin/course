import json
import re
import threading
from pathlib import Path

from game_platform.json_file_store import JsonFileStore
from game_platform.store import InMemoryStore
from game_platform.tests.helpers import Api, error, validation_errors

UNAUTHORIZED = (401, "missing or invalid X-User-Id / X-User-Password headers")


def test_create_and_get_a_guest_user(api: Api) -> None:
    response = api.request("POST", "/users", json={"display_name": "  alice  "})
    assert response.status_code == 201
    user = response.json()
    assert re.fullmatch(r"[a-z]{4}", user["user_code"])
    assert user == {
        "account_type": "regular",
        "id": user["id"],
        "user_code": user["user_code"],
        "display_name": "alice",
        "picture_url": user["picture_url"],
        "locale": "",
        "notifications_enabled": True,
        "message_previews_enabled": True,
        "notification_prompt_seen": False,
        "notification_reminder_after_ms": 0,
        "deletion_requested_at": None,
        "deletion_scheduled_at": None,
        "deletion_started_at": None,
        "replaced_by_user_id": None,
        "replaced_user_ids": [],
        "password": user["password"],
        "linked_accounts": [],
        "token_balance": 0,
        "token_credit_total": 0,
        "last_token_grant_day": None,
        "free_tokens_granted": 0,
        "is_verified": False,
        "frame": "",
        "name_color": "",
        "name_effect": "",
        "background": "",
        "original_picture_url": user["picture_url"],
        "theme": "",
        "created_at": "2026-01-01T00:01:00Z",
        "updated_at": "2026-01-01T00:01:00Z",
    }
    assert user["picture_url"].startswith("/static/avatars/users/")
    assert len(user["password"]) >= 20
    assert "referral_code" not in user
    # The password is only ever returned on creation (linked logins only to the
    # owner, through /auth/*), and the token wallet only to the
    # user themself.
    user_without_password = {
        key: user[key] for key in user if key not in ("password", "linked_accounts")
    }
    assert api.ok("GET", f"/users/{user['id']}") == {
        **user_without_password,
        "user_code": "", "created_at": None, "updated_at": None,
        "original_picture_url": None,
        "token_balance": None, "token_credit_total": None, "last_token_grant_day": None,
        "free_tokens_granted": None, "is_verified": None,
        "message_previews_enabled": None,
        "notifications_enabled": None, "notification_prompt_seen": None, "notification_reminder_after_ms": None,
    }


def test_guest_signup_retries_firestore_abort_and_records_one_signup(monkeypatch):
    from google.api_core.exceptions import Aborted
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.service import GamePlatform
    from game_platform.tests.fake_firestore import Transaction, query_store

    store = query_store("guest_signup_contention")
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.client.app.state.platform = platform
    commit = Transaction._commit
    user_prefix = store.ref("users", "unused").path.rsplit("/", 1)[0] + "/"
    recorded_signups = []
    attempts = 0

    def commit_with_contention(transaction):
        nonlocal attempts
        if any(path.startswith(user_prefix) for path in transaction._staged):
            attempts += 1
            if attempts == 1:
                raise Aborted("another transaction changed signup state")
        return commit(transaction)

    monkeypatch.setattr(GamePlatform, "_note_signup", lambda self, user_id: recorded_signups.append(user_id))
    monkeypatch.setattr(Transaction, "_commit", commit_with_contention)
    try:
        response = api.request("POST", "/users", json={"display_name": "Guest"})
        assert response.status_code == 201
        user_id = response.json()["id"]
        assert attempts == 2
        assert [user.id for user in store.list_users()] == [user_id]
        assert recorded_signups == [user_id]
    finally:
        platform.close_workers()
        api.client.close()
        store.close()


def test_every_user_gets_a_different_password(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    assert api.passwords_by_user_id[alice] != api.passwords_by_user_id[bob]


def test_unknown_user_is_not_found(api: Api) -> None:
    assert error(api.request("GET", "/users/nobody")) == (404, "user not found")


def test_display_name_is_required(api: Api) -> None:
    assert validation_errors(
        api.request("POST", "/users", json={"display_name": " "})
    ) == ["display_name: String should have at least 1 character"]


def test_endpoints_that_need_identity_check_the_user_and_password(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    bob_password = api.passwords_by_user_id[bob]
    body = {"display_name": "Alice"}

    def rename(*, as_user: str | None = None, password: str | None = None) -> int:
        response = api.request(
            "PATCH", f"/users/{alice}", json=body, as_user=as_user, password=password
        )
        return response.status_code

    # The same 401 for every kind of bad credentials, so ids can't be probed.
    assert {
        "no headers": rename(),
        "unknown user": rename(as_user="nobody", password=bob_password),
        "no password": api.client.patch(
            f"/users/{alice}", json=body, headers={"X-User-Id": alice}
        ).status_code,
        "wrong password": rename(as_user=alice, password="guess"),
        "another user's password": rename(as_user=alice, password=bob_password),
        "right password": rename(as_user=alice),
    } == {
        "no headers": 401,
        "unknown user": 401,
        "no password": 401,
        "wrong password": 401,
        "another user's password": 401,
        "right password": 200,
    }
    assert error(api.request("PATCH", f"/users/{alice}", json=body)) == UNAUTHORIZED


def test_users_can_change_their_own_display_name(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    before = api.ok("GET", f"/users/{alice}", as_user=alice)
    after = api.ok(
        "PATCH", f"/users/{alice}", as_user=alice, json={"display_name": "Alice"}
    )
    changed = {
        key: (before[key], after[key]) for key in before if before[key] != after[key]
    }
    assert changed == {
        "display_name": ("alice", "Alice"),
        "updated_at": ("2026-01-01T00:01:00Z", "2026-01-01T00:03:00Z"),
    }
    assert api.ok("GET", f"/users/{alice}", as_user=alice) == after

    def rename(user_id: str, *, as_user: str | None) -> tuple[int, object]:
        response = api.request(
            "PATCH", f"/users/{user_id}", as_user=as_user, json={"display_name": "x"}
        )
        return error(response)

    assert rename(alice, as_user=bob) == (403, "users can only change themselves")
    assert rename(alice, as_user=None) == UNAUTHORIZED
    assert rename("nobody", as_user=alice) == (404, "user not found")
    assert validation_errors(
        api.request("PATCH", f"/users/{alice}", as_user=alice, json={})
    ) == ["Value error, give at least one profile field"]


def test_profile_edit_through_merged_account_id_updates_survivor(api: Api) -> None:
    alias = api.new_user("Original login")
    survivor = api.new_user("Surviving account")
    other = api.new_user("Other account")
    api.ok(
        "POST", f"/users/{alias}/merge", as_user=alias,
        json={"into_user_id": survivor, "into_password": api.passwords_by_user_id[survivor]},
    )

    alias_path = f"/users/{alias}"
    patch = {"display_name": "Updated display name"}
    response = api.ok("PATCH", alias_path, as_user=alias, json=patch)
    assert response["id"] == survivor
    assert response["display_name"] == patch["display_name"]
    assert api.ok("GET", f"/users/{survivor}", as_user=survivor)["display_name"] == patch["display_name"]
    assert api.platform._store.get_user(alias).display_name == "Original login"

    refusal = api.request("PATCH", alias_path, as_user=other, json={"display_name": "Unauthorized name"})
    assert error(refusal) == (403, "users can only change themselves")
    assert api.ok("GET", alias_path, as_user=alias)["display_name"] == patch["display_name"]


def test_passwords_survive_restart_but_stay_out_of_public_profiles(
    api: Api, tmp_path: Path
) -> None:
    path = tmp_path / "data.json"
    store = JsonFileStore(path)
    api = Api(store=store)
    alice = api.new_user("alice")
    password = api.passwords_by_user_id[alice]
    all_data = api.client.app.state.platform.all_data()
    store.close()

    (saved_user,) = json.loads(path.read_text())["data"]["users"]
    assert saved_user["password"] == password
    assert all_data.users[0].password == password
    assert "password" not in api.ok("GET", f"/users/{alice}")

    # After a restart, the saved password still works.
    restarted = JsonFileStore(path)
    restarted_api = Api(store=restarted)
    response = restarted_api.request(
        "PATCH",
        f"/users/{alice}",
        as_user=alice,
        password=password,
        json={"display_name": "Alice"},
    )
    restarted.close()
    assert response.status_code == 200


class _CountingLock:
    """A platform lock that counts how often it is taken. On Firestore taking it opens a
    transaction (round trips, and a lock on each document read)."""

    def __init__(self) -> None:
        self.entered = 0
        self._inner = threading.RLock()

    def __enter__(self):
        self.entered += 1
        return self._inner.__enter__()

    def __exit__(self, *args):
        return self._inner.__exit__(*args)


def test_public_profile_reads_avoid_locks_but_credentials_check_fresh_state() -> None:
    store = InMemoryStore()
    store.operation_lock = _CountingLock()
    api = Api(store=store)
    user = api.ok("POST", "/users", json={"display_name": "alice"})
    headers = {"X-User-Id": user["id"], "X-User-Password": user["password"]}
    taken = store.operation_lock.entered
    for _ in range(3):
        response = api.client.get(f"/users/{user['id']}", headers=headers)
        assert response.status_code == 200
        assert response.json()["token_balance"] == 0  # private owner fields remain available
    assert api.client.get(f"/users/{user['id']}").status_code == 200
    # Only the three credential checks enter the transaction. Anonymous public
    # profiles keep their cached read path; auth observes purge claims freshly.
    assert store.operation_lock.entered == taken + 3


def test_private_sharing_choices_follow_both_logins_after_merge(api: Api):
    alice, bob = api.new_user("alice"), api.new_user("bob")
    path = "/me/consents"

    def choose(user, purpose, allow):
        return api.ok("PATCH", path, as_user=user, json={"purpose": purpose, "allow": allow})

    assert api.request("GET", path).status_code == 401
    assert api.request("PATCH", path, as_user=alice, json={"purpose": "all", "allow": True}).status_code == 422
    assert api.request("PATCH", path, as_user=alice, json={"purpose": "agent", "allow": "false"}).status_code == 422
    build = choose(alice, "build", True)["build"]
    assert api.ok("GET", path, as_user=bob) == {}
    assert "sharing_consents" not in api.ok("GET", f"/users/{alice}", as_user=bob)
    choose(bob, "build", False)
    choose(alice, "automatic", False)
    grant = choose(bob, "automatic", True)["automatic"]
    choose(alice, "report", False)
    agent = choose(bob, "agent", True)["agent"]
    api.ok("POST", f"/users/{bob}/merge", as_user=bob,
           json={"into_user_id": alice, "into_password": api.passwords_by_user_id[alice]})
    expected = {"build": build, "automatic": grant, "agent": agent, "report": "deny"}
    for user in (alice, bob):
        assert api.ok("GET", path, as_user=user) == expected
    assert choose(bob, "automatic", False) == {**expected, "automatic": "deny"}
    assert api.ok("GET", path, as_user=alice)["automatic"] == "deny"
    assert choose(alice, "automatic", True)["automatic"] != grant
