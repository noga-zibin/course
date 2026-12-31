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

from starlette.requests import Request
from starlette.responses import JSONResponse

from game_platform.observability import Monitor
from game_platform.resource_events import limit_hit, rejection

MAX_WAIT = 2.0
MAX_ACTIVE = 96
MAX_GUESTS = 48
MAX_IDENTITY_ACTIVE = 32
MAX_BATCH_ACTIVE = 8
MAX_KIND_ACTIVE = 4
MAX_WAITING_PER_CLASS = 96
MAX_IDENTITY_WAITING = 32
GAMEPLAY_ACTIVE_RESERVE = 16
GAMEPLAY_GUEST_RESERVE = 8
GAMEPLAY_IDENTITY_RESERVE = 4
GAMEPLAY_PRESSURE_ACTIVE = 8
BACKGROUND_RETRY_SECONDS = 30
AUTHORING_WAIT_SECONDS = 1.0
GAMEPLAY_RETRY_ALERT_MS = 5000
GAMEPLAY_RETRY_WINDOW = 60
MAX_GAMEPLAY_REFUSALS = 4096
VISITOR_LOG_KEY = os.urandom(32)
MAX_KEYS = 16384
UPLOAD = re.compile(r"/messenger/rooms/[^/]+/attachments/[^/]+/?")
COVER = re.compile(r"/games/[^/]+/versions/[^/]+/cover/?")
MATCH_READ = re.compile(r"/(?:v2/)?matches/[^/]+(?:/(?:game|history|moves))?")
MATCH_WRITE = re.compile(r"/matches/[^/]+/(?:moves|join|ready|start|rematch)")
GAMEPLAY_RETRY = re.compile(r"([a-f0-9]{16}):([0-3]):([0-9]{1,5})")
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

    def __init__(self, cpu_usage, cpu_pressure):
        self.cpu_usage = cpu_usage
        self.cpu_pressure = cpu_pressure
        self.buckets = Buckets()
        self.lock = threading.Lock()
        self.gameplay_busy_until = 0.
        self.authoring_slot = threading.BoundedSemaphore(1)
        self.public_slot = threading.BoundedSemaphore(1)
        self.authoring_active = False
        self.authoring_waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None

    async def wait_for_authoring(self):
        """Let one local play request observe a current holder's release without reserving a slot."""
        with self.lock:
            if not self.authoring_active or self.authoring_waiter is not None:
                return
            ready = asyncio.Event()
            self.authoring_waiter = asyncio.get_running_loop(), ready
        try:
            async with asyncio.timeout(AUTHORING_WAIT_SECONDS):
                await ready.wait()
        except TimeoutError:
            pass  # Normal admission decides whether capacity is available.
        finally:
            with self.lock:
                self.authoring_waiter = None

    def note_gameplay_pressure(self):
        with self.lock:
            self.gameplay_busy_until = time.monotonic() + BACKGROUND_RETRY_SECONDS

    def background_pressure(self):
        with self.lock:
            remaining = self.gameplay_busy_until - time.monotonic()
        if remaining > 0:
            return "validation_gameplay", math.ceil(remaining)
        if self.cpu_pressure():
            return "validation_cpu_pressure", BACKGROUND_RETRY_SECONDS
        cpu = self.cpu_usage()
        # Process utilization is measured as a percentage of one core.
        if max(cpu["process_cpu_percent"] or 0, cpu["machine_cpu_percent"] or 0) >= 80:
            return "validation_cpu_utilization", BACKGROUND_RETRY_SECONDS
        return None

    def check(self, *, public_probe=False):
        if pressure := self.background_pressure():
            rule, delay = pressure
            raise validation_busy(rule, 503, "Server is busy with live play or CPU work. Retry later.", delay)
        with self.lock:
            # Keep public reducer probes from spending local authoring credit.
            # Public probes get 20 starts per minute with a burst of three.
            # Local authoring gets 120 per minute with a burst of six.
            key = "public_reducer_probe" if public_probe else "game_validation"
            delay = self.buckets.retry_after(
                key, rate=1 if public_probe else 6, capacity=9 if public_probe else 18, cost=3,
            )
        if delay:
            raise validation_busy("validation_rate", 429, "Game validation rate limit reached. Retry later.",
                                  math.ceil(delay))


def validation_busy(rule, status, detail, delay):
    # The handler has not started, so callers can safely retry writes.
    error = rejection(rule, status, detail)
    error.headers = {
        "Retry-After": str(delay), "Cache-Control": "no-store", "X-BuildPlay-Busy": "1",
    }
    return error


@contextmanager
def _validation_slot(slot: threading.BoundedSemaphore):
    if not slot.acquire(blocking=False):
        raise validation_busy("validation_slots", 429, "Game validation capacity is busy. Retry later.", 15)
    try:
        yield
    finally:
        slot.release()


@contextmanager
def acquire_game_validation(request: Request, *, public_probe=False):
    rate = request.app.state.game_validation_rate
    slot = rate.public_slot if public_probe else rate.authoring_slot
    wake = None
    try:
        with _validation_slot(request.app.state.import_slots), _validation_slot(slot):
            rate.check(public_probe=public_probe)
            if public_probe:
                yield
                return
            with rate.lock:
                rate.authoring_active = True
            try:
                yield
            finally:
                with rate.lock:
                    rate.authoring_active = False
                    wake = rate.authoring_waiter
    finally:
        # Release both permits before waking the event loop from the handler thread.
        if wake is not None:
            loop, ready = wake
            try:
                loop.call_soon_threadsafe(ready.set)
            except RuntimeError:
                pass  # The waiting request's loop closed during shutdown.


@dataclass(eq=False)
class Ticket:
    owner: tuple
    guest: bool
    kind: str
    deadline: float
    ready: asyncio.Future
    gameplay: bool = False
    active: bool = False


def _capacity_for_class(limit: int, reserve: int, gameplay: bool) -> int:
    return limit if gameplay else limit - min(reserve, limit // 4)


def _active_limits(gameplay: bool) -> tuple[int, int, int]:
    return (
        _capacity_for_class(MAX_ACTIVE, GAMEPLAY_ACTIVE_RESERVE, gameplay),
        _capacity_for_class(MAX_GUESTS, GAMEPLAY_GUEST_RESERVE, gameplay),
        _capacity_for_class(MAX_IDENTITY_ACTIVE, GAMEPLAY_IDENTITY_RESERVE, gameplay),
    )


class Admission:
    def __init__(self, gameplay_pressure=lambda: None):
        self.waiting = (deque(), deque())
        self.counts = Counter()
        self.running = 0
        self.guests = 0
        self.gameplay = 0
        self.gameplay_pressure = gameplay_pressure

    def dispatch(self):
        for gameplay in (True, False):
            self.dispatch_class(gameplay)

    def dispatch_class(self, gameplay):
        active_limit, guest_limit, identity_limit = _active_limits(gameplay)
        for line in self.waiting:  # linked accounts first within each priority
            for ticket in list(line):
                if self.running >= active_limit:
                    return
                if ticket.gameplay != gameplay or ticket.ready.done() or time.monotonic() >= ticket.deadline:
                    continue
                if ticket.guest and self.guests >= guest_limit:
                    break
                if self.counts[ticket.owner] >= identity_limit:
                    continue
                kind_limit = MAX_BATCH_ACTIVE if ticket.kind == "batch" else MAX_KIND_ACTIVE
                if ticket.kind and self.counts[ticket.kind] >= kind_limit:
                    continue
                line.remove(ticket)
                self.running += 1
                self.guests += ticket.guest
                self.gameplay += gameplay
                if gameplay and self.gameplay >= GAMEPLAY_PRESSURE_ACTIVE:
                    self.gameplay_pressure()
                self.counts[ticket.owner] += 1
                self.counts[ticket.kind] += 1
                ticket.active = True
                ticket.ready.set_result(True)

    async def acquire(self, owner, guest, kind, report=limit_hit, *, gameplay=False):
        line = self.waiting[int(guest)]
        line_limit = _capacity_for_class(MAX_WAITING_PER_CLASS, GAMEPLAY_ACTIVE_RESERVE, gameplay)
        owner_limit = _capacity_for_class(MAX_IDENTITY_WAITING, GAMEPLAY_IDENTITY_RESERVE, gameplay)
        if len(line) >= line_limit or sum(t.owner == owner for t in line) >= owner_limit:
            report("admission_queue" if len(line) >= line_limit else "identity_queue")
            return None
        t = Ticket(owner, guest, kind, time.monotonic() + MAX_WAIT, asyncio.get_running_loop().create_future(),
                   gameplay=gameplay)
        line.append(t)
        self.dispatch()
        if not t.active:
            active_limit, guest_limit, identity_limit = _active_limits(gameplay)
            if self.running >= active_limit:
                report("active_requests")
            elif guest and self.guests >= guest_limit:
                report("active_guests")
            elif self.counts[owner] >= identity_limit:
                report("active_identity")
            else:
                report("active_" + kind if kind else "admission_wait")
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
            self.gameplay -= t.gameplay
            for key in (t.owner, t.kind):
                self.counts[key] -= 1
                if not self.counts[key]:
                    del self.counts[key]
        else:
            self.waiting[int(t.guest)].remove(t)
        self.dispatch()


class RequestLimits:
    def __init__(self, app, trusted, gameplay_pressure=lambda: None, monitor: Monitor | None = None):
        self.app = app
        self.trusted = trusted
        self.buckets = Buckets()
        self.queue = Admission(gameplay_pressure)
        self.verified = OrderedDict()
        self.gameplay_refusals = OrderedDict()
        self.monitor = monitor

    def record_gameplay_retry(self, value, client, *, report_only):
        match = GAMEPLAY_RETRY.fullmatch(value)
        if not match or self.monitor is None:
            return False
        request_id, attempts, wait = match.groups()
        refusal = self.gameplay_refusals.get(request_id)
        if refusal is None:
            return False
        refused_at, original_client, operation, platform, alerted = refusal
        elapsed = time.monotonic() - refused_at
        if client != original_client or elapsed > GAMEPLAY_RETRY_WINDOW:
            return False
        if not report_only:
            self.monitor.count("gameplay_retries")
        if not alerted and int(wait) > GAMEPLAY_RETRY_ALERT_MS and elapsed > GAMEPLAY_RETRY_ALERT_MS / 1000:
            self.gameplay_refusals[request_id] = (refused_at, original_client, operation, platform, True)
            self.monitor.note_gameplay_retry_wait(request_id, operation, platform, int(attempts),
                                                 min(int(wait), round(elapsed * 1000)))
            return True
        return not report_only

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
                    if operation and self.monitor is not None:
                        headers["X-BuildPlay-Retry-Receipt"] = request_id
                        now = time.monotonic()
                        while self.gameplay_refusals and (
                            len(self.gameplay_refusals) >= MAX_GAMEPLAY_REFUSALS
                            or now - next(iter(self.gameplay_refusals.values()))[0] > GAMEPLAY_RETRY_WINDOW
                        ):
                            self.gameplay_refusals.popitem(last=False)
                        platform = request.headers.get("x-portal-platform", "")
                        self.gameplay_refusals[request_id] = (
                            now, client, operation, platform if platform in ("web", "ios", "android") else "unknown", False,
                        )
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
        # Only previously authenticated accounts can use the reserve. Guests
        # with verified credentials qualify too, within their shared guest cap.
        operation = None
        if request.method == "GET" and MATCH_READ.fullmatch(path):
            operation = "match_read"
        elif request.method == "POST" and MATCH_WRITE.fullmatch(path):
            operation = "match_move" if path.endswith("/moves") else "match_action"
        gameplay = bool(identity and operation)
        client = (host, visitor)
        if retry := headers.get("x-buildplay-gameplay-retry"):
            report_only = request.method == "POST" and path == "/client-errors"
            if report_only or operation:
                recognized = self.record_gameplay_retry(retry, client, report_only=report_only)
                if report_only and recognized:
                    # A valid receipt is tiny and deduplicated. Confirm it
                    # before ordinary admission so a live burst cannot hide it.
                    return await JSONResponse({"ok": True}, 202, {"Cache-Control": "no-store"})(scope, receive, send)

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
            # Bursts can borrow the available CPU headroom. Fall back to the
            # baseline budgets when CPU stalls or event-loop lag are detected.
            pressured = self.monitor is not None and self.monitor.background_cpu_pressure()
            if asset:
                network_rate = (80, 160) if pressured else (120, 240)
                global_rate = (400, 600) if pressured else (600, 900)
                network_key = ("assets", host)
                if not take(network_key, *network_rate, cost, report, reserve=ASSET_NETWORK_RESERVE if cover else 0):
                    return False
                if take("assets", *global_rate, cost, report, reserve=ASSET_GLOBAL_RESERVE if cover else 0):
                    return True
                self.buckets.refund(network_key, cost)
                return False
            owner_rate = (30, 100) if pressured else (90, 400)
            guest_network_rate = (70, 160) if pressured else (180, 600)
            guest_global_rate = (200, 400) if pressured else (400, 1000)
            return (take(owner, *owner_rate, cost, report, reserve=0 if gameplay else 10)
                    and (linked or (
                        take(("guest", host), *guest_network_rate, cost, report, reserve=0 if gameplay else 16)
                        and take("guests", *guest_global_rate, cost, report, reserve=0 if gameplay else 40))))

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
        ticket = await self.queue.acquire(owner, not linked, kind, report, gameplay=gameplay)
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
