"""Opt-in, bodyless HTTP refreshes for Portal reads and heartbeat responses.

Validate the actual authorized representation after the handler runs. A move
number alone misses invitations, seats, ratings, reactions and timeouts.
"""
import hashlib
import json
import re

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

VERSION = "X-BuildPlay-Version"
CLOCK = "X-BuildPlay-Clock"
# Keep credentials, media, writes and streaming endpoints out of this protocol.
_READ = re.compile(
    r"/(?:auth/config|storage/capabilities|(?:v2/)?games(?:/popular|/ratings|/carousels(?:/[^/]+)?)?"
    r"|(?:v2/)?matches|matches/[^/]+|v2/match-rows"
    r"|users(?:/[^/]+)?|users/me/(?:attention|daily|analytics|notifications)"
    r"|(?:v2/)?users/me/(?:saved|recent)-games"
    r"|messenger/(?:match-changes|inbox|rooms/[^/]+(?:/calls/[^/]+/invitation)?)"
    r"|me/feedback(?:-approvals)?(?:/[^/]+(?:/events)?)?)"
)
_HEARTBEATS = {"/messenger/presence", "/messenger/call-history"}


def _version(path: str, body: bytes) -> tuple[str, str]:
    clock = ""
    if path.startswith("/matches") or path in ("/v2/matches", "/v2/match-rows", "/messenger/match-changes"):
        # Strip only the platform timestamp, never a game's own server_time.
        data = json.loads(body)
        if path == "/v2/match-rows":
            rows = [row for page in data.values() for row in page["items"]]
        elif path in ("/v2/matches", "/messenger/match-changes"):
            rows = data.get("items", [])
        else:
            rows = data if isinstance(data, list) else [data]
        for row in rows:
            stamp = row.pop("server_time", None)
            if stamp:
                clock = stamp
        body = json.dumps(data, separators=(",", ":")).encode()
    return hashlib.sha256(body).hexdigest()[:32], clock


class RefreshVersions:
    """Inside the streaming and gzip middleware, JSON responses are one frame."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        previous = Headers(scope=scope).get(VERSION, "")
        if not previous or not (
            scope["method"] == "GET" and _READ.fullmatch(path)
            or scope["method"] == "POST" and path in _HEARTBEATS
        ):
            return await self.app(scope, receive, send)

        start = None

        async def conditional(message: Message):
            nonlocal start
            if message["type"] == "http.response.start" and message["status"] == 200:
                if Headers(scope=message).get("content-type", "").startswith("application/json"):
                    start = message
                    return
            if start is not None:
                if message["type"] == "http.response.body" and not message.get("more_body"):
                    version, clock = _version(path, message["body"])
                    headers = MutableHeaders(scope=start)
                    headers[VERSION] = version
                    headers["Cache-Control"] = "private, no-store"
                    if clock:
                        headers[CLOCK] = clock
                    if previous == version:
                        start["status"] = 204
                        for key in ("content-type", "content-encoding", "content-length"):
                            if key in headers:
                                del headers[key]
                        message = {"type": "http.response.body", "body": b""}
                await send(start)
                start = None
            await send(message)

        await self.app(scope, receive, conditional)


class BatchVersions:
    """Keep validators in response order without putting private tags in URLs."""

    def __init__(self, request, count):
        self.previous = request.headers.get(VERSION, "").split(",")
        self.versions = ["-"] * count
        self.clocks = ["-"] * count

    def forward(self, index, headers):
        if len(self.previous) == len(self.versions):
            tag = self.previous[index].strip()
            if re.fullmatch("0|[0-9a-f]{32}", tag):
                headers.append((VERSION.lower().encode(), tag.encode()))

    def capture(self, index, message):
        headers = Headers(scope=message)
        self.versions[index] = headers.get(VERSION, "-")
        self.clocks[index] = headers.get(CLOCK, "-")

    def finish(self, response):
        if any(tag != "-" for tag in self.versions):
            response.headers[VERSION] = ",".join(self.versions)
            if any(clock != "-" for clock in self.clocks):
                response.headers[CLOCK] = ",".join(self.clocks)
