"""Admission for the single active API worker. All bookkeeping runs on its event loop."""
import asyncio
import hashlib
import ipaddress
import re
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass

from game_platform.resource_events import limit_hit
from starlette.requests import Request
from starlette.responses import JSONResponse

MAX_WAIT = 1.0
MAX_ACTIVE = 24
MAX_GUESTS = 12
MAX_KEYS = 16384
UPLOAD = re.compile(r"/messenger/rooms/[^/]+/attachments/[^/]+/?")
COVER = re.compile(r"/games/[^/]+/versions/[^/]+/cover/?")

def network(host):
    try:
        ip = ipaddress.ip_address(host)
        if ip.version == 6:
            return str(ip.ipv4_mapped or ipaddress.ip_network((ip, 64), strict=False))
        return str(ip)
    except ValueError:
        return "unknown"


class Buckets:
    clock = staticmethod(time.monotonic)

    def __init__(self):
        self.entries = OrderedDict()

    def take(self, key, rate, capacity, cost=1):
        now = self.clock()
        last, tokens = self.entries.pop(key, (now, capacity))
        tokens = min(capacity, tokens + (now - last) * rate)
        allowed = tokens >= cost
        if not allowed:
            category = key[0] if isinstance(key, tuple) else key
            rule = {"user": "account_rate", "client": "visitor_rate", "guest": "guest_network_rate",
                    "guests": "guest_global_rate", "assets": "asset_rate", "signup": "signup_network_rate",
                    "signups": "signup_global_rate"}.get(category, "request_rate")
            limit_hit(rule)
        self.entries[key] = (now, tokens - cost if allowed else tokens)
        if len(self.entries) > MAX_KEYS:
            limit_hit("rate_key_capacity")
            self.entries.popitem(last=False)
        return allowed


@dataclass(eq=False)
class Ticket:
    owner: tuple
    guest: bool
    kind: str
    deadline: float
    ready: asyncio.Future
    active: bool = False


class Admission:
    def __init__(self):
        self.waiting = (deque(), deque())
        self.counts = Counter()
        self.running = 0
        self.guests = 0

    def dispatch(self):
        for line in self.waiting:  # verified linked accounts first
            for ticket in list(line):
                if self.running >= MAX_ACTIVE:
                    return
                if ticket.ready.done() or time.monotonic() >= ticket.deadline:
                    continue
                if ticket.guest and self.guests >= MAX_GUESTS:
                    break
                if self.counts[ticket.owner] >= 4:
                    continue
                if ticket.kind and self.counts[ticket.kind] >= 4:
                    continue
                line.remove(ticket)
                self.running += 1
                self.guests += ticket.guest
                self.counts[ticket.owner] += 1
                self.counts[ticket.kind] += 1
                ticket.active = True
                ticket.ready.set_result(True)

    async def acquire(self, owner, guest, kind):
        line = self.waiting[int(guest)]
        if len(line) >= 48 or sum(t.owner == owner for t in line) >= 8:
            limit_hit("admission_queue" if len(line) >= 48 else "identity_queue")
            return None
        t = Ticket(owner, guest, kind, time.monotonic() + MAX_WAIT, asyncio.get_running_loop().create_future())
        line.append(t)
        self.dispatch()
        if not t.active:
            limit_hit("active_requests" if self.running >= MAX_ACTIVE else
                      "active_guests" if guest and self.guests >= MAX_GUESTS else
                      "active_identity" if self.counts[owner] >= 4 else
                      "active_" + kind if kind else "admission_wait")
        try:
            await asyncio.wait_for(t.ready, MAX_WAIT)
            if time.monotonic() < t.deadline:
                return t
        except TimeoutError:
            pass
        except asyncio.CancelledError:
            self.release(t)
            raise
        limit_hit("admission_timeout")
        self.release(t)
        return None

    def release(self, t):
        if t.active:
            self.running -= 1
            self.guests -= t.guest
            for key in (t.owner, t.kind):
                self.counts[key] -= 1
                if not self.counts[key]:
                    del self.counts[key]
        else:
            self.waiting[int(t.guest)].remove(t)
        self.dispatch()


class RequestLimits:
    def __init__(self, app, trusted):
        self.app = app
        self.trusted = trusted
        self.buckets = Buckets()
        self.queue = Admission()
        self.verified = OrderedDict()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("buildplay.batch_item"):
            return await self.app(scope, receive, send)
        request = Request(scope)
        if self.trusted(request):
            return await self.app(scope, receive, send)

        async def reject(status, detail):
            if status != 429:
                limit_hit({400: "account_headers", 414: "request_url", 408: "request_body_timeout",
                           413: "upload_size" if upload else "request_body_size"}[status])
            headers = {"Cache-Control": "no-store"}
            if status == 429:
                headers["Retry-After"] = "1"
                headers["X-BuildPlay-Busy"] = "1"
            await JSONResponse({"detail": detail}, status, headers)(scope, receive, send)

        upload = False
        path = scope["path"].rstrip("/") or "/"
        if len(scope.get("query_string", b"")) > 32768 or len(path) > 2048:
            return await reject(414, "Request URL too long")
        host = network(request.client.host if request.client else "")
        headers = request.headers
        if headers.get("x-buildplay-queue-full") == "1":
            limit_hit("client_reported_queue_full")
        user, password = headers.get("x-user-id"), headers.get("x-user-password")
        if len(user or "") > 256 or len(password or "") > 512:
            return await reject(400, "Invalid account headers")
        # A hint only. Every endpoint must continue authenticating normally.
        key = hashlib.sha256(repr((user, password)).encode()).digest() if user and password else None
        expires, identity, linked = self.verified.get(key, (0, None, False))
        if expires <= time.monotonic():
            identity, linked = None, False
        # Visitors sharing a NAT need separate burst and concurrency budgets.
        # This untrusted ID never confers priority or removes either guest cap.
        visitor = headers.get("x-visitor-id", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", visitor):
            visitor = ""
        owner = ("user", identity) if identity else ("client", host, visitor)
        asset = request.method in ("GET", "HEAD") and (path.startswith("/static/") or COVER.fullmatch(path))
        take = self.buckets.take

        def charge(cost):
            if asset:
                return take(("assets", host), 80, 160, cost) and take("assets", 400, 600, cost)
            return (take(owner, 15, 50, cost)
                    and (linked or (take(("guest", host), 35, 80, cost) and take("guests", 100, 200, cost))))

        if not charge(1):
            return await reject(429, "Request limit reached")
        if request.method == "POST" and path == "/users":
            if not take(("signup", host), 1/10, 10) or not take("signups", 5, 20):
                return await reject(429, "Please wait before creating another guest")
        upload = request.method == "PUT" and UPLOAD.fullmatch(path)
        large = path in ("/matches/single-player-sync", "/bug-reports") or path.startswith("/me/feedback/")
        limit = (32 if upload else 9 if large else 2) * 1024 * 1024
        declared = headers.get("content-length", "0")
        if len(declared) > 12 or not declared.isascii() or not declared.isdigit() or int(declared) > limit:
            return await reject(413, "Request body too large")
        download = request.method == "GET" and path.startswith("/messenger/rooms/") and "/attachments/" in path
        kind = ("batch" if path == "/batch" else "upload" if upload else "download" if download
                else "large" if large else "")
        ticket = await self.queue.acquire(owner, not linked, kind)
        if not ticket:
            return await reject(429, "Server busy. Please retry")
        hint = scope["buildplay.identity"] = {}
        scope["buildplay.charge"] = charge
        scope["buildplay.deadline"] = ticket.deadline
        try:
            if not upload and (int(declared) or "transfer-encoding" in headers or request.method in ("POST", "PUT", "PATCH")):
                # Bound chunked bodies before JSON parsing, including on routes
                # without their own streaming validator. Media streams separately.
                data = bytearray()
                try:
                    async with asyncio.timeout(15):
                        while True:
                            message = await receive()
                            if message["type"] == "http.disconnect":
                                return
                            chunk = message.get("body", b"")
                            if len(data) + len(chunk) > limit:
                                return await reject(413, "Request body too large")
                            data.extend(chunk)
                            if not message.get("more_body"):
                                break
                except TimeoutError:
                    return await reject(408, "Request upload timed out")
                body = bytes(data)
                del data

                async def replay():
                    nonlocal body
                    if body is None:
                        return await receive()
                    chunk, body = body, None
                    return {"type": "http.request", "body": chunk, "more_body": False}

                await self.app(scope, replay, send)
            else:
                await self.app(scope, receive, send)
        finally:
            self.queue.release(ticket)
            if key and "user" in hint:
                self.verified[key] = (time.monotonic() + 60, *hint["user"])
                self.verified.move_to_end(key)
                if len(self.verified) > MAX_KEYS:
                    limit_hit("identity_cache_capacity")
                    self.verified.popitem(last=False)
