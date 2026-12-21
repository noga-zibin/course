"""Room attachments stay outside message pages and are served only to their recipients."""
import asyncio
import hashlib
import json
import mimetypes
import os
import re
from pathlib import Path
import tempfile
import uuid

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from game_platform import storage_quota
from game_platform.messenger import deliver, ensure_store, participants, require_chat, room_for

LIMIT = 32 * 1024 * 1024
INLINE_IMAGES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif", "image/heic", "image/heif"}
VIDEOS = {"video/mp4", "video/webm", "video/quicktime", "video/3gpp", "video/x-m4v"}
PREVIEW_FILES = {"application/pdf", "text/plain", "text/csv", "audio/mpeg", "audio/mp4",
                 "audio/wav", "audio/x-wav", "audio/ogg", "audio/webm", "audio/flac", "audio/aac"}


def owner_directory(store, sender):
    root = Path(os.environ.get("BUILDPLAY_CHAT_MEDIA_DIR", Path.home() / ".local/share/buildplay/chat-media"))
    return root / store.namespace / hashlib.sha256(sender.encode()).hexdigest()


def install(app):
    from game_platform.api import CallerId, Platform

    @app.put("/messenger/rooms/{room_id}/attachments/{nonce}")
    async def upload(room_id: str, nonce: uuid.UUID, request: Request, platform: Platform,
                     caller_id: CallerId, filename: str = Query(min_length=1, max_length=200)):
        store = ensure_store(platform)
        def check_room():
            require_chat(platform, participants(platform, room_for(platform, caller_id, room_id)))
        await run_in_threadpool(check_room)
        directory = owner_directory(store, caller_id)
        if re.search(r"[\\/\x00-\x1f\x7f]", filename) or filename.strip() in ("", ".", ".."):
            raise HTTPException(400, "Invalid attachment filename")
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        storage_quota.require_space(directory, LIMIT)
        mime = request.headers.get("content-type", "").split(";")[0].lower()
        if mime in ("", "application/octet-stream"):
            mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        kind = "photo" if mime in INLINE_IMAGES else "movie" if mime in VIDEOS else "file"
        media = {"name": Path(filename).name[:200],
                 "mime": mime if kind != "file" or mime in PREVIEW_FILES else "application/octet-stream"}
        size = 0
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".upload-") as temp:
            try:
                async with asyncio.timeout(60):
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > LIMIT:
                            raise HTTPException(413, "Choose a file of 32 MB or less")
                        digest.update(chunk)
                        await run_in_threadpool(temp.write, chunk)
            except TimeoutError:
                raise HTTPException(408, "Attachment upload timed out") from None
            if not size:
                raise HTTPException(400, "The file is empty")
            await run_in_threadpool(temp.flush)
            def save():
                with storage_quota.media_lock(caller_id), platform._lock:
                    room = room_for(platform, caller_id, room_id)
                    ref = store.ref("messenger_receipts", json.dumps([room_id, caller_id, str(nonce)]))
                    previous = store.raw_get(ref)
                    if previous:
                        if previous.get("attachment_digest") != digest.hexdigest():
                            raise HTTPException(409, "This message already exists")
                        return
                    deliver(platform, room, caller_id, kind, media["name"], nonce, attachment=media)
                    receipt = store.raw_get(ref)
                    if storage_quota.reserve_upload(store, caller_id, directory, digest.hexdigest(), size):
                        os.link(temp.name, directory / digest.hexdigest())
                    store.raw_put(ref, dict(receipt, attachment_digest=digest.hexdigest(), attachment=media))
            await run_in_threadpool(save)
        return {"sent": True}

    @app.get("/messenger/rooms/{room_id}/attachments/{sender}/{nonce}")
    def download(room_id: str, sender: str, nonce: uuid.UUID, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        receipt = store.raw_get(store.ref("messenger_receipts", json.dumps([room_id, sender, str(nonce)]))) or {}
        if not receipt.get("attachment") or caller_id not in [sender, *receipt["recipients"]]:
            raise HTTPException(404, "Attachment unavailable")
        path = owner_directory(store, sender) / receipt["attachment_digest"]
        if not path.is_file():
            raise HTTPException(404, "Attachment unavailable")
        media = receipt["attachment"]
        return FileResponse(path, media_type=media["mime"], filename=media["name"],
                            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                                     "Content-Security-Policy": "sandbox; default-src 'none'"})
