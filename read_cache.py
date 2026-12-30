"""A stale-while-revalidate read cache in front of Firestore.

Query mode reads through to Firestore on every request. This cache keeps the
most recently read documents and query results in memory instead:

- a read is served from the cache whenever the entry is present;
- once an entry is older than [REFRESH_SECONDS], the next read still serves
  the cached value immediately and schedules one background refresh (at most
  one refresh per key per refresh window), so a value is never more than
  about a second stale -- which is what bounds the disagreement between
  processes when the platform runs on more than one VM;
- this process's own committed writes are written through at commit time, so
  a local read after a local write is never stale;
- the cache is LRU-evicted and capped at half the machine's RAM.

Transactional reads never touch this cache: a unit of work must read through
its Firestore transaction so conflict detection keeps working. The cache only
serves the store's non-transactional reads.
"""

import copy
from contextlib import contextmanager
from contextvars import ContextVar
import os
import queue
from game_platform.resource_events import limit_hit
import threading
import time
from collections import OrderedDict
from dataclasses import fields, is_dataclass

REFRESH_SECONDS = 1.0
_WORKERS = 4
_MAX_REFRESH_KEYS = 256
_REFRESH_BATCH = 32
_window: ContextVar[tuple[float, threading.Event] | None] = ContextVar("cache_refresh", default=None)


@contextmanager
def refresh_window(stop: threading.Event, seconds: float = 60):
    """Share one pacing budget across all stages of a background rebuild."""
    token = _window.set((time.monotonic() + seconds, stop))
    try:
        yield
    finally:
        _window.reset(token)


def refreshing() -> bool:
    return _window.get() is not None


@contextmanager
def cold_load():
    """A nested miss may hold a lock that foreground readers need."""
    token = _window.set(None)
    try:
        yield
    finally:
        _window.reset(token)


def pause_refresh(seconds: float) -> None:
    """Never delay a caller filling a cold cache or hold a lock across a pause."""
    window = _window.get()
    if window is None:
        return
    deadline, stop = window
    if stop.wait(max(0, min(seconds, deadline - time.monotonic()))):
        raise InterruptedError("Cache closed during refresh")


def paced_rows(rows):
    """Spread large in-memory rebuilds over about 45 seconds, in groups of 64."""
    if not refreshing() or len(rows) <= 64:
        yield from rows
        return
    delay = min(4, 45 / ((len(rows) - 1) // 64))
    for index, row in enumerate(rows):
        if index and index % 64 == 0:
            pause_refresh(delay)
        yield row


def default_max_bytes() -> int:
    """Half the machine's physical RAM."""
    try:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return 512 * 1024 * 1024
    return max(total // 2, 1024 * 1024)


def estimate_size(value) -> int:
    """Approximate in-memory size of a Firestore document payload."""
    # Cache fills visit every JSON value. Exact builtins avoid repeated
    # isinstance checks and generator frames; subclasses retain the fallback
    # below, with the same size accounting and recursive traversal.
    value_type = type(value)
    if value is None or value_type is bool or value_type is int or value_type is float:
        return 16
    if value_type is str or value_type is bytes:
        return 64 + len(value)
    if value_type is dict:
        size = 64
        for key, item in value.items():
            size += 64 + len(str(key)) + estimate_size(item)
        return size
    if value_type is list or value_type is tuple:
        size = 64
        for item in value:
            size += estimate_size(item)
        return size

    if value is None or isinstance(value, (bool, int, float)):
        return 16
    if isinstance(value, (str, bytes)):
        return 64 + len(value)
    if isinstance(value, dict):
        return 64 + sum(
            64 + len(str(k)) + estimate_size(v) for k, v in value.items()
        )
    if isinstance(value, (list, tuple)):
        return 64 + sum(estimate_size(v) for v in value)
    if is_dataclass(value) and not isinstance(value, type):
        return 64 + sum(64 + len(field.name) + estimate_size(getattr(value, field.name))
                        for field in fields(value))
    return 64


class _Entry:
    __slots__ = ("value", "size", "fresh_until", "refresh_after")

    def __init__(self, value, size, fresh_until, refresh_after):
        self.value = value
        self.size = size
        self.fresh_until = fresh_until
        self.refresh_after = refresh_after


class ReadCache:
    """Thread-safe LRU cache with background stale-while-revalidate refresh.

    Keys are opaque hashables; values are copied on read and write. A caller
    may supply a specialized copier for validated models. [submit] schedules
    background work; tests inject a synchronous submit, production uses a small
    daemon thread pool.
    """

    def __init__(
        self,
        *,
        max_bytes=None,
        refresh_seconds=REFRESH_SECONDS,
        clock=time.monotonic,
        submit=None,
        copy_value=copy.deepcopy,
        refresh_seconds_for_key=None,
    ):
        self._max_bytes = (
            default_max_bytes() if max_bytes is None else max_bytes
        )
        self._refresh_seconds = refresh_seconds
        self._refresh_seconds_for_key = refresh_seconds_for_key
        self._clock = clock
        self._entries: OrderedDict = OrderedDict()
        self._total_bytes = 0
        self._lock = threading.Lock()
        self._inflight: set = set()
        self._loading: dict = {}
        self._jobs: queue.Queue | None = None
        self._workers_started = False
        self._closed = False
        self._stop = threading.Event()
        self._submit = submit if submit is not None else self._enqueue
        self._copy_value = copy_value

    # -- reads -------------------------------------------------------------

    def get_or_fetch(self, key, fetch):
        """The cached value for [key]; [fetch] loads it on a miss and on
        background refreshes. A stale hit is served immediately and schedules
        at most one refresh per refresh window."""
        job = None
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                self._entries.move_to_end(key)
                if self._due_locked(key, entry):
                    job = lambda: self._refresh(key, fetch, entry)
                value = entry.value
            else:
                value = _MISSING
                loading = self._begin_load_locked(key)
        if job is not None:
            self._submit(job)
        if value is not _MISSING:
            return self._copy_value(value)
        try:
            if refreshing():
                with cold_load():
                    fresh = fetch()
            else:
                fresh = fetch()
            self._cache_loaded(key, fresh, loading)
            return fresh
        finally:
            self._end_loads({key: loading})

    def get_or_fetch_many(self, keys, fetch_many):
        """{key: value} for every key in [keys]. [fetch_many] takes the keys
        that must be loaded synchronously (cache misses) and returns a value
        for each of them; stale hits are served and refreshed in one batch."""
        keys = list(dict.fromkeys(keys))
        job = None
        with self._lock:
            values = {}
            missing = []
            stale = []
            for key in keys:
                entry = self._entries.get(key)
                if entry is None:
                    missing.append(key)
                    continue
                self._entries.move_to_end(key)
                values[key] = entry.value
                if self._due_locked(key, entry, mark=False):
                    stale.append(key)
            if stale:
                now = self._clock()
                due = []
                seen = {}
                for key in stale:
                    if len(self._inflight) >= _MAX_REFRESH_KEYS:
                        limit_hit("read_refresh_capacity")
                        break
                    if key not in self._inflight:
                        self._inflight.add(key)
                        self._entries[key].refresh_after = (
                            now + self._interval(key)
                        )
                        due.append(key)
                        seen[key] = self._entries[key]
                if due:
                    job = lambda: self._refresh_many(due, fetch_many, seen)
            loading = {key: self._begin_load_locked(key) for key in missing}
        if job is not None:
            self._submit(job)
        if missing:
            try:
                fetched = fetch_many(missing)
                for key in missing:
                    self._cache_loaded(key, fetched[key], loading[key])
                    values[key] = fetched[key]
            finally:
                self._end_loads(loading)
        return {key: self._copy_value(values[key]) for key in keys}

    # -- writes ------------------------------------------------------------

    def put(self, key, value, *, stale=False):
        """Store [value] under [key], optionally refreshing on the next read,
        evicting least-recently-used entries until the cache fits its budget.
        A single value larger than the whole budget is not cached."""
        size = estimate_size(value)
        with self._lock:
            self._loading.pop(key, None)
            self._put_locked(key, value, size)
            if stale and (entry := self._entries.get(key)) is not None:
                entry.fresh_until = entry.refresh_after = self._clock()

    def update_if_present(self, key, update):
        """Patch a cached value without fetching or extending its freshness.

        [update] must be a pure function: a concurrent write/refresh may make
        it retry with a newer value. Replacing the entry also prevents a
        refresh already in flight from restoring the pre-update snapshot.
        """
        while True:
            with self._lock:
                entry = self._entries.get(key)
                if entry is None:
                    return False
            value = update(self._copy_value(entry.value))
            size = estimate_size(value)
            with self._lock:
                if self._entries.get(key) is not entry:
                    continue
                self._put_locked(key, value, size)
                patched = self._entries.get(key)
                if patched is not None:
                    patched.fresh_until = entry.fresh_until
                    patched.refresh_after = entry.refresh_after
                return True

    def _put_locked(self, key, value, size, *, refresh_started=None):
        """Store a value while holding _lock, including conditional refreshes."""
        old = self._entries.pop(key, None)
        if old is not None:
            self._total_bytes -= old.size
        if self._total_bytes + size > self._max_bytes:
            limit_hit("read_cache_bytes")
        if size > self._max_bytes:
            return
        while self._entries and self._total_bytes + size > self._max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self._total_bytes -= evicted.size
        now = self._clock()
        interval = self._interval(key)
        due = now + interval
        if refresh_started is not None and interval >= 60:
            # Count batch time toward the normal refresh period. Leave a
            # cooldown even if a slow source took longer than its interval.
            due = max(refresh_started + interval, now + interval / 4)
        self._entries[key] = _Entry(
            self._copy_value(value),
            size,
            due,
            due,
        )
        self._total_bytes += size

    def drop_where(self, predicate):
        """Evict every entry whose key satisfies [predicate]."""
        with self._lock:
            for key in [k for k in self._entries if predicate(k)]:
                self._total_bytes -= self._entries.pop(key).size
            for key in [k for k in self._loading if predicate(k)]:
                del self._loading[key]

    def clear(self):
        """Evict everything; the next read of each key refetches."""
        with self._lock:
            self._entries.clear()
            self._loading.clear()
            self._total_bytes = 0

    # -- internals ---------------------------------------------------------

    def _begin_load_locked(self, key):
        # Keep identity even if a key is invalidated and another read starts.
        pending = self._loading.setdefault(key, [0])
        pending[0] += 1
        return pending

    def _cache_loaded(self, key, value, pending):
        size = estimate_size(value)
        with self._lock:
            if self._loading.get(key) is pending and key not in self._entries:
                self._put_locked(key, value, size)

    def _end_loads(self, loads):
        with self._lock:
            for key, pending in loads.items():
                pending[0] -= 1
                if not pending[0] and self._loading.get(key) is pending:
                    del self._loading[key]

    def _interval(self, key):
        if self._refresh_seconds_for_key is not None:
            return self._refresh_seconds_for_key(key)
        return self._refresh_seconds

    def _due_locked(self, key, entry, *, mark=True):
        """Whether [entry] should be refreshed now; marks it in flight.
        refresh_after throttles attempts to one per window even when a
        refresh fails and the entry stays stale."""
        now = self._clock()
        if (
            now < entry.fresh_until
            or now < entry.refresh_after
            or key in self._inflight
        ):
            return False
        if len(self._inflight) >= _MAX_REFRESH_KEYS:
            limit_hit("read_refresh_capacity")
            return False
        if mark:
            self._inflight.add(key)
            entry.refresh_after = now + self._interval(key)
        return True

    def _refresh(self, key, fetch, entry):
        try:
            with self._lock:
                if self._closed or self._entries.get(key) is not entry:
                    return
            started = self._clock()
            with refresh_window(self._stop, min(60, self._interval(key) / 2)):
                value = fetch()
            size = estimate_size(value)
            with self._lock:
                # Writes may replace or invalidate an entry mid-fetch. Check
                # identity and store under the same lock so an older snapshot
                # cannot undo either operation, including drop_where/clear.
                if not self._closed and self._entries.get(key) is entry:
                    self._put_locked(key, value, size, refresh_started=started)
        except Exception:
            pass  # Keep serving the stale value; the next window retries.
        finally:
            with self._lock:
                self._inflight.discard(key)

    def _refresh_many(self, keys, fetch_many, seen):
        try:
            # Short-lived document reads share this pool. Bound their total
            # pacing delay to 140 ms even at the 256-key backlog limit.
            for offset in range(0, len(keys), _REFRESH_BATCH):
                if offset and self._stop.wait(0.02):
                    return
                with self._lock:
                    batch = [k for k in keys[offset:offset + _REFRESH_BATCH]
                             if self._entries.get(k) is seen[k]]
                if not batch or self._closed:
                    continue
                fetched = fetch_many(batch)
                for key in batch:
                    value = fetched[key]
                    size = estimate_size(value)
                    with self._lock:
                        if self._entries.get(key) is seen[key]:
                            self._put_locked(key, value, size)
        except Exception:
            pass
        finally:
            with self._lock:
                self._inflight.difference_update(keys)

    def _enqueue(self, job):
        # The refresh pool starts lazily: most store instances (tests, short
        # lived tools) never schedule a refresh and never spawn threads.
        with self._lock:
            if self._closed:
                return
            if not self._workers_started:
                self._workers_started = True
                self._jobs = queue.Queue()
                for index in range(_WORKERS):
                    threading.Thread(
                        target=self._work_loop,
                        name=f"read-cache-refresh-{index}",
                        daemon=True,
                    ).start()
            jobs = self._jobs
        jobs.put(job)

    def _work_loop(self):
        while True:
            job = self._jobs.get()
            if job is None:
                return
            job()

    def close(self):
        self._stop.set()
        with self._lock:
            self._closed = True
            jobs = self._jobs if self._workers_started else None
        if jobs is not None:
            for _ in range(_WORKERS):
                jobs.put(None)


class _Missing:
    pass


_MISSING = _Missing()
