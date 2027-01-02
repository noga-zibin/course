"""The acquisition report uses the same first browser and conversion as the web funnel."""
import datetime as dt
from dataclasses import replace
from typing import cast
from urllib.parse import urlencode

import pytest

from game_platform import web_funnel
from game_platform.store import Store
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api

PLACEMENT = {"path": "/community/tic-tac-toe/2", "utm_source": "facebook",
             "utm_medium": "social", "utm_campaign": "community_match_promotion",
             "utm_id": "dot-20270102-01", "facebook_group": "Games & café / 棋"}
HEADERS = {"X-Visitor-Id": "first-browser", "X-Web-Visit-Source": "facebook",
           "X-Web-Placement": urlencode(PLACEMENT)}
VISIT = "/analytics/website-visit"
REPORT = "/admin/analytics/placements"


@pytest.mark.parametrize("firestore", [False, True])
def test_private_placement_cohort(firestore):
    api = Api(store=cast(Store, query_store("placement_funnel")) if firestore else None)
    store = api.platform._store
    now = dt.datetime(2027, 1, 1, tzinfo=dt.UTC)
    api.platform._clock = lambda: now
    start = int(now.timestamp())
    url = f"{REPORT}?start={start}&end={start+60}"
    assert api.client.get(url).status_code == 401
    assert api.builder.get(url).status_code == 401
    assert api.local.get(f"{REPORT}?start=0&end=604801").status_code == 400
    assert api.client.post(VISIT, headers=HEADERS).status_code == 204
    other = {**HEADERS, "X-Web-Placement": urlencode({**PLACEMENT, "utm_id": "later"})}
    assert api.client.post(VISIT, headers=other).status_code == 204
    now += dt.timedelta(minutes=2)
    user = api.request("POST", "/users", headers=other, json={"display_name": "Visitor"}).json()
    player = user["id"]
    api.passwords_by_user_id[player] = user["password"]
    friend = api.new_user("Friend")
    game = api.new_game(owner=friend, allowed_player_counts=(2,))
    lobby = api.new_match(owner=player, game_id=game, joiners=[friend])
    response = api.local.get(url)
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    row, = response.json()["placements"]
    assert row["placement"] == PLACEMENT
    assert row["visits"] == row["guests"] == row["match_starts"] == 1
    assert row["linked"] == row["community_players"] == row["starts_after_24h"] == 0
    assert row["first_modes"] == {"multiplayer": 1}
    assert sum(row["first_games"].values()) == 1
    assert player not in response.text and "first-browser" not in response.text
    match = store.get_match(lobby)
    assert match is not None
    account = store.get_user(player)
    assert account is not None
    web_funnel.match_started(store, account, replace(match, community_match=True, updated_at=now + dt.timedelta(days=1)))
    row, = api.local.get(url).json()["placements"]
    assert row["community_players"] == row["starts_after_24h"] == 1
    assert row["first_modes"] == {"multiplayer": 1}


def test_guest_and_linked_signups_share_the_placement():
    api = Api()
    now = api.platform.now()
    for identity in ("guest-browser", "linked-browser", "visit-only"):
        headers = {**HEADERS, "X-Visitor-Id": identity}
        assert api.client.post(VISIT, headers=headers).status_code == 204
        if identity != "visit-only":
            assert web_funnel.signup(api.platform._store, identity, "facebook", api.platform.now(),
                                     linked=identity == "linked-browser")
    start, end = int(now.timestamp()), int(api.platform.now().timestamp())
    row, = api.local.get(f"{REPORT}?start={start}&end={end}").json()["placements"]
    assert (row["visits"], row["guests"], row["linked"]) == (3, 1, 1)


def test_signup_race_and_legacy_promotion_without_utm_id():
    api = Api()
    tags = {**PLACEMENT, "path": "/tournament/tic-tac-toe", "utm_campaign": "tournament_promotion"}
    del tags["utm_id"]
    now = api.platform.now()
    user = api.request("POST", "/users", headers={**HEADERS, "X-Web-Placement": urlencode(tags)},
                  json={"display_name": "First"}).json()
    assert api.client.post(VISIT, headers=HEADERS).status_code == 204
    store = api.platform._store
    player = store.get_user(user["id"])
    assert player is not None
    web_funnel.tournament_entered(store, player, "other", api.platform.now())
    web_funnel.tournament_entered(store, player, "tic-tac-toe", now + dt.timedelta(days=8))
    assert "entered_tournament" not in store.list_analytics("web_funnel")[0]
    web_funnel.tournament_entered(store, player, "tic-tac-toe", api.platform.now())
    row, = store.list_analytics("web_funnel")
    assert row["placement"] == tags and "entered_tournament" in row


def test_malformed_metadata_is_optional_and_never_credited_to_a_later_visit():
    api = Api()
    for i, fields in enumerate([{"path": "/match/private"}, {"token": "secret"},
                                {"facebook_group": "user@example.test"}, {"utm_id": "x"*65},
                                {"utm_content": "line\nbreak"}, {"utm_campaign": "unrelated"}]):
        headers = {**HEADERS, "X-Visitor-Id": f"browser-{i}", "X-Web-Placement": urlencode({**PLACEMENT, **fields})}
        assert api.client.post(VISIT, headers=headers).status_code == 204
        assert api.client.post(VISIT, headers={**HEADERS, "X-Visitor-Id": f"browser-{i}"}).status_code == 204
    assert all("placement" not in r for r in api.platform._store.list_analytics("web_funnel"))
    assert web_funnel.placement({"x-web-placement": "path=/game/test&referrer_host=example.org"}) == {
        "path": "/game/test", "referrer_host": "example.org"}
    assert not web_funnel.placement({"x-web-placement": "path=/game/test&referrer_host=example.org/private"})
    assert api.client.post(VISIT, headers={**HEADERS, "User-Agent": "facebookexternalhit/1.1"}).status_code == 204
    assert sum(bool(r.get("possible_preview")) for r in api.platform._store.list_analytics("web_funnel")) == 1
