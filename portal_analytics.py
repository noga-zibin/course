"""One-minute Portal metrics. One background writer and range-bounded historical reads."""
import base64
import collections
import concurrent.futures
import contextvars
import hashlib
import hmac
import itertools
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
import zlib

from game_platform.bug_reports import can_review_feedback
from game_platform.user_acquisition import Acquisition

DAY = 24 * 60
WEEK = 7 * DAY
LIVE_SECONDS = 65
DIMENSIONS = ("platform", "country", "trust")
ACTIONS = ("chat", "multiplayer", "pass_and_play", "computer", "video", "audio")
PAGES = frozenset(("games", "game", "matches", "match", "chats", "calls", "store", "local",
                   "daily-seed", "streak", "leaderboard", "record", "build", "feedback",
                   "approvals", "analytics", "account", "notifications"))
CHALLENGES = {"challenge_start", "challenge_finish", "challenge_return", "challenge_replay"}
ENGAGEMENT = CHALLENGES | {"streak_saved", "challenge_mission_finish"}
METRICS = {*ENGAGEMENT, "live", "unique", "actions", "pages", "web_funnel", *ACTIONS, *("page/" + page for page in PAGES)}
logger = logging.getLogger(__name__)

# FastAPI runs authentication and service operations in separate worker contexts.
# Share only this request's authenticated attribution through the ASGI state.
request_state = contextvars.ContextVar("analytics_request", default=None)


def client_platform(request):
    platform = request.headers.get("x-portal-platform")
    if not platform:  # Older releases predate the explicit platform header.
        agent = request.headers.get("user-agent", "").lower()
        if "mozilla/" in agent:
            platform = "web"
        elif "okhttp" in agent:
            platform = "android"
        elif "cfnetwork" in agent:
            platform = "ios"
    return platform if platform in ("ios", "android", "web") else "unknown"


def native_client(request):
    return client_platform(request) in ("android", "ios")


def identify(request, user):
    platform = client_platform(request)
    country = request.headers.get("x-portal-country", "").upper()
    trusted = can_review_feedback(user, request.app.state.bug_report_config)
    request.state.analytics_actor = (
        request.app.state.analytics,
        hashlib.sha256(user.id.encode()).hexdigest()[:32],
        (platform,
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


def sketch_key(path):
    """One private server key across restarts, separate from the analytics store."""
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(secrets.token_bytes(32))
        try:
            os.link(temp.name, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(temp.name)
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError("Invalid analytics key")
    return key


class Distinct:
    """HyperLogLog with 64 one-byte registers and small-range correction."""
    SIZE = 64

    def __init__(self):
        self.registers = bytearray(self.SIZE)

    def merge(self, encoded):
        if isinstance(encoded, list):
            # Older sparse HLL samples used 14 index bits. Fold to six bits.
            for index, rank in encoded:
                if rank == 51:
                    rank += 8 - (index >> 6).bit_length()
                i = index & 63
                self.registers[i] = max(rank, self.registers[i])
            return
        other = base64.b64decode(encoded)
        if len(other) != self.SIZE:
            raise ValueError("Invalid analytics sketch")
        self.registers = bytearray(map(max, self.registers, other))

    def encode(self):
        return base64.b64encode(self.registers).decode("ascii")

    def __len__(self):
        m = self.SIZE
        zeros = self.registers.count(0)
        estimate = 0.709 * m * m / sum(2.0**-r for r in self.registers)
        if estimate <= 2.5 * m and zeros:
            estimate = m * math.log(m / zeros)
        return round(estimate)


def summarize(row, key):
    """Only the transient heartbeat window needs per-account deduplication."""
    counts, users = row
    if users is None:
        return row
    counts = counts.copy()
    previous = counts.pop("live", {})
    groups = collections.defaultdict(lambda: collections.defaultdict(Distinct))
    for dimension, labels in counts.get("unique", {}).items():
        for label, encoded in labels.items():
            groups[dimension][label].merge(encoded)
    for uid, (_, *dimensions) in users.items():
        increment(counts, "live", dimensions)
        bits = int.from_bytes(hmac.digest(key, uid.encode(), "sha256")[:8], "big")
        index, rank = bits & 63, 59 - (bits >> 6).bit_length()
        for dimension, label in (("all", "all"), *zip(DIMENSIONS, dimensions)):
            registers = groups[dimension][label].registers
            registers[index] = max(rank, registers[index])
    # If a deployment split this minute, union the sketches and retain the
    # higher live sample for each group. Adding would count reconnects twice.
    for dimension, labels in previous.items():
        live = counts.setdefault("live", {}).setdefault(dimension, {})
        for label, value in labels.items():
            live[label] = max(value, live.get(label, 0))
    counts["unique"] = {dimension: {label: group.encode() for label, group in labels.items()}
                        for dimension, labels in groups.items()}
    return counts, None


def aggregate(rows, metric, dimension, start, end):
    """Inclusive epoch minutes. Stream only existing samples, regardless of span."""
    span = end - start + 1
    step = next((size for size, limit in ((1, 360), (5, 1800), (15, 2880), (60, 15 * DAY)) if span <= limit),
                DAY * ((span + 360 * DAY - 1) // (360 * DAY)))
    n = (span + step - 1) // step
    covered = set()
    samples = 0
    totals = collections.Counter()
    points = collections.defaultdict(dict)
    unique = collections.defaultdict(Distinct)
    bucket_users = collections.defaultdict(Distinct)
    for minute, (counts, _) in rows:
        bucket = (minute - start) // step
        covered.add(bucket)
        samples += 1
        if metric in ("unique", "live"):
            for label, sketch in counts.get("unique", {}).get(dimension, {}).items():
                unique[label].merge(sketch)
                if metric == "unique":
                    bucket_users[bucket, label].merge(sketch)
            values = counts.get("live", {}).get(dimension, {})
        else:
            values = counts.get(metric, {}).get(dimension, {})
        for label, count in values.items():
            totals[label] += count
            previous = points[label].get(bucket, 0)
            points[label][bucket] = max(previous, count) if metric in ("live", "unique") else previous + count
    if metric == "unique":
        for label, users in unique.items():
            totals[label] = min(totals[label], max(len(users), max(points[label].values())))
        for (bucket, label), users in bucket_users.items():
            # A union cannot be smaller than any exact live count in it.
            points[label][bucket] = min(totals[label], max(points[label].get(bucket, 0), len(users)))
    if dimension == "all" and covered:
        totals.setdefault("all", 0)
    series = []
    for label in sorted(totals, key=lambda key: (-totals[key], key)):
        item = {"label": label, "total": totals[label]}
        if metric == "live":
            item["unique"] = min(totals[label], max(len(unique[label]), max(points[label].values(), default=0)))
        if len(series) < 10:
            item["points"] = [points[label].get(i, 0) if i in covered else None for i in range(n)]
        series.append(item)
    return {"start": start, "end": end, "step": step, "samples": samples, "series": series,
            "estimated_unique": bool(unique)}


class Analytics:
    def __init__(self, clock=time.time, *, load_web_funnel=None):
        self.clock = clock
        self.sketch_key = secrets.token_bytes(32)
        self.lock = threading.Lock()
        self.minute = int(clock() // 60)
        self.counts = {}
        self.seen = {}
        self.history = {}
        self.acquisition = Acquisition()
        self.account_worker = None
        self.storage = None
        self.load_accounts = None
        self.load_web_funnel = load_web_funnel
        self.reports = {}
        self.readers = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="analytics-read")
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
            if metric in ENGAGEMENT:
                return  # Parallel funnel metrics must not inflate the total action count.
            if metric.startswith("page/"):
                increment(self.counts, "pages", dimensions, ("page", metric[5:]))
            else:
                increment(self.counts, "actions", dimensions, ("action", metric))

    def report(self, metric, dimension, start=None, end=None):
        """The UI polls long scans without restarting them on HTTP timeouts."""
        current = int(self.clock() // 60)
        end = current if end is None else end
        start = end - WEEK + 1 if start is None else start
        if start > end or not self.storage or (metric != "web_funnel" and start > current - WEEK):
            return self.query(metric, dimension, start, end)
        key = metric, dimension, start, end

        def compute():
            result = self.query(*key)
            return result, time.monotonic()

        with self.lock:
            future = self.reports.get(key)
            if future and future.done() and not future.exception() and time.monotonic() - future.result()[1] > 30:
                del self.reports[key]
                future = None
            if future is None:
                # Keep the queue bounded even when the user changes dates rapidly.
                for old, task in list(self.reports.items()):
                    if task.done() and len(self.reports) >= 8:
                        del self.reports[old]
                if len(self.reports) < 8:
                    future = self.reports[key] = self.readers.submit(compute)
        if future and concurrent.futures.wait([future], timeout=3).done:
            with self.lock:
                if self.reports.get(key) is future:
                    del self.reports[key]
            return future.result()[0]
        return {**aggregate((), metric, dimension, start, end), "warming": True, "acquisition": None}

    def query(self, metric, dimension, start=None, end=None):
        if metric == "web_funnel":
            now = self.clock()
            end = int(now // 60) if end is None else end
            start = end - WEEK + 1 if start is None else start
            if start > end:
                raise ValueError("Select a start at or before the end")
            funnel = self.load_web_funnel(start, end, now) if self.load_web_funnel else None
            return {**aggregate((), metric, dimension, start, end), "warming": False, "web_funnel": funnel}
        with self.lock:
            now = self.clock()
            self._advance(now)
            end = self.minute if end is None else end
            start = end - WEEK + 1 if start is None else start
            if start > end:
                raise ValueError("Select a start at or before the end")
            rows = self.history.copy()
            if start <= self.minute <= end:
                # Only the selected current counter can still change during aggregation.
                if metric in ("live", "unique"):
                    counts = {k: self.counts[k] for k in ("live", "unique") if k in self.counts}
                    rows[self.minute] = (counts, self._live(now))
                else:
                    values = self.counts.get(metric, {}).get(dimension, {}).copy()
                    rows[self.minute] = ({metric: {dimension: values}}, None)
            cutoff = self.minute - WEEK
            warming = self.warming
        # The cache and storage ranges are disjoint, including partial blocks.
        # Never hold the minute lock across reads or aggregation.
        recent = ((m, summarize(row, self.sketch_key) if metric in ("live", "unique") else row)
                  for m, row in rows.items() if start <= m <= end and m > cutoff)
        older = ()
        if self.storage and start <= cutoff and end >= 0 and not warming:
            older = self.storage.read(max(0, start), min(cutoff, end))
        acquisition = self.acquisition.report(max(0, start), end, cutoff=cutoff, load=self.load_accounts)
        result = aggregate(itertools.chain(older, recent), metric, dimension, start, end)
        return {**result, "warming": warming or acquisition is None, "acquisition": acquisition}

    def start(self, storage, load_accounts=None):
        self.storage = storage
        self.warming = True
        if load_accounts:
            self.load_accounts = load_accounts
            self.acquisition.warming = True
            self.account_worker = threading.Thread(target=self.acquisition.warm,
                                                   args=(lambda: load_accounts(self.minute - WEEK + 1), self.stopping),
                                                   name="portal-acquisition", daemon=True)
            self.account_worker.start()
        self.worker = threading.Thread(target=self._run, name="portal-analytics", daemon=True)
        self.worker.start()

    def close(self):
        self.stopping.set()
        self.readers.shutdown(wait=False, cancel_futures=True)
        self.worker.join(timeout=6)
        if self.account_worker:
            self.account_worker.join(timeout=1)
        if self.worker.is_alive():
            logger.warning("Analytics did not finish draining before shutdown")

    def restore(self, minute, row):
        counts, _ = summarize(row, self.sketch_key)
        with self.lock:
            if minute <= self.minute - WEEK or minute > self.minute:
                return
            if minute == self.minute or minute in self.pending:
                # A rolling deploy may split the same minute between two processes.
                target = self.counts if minute == self.minute else self.history[minute][0]
                for metric, groups in counts.items():
                    if metric in ("unique", "live"):
                        target[metric] = groups
                        continue
                    for dimension, values in groups.items():
                        dest = target.setdefault(metric, {}).setdefault(dimension, {})
                        for label, count in values.items():
                            dest[label] = dest.get(label, 0) + count
            else:
                self.history[minute] = counts, None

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
            sample = summarize(self.history[minute], self.sketch_key)
            with self.lock:
                self.history[minute] = sample
            self.storage.save(minute, sample)
            with self.lock:
                self.pending.discard(minute)
            if not final:
                self.stopping.wait(0.05)

    def _run(self):
        restored = set()
        while True:
            try:
                if self.warming:
                    for minute, row in self.storage.load(self.minute - WEEK, self.sketch_key):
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

    def _ref(self, block, part):
        return self.collection.document(f"{self.LAST_BLOCK - block:012d}-{part:04d}")

    def _scan(self, start, end=None, key=None):
        # Historical reports have independent cursors and skip newer blocks
        # using the document ID. Only the background writer migrates samples.
        warming = end is None
        size = 16 if warming else 96
        query = self.collection.order_by("__name__").limit(size)
        page = query
        if not warming:
            prefix = self.collection.document(f"{self.LAST_BLOCK - end // self.BLOCK:012d}")
            page = query.start_after({"__name__": prefix})
        chunks = []
        while docs := list(page.stream()):
            for doc in docs:
                reverse_block, part = map(int, doc.id.split("-"))
                block = self.LAST_BLOCK - reverse_block
                payload = doc.to_dict()
                if block < start // self.BLOCK and (not warming or payload.get("format") == 2 or payload.get("archived")):
                    return
                chunks.append(payload["data"])
                if part + 1 < payload["parts"]:
                    continue
                rows = decode(b"".join(chunks))
                if warming:
                    parts = len(chunks)
                    if any(users is not None for _, users in rows.values()):
                        # Rewrite each legacy block atomically before warming it.
                        rows = {m: summarize(sample, key) for m, sample in rows.items()}
                        batch = self.client.batch()
                        parts = self._write(batch, block, rows, parts)
                        batch.commit()
                    if not self.blocks and block >= start // self.BLOCK:
                        self.blocks[block] = rows
                        self.parts[block] = parts
                for m, row in rows.items():
                    if int(m) >= start and (warming or int(m) <= end):
                        yield int(m), row
                chunks = []
            if len(docs) < size:
                break
            page = query.start_after({"__name__": docs[-1].reference})
            if warming:
                time.sleep(0.05)

    def load(self, cutoff, key):
        return self._scan(cutoff + 1, key=key)

    def read(self, start, end):
        return self._scan(start, end)

    def _write(self, batch, block, rows, previous_parts):
        data = encode(rows)
        size = 750_000
        parts = (len(data) + size - 1) // size
        for part in range(parts):
            batch.set(self._ref(block, part), {"format": 2, "parts": parts,
                                               "data": data[part*size:(part+1)*size]})
        for part in range(parts, previous_parts):
            batch.delete(self._ref(block, part))
        return parts

    def save(self, minute, row):
        if row[1] is not None:
            raise ValueError("Only summarized presence can be persisted")
        block = minute // self.BLOCK
        rows = self.blocks.setdefault(block, {})
        rows[str(minute)] = row
        batch = self.client.batch()
        parts = self._write(batch, block, rows, self.parts.get(block, 0))
        batch.commit()
        self.parts = {block: parts}
        self.blocks = {block: rows}


class LocalMinutes:
    """Keep local analytics separate from the JSON game snapshot and its save lock."""
    def __init__(self, path):
        self.path = path

    def close(self):
        self.db.close()

    def load(self, cutoff, key):
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS analytics (minute INTEGER PRIMARY KEY, data BLOB)")
        self.db.execute("CREATE TABLE IF NOT EXISTS archive (minute INTEGER PRIMARY KEY, data BLOB)")
        if self.db.execute("PRAGMA user_version").fetchone()[0] < 2:
            with self.db:
                for m, data in self.db.execute("SELECT * FROM analytics"):
                    sample = summarize(decode(data), key)
                    self.db.execute("UPDATE analytics SET data=? WHERE minute=?", (encode(sample), m))
                self.db.execute("PRAGMA user_version=2")
        for m, data in self.db.execute("SELECT * FROM analytics WHERE minute > ?", (cutoff,)):
            yield m, decode(data)

    def read(self, start, end):
        db = sqlite3.connect(self.path)
        try:
            for m, data in db.execute("SELECT * FROM archive WHERE minute BETWEEN ? AND ? UNION ALL "
                                      "SELECT * FROM analytics WHERE minute BETWEEN ? AND ?", (start, end, start, end)):
                yield m, decode(data)
        finally:
            db.close()

    def save(self, minute, row):
        if row[1] is not None:
            raise ValueError("Only summarized presence can be persisted")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO analytics VALUES (?, ?)", (minute, encode(row)))
