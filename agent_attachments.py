"""Bounded, private attachments for Build and Feedback messages."""
import asyncio
import base64
from contextlib import closing
import re
from threading import Lock
from typing import Annotated, Literal

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from starlette.requests import ClientDisconnect
from urllib.parse import quote

MAX_BYTES = 2_500_000
MAX_ATTACHMENTS = 3
MAX_ENCODED = (MAX_BYTES + 2) // 3 * 4
MAX_REQUEST_BYTES = MAX_ENCODED + 200_000
RECORD_SIZE = 650_000
PDF_LOCK = Lock()
IMAGE_SIGNATURES = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/gif": b"GIF8",
    "image/webp": b"RIFF",
}
AttachmentMime = Literal["image/jpeg", "image/png", "image/gif", "image/webp", "application/pdf", "text/plain"]


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    mime: AttachmentMime
    data: str = Field(min_length=4, max_length=MAX_ENCODED)

    @model_validator(mode="after")
    def validate_contents(self):
        if re.search(r"[/\\\x00-\x1f\x7f]", self.name):
            raise ValueError("Invalid filename")
        raw = base64.b64decode(self.data, validate=True)
        if self.mime in IMAGE_SIGNATURES:
            if not raw.startswith(IMAGE_SIGNATURES[self.mime]) or (self.mime == "image/webp" and raw[8:12] != b"WEBP"):
                raise ValueError("Invalid image")
        elif self.mime == "application/pdf":
            if not raw.startswith(b"%PDF-"):
                raise ValueError("Invalid PDF")
        elif "\x00" in (text := raw.decode("utf-8-sig")) or not text.strip():
            raise ValueError("Expected a UTF-8 text file")
        return self


class WithAttachments(BaseModel):
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)

    @model_validator(mode="after")
    def attachment_size(self):
        if sum(len(item.data) // 4 * 3 - (len(item.data) - len(item.data.rstrip("=")))
               for item in self.attachments) > MAX_BYTES:
            raise ValueError("Attachments are too large")
        return self

    def media(self):
        return [item.model_dump() for item in self.attachments]


async def read_body(request, limit):
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, "Message is too large")
    body = bytearray()
    try:
        async with asyncio.timeout(15):
            async for chunk in request.stream():
                if len(body) + len(chunk) > limit:
                    raise HTTPException(413, "Message is too large")
                body.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "Message upload timed out") from None
    except ClientDisconnect:
        raise HTTPException(499, "Message upload cancelled") from None
    return body


async def read_message(request, model):
    body = await read_body(request, MAX_REQUEST_BYTES)
    try:
        return model.model_validate_json(body)
    except ValueError:
        # Validation errors can include raw private attachment data.
        raise HTTPException(422, "Check your message and attach supported files up to 2.5 MB total") from None


def metadata(files):
    return [{key: item[key] for key in ("name", "mime")} for item in files]


def put_media(store, collection, message, files):
    for index, item in enumerate(files):
        data = item["data"]
        chunks = range(0, len(data), RECORD_SIZE)
        for chunk, start in enumerate(chunks):
            store.raw_put(collection.document(f"media-{message}-{index}-{chunk}"), {
                "data": data[start:start + RECORD_SIZE], "chunks": len(chunks),
                **{key: item[key] for key in ("name", "mime")},
            })


def get_media(store, collection, message, index):
    prefix = f"media-{message}-{index}-"
    first = store._read_doc(collection.document(prefix + "0"))
    if first is None:
        return None
    data = [first["data"]]
    for chunk in range(1, first["chunks"]):
        data.append(store._read_doc(collection.document(prefix + str(chunk)))["data"])
    return {**{key: first[key] for key in ("name", "mime")}, "data": "".join(data)}


def require_media(item):
    if item is None:
        raise HTTPException(404, "Attachment unavailable")
    return item


def download(item):
    item = require_media(item)
    return Response(base64.b64decode(item["data"]), media_type=item["mime"], headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'",
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(item["name"], safe=""),
    })


def valid_media_key(message, index):
    return 0 <= index < MAX_ATTACHMENTS and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", message) is not None


def model_content(item):
    """Convert supported files into bounded text and image inputs for Codex."""
    import io
    from PIL import Image, ImageOps

    raw = base64.b64decode(item["data"])
    mime = item["mime"]
    if mime == "text/plain":
        text = raw.decode("utf-8-sig")
        return [{"type": "text", "text": text[:16000] + ("\n[File truncated]" if len(text) > 16000 else "")}]

    def image_input(image):
        image.thumbnail((1800, 1800))
        image = ImageOps.exif_transpose(image)
        background = Image.new("RGB", image.size, "white")
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.getchannel("A"))
        output = io.BytesIO()
        background.save(output, format="JPEG", quality=88)
        return {"type": "image", "url": "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")}

    import pypdfium2 as pdfium

    try:
        if mime == "application/pdf":
            # PDFium runs in both agent workflows. Its native API calls must be serialized.
            with PDF_LOCK, closing(pdfium.PdfDocument(raw)) as document:
                result = []
                for index in range(min(len(document), 3)):
                    with closing(document[index]) as page:
                        if (longest := max(page.get_size())) <= 0:
                            continue
                        with closing(page.render(scale=min(3, 1800 / longest))) as bitmap:
                            result.append(image_input(bitmap.to_pil()))
                if len(document) > 3:
                    result.append({"type": "text", "text": "[Only the first three PDF pages were included.]"})
                return result or [{"type": "text", "text": "[The PDF contains no readable pages.]"}]
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 25_000_000:
                return [{"type": "text", "text": "[Image dimensions are too large. Ask for a smaller image.]"}]
            return [image_input(image)]
    except (OSError, ValueError, RuntimeError, pdfium.PdfiumError, Image.DecompressionBombError):
        return [{"type": "text", "text": "[Could not decode this attachment. Ask the player to resend it.]"}]
