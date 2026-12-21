"""Bounded chronological pages shared by inbox, conversation and match sync."""
import json
import time

from game_platform import live_updates, storage_quota
from game_platform.models import PHONE_IDENTIFIER

PAGE = 24


def public_room(room):
    # Older rooms and messages embed display names from the day they were
    # created. Updating the profile alone cannot clear a phone login fallback.
    members = room["members"]
    if not any(name.startswith("+") for name in members.values()):
        return room
    return dict(room, members={
        uid: "Player" if PHONE_IDENTIFIER.fullmatch(name) else name
        for uid, name in members.items()
    })


def ref(store, stream, page=None):
    return store.ref("messenger_events", f"{stream}/{page if page is not None else 'head'}")


def append(store, stream, item):
    head = store.raw_get(ref(store, stream)) or {"page": 0, "items": []}
    rows = head["items"]
    stamp = max(time.time_ns() // 1000000, rows[-1]["stamp"] + 1 if rows else 0)
    number = head["page"]
    owner = stream.split("/")[1]
    charged = head.get("charged", 0)
    if len(rows) == PAGE:
        if charged:
            storage_quota.queue_item(store, owner, "pages", {"stream": stream, "page": number})
            charged = 0
        store.raw_put(ref(store, stream, number), head)
        number += 1
        rows = []
    entry = dict(item, stamp=stamp)
    # Only an author's own messages can spend their budget. Incoming messages,
    # generated match cards and sync journals cannot block play or saves.
    if (stream.startswith(("thread/", "inbox/")) and item.get("sender") == owner
            and item.get("kind") in ("text", "photo", "movie", "file", "audio", "video")):
        size = len(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode())
        storage_quota.adjust(store, owner, chat=size)
        charged += size
    current = {"owner": owner, "page": number, "items": [*rows, entry]}
    if charged:
        current["charged"] = charged
    if "first" in head:
        current["first"] = head["first"]
    store.raw_put(ref(store, stream), current)
    if stream.startswith("matches/"):
        live_updates.changed(store, ("user", owner), "matches")
    elif stream.startswith(("inbox/", "thread/", "status/", "summary-changes/")):
        live_updates.changed(store, ("user", owner), "chat")
    return number


def read(store, stream, after=None, before=None):
    head = store.raw_get(ref(store, stream)) or {"page": 0, "items": []}
    def page(i):
        return head if i == head["page"] else store.raw_get(ref(store, stream, i))
    first = head.get("first", 0)
    lo, hi = first, head["page"]
    if after is not None and (not head["items"] or after >= head["items"][-1]["stamp"]):
        return {"items": [], "older": None, "more": False,
                "latest": head["items"][-1]["stamp"] if head["items"] else 0}
    if after is not None:
        while lo < hi:
            mid = (lo + hi) // 2
            candidate = page(mid)
            if not candidate or candidate["items"][-1]["stamp"] <= after:
                lo = mid + 1
            else:
                hi = mid
        number = lo
    else:
        number = hi if before is None else min(hi, max(0, before - 1))
    # An old cursor can outlive its page, including during concurrent cleanup.
    selected = page(number) if number >= first else None
    rows = [r for r in (selected or {}).get("items", []) if after is None or r["stamp"] > after]
    for index, row in enumerate(rows):
        room = row.get("room")
        if isinstance(room, dict) and "members" in room:
            safe = public_room(room)
            if safe is not room:
                rows[index] = dict(row, room=safe)
    return {"items": rows, "older": number if selected and number > first else None, "more": number < head["page"],
            "latest": head["items"][-1]["stamp"] if head["items"] else 0}
