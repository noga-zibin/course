"""Private, category-only reports. Never route conversations through bug diagnostics."""
from collections import deque
from threading import Lock
from time import monotonic
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from game_platform.senders import LogSender, QueuedEmailSender, SenderError


class SafetyReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["chat", "builder", "agent"]
    reference: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    player: str | None = Field(default=None, max_length=128)
    category: Literal["harassment", "child-safety", "inappropriate-content", "other"]


def install(app):
    from game_platform.api import CallerId, Platform
    from game_platform.messenger import ensure_store, room_for

    recent = deque()
    lock = Lock()

    @app.post("/users/me/safety-reports", status_code=202, include_in_schema=False)
    def submit(body: SafetyReport, platform: Platform, caller_id: CallerId):
        sender = app.state.email_sender
        if isinstance(sender, LogSender) or not hasattr(sender, "send_message"):
            raise HTTPException(503, "Please email admin@buildplay.fun")
        if body.kind == "chat":
            ensure_store(platform)
            room = room_for(platform, caller_id, body.reference)
            if not body.player or body.player == caller_id or body.player not in room["members"]:
                raise HTTPException(400, "Choose another participant")
        elif body.kind == "agent":
            if body.player is not None or not getattr(platform._store, "scalable", False):
                raise HTTPException(400, "Invalid reply report")
        else:
            if body.player is not None:
                raise HTTPException(400, "Invalid build report")
            report = platform._store.get_bug_report(body.reference)
            if (not report or report.get("reporter_user_id") != caller_id
                    or report.get("automatic") or report["status"] == "deleted"):
                raise HTTPException(404, "Build conversation not found")

        # Bound mail volume per worker. The contact address also works during outages.
        with lock:
            now = monotonic()
            while recent and recent[0][0] <= now - 3600:
                recent.popleft()
            if len(recent) >= 24 or sum(owner == caller_id for _, owner in recent) >= 5:
                raise HTTPException(429, "Please email admin@buildplay.fun")
            recent.append((now, caller_id))
        if body.kind == "agent":
            from game_platform.agent_safety import mark_notified, queue_reply
            if not queue_reply(platform._store, caller_id, body.reference, body.category):
                return {"queued": True}
        options = {}
        if body.kind == "agent" and isinstance(sender, QueuedEmailSender):
            # Durable broker key covers concurrent requests and lost acknowledgements.
            options["dedupe"] = "agent-safety/" + body.reference
        try:
            sender.send_message("admin@buildplay.fun", f"BuildPlay safety report · {body.category}",
                                f"Reporting account: {caller_id}\n{body.model_dump_json()}", **options)
        except SenderError:
            raise HTTPException(503, "Please email admin@buildplay.fun") from None
        if body.kind == "agent":
            mark_notified(platform._store, caller_id, body.reference)
        return {"queued": True}
