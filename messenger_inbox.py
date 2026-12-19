"""Private, per-member list previews. Changes use a cursor independent of message activity."""
import json
from urllib.parse import parse_qs, urlsplit

from game_platform import messenger_feed as feed


def reference(store, owner, room):
    return store.ref("messenger_events", f"summary/{owner}/{room}")


def unread_count(store, owner):
    # Only room summaries carry 'muted'. Include muted rooms, which still
    # accumulate unread messages even though they don't send notifications.
    total = 0
    for muted in (False, True):
        after = None
        while True:
            rows = store._query("messenger_events", [("owner", "==", owner), ("muted", "==", muted)],
                                limit=100, after=after)
            total += sum(row.to_dict()["unread"] for row in rows)
            if total >= 100 or len(rows) < 100:
                break
            after = rows[-1].id
        if total >= 100:
            break
    return total


def load(store, owner, room):
    saved = store.raw_get(reference(store, owner, room))
    if saved:
        return saved
    # Previously the sender's thread held the checks and each recipient's
    # notification inbox held the only individually identifiable unread items.
    head = store.raw_get(feed.ref(store, f"thread/{owner}/{room}"))
    latest = head["items"][-1] if head and head["items"] else {}
    legacy = []
    if latest:
        candidates = []
        for item in store.get_user(owner).notifications:
            if item.read_at is None:
                params = parse_qs(urlsplit(item.url).fragment)
                if params.get("chat") == [room] and params.get("message") and params.get("sender"):
                    candidates.append((params["sender"][0], params["message"][0]))
        refs = [store.ref("messenger_receipts", json.dumps([room, sender, msg])) for sender, msg in candidates]
        direct = len(latest["room"]["members"]) == 2
        for (_, msg), receipt in zip(candidates, store._get_all(refs)):
            if receipt and owner in receipt.get("recipients", ()) and not (direct and receipt.get("state") == "read"):
                legacy.append(msg)
    return {"owner": owner, "room": room, "unread": len(legacy), "legacy": legacy, "muted": False,
            "latest": latest.get("id"), "sender": latest.get("sender"), "status": latest.get("status")}


def public(state):
    return {key: state[key] for key in ("room", "unread", "muted", "latest", "sender", "status", "title") if key in state}


def save(store, state, *, announce=True):
    owner, room = state["owner"], state["room"]
    store.raw_put(reference(store, owner, room), state)
    if announce:
        feed.append(store, f"summary-changes/{owner}", {"room": room})


def incoming(store, owner, room, sender, nonce, count):
    state = load(store, owner, room)
    state.update(latest=str(nonce), sender=sender, status=None, unread=state["unread"] + int(count))
    # The inbox message itself tells clients to fetch this room's summary.
    save(store, state, announce=False)
    return state


def read(store, owner, room, nonce, counted):
    state = load(store, owner, room)
    legacy = state.get("legacy", [])
    if nonce in legacy:
        state["legacy"] = [msg for msg in legacy if msg != nonce]
    elif not counted:
        return
    state["unread"] = max(0, state["unread"] - 1)
    save(store, state)


def sender_status(store, sender, room, nonce, status):
    state = load(store, sender, room)
    if state["latest"] == nonce and state["sender"] == sender:
        state["status"] = status
        save(store, state)


def summaries(store, owner, page, after, requested):
    stream = f"summary-changes/{owner}"
    if after < 0:
        head = store.raw_get(feed.ref(store, stream)) or {}
        rows = head.get("items", [])
        cursor = rows[-1]["stamp"] if rows else 0
        changes = {"items": [], "more": False}
    else:
        changes = feed.read(store, stream, after)
        cursor = changes["items"][-1]["stamp"] if changes["items"] else after
    rooms = dict.fromkeys([*requested, *(r["room"]["id"] for r in page["items"]),
                           *(r["room"] for r in changes["items"])])
    saved = store._get_all([reference(store, owner, room) for room in rooms])
    return {"rooms": {room: public(row or load(store, owner, room)) for room, row in zip(rooms, saved)},
            "cursor": cursor,
            "more": changes["more"]}
