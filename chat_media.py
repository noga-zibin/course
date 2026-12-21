"""Sender-scoped Firestore files. Only the final commit publishes a file and its receipt."""
import hashlib
import time
import uuid

from fastapi import HTTPException

from game_platform import storage_quota as quota
from game_platform.resource_events import limit_hit, rejection

LIMIT = 32 * 1024 * 1024
CHUNK = 640 * 1024
GROUP = 8


def index_ref(store, owner):
    return store.ref("chat_media", "index/" + owner)


def part_ref(store, owner, digest, i):
    return store.ref("chat_media", f"data/{owner}/{digest}/{i}")


def parts(size):
    return (size + CHUNK - 1) // CHUNK


def inventory(store, owner):
    row = store.raw_get(index_ref(store, owner)) or {"owner": owner, "files": []}
    if row["owner"] != owner:
        raise RuntimeError("Invalid media inventory")
    return row


def used(index):
    return sum(item["size"] for item in index["files"])


def write_parts(store, owner, digest, data, start, stop):
    for i in range(start, stop):
        store.raw_put(part_ref(store, owner, digest, i),
                      {"owner": owner, "data": bytes(data[i * CHUNK:(i + 1) * CHUNK])})


def discard_stage(store, owner, token):
    # The stage and each group of parts commit together. Never touch an
    # attachment whose publication actually committed after an RPC timeout.
    while True:
        with store.atomic():
            index = inventory(store, owner)
            stage = index.get("stage")
            if not stage or stage["token"] != token:
                return
            end = stage["written"]
            start = max(0, end - GROUP)
            for i in range(start, end):
                store.raw_put(part_ref(store, owner, stage["digest"], i), None)
            updated = dict(index)
            if start:
                updated["stage"] = dict(stage, written=start)
            else:
                del updated["stage"]
            store.raw_put(index_ref(store, owner), updated)
        if not start:
            return


def publish(store, owner, data, send):
    """send runs in the final transaction. Large, invisible stages are resumably discarded."""
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > LIMIT:
        raise rejection("upload_size", 413, "Choose a file of 32 MB or less")
    token = uuid.uuid4().hex
    with quota.media_lock(owner):
        previous = inventory(store, owner).get("stage")
        if previous:
            if previous["expires"] > time.time():
                raise rejection("media_in_progress", 429, "An upload is in progress")
            limit_hit("media_stage_expired")
            discard_stage(store, owner, previous["token"])
        staged = False
        try:
            for start in range(0, parts(len(data)), GROUP):
                with store.atomic():
                    store.assert_account_write_allowed([owner])
                    index = inventory(store, owner)
                    stage = index.get("stage")
                    if (stage or {}).get("token") != (token if start else None):
                        raise HTTPException(409, "Upload changed")
                    existing = next((item for item in index["files"] if item["digest"] == digest), None)
                    if existing and "remaining" in existing:
                        raise HTTPException(409, "Attachment is expiring")
                    if not existing:
                        if len(index["files"]) >= quota.MAX_FILES:
                            raise rejection("media_file_count", 413, "Attachment file limit reached")
                        usage = store.raw_get(store.ref("storage_usage", owner)) or {}
                        if quota.non_media(usage) + used(index) + len(data) > quota.HARD:
                            raise rejection("storage_hard", 413, "Account storage limit reached")
                        stop = min(start + GROUP, parts(len(data)))
                        write_parts(store, owner, digest, data, start, stop)
                        if stop < parts(len(data)):
                            staged = True
                            pending = dict(digest=digest, token=token, written=stop, expires=int(time.time()) + 300)
                            store.raw_put(index_ref(store, owner), dict(index, stage=pending))
                            continue
                        index = {"owner": owner, "files": [*index["files"], {"digest": digest, "size": len(data)}]}
                        store.raw_put(index_ref(store, owner), index)
                    quota.adjust(store, owner, media_bytes=used(index), keep=digest)
                    send(digest)
                    return
        except Exception:
            if staged:
                try:
                    discard_stage(store, owner, token)
                except Exception:
                    limit_hit("media_stage_cleanup_failed")
            raise


def trim(store, owner, keep):
    """Bound both deletion transaction sizes and the work after one write."""
    for _ in range(8):
        with store.atomic():
            ref = store.ref("storage_usage", owner)
            row = store.raw_get(ref) or {}
            if quota.total(row) < quota.SOFT or not row.get("media_bytes"):
                return
            index = inventory(store, owner)
            files = list(index["files"])
            position = next((i for i, item in enumerate(files) if item["digest"] != keep), None)
            if position is None:
                return
            item = files[position]
            end = item.get("remaining", parts(item["size"]))
            start = max(0, end - GROUP)
            for i in range(start, end):
                store.raw_put(part_ref(store, owner, item["digest"], i), None)
            if start:
                files[position] = dict(item, remaining=start)
            else:
                files.pop(position)
                store.raw_put(ref, dict(row, media_bytes=row["media_bytes"] - item["size"]))
            store.raw_put(index_ref(store, owner), dict(index, files=files))


def read(store, owner, digest, start=0, stop=None):
    """Use fresh reads and bound each Firestore request, including range playback."""
    with store.atomic():
        index = inventory(store, owner)
        item = next((f for f in index["files"] if f["digest"] == digest and "remaining" not in f), None)
        if not item:
            raise HTTPException(404, "Attachment unavailable")
        size = item["size"]
    if stop is None:
        stop = size
    stop = min(stop, size)
    start = max(size + start, 0) if start < 0 else start
    if start >= stop:
        raise HTTPException(416, "Invalid range", headers={"Content-Range": f"bytes */{size}"})
    result = bytearray()
    for base in range(start // CHUNK, parts(stop), GROUP):
        with store.atomic():
            refs = [part_ref(store, owner, digest, i) for i in range(base, min(base + GROUP, parts(stop)))]
            for i, part in enumerate(store._get_all(refs), base):
                if not part or part.get("owner") != owner:
                    limit_hit("media_part_missing")
                    raise HTTPException(404, "Attachment unavailable")
                result.extend(part["data"][max(0, start - i * CHUNK):stop - i * CHUNK])
    if len(result) != stop - start or (start == 0 and stop == size and hashlib.sha256(result).hexdigest() != digest):
        limit_hit("media_integrity")
        raise HTTPException(503, "Attachment unavailable")
    return result, start, size
