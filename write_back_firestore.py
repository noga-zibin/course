"""Single-owner RAM write-back adapter for Firestore.

One executor owns cache and transaction state. A separate worker persists
accepted batches in order. Pending writes are visible to reads and queries and
are pinned until they flush. Production waits for the accepted batch before acknowledging
writes. All writers for a namespace must still use the same adapter.
"""

import copy
from contextvars import copy_context
import datetime as dt
import logging
import math
import operator
import queue
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from functools import cmp_to_key

from google.api_core.exceptions import Aborted, AlreadyExists, ServiceUnavailable
from google.api_core.retry import Retry, if_exception_type
from google.cloud import firestore
from google.cloud.firestore_v1.field_path import get_nested_value

from game_platform.firestore_logging import log_firestore_attempt
from game_platform.observability import REQUEST_ID, timed_external
from game_platform.resource_events import limit_hit
from game_platform.read_cache import estimate_size

logger = logging.getLogger(__name__)
_MISS = object()


@dataclass
class _Pending:
    writes: dict
    size: int
    flushed: Future
    queued_at: float
    request_id: str | None


class WriteBackFirestore:
    """A RAM commit makes one complete store operation visible at once."""

    ram_first = True

    def __init__(self, client, *, max_cache_bytes=1024 * 1024 * 1024,
                 max_pending_bytes=64 * 1024 * 1024, flush_timeout=10, background_indexes=False, durable=False):
        self.durable = durable
        self.native = client
        if isinstance(client, firestore.Client) and hasattr(client, "operation_logger"):
            client.operation_logger = self.log_operation
        self._rpc = {"timeout": 5, "retry": None} if isinstance(client, firestore.Client) else {}
        # Query.stream() consults the retry predicate if the response stream
        # fails, even when the caller passed None to disable SDK retries.
        self._stream_rpc = (
            {**self._rpc, "retry": Retry(predicate=if_exception_type())} if self._rpc else {}
        )
        self._cache = OrderedDict()
        self._cache_bytes = 0
        self._max_cache_bytes = max_cache_bytes
        self._max_pending_bytes = max_pending_bytes
        self._pending = deque()
        self._sealed = False
        self.handoff_commits = None
        self._dirty = {}
        self._background_indexes = background_indexes
        self._loading_keys = {}
        self._complete_keys = {}
        self._complete_documents = {}
        self._portal_queries = OrderedDict()
        self._portal_query_kinds = {}
        self._invite_matches = {}
        self._invites_by_match = {}
        self._pending_bytes = 0
        self._active = set()
        self._transactions = threading.local()
        self._flush_timeout = flush_timeout
        self._owner = ThreadPoolExecutor(max_workers=1, thread_name_prefix="firestore-cache")
        self._batch_lock = threading.Lock()
        self._open_batch = None
        self._game_collections = set()
        self._flush_queue = queue.SimpleQueue()
        self._stopping = threading.Event()
        self._writer = threading.Thread(target=self._write, name="firestore-write-back", daemon=True)
        self._writer.start()

    log_operation = staticmethod(log_firestore_attempt)

    def _run(self, operation, *args):
        return self._owner.submit(copy_context().run, operation, *args).result()

    def warm_namespace(self, namespace, retired_matches_path):
        """Load authoritative membership and small counters before accepting writes."""
        self._run(self._warm_namespace, namespace, retired_matches_path)

    def _warm_namespace(self, namespace, retired_matches_path):
        counters = f"{namespace}_counters"
        if counters in self._complete_documents:
            return
        kinds = (
            "invites", "user_codes", "game_codes", "retired_match_codes", "matches", "account_deletion_fences",
            "match_deletion_fences", "requests", "jobs", "outbox", "token_ledger_pending",
            "invite_history", "funnel_events", "push_subscriptions",
            "matchmaking", "cleanup", "users", "recruitment_nodes",
            "experiments", "experiment_assignments", "experiment_events",
            "messenger_rooms", "messenger_events", "messenger_receipts", "messenger_discovery", "identities",
        )
        paths = [f"{namespace}_{kind}" for kind in kinds] + [retired_matches_path]
        # Finish each collection before its first indexed read or accepted
        # write. Public responses can use their prepared cache in the meantime.
        pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="firestore-warm")
        try:
            self._loading_keys.update((path, pool.submit(self._load_keys, path)) for path in paths)
        finally:
            pool.shutdown(wait=False)
        if not self._background_indexes:
            for path in paths:
                self._finish_keys(path)
        for kind in ("push_subscriptions", "experiments", "experiment_events"):
            self._portal_query_kinds[f"{namespace}_{kind}"] = kind
        self._complete_documents[counters] = {
            row.id: row.to_dict()
            for row in self.native.collection(counters).stream(**self._stream_rpc)
        }

        self._warm_games(namespace)

    def _warm_games(self, namespace):
        """The fenced standby uses the bounded read-through cache for code and history."""
        collections = {f"{namespace}_games", f"{namespace}_translation_bundles"}
        if not self._sealed:
            self._game_collections = {f"{namespace}_games", f"{namespace}_game_versions"}
            collections.update(self._game_collections)
        for collection in sorted(collections):
            documents = self._complete_documents.setdefault(collection, {})
            page = self.native.collection(collection).order_by("__name__").limit(32)
            query = page
            while True:
                rows = list(query.stream(**self._stream_rpc))
                bodies = []
                for row in rows:
                    data = row.to_dict()
                    documents[row.id] = data
                    if collection not in self._game_collections:
                        continue
                    body = row.reference.collection("body")
                    self._complete_documents.setdefault(row.reference.path + "/body", {})
                    bodies.extend(body.document(f"{i:06}") for i in range(data.get("body_chunks", 0)))
                for offset in range(0, len(bodies), 32):
                    for chunk in self.native.get_all(bodies[offset:offset + 32], **self._rpc):
                        parent, name = chunk.reference.path.rsplit("/", 1)
                        if chunk.exists:
                            self._complete_documents[parent][name] = chunk.to_dict()
                if len(rows) < 32:
                    break
                query = page.start_after({"__name__": rows[-1].reference})
            logger.info("Warmed %d documents in %s", len(documents), collection)

    def _is_game_body(self, collection):
        parts = collection.split("/")
        return len(parts) == 3 and parts[0] in self._game_collections and parts[2] == "body"

    def _finish_keys(self, path):
        pending = self._loading_keys.get(path)
        if pending is None:
            return
        if pending.done() and pending.exception() is not None:
            # A transient scan failure must not install a partial registry.
            keys, matches = self._load_keys(path)
        else:
            keys, matches = pending.result()
        self._complete_keys[path] = keys
        for invite, match_id in matches.items():
            self._update_invite_match(path, invite, match_id)
        del self._loading_keys[path]

    def pause_writes(self):
        self._sealed = True

    def activate_writes(self):
        self._sealed = False

    def track_handoffs(self):
        # Record durable commit times, including writes already pending when
        # the standby began reading. Only document paths are retained.
        self.handoff_commits = {}

    def changes_since(self, started):
        # Called after the writer is sealed and joined.
        log = self.handoff_commits
        if log is None:
            return None
        return sorted(path for path, stamp in log.items() if stamp >= started)

    def reconcile_indexes(self, paths):
        """Repair changed membership/counters after the previous writer's flush."""
        def reconcile():
            self._portal_queries.clear()
            refs = []
            for path in paths:
                collection, name = path.rsplit("/", 1)
                self._finish_keys(collection)
                if self._is_game_body(collection):
                    self._complete_documents.setdefault(collection, {})
                if path in self._cache:
                    _, size = self._cache.pop(path)
                    self._cache_bytes -= size
                if collection in self._complete_keys or collection in self._complete_documents:
                    refs.append(self.native.collection(collection).document(name))
            for offset in range(0, len(refs), 100):
                batch = refs[offset:offset + 100]
                rows = {row.reference.path: row.to_dict() for row in self.native.get_all(batch)}
                for ref in batch:
                    collection, name = ref.path.rsplit("/", 1)
                    value = rows.get(ref.path)
                    if collection in self._complete_documents:
                        documents = self._complete_documents[collection]
                        if value is None:
                            documents.pop(name, None)
                        else:
                            documents[name] = value
                    else:
                        invites = collection.endswith("_invites")
                        keys = self._complete_keys[collection]
                        if value is None:
                            keys.pop(name, None)
                        else:
                            keys[name] = not (invites and value.get("tombstone"))
                        if invites:
                            self._update_invite_match(collection, name,
                                                      (value or {}).get("match_id") if keys.get(name) else None)
        self._run(reconcile)

    def _load_keys(self, path):
        keys = {}
        matches = {}
        invites = path.endswith("_invites")
        fields = ["tombstone", "match_id"] if invites else ["__name__"]
        page = self.native.collection(path).select(fields).order_by("__name__").limit(1000)
        query = page
        while True:
            rows = list(query.stream(**self._stream_rpc))
            for row in rows:
                if not invites:
                    keys[row.id] = True
                    continue
                data = row.to_dict() or {}
                keys[row.id] = not data.get("tombstone")
                if keys[row.id] and data.get("match_id") is not None:
                    matches[row.id] = data["match_id"]
            if len(rows) < 1000:
                break
            query = page.start_after({"__name__": rows[-1].reference})
        return keys, matches

    def _update_invite_match(self, collection, invite, match_id):
        old_match = self._invite_matches.pop((collection, invite), None)
        if old_match is not None:
            old_key = (collection, old_match)
            old_invites = self._invites_by_match[old_key]
            old_invites.discard(invite)
            if not old_invites:
                del self._invites_by_match[old_key]
        if match_id is not None:
            self._invite_matches[collection, invite] = match_id
            self._invites_by_match.setdefault((collection, match_id), set()).add(invite)

    def invite_keys_for_match(self, collection, match_id):
        transaction = self._current_transaction()

        def lookup():
            self._finish_keys(collection)
            if transaction is not None:
                transaction.queries.add(collection)
            return sorted(self._invites_by_match.get((collection, match_id), ()))

        return self._run(lookup)

    def _key_exists(self, ref, transaction):
        path = ref.path
        if transaction is not None:
            if path in transaction.writes:
                value = transaction.writes[path][1]
                return value is not None and not value.get("tombstone")
            transaction.reads.add(path)
        collection, name = path.rsplit("/", 1)
        self._finish_keys(collection)
        return self._complete_keys[collection].get(name, False)

    def key_exists(self, ref):
        return self._run(self._key_exists, ref, self._current_transaction())

    def _write(self):
        while not self._stopping.is_set():
            pending = self._flush_queue.get()
            if pending is None:
                return
            # Give concurrent publishers one brief window to replace queued values.
            self._stopping.wait(0.01)
            with self._batch_lock:
                if self._open_batch is pending:
                    self._open_batch = None
            delay = 0.1
            while not self._stopping.is_set():
                try:
                    batch = self.native.batch()
                    for ref, value in pending.writes.values():
                        if value is None:
                            batch.delete(ref)
                        else:
                            batch.set(ref, value)
                    token = REQUEST_ID.set(pending.request_id)
                    try:
                        batch.commit(**self._rpc)
                    finally:
                        REQUEST_ID.reset(token)
                except Exception as error:
                    limit_hit("write_retry")
                    logger.warning("RAM write-back retry after %s", type(error).__name__)
                    self._stopping.wait(delay)
                    delay = min(delay * 2, 5)
                else:
                    if self.handoff_commits is not None:
                        stamp = time.monotonic_ns()
                        self.handoff_commits.update(dict.fromkeys(pending.writes, stamp))
                    pending.flushed.set_result(None)
                    break

    def _remember(self, path, value):
        if path.rsplit("/", 1)[0] in self._complete_documents:
            return
        if self._max_cache_bytes is None:
            self._cache[path] = (value, 0)
            return
        size = len(path) + estimate_size(value)
        if path in self._cache:
            self._cache_bytes -= self._cache.pop(path)[1]
        if self._cache_bytes + size > self._max_cache_bytes:
            limit_hit("write_cache_bytes")
        if size <= self._max_cache_bytes:
            self._cache[path] = (value, size)
            self._cache_bytes += size
        while self._cache_bytes > self._max_cache_bytes:
            _, (_, evicted_size) = self._cache.popitem(last=False)
            self._cache_bytes -= evicted_size

    def _reap(self):
        while self._pending and self._pending[0].flushed.done():
            item = self._pending.popleft()
            self._pending_bytes -= item.size
            for path, (_, value) in item.writes.items():
                if self._dirty[path] is item:
                    del self._dirty[path]
                    self._remember(path, value)

    def _cached(self, path):
        if path in self._dirty:
            return self._dirty[path].writes[path][1]
        collection, name = path.rsplit("/", 1)
        self._finish_keys(collection)
        if collection in self._complete_documents:
            return self._complete_documents[collection].get(name)
        if collection in self._complete_keys:
            active = self._complete_keys[collection].get(name)
            if active is None:
                return None
            if not active:
                # Invite tombstones contain only this flag. The code can be
                # reused as soon as the release commits in RAM.
                return {"tombstone": True}
        if path in self._cache:
            value, size = self._cache[path]
            # Firestore TTL removes these records independently of this process.
            collection = path.split("/", 1)[0]
            if (value and collection.endswith(("_requests", "_verifications", "_verification_limits"))
                    and isinstance(value.get("expires_at"), dt.datetime)
                    and value["expires_at"] <= dt.datetime.now(dt.UTC)):
                del self._cache[path]
                self._cache_bytes -= size
                return _MISS
            self._cache.move_to_end(path)
            return value
        return _MISS

    def _read(self, ref, kwargs):
        self._reap()
        value = self._cached(ref.path)
        if value is _MISS:
            with timed_external("firestore"):
                value = ref.get(**{**self._rpc, **kwargs}).to_dict()
            self._remember(ref.path, value)
        return value

    def _read_for(self, ref, transaction, kwargs):
        if transaction is not None:
            if ref.path in transaction.writes:
                return transaction.writes[ref.path][1]
            transaction.reads.add(ref.path)
        return self._read(ref, kwargs)

    def _read_many(self, refs, transaction):
        self._reap()
        if transaction is not None:
            transaction.reads.update(ref.path for ref in refs)
        values = {ref.path: self._cached(ref.path) for ref in refs}
        if transaction is not None:
            values.update({path: data for path, (_, data) in transaction.writes.items() if path in values})
        missing = {ref.path: ref.native for ref in refs if values[ref.path] is _MISS}
        if missing:
            with timed_external("firestore"):
                fetched = {row.reference.path: row.to_dict()
                           for row in self.native.get_all(list(missing.values()), **self._rpc)}
            for path in missing:
                values[path] = fetched.get(path)
                self._remember(path, values[path])
        return [_Snapshot(ref, values[ref.path]) for ref in refs]

    def _publish(self, writes, transaction=None):
        if self._sealed:
            raise ServiceUnavailable("Firestore writer is shutting down")
        if transaction is not None and transaction.changed:
            raise Aborted("Another operation changed the in-memory store")
        self._reap()
        if not writes:
            return
        size = sum(len(path) + estimate_size(value) for path, (_, value) in writes.items())
        collections = {path.rsplit("/", 1)[0] for path in writes}
        for collection in collections:
            self._finish_keys(collection)
        invalidated = set()
        for path, (_, value) in writes.items():
            collection = path.rsplit("/", 1)[0]
            kind = self._portal_query_kinds.get(collection)
            if kind == "experiment_events":
                previous = self._cached(path)
                if previous is _MISS or any(
                    record and record.get("kind") == "signup" for record in (previous, value)
                ):
                    invalidated.add(collection)
            elif kind is not None:
                invalidated.add(collection)
        with self._batch_lock:
            item = self._open_batch
            replaced = 0
            if item is not None:
                replaced = sum(len(path) + estimate_size(item.writes[path][1])
                               for path in writes.keys() & item.writes.keys())
                if (len(item.writes.keys() | writes.keys()) > 450
                        or item.size + size - replaced > 2 * 1024 * 1024):
                    item = None
                    replaced = 0
            growth = size - replaced
            if self._pending_bytes + growth > self._max_pending_bytes:
                limit_hit("pending_write_bytes")
                raise ServiceUnavailable("Firestore write-back queue is full")
            if item is None:
                item = _Pending(dict(writes), size, Future(), time.monotonic(), REQUEST_ID.get())
                self._pending.append(item)
                self._open_batch = item
                self._flush_queue.put(item)
            else:
                item.writes.update(writes)
                item.size += growth
                if item.request_id != REQUEST_ID.get():
                    item.request_id = None
            self._pending_bytes += growth
        for other in self._active:
            if other is not transaction and (
                not other.reads.isdisjoint(writes) or not other.queries.isdisjoint(collections)
            ):
                other.changed = True
        self._dirty.update(dict.fromkeys(writes, item))
        for path, (_, value) in writes.items():
            collection, name = path.rsplit("/", 1)
            if collection in self._complete_keys:
                keys = self._complete_keys[collection]
                if value is None:
                    keys.pop(name, None)
                else:
                    keys[name] = not (collection.endswith("_invites") and value.get("tombstone"))
            if collection.endswith("_invites"):
                self._update_invite_match(collection, name, (value or {}).get("match_id"))
            if self._is_game_body(collection):
                self._complete_documents.setdefault(collection, {})
            if collection in self._complete_documents:
                documents = self._complete_documents[collection]
                if value is None:
                    documents.pop(name, None)
                else:
                    documents[name] = value
        if invalidated:
            for key in list(self._portal_queries):
                if key[0] in invalidated:
                    del self._portal_queries[key]

        return item.flushed

    def _acknowledge(self, flushed):
        # Wait outside the cache owner so concurrent reads and writes can proceed.
        if self.durable and flushed is not None:
            try:
                flushed.result(timeout=self._flush_timeout)
            except TimeoutError:
                limit_hit("write_flush_timeout")
                raise ServiceUnavailable("Firestore has not acknowledged this write") from None

    def _wait_for(self, pending):
        try:
            pending.flushed.result(timeout=self._flush_timeout)
        except TimeoutError:
            limit_hit("write_flush_timeout")
            raise ServiceUnavailable("Firestore write-back has not caught up") from None
        self._reap()

    def _drain(self):
        if self._pending:
            self._wait_for(self._pending[-1])

    def _query(self, query, transaction):
        self._reap()
        collection_path = query.collection_path
        if transaction is not None:
            transaction.queries.add(collection_path)
        spec = query.spec
        if collection_path in self._complete_documents:
            collection = self.collection(collection_path)
            snapshots = (_Snapshot(collection.document(name), value)
                         for name, value in self._complete_documents[collection_path].items())
            rows = (row for row in snapshots if spec.includes(row))
            return sorted(rows, key=cmp_to_key(spec.compare))[:spec.limit]
        kind = self._portal_query_kinds.get(collection_path)
        if kind is None or kind == "experiment_events" and not any(
            f.field_path == "kind" and _operator(f) == "==" and f.value == "signup"
            for f in spec.filters
        ):
            return self._query_remote(query)
        filters = tuple((f.field_path, _operator(f), _key(f.value)) for f in spec.filters)
        key = (collection_path, filters, spec.orders, spec.limit, spec.after, spec.projection)
        if key not in self._portal_queries:
            self._portal_queries[key] = self._query_remote(query)
            if len(self._portal_queries) > 4096:
                self._portal_queries.popitem(last=False)
        self._portal_queries.move_to_end(key)
        return self._portal_queries[key]

    def _query_remote(self, query):
        collection_path = query.collection_path
        pending = {path: batch.writes[path] for path, batch in self._dirty.items()
                   if path.rsplit("/", 1)[0] == collection_path}
        native, spec = query.native, query.spec
        if pending and spec.limit is not None:
            # Each pending document can displace one remote result. Fetch that
            # many extras so deletes and filter changes cannot underfill a page.
            native = native.limit(spec.limit + len(pending))
        with timed_external("firestore"):
            rows = [_Snapshot(_Document(self, row.reference), row.to_dict())
                    for row in native.stream(**self._stream_rpc) if row.reference.path not in pending]
        # A field projection must never replace a complete cached document.
        if not spec.projection:
            for row in rows:
                self._remember(row.reference.path, row.value)
        if not pending:
            return rows
        for ref, value in pending.values():
            if value is not None:
                row = _Snapshot(_Document(self, ref), value)
                if spec.includes(row):
                    rows.append(row)
        return sorted(rows, key=cmp_to_key(spec.compare))[:spec.limit]

    def collection(self, name):
        return _Collection(self, self.native.collection(name), name)

    def transaction(self):
        return _Transaction(self)

    def get_all(self, refs, transaction=None):
        return self._run(self._read_many, list(refs), self._current_transaction(transaction))

    def _current_transaction(self, transaction=None):
        return transaction if transaction is not None else getattr(self._transactions, "current", None)

    def flush(self):
        self._run(self._drain)

    def persisted_schema(self, namespace):
        """The health probe deliberately checks connectivity to the backing store."""
        return self.native.collection(namespace + "_meta").document("schema").get(**self._rpc)

    def write_back_health(self):
        def check():
            self._reap()
            if self._pending and time.monotonic() - self._pending[0].queued_at >= 30:
                return "Firestore write-back is behind"
            return None
        pending = self._owner.submit(check)
        try:
            return pending.result(timeout=5)
        except TimeoutError:
            pending.cancel()
            return "Firestore cache owner is unavailable"

    def close(self, *, handoff=False):
        def seal_and_drain():
            self._sealed = True
            if handoff and self._pending:
                # The writer retries in order. Do not release ownership while
                # accepted writes still exist only in this process.
                self._pending[-1].flushed.result()
            self._drain()

        try:
            self._run(seal_and_drain)
        finally:
            self._stopping.set()
            self._flush_queue.put(None)
            self._owner.shutdown()
            wait(self._loading_keys.values())
            self._writer.join(timeout=self._flush_timeout)


@dataclass
class _Snapshot:
    reference: "_Document"
    value: dict | None

    @property
    def exists(self):
        return self.value is not None

    @property
    def id(self):
        return self.reference.id

    def to_dict(self):
        return copy.deepcopy(self.value)


class _Document:
    def __init__(self, cache, native):
        self.cache, self.native = cache, native
        self.id, self.path = native.id, native.path

    def collection(self, name):
        return _Collection(self.cache, self.native.collection(name), f"{self.path}/{name}")

    def get(self, transaction=None, **kwargs):
        transaction = self.cache._current_transaction(transaction)
        return _Snapshot(self, self.cache._run(self.cache._read_for, self.native, transaction, kwargs))

    def set(self, value, merge=False):
        transaction = self.cache._current_transaction()
        if transaction is not None:
            if merge:
                existing = self.get().to_dict() or {}
                _merge(existing, value)
                value = existing
            transaction.set(self, value)
            return

        def save():
            if merge:
                existing = copy.deepcopy(self.cache._read(self.native, {}) or {})
                _merge(existing, value)
                return self.cache._publish({self.path: (self.native, existing)})
            return self.cache._publish({self.path: (self.native, copy.deepcopy(value))})
        self.cache._acknowledge(self.cache._run(save))

    def delete(self):
        transaction = self.cache._current_transaction()
        if transaction is not None:
            transaction.delete(self)
            return
        self.cache._acknowledge(self.cache._run(self.cache._publish, {self.path: (self.native, None)}))


def _merge(target, updates):
    for field, value in updates.items():
        if value is firestore.DELETE_FIELD:
            target.pop(field, None)
        elif isinstance(value, dict) and value:
            child = target.get(field)
            if not isinstance(child, dict):
                child = {}
            _merge(child, value)
            target[field] = child
        else:
            target[field] = copy.deepcopy(value)


def _field(row, name):
    if name == "__name__":
        return row.id
    try:
        return get_nested_value(name, row.value)
    except KeyError:
        return _MISS


def _key(value):
    """Order the Firestore value types used by indexed application fields."""
    if value is None:
        return (0,)
    if isinstance(value, bool):
        return (1, value)
    if isinstance(value, (int, float)):
        return (2, 0) if isinstance(value, float) and math.isnan(value) else (2, 1, value)
    if isinstance(value, dt.datetime):
        return (3, value)
    if isinstance(value, str):
        return (4, value)
    if isinstance(value, bytes):
        return (5, value)
    if hasattr(value, "path"):
        return (6, value.path)
    if isinstance(value, (list, tuple)):
        return (7, tuple(map(_key, value)))
    if isinstance(value, dict):
        return (8, tuple((k, _key(v)) for k, v in sorted(value.items())))
    raise TypeError("Unsupported Firestore query value")


_COMPARE = {
    "<": operator.lt, "<=": operator.le, "==": operator.eq,
    "!=": operator.ne, ">": operator.gt, ">=": operator.ge,
}


def _operator(condition):
    op = condition.op_string
    if isinstance(op, str):
        return op
    return {"IS_NULL": "==", "IS_NAN": "==", "IS_NOT_NULL": "!=",
            "IS_NOT_NAN": "!="}[op.name]


def _matches(row, condition):
    field, op, expected = condition.field_path, _operator(condition), condition.value
    actual = _field(row, field)
    if actual is _MISS:
        return False
    if field == "__name__" and hasattr(expected, "id"):
        expected = expected.id
    if op == "!=" and actual is None:
        return False
    if op in _COMPARE:
        return _COMPARE[op](_key(actual), _key(expected))
    if op == "array_contains":
        return isinstance(actual, list) and _key(expected) in set(map(_key, actual))
    if op == "array_contains_any":
        return isinstance(actual, list) and not set(map(_key, actual)).isdisjoint(map(_key, expected))
    if op == "in":
        return _key(actual) in set(map(_key, expected))
    if op == "not-in":
        return actual is not None and None not in expected and _key(actual) not in set(map(_key, expected))
    raise ValueError(f"Unsupported Firestore filter operator {op!r}")


@dataclass(frozen=True)
class _QuerySpec:
    filters: tuple = ()
    orders: tuple = ()
    limit: int | None = None
    after: tuple = ()
    projection: tuple = ()

    def normalized_orders(self):
        direction = self.orders[-1][1] if self.orders else "ASCENDING"
        fields = {field for field, _ in self.orders}
        implicit = {f.field_path for f in self.filters
                    if _operator(f) in ("<", "<=", ">", ">=", "!=", "not-in")}
        orders = self.orders + tuple((field, direction) for field in sorted(implicit - fields))
        if "__name__" not in fields | implicit:
            orders += (("__name__", direction),)
        return orders

    def includes(self, row):
        orders = self.normalized_orders()
        if any(_field(row, name) is _MISS for name, _ in orders):
            return False
        if not all(_matches(row, condition) for condition in self.filters):
            return False
        for (field, direction), cursor_value in zip(orders, self.after):
            value = _key(_field(row, field))
            if value != cursor_value:
                return value < cursor_value if direction == "DESCENDING" else value > cursor_value
        return not self.after

    def compare(self, left, right):
        for field, direction in self.normalized_orders():
            a, b = _key(_field(left, field)), _key(_field(right, field))
            if a != b:
                return -1 if (a < b) != (direction == "DESCENDING") else 1
        return 0


class _Query:
    def __init__(self, cache, native, collection_path, spec=None):
        self.cache, self.native = cache, native
        self.collection_path = collection_path
        self.spec = spec or _QuerySpec()

    def _with(self, native, **changes):
        return _Query(self.cache, native, self.collection_path, replace(self.spec, **changes))

    def select(self, fields):
        return self._with(self.native.select(fields), projection=tuple(fields))

    def where(self, *, filter):
        return self._with(self.native.where(filter=filter), filters=(*self.spec.filters, filter))

    def order_by(self, field, direction="ASCENDING"):
        return self._with(self.native.order_by(field, direction=direction),
                          orders=(*self.spec.orders, (field, direction)))

    def limit(self, count):
        return self._with(self.native.limit(count), limit=count)

    def start_after(self, cursor):
        query = self
        if isinstance(cursor, _Snapshot):
            for field, direction in self.spec.normalized_orders()[len(self.spec.orders):]:
                query = query.order_by(field, direction)
            cursor = {name: cursor.reference if name == "__name__" else _field(cursor, name)
                      for name, _ in query.spec.orders}
        values = []
        for field, _ in query.spec.orders[:len(cursor)]:
            value = cursor[field]
            values.append(_key(value.id if field == "__name__" and hasattr(value, "id") else value))
        remote = {name: value.native if isinstance(value, _Document) else value
                  for name, value in cursor.items()}
        return query._with(query.native.start_after(remote), after=tuple(values))

    def stream(self, transaction=None):
        transaction = self.cache._current_transaction(transaction)
        return self.cache._run(self.cache._query, self, transaction)


class _Collection(_Query):
    @property
    def id(self):
        return self.native.id

    def document(self, name):
        return _Document(self.cache, self.native.document(name))



class _Transaction:
    """Optimistic local validation over the store's existing unit of work."""

    id = None

    def __init__(self, cache):
        self.cache = cache
        self.in_progress = False
        self.writes = {}
        self.creates = set()
        self.reads = set()
        self.queries = set()
        self.changed = False

    def _begin(self, retry_id=None):
        self.cache._run(self.cache._active.add, self)
        self.cache._transactions.current = self
        self.in_progress = True

    @property
    def has_direct_writes(self):
        return bool(self.writes)

    def set(self, ref, value):
        self.writes[ref.path] = (ref.native, copy.deepcopy(value))

    def delete(self, ref):
        self.writes[ref.path] = (ref.native, None)

    def create(self, ref, value):
        self.set(ref, value)
        self.creates.add(ref.path)

    def _commit(self):
        def accept():
            for path in self.creates:
                if self.cache._read(self.writes[path][0], {}) is not None:
                    raise AlreadyExists(path)
            return self.cache._publish(self.writes, self)
        flushed = self.cache._run(accept)
        self._clean_up()
        self.cache._acknowledge(flushed)

    def _rollback(self):
        self._clean_up()

    def _clean_up(self):
        self.cache._run(self.cache._active.discard, self)
        self.cache._transactions.current = None
        self.writes = {}
        self.creates.clear()
        self.reads.clear()
        self.queries.clear()
        self.changed = False
        self.in_progress = False
