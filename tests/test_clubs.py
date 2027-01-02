"""Shared platform features with the generic server fixture."""
import datetime as dt
from typing import Any, cast

import pytest

from game_platform import clubs
from game_platform.club_play import begin, finish_pair, next_date, pair_round
from game_platform.models import User
from game_platform.store import Store
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api

ROOT = "/api/clubs"
PATH = ROOT + "/game-night"


def post(api, uid, action, **data):
    return api.ok("POST", PATH, as_user=uid, json=dict(action=action, **data))


def read(api, uid):
    return api.ok("GET", PATH, as_user=uid)


def club_user(api, name):
    user = api.ok("POST", ROOT + "/auth/guest", json={"display_name": name})
    assert user["account_type"] == "club"
    api.passwords_by_user_id[user["id"]] = user["password"]
    return user["id"]


def setup_club(api, mode="private"):
    owner, member = club_user(api, "Ava"), club_user(api, "Ben")
    game = api.new_game(owner=owner)
    api.ok("POST", ROOT, as_user=owner, json=dict(slug="game-night", name="Game Night", privacy=mode))
    post(api, owner, "game", game=game)
    return owner, member, game


def test_club_shell_is_independent(api):
    for path in ["/clubs", "/clubs/game-night"]:
        response = api.client.get(path)
        assert response.status_code == 200
        assert "/static/app/" not in response.text
        assert "/static/clubs/clubs.js" in response.text and "/static/clubs/clubs.css" in response.text
    assert "/static/clubs/" not in api.client.get("/").text
    assert "/static/clubs/" not in api.client.get("/portal").text


def test_old_meeting_details_are_removed_without_changing_the_pinned_notice(api):
    owner, bob, _ = setup_club(api, "public")
    post(api, bob, "join")
    post(api, owner, "notice", text="New venue this week")
    store = api.platform._store
    club = clubs.lookup(store, "game-night")
    club["profile"]["meeting"] = "Old venue"
    clubs.save(store, club)

    data = read(api, bob)
    assert "meeting" not in data["profile"]
    post(api, owner, "profile", profile=data["profile"])
    assert read(api, bob)["notice"] == "New venue this week"


def test_private_club_rotation_and_permissions(api):
    owner, bob, game = setup_club(api)
    secret = read(api, owner)["invite"]
    post(api, owner, "rotate")
    assert api.request("GET", PATH, as_user=bob).status_code == 404
    assert api.request("POST", PATH, as_user=bob, json=dict(action="join", invite=secret)).status_code == 403
    post(api, bob, "join", invite=read(api, owner)["invite"])
    assert api.ok("GET", ROOT, as_user=bob)["clubs"][0]["name"] == "Game Night"
    data = read(api, bob)
    assert not data["invite"] and not data["analytics"]
    assert all("uid" not in m for m in data["members"].values())
    for action in ("rotate", "game", "event", "notice", "role"):
        assert api.request("POST", PATH, as_user=bob, json=dict(action=action, target=data["member"])).status_code == 403
    post(api, owner, "role", target=data["member"], role="director")
    created = post(api, bob, "event", game=game, text="Cup", start=int(api.platform.now().timestamp())+86400)
    assert created["event_id"] == read(api, owner)["events"][0]["id"]
    post(api, owner, "remove", target=data["member"])
    assert api.request("GET", PATH, as_user=bob).status_code == 404
    assert not api.ok("GET", ROOT, as_user=bob)["clubs"]


def test_approval_and_chat_and_account_cleanup(api):
    owner, bob, _ = setup_club(api, "approval")
    post(api, bob, "join")
    assert "members" not in read(api, bob)
    assert api.request("POST", PATH, as_user=bob, json=dict(action="chat", text="Hi")).status_code == 403
    member = next(i for i,m in read(api, owner)["members"].items() if m["role"] == "pending")
    post(api, owner, "approve", target=member)
    for i in range(12):
        post(api, bob, "chat", text=str(i))
    assert len(read(api, owner)["chat"]) == 10
    assert clubs.forget_account(api.platform._store, bob)
    assert not read(api, owner)["chat"]
    assert not clubs.forget_account(api.platform._store, bob)


def test_owner_cleanup_counts_inherited_club_toward_ownership_limit(api):
    owner, bob, _ = setup_club(api, "public")
    post(api, bob, "join")
    assert clubs.forget_account(api.platform._store, owner)
    assert read(api, bob)["role"] == "owner"
    for i in range(7):
        api.ok("POST", ROOT, as_user=bob, json=dict(slug=f"club-{i}", name=f"Club {i}"))
    assert api.request("POST", ROOT, as_user=bob, json=dict(slug="ninth", name="Ninth")).status_code == 409


def test_unavailable_challenges_are_not_found_for_accept_or_cancel(api):
    owner, player, game = setup_club(api, "public")
    other = club_user(api, "Chris")
    for uid in (player, other):
        post(api, uid, "join")
    offer = post(api, owner, "offer", game=game, target=read(api, player)["member"])["offer_id"]
    for uid in (other, player):
        if uid == player:
            post(api, owner, "cancel_table", target=offer)
        for action in ("accept", "cancel_table"):
            response = api.request("POST", PATH, as_user=uid, json=dict(action=action, target=offer))
            assert response.status_code == 404
            assert response.json()["detail"] == "Table unavailable."
    assert not read(api, owner)["tables"]


def test_manage_remove_uses_button_target_and_closes_offers(api):
    owner, _, game = setup_club(api)
    post(api, owner, "offer", game=game)
    post(api, owner, "event", game=game, text="Cup", start=int(api.platform.now().timestamp()) + 86400)
    event, = read(api, owner)["events"]
    assert api.request("POST", PATH, as_user=owner, json=dict(action="drop", target=game)).status_code == 409
    post(api, owner, "cancel", target=event["id"])
    post(api, owner, "drop", target=game)
    data = read(api, owner)
    assert game not in data["games"] and data["offers"] == []


def test_private_table_links_do_not_credit_a_recruiter(api):
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    for uid in (owner, bob):
        post(api, uid, "find", game=game)
    table, = read(api, bob)["tables"]
    api.ok("GET", "/matches/" + table["id"], as_user=bob)
    assert api.platform.get_user(bob).invited_by_user_id is None
    for link in ({"invite_match_id": table["id"]}, {"invite_token": table["code"]}):
        user = api.ok("POST", "/users", json={"display_name": "New player", **link})
        assert api.platform.get_user(user["id"]).invited_by_user_id is None


def test_profile_offers_private_board_only_to_seated_players():
    api = Api(store=cast(Store, query_store("club_presence")))
    owner, bob, game = setup_club(api, "public")
    outsider = club_user(api, "Chris")
    post(api, bob, "join")
    for uid in (owner, bob):
        post(api, uid, "find", game=game, clock=0)
    table, = read(api, bob)["tables"]
    import time
    store = api.platform._store
    cast(Any, store).raw_put(cast(Any, store).ref("messenger_discovery", "presence/" + owner),
                  {"seen": int(time.time()), "owner": owner, "match_id": table["id"]})
    path = f"/users/{owner}?activity=true"
    assert api.ok("GET", path, as_user=bob)["current_match"]["id"] == table["id"]
    profile = api.ok("GET", path, as_user=outsider)
    assert profile["online"] and profile["current_match"] is None


def test_private_pairing_results_and_embed(api):
    owner, bob, game = setup_club(api, "public")
    outsider = club_user(api, "Chris")
    post(api, bob, "join")
    waiting = post(api, owner, "find", game=game, clock=259200)
    offer, = read(api, owner)["offers"]
    assert waiting == {"id": "game-night", "offer_id": offer["id"]}
    matched = post(api, bob, "find", game=game, clock=259200)
    table, = read(api, bob)["tables"]
    assert matched == {"id": "game-night", "match_id": table["id"]}
    assert bob not in api.platform.get_user(owner).friend_ids
    path = "/matches/"+table["id"]
    assert api.ok("GET", path, as_user=owner)["turn_seconds"] == 259200
    assert api.request("GET", "/invites/"+table["code"], as_user=outsider).status_code == 403
    for url in (path, path+"/history"):
        assert api.request("GET", url, as_user=outsider).status_code == 404
    assert api.platform.shared_match(table["code"]) is None
    api.ok("POST", path+"/leave", as_user=bob)
    for _ in range(2):
        result = read(api, owner)
        assert result["week"] == {"played": 1, "wins": 1, "draws": 0}
        assert result["rankings"][game][0]["elo"] == 1212
    url = "/clubs/game-night/standings"
    assert api.client.get(url).status_code == 404
    post(api, owner, "profile", profile=dict(name="Game <Night>", publish=True))
    page = api.client.get(url, headers={"Accept":"text/html"})
    assert "Game &lt;Night&gt;" in page.text and "Ava" in page.text and "<script" not in page.text


def test_club_action_rules_reach_board_and_record_without_club_address(api):
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    for uid in (owner, bob):
        post(api, uid, "find", game=game)
    table, = read(api, bob)["tables"]
    path = "/matches/" + table["id"]
    board = api.ok("GET", path, as_user=bob)
    assert board["club_match"] and "club_id" not in board
    api.ok("POST", path + "/maybeLeave", as_user=bob)
    assert api.ok("POST", path + "/playerLeft", as_user=bob)["status"] == "over"
    summary, = api.ok("GET", "/matches", as_user=bob)
    assert summary["club_match"] and "club_id" not in summary
    assert api.request("POST", path + "/rematch", as_user=bob).status_code == 403


def test_late_dashboard_visit_and_hiding_a_result_do_not_restart_weekly_stats(api, monkeypatch):
    now = api.platform.now()
    monkeypatch.setattr(api.platform, "_clock", lambda: now)
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    for uid in (owner, bob):
        post(api, uid, "find", game=game)
    table, = read(api, owner)["tables"]
    path = "/matches/" + table["id"]
    api.ok("POST", path + "/leave", as_user=bob)
    now += dt.timedelta(days=8)
    api.ok("DELETE", path, as_user=bob)
    data = read(api, owner)
    assert data["rankings"][game][0]["wins"] == 1
    assert data["week"] == {"played": 0, "wins": 0, "draws": 0}
    assert data["analytics"]["last_week"] == 0


def test_three_seat_timeout_credits_both_waiting_players(api, monkeypatch):
    now = api.platform.now()
    monkeypatch.setattr(api.platform, "_clock", lambda: now)
    owner, bob, game = setup_club(api, "public")
    chris = club_user(api, "Chris")
    for uid in (bob, chris):
        post(api, uid, "join")
    waiting = post(api, owner, "find", game=game, size=3, clock=60)
    assert post(api, bob, "find", game=game, size=3, clock=60) == waiting
    started = post(api, chris, "accept", target=waiting["offer_id"])
    table, = read(api, owner)["tables"]
    assert started["match_id"] == table["id"]
    now += dt.timedelta(minutes=2)
    match = api.ok("GET", "/matches/" + table["id"], as_user=owner)
    assert match["outcome"] == {"kind": "win", "winner_indices": [1, 2]}
    data = read(api, owner)
    assert [(r["name"], r["points"], r["losses"]) for r in data["rankings"][game]] == [
        ("Ben", 3, 0), ("Chris", 3, 0), ("Ava", 0, 1)]
    for uid in (bob, chris):
        assert read(api, uid)["week"] == {"played": 1, "wins": 1, "draws": 0}


def test_competition_honors_winner_in_final_server_state(api):
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    post(api, owner, "event", game=game, text="Cup", start=int(api.platform.now().timestamp()) + 86400)
    event, = read(api, owner)["events"]
    for uid in (owner, bob):
        post(api, uid, "register", target=event["id"])
    post(api, owner, "start", target=event["id"])
    table, = read(api, owner)["tables"]
    assert api.move(table["id"], as_user=owner, next_turn=None, state={"winner": 1}).is_success
    data = read(api, bob)
    season = api.ok("GET", PATH + "/season/" + data["latest"], as_user=bob)
    assert season["groups"][0]["champion"] == data["member"]
    assert data["rankings"][game][0]["name"] == "Ben"


def test_round_robin_forfeit_counts_as_a_win_for_tiebreaks(api):
    owner, bob, game = setup_club(api, "public")
    chris = club_user(api, "Chris")
    for uid in (bob, chris):
        post(api, uid, "join")
    post(api, owner, "event", game=game, text="Cup", start=int(api.platform.now().timestamp()) + 86400)
    event, = read(api, owner)["events"]
    for uid in (owner, bob, chris):
        post(api, uid, "register", target=event["id"])
    post(api, owner, "start", target=event["id"])
    table, = read(api, chris)["tables"]
    api.ok("POST", "/matches/" + table["id"] + "/leave", as_user=chris)
    post(api, chris, "leave")
    data = read(api, owner)
    group = data["events"][0]["groups"][0]
    assert any(p["result"] == "forfeit" and p["winner"] == data["member"] for p in group["pairs"])
    assert group["scores"][data["member"]] == {"points": 3, "wins": 1, "seed": 0}


@pytest.mark.parametrize("kind", ["round", "league", "knockout"])
def test_event_season_recurs_with_empty_signup(api, kind):
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    post(api, owner, "event", game=game, text="Winter", repeat="weekly", format=kind,
         start=int(api.platform.now().timestamp())+86400)
    event, = read(api, owner)["events"]
    for uid in [owner, bob]:
        post(api, uid, "register", target=event["id"])
    post(api, owner, "start", target=event["id"])
    table, = read(api, bob)["tables"]
    api.ok("POST", "/matches/"+table["id"]+"/leave", as_user=bob)
    result = read(api, owner)
    upcoming, = result["events"]
    assert upcoming["id"] != event["id"] and upcoming["entrants"] == []
    season = api.ok("GET", PATH+"/season/"+result["latest"], as_user=bob)
    assert season["groups"][0]["champion"] == result["member"]


@pytest.mark.parametrize("count", [3, 4, 7, 16, 31, 32])
def test_round_robin_play_once_and_knockout_byes(count):
    members = list(map(str, range(count)))
    for kind in ("round", "knockout"):
        event: dict = dict(format=kind, entrants=members, divisions=1, game={"id":"g"})
        begin(event, {"members":members, "stats":{}})
        group = event["groups"][0]
        pairs = set()
        for _ in range(count+1):
            if group["done"]:
                break
            for pair in group["pairs"]:
                if "result" not in pair:
                    pairs.add(frozenset(pair["players"]))
                    finish_pair(event, group, pair, min(pair["players"]))
            pair_round(group, kind == "knockout")
        assert group["done"] and group["champion"] == "0"
        assert len(pairs) == (count-1 if kind=="knockout" else count*(count-1)//2)


def test_monthly_repeat_preserves_local_date_through_short_month():
    start = int(dt.datetime(2027, 1, 31, 20, tzinfo=dt.UTC).timestamp())
    event = dict(start=start, repeat="monthly", day=31, zone="America/New_York")
    result = next_date(event, start+30*86400)
    assert dt.datetime.fromtimestamp(result, dt.UTC) == dt.datetime(2027,3,31,19,tzinfo=dt.UTC)


def test_close_unfinished_event_preserves_private_games(api):
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    post(api, owner, "event", text="Cup", game=game, clock=0,
         start=int(api.platform.now().timestamp()) + 86400)
    event, = read(api, owner)["events"]
    for player in (owner, bob):
        post(api, player, "register", target=event["id"])
    post(api, owner, "start", target=event["id"])
    post(api, owner, "cancel", target=event["id"])
    data = read(api, bob)
    assert data["events"] == []
    assert data["tables"][0]["event"] == ""
    assert api.ok("GET", PATH + "/season/" + data["latest"], as_user=bob)["status"] == "cancelled"


@pytest.mark.parametrize("query", [False, True])
def test_club_activity_counts_finished_tables_before_and_after_processing(query):
    api = Api(store=cast(Store, query_store("club_activity"))) if query else Api()
    owner, bob, game = setup_club(api)
    post(api, bob, "join", invite=read(api, owner)["invite"])
    for player in (owner, bob):
        post(api, player, "find", game=game, clock=0)
    table, = read(api, owner)["tables"]

    def counts():
        report = api.ok("GET", "/admin/club-invitations/game-night")
        return report["active_tables"], report["completed"]

    assert counts() == (1, 0)
    api.ok("POST", "/matches/" + table["id"] + "/leave", as_user=bob)
    assert counts() == (0, 1)
    pending = clubs.lookup(api.platform._store, "game-night")
    assert table["id"] in pending["tables"] and pending["finished"] == 0
    clubs.atomic(api.platform, lambda: clubs.advance_job(api.platform, "game-night"))
    assert counts() == (0, 1)
    assert read(api, owner)["analytics"]["completed"] == 1


def test_legacy_preview_reservation_is_not_an_issued_owner_invitation(api):
    from fastapi import HTTPException

    from game_platform import club_invitations

    store = api.platform._store
    club = clubs.new_club(store, clubs.Create(slug="game-night", name="Game Night"))
    now = int(api.platform.now().timestamp())
    key = "x" * 43
    club.update(prepared=now, activity={}, reservation=dict(
        email="ava@example.com", organizer="Ava", digest=club_invitations.digest(key),
        expires=now + 30 * club_invitations.DAY))
    clubs.track(club, "sign_in_requested", now)
    clubs.save(store, club)

    with pytest.raises(HTTPException) as denied:
        club_invitations.reserved(api.platform, "game-night", key)
    assert denied.value.status_code == 404
    extra = dict(game=api.new_game(owner=api.new_user("Bob")), rules="New format")
    assert api.request("POST", "/admin/club-invitations/game-night/games", json=extra).status_code == 409
    assert not clubs.lookup(store, "game-night")["games"]


def test_invitation_games_can_change_before_dispatch_but_not_after_expiry(api, monkeypatch):
    from game_platform import club_invitations

    admin = "/admin/club-invitations"
    games = admin + "/game-night/games"
    bob = api.new_user("Bob")
    api.ok("POST", admin, json=dict(slug="game-night", name="Game Night", email="ava@example.com",
                                   organizer="Ava", notice="Original",
                                   games=[dict(game=api.new_game(owner=bob), rules="First")]))
    api.ok("POST", games, json=dict(game=api.new_game(owner=bob), rules="Second"))
    club_invitations.issue(api.platform, "game-night", "x" * 43)
    before = api.ok("GET", admin + "/game-night")
    expiry = dt.datetime.fromtimestamp(before["expires"], dt.timezone.utc)
    monkeypatch.setattr(api.platform, "_clock", lambda: expiry)
    extra = dict(game=api.new_game(owner=bob), rules="Third", notice="Too late")
    assert api.request("POST", games, json=extra).status_code == 410
    assert api.ok("GET", admin + "/game-night") == before


def test_owner_invitation_preview_claim_revoke_and_activity():
    from urllib.parse import parse_qs, urlparse

    from game_platform.config import AuthConfig, EmailAuthConfig
    from game_platform.senders import QueuedEmailSender

    class Inbox(QueuedEmailSender):
        def enqueue(self, destination, subject, body, reason, ttl=None, *, dedupe=None):
            assert reason == "Sign-in link" and ttl and dedupe
            self.to, self.url = destination, body

    inbox = Inbox()
    api = Api(store=cast(Store, query_store("club_setup")), email_sender=inbox,
              auth_config=AuthConfig(email=EmailAuthConfig(provider="resend")))
    bob = api.new_user("Bob")
    game = api.new_game(owner=bob)
    admin = "/admin/club-invitations"
    data = dict(slug="game-night", name="Game Night", email="Ava@example.com", organizer="Ava",
                notice="Try it", games=[dict(game=game, rules="Two players")])
    assert api.client.post(admin, json=data).status_code == 401
    # A pasted address with a trailing separator would fail at the mail queue.
    assert api.request("POST", admin, json=dict(data, email="ava@example.com,")).status_code == 422
    regular, _ = api.platform.login_with_linked_account(kind="email", identifier="ava@example.com", display_name="Ava")
    assert isinstance(regular, User)
    assert api.ok("POST", admin, json=data) == {"id": "game-night"}
    assert api.request("POST", admin, json=data).status_code == 409
    assert api.request("GET", PATH, as_user=bob).status_code == 403
    assert api.request("POST", PATH + "/preview", json={"key": "x"*43}).status_code == 404
    assert not hasattr(inbox, "url")
    message = {"subject": "Club invitation", "text": "{owner_link}"}
    send = admin + "/game-night/send"
    assert api.client.post(send, json=message).status_code == 401
    assert api.ok("POST", send, json=message) == {"queued": True}
    assert api.request("POST", send, json=message).status_code == 409
    assert inbox.to == "ava@example.com"
    link = urlparse(inbox.url)
    assert link.path == "/clubs/game-night" and not link.query
    key = {"key": parse_qs(link.fragment)["claim"][0]}
    games = admin + "/game-night/games"
    extra = dict(game=api.new_game(owner=bob, allowed_player_counts=(2,)), rules="New format", notice="Try both")
    assert api.client.post(games, json=extra).status_code == 401
    assert api.ok("POST", games, json=extra) == {"id": "game-night"}
    assert api.request("POST", games, json=dict(extra, game=game, notice="Overwrite")).status_code == 409
    assert api.client.get(link.path).is_success
    for _ in range(2):
        preview = api.ok("POST", PATH + "/preview", json=key)
        assert "ava@example.com" not in str(preview) and "secret" not in str(preview)
        assert [g["rules"] for g in preview["games"]] == ["Two players", "New format"]
        assert preview["notice"] == "Try both"
    assert api.ok("GET", admin + "/game-night")["members"] == 0
    auth = api.ok("POST", PATH + "/claim", json=key)
    assert auth["account_type"] == "club" and auth["is_verified"] and auth["email"] == inbox.to
    assert api.request("POST", PATH + "/claim", json=key).status_code == 404
    assert api.request("POST", PATH + "/preview", json=key).status_code == 404
    assert auth["user_id"] != regular.id and auth["password"] != regular.password
    api.passwords_by_user_id[auth["user_id"]] = auth["password"]
    owner = read(api, auth["user_id"])
    assert owner["role"] == "owner" and owner["notice"] == "Try both"
    assert set(owner["games"]) == {game, extra["game"]}
    assert api.request("POST", games, json=dict(extra, game=api.new_game(owner=bob))).status_code == 409
    assert owner["invite"] != key["key"]
    post(api, club_user(api, "Bob"), "join", invite=owner["invite"])
    info = api.ok("GET", admin + "/game-night")
    assert "example.com" not in str(info) and "secret" not in str(info)
    assert info["members"] == 2 and info["actions"]["join"]["count"] == 1
    assert info["actions"]["claimed"]["count"] == 1 and info["actions"]["preview"]["count"] == 2
    assert api.request("POST", admin + "/game-night/revoke").status_code == 409
    assert api.request("POST", admin, json=dict(data, slug="second-club")).status_code == 409
    api.ok("POST", admin, json=dict(data, slug="game-day", email="example@example.com"))
    api.ok("POST", admin + "/game-day/send", json=message)
    fresh = {"key": parse_qs(urlparse(inbox.url).fragment)["claim"][0]}
    assert api.request("POST", ROOT + "/game-day/claim", json=key).status_code == 404
    api.ok("POST", admin + "/game-day/revoke")
    assert api.request("POST", admin + "/game-day/games", json=extra).status_code == 409
    assert api.request("POST", ROOT + "/game-day/claim", json=fresh).status_code == 404


def scoped_api(query, **kwargs):
    if not query:
        return Api(**kwargs)
    from game_platform.scaling_service import ScalablePlatform
    store = query_store("club_scope")
    api = Api(store=cast(Store, store), **kwargs)
    api.platform = ScalablePlatform(store=store, computer_move_delay_seconds=0)
    cast(Any, api.client.app).state.platform = api.platform
    return api


def test_regular_portal_sync_removes_legacy_club_seats_even_with_a_matching_cache_version():
    from dataclasses import replace

    store = query_store("club_sync")
    try:
        api = Api(store=cast(Store, store))
        owner, peer = api.new_user("Owner"), api.new_user("Peer")
        game = api.new_game(owner=owner, allowed_player_counts=(2,))
        regular = api.new_match(owner=owner, game_id=game, joiners=[peer])
        legacy = api.new_match(owner=owner, game_id=game, joiners=[peer])
        board = store.get_match(legacy)
        assert board is not None
        store.put_match(replace(board, club_id="game-night"))

        path = "/messenger/match-changes"
        delta = api.ok("GET", path, as_user=peer, params={"after": "0"})
        assert [m["id"] for m in delta["items"]] == [regular]
        assert delta["removed"] == [legacy]
        for stamp in (None, board.updated_at.isoformat()):
            diff = api.ok("POST", path, as_user=peer, json={"versions": {regular: None, legacy: stamp}})
            assert [m["id"] for m in diff["items"]] == [regular]
            assert diff["removed"] == [legacy]

        # Check both live writes and the compact index stored before separation.
        ref = store.ref("users", peer)
        for previous in (False, True):
            if previous:
                user = store.raw_get(ref)
                assert user is not None
                entries = user["match_ids"]["entries"]
                for key, entry in entries.items():
                    entries[key] = entry[:7]
                store.raw_put(ref, user)
            row = api.ok("GET", "/v2/match-rows?limit=1", as_user=peer)["your-turn"]
            assert [m["id"] for m in row["items"]] == [regular]
            assert (row["total"], row["non_tournament_total"], row["next_cursor"]) == (1, 1, None)
    finally:
        store.close()


def test_legacy_seat_does_not_offer_activity_or_turn_alerts_to_regular_accounts():
    from dataclasses import replace

    store = query_store("club_alerts")
    try:
        api = Api(store=cast(Store, store))
        owner, peer = api.new_user("Owner"), api.new_user("Peer")
        game = api.new_game(owner=owner, allowed_player_counts=(2,))
        mid = api.new_match(owner=owner, game_id=game, joiners=[peer])
        board = store.get_match(mid)
        assert board is not None
        api.ok("POST", "/messenger/presence", as_user=owner, json={"players": [], "match_id": mid})
        path = f"/users/{owner}?activity=true"
        assert api.ok("GET", path, as_user=peer)["current_match"]["id"] == mid
        platform = api.platform
        with platform._lock:
            platform._notify_match_event("notify.turn", match=board, recipient_ids=[peer], tag_suffix="turn")
        before = platform.get_user(peer)
        assert platform.count_unread_turns(before) == 1
        legacy = replace(board, club_id="game-night")
        store.put_match(legacy)
        assert api.ok("GET", path, as_user=peer)["current_match"] is None
        assert platform.count_unread_turns(before) == 0
        with platform._lock:
            platform._notify_match_event("notify.turn", match=legacy, recipient_ids=[peer], tag_suffix="turn")
        assert platform.get_user(peer).notifications == before.notifications
    finally:
        store.close()


@pytest.mark.parametrize("query", [False, True])
def test_regular_inbox_skips_pre_split_club_alerts_before_paging(query):
    from dataclasses import replace

    from game_platform.models import UserNotification

    api = scoped_api(query)
    platform = api.platform
    store = platform._store
    owner, peer = api.new_user("Owner"), api.new_user("Peer")
    game = api.new_game(owner=owner, allowed_player_counts=(2,))
    regular, legacy, latest = [api.new_match(owner=owner, game_id=game, joiners=[peer]) for _ in range(3)]
    with platform._lock:
        board = store.get_match(legacy)
        assert board and board.invite_code
        store.put_match(replace(board, club_id="game-night"))
        # Old inbox records had no scope flag. Some only had the invitation URL.
        alert = UserNotification(id="legacy", event="turn", title="Game", body="Your turn",
                                 created_at=platform.now(), url="/match/" + board.invite_code,
                                 match_id=None if query else legacy)
        scoped = replace(alert, id="scoped", match_id="retired", url="/portal#match=retired", club_match=True)
        store.put_user(replace(platform.get_user(peer), notifications=(
            replace(alert, id="latest", match_id=latest, url="/portal#match=" + latest, club_match=False),
            alert,
            scoped,
            replace(alert, id="regular", match_id=regular, url="/portal#match=" + regular),
        )))
    if query:
        db = cast(Any, store)
        ref = db.ref("matches", legacy)
        header = db.raw_get(ref)
        header.pop("list_club")
        db.raw_put(ref, header)

    path = "/users/me/notifications"
    first = api.ok("GET", path, as_user=peer, params={"limit": "1"})
    assert first["unread_count"] == 2
    assert [item["match_id"] for item in first["items"]] == [latest]
    assert first["next_cursor"]
    second = api.ok("GET", path, as_user=peer, params={"limit": "1", "cursor": first["next_cursor"]})
    assert [item["match_id"] for item in second["items"]] == [regular]
    assert second["next_cursor"] is None and second["unread_count"] == 2

    # An old push can still carry an ID that the current inbox never returns.
    for entry in (alert, scoped):
        for action in ("read", "dismiss"):
            assert api.request("POST", f"{path}/{entry.id}/{action}", as_user=peer).status_code == 404
        assert api.request("POST", f"{path}/{entry.id}/clear", as_user=peer).status_code == 400
    assert api.ok("POST", path + "/latest/clear", as_user=peer) == ["latest", "regular"]
    assert api.ok("GET", path, as_user=peer)["unread_count"] == 0
    assert [item for item in platform.get_user(peer).notifications if item.read_at is None] == [alert, scoped]


@pytest.mark.parametrize("query", [False, True])
def test_club_email_is_a_separate_identity_and_challenge(query):
    from game_platform.config import AuthConfig, EmailAuthConfig
    from game_platform.tests.test_auth import RecordingSender

    inbox = RecordingSender()
    api = scoped_api(query, email_sender=inbox, auth_config=AuthConfig(email=EmailAuthConfig(provider="resend")))
    email = "member@example.com"

    def challenge(prefix):
        response = api.ok("POST", prefix + "/email/start", json={"email": email})
        return {"verification_id": response["verification_id"], "code": inbox.sent[-1][1]}

    club = ROOT + "/auth"
    guest = club_user(api, "Member")
    regular_code = challenge("/auth")
    club_code = challenge(club)
    assert api.request("POST", "/auth/email/verify", json=club_code).status_code == 404
    assert api.request("POST", club + "/email/verify", json=regular_code).status_code == 404
    regular = api.ok("POST", "/auth/email/verify", json=regular_code)
    linked = api.ok("POST", club + "/email/verify", json=club_code, as_user=guest)
    assert linked["account_type"] == "club" and regular["account_type"] == "regular"
    assert regular["user_id"] != linked["user_id"] == guest
    assert regular["password"] != linked["password"]
    assert api.ok("POST", club + "/email/verify", json=challenge(club))["user_id"] == guest
    assert api.ok("POST", "/auth/email/verify", json=challenge("/auth"))["user_id"] == regular["user_id"]
    assert api.request("GET", "/auth/me", as_user=guest).status_code == 403
    assert api.platform.get_user(guest).user_code == ""
    assert api.request("POST", "/matches", as_user=guest, json={"game_id": "game"}).status_code == 403
    assert api.request("POST", "/auth/daily-login", as_user=guest).status_code == 403
    uid = regular["user_id"]
    api.passwords_by_user_id[uid] = regular["password"]
    for viewer, other in ((guest, uid), (uid, guest)):
        assert api.request("GET", "/users/"+other, as_user=viewer).status_code == 404
        profiles = api.ok("GET", f"/users?ids={viewer},{other}", as_user=viewer)
        assert [p["id"] for p in profiles] == [viewer]
    assert api.request("GET", ROOT, as_user=uid).status_code == 403
    assert api.request("POST", ROOT, as_user=uid, json={"name": "Private", "slug": "private"}).status_code == 403
    for password in (linked["password"], "incorrect"):
        assert api.request("POST", "/auth/link/browser", as_user=uid,
                           json={"user_id": guest, "password": password}).status_code == 404
        assert api.request("POST", f"/users/{uid}/merge", as_user=uid,
                           json={"into_user_id": guest, "into_password": password}).status_code == 404


@pytest.mark.parametrize("query", [False, True])
def test_legacy_membership_moves_once_without_an_account_alias(query):
    from dataclasses import replace

    api = scoped_api(query)
    owner, bob, game = setup_club(api, "public")
    post(api, bob, "join")
    member = read(api, owner)["member"]
    post(api, owner, "find", game=game)
    mid = post(api, bob, "find", game=game)["match_id"]
    assert api.move(mid, as_user=owner, next_turn=1).is_success
    store = api.platform._store
    # Simulate the pre-split schema, including a live board and move history.
    old = api.platform.get_user(owner)
    store.put_user(replace(old, account_type="regular"))
    club = clubs.lookup(store, "game-night")
    club["members"][member].pop("account_type")
    clubs.save(store, club)
    new = club_user(api, "New owner")
    assert api.request("GET", PATH, as_user=owner).status_code == 403
    assert api.request("GET", "/matches/"+mid, as_user=owner).status_code == 404
    # A reserved host seat is not a regular lobby, even after play starts.
    assert api.request("GET", f"/matches/{mid}/previous-opponents", as_user=owner).status_code == 404
    assert api.request("POST", f"/matches/{mid}/invite-opponent", as_user=owner,
                       json={"user_id": bob}).status_code == 404
    ticket = api.ok("POST", "/me/legacy-clubs", as_user=owner)
    accept = ROOT + "/auth/transfer"
    assert api.request("POST", accept, as_user=owner, json=ticket).status_code == 403
    assert api.ok("POST", accept, as_user=new, json=ticket) == {"moved": 1}
    assert api.request("POST", accept, as_user=new, json=ticket).status_code == 403
    assert read(api, new)["member"] == member and read(api, new)["role"] == "owner"
    assert not api.ok("GET", "/me/legacy-clubs", as_user=owner)["available"]
    assert api.ok("GET", "/matches", as_user=owner) == []
    assert api.ok("GET", "/auth/me", as_user=owner)["user_id"] == owner
    assert api.platform.get_user(new).replaced_user_ids == ()
    assert api.ok("GET", "/matches/"+mid, as_user=new)["owner_user_id"] == new
    assert api.request("GET", "/matches/"+mid, as_user=owner).status_code == 404
    match = store.get_match(mid)
    assert match and match.moves[0].made_by_user_id == new
