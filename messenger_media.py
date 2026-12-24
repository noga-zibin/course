"""Room attachments stay outside message pages and are served only to their recipients."""
import asyncio
import hashlib
import json
import mimetypes
import os
import re
from pathlib import Path
from urllib.parse import quote
import uuid

from fastapi import HTTPException, Query, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from game_platform import chat_media, storage_quota
from game_platform.resource_events import rejection
from game_platform.messenger import deliver, ensure_store, participants, require_chat, room_for

LIMIT = chat_media.LIMIT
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
        if re.search(r"[\\/\x00-\x1f\x7f]", filename) or filename.strip() in ("", ".", ".."):
            raise HTTPException(400, "Invalid attachment filename")
        storage_quota.require_space(Path.cwd(), LIMIT)
        mime = request.headers.get("content-type", "").split(";")[0].lower()
        if mime in ("", "application/octet-stream"):
            mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        kind = "photo" if mime in INLINE_IMAGES else "movie" if mime in VIDEOS else "file"
        media = {"name": Path(filename).name[:200],
                 "mime": mime if kind != "file" or mime in PREVIEW_FILES else "application/octet-stream"}
        data = bytearray()
        try:
            async with asyncio.timeout(60):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > LIMIT:
                        raise rejection("upload_size", 413, "Choose a file of 32 MB or less")
                    data.extend(chunk)
        except TimeoutError:
            raise rejection("upload_timeout", 408, "Attachment upload timed out") from None
        if not data:
            raise HTTPException(400, "The file is empty")

        def save():
            ref = store.ref("messenger_receipts", json.dumps([room_id, caller_id, str(nonce)]))

            def send(digest):
                room = room_for(platform, caller_id, room_id)
                if store.raw_get(ref):
                    raise HTTPException(409, "This message already exists")
                deliver(platform, room, caller_id, kind, media["name"], nonce, attachment=media)
                receipt = store.raw_get(ref)
                store.raw_put(ref, dict(receipt, attachment_digest=digest, attachment=media))

            with storage_quota.media_lock(caller_id):
                with store.atomic():
                    previous = store.raw_get(ref)
                    if previous:
                        if previous.get("attachment_digest") != hashlib.sha256(data).hexdigest():
                            raise HTTPException(409, "This message already exists")
                        return
                chat_media.publish(store, caller_id, data, send)

        await run_in_threadpool(save)
        return {"sent": True}

    @app.get("/messenger/rooms/{room_id}/attachments/{sender}/{nonce}")
    def download(room_id: str, sender: str, nonce: uuid.UUID, platform: Platform, caller_id: CallerId, request: Request):
        store = ensure_store(platform)
        with store.atomic():
            receipt = store.raw_get(store.ref("messenger_receipts", json.dumps([room_id, sender, str(nonce)]))) or {}
            caller = platform._require_user(caller_id)
            if (not receipt.get("attachment") or
                    {caller.id, *caller.replaced_user_ids}.isdisjoint([sender, *receipt["recipients"]])):
                raise HTTPException(404, "Attachment unavailable")
        media = receipt["attachment"]
        start, stop = 0, None
        requested = request.headers.get("range")
        if requested:
            match = re.fullmatch(r"bytes=([0-9]{0,12})-([0-9]{0,12})", requested)
            if not match or not (match[1] or int(match[2] or 0)):
                raise HTTPException(416, "Invalid range")
            start = int(match[1]) if match[1] else -int(match[2])
            if match[1] and match[2]:
                stop = int(match[2]) + 1
        data, start, size = chat_media.read(store, sender, receipt["attachment_digest"], start, stop)
        headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                   "Content-Security-Policy": "sandbox; default-src 'none'", "Accept-Ranges": "bytes",
                   "Content-Disposition": "attachment; filename*=utf-8''" + quote(media["name"], safe="")}
        if requested:
            headers["Content-Range"] = f"bytes {start}-{start + len(data) - 1}/{size}"
        return Response(memoryview(data), media_type=media["mime"], headers=headers, status_code=206 if requested else 200)
