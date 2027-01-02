"""On-demand Firestore storage, schema 1, in an explicitly isolated namespace.

Service operations run in a unit of work with atomic writes. Normal Firestore
transactions use versioned reads. The RAM-first adapter loads authoritative keys
at startup and acknowledges writes before its background worker flushes them.
Nontransactional reads also use the stale-while-revalidate cache in read_cache.py.
"""

import contextlib
import copy
import datetime as dt
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from dataclasses import replace
from itertools import islice

from google.api_core.exceptions import Aborted, AlreadyExists, FailedPrecondition
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from pydantic import TypeAdapter
from pydantic_core import to_jsonable_python

from game_platform import leaderboards, live_updates
from game_platform.game_codes import choose_game_code
from game_platform.models import (
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    Game,
    GameTestSeeds,
    GameVersionError,
    without_game_credentials,
    import_package_from_legacy_workflow,
    Invite,
    Match,
    Move,
    Feedback,
    User,
    TokenMovement,
    PlayerStats,
    DailyChallengeProgress,
    DailySeedAttempt,
    DailySeedDay,
    DailySeedResult,
    DailySeedStreak,
    WebPushSubscription,
    Translation,
    GameVote,
    GameVoteTotals,
)
from game_platform.move_history import MoveHistory
from game_platform.store import ANALYTICS_KINDS, analytics_query, analytics_row, record_match_deletion
from game_platform.observability import timed_external
from game_platform.scaling_library import LibraryEntry
from game_platform.paging import Page, decode_cursor, encode_cursor, page_size
from game_platform.read_cache import REFRESH_SECONDS, ReadCache, paced_rows, pause_refresh, refreshing
from game_platform.translation_bundle import TranslationMemory
from game_platform import user_entity_index

TYPES = {
    "translations": Translation,
    "libraries": LibraryEntry,
    "experiments": Experiment,
    "experiment_assignments": ExperimentAssignment,
    "experiment_events": ExperimentEvent,
    "users": User,
    "game_versions": Game,
    "games": Game,
    "matches": Match,
    "invites": Invite,
    "push_subscriptions": WebPushSubscription,
    "game_version_errors": GameVersionError,
    "game_test_seeds": GameTestSeeds,
    "feedback": Feedback,
    "player_stats": PlayerStats,
    "daily_challenge_progress": DailyChallengeProgress,
    "daily_seed_days": DailySeedDay,
    "daily_seed_attempts": DailySeedAttempt,
    "daily_seed_results": DailySeedResult,
    "daily_seed_streaks": DailySeedStreak,
}
INTERNAL_COLLECTIONS = ANALYTICS_KINDS | frozenset(
    {
        "meta",
        "translation_bundles",
        "counters",
        "identities",
        "user_codes",
        "game_codes",
        "retired_match_codes",
        "endpoints",
        "requests",
        "verifications",
        "verification_limits",
        "jobs",
        "failed_jobs",
        "outbox",
        "push_receipts",
        "cleanup",
        "matchmaking",
        "migration",
        "seed_runs",
        "token_ledger",
        "token_ledger_pending",
        "dashboard_runs",
        "game_votes",
        "game_vote_totals",
        "leaderboards",
        "weekly_players",
        "feedback_limits",
        "feedback_targets",
        "game_test_traces",
        "game_proposals",
        "game_server_bugs",
        "bug_reports",
        "bug_report_limits",
        "game_builds", "personal_agents", "storage_usage", "storage_candidates", "chat_media",
        "account_deletions",
        "account_deletion_fences",
        "match_deletion_fences",
        "messenger_rooms", "messenger_events", "messenger_receipts", "messenger_discovery",
        "address_book", "contact_notices",
        "tournaments", "tournament_games", "tournament_prizes", "tournament_gift_cards",
    }
)
COLLECTIONS = frozenset(TYPES) | INTERNAL_COLLECTIONS
ADAPTERS = {k: TypeAdapter(v) for k, v in TYPES.items()}
MOVE_ADAPTER = TypeAdapter(Move)
TOKEN_MOVEMENT_ADAPTER = TypeAdapter(TokenMovement)
logger = logging.getLogger(__name__)
SCHEMA = 1
LEGACY_LIMIT = 100
GAME_CATALOG_REFRESH_SECONDS = 180


def _read_refresh_seconds(cache_key):
    kind = cache_key[0]
    if kind == "legacy-match":
        # An updated match moves to the current membership format.
        return float("inf")
    if kind == "doc":
        parts = cache_key[1].split("/")
        if parts[-2].endswith("_game_versions") or (
            len(parts) >= 4 and parts[-2] == "body"
            and parts[-4].endswith(("_games", "_game_versions"))
        ):
            return GAME_CATALOG_REFRESH_SECONDS
        # Current game headers carry visibility. Keep their short refresh
        # interval so changes from other writers are picked up promptly.
    elif kind == "query" and cache_key[1] == "games":
        if ("published", "==", True) in cache_key[2]:
            return GAME_CATALOG_REFRESH_SECONDS
    return REFRESH_SECONDS


def _copy_game_metadata(game):
    # Game and GameRules are frozen; only these JSON fields contain mutable
    # containers. The native serializer clones those containers without Python
    # deepcopy traversal or another validation pass over the large source JSON.
    return replace(game, import_package=to_jsonable_python(game.import_package),
                   game_schemas=to_jsonable_python(game.game_schemas),
                   match_display=to_jsonable_python(game.match_display))


def key(value: str) -> str:
    # Always hash, so user-chosen IDs cannot escape collections or collide with
    # an encoding's reserved prefix. The original id remains in the record.
    return hashlib.sha256(value.encode()).hexdigest()


def conflict(message: str):
    from game_platform.service import ConflictError

    return ConflictError(message)


def retry_transaction(store, operation):
    """Retry a complete unit of work when Firestore aborts due to contention."""
    from game_platform.service import ConflictError

    retry_id = None
    for attempt in range(5):
        try:
            with store.atomic(retry_id=retry_id):
                return operation()
        except ConflictError as exc:
            if not isinstance(exc.__cause__, Aborted) or attempt == 4:
                raise
            retry_id = retry_id or getattr(exc, "transaction_id", None)
            time.sleep((0.02 * (2**attempt)) + secrets.randbelow(20) / 1000)


class _Operation:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        context = self.store.atomic()
        # A new object is needed for each nested enter, including other threads.
        stack = getattr(self.store._local, "contexts", [])
        entered = context.__enter__()
        stack.append(context)
        self.store._local.contexts = stack
        return entered

    def __exit__(self, *args):
        return self.store._local.contexts.pop().__exit__(*args)


class _CachedSnapshot:
    """A query result snapshot served from the read cache: the reference of
    the document plus its cached payload."""

    __slots__ = ("reference", "_data")

    def __init__(self, reference, data):
        self.reference = reference
        self._data = data

    @property
    def id(self):
        return self.reference.id

    @property
    def exists(self):
        return self._data is not None

    def to_dict(self):
        return copy.deepcopy(self._data)


class _BundleBackend:
    """Saves translation bundles (see translation_bundle.py) in this store's namespace."""

    def __init__(self, store, *, ignore_migrated_marker=False):
        self._store = store
        # The migration command reads the old rows even after it has marked them folded.
        self._ignore_marker = ignore_migrated_marker

    @property
    def _bundles(self):
        return self._store.collection("translation_bundles")

    def read_bundles(self):
        if refreshing():
            return self._bundle_pages()
        return [doc.to_dict() for doc in self._bundles.stream()]

    def _bundle_pages(self):
        # Finish the RPC before yielding or pausing. A chunk can be 600 KB.
        after = None
        while True:
            query = self._bundles.order_by("__name__").limit(4)
            if after is not None:
                pause_refresh(3)
                query = query.start_after({"__name__": after})
            page = list(query.stream())
            for doc in page:
                yield doc.to_dict()
            if len(page) < 4:
                return
            after = page[-1].reference

    def write_entries(self, locale, chunk, puts, deletes):
        from game_platform.translation_bundle import doc_id

        ref = self._bundles.document(doc_id(locale, chunk))
        # merge=True merges the entries map key by key: other entries are untouched, and
        # one write holds both the additions and the removals (DELETE_FIELD).
        entries = {**puts, **{h: firestore.DELETE_FIELD for h in deletes}}
        ref.set({"locale": locale, "chunk": chunk, "entries": entries}, merge=True)

    def read_legacy(self):
        marker = self._store.collection("meta").document("translations").get()
        if marker.exists and marker.to_dict().get("bundled") and not self._ignore_marker:
            return None
        rows = []
        for doc in self._store.collection("translations").stream():
            data = doc.to_dict()
            if data and not data.get("tombstone"):
                rows.append(ADAPTERS["translations"].validate_json(data["json"]))
        return rows

    def delete_legacy(self, locale, source_hash):
        # The old row is simply removed; nothing refers to it.
        self._store.ref("translations", json.dumps([locale, source_hash])).delete()


class QueryStore:
    scalable = True
    last_write_error = None

    def __init__(self, client, *, namespace: str, read_cache_bytes=None):
        if not namespace or not namespace.replace("_", "").replace("-", "").isalnum():
            raise ValueError("query store requires an explicit alphanumeric namespace")
        self.client = client
        self.namespace = namespace
        self._local = threading.local()
        self.operation_lock = _Operation(self)
        self.token_ledger_wake = None
        # Non-transactional reads are served by this stale-while-revalidate
        # cache (see read_cache.py); transactional reads always go through
        # their Firestore transaction.
        self._cache = ReadCache(max_bytes=read_cache_bytes, refresh_seconds_for_key=_read_refresh_seconds)
        self._public_game_payloads = ReadCache(
            max_bytes=64 * 1024 * 1024, refresh_seconds=GAME_CATALOG_REFRESH_SECONDS,
            copy_value=lambda value: value,
        )
        # Cache decoding by complete source JSON, after the ordinary document
        # read has established freshness. Values are copied on every hit.
        # Including source JSON in the value accounts for its key's memory too.
        self._game_metadata_cache = ReadCache(
            max_bytes=256 * 1024 * 1024, refresh_seconds=float('inf'),
            copy_value=lambda value: value)
        self._game_catalog_cache = ReadCache(
            max_bytes=128 * 1024 * 1024, refresh_seconds=GAME_CATALOG_REFRESH_SECONDS,
            copy_value=lambda value: value,
        )
        self._game_catalog_lock = threading.RLock()
        self._builder_revision = 0
        # Seeded at startup. Builder reads never refresh weekly activity or query Firestore.
        self._builder_games = None
        self._builder_changes = {}
        self.translation_memory = TranslationMemory(_BundleBackend(self))
        marker = self.collection("meta").document("schema").get()
        if not marker.exists or marker.to_dict().get("version") != SCHEMA:
            raise ValueError(
                "query store namespace is not initialized; run the migration/init command"
            )
        if getattr(client, "ram_first", False):
            client.warm_namespace(namespace, self._retired_matches_path())

    @classmethod
    def initialize(cls, client, *, namespace: str):
        if not namespace or not namespace.replace("_", "").replace("-", "").isalnum():
            raise ValueError("invalid namespace")
        marker = client.collection(namespace + "_meta").document("schema")
        try:
            marker.create({"version": SCHEMA})
            client.collection(namespace + "_meta").document("account_lookups").set(
                {"ready": True}
            )
        except AlreadyExists:
            if marker.get().to_dict().get("version") != SCHEMA:
                raise ValueError("incompatible schema")
        return cls(client, namespace=namespace)

    def collection(self, name):
        return self.client.collection(self.namespace + "_" + name)

    def ref(self, kind, identity):
        return self.collection(kind).document(key(identity))

    @contextlib.contextmanager
    def atomic(self, *, retry_id=None):
        if getattr(self._local, "uow", None) is not None:
            yield
            return
        tx = self.client.transaction()
        tx._begin(retry_id=retry_id)
        uow = {"tx": tx, "reads": {}, "writes": {}, "creates": set(), "after": []}
        self._local.uow = uow
        try:
            yield
            if len(uow["writes"]) > 450:
                raise conflict(
                    "operation is too large; use a resumable administrative job"
                )
            for ref, data in uow["writes"].values():
                if data is None:
                    tx.delete(ref)
                elif ref.path in uow["creates"]:
                    tx.create(ref, data)
                else:
                    tx.set(ref, data)
            if uow["writes"] or getattr(tx, "has_direct_writes", False):
                tx._commit()
            else:
                tx._rollback()
        except (Aborted, AlreadyExists, FailedPrecondition) as exc:
            error = conflict("concurrent update; reload and retry")
            error.transaction_id = tx.id
            if isinstance(exc, Aborted):
                # Firestore already aborted this transaction. Preserve its ID
                # for an explicitly retried semantic operation's place in line,
                # matching the SDK transactional wrapper.
                tx._clean_up()
            raise error from exc
        finally:
            try:
                if tx.in_progress:
                    tx._rollback()
            finally:
                self._local.uow = None
        for callback in uow["after"]:
            callback()
        if uow.get("live_changes"):
            self.live_updates.publish(uow["live_changes"])
        # A nested cleanup transaction may replace pages and counters written
        # above. Publish every original cache update before starting that work.
        if uow.get("storage_cleanup"):
            from game_platform.storage_quota import cleanup
            for owner, keep in uow["storage_cleanup"].items():
                cleanup(self, owner, keep)

    def _time_firestore(self):
        if getattr(self.client, "ram_first", False):
            # The adapter measures native RPCs after checking its RAM caches.
            return contextlib.nullcontext()
        return timed_external("firestore")

    def raw_get(self, ref):
        uow = getattr(self._local, "uow", None)
        if uow:
            if ref.path in uow["writes"]:
                return uow["writes"][ref.path][1]
            if ref.path not in uow["reads"]:
                with self._time_firestore():
                    uow["reads"][ref.path] = ref.get(transaction=uow["tx"]).to_dict()
            return uow["reads"][ref.path]
        if getattr(self.client, "ram_first", False):
            return self._read_doc(ref)
        return self._cache.get_or_fetch(("doc", ref.path), lambda: self._read_doc(ref))

    def _read_doc(self, ref):
        with self._time_firestore():
            return ref.get().to_dict()

    def raw_put(self, ref, data):
        if getattr(self._local, "uow", None) is None:
            with self.atomic():
                self.raw_put(ref, data)
            return
        kind = self._kind_for_path(ref.path)
        if kind in ("token_ledger", "funnel_events"):
            if data is None:
                raise ValueError("funnel events are insert-only" if kind == "funnel_events" else "token ledger is insert-only")
            previous = self.raw_get(ref)
            if previous is not None:
                if previous != data:
                    raise ValueError("funnel events are insert-only" if kind == "funnel_events" else "token ledger is insert-only")
                return
            self._local.uow["creates"].add(ref.path)
        if data is not None:
            if "/referral_nodes/" in ref.path:
                self.assert_account_write_allowed([data.get("id"), data.get("parent_id")])
            if kind in ("jobs", "failed_jobs", "requests", "outbox", "push_receipts", "matchmaking"):
                self.assert_account_write_allowed(
                    [data.get("user_id")], match_id=data.get("match_id"))
            elif kind in ("address_book", "contact_notices"):
                self.assert_account_write_allowed([data.get("owner")])
            elif kind in ("feedback", "bug_reports"):
                self.assert_account_write_allowed([data.get("reporter_user_id")])
        previous = self.raw_get(ref)  # Includes absent documents in the transaction read set.
        self._local.uow["writes"][ref.path] = (ref, data)
        if kind in user_entity_index.INDEXES and ref.path.count("/") == 1:
            user_entity_index.update(self, kind, ref.id, previous, data)
        if kind == "tournaments":
            from game_platform.tournament import update_memberships

            update_memberships(self, ref, previous, data)
        # Write through to the read cache only once the transaction commits
        # (the unit of work runs its after-callbacks solely on success), and
        # drop cached query results for the written document's kind: a cached
        # list cannot be patched precisely, so it is refetched on next use.
        self._local.uow["after"].append(
            lambda path=ref.path, data=data: self._cache_committed(path, data)
        )

    def clear_cache(self):
        """Drop every cached read; the next read of each record refetches
        from Firestore. Used by callers that invalidate cached state
        end-to-end (the live demo's epoch invalidation)."""
        self._cache.clear()
        self._game_metadata_cache.clear()
        self._public_game_payloads.clear()
        self._invalidate_game_catalog()

    def clear_query_results(self):
        self._cache.clear()

    def _invalidate_game_catalog(self):
        with self._game_catalog_lock:
            self._game_catalog_cache.clear()
            self._builder_revision += 1
            self._builder_games = None
            self._builder_changes.clear()

    def _remove_game_from_catalog(self, document_id):
        def remove(catalog):
            # Firestore document IDs are hashes, including for hard deletes
            # and tombstones that no longer carry the original game ID.
            game_id = next((game_id for game_id in catalog.games
                            if key(game_id) == document_id), None)
            return catalog.without_game(game_id) if game_id is not None else catalog

        with self._game_catalog_lock:
            self._game_catalog_cache.update_if_present("catalog", remove)

    def _cache_committed(self, path, data):
        if not getattr(self.client, "ram_first", False):
            self._cache.put(("doc", path), data)
        kind = self._kind_for_path(path)
        # Ordinary publications/edits may appear in the shared public catalog
        # on its next background refresh. Clearing it for every game write
        # makes all carousel requests wait on another full Firestore reload.
        # Visibility removals patch only that game out of the warm catalog.
        # Keep every other game available, even while a refresh is in flight.
        game_header = kind == "games" and path.split("/")[-2] == self.namespace + "_games"
        if game_header:
            with self._game_catalog_lock:
                # After-commit callbacks can arrive out of order. In RAM
                # mode take the current local header, so a late callback
                # cannot restore an older publication in the snapshot.
                if getattr(self.client, "ram_first", False):
                    data = self._read_doc(self.collection("games").document(path.rsplit("/", 1)[-1]))
                self._builder_revision += 1
                if self._builder_games is not None:
                    self._builder_changes[path.rsplit("/", 1)[-1]] = data
        visibility_removed = game_header and (
            data is None or data.get("tombstone") or data.get("deleted")
            or not data.get("published", False)
        )
        if visibility_removed:
            self._remove_game_from_catalog(path.rsplit("/", 1)[-1])
        if kind in ("games", "game_versions") and path.split("/")[-2] == "body":
            return  # Body writes do not change list membership or cursors.
        if kind is None:
            self._cache.drop_where(lambda k: k[0] == "query")
        else:
            self._cache.drop_where(lambda k: k[0] == "query" and k[1] == kind)
        if visibility_removed:
            self._public_game_payloads.clear()
        elif game_header:
            self._public_game_payloads.drop_where(lambda k: k[0].startswith(("catalog-", "game-detail"))
                                                  or k[0] in ("game-version", "game-version-batch", "i18n-game-version"))
        elif kind == "game_versions":
            self._public_game_payloads.drop_where(
                lambda k: k[0] in ("game-version", "game-version-batch") or k[0] == "i18n-game-version")

    def _kind_for_path(self, path):
        prefix = self.namespace + "_"
        for segment in path.split("/"):
            if segment.startswith(prefix) and segment[len(prefix) :] in COLLECTIONS:
                return segment[len(prefix) :]
        return None

    def close(self):
        self.translation_memory.close()
        self._cache.close()
        self._game_metadata_cache.close()
        self._public_game_payloads.close()
        self._game_catalog_cache.close()

    def public_game_payload(self, key, fetch):
        """Shared serialized game data whose result never depends on the caller."""
        return self._public_game_payloads.get_or_fetch(key, fetch)

    def seed_game_catalog(self, catalog, *, builder_games=None):
        with self._game_catalog_lock:
            self._game_catalog_cache.put("catalog", catalog)
            self._builder_revision += 1
            self._builder_games = catalog.games if builder_games is None else builder_games
            self._builder_changes.clear()

    def builder_games(self):
        """Apply committed header changes to the warm snapshot, without any database reads."""
        from game_platform.agent_reference import project_games
        from game_platform.game_catalog import GameCatalog

        with self._game_catalog_lock:
            if self._builder_games is None:
                raise RuntimeError("The public game catalog has not been warmed.")
            if self._builder_changes:
                # Drop the old entry even on a hard delete, which has only a hashed key.
                games = {id: game for id, game in self._builder_games.items()
                         if key(id) not in self._builder_changes}
                changed = [self._decode("games", data, None, detail=False)
                           for data in self._builder_changes.values()
                           if data and not data.get("tombstone") and data.get("published") and not data.get("deleted")]
                if changed:
                    games.update(project_games(changed, GameCatalog.build(changed)))
                self._builder_games = games
                self._builder_changes.clear()
            return self._builder_games

    def resident_public_games(self) -> list[Game] | None:
        """Read-only public headers for carousel and language refreshes.

        The RAM-first writer owns the entire games collection. Its prepared
        snapshot includes authored translations and builder_games applies
        committed edits, including removals, by replacing the snapshot.
        Other clients still need to discover writes from other processes.
        """
        if not getattr(self.client, "ram_first", False) or getattr(self._local, "uow", None) is not None:
            return None
        with self._game_catalog_lock:
            if self._builder_games is None:
                return None
            return list(self.builder_games().values())

    def seed_legacy_catalog(self, payload):
        self._public_game_payloads.put(("catalog-list", ()), payload)

    def seed_language_bundle(self, locale, payload, *, refresh_on_read):
        self._public_game_payloads.put(("i18n-bundle", locale), payload, stale=refresh_on_read)

    def _retired_matches_path(self):
        from game_platform.legacy_games import RUN_ID

        return self.ref("migration", RUN_ID).path + "/matches"

    def client_match_id_was_deleted(self, match_id):
        if getattr(self.client, "ram_first", False):
            if self._registered_key_exists("match_deletion_fences", match_id):
                return True
            retired = self.client.collection(self._retired_matches_path())
            if self._key_exists(retired.document(key(match_id))):
                return True
        row = self.raw_get(self.ref("matches", match_id))
        return bool(row and row.get("tombstone"))

    def get_analytics(self, kind, identity):
        analytics_query(kind)
        return copy.deepcopy(self.raw_get(self.ref(kind, identity)))

    def put_analytics(self, kind, identity, row):
        row = analytics_row(kind, identity, row)
        with self.atomic():
            self.raw_put(self.ref(kind, identity), row)

    def page_analytics(self, kind, *, filters=(), limit=50, cursor=None, scope=None):
        analytics_query(kind, filters)
        page_size(limit)
        query_scope = [self.namespace, kind, list(filters), scope]
        after = decode_cursor(query_scope, cursor)
        docs = self._query(kind, filters, limit=limit + 1, after=after)
        return Page([copy.deepcopy(doc.to_dict()) for doc in docs[:limit]],
                    encode_cursor(query_scope, docs[limit - 1].id) if len(docs) > limit else None)

    def list_analytics(self, kind, *, filters=()):
        rows, cursor = [], None
        while True:
            page = self.page_analytics(kind, filters=filters, limit=100, cursor=cursor)
            rows.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                return rows

    def put_experiment(self, experiment):
        self._put("experiments", experiment.id, experiment)

    # Translations are kept in memory, loaded from one document per language (see
    # translation_bundle.py): a lookup never reads the database, and none of these
    # methods uses a transaction.
    def get_translations(self, locale, source_hashes):
        return self.translation_memory.get(locale, source_hashes)

    def put_translations(self, translations):
        translations = list(translations)
        self.translation_memory.put(translations)
        locales = {translation.locale for translation in translations}
        self._public_game_payloads.drop_where(lambda k: k[0].startswith("i18n-") and k[1] in locales)

    def delete_translation(self, locale, source_hash):
        self.translation_memory.delete(locale, source_hash)
        self._public_game_payloads.drop_where(lambda k: k[0].startswith("i18n-") and k[1] == locale)

    def user_revision(self, user_id: str) -> int:
        """Fence a history scan with fresh reads, including its committing transaction."""
        ref = self.ref("users", user_id)
        row = self.raw_get(ref) if getattr(self._local, "uow", None) is not None else self._read_doc(ref)
        return (row or {}).get("revision", 0)

    def iter_played_game_activity(self, user_id):
        for row in self.iter_started_match_headers(user_id, fresh=True):
            # The deletion index also retains people who left the lobby before
            # play and old account IDs after a transfer. A bot-only tournament
            # also keeps a custodial owner who never took a seat.
            if row.get("community_match") or not (
                (row["owner_user_id"] == user_id and not row.get("tournament_bots"))
                or any(seat.get("user_id") == user_id for seat in row["seats"])
                or any(timeout["user_id"] == user_id for timeout in row.get("timeouts", ()))
                or row.get("tournament_bots") and user_id in row.get("removed_user_ids", ())
            ):
                continue
            yield row["id"], row["game_id"], dt.datetime.fromisoformat(row["updated_at"])

    def iter_started_match_headers(self, user_id, *, fresh=False):
        """Read one account's legacy match headers in bounded batches."""
        for field in ("participants", "historical_participants"):
            after = None
            while True:
                filters = [(field, "array_contains", user_id)]
                docs = (self._run_query("matches", filters, limit=100, after=after, transaction=None)
                        if fresh else self._query("matches", filters, limit=100, after=after))
                for doc in docs:
                    data = doc.to_dict()
                    # Current participants were visited in the first pass.
                    if not data or data.get("tombstone") or (
                        field == "historical_participants" and user_id in data.get("participants", ())
                    ):
                        continue
                    row = json.loads(data["json"])
                    if row["status"] == "ongoing" or (
                        row["status"] == "over" and (
                            data.get("move_count", 0) or row.get("initial_state") is not None
                            or row.get("initial_turn_player_indices") is not None
                            or row.get("end_reason") == "finished"
                        )
                    ):
                        yield row
                if len(docs) < 100:
                    break
                after = docs[-1].id

    def list_translations(self, locale=None):
        return sorted(
            self.translation_memory.list(locale),
            key=lambda row: (row.locale, row.source_hash),
        )

    def list_experiments(self):
        return self._list("experiments")

    def put_experiment_assignment(self, assignment):
        self._put(
            "experiment_assignments",
            json.dumps([assignment.user_id, assignment.experiment_id]),
            assignment,
        )

    def get_experiment_assignment(self, *, user_id, experiment_id):
        return self._get("experiment_assignments", json.dumps([user_id, experiment_id]))

    def list_experiment_assignments(self):
        return self._list("experiment_assignments")

    def delete_experiment_assignment(self, *, user_id, experiment_id):
        self._delete("experiment_assignments", json.dumps([user_id, experiment_id]))

    def put_experiment_event(self, event):
        self._put("experiment_events", event.id, event)

    def list_experiment_events(self):
        return self._list("experiment_events")

    def delete_experiment_event(self, event_id):
        self._delete("experiment_events", event_id)

    def experiment_signups(self, user_ids, experiment_id):
        return [
            event
            for uid in user_ids
            for event in self._list(
                "experiment_events",
                [
                    ("user_id", "==", uid),
                    ("experiment_id", "==", experiment_id),
                    ("kind", "==", "signup"),
                ],
            )
        ]

    # Feedback. Sending one reads the caller, their daily-limit document, the target and
    # the target's counters in one batch, then writes the feedback, the limit document
    # and the counters in one commit: no queries. A feedback document's name starts with
    # its inverted update time, so the admin listing is one query, newest first.

    @staticmethod
    def _feedback_doc(feedback):
        millis = int(feedback.updated_at.timestamp() * 1000)
        return f"{10**13 - millis:013d}_{key(feedback.id)[:24]}"

    def _feedback_target_ref(self, target_type, target_id):
        return self.ref("feedback_targets", json.dumps([target_type, target_id]))

    def _get_all(self, refs):
        """Reads every ref in [refs] in one batched round trip (inside atomic)."""
        uow = self._local.uow
        missing = {
            ref.path: ref
            for ref in refs
            if ref.path not in uow["writes"] and ref.path not in uow["reads"]
        }
        if missing:
            with self._time_firestore():
                for snapshot in self.client.get_all(
                    list(missing.values()), transaction=uow["tx"]
                ):
                    uow["reads"][snapshot.reference.path] = snapshot.to_dict()
            for path in missing:
                uow["reads"].setdefault(path, None)
        return [self.raw_get(ref) for ref in refs]

    def feedback_inputs(self, caller_id, target_type, target_id):
        """(caller, target record, the caller's feedback in their limit document, the
        target's counters), read in one batch. Call inside atomic."""
        collection = {"user": "users", "game": "games", "match": "matches"}.get(target_type)
        refs = [
            self.ref("users", caller_id),
            self.ref("feedback_limits", caller_id),
            self._feedback_target_ref(target_type, target_id),
        ]
        if collection and target_id:
            refs.append(self.ref(collection, target_id))
        caller, limits, stats, *target = self._get_all(refs)
        record = (
            self._decode(collection, target[0], refs[3], detail=False) if target else None
        )
        return (
            self._decode("users", caller, refs[0]),
            record,
            (limits or {}).get("entries", []),
            stats,
        )

    def save_feedback(self, feedback, *, entries, replaced_doc=None, new=True):
        """Writes [feedback], the caller's limit document with [entries] (the feedback
        they sent in the last 24 hours, this one included) and, when [new], the target's
        counters. [replaced_doc] is the document of the message it replaces."""
        uow = self._local.uow
        doc = self._feedback_doc(feedback)
        if replaced_doc and replaced_doc != doc:
            old = self.collection("feedback").document(replaced_doc)
            uow["writes"][old.path] = (old, None)
            uow["after"].append(lambda path=old.path: self._cache_committed(path, None))
        ref = self.collection("feedback").document(doc)
        # A fresh, unique name: nothing to read first.
        data = self._feedback_data(feedback)
        uow["writes"][ref.path] = (ref, data)
        # Staging directly avoids extra reads, but still needs the usual
        # post-commit cache update and query invalidation (including repeats).
        uow["after"].append(lambda path=ref.path, data=data: self._cache_committed(path, data))
        self.raw_put(
            self.ref("feedback_limits", feedback.reporter_user_id),
            {"entries": [{**entry, "doc": entry.get("doc") or doc} for entry in entries]},
        )
        if new:
            self._count_feedback(feedback)
        return doc

    def _feedback_data(self, feedback):
        return {
            "json": ADAPTERS["feedback"].dump_json(feedback).decode(),
            **{
                name: getattr(feedback, name)
                for name in ("id", "kind", "target_type", "target_id", "status", "reporter_user_id")
            },
        }

    def _count_feedback(self, feedback):
        ref = self._feedback_target_ref(feedback.target_type, feedback.target_id)
        stats = dict(self.raw_get(ref) or {"bug": 0, "suggestion": 0, "problem": 0})
        stats.update(
            target_type=feedback.target_type,
            target_id=feedback.target_id,
            target_name=feedback.target_name or stats.get("target_name", ""),
        )
        stats[feedback.kind] = stats.get(feedback.kind, 0) + 1
        if feedback.kind == "problem":
            stats["last_reported_at"] = feedback.created_at
        self.raw_put(ref, stats)

    # Weekly players: one bounded document per game. Ranking reads them all in
    # pages ordered by document id (at most one per game), so no index is needed.

    def get_weekly_players(self, game_id):
        data = self.raw_get(self.ref("weekly_players", game_id)) or {}
        return dict(data.get("days", {}))

    def put_weekly_players(self, game_id, days):
        with self.atomic():
            self.raw_put(self.ref("weekly_players", game_id), {"game_id": game_id, "days": days})

    def list_weekly_players(self):
        games, after = {}, None
        while True:
            if after:
                pause_refresh(1)
            docs = self._query("weekly_players", limit=LEGACY_LIMIT, after=after)
            for doc in docs:
                if data := doc.to_dict():
                    games[data["game_id"]] = data.get("days", {})
            if len(docs) < LEGACY_LIMIT:
                return games
            after = docs[-1].id

    # Leaderboards: one bounded document per game, so showing one is a single read
    # and needs no new index.

    def get_leaderboard(self, game_id):
        data = self.raw_get(self.ref("leaderboards", game_id)) or {}
        return [dict(row) for row in data.get("entries", [])]

    def put_leaderboard(self, game_id, entries):
        with self.atomic():
            self.raw_put(self.ref("leaderboards", game_id), {"game_id": game_id, "entries": entries})

    # Game votes: one document per account and game, and one totals document per game
    # written together so the totals never need recounting.

    def _game_vote_ref(self, game_id, user_id):
        return self.ref("game_votes", json.dumps([game_id, user_id]))

    @staticmethod
    def _game_vote_totals_of(game_id, data):
        data = data or {}
        return GameVoteTotals(game_id=game_id, up=int(data.get("up", 0)), down=int(data.get("down", 0)))

    @staticmethod
    def _game_vote_of(data):
        return GameVote(**{name: data.get(name) for name in (
            "game_id", "user_id", "vote", "match_id", "created_at", "updated_at")},
            comment=data.get("comment") or "", comment_at=data.get("comment_at"),
            player_name=data.get("player_name") or "")

    def get_game_vote(self, game_id, user_id):
        """The caller's vote and the game's totals in one batched read."""
        refs = [self._game_vote_ref(game_id, user_id), self.ref("game_vote_totals", game_id)]
        if getattr(self._local, "uow", None) is not None:
            vote, totals = self._get_all(refs)
        else:
            fetched = self._prefetch_refs(refs)
            vote, totals = (fetched.get(("doc", ref.path)) for ref in refs)
        return (self._game_vote_of(vote) if vote else None), self._game_vote_totals_of(game_id, totals)

    def put_game_vote(self, vote, totals, *, replaces_user_id=None):
        with self.atomic():
            if replaces_user_id:
                self.raw_put(self._game_vote_ref(vote.game_id, replaces_user_id), None)
            self.raw_put(self._game_vote_ref(vote.game_id, vote.user_id), {
                "game_id": vote.game_id, "user_id": vote.user_id, "vote": vote.vote,
                "match_id": vote.match_id, "comment": vote.comment, "comment_at": vote.comment_at,
                "player_name": vote.player_name, "created_at": vote.created_at, "updated_at": vote.updated_at,
            })
            self.raw_put(self.ref("game_vote_totals", totals.game_id),
                         {"game_id": totals.game_id, "up": totals.up, "down": totals.down})

    def game_vote_totals(self, game_ids):
        """Totals for a page of game cards, in one batched (cached) read."""
        refs = {game_id: self.ref("game_vote_totals", game_id) for game_id in dict.fromkeys(game_ids)}
        if not refs:
            return {}
        if getattr(self._local, "uow", None) is not None:
            rows = dict(zip(refs, self._get_all(list(refs.values()))))
        else:
            fetched = self._prefetch_refs(list(refs.values()))
            rows = {game_id: fetched.get(("doc", ref.path)) for game_id, ref in refs.items()}
        return {game_id: self._game_vote_totals_of(game_id, data) for game_id, data in rows.items() if data}

    def list_game_vote_totals(self):
        """Every game's totals (admin only): bounded pages of one small document per game."""
        totals, after = [], None
        while True:
            docs = self._query("game_vote_totals", limit=LEGACY_LIMIT, after=after)
            totals.extend(self._game_vote_totals_of(data["game_id"], data)
                          for doc in docs if (data := doc.to_dict()))
            if len(docs) < LEGACY_LIMIT:
                return totals
            after = docs[-1].id

    def list_game_votes(self, game_id):
        return self._game_votes_by("game_id", game_id)

    def list_user_game_votes(self, user_id):
        return self._game_votes_by("user_id", user_id)

    def _game_votes_by(self, field, value):
        votes, after = [], None
        while True:
            docs = self._query("game_votes", [(field, "==", value)], limit=LEGACY_LIMIT, after=after)
            votes.extend(self._game_vote_of(data) for doc in docs if (data := doc.to_dict()))
            if len(docs) < LEGACY_LIMIT:
                return votes
            after = docs[-1].id

    def put_feedback(self, feedback):
        """Saves one feedback message and counts it (used when migrating data)."""
        with self.atomic():
            ref = self.collection("feedback").document(self._feedback_doc(feedback))
            self.raw_put(ref, self._feedback_data(feedback))
            self._count_feedback(feedback)

    def set_feedback_status(self, feedback_id, *, status, changed_by, at):
        """Changes one feedback's status (recording who and when) and returns it, or None
        if there's no such feedback: one query by id inside the transaction, one write."""
        with self.atomic():
            docs = self._query("feedback", [("id", "==", feedback_id)], limit=1)
            if not docs:
                return None
            doc = docs[0]
            data = doc.to_dict()
            # The query already read it: count it in the transaction's reads, so the
            # write doesn't read it again.
            self._local.uow["reads"].setdefault(doc.reference.path, data)
            feedback = self._decode("feedback", data, doc.reference)
            if feedback is None:
                return None
            feedback = replace(
                feedback, status=status, status_changed_by=changed_by, status_changed_at=at
            )
            self.raw_put(doc.reference, self._feedback_data(feedback))
        return feedback

    def list_feedback(self):
        """Legacy bounded listing; the admin listing uses [feedback_page]."""
        return self._list("feedback")

    def feedback_page(self, *, filters=(), limit):
        """The newest [limit] feedback messages matching [filters], in one query."""
        return [
            record
            for doc in self._query("feedback", filters, limit=limit)
            if (record := self._decode("feedback", doc.to_dict(), doc.reference)) is not None
        ]

    def most_reported(self, *, limit=20):
        """The [limit] targets with the most "problem" feedback, in one query."""
        query = (
            self.collection("feedback_targets")
            .order_by("problem", direction="DESCENDING")
            .limit(limit)
        )
        with self._time_firestore():
            return [doc.to_dict() for doc in query.stream()]

    def flush(self):
        if flush := getattr(self.client, "flush", None):
            flush()

    def _query(self, kind, filters=(), *, limit=101, after=None):
        uow = getattr(self._local, "uow", None)
        if uow is not None:
            return self._run_query(
                kind, filters, limit=limit, after=after, transaction=uow["tx"]
            )
        try:
            cache_key = ("query", kind, tuple(filters), limit, after)
            hash(cache_key)
        except TypeError:
            return self._run_query(
                kind, filters, limit=limit, after=after, transaction=None
            )
        rows = self._cache.get_or_fetch(
            cache_key,
            lambda: [
                (doc.id, doc.to_dict())
                for doc in self._run_query(
                    kind, filters, limit=limit, after=after, transaction=None
                )
            ],
        )
        collection = self.collection(kind)
        return [
            _CachedSnapshot(collection.document(doc_id), data)
            for doc_id, data in rows
        ]

    def _run_query(self, kind, filters, *, limit, after, transaction):
        query = self.collection(kind)
        for field, op, value in filters:
            query = query.where(filter=FieldFilter(field, op, value))
        query = query.order_by("__name__")
        if after:
            query = query.start_after(
                {"__name__": self.collection(kind).document(after)}
            )
        with self._time_firestore():
            return list(query.limit(limit).stream(transaction=transaction))

    def page(self, kind, *, filters=(), limit=50, cursor=None, scope=None):
        page_size(limit)
        query_scope = [self.namespace, kind, list(filters), scope]
        after = decode_cursor(query_scope, cursor)
        if kind == "translations":
            rows = [
                row
                for row in self.list_translations(
                    next((value for field, _, value in filters if field == "locale"), None)
                )
                if f"{row.locale}@{row.source_hash}" > (after or "")
            ]
            return Page(
                rows[:limit],
                encode_cursor(query_scope, f"{rows[limit - 1].locale}@{rows[limit - 1].source_hash}")
                if len(rows) > limit
                else None,
            )
        docs = None
        index = user_entity_index.INDEXES.get(kind)
        if index is not None and isinstance(scope, str):
            expected = index.user_filters(scope)
            if list(filters) == expected:
                docs = self._user_indexed_docs(kind, scope, limit=limit + 1, after=after)
            elif kind == "matches" and filters and list(filters[:1]) == expected:
                by_field = {field: value for field, op, value in filters[1:]
                            if op == "==" and field in ("status", "game_id")}
                if len(by_field) == len(filters) - 1:
                    docs = self._user_indexed_docs(kind, scope, limit=limit + 1, after=after, **by_field)
        if docs is None:
            docs = self._query(kind, filters, limit=limit + 1, after=after)
        items = [
            self._decode(kind, doc.to_dict(), doc.reference, detail=False)
            for doc in docs[:limit]
        ]
        return Page(
            [x for x in items if x is not None],
            encode_cursor(query_scope, docs[limit - 1].id) if len(docs) > limit else None,
        )

    def _collect(self, kind, filters, docs, *, detail=True, seen=None):
        """Decoded records for [docs], with this unit of work's staged writes
        merged in. [seen], when given, holds the document paths already emitted
        (paged reads) or staged (their committed version must not reappear)."""
        rows = {}
        for doc in docs:
            if seen is not None:
                if doc.reference.path in seen:
                    continue
                seen.add(doc.reference.path)
            rows[doc.reference.path] = (doc.reference, doc.to_dict())
        uow = getattr(self._local, "uow", None)
        if uow:
            prefix = self.collection(kind).id + "/"
            for path, (ref, data) in uow["writes"].items():
                if not path.startswith(prefix) or "/" in path[len(prefix) :]:
                    continue
                if seen is not None:
                    if path in seen:
                        continue
                    seen.add(path)
                rows.pop(path, None)
                if data and all(
                    data.get(field) == value
                    if op == "=="
                    else value in (data.get(field) or [])
                    for field, op, value in filters
                ):
                    rows[path] = (ref, data)
        return [
            record
            for ref, data in rows.values()
            if (record := self._decode(kind, data, ref, detail=detail)) is not None
        ]

    def _list(self, kind, filters=()):
        """At most LEGACY_LIMIT records: a safety rail for callers that have not
        moved to bounded reads. Callers that legitimately need every match use
        _list_all."""
        docs = self._query(kind, filters, limit=LEGACY_LIMIT + 1)
        if len(docs) > LEGACY_LIMIT:
            raise conflict(
                "result exceeds 100 records; use the paginated API or an administrative job"
            )
        rows = self._collect(kind, filters, docs)
        if len(rows) > LEGACY_LIMIT:
            raise conflict(
                "result exceeds 100 records; use the paginated API or an administrative job"
            )
        return rows

    def _list_all(self, kind, filters=(), *, detail=True, fresh=False):
        """Every matching record, read in bounded pages: each Firestore query
        fetches at most LEGACY_LIMIT documents, so the store never streams a
        whole collection in one read. The decoded result is the caller's own
        payload (a catalog, one user's matches), not a dataset snapshot."""
        records = []
        seen: set[str] = set()
        after = None
        while True:
            if after and kind == "games" and getattr(self._local, "uow", None) is None:
                pause_refresh(4)
            if fresh:
                docs = self._run_query(
                    kind, filters, limit=LEGACY_LIMIT, after=after, transaction=None
                )
            else:
                docs = self._query(kind, filters, limit=LEGACY_LIMIT, after=after)
            records.extend(
                self._collect(kind, filters, docs, detail=detail, seen=seen)
            )
            if len(docs) < LEGACY_LIMIT:
                return records
            after = docs[-1].id

    def _decode(self, kind, data, ref, *, detail=True, summary=False):
        if data is None or data.get("tombstone"):
            return None
        if kind in ("games", "game_versions"):
            record = _copy_game_metadata(self._game_metadata(kind, data))
        else:
            record = ADAPTERS[kind].validate_json(data["json"])
        if kind in ("games", "game_versions") and detail:
            chunks = data.get("body_chunks", 0)
            body = "".join(
                self.raw_get(ref.collection("body").document(f"{i:06}"))["text"]
                for i in range(chunks)
            )
            if body:
                record = replace(record, **json.loads(body))
        if kind == "matches":
            if summary:
                # Match cards use the stored move count and outcome. Expanding
                # the save would rebuild every past board just to discard it.
                record = replace(record, single_player_state=None, single_player_state_compressed=None)
            if record.single_player_state_compressed is not None:
                from game_platform.single_player import decode_save
                record = replace(record, single_player_state=decode_save(record.single_player_state_compressed),
                                 single_player_state_compressed=None)
            if record.single_player_state is not None:
                from game_platform.single_player import save_moves
                snapshot = record.single_player_state
                return replace(record, state=snapshot.get("logicState"),
                               initial_state=snapshot.get("initialState"),
                               single_player_state=snapshot,
                               moves=save_moves(snapshot, record.owner_user_id, record.created_at))
            count = data.get("move_count", 0)
            record = replace(
                record,
                moves=MoveHistory(count, lambda a, b: self._read_moves(ref, a, b),
                                  last_move_player_index=data.get("last_move_player_index")),
            )
        return record

    def _game_metadata(self, kind, data):
        """Read-only cached metadata with any current carousel overrides applied."""
        _, game = self._cached_game_metadata(kind, data)
        if kind == "games" and (placement := data.get("carousel_placement")):
            return replace(game, category=placement["category"],
                           popularity_score=placement["popularity_score"],
                           home_category_while_new=placement["home_category_while_new"])
        return game

    def _cached_game_metadata(self, kind, data):
        raw = data["json"]
        return self._game_metadata_cache.get_or_fetch(
            (kind, raw), lambda: (raw, self._decode_game_metadata(kind, raw)))

    def _decode_game_metadata(self, kind, raw):
        record = ADAPTERS[kind].validate_json(raw)
        # Old Builder records convert to import packages without rereading code.
        if record.import_package is None:
            legacy = json.loads(raw).get('builder_workflow')
            if legacy:
                record = replace(record, import_package=import_package_from_legacy_workflow(legacy))
        if record.import_package:
            normalized = without_game_credentials(record.import_package)
            if normalized is not record.import_package:
                record = replace(record, import_package=normalized)
        return record

    def _get(self, kind, identity, *, detail=True):
        ref = self.ref(kind, identity)
        return self._decode(kind, self.raw_get(ref), ref, detail=detail)

    def _put(self, kind, identity, record, **fields):
        with self.atomic():
            if kind in ("libraries", "experiment_assignments", "experiment_events"):
                self.assert_account_write_allowed([record.user_id])
            ref = self.ref(kind, identity)
            old = self.raw_get(ref)
            if kind in ("games", "game_versions"):
                # Attribution belongs to the current header. A stale content
                # write must never undo a merge or restore a deleted creator.
                if kind == "game_versions":
                    record = replace(record, creator_user_id=None)
                elif old and not old.get("tombstone"):
                    _, current = self._cached_game_metadata(kind, old)
                    record = replace(record, creator_user_id=current.creator_user_id,
                                     game_code=current.game_code or record.game_code)
                body = json.dumps(
                    {"code": record.code, "server_code": record.server_code}
                )
                parts = [body[i : i + 180000] for i in range(0, len(body), 180000)]
                if len(parts) > 40:
                    raise ValueError("game code exceeds storage size limit")
                for i, part in enumerate(parts):
                    self.raw_put(
                        ref.collection("body").document(f"{i:06}"), {"text": part}
                    )
                for i in range(len(parts), (old or {}).get("body_chunks", 0)):
                    self.raw_put(ref.collection("body").document(f"{i:06}"), None)
                fields["body_chunks"] = len(parts)
                record = replace(record, code="", server_code=None)
            if kind == "matches" and record.single_player_state is not None:
                from game_platform.single_player import encode_save
                compressed = encode_save(record.single_player_state)
                if compressed is not None:
                    record = replace(record, single_player_state=None, single_player_state_compressed=compressed)
            payload = ADAPTERS[kind].dump_json(record).decode()
            if len(payload.encode()) > 800000:
                raise ValueError(
                    "record exceeds 800 KB; split growing content into child records"
                )
            metadata = {
                name: getattr(record, name)
                for name in (
                    "owner_user_id",
                    "user_id",
                    "game_id",
                    "game_version",
                    "match_kind",
                    "status",
                    "created_by_user_id",
                    "match_id",
                    "published",
                    "deleted",
                    "experiment_id",
                    "variant_id",
                    "kind",
                    "occurred_at",
                    "locale",
                )
                if hasattr(record, name)
            }
            data = {
                "json": payload,
                "revision": (old or {}).get("revision", 0) + 1,
                **metadata,
                **fields,
            }
            if kind == "games":
                import re

                def prefixes(text):
                    return {
                        word[:length]
                        for word in re.findall(r"\w+", text.casefold())
                        for length in range(2, min(len(word), 24) + 1)
                    }

                names = (record.name, *record.alternative_names, *record.hidden_alternative_names)
                name_tokens = prefixes(" ".join(names))
                description_tokens = sorted(prefixes(record.description) - name_tokens)[:1000]
                data["search_tokens"] = sorted(name_tokens.union(description_tokens))
            if kind == "users":
                for index in user_entity_index.INDEXES.values():
                    if not old or old.get("tombstone"):
                        data[index.field] = user_entity_index.new_index()
                    elif index.field in old:
                        data[index.field] = old[index.field]
            if kind == "matches":
                if record.single_player_state is not None or record.single_player_state_compressed is not None:
                    from game_platform.storage_quota import adjust
                    owner = record.owner_user_id
                    previous = (old or {}).get("charged", 0)
                    if previous and old["owner_user_id"] != owner:
                        adjust(self, old["owner_user_id"], saves=-previous)
                        previous = 0
                    data["charged"] = len(payload.encode())
                    adjust(self, owner, saves=data["charged"] - previous)
                    if (record.status == "over" and record.single_player_state is not None
                            and (not previous or old.get("status") != "over")):
                        from game_platform.storage_quota import queue_item
                        queue_item(self, owner, "finished", {"match": identity})
                data["list_rows"] = {uid: user_entity_index.match_row(record, uid) for uid in data.get("visible_to", ())}
                date = record.updated_at if record.status == "over" and record.effective_match_kind == "multiplayer" else record.created_at
                data["list_date"] = date.isoformat()
                data["list_game_version"] = record.game_version
                data["list_tournament"] = record.tournament_id is not None
                data["list_club"] = bool(record.club_id)
                self._journal_match(identity, old, data)
            self._update_counts(kind, identity, old, data)
            self.raw_put(ref, data)

    @staticmethod
    def _counts(kind, data):
        if not data or data.get("tombstone"):
            return {}
        result = {kind + "_total": 1}
        if kind == "matches":
            result["matches_" + data["status"]] = 1
            result["moves_total"] = data.get("move_count", 0)
        if kind == "games":
            result["games_deleted" if data.get("deleted") else "games_live"] = 1
        if kind == "invites" and data.get("short_code"):
            result["invites_codes_total"] = 1
        return result

    def _update_counts(self, kind, identity, old, new):
        before, after = self._counts(kind, old), self._counts(kind, new)
        delta = {
            k: after.get(k, 0) - before.get(k, 0) for k in before.keys() | after.keys()
        }
        delta = {k: v for k, v in delta.items() if v}
        if not delta:
            return
        ref = self.collection("counters").document(str(int(key(identity)[:8], 16) % 64))
        counts = self.raw_get(ref) or {}
        for name, value in delta.items():
            counts[name] = counts.get(name, 0) + value
        counts["updated_at"] = dt.datetime.now(dt.timezone.utc)
        self.raw_put(ref, counts)

    def counts(self):
        result = {}
        for document in self.collection("counters").limit(64).stream():
            for name, value in document.to_dict().items():
                if name != "updated_at":
                    result[name] = result.get(name, 0) + value
        return result

    def _delete(self, kind, identity):
        # Tombstones allow bounded deletion; children are cleaned by maintenance.
        with self.atomic():
            ref = self.ref(kind, identity)
            previous = self.raw_get(ref)
            self._update_counts(kind, identity, previous, None)
            tombstone = {"tombstone": True}
            if kind == "users" and previous:
                for index in user_entity_index.INDEXES.values():
                    children = previous.get(index.field, {}).get("children")
                    if children:
                        tombstone[index.field] = {"children": children}
            if kind == "matches":
                if previous and previous.get("charged"):
                    from game_platform.storage_quota import adjust
                    adjust(self, previous["owner_user_id"], saves=-previous["charged"])
                self._journal_match(identity, previous, None)
                # The body is erased now; retain only associations needed to
                # discover and remove its remaining move children later. The
                # one-time metadata backfill must not be undone by a deletion.
                tombstone.update({name: previous[name] for name in (
                    "historical_participants", "participants", "owner_user_id",
                    "deletion_metadata_version") if previous and name in previous})
                tombstone["id"] = identity
            self.raw_put(ref, tombstone)
            self.raw_put(
                self.ref("cleanup", kind + ":" + identity),
                {
                    "path": ref.path,
                    "kind": kind,
                    "identity": identity,
                    "created_at": dt.datetime.now(dt.timezone.utc),
                },
            )

    def _read_moves(self, ref, start, stop):
        if stop <= start:
            return []
        if stop - start > 100:
            return [
                move
                for a in range(start, stop, 100)
                for move in self._read_moves(ref, a, min(a + 100, stop))
            ]
        refs = [
            ref.collection("moves").document(f"{i:012}") for i in range(start, stop)
        ]
        uow = getattr(self._local, "uow", None)
        if uow is None:
            # Moves are immutable once written, so the read cache serves them
            # in one batch; only cache misses reach Firestore (one get_all).
            values = self._prefetch_refs(refs)
            result = []
            for move_ref in refs:
                data = values[("doc", move_ref.path)]
                if data is None:
                    raise RuntimeError("missing persisted move")
                result.append(MOVE_ADAPTER.validate_json(data["json"]))
            return result
        pending = [
            r
            for r in refs
            if not uow or (r.path not in uow["writes"] and r.path not in uow["reads"])
        ]
        fetched = (
            {
                snap.reference.path: snap.to_dict()
                for snap in self.client.get_all(
                    pending, transaction=uow["tx"] if uow else None
                )
            }
            if pending
            else {}
        )
        if uow:
            uow["reads"].update(fetched)
        result = []
        for move_ref in refs:
            data = (
                uow["writes"][move_ref.path][1]
                if uow and move_ref.path in uow["writes"]
                else uow["reads"].get(move_ref.path)
                if uow
                else fetched.get(move_ref.path)
            )
            if data is None:
                raise RuntimeError("missing persisted move")
            result.append(MOVE_ADAPTER.validate_json(data["json"]))
        return result

    def put_match(self, match):
        with self.atomic():
            self.assert_account_write_allowed(
                [match.owner_user_id, *match.human_user_ids], match_id=match.id)
            ref = self.ref("matches", match.id)
            old = self.raw_get(ref) or {}
            if not old and match.status == "waiting_for_players" and match.matchmaking_elo_floor is not None:
                # A single document per bracket serializes lobby creation
                # across server processes, even when there is no lobby yet.
                slot = self._random_lobby_ref(
                    match.game_id, match.target_player_count, match.matchmaking_elo_floor, match.tester_matchmaking)
                self.raw_put(slot, {"match_id": match.id})
            if not old and match.community_match:
                # The service reads this slot before creating a round, fencing concurrent starts.
                slot = self._community_match_ref(match.game_id, match.target_player_count)
                self.raw_put(slot, {"match_id": match.id})
            random_opening = bool(match.status == "ongoing" and match.vacant_random_seats)
            if random_opening or old.get("random_opening"):
                before = self._decode("matches", old, ref) if old.get("random_opening") else None
                self._sync_random_opening(before, match if random_opening else None)
            if match.single_player_state is not None:
                # A complete offline session is one atomic save, regardless of
                # how many turns happened offline. The portable snapshot is the
                # replay source; no per-move transaction-write limit applies.
                self._put(
                    "matches", match.id, replace(match, moves=(), state=None, initial_state=None),
                    id=match.id,
                    move_count=len(match.moves),
                    last_move_player_index=match.moves[-1].player_index if match.moves else None,
                    participants=[match.owner_user_id], visible_to=[match.owner_user_id],
                    historical_participants=sorted(set(old.get("historical_participants", ())) | {match.owner_user_id}),
                    deletion_metadata_version=old.get("deletion_metadata_version", 1 if not old else 0),
                )
                return
            previous = old.get("move_count", 0)
            if isinstance(match.moves, MoveHistory):
                if match.moves.persisted_count != previous:
                    raise conflict("match history changed; reload and retry")
                new_moves = match.moves.appended
            else:
                if previous and len(match.moves) < previous:
                    raise conflict("cannot truncate persisted history")
                new_moves = match.moves[previous:]
            for index, move in enumerate(new_moves, previous):
                move_ref = ref.collection("moves").document(f"{index:012}")
                if getattr(self.client, "ram_first", False):
                    # The match header was read in this operation. Its move
                    # count owns the next slot and fences concurrent appends.
                    self._local.uow["reads"].setdefault(move_ref.path, None)
                self.raw_put(move_ref, {"json": MOVE_ADAPTER.dump_json(move).decode()})
            participants = []
            if not match.community_match:
                participants = (sorted({match.owner_user_id, *match.human_user_ids})
                                if match.effective_match_kind == "multiplayer" else [match.owner_user_id])
            self._put(
                "matches",
                match.id,
                replace(match, moves=()),
                id=match.id,
                move_count=len(match.moves),
                last_move_player_index=(new_moves[-1].player_index if new_moves
                                        else old.get("last_move_player_index")),
                participants=participants,
                **({"random_opening": True} if random_opening else {}),
                historical_participants=sorted(
                    set(old.get("historical_participants", ()))
                    | set(participants)
                    | set(match.hidden_for_user_ids)
                    | {m.made_by_user_id for m in new_moves if m.made_by_user_id}
                ),
                deletion_metadata_version=old.get("deletion_metadata_version", 1 if not old else 0),
                visible_to=[
                    u for u in participants if u not in match.hidden_for_user_ids
                ],
            )

    def get_match(self, match_id: str) -> Match | None:
        return self._get("matches", match_id)

    def club_match_ids(self, ids: set[str]) -> set[str]:
        """Resolve a bounded inbox in one batch without expanding saved games."""
        refs = {mid: self.ref("matches", mid) for mid in ids}
        if getattr(self._local, "uow", None) is not None:
            rows = self._get_all(list(refs.values()))
        else:
            headers = self._prefetch_refs(refs.values())
            rows = [headers.get(("doc", ref.path)) for ref in refs.values()]
        result = set()
        for mid, data in zip(refs, rows):
            if not data or data.get("tombstone"):
                continue
            if data.get("list_club") or ("list_club" not in data and json.loads(data["json"]).get("club_id")):
                result.add(mid)
        return result

    def _community_match_ref(self, game_id, player_count):
        return self.ref("matchmaking", json.dumps(["community", game_id, player_count]))

    def get_community_match(self, game_id: str, player_count: int) -> Match | None:
        slot = self.raw_get(self._community_match_ref(game_id, player_count))
        return self.get_match(slot["match_id"]) if slot else None

    def _random_lobby_ref(self, game_id, player_count, elo_floor, tester=False):
        pool = "random-tester" if tester else "random"
        return self.ref("matchmaking", json.dumps([pool, game_id, player_count, elo_floor]))

    def _random_ready_prefix(self, game_id, player_count, elo_floor, tester=False):
        return "ready-" + self._random_lobby_ref(game_id, player_count, elo_floor, tester).id + "-"

    def _random_opening_user_ref(self, user_id, game_id, player_count):
        return self.ref("matchmaking", json.dumps(["opening", user_id, game_id, player_count]))

    def _sync_random_opening(self, before, after):
        match = after or before
        was_ready = before is not None and before.random_join_seat is not None
        is_ready = after is not None and after.random_join_seat is not None
        if was_ready != is_ready:
            prefix = self._random_ready_prefix(
                match.game_id, match.target_player_count, match.matchmaking_elo_floor, match.tester_matchmaking)
            # Bracket and opening time sort in the document ID. The ready
            # queue needs no additional Firestore index.
            opened = match.created_at.astimezone(dt.UTC).strftime("%Y%m%d%H%M%S%f")
            queue_ref = self.collection("matchmaking").document(prefix + opened + "-" + key(match.id))
            self.raw_put(queue_ref, {"match_id": match.id} if is_ready else None)
        old_players = set(before.active_human_user_ids) if before else set()
        new_players = set(after.active_human_user_ids) if after else set()
        for user_id in sorted(old_players ^ new_players):
            user_ref = self._random_opening_user_ref(user_id, match.game_id, match.target_player_count)
            if user_id in new_players:
                self.raw_put(user_ref, {"user_id": user_id, "match_id": match.id})
            elif (self.raw_get(user_ref) or {}).get("match_id") == match.id:
                self.raw_put(user_ref, None)

    def get_random_opening_for_user(self, user_id, game_id, player_count):
        slot = self.raw_get(self._random_opening_user_ref(user_id, game_id, player_count))
        if slot is not None:
            match = self.get_match(slot["match_id"])
            if (match is not None and match.status == "ongoing" and match.vacant_random_seats
                    and user_id in match.active_human_user_ids):
                return match
        return None

    def get_random_lobby(self, game_id, player_count, elo_floor, *, caller_id, tester=False):
        def in_pool(match):
            if match.tester_matchmaking != tester:
                return False
            # Legacy review matches were queued with public matches.
            return tester or not any(
                (player := self.get_user(uid)) and player.is_tester for uid in match.human_user_ids
            )

        prefix = self._random_ready_prefix(game_id, player_count, elo_floor, tester)
        after = prefix
        while rows := self._query("matchmaking", limit=1, after=after):
            row = rows[0]
            if not row.id.startswith(prefix):
                break
            match = self.get_match(row.to_dict()["match_id"])
            if match is None or match.random_join_seat is None:
                # Account and game cleanup can delete a match independently of this queue.
                self.raw_put(row.reference, None)
            elif match.seat_of(caller_id) is None and in_pool(match):
                return match
            after = row.id
        slot = self.raw_get(self._random_lobby_ref(game_id, player_count, elo_floor, tester))
        if slot is None:
            return None
        # The most recent lobby may have started or been deleted.
        match = self._get("matches", slot["match_id"], detail=False)
        if (match is not None and match.status == "waiting_for_players"
                and (match.game_id, match.target_player_count, match.matchmaking_elo_floor)
                == (game_id, player_count, elo_floor) and in_pool(match)):
            return match
        return None

    def _journal_match(self, match_id, previous, current):
        from game_platform.messenger_feed import append
        live_updates.changed(self, ("match", match_id), "board")
        visible = set((current or {}).get("visible_to", []))
        for user_id in visible | set((previous or {}).get("visible_to", [])):
            append(self, f"matches/{user_id}", {"id": match_id, "removed": user_id not in visible})

    def delete_match(self, match_id: str) -> None:
        with self.atomic():
            match = self.get_match(match_id)
            record_match_deletion(self, match)
            if match is not None and match.status == "ongoing" and match.vacant_random_seats:
                self._sync_random_opening(match, None)
            self._delete("matches", match_id)

    def list_matches_involving(self, user_id: str) -> list[Match]:
        return self._list_all("matches", [("participants", "array_contains", user_id)])

    def _user_indexed_docs(self, kind, user_id, *, limit=None, after=None, status=None, game_id=None):
        index = user_entity_index.INDEXES[kind]
        user, root = user_entity_index.load(self, kind, user_id)
        collection = self.collection(kind)
        keys = user_entity_index.entries(self, user, index, root, after=after,
                                        status=status, game_id=game_id)
        docs = []
        while limit is None or len(docs) < limit:
            size = min(100, limit - len(docs)) if limit is not None else 100
            refs = [collection.document(key) for key in islice(keys, size)]
            if not refs:
                break
            if getattr(self._local, "uow", None) is not None:
                rows = self._get_all(refs)
            else:
                fetched = self._prefetch_refs(refs)
                rows = [fetched.get(("doc", ref.path)) for ref in refs]
            docs.extend(
                _CachedSnapshot(ref, row) for ref, row in zip(refs, rows)
                if row is not None
                and user_id in user_entity_index.owners(index, row)
                and (status is None or row.get("status") == status)
                and (game_id is None or row.get("game_id") == game_id)
            )
        return docs

    def match_row_candidate_ids(self, user_id, category):
        index = user_entity_index.INDEXES["matches"]
        user, root = user_entity_index.load(self, "matches", user_id)
        # Legacy entries do not store their category. The service checks
        # their current kind and membership before removing them.
        return [entry[0] for _, entry in user_entity_index.metadata(self, user, index, root)
                if len(entry) == 3 or entry[3] == category]

    def match_rows(self, user_id, section, cursor, limit):
        """Count regular Portal matches and hydrate only the requested cards."""
        index = user_entity_index.INDEXES["matches"]
        user, root = user_entity_index.load(self, "matches", user_id)
        rows = {}
        legacy = []
        for doc_id, entry in user_entity_index.metadata(self, user, index, root):
            if len(entry) >= 7 and section and entry[3] != section:
                continue
            # Older multiplayer entries lack the club flag. Resolve them once
            # through the legacy cache before computing totals or cursors.
            if len(entry) < 7:
                legacy.append(self.collection("matches").document(doc_id))
                continue
            identity, _, game_id, group, date, version, tournament = entry[:7]
            if len(entry) == 7 and not tournament and group in ("your-turn", "opponent-turn", "finished"):
                legacy.append(self.collection("matches").document(doc_id))
            elif len(entry) == 7 or not entry[7]:
                rows.setdefault(group, []).append((date, identity, game_id, version, tournament))

        def legacy_rows(keys):
            refs = [self.collection("matches").document(k[-1]) for k in keys]
            headers = self._prefetch_refs(refs)
            result = dict.fromkeys(keys)
            for k, ref in zip(keys, refs):
                data = headers.get(("doc", ref.path))
                if data is None or user_id not in user_entity_index.owners(index, data):
                    continue
                match = ADAPTERS["matches"].validate_json(data["json"])
                if match.club_id or (match.effective_match_kind != "multiplayer" and match.owner_user_id != user_id):
                    continue
                group = user_entity_index.match_row(match, user_id)
                date = match.updated_at if group == "finished" else match.created_at
                result[k] = (group, date.isoformat(), match.id, match.game_id,
                             match.game_version, match.tournament_id is not None)
            return result

        for start in range(0, len(legacy), 50):
            keys = [("legacy-match", user_id, ref.id) for ref in legacy[start:start + 50]]
            for entry in self._cache.get_or_fetch_many(keys, legacy_rows).values():
                if entry and (not section or entry[0] == section):
                    group, *row = entry
                    rows.setdefault(group, []).append(tuple(row))
        versions = {(game_id, version) for entries in rows.values() for _, _, game_id, version, _ in entries}
        version_refs = {key: self.ref("game_versions", f"{key[0]}@{key[1]}") for key in versions}
        headers = self._prefetch_refs(version_refs.values())
        eligible = {key for key, ref in version_refs.items()
                    if (header := headers.get(("doc", ref.path))) and not header.get("tombstone")
                    and self._cached_game_metadata("game_versions", header)[1].is_declarative}
        pages = {}
        for group in ([section] if section else rows):
            scope = [self.namespace, "match-rows", user_id, group]
            after = decode_cursor(scope, cursor)
            keys = sorted(((date + "|" + mid, mid, tournament)
                           for date, mid, game_id, version, tournament in rows.get(group, ())
                           if (game_id, version) in eligible), reverse=True)
            window = list(islice((entry for entry in keys if not after or entry[0] < after), limit + 1))
            refs = [self.ref("matches", mid) for _, mid, _ in window[:limit]]
            fetched = self._prefetch_refs(refs)
            items = []
            for ref in refs:
                data = fetched.get(("doc", ref.path))
                if user_id not in user_entity_index.owners(index, data):
                    continue
                match = self._decode("matches", data, ref, detail=False, summary=True)
                if match and user_entity_index.match_row(match, user_id) == group:
                    items.append(match)
            pages[group] = (Page(items, encode_cursor(scope, window[limit-1][0]) if len(window) > limit else None),
                            len(keys), sum(not tournament for _, _, tournament in keys))
        return pages

    def list_visible_matches_involving(self, user_id: str) -> list[Match]:
        docs = self._user_indexed_docs("matches", user_id)
        return self._collect("matches", [("visible_to", "array_contains", user_id)], docs)

    def list_user_entities(self, kind, user_id):
        filters = user_entity_index.INDEXES[kind].user_filters(user_id)
        docs = self._user_indexed_docs(kind, user_id)
        return self._collect(kind, filters, docs)

    def list_matches_for_game(self, game_id: str) -> list[Match]:
        """All matches played with [game_id], oldest first, paging past the
        100-record legacy cap (a popular game can have more matches than that)."""
        matches = []
        cursor = None
        while True:
            page = self.page(
                "matches",
                filters=[("game_id", "==", game_id)],
                limit=100,
                cursor=cursor,
            )
            matches.extend(page.items)
            cursor = page.next_cursor
            if not cursor:
                # The paged query returns document-id order, not creation
                # order, so the "oldest first" contract needs an explicit
                # sort (a query without order_by is unordered in Firestore,
                # which made this test flaky: the two matches' ids sorted
                # the other way round).
                return sorted(matches, key=lambda m: m.created_at)

    def list_all_matches(self):
        return self._list("matches")

    def _reserve(self, namespace, identity, user_id):
        ref = self.ref(namespace, identity)
        old = self.raw_get(ref)
        if old and old.get("user_id") != user_id:
            raise conflict("identity is already reserved")
        self.raw_put(ref, {"user_id": user_id})

    def find_linked_account(self, kind, identifier):
        value = self.raw_get(self.ref("identities", json.dumps([kind, identifier])))
        return self.get_user(value["user_id"]) if value else None

    def user_code_is_claimed(self, code):
        return self._registered_key_exists("user_codes", code)

    def user_id_for_code(self, code):
        return (self.raw_get(self.ref("user_codes", code)) or {}).get("user_id")

    def put_user(self, user):
        with self.atomic():
            self.assert_account_write_allowed([user.id])
            previous = self.raw_get(self.ref("users", user.id))
            old_user = ADAPTERS["users"].validate_json(previous["json"]) if previous and not previous.get("tombstone") else None
            if old_user and old_user.notifications != user.notifications:
                live_updates.changed(self, ("user", user.id), "notifications")
            if user.user_code and (not old_user or not old_user.user_code):
                self.raw_put(self.ref("user_codes", user.user_code), {"user_id": user.id})
            # Profile/lifecycle/inbox writes must not re-write hundreds of
            # unchanged identity reservations and exhaust the transaction cap.
            old_accounts = {(a.kind, a.identifier) for a in old_user.linked_accounts} if old_user else set()
            # Merges already transfer the reservations to the survivor.
            if old_accounts and not user.replaced_by_user_id:
                for identity in old_accounts - {(a.kind, a.identifier) for a in user.linked_accounts}:
                    ref = self.ref("identities", json.dumps(identity))
                    if (self.raw_get(ref) or {}).get("user_id") == user.id:
                        self.raw_put(ref, None)
            for account in user.linked_accounts:
                if (account.kind, account.identifier) in old_accounts:
                    continue
                self._reserve(
                    "identities",
                    json.dumps([account.kind, account.identifier]),
                    user.id,
                )
            self._put(
                "users",
                user.id,
                user,
                invited_by_user_id=user.invited_by_user_id,
                replaced_by_user_id=user.replaced_by_user_id,
                **({"tournament_campaign_editions": list(user.tournament_campaign_visits)}
                   if user.tournament_campaign_visits else {}),
            )
            if old_user and (old_user.linked_accounts != user.linked_accounts
                             or old_user.replaced_by_user_id != user.replaced_by_user_id):
                if acquisition := getattr(self, "acquisition", None):
                    self._local.uow["after"].append(lambda: acquisition.changed(user))

    def tournament_campaign_visits(self, edition):
        filters = [("tournament_campaign_editions", "array_contains", edition)]
        after = None
        while True:
            docs = self._query("users", filters, limit=100, after=after)
            for user in self._collect("users", filters, docs):
                if not user.replaced_by_user_id and (visit := user.tournament_campaign_visits.get(edition)):
                    yield visit
            if len(docs) < 100:
                return
            after = docs[-1].id

    @staticmethod
    def _token_movement_row(movement):
        return {
            "schema_version": 2,
            "id": movement.id,
            "user_id": movement.user_id,
            "amount": movement.amount,
            "balance_before": movement.balance_before,
            "reason": movement.reason,
            "match_id": movement.match_id,
            "source": movement.source,
            "created_at": movement.created_at,
        }

    def append_token_movement(self, movement):
        """Commit a durable accounting outbox entry alongside its balance change."""
        movement = TOKEN_MOVEMENT_ADAPTER.validate_python(movement)
        row = self._token_movement_row(movement)
        with self.atomic():
            ref = self.ref("token_ledger_pending", movement.id)
            previous = self.raw_get(ref)
            if previous is not None:
                if any(previous.get(field) != value for field, value in row.items()):
                    raise ValueError("token movement ID already exists")
                return
            self.raw_put(ref, {**row, "due_at": dt.datetime.now(dt.timezone.utc), "attempts": 0})
            if self.token_ledger_wake is not None:
                self._local.uow["after"].append(self.token_ledger_wake)

    def flush_token_movements(self, *, limit=100):
        """Materialize bounded immutable rows; a failed write leaves its outbox."""
        if not 1 <= limit <= 100:
            raise ValueError("token ledger limit must be between 1 and 100")
        from game_platform.service import ConflictError

        now = dt.datetime.now(dt.timezone.utc)
        rows = list(self.collection("token_ledger_pending")
                    .where(filter=FieldFilter("due_at", "<=", now))
                    .order_by("due_at").limit(limit).stream())
        completed = 0
        for doc in rows:
            try:
                with self.atomic():
                    pending = self.raw_get(doc.reference)
                    if pending is None or pending["due_at"] > now:
                        continue
                    movement = TOKEN_MOVEMENT_ADAPTER.validate_python(pending)
                    self.raw_put(self.ref("token_ledger", movement.id), self._token_movement_row(movement))
                    self.raw_put(doc.reference, None)
                completed += 1
            except ConflictError:
                continue
            except Exception:
                logger.exception("token ledger materialization failed: %s", doc.id)
                with self.atomic():
                    pending = self.raw_get(doc.reference)
                    if pending is not None:
                        self.raw_put(doc.reference, {**pending,
                            "due_at": now + dt.timedelta(seconds=30),
                            "attempts": pending.get("attempts", 0) + 1})
        return completed

    def list_token_movements(self, *, limit=100):
        """A bounded page of detailed rows; legacy revision rows remain intact."""
        if not 1 <= limit <= 100:
            raise ValueError("token ledger limit must be between 1 and 100")
        return [TOKEN_MOVEMENT_ADAPTER.validate_python(doc.to_dict()) for doc in
                self._query("token_ledger", [("schema_version", "==", 2)], limit=limit)]

    def referred_user_ids(self, user_id):
        return {user.id for user in self._list_all("users", [("invited_by_user_id", "==", user_id)])}

    def _player_rank_fields(self, stats):
        user = self.get_user(stats.user_id)
        if user and user.is_tester:
            return {}
        return {f"{period}_{metric}_order": key
                for period in ("all", "weekly", "monthly") for metric in ("wins", "tokens")
                if (key := leaderboards.order(stats, period, metric))}

    def put_player_stats(self, stats):
        with self.atomic():
            self._put("player_stats", stats.user_id, stats, **self._player_rank_fields(stats))

    def _recent_rank_documents(self, kind, field, since):
        # Use the existing single-field indexes. Include document ID in the
        # cursor because many ledger movements can have the same timestamp.
        query = self.collection(kind).where(filter=FieldFilter(field, ">=", since))
        query = query.order_by(field).order_by("__name__").limit(100)
        while True:
            with self._time_firestore():
                docs = list(query.stream())
            for doc in docs:
                data = doc.to_dict()
                if not data.get("tombstone"):
                    yield data
            if len(docs) < 100:
                return
            query = query.start_after({field: docs[-1].to_dict()[field], "__name__": docs[-1].reference})

    def _recent_rank_matches(self, start):
        matches = (ADAPTERS["matches"].validate_json(data["json"])
                   for data in self._recent_rank_documents("matches", "list_date", start.isoformat())
                   if data.get("status") == "over" and len(data.get("participants", ())) >= 2)
        while batch := list(islice(matches, 100)):
            with self.atomic():
                events = self._get_all([self.ref("funnel_events", "completed:" + match.id) for match in batch])
            yield from zip(batch, events)

    def ensure_player_ranks(self, today=None):
        """Index previous scores once after writer handoff, outside request handling."""
        marker = self.ref("migration", "player-ranks-v2")
        if self.raw_get(marker):
            return
        today = today or dt.datetime.now(dt.timezone.utc).date()
        start = min(today.replace(day=1), today - dt.timedelta(days=today.weekday()))
        since = dt.datetime.combine(start, dt.time.min, tzinfo=dt.timezone.utc)
        history = leaderboards.backfill(
            self._recent_rank_matches(start),
            (TOKEN_MOVEMENT_ADAPTER.validate_python(data)
             for kind in ("token_ledger", "token_ledger_pending")
             for data in self._recent_rank_documents(kind, "created_at", since)
             if data.get("schema_version") == 2),
        )
        after = None
        while True:
            docs = self._run_query("player_stats", (), limit=20, after=after, transaction=None)
            with self.atomic():
                for doc in docs:
                    data = self.raw_get(doc.reference)
                    if not data or data.get("tombstone"):
                        continue
                    stats: PlayerStats = ADAPTERS["player_stats"].validate_json(data["json"])
                    if stats.weekly is None and stats.monthly is None and stats.user_id in history:
                        recent = history[stats.user_id]
                        stats = replace(stats, weekly=recent.weekly, monthly=recent.monthly)
                    self.put_player_stats(stats)
                if len(docs) < 20:
                    self.raw_put(marker, {"complete": True})
                    return
            after = docs[-1].id

    def get_player_stats(self, user_id):
        return self._get("player_stats", user_id)

    def list_player_stats(self, *, limit=100, period="all", start="", metric="wins", after=""):
        if limit < 1:
            raise ValueError("player stats limit must be positive")
        field = f"{period}_{metric}_order"
        query = self.collection("player_stats").order_by(field)
        if start:
            query = query.where(filter=FieldFilter(field, ">=", start + ":"))
            query = query.where(filter=FieldFilter(field, "<", start + ";"))
        if after:
            query = query.start_after({field: after})
        uow = getattr(self._local, "uow", None)
        with self._time_firestore():
            docs = list(query.limit(limit).stream(transaction=uow["tx"] if uow else None))
        return self._collect("player_stats", (), docs)

    def put_daily_challenge_progress(self, progress):
        self._put("daily_challenge_progress", progress.id, progress,
                  user_id=progress.user_id, day=progress.day)

    def get_daily_challenge_progress(self, progress_id):
        return self._get("daily_challenge_progress", progress_id)

    def list_daily_challenge_progress(self, *, user_id, day):
        return [
            record for doc in self._query(
                "daily_challenge_progress",
                [("user_id", "==", user_id), ("day", "==", day)], limit=100)
            if (record := self._decode("daily_challenge_progress", doc.to_dict(), doc.reference)) is not None
        ]

    def get_token_movement(self, movement_id):
        for kind in ("token_ledger_pending", "token_ledger"):
            row = self.raw_get(self.ref(kind, movement_id))
            if row is not None:
                return TOKEN_MOVEMENT_ADAPTER.validate_python(row)
        return None

    def has_game_membership(self, user_id, game_id, version):
        uow = getattr(self._local, "uow", None)
        return bool(
            self._run_query(
                "matches",
                [
                    ("participants", "array_contains", user_id),
                    ("game_id", "==", game_id),
                    ("game_version", "==", version),
                ],
                limit=1,
                after=None,
                transaction=uow["tx"] if uow is not None else None,
            )
        )

    def health(self):
        """Check the live schema and whether accepted RAM writes are draining."""
        try:
            if getattr(self.client, "ram_first", False):
                error = self.client.write_back_health()
                if error:
                    return error
                marker = self.client.persisted_schema(self.namespace)
            else:
                marker = self.collection("meta").document("schema").get(timeout=5)
            return (
                None
                if marker.exists and marker.to_dict().get("version") == SCHEMA
                else "storage schema unavailable"
            )
        except Exception:
            return "storage database unavailable"

    def get_user(self, user_id: str) -> User | None:
        return self._get("users", user_id)

    def assert_account_write_allowed(self, user_ids=(), *, match_id=None):
        """Fence stale/in-flight writers using fresh transaction reads.

        The permanent rows contain only a boolean at a hashed document key;
        physically deleting account/match payload must not permit resurrection.
        """
        if getattr(self._local, "account_deletion_maintenance", False):
            return
        if getattr(self._local, "uow", None) is None:
            raise RuntimeError("lifecycle checks require an active unit of work")
        if match_id and self._registered_key_exists("match_deletion_fences", match_id):
            raise conflict("the match has been deleted")
        seen = set()
        for user_id in filter(None, user_ids):
            while user_id and user_id not in seen:
                seen.add(user_id)
                if self._registered_key_exists("account_deletion_fences", user_id):
                    raise conflict("account deletion has already started")
                user = self.get_user(user_id)
                if user is None:
                    break
                if user.deletion_started_at is not None:
                    raise conflict("account deletion has already started")
                user_id = user.replaced_by_user_id

    def list_users(self) -> list[User]:
        return self._list("users")

    def remove_github_profile_locations(self, *, limit=100, after=None):
        """Remove the retired field without changing other stored user data."""
        def strip_location(row):
            if not row or row.get("tombstone"):
                return None
            payload = json.loads(row["json"])
            changed = False
            for account in payload.get("linked_accounts", ()):
                profile = account.get("provider_profile")
                if account["kind"] == "github" and isinstance(profile, dict) and "location" in profile:
                    profile.pop("location")
                    changed = True
            return json.dumps(payload, ensure_ascii=False, separators=(",", ":")) if changed else None

        snapshots = self._run_query("users", (), limit=limit, after=after, transaction=None)
        updated = 0
        for snapshot in snapshots:
            if strip_location(snapshot.to_dict()) is None:
                continue
            with self.atomic():
                row = self.raw_get(snapshot.reference)
                replacement = strip_location(row)
                if replacement is not None:
                    self.raw_put(snapshot.reference, {**row, "json": replacement})
                    updated += 1
        return len(snapshots), updated, snapshots[-1].id if len(snapshots) == limit else None

    def delete_user(self, user_id):
        from game_platform.recruitment_history import mark_deleted
        with self.atomic():
            mark_deleted(self, user_id, at=dt.datetime.now(dt.UTC))
            user = self.get_user(user_id)
            if user and user.user_code:
                self.raw_put(self.ref("user_codes", user.user_code), {"retired": True})
            if user:
                for game_id in user.created_game_ids:
                    self.set_game_creator(game_id, None, previous=user_id)
            self._delete("users", user_id)
            if acquisition := getattr(self, "acquisition", None):
                self._local.uow["after"].append(lambda: acquisition.deleted(user_id))

    def prune_user_entity_indexes(self, user_id):
        return user_entity_index.prune_one_branch(self, user_id)

    def set_game_creator(self, game_id, creator_id, *, previous=None):
        """Change only the current header, preserving code chunks and placement."""
        with self.atomic():
            ref = self.ref("games", game_id)
            header = self.raw_get(ref)
            if not header or header.get("tombstone"):
                return
            metadata = json.loads(header["json"])
            current = metadata.get("creator_user_id")
            if current == creator_id or current not in (None, previous):
                return
            metadata["creator_user_id"] = creator_id
            self.raw_put(ref, {**header, "revision": header.get("revision", 0) + 1,
                               "json": json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))})

    def game_id_by_code(self, code: str) -> str | None:
        row = self.raw_get(self.ref("game_codes", code))
        return row["game_id"] if row else None

    def _reserve_game_code(self, game: Game, *, requested: str | None = None) -> Game:
        code = choose_game_code(game, self.game_id_by_code, requested=requested)
        self.raw_put(self.ref("game_codes", code), {"game_id": game.id})
        return replace(game, game_code=code)

    def ensure_game_codes(self) -> int:
        """Assign legacy codes once, using only game headers and bounded writes."""
        # Revisit games that became declarative after the first backfill.
        marker = self.ref("migration", "game-codes-v2")
        if self.raw_get(marker):
            return 0
        games = self._list_all("games", [("deleted", "==", False)], detail=False, fresh=True)
        games.sort(key=lambda game: (not game.published, game.created_at, game.id))

        def migrate(game_id):
            ref = self.ref("games", game_id)
            row = self.raw_get(ref)
            if not row or row.get("tombstone"):
                return 0
            _, game = self._cached_game_metadata("games", row)
            if game.deleted or not game.is_declarative or game.game_code:
                return 0
            code = self._reserve_game_code(game).game_code
            metadata = json.loads(row["json"])
            metadata["game_code"] = code
            self.raw_put(ref, {**row, "revision": row.get("revision", 0) + 1,
                               "json": json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))})
            return 1

        # Small transactions keep the migration below Firestore transaction limits,
        # even for catalogs with large game headers.
        assigned = 0
        for game in games:
            if game.is_declarative and game.game_code is None and retry_transaction(self, lambda: migrate(game.id)):
                assigned += 1
        self.raw_put(marker, {"complete": True})
        return assigned

    def add_game_version(
        self, game: Game, *, assign_code: bool = False, requested_game_code: str | None = None,
    ) -> Game:
        with self.atomic():
            current = self.get_game(game.id)
            if game.version != (current.version + 1 if current else 1):
                raise conflict("game version changed; reload and retry")
            code = current.game_code if current is not None else None
            if code is None and (assign_code or requested_game_code is not None):
                code = self._reserve_game_code(game, requested=requested_game_code).game_code
            game = replace(game, game_code=code)
            self._put("game_versions", f"{game.id}@{game.version}", game)
            self._put("games", game.id, game)
            return game

    def put_game_version(self, game: Game) -> None:
        with self.atomic():
            self._put("game_versions", f"{game.id}@{game.version}", game)
            current = self.get_game(game.id)
            if current is None or current.version == game.version:
                self._put("games", game.id, game)

    def get_game(self, game_id: str) -> Game | None:
        return self._get("games", game_id)

    def get_game_without_code(self, game_id: str) -> Game | None:
        """Current game metadata for summaries, without reading code chunks."""
        return self._get("games", game_id, detail=False)

    def public_game_summaries(self, game_ids):
        """Read a library page's current headers in order, skipping unavailable games."""
        refs = [self.ref("games", game_id) for game_id in game_ids]
        if getattr(self._local, "uow", None) is not None:
            rows = self._get_all(refs)
        else:
            fetched = self._prefetch_refs(refs)
            rows = [fetched[("doc", ref.path)] for ref in refs]
        games = []
        for data in rows:
            if data is None or data.get("tombstone"):
                continue
            game = self._game_metadata("games", data)
            if game.is_declarative and game.published and not game.deleted:
                # Keep the cover URL and detached schemas without copying UI,
                # translations and test data out of the shared metadata cache.
                games.append(replace(
                    game, code="", server_code=None, match_display=None,
                    import_package={"declarative_ui": {}, "cover_digest": game.cover_digest},
                    game_schemas=to_jsonable_python(game.game_schemas),
                ))
        return games

    def get_game_version(self, game_id: str, version: int) -> Game | None:
        return self._game_version(game_id, version, detail=True)

    def prefetch_game_versions(self, versions):
        """Prime read caches for a bounded match page without per-row round trips.

        Full spectator views still run through the usual permission/projection
        path. Only the same immutable code and visibility reads are batched.
        """
        if getattr(self._local, "uow", None) is not None:
            return  # Transactional readers must retain their own snapshot.
        versions = set(versions)
        refs = [self.ref("game_versions", f"{game_id}@{version}")
                for game_id, version in versions]
        metadata = self._prefetch_refs(refs + [self.ref("games", game_id)
                                             for game_id, _ in versions])
        bodies = [ref.collection("body").document(f"{chunk:06}")
                  for ref in refs
                  for chunk in range((metadata.get(("doc", ref.path)) or {}).get("body_chunks", 0))]
        self._prefetch_refs(bodies)

    def _prefetch_refs(self, refs):
        refs_by_key = {("doc", ref.path): ref for ref in refs}
        if not refs_by_key:
            return {}

        def fetch(keys):
            found = {}
            for offset in range(0, len(keys), 100):
                with self._time_firestore():
                    for snapshot in self.client.get_all(
                        [refs_by_key[key] for key in keys[offset:offset + 100]]
                    ):
                        found[("doc", snapshot.reference.path)] = snapshot.to_dict()
            return {key: found.get(key) for key in keys}

        if getattr(self.client, "ram_first", False):
            return fetch(list(refs_by_key))
        return self._cache.get_or_fetch_many(refs_by_key, fetch)

    def get_game_version_without_code(self, game_id: str, version: int) -> Game | None:
        """Cover metadata, with current visibility, without any code-chunk reads."""
        return self._game_version(game_id, version, detail=False)

    def _game_version(self, game_id: str, version: int, *, detail: bool) -> Game | None:
        game = self._get("game_versions", f"{game_id}@{version}", detail=detail)
        return self._apply_current_game_visibility(game, self.raw_get(self.ref("games", game_id)))

    def _apply_current_game_visibility(self, game, header):
        # Current game-wide settings are available without reading code chunks.
        if not game or header is None or header.get("tombstone"):
            return game
        _, current = self._cached_game_metadata("games", header)
        placement = header.get("carousel_placement") or {}
        return replace(game, deleted=current.deleted, published=current.published,
                       creator_user_id=current.creator_user_id, game_code=current.game_code or game.game_code,
                       match_display=to_jsonable_python(current.match_display),
                       category=placement.get("category", current.category),
                       popularity_score=placement.get("popularity_score", current.popularity_score))

    def get_game_cover_metadata(self, game_id, version):
        """Version visibility and just the first image, without copying the UI."""
        version_ref = self.ref("game_versions", f"{game_id}@{version}")
        current_ref = self.ref("games", game_id)
        headers = None
        if getattr(self.client, "ram_first", False) and getattr(self._local, "uow", None) is None:
            # Both collections are resident. Read them in one turn of the
            # storage worker so a write cannot land between the two reads.
            headers = self._prefetch_refs([version_ref, current_ref])
            data = headers["doc", version_ref.path]
        else:
            data = self.raw_get(version_ref)
        if data is None or data.get("tombstone"):
            return None
        _, game = self._cached_game_metadata("game_versions", data)
        current = headers["doc", current_ref.path] if headers is not None else self.raw_get(current_ref)
        game = self._apply_current_game_visibility(game, current)
        package = {"declarative_ui": {}} if game.is_declarative else {}
        images = (game.import_package or {}).get("images")
        if images:
            package["images"] = [to_jsonable_python(images[0])]
        return replace(game, import_package=package, game_schemas=None)

    def list_games(self, *, include_unpublished=False):
        filters = [("deleted", "==", False)]
        if not include_unpublished:
            filters.append(("published", "==", True))
        return self._list_all("games", filters)

    def list_games_without_code(self, *, include_unpublished=False):
        """Like [list_games], but the games have no code: paged queries and no body reads."""
        filters = [("deleted", "==", False)]
        if not include_unpublished:
            filters.append(("published", "==", True))
        return self._list_all("games", filters, detail=False)

    def daily_seed_game_headers(self) -> list[Game]:
        """Shortlist candidates only. The caller rereads each pick transactionally."""
        # The RAM writer tracks every committed publication. Avoid decoding
        # the entire games collection in each competing rollover transaction.
        if getattr(self.client, "ram_first", False):
            with self._game_catalog_lock:
                if self._builder_games is not None:
                    return list(self.builder_games().values())
        return self.list_games_without_code()

    def game_catalog(self):
        """Shared carousel data; serve stale after three minutes while refreshing.

        The read cache coalesces background refreshes and retains the last
        successful catalog on refresh failure. Only an empty cache waits for
        the first Firestore read; pagination and user headers do not fork it.
        """
        from game_platform.game_catalog import GameCatalog

        def build():
            from game_platform.agent_reference import project_games

            resident = self.resident_public_games()
            if resident is not None:
                # Keep the carousel lightweight and refresh activity even
                # when no games have changed since the last snapshot.
                catalog = GameCatalog.build(paced_rows(resident))
                catalog.weekly_players.update(self.list_weekly_players())
                return catalog

            with self._game_catalog_lock:
                revision = self._builder_revision
            filters = [("deleted", "==", False), ("published", "==", True)]
            games = self._list_all("games", filters, detail=False, fresh=True)
            catalog = GameCatalog.build(games)
            catalog.weekly_players.update(self.list_weekly_players())
            # Also pick up changes seen by normal background refreshes. A scan
            # racing a commit, reseed or invalidation cannot undo that change.
            projected = project_games(games, catalog)
            with self._game_catalog_lock:
                if revision == self._builder_revision and projected != self._builder_games:
                    self._builder_games = projected
                    self._builder_changes.clear()
            return catalog

        # Coalesce simultaneous first-page requests on a cold process.
        with self._game_catalog_lock:
            return self._game_catalog_cache.get_or_fetch("catalog", build)

    def current_public_games(self):
        """Include committed publications without expiring the shared carousel pages."""
        with self._game_catalog_lock:
            catalog = self.game_catalog()
            return self.builder_games() if self._builder_games is not None else catalog.games

    def list_all_game_versions(self):
        return self._list("game_versions")

    def set_game_published(self, game_id, published):
        with self.atomic():
            game = self.get_game(game_id)
            if game:
                self._put("games", game_id, replace(game, published=published))

    def delete_game(self, game_id):
        with self.atomic():
            game = self.get_game(game_id)
            if game:
                self._put("games", game_id, replace(game, deleted=True))

    def delete_game_version(self, game_id, version, *, allow_latest=False):
        """Deletes one game_versions/<id>@<version> document (tombstoned; its
        body chunks are cleaned by maintenance, like other deletions). Refuses
        (ValueError) when the version does not exist, when it is the latest
        version unless [allow_latest] is set, and when any match still pins
        that (game_id, version) — callers must delete those matches first.
        Deleting the latest version repoints games/<id> at the previous
        surviving version, or tombstones it when none survives."""
        with self.atomic():
            game = self.get_game_version(game_id, version)
            if game is None:
                raise ValueError(f"no such game version: {game_id}@{version}")
            current = self.get_game(game_id)
            is_latest = current is not None and version == current.version
            if is_latest and not allow_latest:
                raise ValueError(
                    f"refusing to delete the latest version {game_id}@{version}; "
                    "pass allow_latest=True to delete it"
                )
            pinned = self._query(
                "matches",
                [("game_id", "==", game_id), ("game_version", "==", version)],
                limit=1,
            )
            if pinned:
                raise ValueError(
                    f"refusing to delete {game_id}@{version}: pinned by a match; "
                    "delete the matches first"
                )
            self._delete("game_versions", f"{game_id}@{version}")
            if is_latest:
                previous = None
                for earlier in range(version - 1, 0, -1):
                    previous = self.get_game_version(game_id, earlier)
                    if previous is not None:
                        break
                if previous is not None:
                    self._put("games", game_id, previous)
                else:
                    self._delete("games", game_id)

    def put_invite(self, invite):
        with self.atomic():
            participants = sorted({invite.created_by_user_id,
                *(a.user_id for a in invite.acceptances),
                *([invite.recipient_user_id] if invite.recipient_user_id else [])})
            self.assert_account_write_allowed(participants, match_id=invite.match_id)
            self._put("invites", invite.token, invite, participants=participants,
                      short_code=bool(re.fullmatch(r"[a-z]+", invite.token)))

    def get_invite(self, token):
        return self._get("invites", token)

    def _registered_key_exists(self, kind, identity):
        ref = self.ref(kind, identity)
        if getattr(self.client, "ram_first", False):
            return self._key_exists(ref)
        return bool(self.raw_get(ref))

    def _key_exists(self, ref):
        uow = getattr(self._local, "uow", None)
        if uow and ref.path in uow["writes"]:
            value = uow["writes"][ref.path][1]
            return value is not None and not value.get("tombstone")
        return self.client.key_exists(ref)

    def invite_code_is_claimed(self, token):
        if getattr(self.client, "ram_first", False):
            return (self._registered_key_exists("invites", token)
                    or self._registered_key_exists("retired_match_codes", token))
        return self.get_invite(token) is not None or self.raw_get(self.ref("retired_match_codes", token)) is not None

    def delete_invite(self, token):
        from game_platform.conversion_funnel import archive_invite
        with self.atomic():
            invite = self.get_invite(token)
            if invite is not None:
                self.raw_put(self.ref("retired_match_codes", token), {"retired": True})
                archive_invite(self, invite, at=dt.datetime.now(dt.UTC), event="released")
            self._delete("invites", token)

    def list_invites(self, *, created_by_user_id=None, match_id=None):
        if created_by_user_id is not None and match_id is None:
            return self.list_user_entities("invites", created_by_user_id)
        if match_id is not None and getattr(self.client, "ram_first", False):
            with self.atomic():
                collection = self.collection("invites")
                keys = self.client.invite_keys_for_match(collection.id, match_id)
                filters = [("match_id", "==", match_id)]
                if created_by_user_id is not None:
                    filters.append(("created_by_user_id", "==", created_by_user_id))
                eligible = []
                for offset in range(0, len(keys), 100):
                    refs = [collection.document(key) for key in keys[offset:offset + 100]]
                    eligible.extend(
                        _CachedSnapshot(ref, row)
                        for ref, row in zip(refs, self._get_all(refs))
                        if row and all(row.get(field) == value for field, _, value in filters)
                    )
                return self._collect("invites", filters, eligible)
        return self._list_all(
            "invites",
            [
                (k, "==", v)
                for k, v in {
                    "created_by_user_id": created_by_user_id,
                    "match_id": match_id,
                }.items()
                if v is not None
            ],
        )

    def add_game_version_error(self, error):
        self._put("game_version_errors", error.id, error)

    @staticmethod
    def _game_server_bug_summary(row):
        return {name: value for name, value in row.items()
                if name != "evidence" and not name.startswith("__bug_payload_")}

    def create_bug_report(self, row, *, rate_keys, idempotent=False):
        from game_platform.bug_reports import report_summary, prepare_report_limits
        with self.atomic():
            ref = self.ref("bug_reports", row["id"])
            if idempotent and (existing := self.raw_get(ref)) is not None:
                return existing
            self.assert_account_write_allowed([row.get("reporter_user_id")])
            limit_refs = {key: self.ref("bug_report_limits", key) for key in rate_keys}
            updates = prepare_report_limits({key: self.raw_get(ref) for key, ref in limit_refs.items()}, row)
            if updates is None:
                return False
            # One unindexed payload document keeps list/claim operations small.
            # JSON preserves diagnostic integers outside Firestore's int64 range.
            payload = json.dumps({key: row[key] for key in ("screenshot", "diagnostics")},
                                 ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            from game_platform.storage_quota import report
            report(self, row.get("reporter_user_id"), row["id"], "initial", row.get("initial_media", []),
                   len(payload.encode()) + len(row["text"].encode()))
            self.raw_put(ref.collection("body").document("report"), {"json": payload})
            if row.get("initial_media"):
                from game_platform.agent_attachments import put_media
                put_media(self, ref.collection("body"), "initial", row["initial_media"])
            self.raw_put(ref, report_summary(row))
            live_updates.feedback_changed(self, row)
            for key, data in updates.items():
                self.raw_put(limit_refs[key], data)
            return True

    def get_bug_report(self, report_id):
        ref = self.ref("bug_reports", report_id)
        # Fresh review reads avoid another process's one-second stale cache.
        header = self._read_doc(ref)
        if header is None or header.get("tombstone"):
            return None
        payload = self._read_doc(ref.collection("body").document("report"))
        if payload is None:
            raise ValueError("bug report evidence is incomplete")
        return {**header, **json.loads(payload["json"])}

    def feedback_metadata(self, user_id):
        index = user_entity_index.INDEXES["bug_reports"]
        user = self.ref("users", user_id)
        root = (self.raw_get(user) or {}).get(index.field, {})
        if not root.get("ready"):
            # Pre-index accounts have reports outside this tree. Project only
            # ordering and badge fields, never titles, evidence or messages.
            def legacy():
                from game_platform.bug_reports import feedback_group
                fields = ["id", "status", "automatic", "feedback_state", "commit", "created_at", "tombstone"]
                query = self.collection("bug_reports").select(fields).where(
                    filter=FieldFilter("reporter_user_id", "==", user_id))
                return [(row["id"], feedback_group(row), row["created_at"]) for doc in query.stream()
                        if (row := doc.to_dict()) and not row.get("tombstone") and not row.get("automatic")
                        and row.get("status") != "deleted" and row.get("created_at")]
            return self._cache.get_or_fetch(("query", "bug_reports", "metadata", user_id), legacy)
        return [entry for _, entry in user_entity_index.metadata(self, user, index, root)]

    def feedback_summaries(self, user_id, identifiers):
        from game_platform.bug_reports import public_summary
        refs = [self.ref("bug_reports", identifier) for identifier in identifiers]
        values = self._prefetch_refs(refs)
        return [public_summary(row) for ref in refs if (row := values.get(("doc", ref.path)))
                and row.get("reporter_user_id") == user_id and not row.get("automatic")
                and not row.get("tombstone") and row.get("status") != "deleted"]

    def user_feedback(self, user_id):
        from game_platform.bug_reports import public_summary
        query = self.collection("bug_reports").where(filter=FieldFilter("reporter_user_id", "==", user_id))
        rows = [public_summary(row) for doc in query.stream() if not (row := doc.to_dict()).get("automatic") and row.get("status") != "deleted"]
        return sorted(rows, key=lambda r: (r["created_at"], r["id"]), reverse=True)

    def feedback_events(self, report_id, after, user_id, *, approval=False):
        from game_platform.bug_reports import awaiting_decision, build_view

        ref = self.ref("bug_reports", report_id)
        row = self._read_doc(ref)
        if not row or row.get("tombstone") or (approval and not awaiting_decision(row)) or (user_id and (row.get("reporter_user_id") != user_id or row.get("automatic") or row["status"] == "deleted")):
            return None
        total = row.get("turn_count", 0)
        items = []
        if after < total:
            page = self._read_doc(ref.collection("body").document(f"turns-{after // 16}"))
            items = page["items"][after % 16:min(16, total - after // 16 * 16)]
        return {"items": items, "total": total, **build_view(row), "state": row.get("feedback_state") or row["status"]}

    def feedback_attachment(self, report_id, message, index, user_id, *, approval=False):
        from game_platform.bug_reports import awaiting_decision
        from game_platform.agent_attachments import get_media, valid_media_key
        if not valid_media_key(message, index):
            return None
        ref = self.ref("bug_reports", report_id)
        row = self._read_doc(ref)
        if (not row or row.get("tombstone") or row["status"] == "deleted" or row.get("automatic")
                or (approval and not awaiting_decision(row)) or (user_id and row.get("reporter_user_id") != user_id)):
            return None
        return get_media(self, ref.collection("body"), message, index)

    def list_bug_reports(self, *, status, limit, after=None, mail_stage=None):
        from game_platform.paging import page_size
        page_size(limit)
        filters = () if status is None else (("status", "==", status),)
        if mail_stage:
            filters += (("mail_stage", "==", mail_stage),)
        docs = self._run_query("bug_reports", filters, limit=limit + 1,
                               after=key(after) if after is not None else None, transaction=None)
        rows = [doc.to_dict() for doc in docs[:limit]]
        return rows, rows[-1]["id"] if len(docs) > limit else None

    def set_bug_report_status(self, report_id, change, *, changed_by, now):
        from game_platform.bug_reports import changed_report, conversation_event, notify_feedback
        ref = self.ref("bug_reports", report_id)
        with self.atomic():
            row = self.raw_get(ref)
            if row is None:
                return None
            updated = changed_report(row, change, changed_by=changed_by, now=now)
            event = conversation_event(row, change, now)
            if event:
                count = row.get("turn_count", 0)
                body = ref.collection("body")
                key = change.get("event_id")
                if key and self.raw_get(body.document("event-" + key)):
                    return row
                page = body.document(f"turns-{count // 16}")
                items = (self.raw_get(page) or {}).get("items", [])
                self.raw_put(page, {"items": [*items, {**event, "id": key or str(count + 1)}]})
                if "portal_reply" in change:
                    from game_platform.storage_quota import report
                    report(self, row["reporter_user_id"], report_id, key, change.get("attachments", []),
                           len(change["portal_reply"].encode()))
                if change.get("attachments"):
                    from game_platform.agent_attachments import put_media
                    put_media(self, body, key, change["attachments"])
                if key:
                    self.raw_put(body.document("event-" + key), {"turn": count + 1})
                updated = {**updated, "turn_count": count + 1}
                if not change.get("timeline", {}).get("historical"):
                    notify_feedback(self, updated, event, now)
            live_updates.feedback_changed(self, updated, row)
            row = updated
            self.raw_put(ref, row)
        return row

    def put_game_server_bug(self, row):
        """Persist failure evidence independently of the failed match operation.

        The row's exact JSON goes in small unindexed chunks. Write its header
        last, so a visible bug never points at an incomplete reproduction.
        An independent unit of work preserves the evidence when the outer
        game operation aborts, and respects irreversible deletion fences.
        """
        # Preserve independent error evidence, while serializing it against a
        # concurrent match purge. The failed outer operation must still abort.
        previous = getattr(self._local, "uow", None)
        self._local.uow = None
        try:
            with self.atomic():
                self.assert_account_write_allowed(match_id=row.get("match_id"))
                self._put_game_server_bug_record(row)
        finally:
            self._local.uow = previous

    def _put_game_server_bug_record(self, row):
        payload = json.dumps(row, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        chunks = [payload[start:start + 180_000]
                  for start in range(0, len(payload), 180_000)]
        ref = self.ref("game_server_bugs", row["id"])
        digest = hashlib.sha256(payload.encode("ascii")).hexdigest()
        # Content-addressed chunk ids keep retries/updates from corrupting a
        # previously visible row while a replacement is being written.
        for index, chunk in enumerate(chunks):
            chunk_ref = ref.collection("evidence").document(f"{digest}_{index:06}")
            self.raw_put(chunk_ref, {"text": chunk})
        header = self._game_server_bug_summary(row)
        header.update(__bug_payload_chunks=len(chunks), __bug_payload_sha256=digest)
        self.raw_put(ref, header)

    def _decode_game_server_bug(self, ref, header):
        if header is None or header.get("tombstone"):
            return None
        digest = header["__bug_payload_sha256"]
        parts = []
        for index in range(header["__bug_payload_chunks"]):
            chunk_ref = ref.collection("evidence").document(f"{digest}_{index:06}")
            # Reproduction reads deliberately bypass the match transaction and
            # stale cache, just like the independent writes above.
            chunk = self._read_doc(chunk_ref)
            if chunk is None:
                raise ValueError("game server bug evidence is incomplete")
            parts.append(chunk["text"])
        payload = "".join(parts)
        if hashlib.sha256(payload.encode("ascii")).hexdigest() != digest:
            raise ValueError("game server bug evidence checksum mismatch")
        row = json.loads(payload)
        # Reviews update the small header; the reproduction remains immutable.
        row.update(self._game_server_bug_summary(header))
        return row

    def get_game_server_bug(self, bug_id):
        ref = self.ref("game_server_bugs", bug_id)
        return self._decode_game_server_bug(ref, self._read_doc(ref))

    def list_game_server_bugs(self, *, examined, limit, after=None):
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        filters = () if examined is None else (("examined", "==", examined),)
        docs = self._query("game_server_bugs", filters, limit=limit + 1,
                           after=key(after) if after is not None else None)
        selected = docs[:limit]
        rows = [self._game_server_bug_summary(doc.to_dict()) for doc in selected]
        return rows, rows[-1]["id"] if len(docs) > limit else None

    def examine_game_server_bug(self, bug_id, review):
        ref = self.ref("game_server_bugs", bug_id)
        with self.atomic():
            header = self.raw_get(ref)
            if header is None:
                return None
            header = copy.deepcopy(header)
            # Verify immutable evidence before committing a terminal review.
            # A corrupt/missing chunk must leave the bug pending, rather than
            # acknowledge it and only then fail to construct the response.
            row = self._decode_game_server_bug(ref, header)
            if header.get("examined"):
                if header.get("review") != review:
                    raise ValueError("this game server bug was already examined")
            else:
                header.update(
                    examined=True,
                    examined_at=(review.get("examined_at")
                                 or dt.datetime.now(dt.timezone.utc).isoformat()),
                    review=copy.deepcopy(review),
                )
                self.raw_put(ref, header)
        row.update(self._game_server_bug_summary(header))
        return row

    def list_game_version_errors(self, *, game_id, version):
        return self._list(
            "game_version_errors",
            [("game_id", "==", game_id), ("game_version", "==", version)],
        )

    def put_game_test_seeds(self, record):
        self._put("game_test_seeds", record.game_id, record)

    def get_game_test_seeds(self, game_id):
        return self._get("game_test_seeds", game_id)

    def list_game_test_seeds(self):
        return self._list("game_test_seeds")

    def put_daily_seed_day(self, record):
        self._put("daily_seed_days", record.date, record)

    def get_daily_seed_day(self, date):
        return self._get("daily_seed_days", date)

    def list_daily_seed_days(self):
        return self._list("daily_seed_days")

    def put_daily_seed_attempt(self, record):
        self._put(
            "daily_seed_attempts", record.match_id, record,
            user_id=record.user_id, date=record.date,
        )

    def get_daily_seed_attempt(self, match_id):
        return self._get("daily_seed_attempts", match_id)

    def get_daily_seed_attempt_by_user_day(self, user_id, date):
        rows = self._list(
            "daily_seed_attempts",
            [("user_id", "==", user_id), ("date", "==", date)],
        )
        return rows[0] if rows else None

    def put_daily_seed_result(self, record):
        self._put(
            "daily_seed_results", f"{record.date}:{record.user_id}", record,
            date=record.date, user_id=record.user_id,
        )

    def get_daily_seed_result(self, date, user_id):
        return self._get("daily_seed_results", f"{date}:{user_id}")

    def list_daily_seed_results(self, date):
        return self._list("daily_seed_results", [("date", "==", date)])

    def put_daily_seed_streak(self, record):
        self._put("daily_seed_streaks", record.user_id, record)

    def get_daily_seed_streak(self, user_id):
        return self._get("daily_seed_streaks", user_id)

    def put_push_subscription(self, subscription):
        with self.atomic():
            self.assert_account_write_allowed([subscription.user_id])
            old = self.get_push_subscription_by_endpoint(subscription.endpoint)
            if old and old.id != subscription.id:
                self._delete("push_subscriptions", old.id)
            self.raw_put(
                self.ref("endpoints", subscription.endpoint), {"id": subscription.id}
            )
            self._put("push_subscriptions", subscription.id, subscription)

    def get_push_subscription(self, subscription_id):
        return self._get("push_subscriptions", subscription_id)

    def get_push_subscription_by_endpoint(self, endpoint):
        record = self.raw_get(self.ref("endpoints", endpoint))
        return self.get_push_subscription(record["id"]) if record else None

    def list_push_subscriptions(self, *, user_id):
        return self._list("push_subscriptions", [("user_id", "==", user_id)])

    def delete_push_subscription(self, subscription_id):
        with self.atomic():
            record = self.get_push_subscription(subscription_id)
            if record:
                self.raw_put(self.ref("endpoints", record.endpoint), None)
            self._delete("push_subscriptions", subscription_id)

    def delete_push_subscription_by_endpoint(self, endpoint):
        record = self.get_push_subscription_by_endpoint(endpoint)
        if record:
            self.delete_push_subscription(record.id)
