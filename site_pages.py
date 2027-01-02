"""Inject reporting into bounded HTML prefixes without buffering other responses."""

import hashlib
import re

from starlette.datastructures import Headers, MutableHeaders


PUBLIC_PAGES = frozenset({"/", "/portal"})
REPORTING_VERSION = "28"
OUTBOX_SCRIPT = b'<script src="/static/shared/bug-report-outbox.js?v=17"></script>'
STORAGE_SCRIPT = b'<script src="/static/shared/device-storage.js?v=1"></script>'
_HEAD = re.compile(br"<head(?:\s[^>]*)?>", re.I)
_DOCTYPE = re.compile(br"<!doctype[^>]*>", re.I)


def _html_candidate(scope, headers):
    path = scope["path"]
    return (path in PUBLIC_PAGES or path.endswith(".html")
            or "text/html" in headers.get("accept", ""))


def reporting_markup():
    return STORAGE_SCRIPT + OUTBOX_SCRIPT + (
        f'<link rel="stylesheet" href="/static/site-bug-report.css?v={REPORTING_VERSION}">'
        f'<script src="/static/site-bug-report.js?v={REPORTING_VERSION}"></script>'
    ).encode()


class SitePagesMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or (scope["path"].startswith("/clubs/") and scope["path"].endswith("/standings")) or scope["path"] in {
            "/google0a476c9d4d6a02ef.html",  # Search Console requires the exact file contents.
            "/static/call-media.html",  # The parent native portal owns the report button.
        }:
            await self.app(scope, receive, send)
            return
        original_headers = Headers(scope=scope)
        # The old file ETag cannot validate HTML that now has a new shared
        # script. Revalidation happens below against the transformed ETag.
        candidate = _html_candidate(scope, original_headers)
        if candidate:
            scope = {**scope, "headers": [(name, value) for name, value in scope.get("headers", ())
                                         if name.lower() not in (b"if-none-match", b"if-modified-since")]}
            scope["extensions"] = {key: value for key, value in scope.get("extensions", {}).items()
                                   if key not in ("http.response.pathsend", "http.response.zerocopysend")}

        snippet = reporting_markup()
        pending_start = None
        prefix = bytearray()
        inject = False
        not_modified = False
        started = False

        async def send_document(message):
            nonlocal pending_start, inject, not_modified, started
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                status = message["status"]
                # Let crawlers see the directive, including on shared chat,
                # match, sign-in and invitation links. Covers remain crawlable.
                if (headers.get("content-type", "").startswith("application/json")
                        or scope["path"].startswith(("/auth/", "/user/", "/match/", "/invite/", "/i/", "/admin/"))
                        or scope["path"] in {"/portal", "/static/app/", "/static/app/index.html",
                                             "/static/portal.html", "/static/welcome.html"}):
                    headers["X-Robots-Tag"] = "noindex"
                inject = (headers.get("content-type", "").lower().startswith("text/html")
                          and (status == 200 or status >= 400)
                          and not headers.get("content-encoding"))
                if not inject:
                    await send(message)
                    started = True
                    return
                if "content-length" in headers:
                    del headers["content-length"]
                if "accept-ranges" in headers:
                    del headers["accept-ranges"]
                previous_etag = headers.get("etag")
                if previous_etag:
                    digest = hashlib.sha256((previous_etag.encode() + snippet)).hexdigest()[:24]
                    etag = f'"site-reporting-{digest}"'
                    headers["etag"] = etag
                    not_modified = status == 200 and original_headers.get("if-none-match") == etag
                if not_modified:
                    message["status"] = 304
                    if "content-type" in headers:
                        del headers["content-type"]
                    await send(message)
                    await send({"type": "http.response.body", "body": b""})
                    started = True
                else:
                    pending_start = message
                return
            if message["type"] != "http.response.body" or not inject:
                await send(message)
                return
            if not_modified:
                return
            if scope["method"] == "HEAD":
                if not started:
                    await send(pending_start)
                    started = True
                await send(message)
                return
            if started:
                await send(message)
                return
            prefix.extend(message.get("body", b""))
            head = _HEAD.search(prefix)
            if head is None and len(prefix) < 16384 and message.get("more_body", False):
                return
            if b"/static/site-bug-report.js" in prefix:
                body = bytes(prefix)
            else:
                doctype = _DOCTYPE.search(prefix) if head is None else None
                position = head.end() if head else doctype.end() if doctype else 0
                # Standalone HTML includes the same dependency as its first script.
                suffix = bytes(prefix[position:]).replace(STORAGE_SCRIPT, b"", 1)
                body = bytes(prefix[:position]) + snippet + suffix
            prefix.clear()
            await send(pending_start)
            started = True
            await send({**message, "body": body})

        await self.app(scope, receive, send_document)
