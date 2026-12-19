"""Private, bounded analytics over the same presence and actions the Portal uses."""
import uuid
from dataclasses import replace

import pytest

from game_platform.portal_analytics import Analytics, FirestoreMinutes, LocalMinutes, WEEK
from game_platform.tests.fake_firestore import FakeClient, query_store
from game_platform.tests.helpers import Api
from game_platform.tests.test_single_player_cloud import snapshot, sync

PATH = "/users/me/analytics"
WEB = ("web", "CA", "regular")


def test_trusted_reports_use_authenticated_attribution_and_committed_actions():
    store = query_store("portal_stats")
    api = Api(store=store)
    user, reader = api.new_user("Alice"), api.new_user("Bob")
    store.put_user(replace(store.get_user(reader), trusted_reporter=True))
    assert api.request("GET", PATH).status_code == 401
    assert api.request("GET", PATH, as_user=user).status_code == 403
    for query in ("dimension=country&dimension=platform", "dimension=platform&country=US",
                  "start=0&end=10080", "start=20&end=10", "metric=unsupported", "dimension=page"):
        assert api.request("GET", PATH + "?" + query, as_user=reader).status_code == 400

    headers = {"X-Portal-Platform": "ios", "X-Portal-Country": "fr", "X-Trusted": "true"}
    for path, body in (("/messenger/presence", {"players": [reader]}), (PATH + "/page/games", None)):
        assert api.request("POST", path, as_user=user, headers=headers, json=body).is_success
    assert api.request("POST", PATH + "/page/arbitrary", as_user=user).status_code == 400

    def report(metric, dimension):
        result = api.request("GET", PATH, as_user=reader, params={"metric": metric, "dimension": dimension})
        assert result.is_success and "no-store" in result.headers["cache-control"]
        assert user not in result.text and reader not in result.text
        data = result.json()
        assert data["end"] - data["start"] + 1 == WEEK
        return {s["label"]: s["total"] for s in data["series"]}

    assert report("live", "platform") == {"ios": 1}
    assert report("unique", "country") == {"FR": 1}
    assert report("pages", "page") == {"games": 1}
    assert report("page/games", "trust") == {"regular": 1}
    room = api.ok("POST", "/messenger/rooms", as_user=user, json={"members": [reader]})
    for kind in ("audio", "video", "text"):
        body = {"kind": kind, "text": "Hello", "nonce": str(uuid.uuid4())}
        for _ in range(2):
            api.ok("POST", "/messenger/rooms/" + room["id"], as_user=user, json=body)
    assert report("actions", "action") == {"audio": 1, "video": 1, "chat": 1}
    store.put_user(replace(store.get_user(reader), trusted_reporter=False))
    assert api.request("GET", PATH, as_user=reader).status_code == 403


def test_starts_exclude_waiting_rooms_and_replayed_cloud_saves():
    api = Api()
    owner, other = api.new_user("Host"), api.new_user("Player")
    game = api.new_game(owner=owner, allowed_player_counts=(2,))
    lobby = api.new_match(owner=owner, game_id=game)
    analytics = api.client.app.state.analytics
    assert not analytics.query("actions", "action")["series"]
    api.ok("POST", f"/matches/{lobby}/join", as_user=other)
    for kind in ("pass_and_play", "computer"):
        value = snapshot(owner, game, kind=kind, identity="offline-" + kind.replace("_", "-"))
        for _ in range(2):
            assert sync(api, owner, value).is_success
    assert {s["label"]: s["total"] for s in analytics.query("actions", "action")["series"]} == {
        "multiplayer": 1, "pass_and_play": 1, "computer": 1}


def test_green_dot_expiration_and_distinct_union_across_minutes_and_devices():
    clock = 6000
    analytics = Analytics(lambda: clock)
    analytics.heartbeat("a", WEB, clock)
    analytics.heartbeat("b", WEB, clock)
    clock += 60
    analytics.heartbeat("a", ("android", "CA", "trusted"), clock)
    clock += 5
    assert analytics.query("live", "all", 99, 101)["series"] == [
        {"label": "all", "points": [None, 2, 1], "total": 3, "unique": 2}]
    assert analytics.query("unique", "all", 100, 101)["series"][0]["total"] == 2
    assert analytics.query("unique", "country", 100, 101)["series"][0]["total"] == 2
    assert analytics.query("unique", "platform", 100, 101)["series"] == [
        {"label": "web", "points": [2, 0], "total": 2},
        {"label": "android", "points": [0, 1], "total": 1}]
    clock += 60
    assert analytics.query("live", "all", 102, 102)["series"][0]["points"] == [0]


def test_top_ten_have_points_and_all_labels_have_totals():
    analytics = Analytics(lambda: 6000)
    for index in range(13):
        for _ in range(index+1):
            analytics.count("chat", ("web", "A"+chr(65+index), "regular"))
    rows = analytics.query("chat", "country")["series"]
    assert [row["total"] for row in rows] == list(range(13, 0, -1))
    assert sum("points" in row for row in rows) == 10
    assert len(rows[0]["points"]) <= 360
    assert set(analytics.counts["chat"]) == {"all", "country", "trust", "platform"}


@pytest.mark.parametrize("firestore", [False, True])
def test_restart_in_same_minute_warms_history_and_prunes_old_samples(tmp_path, firestore):
    client = FakeClient()
    clock = 6000

    def restart():
        a = Analytics(lambda: clock)
        a.storage = FirestoreMinutes(client, "test") if firestore else LocalMinutes(tmp_path / "test.db")
        for minute, row in a.storage.load(a.minute - WEEK):
            a.restore(minute, row)
        return a

    first = restart()
    first.count("chat", WEB)
    first.heartbeat("id", WEB, clock)
    first.flush(final=True)
    second = restart()
    second.count("chat", WEB)
    clock += 60
    second.flush(final=True)
    third = restart()
    reads = client.reads
    assert third.query("chat", "platform", 100, 101)["series"][0]["points"] == [2, 0]
    assert third.query("unique", "all")["series"][0]["total"] == 1
    assert client.reads == reads
    clock += (WEEK + 15)*60
    third.flush(final=True)
    assert not restart().query("chat", "platform")["series"]
    if firestore:
        assert len(client.docs) == 1


def test_warm_newest_first_across_pages_without_a_descending_index(monkeypatch):
    from game_platform.tests.fake_firestore import Collection

    client = FakeClient()
    storage = FirestoreMinutes(client, "test")
    for block in range(18):
        storage.save(block * storage.BLOCK, ({}, {}), -1)

    order_by = Collection.order_by

    def standard_index(collection, field, direction="ASCENDING"):
        assert (field, direction) == ("__name__", "ASCENDING")
        return order_by(collection, field, direction)

    monkeypatch.setattr(Collection, "order_by", standard_index)
    cold = FirestoreMinutes(client, "test")
    assert [minute for minute, row in cold.load(-1)] == [
        block * storage.BLOCK for block in reversed(range(18))]
    assert client.queries == 2


@pytest.mark.parametrize("firestore", [False, True])
def test_acquisition_uses_signup_source_current_distinct_providers_and_same_range(firestore):
    import datetime as dt
    from game_platform.models import LinkedAccount
    from game_platform.user_acquisition import Acquisition, recent_accounts

    client = FakeClient() if firestore else None
    api = Api(store=query_store("acquisition", client) if firestore else None)
    store = api.platform._store
    analytics = api.client.app.state.analytics
    end = analytics.minute
    minute = end - 2
    if firestore:
        from game_platform.scaling_service import ScalablePlatform
        api.platform = ScalablePlatform(store=store, computer_move_delay_seconds=0)
        api.client.app.state.platform = api.platform
    api.platform._clock = lambda: dt.datetime.fromtimestamp(minute * 60, dt.UTC)
    reader = api.new_user("Reader")
    host = replace(store.get_user(reader), trusted_reporter=True)
    store.put_user(host)
    lobby = api.new_match(owner=reader, game_id=api.new_game(owner=reader, allowed_player_counts=(2,)))

    minute += 1
    direct = api.new_user("Direct")
    chat = api.platform.create_user(display_name="Chat", invite_user_code=host.user_code)
    minute += 1
    api.platform.create_user(display_name="Match", invite_match_id=lobby)
    # Opening a shared game later must not move a direct signup to match.
    api.ok("GET", "/matches/" + lobby, as_user=direct)
    assert store.get_user(direct).invited_via_match_id == lobby

    def report(start, stop):
        result = api.ok("GET", PATH, params={"start": start, "end": stop}, as_user=reader)
        return result["acquisition"]

    assert report(end, end)["sources"] == {"direct": 0, "chat": 0, "match": 1}
    assert report(end - 3, end - 3)["total"] == 0
    assert report(end - 1, end)["logins"] == {"none": 3}
    links = tuple(LinkedAccount(kind=kind, identifier=str(i), linked_at=api.platform._clock())
                  for i, kind in enumerate(("google", "apple", "google")))
    store.put_user(replace(store.get_user(chat.id), linked_accounts=links))
    expected = {"total": 3, "sources": {"direct": 1, "chat": 1, "match": 1},
                "logins": {"none": 2, "google": 1, "apple": 1}}
    assert report(end - 1, end) == expected
    cold = Acquisition()
    cold.warming = True
    cold.warm(lambda: recent_accounts(store, end - 2, analytics.stopping, client, "acquisition"), analytics.stopping)
    assert cold.report(end - 2, end) == expected
    api.platform.unlink_login(caller_id=chat.id, kind="apple", identifier="1")
    assert report(end - 1, end)["logins"] == {"none": 2, "google": 1}
    store.delete_user(chat.id)
    assert report(end - 1, end)["total"] == 2
    cold.expire(end - 1)
    assert cold.report(end - 1, end)["total"] == 1


def test_acquisition_rollbacks_and_warmup_races_do_not_resurrect_accounts():
    from game_platform.user_acquisition import Acquisition

    store = query_store("acquisition_races")
    api = Api(store=store)
    cache = api.client.app.state.analytics.acquisition
    with pytest.raises(RuntimeError):
        with store.atomic():
            api.platform.create_user(display_name="Aborted")
            raise RuntimeError("rollback")
    assert not cache.rows
    user = api.platform.create_user(display_name="Guest")
    cold = Acquisition()
    cold.warming = True
    minute = int(user.created_at.timestamp() // 60)
    assert cold.report(minute, minute) is None
    cold.deleted(user.id)
    cold.warm(lambda: [(user, {})], api.client.app.state.analytics.stopping)
    assert cold.report(minute, minute)["total"] == 0
