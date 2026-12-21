"""Bound user payload bytes in the query store, including private chat media."""
import json
import logging
import os
import shutil
import threading

from game_platform.resource_events import limit_hit, rejection

SOFT = 300_000_000
HARD = 500_000_000
RESERVE = 5 * 1024**3
MAX_FILES = 4096
_LOCKS = [threading.RLock() for _ in range(64)]
logger = logging.getLogger(__name__)


def media_lock(owner):
    return _LOCKS[hash(owner) % len(_LOCKS)]


def require_space(directory, maximum):
    # The API permits four active uploads. Leave room for the other
    # streams to finish even when their first chunks arrive together.
    stats = os.statvfs(directory) if hasattr(os, "statvfs") else None
    if (shutil.disk_usage(directory).free < RESERVE + 4 * maximum
            or (stats and stats.f_files and stats.f_favail < 50_000)):
        raise rejection("disk_reserve", 507, "Attachment storage is temporarily full")


def non_media(row):
    return sum(row.get(name, 0) for name in ("reports", "saves", "chat"))


def total(row):
    return non_media(row) + row.get("media_bytes", row.get("disk", 0))


def adjust(store, owner, *, media_bytes=None, reports=0, saves=0, chat=0, keep=None):
    if not owner:
        return
    ref = store.ref("storage_usage", owner)
    previous = store.raw_get(ref) or {}
    row = dict(previous)
    for field, delta in (("reports", reports), ("saves", saves), ("chat", chat)):
        if delta:
            row[field] = max(0, row.get(field, 0) + delta)
    if media_bytes is None and "media_bytes" not in row:
        from game_platform.chat_media import inventory, used
        media_bytes = used(inventory(store, owner))
    if media_bytes is not None:
        row.pop("disk", None)
        row["media_bytes"] = media_bytes
    if total(row) > HARD and total(row) > total(previous):
        raise rejection("storage_hard", 413, "Account storage limit reached")
    if row != previous:
        store.raw_put(ref, row)
    if total(row) >= SOFT:
        if total(previous) < SOFT <= total(row):
            limit_hit("storage_soft")
        work = store._local.uow
        scheduled = work.setdefault("storage_cleanup", {})
        scheduled[owner] = keep or scheduled.get(owner)


def cleanup(store, owner, keep=None):
    """One bounded pass per successful write. Never change its outcome."""
    try:
        from game_platform.chat_media import trim
        with media_lock(owner):
            trim(store, owner, keep)
        with store.atomic():
            ref = store.ref("storage_usage", owner)
            row = dict(store.raw_get(ref) or {})
            if total(row) < SOFT:
                return
            trim_candidates(store, owner, row, "media", trim_report_media, 1)
            trim_candidates(store, owner, row, "pages", trim_page, 4)
            trim_candidates(store, owner, row, "finished", compact_save, 4)
            if row != store.raw_get(ref):
                store.raw_put(ref, row)
    except Exception as exc:
        limit_hit("storage_cleanup_failed")
        logger.warning("Storage cleanup deferred (%s)", type(exc).__name__)


def queue_item(store, owner, kind, item):
    """Keep chronological candidates in separate documents, never a growing array."""
    ref = store.ref("storage_usage", owner)
    row = dict(store.raw_get(ref) or {})
    index = row.get(kind + "_end", 0)
    store.raw_put(store.ref("storage_candidates", f"{owner}/{kind}/{index}"), {**item, "owner": owner})
    row[kind + "_end"] = index + 1
    store.raw_put(ref, row)


def report(store, owner, report_id, message, files, text_bytes):
    if not owner:
        return
    size = sum(len(item["data"]) for item in files)
    adjust(store, owner, reports=text_bytes + size)
    if size:
        queue_item(store, owner, "media", {"report": report_id, "message": message,
                                           "count": len(files), "bytes": size})


def trim_report_media(store, owner, item, row):
    ref = store.ref("bug_reports", item["report"])
    header = store.raw_get(ref) or {}
    if header.get("reporter_user_id") != owner:
        return True
    if header.get("status") not in ("handled", "deleted"):
        return False
    body = ref.collection("body")
    for i in range(item["count"]):
        prefix = f"media-{item['message']}-{i}-"
        first = store.raw_get(body.document(prefix + "0"))
        for part in range(first["chunks"] if first else 0):
            store.raw_put(body.document(prefix + str(part)), None)
    row["reports"] = max(0, row["reports"] - item["bytes"])
    return True


def trim_page(store, owner, item, row):
    from game_platform.messenger_feed import ref
    stream = item["stream"]
    head_ref = ref(store, stream)
    head = store.raw_get(head_ref)
    if not head or head.get("owner") != owner:
        return True
    first = head.get("first", 0)
    if first > item["page"]:
        return True
    if first >= head["page"]:
        return False
    page_ref = ref(store, stream, first)
    page = store.raw_get(page_ref)
    if not page or page.get("owner") != owner:
        return False
    # Retain unread conversations. Each recipient owns independent feed pages.
    if stream.startswith("thread/"):
        from game_platform.messenger_inbox import reference
        preview = store.raw_get(reference(store, owner, stream.split("/")[2])) or {}
        if preview.get("unread"):
            return False
    store.raw_put(page_ref, None)
    store.raw_put(head_ref, {**head, "first": first + 1})
    row["chat"] = max(0, row.get("chat", 0) - page.get("charged", 0))
    return first == item["page"]


def trim_candidates(store, owner, row, kind, trim, limit):
    start, end = kind + "_start", kind + "_end"
    # Rotate protected items within this queue. A single open report must
    # never block cleanup of later, completed work.
    stop = min(row.get(end, 0), row.get(start, 0) + limit)
    while total(row) >= SOFT and row.get(start, 0) < stop:
        index = row.get(start, 0)
        ref = store.ref("storage_candidates", f"{owner}/{kind}/{index}")
        item = store.raw_get(ref)
        if item and item.get("owner") == owner and not trim(store, owner, item, row):
            store.raw_put(store.ref("storage_candidates", f"{owner}/{kind}/{row[end]}"), item)
            row[end] += 1
        store.raw_put(ref, None)
        row[start] = index + 1


def compact_save(store, owner, item, row):
    """Retain a finished solo game's exact state, revision and public link."""
    from game_platform.single_player import encode_save
    ref = store.ref("matches", item["match"])
    header = store.raw_get(ref) or {}
    if (not header.get("charged") or header.get("owner_user_id") != owner
            or header.get("status") != "over" or header.get("match_kind") not in ("computer", "pass_and_play")):
        return True
    payload = json.loads(header["json"])
    snapshot = payload.get("single_player_state")
    if snapshot is None or payload.get("single_player_state_compressed"):
        return True
    payload.update(single_player_state=None, single_player_state_compressed=encode_save(snapshot, compact=True))
    packed = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    size = len(packed.encode())
    if size < header["charged"]:
        row["saves"] = max(0, row["saves"] - (header["charged"] - size))
        store.raw_put(ref, dict(header, json=packed, charged=size))
    return True
