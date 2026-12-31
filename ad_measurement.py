"""Opt-in Google click attribution. No provider call on the player request path."""
import datetime as dt
import re
import secrets

from game_platform import web_funnel

COLLECTION = web_funnel.COLLECTION
WINDOW = web_funnel.WINDOW_SECONDS
CLICK_NAMES = {"gclid", "gbraid", "wbraid"}


def _clear(store, row):
    for key in ("ad_pending", "ad_click", "ad_host"):
        row.pop(key, None)
    store.put_analytics(COLLECTION, row["id"], row)


def choice(store, visitor_id, at, *, grant, campaign="", kind="", click=""):
    identity = web_funnel._identity(visitor_id)
    if not identity:
        return False
    row = store.get_analytics(COLLECTION, identity)
    if not grant:
        if row and row.get("ad_pending"):
            _clear(store, row)
        return True
    if (kind not in CLICK_NAMES or not re.fullmatch(r"[a-zA-Z0-9_-]{8,512}", click)
            or not re.fullmatch(r"bp-niche-[a-z0-9-]{1,41}", campaign)
            or not row or row["source"] != "google_ads" or "signed_up" in row
            or not 0 <= at.timestamp() - row["first_seen"] < 1800):
        return False
    if row.get("ad_pending"):
        return row["ad_click"].get(kind) == click and row["ad_click"]["campaign"] == campaign
    row.update(ad_pending=True, ad_click={
        kind: click, "campaign": campaign, "consented": at.timestamp(),
        "transaction": secrets.token_hex(16),
    })
    store.put_analytics(COLLECTION, identity, row)
    return True


def _time(value):
    return dt.datetime.fromisoformat(value).timestamp()


def _first_play(store, host, start, end):
    """Use the same first-player-move records as the ad experiment report."""
    earliest = end
    cursor = None
    while True:
        page = store.page_analytics("invite_history", filters=(("owner_user_id", "==", host),),
                                    cursor=cursor, limit=50)
        for invite in page.items:
            if not start <= _time(invite["created_at"]) < earliest or not invite.get("acceptances"):
                continue
            match = invite["match_id"]
            first = store.get_analytics("funnel_events", f"player-played:{match}:{host}")
            if not first or not start <= _time(first["occurred_at"]) < earliest:
                continue
            for acceptance in invite["acceptances"]:
                other = acceptance.get("user_id")
                accepted = _time(acceptance["accepted_at"])
                if not other or other == host or not start <= accepted < earliest:
                    continue
                second = store.get_analytics("funnel_events", f"player-played:{match}:{other}")
                if second and accepted <= _time(second["occurred_at"]) < earliest:
                    earliest = max(_time(first["occurred_at"]), _time(second["occurred_at"]))
        cursor = page.next_cursor
        if not cursor:
            return earliest if earliest < end else None


def pending(store, at, cursor=None):
    """Only the authenticated loopback exporter can read a qualified click."""
    page = store.page_analytics(COLLECTION, filters=(("ad_pending", "==", True),),
                                limit=20, cursor=cursor)
    events = []
    for row in page.items:
        end = row["first_seen"] + WINDOW
        if at.timestamp() >= end:
            _clear(store, row)
            continue
        host = row.get("ad_host")
        if not host:
            continue
        user = store.get_user(host)
        if not user or user.deletion_requested_at is not None:
            _clear(store, row)
            continue
        click = row["ad_click"]
        played = _first_play(store, host, row["signed_up"], end)
        if played is None or not click["consented"] <= played <= at.timestamp():
            continue
        variants = {v.id for exp in store.list_experiments() if exp.id == "ad-campaigns" and exp.active
                    for v in exp.variants if v.key == click["campaign"]}
        signups = (store.experiment_signups([host], "ad-campaigns") if getattr(store, "scalable", False)
                   else store.list_experiment_events())
        if not any(e.user_id == host and e.kind == "signup" and e.variant_id in variants
                   and e.experiment_id == "ad-campaigns" for e in signups):
            continue
        events.append({"receipt": row["id"], "transactionId": click["transaction"],
                       "adIdentifiers": {k: click[k] for k in CLICK_NAMES if k in click},
                       "eventTimestamp": dt.datetime.fromtimestamp(played, dt.UTC).isoformat()})
    return {"events": events, "cursor": page.next_cursor}


def acknowledge(store, identity, transaction):
    row = store.get_analytics(COLLECTION, identity)
    if row and row.get("ad_click", {}).get("transaction") == transaction:
        _clear(store, row)
