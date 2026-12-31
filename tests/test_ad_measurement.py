"""Click attribution requires permission, a new host and actual play by both people."""
import datetime as dt
from typing import cast

import pytest

from game_platform import web_funnel
from game_platform.observability import redact_query, scrub_text
from game_platform.store import Store
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api, local_client

CHOICE = "/analytics/ad-measurement"
PENDING = "/admin/ad-measurement/pending"
HEADERS = {"X-Visitor-Id": "test-browser", "Sec-Fetch-Site": "same-origin", "X-Ad-Choice": "allow",
           "X-Ad-Kind": "gclid", "X-Ad-Click": "example-click", "X-Campaign-Code": "bp-niche-02-test"}


@pytest.mark.parametrize("firestore", [False, True])
def test_measurement_requires_play_by_the_invited_pair_and_acknowledgement(firestore):
    api = Api(store=cast(Store, query_store("ad_test")) if firestore else None)
    store = api.platform._store
    admin = local_client(api.client.app)
    friend = api.new_user("Friend")
    api.platform.add_experiment_variant(experiment_id="ad-campaigns", key=HEADERS["X-Campaign-Code"],
                                        name="Test campaign", budget_usd=10)
    assert api.client.post(PENDING).status_code == 401
    assert local_client(api.client.app, admin=False).post(PENDING).status_code == 401
    assert api.client.post(CHOICE, headers=HEADERS).status_code == 400
    assert api.client.post("/analytics/website-visit", headers={
        "X-Visitor-Id": "test-browser", "X-Web-Visit-Source": "google_ads"}).status_code == 204
    assert api.client.post(CHOICE, headers={**HEADERS, "Sec-GPC": "1"}).status_code == 403
    assert api.client.post(CHOICE, headers={**HEADERS, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert api.client.post(CHOICE, headers=HEADERS).status_code == 204
    user = api.client.post("/users", headers={"X-Visitor-Id": "test-browser",
                           "X-Campaign-Code": HEADERS["X-Campaign-Code"]}, json={"display_name": "Host"})
    assert user.status_code == 201
    host = user.json()["id"]
    assert api.client.post(CHOICE, headers=HEADERS).status_code == 400
    at = api.platform.now().isoformat()
    store.put_analytics("invite_history", "invite", {
        "owner_user_id": host, "created_at": at, "match_id": "match",
        "acceptances": [{"user_id": friend, "accepted_at": at}]})

    def pending():
        response = admin.post(PENDING)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        return response.json()["events"]

    def move(match, player):
        store.put_analytics("funnel_events", f"player-played:{match}:{player}", {"occurred_at": at})

    assert not pending()
    move("match", host)
    move("other", friend)
    assert not pending()
    move("match", friend)
    event, = pending()
    assert pending() == [event]
    assert event["adIdentifiers"] == {"gclid": "example-click"}
    assert event["eventTimestamp"] == at
    assert set(event) == {"receipt", "transactionId", "eventTimestamp", "adIdentifiers"}
    ack = "/admin/ad-measurement/ack"
    headers = {"X-Ad-Receipt": event["receipt"], "X-Ad-Transaction": event["transactionId"]}
    for name, value in headers.items():
        assert admin.post(ack, headers={name: value}).status_code == 422
        assert pending() == [event]
    assert admin.post(ack, headers=headers).status_code == 204
    assert not pending()
    visit = store.get_analytics(web_funnel.COLLECTION, event["receipt"])
    assert visit is not None and "ad_click" not in visit


@pytest.mark.parametrize("withdraw", [False, True])
def test_measurement_withdrawal_and_expiry_erase_click_without_losing_visit(withdraw):
    api = Api()
    api.client.post("/analytics/website-visit", headers={
        "X-Visitor-Id": "test-browser", "X-Web-Visit-Source": "google_ads"})
    assert api.client.post(CHOICE, headers=HEADERS).status_code == 204
    if withdraw:
        assert api.client.post(CHOICE, headers={**HEADERS, "X-Ad-Choice": "withdraw"}).status_code == 204
    else:
        later = api.platform.now() + dt.timedelta(days=7)
        api.platform._clock = lambda: later
        assert local_client(api.client.app).post(PENDING).json()["events"] == []
    visit, = api.platform._store.list_analytics(web_funnel.COLLECTION)
    assert set(visit) == {"id", "source", "first_seen"}


@pytest.mark.parametrize("kind", ["gclid", "gbraid", "wbraid"])
def test_click_ids_are_redacted(kind):
    assert "example-click" not in scrub_text(f"Opened /?{kind}=example-click", 200)
    assert redact_query(f"{kind}=example-click") == {kind: "<redacted>"}
