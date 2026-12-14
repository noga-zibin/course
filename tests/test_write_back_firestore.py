"""Exercise the RAM-first Firestore pilot through the real query store."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from google.api_core.exceptions import DeadlineExceeded
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from google.cloud.firestore_v1.query import Query

from game_platform.query_store import QueryStore, key
from game_platform.service import ConflictError
from game_platform.tests.fake_firestore import FakeClient
from game_platform.write_back_firestore import WriteBackFirestore


class PausedFirestore(FakeClient):
    def __init__(self):
        super().__init__()
        self.entered_commit = Event()
        self.allow_commit = Event()
        self.docs["writeback_meta/schema"] = {"version": 1}

    def batch(self):
        batch = super().batch()
        commit = batch.commit

        def paused_commit():
            self.entered_commit.set()
            if not self.allow_commit.wait(timeout=5):
                raise TimeoutError("Test did not release Firestore")
            commit()

        batch.commit = paused_commit
        return batch


@pytest.fixture
def ram_store():
    client = PausedFirestore()
    cache = WriteBackFirestore(client, max_cache_bytes=300)
    store = QueryStore(cache, namespace="writeback")
    try:
        yield store, cache, client
    finally:
        client.allow_commit.set()
        store.close()
        cache.close()


def test_admin_referrals_show_new_invite_signup_after_live_cache_expires(ram_store):
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.helpers import Api

    store, _, client = ram_store
    client.allow_commit.set()
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.platform = api.client.app.state.platform = platform
    inviter = api.new_user("Referral host")
    game = api.new_game(owner=inviter)
    match = api.new_match(owner=inviter, game_id=game)
    token = api.ok("POST", f"/matches/{match}/invites", as_user=inviter)["token"]

    summary = "/v2/admin/referrals/summary"
    users = "/v2/admin/referrals/users"
    assert api.ok("GET", summary)["summary"]["invited_users"] == 0
    recruit = api.ok("POST", "/users", json={"display_name": "New recruit", "invite_token": token})
    assert api.ok("GET", summary)["summary"]["invited_users"] == 0
    platform._referral_snapshot_until = 0

    result = api.ok("GET", summary)
    assert result["consistency"] == "recent live snapshot"
    assert result["summary"]["invited_users"] == 1
    first = api.ok("GET", users, params={"limit": 1})
    assert first["items"][0]["id"] == inviter
    assert first["items"][0]["direct_invites"] == 1
    assert first["items"][0]["total_invites"] == 1
    assert first["next_cursor"]
    second = api.ok("GET", users, params={"limit": 1, "cursor": first["next_cursor"]})
    assert second["items"][0]["id"] == recruit["id"]
    branch = api.ok("GET", users, params={"parent_id": inviter})
    assert [row["id"] for row in branch["items"]] == [recruit["id"]]
    lookup = api.ok("GET", users, params={"q": "recr"})
    assert [row["id"] for row in lookup["items"]] == [recruit["id"]]
    assert api.request("GET", users, params={"q": "recr", "cursor": first["next_cursor"]}).status_code == 400


def test_admin_test_account_tag_refreshes_live_referral_totals(ram_store):
    from dataclasses import replace
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.helpers import Api

    store, _, client = ram_store
    client.allow_commit.set()
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.platform = api.client.app.state.platform = platform
    try:
        inviter, test_user, recruit = [api.new_user(name) for name in ("Inviter", "Test player", "Recruit")]
        store.put_user(replace(store.get_user(test_user), invited_by_user_id=inviter))
        store.put_user(replace(store.get_user(recruit), invited_by_user_id=test_user))
        summary = "/v2/admin/referrals/summary"
        users = "/v2/admin/referrals/users"
        endpoint = f"/v2/admin/users/{test_user}/test-account"
        assert api.ok("GET", summary)["summary"]["invited_users"] == 2
        assert api.client.put(endpoint, json={"is_test_account": True}).status_code == 401
        assert api.request("PUT", endpoint, json={"is_test_account": "true"}).status_code == 422
        assert api.ok("PUT", endpoint, json={"is_test_account": True}) == {"is_test_account": True}

        totals = api.ok("GET", summary)["summary"]
        assert totals["users"] == 2 and totals["invited_users"] == 0
        assert totals["biggest_tree"] == 1
        assert api.ok("GET", users, params={"q": "test"})["items"] == []
        assert {row["id"] for row in api.ok("GET", users, params={"parent_id": ""})["items"]} == {inviter, recruit}
        assert store.get_user(recruit).invited_by_user_id == test_user
        admin_rows = api.ok("GET", "/v2/admin/users")["items"]
        assert next(row for row in admin_rows if row["id"] == test_user)["is_test_account"] is True
        assert "is_test_account" not in api.ok("GET", f"/users/{test_user}", as_user=test_user)

        api.ok("PUT", endpoint, json={"is_test_account": False})
        assert api.ok("GET", summary)["summary"]["invited_users"] == 2
        assert api.ok("GET", users, params={"parent_id": test_user})["items"][0]["id"] == recruit
    finally:
        platform.close_workers()
        api.client.close()


def test_native_query_stream_preserves_firestore_deadline(monkeypatch):
    def fail_while_reading(*args, **kwargs):
        def responses():
            yield from ()
            raise DeadlineExceeded("query stream timed out")

        return responses(), ""

    monkeypatch.setattr(Query, "_get_stream_iterator", fail_while_reading)
    cache = WriteBackFirestore(
        firestore.Client(project="test-write-back", credentials=AnonymousCredentials())
    )
    try:
        with pytest.raises(DeadlineExceeded, match="query stream timed out"):
            cache.collection("games").limit(2).stream()
    finally:
        cache.close()


def test_accepts_whole_operation_in_ram_and_flushes_batches_in_order(ram_store):
    store, cache, remote = ram_store
    first = store.ref("meta", "first")
    second = store.ref("meta", "second")
    with store.atomic():
        store.raw_put(first, {"value": "first version"})
        store.raw_put(second, {"value": "another record"})
    assert remote.entered_commit.wait(timeout=5)
    assert first.path not in remote.docs
    assert second.path not in remote.docs
    assert list(store.collection("games").stream()) == []
    with store.atomic():
        assert store.raw_get(first) == {"value": "first version"}
        assert store.raw_get(second) == {"value": "another record"}
        store.raw_put(first, {"value": "newer version"})
        store.raw_put(second, None)
    assert first.get().to_dict() == {"value": "newer version"}
    assert not second.get().exists
    remote.allow_commit.set()
    cache.flush()
    assert remote.docs[first.path] == {"value": "newer version"}
    assert second.path not in remote.docs
    assert {row.id for row in store.collection("meta").stream()} == {"schema", first.id}


def test_rejects_an_operation_that_read_an_older_local_revision(ram_store):
    store, _, _ = ram_store
    ref = store.ref("meta", "shared")
    store.raw_put(ref, {"turn": 0})
    with ThreadPoolExecutor(max_workers=1) as concurrent_writer:
        with pytest.raises(ConflictError, match="concurrent update"):
            with store.atomic():
                assert store.raw_get(ref) == {"turn": 0}
                concurrent_writer.submit(store.raw_put, ref, {"turn": 1}).result(timeout=5)
                store.raw_put(ref, {"turn": 2})
    assert ref.get().to_dict() == {"turn": 1}


def test_clear_notifications_retries_when_opening_a_notification_wins(ram_store, monkeypatch):
    from dataclasses import replace

    from game_platform.models import UserNotification
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.helpers import Api

    store, cache, client = ram_store
    client.allow_commit.set()
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.platform = api.client.app.state.platform = platform
    inbox = "/users/me/notifications"
    try:
        user_id = api.new_user("Player")
        snapshot = UserNotification(
            id="snapshot", event="match_ended", title="Match over", body="Match over",
            url="/match/sample", match_id="sample", created_at=platform._clock(),
        )
        older = replace(snapshot, id="older", match_id="other")
        newer = replace(snapshot, id="newer", created_at=platform._clock())
        put_user = store.put_user
        put_user(replace(store.get_user(user_id), notifications=(snapshot, older)))
        assert api.ok("GET", inbox, as_user=user_id)["items"][0]["id"] == snapshot.id
        put_user(replace(store.get_user(user_id), notifications=(newer, snapshot, older)))

        with ThreadPoolExecutor(max_workers=1) as concurrent_reader:
            opened = False

            def put_with_concurrent_read(user):
                nonlocal opened
                put_user(user)
                if not opened:
                    opened = True
                    item, _ = concurrent_reader.submit(
                        platform.read_notification, caller_id=user_id, notification_id=snapshot.id,
                    ).result(timeout=5)
                    assert item.read_at is not None

            monkeypatch.setattr(store, "put_user", put_with_concurrent_read)
            assert api.ok("POST", f"{inbox}/{snapshot.id}/clear", as_user=user_id) == [
                snapshot.id, older.id,
            ]

        cache.flush()
        page = api.ok("GET", inbox, as_user=user_id)
        assert page["unread_count"] == 1
        assert [item["id"] for item in page["items"]] == [newer.id]
    finally:
        platform.close_workers()
        api.client.close()


def test_direct_reference_writes_roll_back_with_the_store_operation(ram_store):
    store, cache, remote = ram_store
    ref = store.ref("meta", "direct")
    with pytest.raises(ValueError, match="roll back"):
        with store.atomic():
            ref.set({"state": "provisional"})
            ref.set({"extra": True}, merge=True)
            assert ref.get().to_dict() == {"state": "provisional", "extra": True}
            raise ValueError("roll back")
    assert not ref.get().exists
    with store.atomic():
        ref.set({"state": "accepted"})
    assert ref.get().to_dict() == {"state": "accepted"}
    remote.allow_commit.set()
    cache.flush()
    assert remote.docs[ref.path] == {"state": "accepted"}


def test_filtered_query_overlays_pending_changes_before_pagination(ram_store):
    store, _, remote = ram_store
    collection = store.collection("matches")
    for name, rank in (("a", 50), ("b", 40), ("c", 30), ("d", 20)):
        remote.docs[collection.document(name).path] = {"rank": rank, "visible_to": ["alice"]}
    with store.atomic():
        store.raw_put(collection.document("a"), None)
        store.raw_put(collection.document("b"), {"rank": 40, "visible_to": ["bob"]})
        store.raw_put(collection.document("e"), {"rank": 35, "visible_to": ["alice"]})
    assert remote.entered_commit.wait(timeout=5)
    query = (collection.where(filter=FieldFilter("visible_to", "array_contains", "alice"))
             .order_by("rank", direction="DESCENDING").order_by("__name__", direction="DESCENDING"))
    first = list(query.limit(2).stream())
    assert [row.id for row in first] == ["e", "c"]
    assert [row.id for row in query.start_after(first[-1]).limit(2).stream()] == ["d"]


def test_invite_registry_tracks_persisted_and_pending_claims_without_reads():
    remote = PausedFirestore()
    persisted = f"writeback_invites/{key('aaaa')}"
    remote.docs[persisted] = {"json": "cold invite"}
    remote.docs[f"writeback_invites/{key('cccc')}"] = {"tombstone": True}
    cache = WriteBackFirestore(remote, max_cache_bytes=0)
    store = QueryStore(cache, namespace="writeback")
    try:
        remote.read_paths.clear()
        assert store.invite_code_is_claimed("aaaa")
        assert not store.invite_code_is_claimed("bbbb")
        assert not store.invite_code_is_claimed("cccc")
        assert store.raw_get(store.ref("invites", "cccc")) == {"tombstone": True}
        assert remote.read_paths == []

        fresh = store.ref("invites", "bbbb")
        with pytest.raises(ValueError, match="rollback"):
            with store.atomic():
                store.raw_put(fresh, {})
                assert store.invite_code_is_claimed("bbbb")
                raise ValueError("rollback")
        assert not store.invite_code_is_claimed("bbbb")

        with store.atomic():
            store.raw_put(fresh, {})
        assert remote.entered_commit.wait(timeout=5)
        assert fresh.path not in remote.docs
        assert store.invite_code_is_claimed("bbbb")
        assert remote.read_paths == []

        # A read racing the release cannot commit its stale decision.
        with ThreadPoolExecutor(max_workers=1) as concurrent_writer:
            with pytest.raises(ConflictError, match="concurrent update"):
                with store.atomic():
                    assert store.invite_code_is_claimed("bbbb")
                    concurrent_writer.submit(
                        store.raw_put, fresh, {"tombstone": True}
                    ).result(timeout=5)
                    store.raw_put(store.ref("meta", "side_effect"), {"written": True})
        assert not store.invite_code_is_claimed("bbbb")

        remote.allow_commit.set()
        cache.flush()
        assert remote.docs[fresh.path] == {"tombstone": True}
        assert store.invite_code_is_claimed("aaaa")
        assert store.ref("invites", "aaaa").get().exists
        assert remote.read_paths[-1] == persisted
    finally:
        remote.allow_commit.set()
        store.close()
        cache.close()


def test_user_code_allocation_checks_cold_and_pending_reservations_in_ram():
    from game_platform.service import GamePlatform

    remote = PausedFirestore()
    remote.docs[f"writeback_user_codes/{key('aaaa')}"] = {"user_id": "existing"}
    remote.docs[f"writeback_user_codes/{key('bbbb')}"] = {"retired": True}
    cache = WriteBackFirestore(remote, max_cache_bytes=0)
    store = QueryStore(cache, namespace="writeback")
    try:
        candidates = iter(("aaaa", "bbbb", "cccc", "cccc", "dddd"))
        platform = GamePlatform(store=store, new_user_code=lambda: next(candidates))
        remote.read_paths.clear()
        assert platform.create_user(display_name="First").user_code == "cccc"
        assert platform.create_user(display_name="Second").user_code == "dddd"
        assert not any(path.startswith("writeback_user_codes/") for path in remote.read_paths)
    finally:
        remote.allow_commit.set()
        store.close()
        cache.close()


def test_create_match_uses_no_point_reads_with_warm_dependencies():
    from game_platform.conversion_funnel import summary
    from game_platform.tests.helpers import Api

    remote = PausedFirestore()
    remote.allow_commit.set()
    cache = WriteBackFirestore(remote)
    store = QueryStore(cache, namespace="writeback")
    try:
        api = Api(store=store)
        owner = api.new_user("Match owner")
        game_id = api.new_game(owner=owner)
        codes = iter(("aaaa", "aaaa", "bbbb"))
        api.platform._new_invite_token = lambda: next(codes)

        def create(match_id):
            return api.request("POST", "/matches", as_user=owner,
                               json={"game_id": game_id, "client_match_id": match_id})

        first = create("first-match")
        assert first.status_code == 201, first.text
        assert first.json()["invite_code"] == "aaaa"

        remote.read_paths.clear()
        second = create("second-match")
        assert second.status_code == 201, second.text
        assert second.json()["invite_code"] == "bbbb"
        match_ref = store.ref("matches", "second-match")
        assert remote.read_paths == []
        assert summary(store, match_id="second-match")["events"] == {"invite_created": 1}
        assert summary(store, owner_user_id=owner)["events"] == {"invite_created": 2}

        remote.read_paths.clear()
        replay = create("second-match")
        assert replay.status_code == 201, replay.text
        assert replay.json()["invite_code"] == "bbbb"
        assert remote.read_paths == []

        # A purged match has no body left, but its deletion marker survives.
        with store.atomic():
            store.raw_put(store.ref("match_deletion_fences", "second-match"), {"deleted": True})
            store.raw_put(match_ref, None)
        api.platform._new_invite_token = lambda: "cccc"
        assert create("second-match").status_code == 409
        assert not store.invite_code_is_claimed("cccc")
    finally:
        store.close()
        cache.close()


def test_repeated_push_subscription_lookup_uses_ram_and_sees_pending_writes(ram_store):
    store, _, remote = ram_store
    collection = store.collection("push_subscriptions")
    query = collection.where(filter=FieldFilter("user_id", "==", "alice")).limit(10)
    ref = collection.document("alice-device")

    assert list(query.stream()) == []
    queries = remote.queries
    with store.atomic():
        assert list(query.stream()) == []
    assert remote.queries == queries

    store.raw_put(ref, {"user_id": "alice"})
    assert remote.entered_commit.wait(timeout=5)
    assert [row.id for row in query.stream()] == [ref.id]
    queries = remote.queries
    with store.atomic():
        assert [row.id for row in query.stream()] == [ref.id]
    assert remote.queries == queries

    store.raw_put(ref, None)
    assert list(query.stream()) == []


def test_prepared_start_can_serve_while_first_invite_write_joins_its_index(monkeypatch):
    remote = PausedFirestore()
    remote.allow_commit.set()
    cache = WriteBackFirestore(remote, background_indexes=True)
    scanned, release = Event(), Event()
    load = cache._load_keys

    def pause_invites(path):
        result = load(path)
        if path == "writeback_invites":
            scanned.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(cache, "_load_keys", pause_invites)
    try:
        store = QueryStore(cache, namespace="writeback")
        assert scanned.wait(5)
        assert store.ref("meta", "unrelated").get().exists is False
        with ThreadPoolExecutor(max_workers=1) as writers:
            ref = store.ref("invites", "new")
            write = writers.submit(ref.set, {"match_id": "match"})
            try:
                assert not remote.entered_commit.wait(.05)
            finally:
                release.set()
            write.result(timeout=5)
        assert store.invite_code_is_claimed("new")
        assert cache.invite_keys_for_match("writeback_invites", "match") == [ref.id]
        store.close()
    finally:
        release.set()
        cache.close()


def test_queued_entity_replacements_flush_only_the_latest_value(ram_store):
    store, cache, remote = ram_store
    gate = store.ref("meta", "gate")
    gate.set({"gate": True})
    assert remote.entered_commit.wait(5)
    target = store.ref("matches", "queued")
    target.set({"turn": 1})
    target.delete()
    target.set({"turn": 3})
    assert target.get().to_dict() == {"turn": 3}
    before = remote.writes
    remote.allow_commit.set()
    cache.flush()
    assert remote.writes - before == 2  # Gate and final match.
    assert remote.docs[target.path] == {"turn": 3}


def test_standby_warms_game_headers_and_code_then_reconciles_live_edits():
    remote = PausedFirestore()
    headers = ["writeback_games/current", "writeback_game_versions/older"]
    for path in headers:
        remote.docs[path] = {"body_chunks": 1, "rules": "rules", "cover": "svg"}
        remote.docs[path + "/body/000000"] = {"text": "code"}
    cache = WriteBackFirestore(remote, max_cache_bytes=0)
    try:
        cache.warm_namespace("writeback", "retired/run/matches")
        changed = headers[0] + "/body/000000"
        remote.docs[changed] = {"text": "updated"}
        cache.reconcile_indexes([changed])
        reads, queries = remote.reads, remote.queries
        for path in headers:
            collection, name = path.split("/")
            header = cache.collection(collection).document(name)
            assert header.get().to_dict()["cover"] == "svg"
            assert list(cache.collection(collection).stream())[0].to_dict()["rules"] == "rules"
            body = header.collection("body").document("000000")
            assert list(cache.get_all([body]))[0].to_dict() == remote.docs[body.path]
        assert (remote.reads, remote.queries) == (reads, queries)
    finally:
        cache.close()
