"""Shared platform features with the generic server fixture."""
import datetime as dt

import pytest

from game_platform import clubs
from game_platform.club_play import begin, finish_pair, next_date, pair_round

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
    post(api, bob, "event", game=game, text="Cup", start=int(api.platform.now().timestamp())+86400)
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


def test_private_pairing_results_and_embed(api):
    owner, bob, game = setup_club(api, "public")
    outsider = api.new_user("Chris")
    post(api, bob, "join")
    post(api, owner, "find", game=game, clock=259200)
    post(api, bob, "find", game=game, clock=259200)
    table, = read(api, bob)["tables"]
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
