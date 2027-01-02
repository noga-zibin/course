"""Shared platform features with the generic server fixture."""
import datetime as dt
from typing import cast

import pytest

from game_platform import clubs
from game_platform.club_play import begin, finish_pair, next_date, pair_round
from game_platform.store import Store
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api

ROOT = "/api/clubs"
PATH = ROOT + "/game-night"


def post(api, uid, action, **data):
    return api.ok("POST", PATH, as_user=uid, json=dict(action=action, **data))


def read(api, uid):
    return api.ok("GET", PATH, as_user=uid)


def setup_club(api, mode="private"):
    owner, member = api.new_user("Ava"), api.new_user("Ben")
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
    other = api.new_user("Chris")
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
    outsider = api.new_user("Chris")
    post(api, bob, "join")
    for uid in (owner, bob):
        post(api, uid, "find", game=game, clock=0)
    table, = read(api, bob)["tables"]
    api.ok("POST", "/messenger/presence", as_user=owner, json={"players": [], "match_id": table["id"]})
    path = f"/users/{owner}?activity=true"
    assert api.ok("GET", path, as_user=bob)["current_match"]["id"] == table["id"]
    profile = api.ok("GET", path, as_user=outsider)
    assert profile["online"] and profile["current_match"] is None


def test_private_pairing_results_and_embed(api):
    owner, bob, game = setup_club(api, "public")
    outsider = api.new_user("Chris")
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
    for url in (path, path+"/history", "/invites/"+table["code"]):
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
    chris = api.new_user("Chris")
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
    chris = api.new_user("Chris")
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
    assert api.ok("POST", admin, json=data) == {"id": "game-night"}
    assert api.request("POST", admin, json=data).status_code == 409
    assert api.request("GET", PATH, as_user=bob).status_code == 404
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
    assert auth["is_verified"] and auth["email"] == inbox.to
    assert api.request("POST", PATH + "/claim", json=key).status_code == 404
    assert api.request("POST", PATH + "/preview", json=key).status_code == 404
    api.passwords_by_user_id[auth["user_id"]] = auth["password"]
    owner = read(api, auth["user_id"])
    assert owner["role"] == "owner" and owner["notice"] == "Try both"
    assert set(owner["games"]) == {game, extra["game"]}
    assert api.request("POST", games, json=dict(extra, game=api.new_game(owner=bob))).status_code == 409
    assert owner["invite"] != key["key"]
    post(api, bob, "join", invite=owner["invite"])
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
