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


def latest_match(page):
    if not page:
        return None
    return page.get("latest_match") or next(
        (row["match_id"] for row in reversed(page["items"]) if row.get("match_id")), None
    )


def append(store, stream, item, *, preceding_streams=()):
    head = store.raw_get(ref(store, stream)) or {"page": 0, "items": []}
    rows = head["items"]
    previous_stamp = rows[-1]["stamp"] if rows else -1
    if not rows:
        # A survivor's first message must sort after the retired thread,
        # even when several pre-merge messages advanced its cursor past the clock.
        for preceding in preceding_streams:
            archived = store.raw_get(ref(store, preceding))
            if archived and archived["items"]:
                previous_stamp = max(previous_stamp, archived["items"][-1]["stamp"])
    stamp = max(time.time_ns() // 1000000, previous_stamp + 1)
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
    if stream.startswith("thread/"):
        match_id = item.get("match_id") or latest_match(head)
        if match_id or "latest_match" in head or head["page"] == 0:
            current["latest_match"] = match_id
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
    return _read(store, stream, store.raw_get(ref(store, stream)), after, before)


def read_with_history(store, stream, archives, after, before, *, include_latest_match=False):
    """Read a retired member's thread as a prefix of the survivor's thread."""
    if not archives:
        return _read(store, stream, store.raw_get(ref(store, stream)), after, before, include_latest_match)
    heads = [store.raw_get(ref(store, key)) for key in (stream, *archives)]
    current = heads[0]
    # Two seats can belong to the same account after a merge. Use the most
    # recent copy of the conversation instead of displaying both copies.
    histories = [(key, head) for key, head in zip(archives, heads[1:]) if head and head["items"]]
    if not histories:
        return _read(store, stream, current, after, before, include_latest_match)
    archive, old = max(histories, key=lambda pair: pair[1]["items"][-1]["stamp"])
    offset = old["page"] + 1
    old_latest = old["items"][-1]["stamp"]
    current_latest = current["items"][-1]["stamp"] if current and current["items"] else 0
    use_history = (after < old_latest if after is not None else
                   not current_latest or (before is not None and before <= offset + current.get("first", 0)))
    if use_history:
        cursor = min(before, offset) if before is not None else None
        result = _read(store, archive, old, after, cursor, include_latest_match)
        if after is not None and current_latest > old_latest:
            result["more"] = True
    else:
        cursor = before - offset if before is not None else None
        result = _read(store, stream, current, after, cursor, include_latest_match)
        if result["items"]:
            result["older"] = offset + (result["older"] if result["older"] is not None else current.get("first", 0))
    result["latest"] = max(old_latest, current_latest)
    return result


def _read(store, stream, head, after, before, include_latest_match=False):
    head = head or {"page": 0, "items": []}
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
    result = {"items": rows, "older": number if selected and number > first else None, "more": number < head["page"],
              "latest": head["items"][-1]["stamp"] if head["items"] else 0}
    if include_latest_match:
        result["latest_match"] = latest_match(selected)
        if selected and "latest_match" in selected and result["latest_match"] is None:
            result["older"] = None
    return result
