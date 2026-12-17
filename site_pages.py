"""Shared reporting on HTML documents and Google sign-in for admin pages.

HTML is modified as a bounded prefix stream. JSON, images, downloads and game
data retain their ordinary transport. Admin documents require a verified Google
session whose email appears in the configured admin allowlist.
"""

import hashlib
from html import escape
import posixpath
import re

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response


ADMIN_PAGES = frozenset({"/stats", "/feedback", "/console"})
ADMIN_FILES = frozenset({"stats.html", "feedback.html", "console.html"})
ADMIN_SIGNIN = frozenset({"/auth/admin-login", "/auth/admin-session",
                          "/static/admin-login.html", "/static/admin-login.js"})
PUBLIC_PAGES = frozenset({"/", "/portal", "/auth/admin-login"})
REPORTING_VERSION = "16"
OUTBOX_SCRIPT = b'<script src="/static/shared/bug-report-outbox.js?v=4"></script>'
STORAGE_SCRIPT = b'<script src="/static/shared/device-storage.js?v=1"></script>'
_HEAD = re.compile(br"<head(?:\s[^>]*)?>", re.I)
_DOCTYPE = re.compile(br"<!doctype[^>]*>", re.I)


def admin_document(path):
    normalized = posixpath.normpath(path)
    return normalized in ADMIN_PAGES or (
        normalized.startswith("/static/") and normalized.rsplit("/", 1)[-1] in ADMIN_FILES
    )


def _html_candidate(scope, headers):
    path = scope["path"]
    return (path in PUBLIC_PAGES or admin_document(path) or path.endswith(".html")
            or "text/html" in headers.get("accept", ""))


def reporting_markup(admin=False, admin_id=None):
    expected_admin = f' data-admin-user="{escape(admin_id)}"' if admin_id else ''
    return STORAGE_SCRIPT + OUTBOX_SCRIPT + (
        f'<link rel="stylesheet" href="/static/site-bug-report.css?v={REPORTING_VERSION}">'
        f'<script src="/static/site-bug-report.js?v={REPORTING_VERSION}"'
        f' data-admin="{"true" if admin else "false"}"{expected_admin}></script>'
    ).encode()


class SitePagesMiddleware:
    def __init__(self, app, *, debug_tools=True):
        self.app = app
        self.debug_tools = debug_tools

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in {
            "/google0a476c9d4d6a02ef.html",  # Search Console requires the exact file contents.
            "/static/call-media.html",  # The parent native portal owns the report button.
        }:
            await self.app(scope, receive, send)
            return
        original_headers = Headers(scope=scope)
        path = scope["path"]
        admin = admin_document(path)
        admin_id = None
        # Keep POST /feedback available to players even with the admin UI disabled.
        admin_read = admin and scope["method"] in ("GET", "HEAD")
        if (admin_read or posixpath.normpath(path) in ADMIN_SIGNIN) and not scope["app"].state.admin_google_emails:
            await Response(status_code=404, headers={"Cache-Control": "private, no-store"})(scope, receive, send)
            return
        if self.debug_tools and admin_read:
            from game_platform.admin_auth import admin_page_access

            request = Request(scope, receive)
            try:
                denied = await run_in_threadpool(admin_page_access, request)
            except HTTPException as error:
                from game_platform.api import (_error_page_content, _handle_http_exception,
                                               _is_html_navigation, _page_locale)

                request.state.locale = _page_locale(request)
                response = await _handle_http_exception(request, error)
                if _is_html_navigation(request):
                    body = _error_page_content(error.status_code, request.state.locale, admin=True).encode()
                    response = HTMLResponse(body if scope["method"] != "HEAD" else b"",
                                            status_code=error.status_code, headers=error.headers)
                response.headers["Cache-Control"] = "private, no-store"
                response.headers["Content-Language"] = request.state.locale
                await response(scope, receive, send)
                return
            if denied is not None:
                await denied(scope, receive, send)
                return
            admin_id = getattr(request.state, "bug_report_admin_id", None)

        # The old file ETag cannot validate HTML that now has a new shared
        # script. Revalidation happens below against the transformed ETag.
        candidate = _html_candidate(scope, original_headers)
        if candidate:
            scope = {**scope, "headers": [(name, value) for name, value in scope.get("headers", ())
                                         if name.lower() not in (b"if-none-match", b"if-modified-since")]}
            scope["extensions"] = {key: value for key, value in scope.get("extensions", {}).items()
                                   if key not in ("http.response.pathsend", "http.response.zerocopysend")}

        admin_mode = admin or path in ("/auth/admin-login", "/static/admin-login.html")
        snippet = reporting_markup(admin_mode, admin_id)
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
                if admin_mode:
                    headers["cache-control"] = "private, no-store"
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
