"""Public request and game validation admission for the single active API worker."""
import asyncio
import hashlib
import ipaddress
import math
import os
import re
import threading
import time
import uuid
from collections import Counter, OrderedDict, deque
from contextlib import contextmanager
from dataclasses import dataclass

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from game_platform.resource_events import limit_hit

MAX_WAIT = 2.0
MAX_ACTIVE = 96
MAX_GUESTS = 48
MAX_IDENTITY_ACTIVE = 32
MAX_BATCH_ACTIVE = 8
MAX_KIND_ACTIVE = 4
MAX_WAITING_PER_CLASS = 96
MAX_IDENTITY_WAITING = 32
VISITOR_LOG_KEY = os.urandom(32)
MAX_KEYS = 16384
UPLOAD = re.compile(r"/messenger/rooms/[^/]+/attachments/[^/]+/?")
COVER = re.compile(r"/games/[^/]+/versions/[^/]+/cover/?")
# Catalog prefetch must leave room for the next browser's static assets.
ASSET_NETWORK_RESERVE = 40
ASSET_GLOBAL_RESERVE = 150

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

    def take(self, key, rate, capacity, cost=1, report=limit_hit, *, reserve=0):
        delay = self.retry_after(key, rate, capacity, cost, reserve=reserve)
        if delay:
            category = key[0] if isinstance(key, tuple) else key
            rule = {"user": "account_rate", "client": "visitor_rate", "guest": "guest_network_rate",
                    "guests": "guest_global_rate", "assets": "asset_rate", "signup": "signup_network_rate",
                    "signups": "signup_global_rate"}.get(category, "request_rate")
            report(rule)
        return not delay

    def retry_after(self, key, rate, capacity, cost=1, *, reserve=0):
        """Spend tokens if available, otherwise return the seconds until enough refill."""
        now = self.clock()
        last, tokens = self.entries.pop(key, (now, capacity))
        tokens = min(capacity, tokens + (now - last) * rate)
        required = cost + reserve
        allowed = tokens >= required
        self.entries[key] = (now, tokens - cost if allowed else tokens)
        if len(self.entries) > MAX_KEYS:
            limit_hit("rate_key_capacity")
            self.entries.popitem(last=False)
        return 0 if allowed else (required - tokens) / rate

    def refund(self, key, cost):
        last, tokens = self.entries[key]
        self.entries[key] = (last, tokens + cost)


class GameValidationRate:
    """Shared by the authoring endpoints in the active API worker."""

    def __init__(self, cpu_usage):
        self.cpu_usage = cpu_usage
        self.buckets = Buckets()
        self.lock = threading.Lock()

    def check(self, *, public_probe=False):
        cpu = self.cpu_usage()
        # Process utilization is measured as a percentage of one core.
        if max(cpu["process_cpu_percent"] or 0, cpu["machine_cpu_percent"] or 0) >= 80:
            raise validation_busy(503, "Server CPU is busy. Retry later.", 5)
        with self.lock:
            # Keep public reducer probes from spending local authoring credit.
            # Each budget allows 20 starts per minute with a burst of three.
            key = "public_reducer_probe" if public_probe else "game_validation"
            delay = self.buckets.retry_after(key, rate=1, capacity=9, cost=3)
        if delay:
            raise validation_busy(429, "Game validation rate limit reached. Retry later.", math.ceil(delay))


def validation_busy(status, detail, delay):
    # The handler has not started, so callers can safely retry writes.
    return HTTPException(status, detail, headers={
        "Retry-After": str(delay), "Cache-Control": "no-store", "X-BuildPlay-Busy": "1",
    })


@contextmanager
def acquire_game_validation(request: Request, *, public_probe=False):
    slots = request.app.state.import_slots
    if not slots.acquire(blocking=False):
        raise validation_busy(429, "Game validation capacity is busy. Retry later.", 15)
    try:
        request.app.state.game_validation_rate.check(public_probe=public_probe)
        yield
    finally:
        slots.release()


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
                if self.counts[ticket.owner] >= MAX_IDENTITY_ACTIVE:
                    continue
                kind_limit = MAX_BATCH_ACTIVE if ticket.kind == "batch" else MAX_KIND_ACTIVE
                if ticket.kind and self.counts[ticket.kind] >= kind_limit:
                    continue
                line.remove(ticket)
                self.running += 1
                self.guests += ticket.guest
                self.counts[ticket.owner] += 1
                self.counts[ticket.kind] += 1
                ticket.active = True
                ticket.ready.set_result(True)

    async def acquire(self, owner, guest, kind, report=limit_hit):
        line = self.waiting[int(guest)]
        if len(line) >= MAX_WAITING_PER_CLASS or sum(t.owner == owner for t in line) >= MAX_IDENTITY_WAITING:
            report("admission_queue" if len(line) >= MAX_WAITING_PER_CLASS else "identity_queue")
            return None
        t = Ticket(owner, guest, kind, time.monotonic() + MAX_WAIT, asyncio.get_running_loop().create_future())
        line.append(t)
        self.dispatch()
        if not t.active:
            report("active_requests" if self.running >= MAX_ACTIVE else
                      "active_guests" if guest and self.guests >= MAX_GUESTS else
                      "active_identity" if self.counts[owner] >= MAX_IDENTITY_ACTIVE else
                      "active_" + kind if kind else "admission_wait")
        try:
            await asyncio.wait_for(t.ready, max(0, t.deadline - time.monotonic()))
            if time.monotonic() < t.deadline:
                return t
        except TimeoutError:
            pass
        except asyncio.CancelledError:
            self.release(t)
            raise
        report("admission_timeout")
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
                if request_id := scope.get("buildplay.admission_request_id"):
                    headers["X-Request-Id"] = request_id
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

        def report(rule):
            request_id = scope.get("buildplay.admission_request_id")
            if request_id is None:
                request_id = uuid.uuid4().hex[:16]
                scope["buildplay.admission_request_id"] = request_id
            attribution = {"user_id": identity} if identity else {
                "guest_tag": hashlib.blake2s(repr(owner).encode(), key=VISITOR_LOG_KEY, digest_size=12).hexdigest()
            }
            line = self.queue.waiting[int(not linked)]
            limit_hit(rule, request_id=request_id, **attribution,
                      active_requests=self.queue.running, active_for_identity=self.queue.counts[owner],
                      waiting_in_class=len(line), waiting_for_identity=sum(t.owner == owner for t in line))

        asset_read = request.method in ("GET", "HEAD")
        cover = asset_read and COVER.fullmatch(path) is not None
        asset = cover or (asset_read and path.startswith("/static/"))
        take = self.buckets.take

        def charge(cost):
            if asset:
                network_key = ("assets", host)
                if not take(network_key, 80, 160, cost, report, reserve=ASSET_NETWORK_RESERVE if cover else 0):
                    return False
                if take("assets", 400, 600, cost, report, reserve=ASSET_GLOBAL_RESERVE if cover else 0):
                    return True
                self.buckets.refund(network_key, cost)
                return False
            return (take(owner, 30, 100, cost, report)
                    and (linked or (take(("guest", host), 70, 160, cost, report) and take("guests", 200, 400, cost, report))))

        if not charge(1):
            return await reject(429, "Request limit reached")
        if request.method == "POST" and path == "/users":
            if not take(("signup", host), 1/10, 10, report=report) or not take("signups", 5, 20, report=report):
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
        ticket = await self.queue.acquire(owner, not linked, kind, report)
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
