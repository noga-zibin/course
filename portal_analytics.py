"""One-minute Portal metrics. Only the analytics worker touches persistent storage."""
import collections
import contextvars
import hashlib
import json
import logging
import re
import threading
import time
import zlib

from game_platform.bug_reports import can_review_feedback
from game_platform.user_acquisition import Acquisition

WEEK = 7 * 24 * 60
LIVE_SECONDS = 65
DIMENSIONS = ("platform", "country", "trust")
ACTIONS = ("chat", "multiplayer", "pass_and_play", "computer", "video", "audio")
PAGES = frozenset(("games", "game", "matches", "match", "chats", "calls", "store", "local",
                   "daily-seed", "streak", "leaderboard", "record", "build", "feedback",
                   "approvals", "analytics", "account", "notifications"))
METRICS = {"live", "unique", "actions", "pages", *ACTIONS, *("page/" + page for page in PAGES)}
logger = logging.getLogger(__name__)

# FastAPI runs authentication and service operations in separate worker contexts.
# Share only this request's authenticated attribution through the ASGI state.
request_state = contextvars.ContextVar("analytics_request", default=None)


def identify(request, user):
    platform = request.headers.get("x-portal-platform")
    if not platform:  # Older releases predate the explicit platform header.
        agent = request.headers.get("user-agent", "").lower()
        if "mozilla/" in agent:
            platform = "web"
        elif "okhttp" in agent:
            platform = "android"
        elif "cfnetwork" in agent:
            platform = "ios"
    country = request.headers.get("x-portal-country", "").upper()
    trusted = can_review_feedback(user, request.app.state.bug_report_config)
    request.state.analytics_actor = (
        request.app.state.analytics,
        hashlib.sha256(user.id.encode()).hexdigest()[:32],
        (platform if platform in ("ios", "android", "web") else "unknown",
         country if re.fullmatch("[A-Z]{2}", country) else "unknown",
         "trusted" if trusted else "regular"),
    )


def after_commit(store, metric, *, seen=None):
    """Count exactly once after the winning transaction, including automatic starts."""
    actor = getattr(request_state.get(), "analytics_actor", None)
    if not actor:
        return
    analytics, uid, dimensions = actor

    def record():
        if seen is not None:
            analytics.heartbeat(uid, dimensions, seen)
        else:
            analytics.count(metric, dimensions)

    if getattr(store, "scalable", False):
        store._local.uow["after"].append(record)
    else:
        record()


def increment(counts, metric, dimensions, group=None):
    series = counts.setdefault(metric, {})
    for key, value in (("all", "all"), *zip(DIMENSIONS, dimensions)):
        values = series.setdefault(key, {})
        values[value] = values.get(value, 0) + 1
    if group:
        key, value = group
        values = series.setdefault(key, {})
        values[value] = values.get(value, 0) + 1


def aggregate(rows, metric, dimension, start, end):
    """Inclusive epoch minutes. Missing samples stay gaps, measured zero stays zero."""
    span = end - start + 1
    step = next(size for size in (1, 5, 15, 30, 60) if span <= 360 * size)
    n = (span + step - 1) // step
    covered = set()
    totals = collections.Counter()
    points = collections.defaultdict(dict)
    unique = collections.defaultdict(set)
    bucket_users = collections.defaultdict(set)
    position = DIMENSIONS.index(dimension) + 1 if dimension in DIMENSIONS else 0
    for minute, (counts, users) in rows.items():
        bucket = (minute - start) // step
        covered.add(bucket)
        if metric in ("unique", "live"):
            values = collections.Counter()
            for uid, seen in users.items():
                label = seen[position] if position else "all"
                unique[label].add(uid)
                if metric == "unique":
                    bucket_users[bucket, label].add(uid)
                else:
                    values[label] += 1
        else:
            values = counts.get(metric, {}).get(dimension, {})
        for label, count in values.items():
            totals[label] += count
            previous = points[label].get(bucket, 0)
            points[label][bucket] = max(previous, count) if metric == "live" else previous + count
    if metric == "unique":
        for (bucket, label), users in bucket_users.items():
            points[label][bucket] = len(users)
        totals.update({label: len(users) for label, users in unique.items()})
    if dimension == "all" and covered:
        totals.setdefault("all", 0)
    series = []
    for label in sorted(totals, key=lambda key: (-totals[key], key)):
        item = {"label": label, "total": totals[label]}
        if metric == "live":
            item["unique"] = len(unique[label])
        if len(series) < 10:
            item["points"] = [points[label].get(i, 0) if i in covered else None for i in range(n)]
        series.append(item)
    return {"start": start, "end": end, "step": step, "samples": len(rows), "series": series}


class Analytics:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.minute = int(clock() // 60)
        self.counts = {}
        self.seen = {}
        self.history = {}
        self.acquisition = Acquisition()
        self.account_worker = None
        self.pending = set()
        self.stopping = threading.Event()
        self.warming = False

    def _live(self, now):
        return {uid: row for uid, row in self.seen.items() if row[0] > now - LIVE_SECONDS}

    def _advance(self, now):
        minute = int(now // 60)
        if minute <= self.minute:
            return
        # Swap out the completed counters. Frozen minutes are safe to read outside the lock.
        self.seen = self._live((self.minute + 1) * 60 - 1)
        self.history[self.minute] = (self.counts, self.seen.copy())
        self.pending.add(self.minute)
        self.counts = {}
        self.minute = minute

    def heartbeat(self, uid, dimensions, seen):
        with self.lock:
            self._advance(self.clock())
            if uid not in self.seen or self.seen[uid][0] <= seen:
                self.seen[uid] = (seen, *dimensions)

    def count(self, metric, dimensions):
        with self.lock:
            self._advance(self.clock())
            increment(self.counts, metric, dimensions)
            if metric.startswith("page/"):
                increment(self.counts, "pages", dimensions, ("page", metric[5:]))
            else:
                increment(self.counts, "actions", dimensions, ("action", metric))

    def query(self, metric, dimension, start=None, end=None):
        with self.lock:
            now = self.clock()
            self._advance(now)
            end = self.minute if end is None else end
            start = end - WEEK + 1 if start is None else start
            if not 1 <= end - start + 1 <= WEEK:
                raise ValueError("Select a range of up to seven days")
            rows = self.history.copy()
            if start <= self.minute <= end:
                # Only the selected current counter can still change during aggregation.
                values = self.counts.get(metric, {}).get(dimension, {}).copy()
                rows[self.minute] = ({metric: {dimension: values}}, self._live(now))
            cutoff = self.minute - WEEK
        result = aggregate({m: row for m, row in rows.items() if start <= m <= end and m > cutoff},
                           metric, dimension, start, end)
        acquisition = self.acquisition.report(max(start, cutoff + 1), end)
        return {**result, "warming": self.warming or acquisition is None, "acquisition": acquisition}

    def start(self, storage, load_accounts=None):
        if load_accounts:
            self.acquisition.warming = True
            self.account_worker = threading.Thread(target=self.acquisition.warm, args=(load_accounts, self.stopping),
                                                   name="portal-acquisition", daemon=True)
            self.account_worker.start()
        self.storage = storage
        self.warming = True
        self.worker = threading.Thread(target=self._run, name="portal-analytics", daemon=True)
        self.worker.start()

    def close(self):
        self.stopping.set()
        self.worker.join(timeout=6)
        if self.account_worker:
            self.account_worker.join(timeout=1)
        if self.worker.is_alive():
            logger.warning("Analytics did not finish draining before shutdown")

    def restore(self, minute, row):
        counts, users = row
        with self.lock:
            if minute <= self.minute - WEEK or minute > self.minute:
                return
            if minute == self.minute or minute in self.pending:
                # A rolling deploy may split the same minute between two processes.
                target = self.counts if minute == self.minute else self.history[minute][0]
                for metric, groups in counts.items():
                    for dimension, values in groups.items():
                        dest = target.setdefault(metric, {}).setdefault(dimension, {})
                        for label, count in values.items():
                            dest[label] = dest.get(label, 0) + count
            else:
                self.history[minute] = row
            if minute >= self.minute - 2:
                for uid, seen in users.items():
                    if seen[0] > self.seen.get(uid, (0,))[0]:
                        self.seen[uid] = seen

    def flush(self, final=False):
        with self.lock:
            now = self.clock()
            self._advance(now)
            if final:
                self.history[self.minute] = (self.counts, self._live(now))
                self.pending.add(self.minute)
            cutoff = self.minute - WEEK
            for m in list(self.history):
                if m <= cutoff:
                    self.history.pop(m)
                    self.pending.discard(m)
            pending = sorted(self.pending)
        self.acquisition.expire(cutoff)
        for minute in pending:
            self.storage.save(minute, self.history[minute], cutoff)
            with self.lock:
                self.pending.discard(minute)
            if not final:
                self.stopping.wait(0.05)

    def _run(self):
        restored = set()
        while True:
            try:
                if self.warming:
                    for minute, row in self.storage.load(self.minute - WEEK):
                        # A paginated read can fail after the current minute was merged.
                        if minute not in restored:
                            self.restore(minute, row)
                            restored.add(minute)
                    restored.clear()
                    self.warming = False
                final = self.stopping.is_set()
                self.flush(final)
                if final:
                    self.storage.close()
                    return
                self.stopping.wait(60 - self.clock() % 60)
            except Exception:
                logger.exception("Portal analytics worker failed")
                if self.stopping.is_set():
                    return
                self.stopping.wait(5)


def encode(value):
    return zlib.compress(json.dumps(value, separators=(",", ":")).encode(), 1)


def decode(data):
    return json.loads(zlib.decompress(data))


class FirestoreMinutes:
    """Private single-writer collection. Pack 15 minutes per read during warm-up."""
    BLOCK = 15
    # Firestore provides ascending document ID scans without a custom index.
    # Reverse the fixed-width block number so the current block warms first.
    LAST_BLOCK = 999_999_999_999

    def __init__(self, client, namespace):
        self.client = client
        self.collection = client.collection(namespace + "_portal_analytics")
        self.blocks = {}
        self.parts = {}

    def close(self):
        # The underlying client belongs to the service.
        pass

    def load(self, cutoff):
        query = self.collection.order_by("__name__").limit(16)
        page = query
        chunks = []
        while docs := list(page.stream()):
            for doc in docs:
                reverse_block, part = map(int, doc.id.split("-"))
                block = self.LAST_BLOCK - reverse_block
                payload = doc.to_dict()
                chunks.append(payload["data"])
                if part + 1 < payload["parts"]:
                    continue
                self.parts[block] = len(chunks)
                if (block + 1) * self.BLOCK - 1 > cutoff:
                    rows = decode(b"".join(chunks))
                    if not self.blocks:
                        self.blocks[block] = rows
                    for m, row in rows.items():
                        yield int(m), row
                chunks = []
            if len(docs) < 16:
                break
            page = query.start_after({"__name__": docs[-1].reference})
            time.sleep(0.05)

    def save(self, minute, row, cutoff):
        block = minute // self.BLOCK
        rows = self.blocks.setdefault(block, {})
        rows[str(minute)] = row
        data = encode(rows)
        batch = self.client.batch()

        def ref(index, part):
            return self.collection.document(f"{self.LAST_BLOCK - index:012d}-{part:04d}")

        size = 750_000
        parts = (len(data) + size - 1) // size
        for part in range(parts):
            batch.set(ref(block, part), {"parts": parts, "data": data[part*size:(part+1)*size]})
        for part in range(parts, self.parts.get(block, 0)):
            batch.delete(ref(block, part))
        expired = sorted(b for b in self.parts if (b + 1) * self.BLOCK - 1 <= cutoff)[:8]
        for old in expired:
            for part in range(self.parts[old]):
                batch.delete(ref(old, part))
        batch.commit()
        self.parts[block] = parts
        for old in expired:
            del self.parts[old]
        self.blocks = {block: rows}


class LocalMinutes:
    """Keep local analytics separate from the JSON game snapshot and its save lock."""
    def __init__(self, path):
        self.path = path

    def close(self):
        self.db.close()

    def load(self, cutoff):
        import sqlite3
        self.db = sqlite3.connect(self.path)
        self.db.execute("CREATE TABLE IF NOT EXISTS analytics (minute INTEGER PRIMARY KEY, data BLOB)")
        for m, data in self.db.execute("SELECT * FROM analytics WHERE minute > ?", (cutoff,)):
            yield m, decode(data)

    def save(self, minute, row, cutoff):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO analytics VALUES (?, ?)", (minute, encode(row)))
            self.db.execute("DELETE FROM analytics WHERE minute <= ?", (cutoff,))
