"""A rolling, RAM-only projection of signup sources and current login methods."""
import collections
import datetime as dt
import hashlib
import logging
import threading

from game_platform.recruitment_history import CHAT_INVITE, MATCH_INVITE

logger = logging.getLogger(__name__)


def _key(uid):
    return hashlib.sha256(uid.encode()).hexdigest()[:32]


def _providers(user):
    kinds = frozenset(link.kind for link in user.linked_accounts)
    if user.replaced_by_user_id or "review" in kinds:
        return None
    return kinds or frozenset(("none",))


def _source(invite):
    return {CHAT_INVITE: "chat", MATCH_INVITE: "match", None: "direct"}.get(invite, "unknown")


def _signup_source(event):
    if not event or event.get("reconstructed"):
        return "unknown"
    return _source(event.get("invite_source") or (MATCH_INVITE if event.get("match_id") else None))


class Acquisition:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = {}
        self.warming = False
        self.changes = {}

    def signup(self, user):
        self._add(user, _source(user.invite_source))

    def _add(self, user, source):
        uid = _key(user.id)
        minute = int(user.created_at.timestamp() // 60)
        methods = _providers(user)
        with self.lock:
            # A link, merge or deletion may have committed since the batch read.
            methods = self.changes.get(uid, methods)
            if methods is not None:
                self.rows.setdefault(uid, (minute, source, methods))

    def changed(self, user):
        uid = _key(user.id)
        methods = _providers(user)
        self._update(uid, methods)

    def deleted(self, user_id):
        self._update(_key(user_id), None)

    def _update(self, uid, methods):
        with self.lock:
            if self.warming:
                self.changes[uid] = methods
            if methods is None:
                self.rows.pop(uid, None)
            elif uid in self.rows:
                minute, source, _ = self.rows[uid]
                self.rows[uid] = (minute, source, methods)

    def expire(self, cutoff):
        with self.lock:
            expired = [uid for uid, row in self.rows.items() if row[0] <= cutoff]
            for uid in expired:
                del self.rows[uid]

    def report(self, start, end, *, cutoff=None, load=None):
        with self.lock:
            if self.warming:
                return None
            rows = list(self.rows.values())
        sources = collections.Counter(direct=0, chat=0, match=0)
        logins = collections.Counter(none=0)
        for minute, source, methods in rows:
            if start <= minute <= end and (cutoff is None or minute > cutoff):
                sources[source] += 1
                logins.update(methods)
        if load and start <= min(cutoff, end):
            # Never add old accounts to the rolling cache. Count each signup once,
            # even if it is still in RAM awaiting the next background eviction.
            for user, event in load(start, min(end, cutoff)):
                methods = _providers(user)
                if methods is not None:
                    sources[_signup_source(event)] += 1
                    logins.update(methods)
        return {"total": sum(sources.values()), "sources": dict(sources), "logins": dict(logins)}

    def warm(self, load, stopping):
        while not stopping.is_set():
            try:
                for user, event in load():
                    if stopping.is_set():
                        return
                    self._add(user, _signup_source(event))
                with self.lock:
                    self.warming = False
                    self.changes.clear()
                return
            except Exception:
                logger.exception("Could not warm user acquisition")
                stopping.wait(30)


def recent_accounts(store, cutoff, stopping, client=None, namespace=None, *, end=None):
    if client is None:
        # Local JSON mode already holds all users in memory.
        for user in store.list_users():
            minute = int(user.created_at.timestamp() // 60)
            if cutoff < minute and (end is None or minute <= end):
                yield user, store.get_analytics("funnel_events", "signup:" + user.id)
        return

    from google.cloud.firestore_v1.base_query import FieldFilter
    from game_platform.query_store import ADAPTERS, key

    since = dt.datetime.fromtimestamp((cutoff + 1) * 60, dt.UTC).isoformat()
    nodes = client.collection(namespace + "_recruitment_nodes")
    users = client.collection(namespace + "_users")
    events = client.collection(namespace + "_funnel_events")
    query = nodes.where(filter=FieldFilter("created_at", ">=", since))
    if end is not None:
        until = dt.datetime.fromtimestamp((end + 1) * 60, dt.UTC).isoformat()
        query = query.where(filter=FieldFilter("created_at", "<", until))
    batch_size = 32 if end is None else 96
    query = query.order_by("created_at").order_by("__name__").limit(batch_size)
    page = query
    while not stopping.is_set() and (docs := list(page.stream())):
        ids = [row["user_id"] for doc in docs if (row := doc.to_dict())
               and not row.get("merged_into_user_id") and not row.get("deleted_at")]
        if ids:
            # Batch reads are unordered. Only the immutable signup event describes
            # the original visit. A later referral can change the live profile.
            signups = {doc.id: doc.to_dict() for doc in client.get_all(
                [events.document(key("signup:" + uid)) for uid in ids])}
            for doc in client.get_all([users.document(key(uid)) for uid in ids]):
                data = doc.to_dict()
                if data and not data.get("tombstone"):
                    user = ADAPTERS["users"].validate_json(data["json"])
                    yield user, signups.get(key("signup:" + user.id))
        if len(docs) < batch_size or (end is None and stopping.wait(0.05)):
            break
        page = query.start_after({"created_at": docs[-1].to_dict()["created_at"], "__name__": docs[-1].reference})
