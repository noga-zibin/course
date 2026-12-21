"""Bounded chronological pages shared by inbox, conversation and match sync."""
import time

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
    if len(rows) == PAGE:
        store.raw_put(ref(store, stream, number), head)
        number += 1
        rows = []
    store.raw_put(ref(store, stream), {"owner": stream.split("/")[1], "page": number, "items": [*rows, dict(item, stamp=stamp)]})
    return number


def read(store, stream, after=None, before=None):
    head = store.raw_get(ref(store, stream)) or {"page": 0, "items": []}
    def page(i):
        return head if i == head["page"] else store.raw_get(ref(store, stream, i))
    lo, hi = 0, head["page"]
    if after is not None and (not head["items"] or after >= head["items"][-1]["stamp"]):
        return {"items": [], "older": None, "more": False,
                "latest": head["items"][-1]["stamp"] if head["items"] else 0}
    if after is not None:
        while lo < hi:
            mid = (lo + hi) // 2
            if page(mid)["items"][-1]["stamp"] <= after:
                lo = mid + 1
            else:
                hi = mid
        number = lo
    else:
        number = hi if before is None else min(hi, max(0, before - 1))
    rows = [r for r in page(number)["items"] if after is None or r["stamp"] > after]
    for index, row in enumerate(rows):
        room = row.get("room")
        if isinstance(room, dict) and "members" in room:
            safe = public_room(room)
            if safe is not room:
                rows[index] = dict(row, room=safe)
    return {"items": rows, "older": number or None, "more": number < head["page"],
            "latest": head["items"][-1]["stamp"] if head["items"] else 0}
