"""First-touch website cohorts, with seven days to reach each cohort's milestones."""

import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from urllib.parse import parse_qsl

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


PROMOTIONS = {"multiplayer_game_promotion", "tournament_promotion", "community_match_promotion"}
PUBLIC_PATH = re.compile(r"/(?:portal|(?:game|tournament)/[a-z0-9_-]{1,128}|community/[a-z0-9-]{1,64}(?:/(?:10|[1-9]))?)?")
PREVIEW = re.compile(r"facebookexternalhit|meta-external|facebot|preview|crawler|spider|headlesschrome|bot\b", re.I)


def placement(headers):
    """Parse optional, untrusted attribution without accepting arbitrary query fields or URLs."""
    raw = headers.get("x-web-placement", "")
    if not raw or len(raw) > 4096 or headers.get("sec-fetch-site") not in (None, "same-origin"):
        return None
    try:
        pairs = parse_qsl(raw, strict_parsing=True, max_num_fields=7, errors="strict")
    except ValueError:
        return None
    fields = dict(pairs)
    if len(fields) != len(pairs) or not PUBLIC_PATH.fullmatch(fields.get("path", "")):
        return None
    if "referrer_host" in fields:
        host = fields["referrer_host"]
        if (set(fields) != {"path", "referrer_host"} or fields["path"] in ("/", "/portal")
                or len(host) > 253 or not re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}", host)
                or host == "buildplay.fun" or host.endswith(".buildplay.fun")):
            return None
    else:
        if (fields.keys() - {"path", "utm_source", "utm_medium", "utm_campaign", "utm_id",
                             "utm_content", "facebook_group"}
                or fields.get("utm_campaign") not in PROMOTIONS
                or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,99}", fields.get("utm_source", ""))
                or fields.get("utm_medium") not in ("social", "directory", "referral", "email")
                or "utm_id" in fields and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", fields["utm_id"])):
            return None
        for name in ("utm_content", "facebook_group"):
            text = fields.get(name, "")
            if (len(text) > 120 or "://" in text or
                    any(c in "@?#=" or unicodedata.category(c).startswith("C") for c in text)):
                return None
    return fields


def _new_visit(source, at, headers):
    row = {"source": source, "first_seen": at}
    if headers and source != "google_ads" and (details := placement(headers)):
        row["placement"] = details
        if PREVIEW.search(headers.get("user-agent", "")):
            row["possible_preview"] = True
    return row


def visit(store, visitor_id, source, at, headers=None):
    identity = _identity(visitor_id)
    if identity and source in SOURCES and store.get_analytics(COLLECTION, identity) is None:
        store.put_analytics(COLLECTION, identity, _new_visit(source, at.timestamp(), headers))


def signup(store, visitor_id, source, at, *, user_id=None, campaign=None, headers=None, linked=False):
    identity = _identity(visitor_id)
    if not identity:
        return False
    moment = at.timestamp()
    row = store.get_analytics(COLLECTION, identity)
    if row is None and source in SOURCES:
        # Signup may reach the API before the independent landing request.
        row = _new_visit(source, moment, headers)
    if row is None or "signed_up" in row or not 0 <= moment - row["first_seen"] < WINDOW_SECONDS:
        return False
    if "placement" in row:
        row["signup_kind"] = "linked" if linked else "guest"
    if row.get("ad_pending"):
        if user_id and campaign == row["ad_click"]["campaign"] and row["source"] == "google_ads":
            row["ad_host"] = user_id
        else:
            row.pop("ad_click", None)
            row.pop("ad_pending", None)
    store.put_analytics(COLLECTION, identity, {**row, "signed_up": moment})
    return True


def _converted_visit(store, user, at):
    if not 0 <= (at - user.created_at).total_seconds() < WINDOW_SECONDS:
        return
    signup_event = store.get_analytics("funnel_events", "signup:" + user.id)
    if not signup_event or not signup_event.get("website_visitor"):
        return
    identity = _identity(signup_event.get("visitor_id"))
    if not identity:
        return
    row = store.get_analytics(COLLECTION, identity)
    if row and "signed_up" in row and row["signed_up"] <= at.timestamp() < row["first_seen"] + WINDOW_SECONDS:
        return row


def match_started(store, user, match):
    at = match.updated_at
    row = _converted_visit(store, user, at)
    if not row:
        return
    updates = {}
    if "started_match" not in row:
        updates["started_match"] = at.timestamp()
        if "placement" in row:
            updates["first_game"] = match.game_id
            updates["first_mode"] = "community" if match.community_match else match.effective_match_kind
    if "placement" in row:
        if match.community_match and "community_move" not in row:
            updates["community_move"] = at.timestamp()
        if "later_start" not in row and at.timestamp() >= row["signed_up"] + 86400:
            updates["later_start"] = at.timestamp()
    if updates:
        store.put_analytics(COLLECTION, row["id"], {**row, **updates})


def tournament_entered(store, user, code, at):
    row = _converted_visit(store, user, at)
    if (row and row.get("placement", {}).get("path") == "/tournament/" + code
            and "entered_tournament" not in row):
        store.put_analytics(COLLECTION, row["id"], {**row, "entered_tournament": at.timestamp()})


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


def placement_report(store, start, end):
    """Aggregate by exact first landing. Timestamps are epoch seconds, end exclusive."""
    groups = {}
    codes = {}
    for row in _visits(store, start, end):
        if "placement" not in row:
            continue
        key = (row["source"], tuple(sorted(row["placement"].items())))
        if key not in groups:
            groups[key] = dict(source=row["source"], placement=row["placement"], visits=0,
                               possible_previews=0, guests=0, linked=0, match_starts=0,
                               community_players=0, tournament_registrations=0, starts_after_24h=0,
                               first_games=Counter(), first_modes=Counter())
        group = groups[key]
        group["visits"] += 1
        group["possible_previews"] += int(bool(row.get("possible_preview")))
        group["guests"] += int(row.get("signup_kind") == "guest")
        group["linked"] += int(row.get("signup_kind") == "linked")
        group["community_players"] += int("community_move" in row)
        group["tournament_registrations"] += int("entered_tournament" in row)
        group["starts_after_24h"] += int("later_start" in row)
        if "first_game" in row:
            game_id = row["first_game"]
            if game_id not in codes:
                game = getattr(store, "get_game_without_code", store.get_game)(game_id)
                codes[game_id] = game.game_code if game and game.game_code else game_id
            group["match_starts"] += 1
            group["first_games"][codes[game_id]] += 1
            group["first_modes"][row["first_mode"]] += 1
    return {"start": start, "end": end, "placements": list(groups.values())}
