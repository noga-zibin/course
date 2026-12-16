"""Stored match invite attribution."""

from dataclasses import replace

import pytest

import game_platform.api as api_module
from game_platform.config import AuthConfig, EmailAuthConfig, GoogleAuthConfig
from game_platform.service import GamePlatform
from game_platform.oauth import ProviderProfile
from game_platform.tests.helpers import Api


class RecordingSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_login_code(self, destination: str, code: str) -> None:
        self.sent.append((destination, code))


def owner_match(api: Api, owner: str) -> str:
    return api.new_match(owner=owner, game_id=api.new_game(owner=owner))


def invited(api: Api, name: str, *, by: str | None) -> str:
    """A guest recruited by opening a multiplayer match belonging to [by]."""
    match_id = owner_match(api, by) if by in api.passwords_by_user_id else "missing-match"
    user = api.ok(
        "POST", "/users", json={"display_name": name, "invite_match_id": match_id}
    )
    api.passwords_by_user_id[user["id"]] = user["password"]
    return user["id"]


# Recording the inviter


def test_a_guest_who_signs_up_through_an_invite_link_records_the_inviter(
    api: Api,
) -> None:
    ann = api.new_user("ann")
    bob = invited(api, "bob", by=ann)
    assert api.platform._store.get_user(bob).invited_by_user_id == ann
    # Users without an invite link have no inviter.
    assert api.platform._store.get_user(ann).invited_by_user_id is None
    assert bob != ann


def test_an_unknown_inviter_is_ignored_and_never_blocks_signing_up(api: Api) -> None:
    for name, inviter in (("bob", "no-such-user"), ("cy", "")):
        user_id = invited(api, name, by=inviter)
        assert api.platform._store.get_user(user_id).invited_by_user_id is None


def test_an_invite_from_a_merged_away_account_credits_the_survivor(api: Api) -> None:
    ann, ann_old = api.new_user("ann"), api.new_user("ann (old)")
    api.ok("POST", f"/users/{ann_old}/merge", json={"into_user_id": ann, "into_password": api.passwords_by_user_id[ann]}, as_user=ann_old)
    bob = invited(api, "bob", by=ann_old)
    assert api.platform._store.get_user(bob).invited_by_user_id == ann


def test_google_login_records_the_inviter_only_for_a_new_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = Api(auth_config=AuthConfig(google=GoogleAuthConfig(client_id="g-client")))
    monkeypatch.setattr(
        api_module,
        "verify_google_id_token",
        lambda token, client_id: ProviderProfile("sub-" + token, "Gina " + token, "", ""),
    )
    ann = api.new_user("ann")
    cy = api.new_user("cy")
    body = {"id_token": "1", "invite_match_id": owner_match(api, ann)}
    gina = api.ok("POST", "/auth/google", json=body)["user_id"]
    # Logging in again through someone else's link doesn't change the inviter.
    again = api.ok(
        "POST", "/auth/google", json={"id_token": "1", "invite_match_id": owner_match(api, cy)}
    )
    assert again["user_id"] == gina
    assert api.platform._store.get_user(gina).invited_by_user_id == ann


def test_a_code_login_records_the_inviter() -> None:
    sender = RecordingSender()
    api = Api(
        auth_config=AuthConfig(email=EmailAuthConfig(provider="smtp")),
        email_sender=sender,
    )
    ann = api.new_user("ann")
    started = api.ok("POST", "/auth/email/start", json={"email": "eve@example.com"})
    _, code = sender.sent[0]
    verified = api.ok(
        "POST",
        "/auth/email/verify",
        json={
            "verification_id": started["verification_id"],
            "code": code,
            "invite_match_id": owner_match(api, ann),
        },
    )
    assert api.platform._store.get_user(verified["user_id"]).invited_by_user_id == ann


def test_merging_keeps_the_invite_credit(api: Api) -> None:
    ann = api.new_user("ann")
    bob_guest = invited(api, "bob (guest)", by=ann)
    bob = api.new_user("bob")
    cy = invited(api, "cy", by=bob_guest)
    # Bob merges his old guest account into his main one.
    api.ok(
        "POST", f"/users/{bob_guest}/merge", json={"into_user_id": bob, "into_password": api.passwords_by_user_id[bob]}, as_user=bob_guest
    )
    assert api.platform._store.get_user(bob).invited_by_user_id == ann
    referred = api.ok("GET", "/users/me/referrals", as_user=bob)["referred_users"]
    assert [user["id"] for user in referred] == [cy]


def test_a_merge_never_makes_someone_their_own_inviter(api: Api) -> None:
    # Ann's guest account invited Bob, and Bob invited Ann's main account. Merging
    # Ann's guest account into her main one must not make Ann invite herself
    # (through Bob).
    ann_guest = api.new_user("ann (guest)")
    bob = invited(api, "bob", by=ann_guest)
    ann = invited(api, "ann", by=bob)
    api.ok(
        "POST", f"/users/{ann_guest}/merge", json={"into_user_id": ann, "into_password": api.passwords_by_user_id[ann]}, as_user=ann_guest
    )
    assert api.platform._store.get_user(ann).invited_by_user_id is None
    assert api.platform._store.get_user(bob).invited_by_user_id == ann_guest
    assert api.platform._store.get_user(ann_guest).replaced_by_user_id == ann


def test_deleting_a_user_preserves_their_original_historical_inviter_chain(api: Api) -> None:
    ann = api.new_user("ann")
    bob = invited(api, "bob", by=ann)
    cy = invited(api, "cy", by=bob)
    api.ok("DELETE", f"/admin/users/{bob}")
    assert api.platform._store.get_user(cy).invited_by_user_id == bob
    assert api.ok("GET", "/users/me/recruitment", as_user=cy)["inviter_chain"] == [bob, ann]


def test_the_inviter_is_saved_in_the_data_file(tmp_path) -> None:
    from game_platform.json_file_store import JsonFileStore

    path = tmp_path / "data.json"
    store = JsonFileStore(path, min_write_interval_seconds=0)
    platform = GamePlatform(store=store)
    ann = platform.create_user(display_name="ann")
    bob = platform.create_user(display_name="bob")
    store.put_user(replace(bob, invited_by_user_id=ann.id, invited_via_match_id="historic-match"))
    store.close()
    reloaded = JsonFileStore(path)
    assert reloaded.get_user(bob.id).invited_by_user_id == ann.id
    reloaded.close()
