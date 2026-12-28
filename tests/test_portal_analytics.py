"""Private, bounded analytics over the same presence and actions the Portal uses."""
import datetime as dt
import uuid
from dataclasses import replace
from typing import cast

import pytest
from fastapi import FastAPI

from game_platform.portal_analytics import Analytics, FirestoreMinutes, LocalMinutes, WEEK, sketch_key, summarize
from game_platform.store import Store
from game_platform.tests.fake_firestore import FakeClient, query_store
from game_platform.tests.helpers import Api
from game_platform.tests.test_single_player_cloud import snapshot, sync

PATH = "/users/me/analytics"
WEB = ("web", "CA", "regular")


@pytest.mark.parametrize("firestore", [False, True])
def test_website_funnel_counts_first_arrivals_and_conversions_by_cohort(firestore):
    api = Api(store=cast(Store, query_store("website_funnel")) if firestore else None)
    store = api.platform._store
    analytics = cast(FastAPI, api.client.app).state.analytics
    now = analytics.minute * 60
    analytics.clock = lambda: now
    api.platform._clock = lambda: dt.datetime.fromtimestamp(now, dt.UTC)
    arrival = now // 60
    reader = api.new_user("Reviewer")
    reviewer = store.get_user(reader)
    assert reviewer is not None
    store.put_user(replace(reviewer, trusted_reporter=True))

    def visit(browser, source):
        return api.request("POST", "/analytics/website-visit",
                           headers={"X-Visitor-Id": browser, "X-Web-Visit-Source": source})

    def signup(browser, source=None):
        headers = {"X-Visitor-Id": browser}
        if source:
            headers["X-Web-Visit-Source"] = source
        response = api.request("POST", "/users", headers=headers, json={"display_name": "Visitor"})
        assert response.status_code == 201, response.text
        user = response.json()
        api.passwords_by_user_id[user["id"]] = user["password"]
        return user["id"]

    report_path = PATH + "?metric=web_funnel"

    def report(start, end):
        return api.ok("GET", f"{report_path}&start={start}&end={end}", as_user=reader)["web_funnel"]

    assert visit("browser-invisible", "https://facebook.com/private").status_code == 400
    assert visit("browser-dropoff", "google_search").status_code == 204
    assert visit("browser-converts", "facebook").status_code == 204
    assert visit("browser-converts", "google_search").status_code == 204
    now += 120
    player = signup("browser-converts")
    signup("browser-converts")
    signup("browser-race", "google_ads")
    assert visit("browser-race", "direct").status_code == 204
    assert api.request("GET", report_path, as_user=player).status_code == 403
    assert api.request("GET", report_path + "&dimension=country", as_user=reader).status_code == 400

    game = api.new_game(owner=reader, allowed_player_counts=(2,))
    lobby = api.new_match(owner=player, game_id=game)
    assert report(arrival, arrival)["match_starts"] == 0
    now += 60
    api.ok("POST", f"/matches/{lobby}/join", as_user=reader)
    assert report(arrival, arrival) == {
        "visitors": 2, "signups": 1, "match_starts": 1,
        "sources": [
            {"source": "facebook", "visitors": 1, "signups": 1, "match_starts": 1},
            {"source": "google_search", "visitors": 1, "signups": 0, "match_starts": 0},
        ],
    }
    assert report(arrival + 2, arrival + 2)["sources"] == [
        {"source": "google_ads", "visitors": 1, "signups": 1, "match_starts": 0},
    ]
    now += WEEK * 60
    signup("browser-dropoff")
    assert report(arrival, arrival)["signups"] == 1


def test_trusted_reports_use_authenticated_attribution_and_committed_actions():
    store = query_store("portal_stats")
    api = Api(store=store)
    user, reader = api.new_user("Alice"), api.new_user("Bob")
    store.put_user(replace(store.get_user(reader), trusted_reporter=True))
    assert api.request("GET", PATH).status_code == 401
    assert api.request("GET", PATH, as_user=user).status_code == 403
    for query in ("dimension=country&dimension=platform", "dimension=platform&country=US",
                  "start=20&end=10", "metric=unsupported", "dimension=page"):
        assert api.request("GET", PATH + "?" + query, as_user=reader).status_code == 400

    long_range = api.ok("GET", PATH + "?start=0&end=100800", as_user=reader)
    assert long_range["start"] == 0 and long_range["end"] == 100800 and long_range["step"] == 1440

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
def test_restart_in_same_minute_warms_history_and_compacts_old_samples(tmp_path, firestore):
    client = FakeClient()
    clock = 6000

    def restart():
        a = Analytics(lambda: clock)
        a.storage = FirestoreMinutes(client, "test") if firestore else LocalMinutes(tmp_path / "test.db")
        a.sketch_key = sketch_key(tmp_path / "test.analytics.key")
        for minute, row in a.storage.load(a.minute - WEEK, a.sketch_key):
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
    fourth = restart()
    assert not fourth.query("chat", "platform")["series"]
    assert 100 not in fourth.history
    past = fourth.query("chat", "platform", 99, 101)
    assert past["series"] == [{"label": "web", "total": 2, "points": [None, 2, 0]}]
    assert past["samples"] == 2
    assert all(row[1] is None for _, row in fourth.storage.read(100, 101))
    assert fourth.query("live", "country", 100, 100)["series"] == [
        {"label": "CA", "total": 1, "unique": 1, "points": [1]}]
    fourth.heartbeat("id", WEB, clock)
    fourth.heartbeat("other", WEB, clock)
    mixed = fourth.query("unique", "trust", 100, fourth.minute)
    assert mixed["estimated_unique"]
    assert mixed["series"][0]["total"] == 2
    assert mixed["series"][0]["points"][0] == 1 and mixed["series"][0]["points"][-1] == 2
    assert fourth.query("unique", "trust")["estimated_unique"]


def test_warm_newest_first_across_pages_without_a_descending_index(monkeypatch):
    from game_platform.tests.fake_firestore import Collection

    client = FakeClient()
    storage = FirestoreMinutes(client, "test")
    for block in range(18):
        storage.save(block * storage.BLOCK, ({}, None))

    order_by = Collection.order_by

    def standard_index(collection, field, direction="ASCENDING"):
        assert (field, direction) == ("__name__", "ASCENDING")
        return order_by(collection, field, direction)

    monkeypatch.setattr(Collection, "order_by", standard_index)
    cold = FirestoreMinutes(client, "test")
    assert [minute for minute, row in cold.load(-1, bytes(32))] == [
        block * storage.BLOCK for block in reversed(range(18))]
    assert client.queries == 2
    before = client.reads
    assert list(cold.read(15, 29)) == [(15, [{}, None])]
    assert client.reads - before <= 2
    assert list(cold.blocks) == [17]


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
    # Split the same selection between persisted signup records and warm accounts.
    analytics.load_accounts = lambda start, stop: recent_accounts(
        store, start - 1, analytics.stopping, client, "acquisition", end=stop)
    analytics.clock = lambda: (end - 1 + WEEK) * 60
    assert report(end - 1, end) == expected
    analytics.acquisition.expire(end - 1)
    assert report(end - 1, end) == expected
    assert report(end - 1, end - 1)["total"] == 2
    assert report(end - 60 * 24 * 365, end - 2)["total"] == 1
    assert report(end, end)["total"] == 1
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


def test_hourly_daily_and_multiyear_buckets_include_boundaries_peaks_and_gaps():
    day = 1440
    end = day * 40
    analytics = Analytics(lambda: end * 60)
    analytics.history[end - 1] = ({}, {"a": (0, *WEB), "b": (0, *WEB)})
    analytics.heartbeat("b", WEB, end * 60)
    analytics.count("chat", WEB)
    for span, step in [(3 * day, 60), (31 * day, day), (3650 * day, 11 * day)]:
        start = end - span + 1
        report = analytics.query("live", "all", start, end)
        assert report["step"] == step and report["samples"] == 2
        row, = report["series"]
        assert row["unique"] == 2 and row["total"] == 3
        assert row["points"][-1] == 2 and row["points"][0] is None
        assert len(row["points"]) <= 360
        assert analytics.query("chat", "all", start, end)["series"][0]["total"] == 1
    assert analytics.query("chat", "all", end, end + 2)["series"][0]["points"] == [1, None, None]
    assert not analytics.query("live", "all", end + 1, end + 10)["series"]


def test_fixed_size_sketch_merges_overlapping_groups_without_identifiers():
    import base64
    from game_platform.portal_analytics import aggregate

    def sample(start, end):
        users = {"private-user-" + str(i): (0, *WEB) for i in range(start, end)}
        row = summarize(({}, users), bytes(32))
        assert row[1] is None and "private-user-" not in str(row)
        for groups in row[0]["unique"].values():
            for sketch in groups.values():
                assert len(base64.b64decode(sketch)) == 64
        return row

    sample(0, 1)
    a, b = sample(0, 15000), sample(10000, 25000)
    result = aggregate([(1, a), (2, b), (3, a)], "unique", "country", 1, 3)
    row, = result["series"]
    assert result["estimated_unique"] and row["label"] == "CA"
    assert abs(row["total"] - 25000) < 25000 * 0.40
    assert aggregate([(1, b), (2, a)], "live", "country", 1, 2)["series"][0]["unique"] == row["total"]
    assert row["points"][0] == row["points"][2]
    assert a[0]["unique"]["country"]["CA"] not in str(result)


@pytest.mark.parametrize("firestore", [False, True])
def test_legacy_samples_are_replaced_by_keyed_sketches_before_warming(tmp_path, firestore):
    import sqlite3
    from game_platform.portal_analytics import encode

    path = tmp_path / "private.analytics.key"
    key = sketch_key(path)
    assert key == sketch_key(path) and path.stat().st_mode & 0o077 == 0
    raw = ({"chat": {"all": {"all": 3}}}, {"old-user-hash": (6000, *WEB)})
    if firestore:
        storage = FirestoreMinutes(FakeClient(), "test")
        storage._ref(100 // storage.BLOCK, 0).set({"parts": 1, "data": encode({"100": raw})})
    else:
        storage = LocalMinutes(tmp_path / "legacy.db")
        with sqlite3.connect(storage.path) as db:
            db.execute("CREATE TABLE analytics (minute INTEGER PRIMARY KEY, data BLOB)")
            db.execute("INSERT INTO analytics VALUES (?, ?)", (100, encode(raw)))
    [(minute, sample)] = storage.load(90, key)
    assert minute == 100 and sample[1] is None and "old-user-hash" not in str(sample)
    assert sample[0]["chat"]["all"]["all"] == 3 and sample[0]["live"]["platform"]["web"] == 1
    assert sample[0]["unique"] == summarize(raw, key)[0]["unique"]
    assert list(storage.read(100, 100))[0][1][0] == sample[0]
    with pytest.raises(ValueError):
        storage.save(100, raw)
    storage.close()


def test_slow_historical_report_polls_the_same_read_without_blocking_current_week(monkeypatch):
    import concurrent.futures
    import threading

    requested = []
    release = threading.Event()

    class History:
        def read(self, start, end):
            requested.append((start, end))
            assert release.wait(5)
            return [(5, ({}, {}))]

    analytics = Analytics(lambda: (WEEK + 20) * 60)
    analytics.storage = History()
    wait = concurrent.futures.wait
    with monkeypatch.context() as patch:
        patch.setattr(concurrent.futures, "wait", lambda tasks, timeout: wait(tasks, timeout=0))
        for _ in range(2):
            assert analytics.report("live", "all", 5, 10)["warming"]
        assert not analytics.report("live", "all")["warming"]
    release.set()
    completed = analytics.report("live", "all", 5, 10)
    assert not completed["warming"] and completed["samples"] == 1
    assert requested == [(5, 10)]
    analytics.readers.shutdown()
