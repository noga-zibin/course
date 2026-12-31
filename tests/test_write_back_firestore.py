"""Exercise the RAM-first Firestore pilot through the real query store."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from typing import cast
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from google.api_core.exceptions import DeadlineExceeded
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from google.cloud.firestore_v1.query import Query

from game_platform.query_store import QueryStore, key
from game_platform.service import ConflictError, NoDailyChallenge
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


def test_warm_public_refreshes_skip_full_game_scans_and_apply_committed_edits(ram_store):
    from game_platform.tests.helpers import Api

    store, _, remote = ram_store
    remote.allow_commit.set()
    api = Api(store=store)
    try:
        owner = api.new_user("Catalog reader")
        game = store.get_game(api.new_game(owner=owner))
        spanish = {"display_name": "Ámbar", "short_description": "Juega", "client_strings": {}}
        package = {**game.import_package, "translations": {"es": spanish}}
        game = replace(game, import_package=package)
        store.put_game_version(game)
        store.clear_cache()
        platform = api.platform
        platform._bundle_tables[(game.id, game.version)] = ({},)
        baseline = platform.translation_bundle("es", request_translation=False)
        assert baseline.games[game.id].name == "Ámbar"
        clock, jobs = [0], []
        store._game_catalog_cache._clock = lambda: clock[0]
        store._game_catalog_cache._submit = jobs.append
        original = store.game_catalog()
        store._game_metadata_cache.clear()
        with (patch.object(store, "_list_all", side_effect=AssertionError("full scan")),
              patch.object(store, "_decode_game_metadata", side_effect=AssertionError("decoded unchanged game"))):
            assert platform.translation_bundle("es", request_translation=False) == baseline
            clock[0] += 181
            assert store.game_catalog() is original
            jobs.pop()()
            assert store.game_catalog() is not original
            assert store.game_catalog().games == original.games

        edited = {**package, "translations": {"es": {**spanish, "display_name": "Nuevo"}}}
        store.put_game_version(replace(game, name="Updated", import_package=edited))
        days = {"2026-12-30": [owner]}
        store.put_weekly_players(game.id, days)
        with patch.object(store, "_list_all", side_effect=AssertionError("full scan")):
            assert platform.translation_bundle("es", request_translation=False).games[game.id].name == "Nuevo"
            clock[0] += 181
            assert store.game_catalog().games[game.id].name == game.name
            jobs.pop()()
            updated = store.game_catalog()
            assert updated.games[game.id].name == "Updated"
            assert "translations" not in updated.games[game.id].import_package
            assert updated.weekly_players[game.id] == days
            ref = store.ref("games", game.id)
            previous = store.raw_get(ref)
            store.set_game_published(game.id, False)
            store._cache_committed(ref.path, previous)  # An earlier callback finishes late.
            assert game.id not in store.game_catalog().games
            assert game.id not in platform.translation_bundle("es", request_translation=False).games
    finally:
        api.client.close()


def test_cover_reads_resident_version_and_visibility_together(ram_store):
    from game_platform.tests.helpers import Api
    from game_platform.tests.test_game_covers import SVG, create_cover

    store, cache, remote = ram_store
    remote.allow_commit.set()
    api = Api(store=store)
    try:
        _, game_id, url = create_cover(api)
        first = api.request("GET", url)
        assert first.status_code == 200 and first.text == SVG

        with patch.object(cache, "_run", wraps=cache._run) as run:
            cover = store.get_game_cover_metadata(game_id, 1)
            assert cover.published and cover.import_package["images"][0]["svg"] == SVG
            assert run.call_count == 1

        with store.atomic():
            store.set_game_published(game_id, False)
            assert not store.get_game_cover_metadata(game_id, 1).published
        assert api.client.get(url, headers={"If-None-Match": first.headers["etag"]}).status_code == 404
    finally:
        api.client.close()


def test_invite_attribution_flushes_to_firestore(ram_store):
    from game_platform.tests.helpers import Api

    store, cache, client = ram_store
    client.allow_commit.set()
    api = Api(store=store)
    inviter = api.new_user("Referral host")
    game = api.new_game(owner=inviter)
    match = api.new_match(owner=inviter, game_id=game)
    token = api.ok("POST", f"/matches/{match}/invites", as_user=inviter)["token"]
    recruit = api.ok("POST", "/users", json={"display_name": "New recruit", "invite_token": token})
    cache.flush()
    cold = QueryStore(client, namespace=store.namespace)
    try:
        user = cold.get_user(recruit["id"])
        assert (user.invited_by_user_id, user.invite_source, user.invited_via_match_id) == (inviter, 1, match)
    finally:
        cold.close()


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


def test_concurrent_daily_challenge_reads_return_the_same_committed_seed(ram_store, monkeypatch):
    from itertools import count
    from threading import Barrier

    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.helpers import Api
    from game_platform.tests.test_daily_seed import START

    store, _, remote = ram_store
    remote.allow_commit.set()
    api = Api(store=store)
    platform = ScalablePlatform(store=store, clock=lambda: START, new_seed=count(1).__next__)
    api.platform = cast(FastAPI, api.client.app).state.platform = platform
    try:
        users = [api.new_user(f"Player {i}") for i in range(4)]
        game = api.new_game(owner=users[0])
        store.clear_cache()
        assert game in store.game_catalog().games

        def unexpected_scan():
            pytest.fail("each rollover reader must reuse the warm game headers")

        monkeypatch.setattr(store, "list_games_without_code", unexpected_scan)
        staged = Barrier(len(users))
        put_day = store.put_daily_seed_day

        def stage_together(day):
            put_day(day)
            # All four first reads must observe a missing day before any commits.
            staged.wait(timeout=10)

        monkeypatch.setattr(store, "put_daily_seed_day", stage_together)
        with ThreadPoolExecutor(max_workers=len(users)) as pool:
            replies = list(pool.map(lambda user: api.ok("GET", "/daily-seed/today", as_user=user), users))
        day, = store.list_daily_seed_days()
        assert day.game_id == game
        assert {(r["date"], r["game_id"], r["seed"], r["status"]) for r in replies} == {
            ("2026-06-15", game, day.seed, "not_played"),
        }
    finally:
        platform.close_workers()
        api.client.close()


def test_daily_challenge_rechecks_visibility_after_shortlisting(ram_store):
    from game_platform.tests.helpers import Api

    store, _, remote = ram_store
    remote.allow_commit.set()
    api = Api(store=store)
    try:
        owner = api.new_user("Player")
        game = api.new_game(owner=owner)
        store.clear_cache()
        assert [g.id for g in store.daily_seed_game_headers()] == [game]
        store.game_catalog()
        headers = store.daily_seed_game_headers()
        assert [g.id for g in headers] == [game]
        store.set_game_published(game, False)
        assert not store.daily_seed_game_headers()
        # Simulate an unpublish between the shortlist and the transaction's read.
        with patch.object(store, "daily_seed_game_headers", return_value=headers):
            with pytest.raises(NoDailyChallenge):
                api.platform.daily_seed_today(caller_id=owner)
        assert not store.list_daily_seed_days()
    finally:
        api.client.close()


def test_sync_retries_storage_aborts_but_preserves_revision_conflicts(ram_store, monkeypatch):
    from google.api_core.exceptions import Aborted

    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.helpers import Api
    from game_platform.tests.test_single_player_cloud import snapshot, sync

    store, _, remote = ram_store
    remote.allow_commit.set()
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.platform = cast(FastAPI, api.client.app).state.platform = platform
    try:
        owner = api.new_user("Owner")
        game = api.new_game(owner=owner)
        put_match = store.put_match
        attempts = 0

        def abort_save(match):
            nonlocal attempts
            put_match(match)
            attempts += 1
            if attempts != 2:
                raise ConflictError("contention") from Aborted("concurrent writer")

        monkeypatch.setattr(store, "put_match", abort_save)
        first = snapshot(owner, game, turns=1)
        saved = sync(api, owner, first)
        assert saved.status_code == 200 and saved.json()["cloud_revision"] == 1
        assert attempts == 2
        more = snapshot(owner, game, turns=2)
        assert sync(api, owner, more, revision=0).status_code == 409
        assert attempts == 2
        assert sync(api, owner, more, revision=1).status_code == 503
        assert store.get_match(first["id"]).cloud_revision == 1
    finally:
        platform.close_workers()
        api.client.close()


def test_clear_notifications_retries_when_opening_a_notification_wins(ram_store, monkeypatch):
    from dataclasses import replace

    from game_platform.models import UserNotification
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.helpers import Api

    store, cache, client = ram_store
    client.allow_commit.set()
    api = Api(store=store)
    platform = ScalablePlatform(store=store)
    api.platform = cast(FastAPI, api.client.app).state.platform = platform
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
        events = store.list_analytics("funnel_events", filters=[("owner_user_id", "==", owner)])
        assert sorted((row["match_id"], row["event"]) for row in events) == [
            ("first-match", "invite_created"), ("second-match", "invite_created"),
        ]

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


def test_production_waits_for_remote_commit_and_rejects_unconfirmed_success():
    from google.api_core.exceptions import ServiceUnavailable

    remote = PausedFirestore()
    cache = WriteBackFirestore(remote, durable=True, flush_timeout=.1)
    store = QueryStore(cache, namespace="writeback")
    ref = store.ref("meta", "durable")
    try:
        with pytest.raises(ServiceUnavailable, match="acknowledged"):
            with store.atomic():
                store.raw_put(ref, {"value": "unconfirmed"})
        assert remote.entered_commit.is_set() and ref.path not in remote.docs
        remote.allow_commit.set()
        cache._flush_timeout = 5
        with store.atomic():
            store.raw_put(ref, {"value": "confirmed"})
        assert remote.docs[ref.path] == {"value": "confirmed"}
        ref.delete()
        assert ref.path not in remote.docs
        ref.set({"value": "direct"})
        assert remote.docs[ref.path] == {"value": "direct"}
    finally:
        remote.allow_commit.set()
        store.close()
        cache.close()


def test_fenced_standby_loads_code_and_history_on_demand():
    remote = PausedFirestore()
    remote.docs["writeback_games/current"] = {"body_chunks": 1}
    remote.docs["writeback_games/current/body/000000"] = {"text": "old"}
    remote.docs["writeback_game_versions/older"] = {"version": 1}
    cache = WriteBackFirestore(remote)
    try:
        cache.pause_writes()
        cache.warm_namespace("writeback", "retired/run/matches")
        assert "writeback_game_versions" not in cache._complete_documents
        assert "writeback_games/current/body" not in cache._complete_documents
        remote.docs["writeback_games/current/body/000000"] = {"text": "new"}
        cache.reconcile_indexes(["writeback_games/current/body/000000"])
        cache.activate_writes()
        header = cache.collection("writeback_games").document("current")
        assert header.get().to_dict() == {"body_chunks": 1}
        assert header.collection("body").document("000000").get().to_dict() == {"text": "new"}
        assert cache.collection("writeback_game_versions").document("older").get().to_dict() == {"version": 1}
    finally:
        cache.close()
