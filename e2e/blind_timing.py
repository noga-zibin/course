"""Private timing for the disposable blind multiplayer checkpoint server."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from time import monotonic_ns

from fastapi import HTTPException, Response


_ROUTES = {
    "create_match": (r"/matches", "create"),
    "join_match": (r"/matches/[^/]+/join", "join"),
    "accept_invite": (r"/invites/[^/]+/accept", "join"),
    "make_move": (r"/matches/[^/]+/moves", "move"),
}


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()[:20]


@dataclass
class _Request:
    id: str
    method: str
    entered: bool = False
    row: dict | None = None


class _Timing:
    def __init__(self, app, *, platform, deadline_ns, output):
        self.app = app
        self.deadline_ns = deadline_ns
        self.output = output
        self.seen = set()
        # FastAPI copies the ASGI context into the synchronous endpoint worker.
        # Share only the per-request result with that worker.
        self.current = ContextVar("_blind_request")
        for method, (_, operation) in _ROUTES.items():
            wrapped = self._wrap(getattr(platform, method), method, operation)
            setattr(platform, method, wrapped)

    def _wrap(self, call, method, operation):
        def timed(*, caller_id, **kwargs):
            request = self.current.get(None)
            if request is None or request.method != method or request.entered:
                raise HTTPException(400)
            request.entered = True
            start = monotonic_ns()
            if start >= self.deadline_ns:
                raise HTTPException(408)
            match = call(caller_id=caller_id, **kwargs)
            end = monotonic_ns()
            if end >= self.deadline_ns:
                raise HTTPException(408)
            request.row = {
                "id": request.id, "operation": operation, "account": _digest(caller_id),
                "match": _digest(match.id), "moves": len(match.moves),
                "start_ns": str(start), "end_ns": str(end),
            }
            return match

        return timed

    async def __call__(self, scope, receive, send):
        method = None
        if scope["type"] == "http" and scope["method"] == "POST":
            method = next((name for name, (pattern, _) in _ROUTES.items()
                           if re.fullmatch(pattern, scope["path"])), None)
        if method is None:
            token = self.current.set(None)
            try:
                return await self.app(scope, receive, send)
            finally:
                self.current.reset(token)

        successful = False

        async def observe(message):
            nonlocal successful
            if message["type"] == "http.response.start":
                successful = 200 <= message["status"] < 300
            await send(message)

        # Reserve IDs and write rows only on the single server event loop.
        # Any failure, including validation before dispatch, leaves an invalid
        # row. Never serialize an exception, request payload or invite URL.
        row = {}
        try:
            ids = [v for k, v in scope["headers"] if k.lower() == b"x-blind-request-id"]
            if len(ids) != 1 or not re.fullmatch(rb"[0-9a-f]{32}", ids[0]) or ids[0] in self.seen:
                return await Response(status_code=400)(scope, receive, send)
            self.seen.add(ids[0])
            if monotonic_ns() >= self.deadline_ns:
                return await Response(status_code=408)(scope, receive, send)
            request = _Request(ids[0].decode("ascii"), method)
            token = self.current.set(request)
            try:
                await self.app(scope, receive, observe)
            finally:
                self.current.reset(token)
            if successful and request.row is not None:
                row = request.row
        finally:
            self.output.write(json.dumps(row, separators=(",", ":")) + "\n")
            self.output.flush()


@contextmanager
def install(app, directory: Path, config_path: Path, deadline: str):
    binding = directory / "checkpoint-binding.json"
    if (os.environ.get("E2E_BLIND_PLAY") != "1"
            or not re.fullmatch(r"[1-9][0-9]*", deadline)
            or directory != Path(os.environ["TMPDIR"])
            or directory.resolve(strict=True) != directory
            or config_path.parent.parent != directory
            or not binding.is_file() or binding.is_symlink()):
        raise RuntimeError("Expected a timed blind-checkpoint fixture")
    deadline_ns = int(deadline)
    if deadline_ns <= monotonic_ns():
        raise RuntimeError("Blind checkpoint deadline expired")
    with open(directory / "native-timing.jsonl", "x", encoding="ascii",
              opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
        app.add_middleware(_Timing, platform=app.state.platform, deadline_ns=deadline_ns, output=output)
        yield
