"""First-touch website cohorts, with seven days to reach each cohort's milestones."""

import hashlib
from collections import Counter, defaultdict

from game_platform.conversion_funnel import visitor

COLLECTION = "web_funnel"
WINDOW_SECONDS = 7 * 24 * 60 * 60
SOURCES = frozenset({
    "direct", "google_search", "google_ads", "bing", "duckduckgo", "yahoo",
    "facebook", "instagram", "meta", "reddit", "youtube", "tiktok", "linkedin", "x",
    "campaign_link", "other_campaign", "shared_link", "other_referral",
})
STAGES = ("visitors", "signups", "match_starts")


def _identity(visitor_id):
    value = visitor(visitor_id)
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def _new_visit(source, at):
    return {"source": source, "first_seen": at}


def visit(store, visitor_id, source, at):
    identity = _identity(visitor_id)
    if identity and source in SOURCES and store.get_analytics(COLLECTION, identity) is None:
        store.put_analytics(COLLECTION, identity, _new_visit(source, at.timestamp()))


def signup(store, visitor_id, source, at, *, user_id=None, campaign=None):
    identity = _identity(visitor_id)
    if not identity:
        return False
    moment = at.timestamp()
    row = store.get_analytics(COLLECTION, identity)
    if row is None and source in SOURCES:
        # Signup may reach the API before the independent landing request.
        row = _new_visit(source, moment)
    if row is None or "signed_up" in row or not 0 <= moment - row["first_seen"] < WINDOW_SECONDS:
        return False
    if row.get("ad_pending"):
        if user_id and campaign == row["ad_click"]["campaign"] and row["source"] == "google_ads":
            row["ad_host"] = user_id
        else:
            row.pop("ad_click", None)
            row.pop("ad_pending", None)
    store.put_analytics(COLLECTION, identity, {**row, "signed_up": moment})
    return True


def match_started(store, user, at):
    if not 0 <= (at - user.created_at).total_seconds() < WINDOW_SECONDS:
        return
    signup_event = store.get_analytics("funnel_events", "signup:" + user.id)
    if not signup_event or not signup_event.get("website_visitor"):
        return
    identity = _identity(signup_event.get("visitor_id"))
    if not identity:
        return
    row = store.get_analytics(COLLECTION, identity)
    if row and "signed_up" in row and "started_match" not in row:
        moment = at.timestamp()
        if row["signed_up"] <= moment < row["first_seen"] + WINDOW_SECONDS:
            store.put_analytics(COLLECTION, identity, {**row, "started_match": moment})


def _visits(store, start, until):
    if not getattr(store, "scalable", False):
        with store.operation_lock:
            rows = store.list_analytics(COLLECTION)
        yield from (row for row in rows if start <= row["first_seen"] < until)
        return

    from google.cloud.firestore_v1.base_query import FieldFilter

    query = (store.collection(COLLECTION)
             .where(filter=FieldFilter("first_seen", ">=", start))
             .where(filter=FieldFilter("first_seen", "<", until))
             .order_by("first_seen").order_by("__name__").limit(256))
    page = query
    while docs := list(page.stream()):
        for doc in docs:
            yield doc.to_dict()
        if len(docs) < 256:
            break
        last = docs[-1]
        page = query.start_after({"first_seen": last.to_dict()["first_seen"], "__name__": last.reference})


def report(store, start, end, now):
    """Date bounds select arrivals. Later conversions still count for that cohort."""
    counts = defaultdict(Counter)
    for row in _visits(store, max(0, start) * 60, (min(end, int(now // 60)) + 1) * 60):
        stages = counts[row["source"]]
        stages["visitors"] += 1
        if row.get("signed_up", float("inf")) <= now:
            stages["signups"] += 1
        if row.get("started_match", float("inf")) <= now:
            stages["match_starts"] += 1
    sources = [{"source": source, **{stage: stages[stage] for stage in STAGES}}
               for source, stages in sorted(counts.items(), key=lambda item: (-item[1]["visitors"], item[0]))]
    return {"sources": sources, **{stage: sum(row[stage] for row in sources) for stage in STAGES}}
