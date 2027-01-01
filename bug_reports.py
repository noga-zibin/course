"""Private player bug reports, with bounded diagnostic evidence and review state.

Screenshots and diagnostic bodies are kept out of ordinary HTTP logs. The small
report header is separate from its immutable payload, so an hourly queue check
never downloads screenshots. Report text is untrusted user content, not agent
instructions; reviewers must independently reproduce and assess a request.
"""

import asyncio
import base64
import datetime as dt
import hashlib
import json
import re
import time
import uuid
from collections import deque
from dataclasses import replace
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, StringConstraints, field_validator, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from game_platform import agent_attachments as media, observability
from game_platform.build_policy import ONE_GAME, proposal_bytes
from game_platform.paging import decode_cursor, encode_cursor, page_size


UPLOAD_TIMEOUT_SECONDS = 15
ARRIVAL_WAIT_SECONDS = 15
MAX_REPORT_BYTES = 760_000
MAX_SCREENSHOT_CHARS = 500_000
MAX_DIAGNOSTIC_BYTES = 100_000
# Installed clients can still send their previous snapshot size. Trim before saving.
MAX_INCOMING_DIAGNOSTIC_BYTES = 180_000
_HISTORY_FIELDS = ("logs", "apiCalls", "events", "pages")
# Keep in sync with the shared outbox's game failure stages.
_GAME_FAILURE_STAGES = frozenset({"presentation_evaluation", "scene_preparation", "move_handling"})
# Automatic HTTP errors may attach one fixed operation label. Keep in sync
# with the route categories in static/shared/bug-report-outbox.js.
_FORBIDDEN_WRITE = re.compile(r"HTTP 403 (?:POST|PUT|PATCH|DELETE)")
_INVITATION_OPERATIONS = frozenset({"invite_accept", "invite_revoke", "invite_create", "invite_opponent"})
# Keep in sync with the shared outbox's invite acceptance response classes.
_INVITE_ACCEPT_RESPONSE_CLASSES = frozenset({"empty", "unreadable", "malformed", "incomplete", "unrecognized"})
_HTTP_OPERATIONS = frozenset({
    "service_health", "platform_startup", "localization", "game_catalog", "game_cover",
    "notifications", "sign_in", "matches", "invites", "messaging", "store",
    "account", "rewards", "game_library", "friends", "live_updates", "feedback", "personal_agent", "unknown",
}) | _INVITATION_OPERATIONS
# Keep in sync with the sign-in steps in static/shared/bug-report-outbox.js.
_SIGN_IN_STEPS = frozenset({
    "email_start", "email_verify", "email_magic_start", "email_magic_consume",
    "phone_start", "phone_verify", "google_sign_in", "google_redirect",
    "google_redirect_exchange", "app_session_start", "app_session_complete",
    "app_session_exchange", "daily_login", "unlink", "browser_link", "link_resolve",
    "oauth_link", "oauth_link_complete", "oauth_native_start", "oauth_native_exchange",
    "browser_session_save", "browser_session_restore", "browser_session_forget",
})
_REQUEST_ID = re.compile(r"[a-f0-9]{16}")
REPORTS_PER_DAY = 20
AUTOMATIC_DEDUPE_MINUTES = 5
PORTAL_ENTRY = Path(__file__).parent / "static/app/entry.json"
PORTAL_BUNDLE = re.compile(r"/static/app/_expo/static/js/web/index-[0-9a-f]{32}\.js")
ReportStatus = Literal["open", "handling", "escalated", "handled"]
_DIAGNOSTIC_SECRET = re.compile(
    r'''(?:password|passwd|passcode|secret|token|authorization|api[_-]?key)["']?\s*[:=]\s*'''
    r'''(?:(?:bearer|basic)\s+)?(?:"[^"]*"|'[^']*'|[^\s,;&"']+)'''
    r'''|(?:bearer|basic)\s+[^\s,;&"']+''', re.I,
)


class BugReportCreate(media.WithAttachments):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
    build: Annotated[bool, Field(strict=True)] = False
    screenshot: str | None = Field(default=None, max_length=MAX_SCREENSHOT_CHARS)
    diagnostics: dict[str, JsonValue] = Field(default_factory=dict)
    automatic: Annotated[bool, Field(strict=True)] = False

    @model_validator(mode="after")
    def minimum_report_length(self):
        if len(self.text) < 5 and (not self.build or self.automatic):
            raise ValueError("Describe the issue in at least five characters.")
        return self

    @field_validator("screenshot")
    @classmethod
    def image_data_url(cls, value):
        if value is None:
            return value
        prefixes = {"data:image/jpeg;base64,": b"\xff\xd8\xff", "data:image/png;base64,": b"\x89PNG\r\n\x1a\n"}
        for prefix, signature in prefixes.items():
            if value.startswith(prefix):
                try:
                    raw = base64.b64decode(value[len(prefix):], validate=True)
                except ValueError:
                    break
                if raw.startswith(signature):
                    return value
                break
        raise ValueError("screenshot must be a JPEG or PNG data URL")

    @field_validator("diagnostics")
    @classmethod
    def bounded_diagnostics(cls, value):
        if _json_bytes(value) > MAX_INCOMING_DIAGNOSTIC_BYTES:
            raise ValueError("diagnostics too large")
        return value


FEEDBACK_STATUSES = {"pending": "handling", "pending_user": "open", "pending_owner": "escalated",
                     "pending_verification": "handling", "closed": "handled", "verified": "handled", "acknowledged": "handled"}


class BuildLink(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    name: str = Field(min_length=1, max_length=500)


class FeedbackReview(BaseModel):
    game: BuildLink | None = None
    links: list[BuildLink] = Field(default_factory=list, max_length=5)
    game_approval: bool = False
    platform_proposal: dict | None = None
    resume_game: bool = False
    too_long: bool = False

    @field_validator("platform_proposal")
    @classmethod
    def validate_proposal(cls, value):
        if value is not None:
            proposal_bytes(value)
        return value

    model_config = ConfigDict(extra="forbid")
    run: uuid.UUID
    state: Literal["pending", "pending_user", "pending_owner", "pending_verification", "closed", "verified", "acknowledged"]
    score: Annotated[int, Field(strict=True, ge=0, le=10)] | None
    rationale: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    message: Annotated[str, StringConstraints(max_length=4000)] = ""
    reproduced: bool = False
    analysis_summary: Annotated[str, StringConstraints(max_length=2000)] = ""
    approval_question: Annotated[str, StringConstraints(max_length=500)] = ""


class BugReportStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ReportStatus
    resolution: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] = ""
    commit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=128)] | None = None
    changes_summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2_000)] | None = None
    feedback: FeedbackReview | None = None
    rollout_verified: bool = False
    expected_status: ReportStatus | None = None
    expected_updated_at: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def explained_resolution(self):
        if self.status in ("escalated", "handled") and not self.resolution:
            raise ValueError("handled and escalated reports require an explanation")
        if self.rollout_verified and (self.status != "handled" or not self.commit):
            raise ValueError("verified rollout requires a handled report and a commit")
        if self.feedback and (self.status != FEEDBACK_STATUSES[self.feedback.state]
                              or not self.expected_status or not self.expected_updated_at or not self.resolution
                              or self.rollout_verified != (self.feedback.state == "verified")):
            raise ValueError("feedback requires a matching guarded transition")
        return self


class BugReportAssessmentChange(BaseModel):
    """An admin assessment is independent of authorization and report status."""
    model_config = ConfigDict(extra="forbid")
    score: Annotated[int, Field(strict=True, ge=0, le=10)]
    score_rationale: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
    expected_status: ReportStatus
    expected_updated_at: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class BugReportAuthorizationScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repository: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    branch: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    thread_id: uuid.UUID
    api_origin: tuple[Literal["https"], Annotated[str, StringConstraints(min_length=1, max_length=253)], Annotated[int, Field(ge=1, le=65535)]]


class BugReportAuthorizationChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "declined"]
    reporter_user_id: str | None = Field(max_length=200)
    scope: BugReportAuthorizationScope
    decided_at: AwareDatetime
    expected_status: ReportStatus
    expected_updated_at: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    import_existing: bool = False


def reviewed_report(row):
    # Historical reports remain unassessed; zero means a considered decision.
    authorization = row.get("authorization") or {}
    status = row["status"]
    stage = {"open": "unhandled", "handling": "in_progress", "escalated": "awaiting_approval", "handled": "handled", "deleted": "deleted"}[status]
    if status == "handled" and row.get("rolled_out_at"):
        stage = "rolled_out"
    elif status != "deleted" and authorization.get("decision") == "declined":
        stage = "declined"
    elif status == "handling" and row.get("released_at"):
        stage = "released"
    elif status in ("open", "escalated") and authorization.get("decision") == "approved":
        stage = "approved"
    return {"score": None, "score_rationale": "", "changes_summary": "", "automatic": False,
            "authorization": None, "released_at": None, "release_commit": None, "rolled_out_at": None,
            **row, "workflow_stage": stage}


def report_summary(row):
    return {key: value for key, value in row.items() if key not in ("screenshot", "diagnostics", "conversation", "initial_media", "reply_media")}


def take_report_slot(previous, now, *, automatic=False, fingerprint=None):
    """Independent manual/automatic rolling-day budgets in one bounded record."""
    previous = previous or {}
    field = "automatic_times" if automatic else "times"
    since = (dt.datetime.fromisoformat(now) - dt.timedelta(days=1)).isoformat()
    times = [time for time in previous.get(field, []) if time > since]
    if len(times) >= REPORTS_PER_DAY:
        from game_platform.service import TooManyRequestsError
        raise TooManyRequestsError("you can send at most 20 bug reports a day; try again tomorrow")
    updated = {**previous, field: [*times, now]}
    if automatic:
        dedupe_since = (dt.datetime.fromisoformat(now) - dt.timedelta(minutes=AUTOMATIC_DEDUPE_MINUTES)).isoformat()
        fingerprints = {key: time for key, time in previous.get("automatic_fingerprints", {}).items()
                        if time > dedupe_since}
        if fingerprint:
            fingerprints[fingerprint] = now
        updated["automatic_fingerprints"] = dict(sorted(fingerprints.items(), key=lambda item: item[1])[-REPORTS_PER_DAY:])
    return updated


def stale_portal_resource(message, error, context):
    """Recognize the old URL format and the privacy-filtered browser outbox."""
    path = error.get("url") or message
    if (path == "resource_error" and isinstance(context, dict)
            and context.get("platform") == "web" and not context.get("embedded")):
        path = f'/static/app/_expo/static/js/web/index-{context.get("portalBundle")}.js'
    if not isinstance(path, str) or not PORTAL_BUNDLE.fullmatch(path):
        return False
    try:
        scripts = json.loads(PORTAL_ENTRY.read_text())["scripts"]
    except (OSError, ValueError, TypeError, KeyError):
        return False
    return (isinstance(scripts, list) and path not in scripts
            and any(isinstance(src, str) and PORTAL_BUNDLE.fullmatch(src) for src in scripts))


def ignore_automatic_error(report):
    """Also protect the queue from previous app versions and persisted retries."""
    error = report.diagnostics.get("automatic_error")
    error = error if isinstance(error, dict) else {}
    # Older clients sent the raw browser message. New ones send only the kind
    # or exception type, with source offsets in the stack.
    label = re.match(r"Automatic client error \((\w+)\):\s*(.*)", report.text)
    kind = error.get("kind") or (label[1] if label else "")
    message = str(error.get("message") or (label[2] if label else report.text))
    if re.match(r"HTTP (408|502|503|504)\b", message, re.I):
        return True
    if kind == "resource_error":
        return stale_portal_resource(message, error, report.diagnostics.get("context"))
    if kind not in ("script_error", "unhandled_rejection"):
        return False
    if re.fullmatch(r"(?:(?:Uncaught )?(?:TypeError|Error): )?(?:failed to fetch|network request failed|"
                    r"networkerror when attempting to fetch resource\.?|load failed|"
                    r"the internet connection appears to be offline\.?)", message, re.I):
        return True
    if kind != "script_error":
        return False
    if not re.fullmatch(r"(?:script[ _]error\.?|javascript error\.?|error)?(?:\s*\(.*:0:0\))?", message, re.I):
        return False  # A legacy report can still carry a specific exception.
    stack = str(error.get("stack") or "")
    return not re.search(r"(?:^|:)[1-9]\d{0,8}:\d{1,9}\)?\s*$", stack or message, re.M)


def prepare_report_limits(previous_by_key, row):
    """Return atomic quota updates, or None for a recent automatic duplicate.

    Fingerprints omit transient session logs and timestamps. Identity comes from
    the server-owned reporter field; anonymous requests are scoped by the IP
    quota record. No raw error text is retained in quota records.
    """
    automatic = row.get("automatic") is True
    fingerprint = None
    if automatic:
        error = (row.get("diagnostics") or {}).get("automatic_error")
        error = error if isinstance(error, dict) else {}
        stable = [row.get("reporter_user_id"), row["text"],
                  *[error.get(key) for key in ("kind", "message", "stack", "url")]]
        if error.get("gameFailureStage"):
            stable.append(error["gameFailureStage"])
        message, operation = error.get("message"), error.get("operation")
        if (error.get("kind") == "http_error" and message == "HTTP 409 GET"
                and error.get("status") == 409 and error.get("method") == "GET"
                and isinstance(operation, str) and operation in _HTTP_OPERATIONS
                and operation != "unknown" and operation not in _INVITATION_OPERATIONS):
            stable.append(operation)
        if error.get("kind") == "http_error" and message == "HTTP 409 POST" and isinstance(operation, str):
            if operation in _INVITATION_OPERATIONS:
                stable.append(operation)
                response_class = error.get("inviteAcceptResponseClass")
                if (operation == "invite_accept" and error.get("status") == 409 and error.get("method") == "POST"
                        and isinstance(response_class, str) and response_class in _INVITE_ACCEPT_RESPONSE_CLASSES):
                    stable.append(response_class)
        if (error.get("kind") == "http_error" and isinstance(message, str) and _FORBIDDEN_WRITE.fullmatch(message)
                and isinstance(operation, str) and operation in _HTTP_OPERATIONS and operation != "unknown"):
            stable.append(operation)
            step = error.get("signInStep")
            if operation == "sign_in" and isinstance(step, str) and step in _SIGN_IN_STEPS:
                stable.append(step)
        fingerprint = hashlib.sha256(json.dumps(stable, sort_keys=True, ensure_ascii=False,
                                                separators=(",", ":")).encode()).hexdigest()
        since = (dt.datetime.fromisoformat(row["created_at"]) - dt.timedelta(minutes=AUTOMATIC_DEDUPE_MINUTES)).isoformat()
        if any((previous or {}).get("automatic_fingerprints", {}).get(fingerprint, "") > since
               for previous in previous_by_key.values()):
            return None
    return {key: take_report_slot(previous, row["created_at"], automatic=automatic, fingerprint=fingerprint)
            for key, previous in previous_by_key.items()}


class FeedbackReply(media.WithAttachments):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,100}$")]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class FeedbackDecision(BaseModel):
    decision: Literal["approved", "declined"]
    version: Annotated[str, StringConstraints(min_length=1, max_length=100)]


class ReviewEvent(BaseModel):
    id: uuid.UUID
    role: Literal["reporter", "agent"] = "agent"
    state: Annotated[str, StringConstraints(min_length=1, max_length=50)]
    text: Annotated[str, StringConstraints(max_length=4000)]
    at: AwareDatetime
    historical: bool = False
    expected_updated_at: Annotated[str, StringConstraints(max_length=100)] | None = None


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def feedback_verification_requested(row):
    # The review worker carries the published commit when asking the reporter to verify a fix.
    return row.get("feedback_state") == "pending_user" and bool(row.get("commit"))


def build_view(row):
    fields = {k: row[k] for k in ("game_id", "game_name", "build_stage", "too_long") if row.get(k)}
    return fields


def feedback_group(row):
    state = row.get("feedback_state") or row.get("state") or row["status"]
    if state == "pending_verification" or row.get("verification_requested") or feedback_verification_requested(row):
        return 1
    if state == "pending_user":
        return 3
    if state in ("verified", "handled", "closed", "acknowledged", "declined"):
        return 0
    return 2


def feedback_page(store, user_id, limit, cursor):
    from game_platform.paging import decode_cursor, encode_cursor

    scope = ["feedback", user_id]
    try:
        after = decode_cursor(scope, cursor)
    except ValueError as error:
        raise HTTPException(400, "invalid feedback cursor") from error
    metadata = store.feedback_metadata(user_id) if getattr(store, "scalable", False) else None
    if metadata is None:
        summaries = {item["id"]: item for item in store.user_feedback(user_id)}
        metadata = [(item["id"], feedback_group(item), item["created_at"]) for item in summaries.values()]
        read = lambda ids: [summaries[identifier] for identifier in ids]
    else:
        read = lambda ids: store.feedback_summaries(user_id, ids)
    # Group priority, newest first, with stable ties across inserts and deletes.
    keys = sorted(((f"{group}|{date}|{identifier}", identifier)
                   for identifier, group, date in metadata), reverse=True)
    window = [entry for entry in keys if after is None or entry[0] < after][:limit + 1]
    return read([identifier for _, identifier in window[:limit]]), (
        encode_cursor(scope, window[limit - 1][0]) if len(window) > limit else None)


def public_summary(row):
    state = row.get("feedback_state") or row["status"]
    return {**build_view(row), "id": row["id"], "title": row["text"][:160], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "state": state,
            "verification_requested": feedback_verification_requested(row)}


def awaiting_decision(row):
    decision = row.get("authorization") or {}
    requested_at = row.get("approval_requested_at")
    return row["status"] == "escalated" and (
        not decision or bool(requested_at and
            dt.datetime.fromisoformat(decision["decided_at"]) < dt.datetime.fromisoformat(requested_at)))


def pending_approvals(store):
    after = None
    while True:
        rows, after = store.list_bug_reports(status="escalated", limit=100, after=after)
        yield from (row for row in rows if awaiting_decision(row))
        if not after:
            return


def is_feedback_owner(user, settings):
    return user.id == str(settings.feedback_owner_id) and any(a.kind == "google" for a in user.linked_accounts)


def can_review_feedback(user, settings):
    return bool(user and not user.replaced_by_user_id and
                (user.trusted_reporter is True or is_feedback_owner(user, settings)))


def feedback_view(row):
    return {**public_summary(row), "turn_count": row.get("turn_count", 0), "text": row["text"], "screenshot": row.get("screenshot"),
            "milestones": legacy_milestones(row), "attachments": row.get("attachments", [])}


def feedback_game_links(platform, items):
    """Resolve current codes for both new and existing Build conversations."""
    from game_platform.service import NotFoundError
    codes = {}

    def code_for(game_id):
        if game_id not in codes:
            try:
                game = platform.get_game(game_id, include_code=False)
                codes[game_id] = game.game_code if not game.deleted else None
            except NotFoundError:
                codes[game_id] = None
        return codes[game_id]

    def turn_links(turn):
        if not turn.get("links"):
            return turn
        return {**turn, "links": [
            {**link, "game_code": code} if (code := code_for(link["id"])) else link
            for link in turn["links"]
        ]}

    result = []
    for item in items:
        if (game_id := item.get("game_id")) and (code := code_for(game_id)):
            item = {**item, "game_code": code}
        for field in ("items", "milestones"):
            if field in item:
                item = {**item, field: [turn_links(turn) for turn in item[field]]}
        result.append(item)
    return result


def approval_requester(platform, identifier):
    # Resolve merges and deletions on read. Never reuse the submission snapshot
    # or serialize login subjects, grants or entire provider profiles.
    if not identifier:
        return None
    from game_platform.service import NotFoundError
    try:
        user = platform.get_user(identifier)
    except NotFoundError:
        return None
    return feedback_account_details(user)


def feedback_account_details(user):
    logins = []
    for account in user.linked_accounts:
        profile = account.provider_profile
        login = {"kind": account.kind}
        if account.kind == "email":
            login["emails"] = [account.identifier]
        elif account.kind == "phone":
            login["phone"] = account.identifier
        else:
            for key in ("display_name", "login", "username"):
                if isinstance(profile.get(key), str) and profile[key]:
                    login[key] = profile[key]
            if account.kind == "github":
                emails = profile.get("emails") or []
                verified = [entry["email"] for entry in emails if isinstance(entry, dict)
                            and entry.get("verified") is True and isinstance(entry.get("email"), str)]
                if verified:
                    login["emails"] = list(dict.fromkeys(verified))
            elif (profile.get("email_verified") in (True, "true") or
                  (account.kind == "discord" and profile.get("verified") is True)):
                if isinstance(profile.get("email"), str) and profile["email"]:
                    login["emails"] = [profile["email"]]
        logins.append(login)
    return {"id": user.id, "display_name": user.display_name, "user_code": user.user_code,
            "locale": user.locale, "created_at": user.created_at.isoformat(),
            "email": user.email, "logins": logins}


def approval_summary(row, requester):
    question = row.get("approval_question") or row["text"][:500]
    if proposal := row.get("platform_proposal"):
        # An approval must show the entire file, even for summaries over 500 characters.
        summary = proposal["summary"]
        question = summary if summary.startswith(question) else question + "\n\n" + summary
    return {**public_summary(row), "proposal": question, "requester": requester,
            "draft_name": row.get("draft_name") if not row.get("game_id") else None,
            "requested_at": row.get("approval_requested_at") or row["updated_at"]}


def legacy_milestones(row):
    if "legacy_milestones" in row:
        return row["legacy_milestones"]
    events = []
    for field, state in (("released_at", "pending_verification"), ("rolled_out_at", "verified")):
        if row.get(field) and not row.get("turn_count"):
            events.append({"at": row[field], "state": state, "role": "system", "text": ""})
    return events


def conversation_event(row, change, now):
    if "delete_by" in change:
        return None if row["status"] == "deleted" else {"role": "reporter", "state": "deleted", "at": now, "text": ""}
    if "portal_reply" in change:
        event = {"role": "reporter", "state": "open", "at": now, "text": change["portal_reply"]}
        if change.get("attachments"):
            event["attachments"] = media.metadata(change["attachments"])
        return event
    if "timeline" in change:
        event = change["timeline"]
        if (event["state"] == "investigating" and not event.get("historical")
                and not starts_investigation(row)):
            return None
        return {"role": event.get("role", "agent") if event.get("historical") else "agent",
                "state": event["state"], "at": event["at"], "text": event["text"]}
    if "decision" in change:
        return {"role": "system", "state": change["decision"], "at": now, "text": ""}
    if "status" in change:
        feedback = change.get("feedback") or {}
        state = feedback.get("state", change["status"])
        if state in ("pending", "pending_verification", "verified", "closed"):
            if state == row.get("feedback_state") or (state == "pending" and row.get("investigation_announced")):
                return None
        return {"role": "agent", "at": now, "state": state,
                **({"links": feedback["links"]} if feedback.get("links") else {}),
                "analysis": feedback.get("analysis_summary", ""), "text": feedback.get("message", ""), "reproduced": feedback.get("reproduced", False)}
    return None


def notify_feedback(store, row, event, now):
    from game_platform.models import UserNotification
    if row.get("automatic") or not row.get("reporter_user_id"):
        return
    user = store.get_user(row["reporter_user_id"])
    if not user or user.replaced_by_user_id:
        return
    if event["state"] == "deleted":
        url = "/portal#feedback=" + row["id"]
        entries = tuple(replace(item, read_at=dt.datetime.fromisoformat(now))
                        if item.event == "feedback" and item.url == url and not item.read_at else item
                        for item in user.notifications)
        if entries != user.notifications:
            store.put_user(replace(user, notifications=entries))
        return
    if event["role"] == "reporter":
        return
    titles = {"investigating": "Review started", "pending": "Investigation update", "pending_user": "Reply requested",
              "pending_owner": "Awaiting approval", "pending_verification": "Awaiting live verification",
              "verified": "Fix verified", "closed": "Report closed", "approved": "Proposal approved",
              "declined": "Proposal declined", "acknowledged": "Reply acknowledged"}
    title = titles.get(event["state"], "Feedback update")
    if event["state"] == "pending_user" and feedback_verification_requested(row):
        title = "Fix ready to verify"
    entry = UserNotification(id=uuid.uuid4().hex, event="feedback", title=title,
        body=event["text"][:180] or row["text"][:180], url="/portal#feedback=" + row["id"],
        created_at=dt.datetime.fromisoformat(now))
    store.put_user(replace(user, notifications=(entry, *user.notifications)[:100]))


def starts_investigation(row):
    return (row["status"] == "open" and row.get("feedback_state") in (None, "investigating")
            and not row.get("investigation_announced"))


def changed_report(row, change, *, changed_by, now):
    """Check an optimistic claim/review before changing a stored report header."""
    if "delete_by" in change:
        if row.get("automatic") or row.get("reporter_user_id") != change["delete_by"]:
            raise HTTPException(404, "Feedback not found")
        if row["status"] == "deleted":
            return row
        return {**row, "status": "deleted", "feedback_state": "deleted", "deleted_at": now,
                "updated_at": now, "changed_by": changed_by}
    if row["status"] == "deleted":
        if "portal_reply" in change:
            raise HTTPException(404, "Feedback not found")
        raise HTTPException(409, "This report has been deleted")
    if ((change.get("expected_status") is not None and row["status"] != change["expected_status"])
            or (change.get("expected_updated_at") is not None and row["updated_at"] != change["expected_updated_at"])):
        from game_platform.service import ConflictError
        raise ConflictError("this bug report changed; reload it before updating")
    if not row.get("turn_count") and (milestones := legacy_milestones(row)):
        row = {**row, "legacy_milestones": milestones}
    if change.get("start_investigation"):
        # Keep the input version valid for the worker's guarded final result.
        if row["status"] == "open" and not row.get("feedback_state"):
            return {**row, "feedback_state": "investigating"}
        return row
    if "timeline" in change:
        event = change["timeline"]
        if event["state"] == "investigating" and not event.get("historical") and starts_investigation(row):
            return {**row, "feedback_state": "investigating", "investigation_announced": True}
        return row
    if "portal_reply" in change:
        # Authorization is checked in the same transaction as appending the message.
        if row.get("automatic") or row.get("reporter_user_id") != change["author_id"]:
            raise HTTPException(404, "Feedback not found")
        return {**row, "too_long": False, "platform_proposal": None, "game_approval": False, "resume_game": False,
                "build_stage": None, "reply_to_handled": row["status"] == "handled" or row.get("reply_to_handled", False),
                "previous_closed_state": row.get("feedback_state") if row["status"] == "handled" else row.get("previous_closed_state"),
                "status": "open", "feedback_state": None, "feedback_run": None, "investigation_announced": False,
                "updated_at": now, "changed_by": "reporter", "latest_reply": change["event_id"], "latest_reply_at": now}
    if (change.get("feedback") or {}).get("state") == "acknowledged" and row.get("reply_to_handled"):
        return {**row, "status": "handled", "feedback_state": row.get("previous_closed_state") or "closed",
                "feedback_run": str(change["feedback"]["run"]), "reply_to_handled": False,
                "updated_at": now, "changed_by": changed_by}
    if "mail_delivered" in change:
        stage = change["mail_delivered"]
        if stage == row.get("mail_stage") and stage in ("receipt", "release"):
            next_stage = "release" if stage == "receipt" and row.get("rolled_out_at") else "sent"
            return {**row, "mail_stage": next_stage}
        return row
    if "decision" in change:
        from game_platform.service import ConflictError
        decision = BugReportAuthorizationChange.model_validate(change)
        stored_id = row.get("reporter_user_id")
        user = row.get("user")
        if (stored_id != decision.reporter_user_id
                or (user is not None if stored_id is None else (user or {}).get("id") != stored_id)):
            raise ConflictError("the reporter identity changed")
        current = row.get("authorization")
        if current and (decision.import_existing or current["scope"] != decision.scope.model_dump(mode="json")
                        or dt.datetime.fromisoformat(current["decided_at"]) >= decision.decided_at):
            raise ConflictError("this report already has a newer or differently scoped decision")
        updates = {"authorization": {**decision.model_dump(
            mode="json", include={"decision", "reporter_user_id", "scope", "decided_at"}), "recorded_by": changed_by}}
    elif "score" in change:
        # The shared store operation keeps assessment CAS atomic in every
        # backend. Validate its shape here too, so internal callers cannot
        # combine an assessment with an unrelated status or evidence edit.
        assessment = BugReportAssessmentChange.model_validate(change)
        updates = {"score": assessment.score, "score_rationale": assessment.score_rationale}
    else:
        updates = {"reply_to_handled": False, "status": change["status"], "resolution": change["resolution"],
                   "commit": change.get("commit")}
        if feedback := change.get("feedback"):
            if game := feedback.get("game"):
                if row.get("game_id") and row["game_id"] != game["id"]:
                    raise HTTPException(409, ONE_GAME)
                updates.update(game_id=game["id"], game_name=game["name"], draft_name=None)
            updates.update(build_stage=None, platform_proposal=feedback.get("platform_proposal"),
                           game_approval=feedback.get("game_approval", False),
                           resume_game=feedback.get("resume_game", False),
                           too_long=feedback.get("too_long", row.get("too_long", False)))
            updates.update(feedback_state=feedback["state"], feedback_run=str(feedback["run"]),
                           score=feedback["score"], score_rationale=feedback["rationale"])
        elif row.get("feedback_state"):
            updates.update(feedback_state=None, feedback_run=None)
        if (change.get("feedback") or {}).get("state") == "pending_owner":
            updates.update(approval_question=change["feedback"].get("approval_question") or change["feedback"].get("message", ""), approval_requested_at=now)
        if change["status"] == "handling" and change.get("commit"):
            if change["commit"] != row.get("release_commit") or not row.get("released_at"):
                updates.update(release_commit=change["commit"], released_at=now, rolled_out_at=None)
        elif (feedback and feedback.get("platform_proposal") and feedback["state"] == "pending"
              and row.get("feedback_state") == "pending_verification" and not change.get("commit")
              and row.get("release_commit") == row.get("commit") and not row.get("rolled_out_at")):
            # The review discarded this revision. Production checkpoints also read release_commit.
            updates.update(release_commit=None, released_at=None)
        elif change["status"] == "handled" and change.get("rollout_verified"):
            released_at = row.get("released_at") if row.get("release_commit") == change["commit"] else None
            updates.update(release_commit=change["commit"], released_at=released_at or now,
                           rolled_out_at=now)
        if row["status"] == "handled" and change["status"] != "handled":
            if row.get("mail_stage") == "release":
                updates["mail_stage"] = "sent"
        if row["status"] == "handled" and change["status"] != "handled" and not change.get("commit"):
            updates.update(release_commit=None, released_at=None, rolled_out_at=None)
        if change.get("changes_summary") is not None:
            updates["changes_summary"] = change["changes_summary"]
    return {**row, **updates, "updated_at": now, "changed_by": changed_by}


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))


def _recent_diagnostics(value):
    if _json_bytes(value) <= MAX_DIAGNOSTIC_BYTES:
        return value
    histories = {key: list(reversed(value[key])) for key in _HISTORY_FIELDS if isinstance(value.get(key), list)}
    result = {**value, **{key: [] for key in histories}}
    if _json_bytes(result) > MAX_DIAGNOSTIC_BYTES:
        # Keep room for recent activity even when a legacy client's metadata is large.
        result = {key: [] for key in histories} | {"context": "[truncated]"}
        for key in ("version", "sessionId", "capturedAt", "automatic_error"):
            if key in value and _json_bytes({**result, key: value[key]}) <= MAX_DIAGNOSTIC_BYTES:
                result[key] = value[key]
    size = _json_bytes(result)
    history_budget = MAX_DIAGNOSTIC_BYTES - size

    def recorded_at(entry):
        at = entry.get("at") if isinstance(entry, dict) else None
        return at if isinstance(at, str) else ""

    indices = {key: 0 for key, entries in histories.items() if entries}
    while indices:
        key = max(indices, key=lambda name: recorded_at(histories[name][indices[name]]))
        entry = histories[key][indices[key]]
        indices[key] += 1
        if indices[key] == len(histories[key]):
            del indices[key]
        entry_bytes = _json_bytes(entry)
        if entry_bytes > history_budget:
            continue
        cost = entry_bytes + bool(result[key])
        if size + cost > MAX_DIAGNOSTIC_BYTES:
            break
        result[key].append(entry)
        size += cost
    for key in histories:
        result[key].reverse()
    return result


def clean_diagnostics(value):
    # Retain useful stacks, event names and timing while removing credentials
    # even if an older or modified client forgot its own redaction pass.
    def strings(item):
        if isinstance(item, dict):
            return {key: strings(value) for key, value in item.items()}
        if isinstance(item, list):
            return [strings(value) for value in item]
        if isinstance(item, str):
            # Opaque UUIDs/request ids are essential for correlating the report
            # with server traces. Unlike the public client-error logger, this
            # private store preserves them while removing labelled credentials.
            return _DIAGNOSTIC_SECRET.sub("<redacted>", item)[:20_000]
        return item
    if isinstance(value, dict):
        value = {key: entries[-200:] if key in _HISTORY_FIELDS and isinstance(entries, list) else entries
                 for key, entries in value.items()}
    return strings(observability.redact(value, keep_long_strings=True))


def report_diagnostics(report):
    value = report.diagnostics
    error = value.get("automatic_error")
    if report.automatic and isinstance(error, dict):
        error = dict(error)
        stage = error.pop("gameFailureStage", None)
        context = value.get("context")
        if (error.get("kind") == "game_error" and isinstance(context, dict) and context.get("platform") == "web"
                and isinstance(stage, str) and stage in _GAME_FAILURE_STAGES):
            error["gameFailureStage"] = stage
        operation = error.get("operation")
        step = error.pop("signInStep", None)
        request_id = error.pop("requestId", None)
        response_class = error.pop("inviteAcceptResponseClass", None)
        if error.get("kind") == "http_error":
            invitation = (isinstance(operation, str) and operation in _INVITATION_OPERATIONS
                          and error.get("status") == 409 and error.get("method") == "POST")
            if "operation" in error and (not isinstance(operation, str) or operation not in _HTTP_OPERATIONS):
                error["operation"] = "unknown"
            elif isinstance(operation, str) and operation in _INVITATION_OPERATIONS and not invitation:
                error["operation"] = "unknown"
            sign_in = (operation == "sign_in" and error.get("status") == 403 and error.get("method") == "POST"
                       and isinstance(step, str) and step in _SIGN_IN_STEPS)
            if sign_in:
                error["signInStep"] = step
            read_conflict = error.get("status") == 409 and error.get("method") == "GET"
            if read_conflict:
                # Keep the automatic conflict evidence in a fixed format.
                error = {"kind": "http_error", "message": "HTTP 409 GET", "stack": "",
                         "status": 409, "method": "GET", "operation": error.get("operation", "unknown")}
            if ((sign_in or invitation or (read_conflict and error["operation"] != "unknown"))
                    and isinstance(request_id, str) and _REQUEST_ID.fullmatch(request_id)):
                error["requestId"] = request_id
            if (invitation and operation == "invite_accept" and isinstance(response_class, str)
                    and response_class in _INVITE_ACCEPT_RESPONSE_CLASSES):
                error["inviteAcceptResponseClass"] = response_class
        value = {**value, "automatic_error": error}
    return _recent_diagnostics(clean_diagnostics(value))


class _ReportArrivals:
    """Wake local polls after commit. The durable list covers restarts and buffer rollover."""

    def __init__(self) -> None:
        self.arrivals: deque[tuple[int, str]] = deque(maxlen=256)
        self.lock = Lock()
        self.waiters: dict[asyncio.Event, asyncio.AbstractEventLoop] = {}
        self.instance = uuid.uuid4().hex
        self.sequence = 0

    def wake(self, identifier: str) -> None:
        with self.lock:
            self.sequence += 1
            self.arrivals.append((self.sequence, identifier))
            # Report writes finish on worker threads. Wake each poll on its own loop.
            for event, loop in self.waiters.items():
                loop.call_soon_threadsafe(event.set)
            self.waiters.clear()

    async def poll(self, request: Request, cursor: str):
        event = None
        with self.lock:
            if cursor == f"{self.instance}/{self.sequence}":
                event = asyncio.Event()
                self.waiters[event] = asyncio.get_running_loop()
        if event is not None:
            waiting = time.monotonic()
            try:
                async with asyncio.timeout(ARRIVAL_WAIT_SECONDS):
                    await event.wait()
            except TimeoutError:
                pass
            finally:
                with self.lock:
                    self.waiters.pop(event, None)
                request.state.long_poll_wait_ms = (time.monotonic() - waiting) * 1000
        with self.lock:
            prefix, _, number = cursor.partition("/")
            after = int(number) if prefix == self.instance and number.isascii() and number.isdigit() else -1
            return {
                "cursor": f"{self.instance}/{self.sequence}",
                "reconcile": not self.sequence - len(self.arrivals) <= after <= self.sequence,
                "ids": [identifier for index, identifier in self.arrivals if index > after],
            }


def make_router(platform_dependency, automation_dependency, caller_dependency):
    router = APIRouter()
    arrivals = _ReportArrivals()

    @router.post("/bug-reports", status_code=201)
    async def submit_report(request: Request, platform=Depends(platform_dependency), caller_id=Depends(caller_dependency)):
        expected_admin = request.headers.get("x-bug-report-admin-user")
        if expected_admin is not None and expected_admin != caller_id:
            raise HTTPException(403, "sign in with the original account to send this report")
        key = request.headers.get("idempotency-key")
        if key is not None and not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
            raise HTTPException(400, "invalid bug report idempotency key")
        report_id = (hashlib.sha256(json.dumps([caller_id, key]).encode()).hexdigest()[:32]
                     if key else uuid.uuid4().hex)
        declared = request.headers.get("content-length", "")
        limit = media.MAX_REQUEST_BYTES if caller_id else MAX_REPORT_BYTES
        if declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, "bug report too large")
        body = bytearray()
        try:
            async with asyncio.timeout(UPLOAD_TIMEOUT_SECONDS):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > limit:
                        raise HTTPException(413, "bug report too large")
                    body.extend(chunk)
        except TimeoutError:
            raise HTTPException(408, "bug report upload timed out") from None
        except ClientDisconnect:
            return Response(status_code=observability.CLIENT_CLOSED_REQUEST)
        try:
            report = BugReportCreate.model_validate_json(body)
        except ValueError:
            if len(body) > MAX_REPORT_BYTES:
                raise HTTPException(413, "bug report too large") from None
            # Do not echo the invalid input: it may be private diagnostic data.
            raise HTTPException(422, "invalid bug report: check text, screenshot and diagnostic size") from None
        if not report.attachments and len(body) > MAX_REPORT_BYTES:
            raise HTTPException(413, "bug report too large")
        if report.build and not caller_id:
            raise HTTPException(401, "Sign in to start a Build conversation")
        if report.attachments and (not caller_id or report.automatic):
            raise HTTPException(403, "Sign in to attach files to feedback")
        if report.automatic and ignore_automatic_error(report):
            return JSONResponse(status_code=200, content={"status": "ignored"})
        # ASGI's client is resolved by the server's trusted-proxy policy. The
        # logging context accepts X-Forwarded-For for attribution and must not
        # be used for quotas: a browser can supply its own header prefix.
        client = request.client.host if request.client else "unknown"

        def save():
            # Read identity and save evidence in the same unit of work: the
            # query backend bypasses stale caches for transaction reads.
            with platform._lock:
                now = dt.datetime.now(dt.timezone.utc).isoformat()
                user = platform._store.get_user(caller_id) if caller_id else None
                # Only authenticated, canonical server identity and private operator
                # configuration grant this exception. Submitted diagnostics, names,
                # email addresses and client headers cannot claim it. Manual
                # exemptions do not spend shared network slots. Automatic errors
                # always receive bounded quotas, including for exempt users.
                unlimited = (not report.automatic and user is not None and user.id == caller_id
                             and user.replaced_by_user_id is None
                             and caller_id in request.app.state.bug_report_config.unlimited_user_ids)
                rate_keys = [] if unlimited else ["client:" + hashlib.sha256(client.encode()).hexdigest()]
                if caller_id and not unlimited:
                    rate_keys.append("user:" + caller_id)
                user_info = None if user is None else {
                    "id": user.id, "display_name": user.display_name, "email": user.email,
                    "locale": user.locale, "is_guest": not bool(user.linked_accounts),
                    "linked_account_kinds": [account.kind for account in user.linked_accounts],
                    "created_at": user.created_at.isoformat(), "updated_at": user.updated_at.isoformat(),
                    "token_balance": user.token_balance,
                }
                row = {"id": report_id, "text": clean_diagnostics(report.text) if report.automatic else report.text,
                       "screenshot": None if report.automatic else report.screenshot, "automatic": report.automatic,
                       "diagnostics": report_diagnostics(report), "user": user_info,
                       "reporter_user_id": caller_id, "status": "open", "created_at": now,
                       "updated_at": now, "resolution": "", "commit": None, "changed_by": None,
                       "score": None, "score_rationale": "", "changes_summary": ""}
                if report.build:
                    row["build"] = True
                if report.attachments:
                    row.update(attachments=media.metadata(report.media()), initial_media=report.media())
                created = platform._store.create_bug_report(row, rate_keys=rate_keys, idempotent=key is not None)
                if created is False:
                    return JSONResponse(status_code=200, content={"status": "duplicate"})
                if isinstance(created, dict):
                    return JSONResponse(status_code=200, content={
                        name: created[name] for name in ("id", "status", "created_at")
                    })
                result = {"id": row["id"], "status": row["status"], "created_at": now}
            arrivals.wake(row["id"])
            return result

        return await run_in_threadpool(save)

    def identity(platform, caller):
        user = platform._store.get_user(caller) if caller else None
        if not user or user.replaced_by_user_id:
            raise HTTPException(401, "Sign in to see your feedback")
        return user

    def own_report(platform, user, identifier):
        row = platform._store.get_bug_report(identifier)
        if not row or row["status"] == "deleted" or row.get("automatic") or row.get("reporter_user_id") != user.id:
            raise HTTPException(404, "Feedback not found")
        return row

    def reporter_view(item):
        # Reopen conversations closed by the retired context limit, including on older clients.
        if item.get("too_long"):
            return {**item, "too_long": False}
        return item

    @router.get("/me/feedback")
    def feedback_list(request: Request, platform=Depends(platform_dependency), caller=Depends(caller_dependency),
                      limit: int | None = Query(None, ge=1, le=50), cursor: str | None = None):
        user = identity(platform, caller)
        settings = request.app.state.bug_report_config
        owner = is_feedback_owner(user, settings)
        trusted = can_review_feedback(user, settings)
        if limit is not None or cursor:
            items, next_cursor = feedback_page(platform._store, user.id, limit or 10, cursor)
            return {"trusted": trusted, "owner": owner, "next_cursor": next_cursor,
                    "items": feedback_game_links(platform, map(reporter_view, items))}
        return {"trusted": trusted, "owner": owner,
                "items": feedback_game_links(platform, map(reporter_view, platform._store.user_feedback(user.id)))}

    @router.get("/me/feedback/{identifier}")
    def feedback_detail(identifier: str, request: Request, platform=Depends(platform_dependency),
                        caller=Depends(caller_dependency)):
        user = identity(platform, caller)
        row = own_report(platform, user, identifier)
        return feedback_game_links(platform, [reporter_view(feedback_view(row))])[0]

    @router.delete("/me/feedback/{identifier}")
    def delete_feedback(identifier: str, platform=Depends(platform_dependency), caller=Depends(caller_dependency)):
        user = identity(platform, caller)
        with platform._lock:
            row = platform._store.set_bug_report_status(identifier, {"delete_by": user.id},
                                                        changed_by="reporter", now=utc_now())
        if row is None:
            raise HTTPException(404, "Feedback not found")
        arrivals.wake(identifier)
        return {"state": "deleted"}

    @router.get("/me/feedback/{identifier}/events")
    def feedback_events(identifier: str, request: Request, after: int = Query(0, ge=0), platform=Depends(platform_dependency),
                        caller=Depends(caller_dependency)):
        user = identity(platform, caller)
        result = platform._store.feedback_events(identifier, after, user.id)
        if result is None:
            raise HTTPException(404, "Feedback not found")
        return feedback_game_links(platform, [reporter_view(result)])[0]

    @router.get("/me/feedback/{identifier}/attachments/{message}/{index}", include_in_schema=False)
    def feedback_media(identifier: str, message: str, index: int, platform=Depends(platform_dependency),
                       caller=Depends(caller_dependency)):
        user = identity(platform, caller)
        return media.download(platform._store.feedback_attachment(identifier, message, index, user.id))

    @router.post("/me/feedback/{identifier}/messages")
    async def feedback_reply(identifier: str, request: Request, platform=Depends(platform_dependency),
                             caller=Depends(caller_dependency)):
        reply = await media.read_message(request, FeedbackReply)

        def save():
            with platform._lock:
                user = identity(platform, caller)
                row = platform._store.set_bug_report_status(identifier, {"portal_reply": reply.text,
                    "event_id": str(reply.id), "author_id": user.id, "attachments": reply.media()},
                    changed_by="reporter", now=utc_now())
            if row is None:
                raise HTTPException(404, "Feedback not found")
            arrivals.wake(identifier)
            return {"status": "accepted"}

        return await run_in_threadpool(save)

    def approver(request, platform, caller):
        user = identity(platform, caller)
        if not can_review_feedback(user, request.app.state.bug_report_config):
            raise HTTPException(403, "Trusted reporter access required")
        return user

    @router.get("/me/feedback-approvals")
    def approvals(request: Request, platform=Depends(platform_dependency), caller=Depends(caller_dependency)):
        approver(request, platform, caller)
        requesters = {}
        items = []
        for row in pending_approvals(platform._store):
            identifier = row.get("reporter_user_id")
            if identifier not in requesters:
                requesters[identifier] = approval_requester(platform, identifier)
            items.append(approval_summary(row, requesters[identifier]))
        return {"items": feedback_game_links(platform, sorted(items, key=lambda row: (row["requested_at"], row["id"])))}

    @router.get("/me/feedback-approvals/{identifier}")
    def approval_detail(request: Request, identifier: str, platform=Depends(platform_dependency),
                        caller=Depends(caller_dependency)):
        approver(request, platform, caller)
        row = platform._store.get_bug_report(identifier)
        if not row or not awaiting_decision(row):
            raise HTTPException(404, "Pending approval not found")
        requester = approval_requester(platform, row.get("reporter_user_id"))
        return feedback_game_links(platform, [{**feedback_view(row), **approval_summary(row, requester)}])[0]

    @router.get("/me/feedback-approvals/{identifier}/events")
    def approval_events(request: Request, identifier: str, after: int = Query(0, ge=0),
                        platform=Depends(platform_dependency), caller=Depends(caller_dependency)):
        approver(request, platform, caller)
        result = platform._store.feedback_events(identifier, after, None, approval=True)
        if result is None:
            raise HTTPException(404, "Pending approval not found")
        return feedback_game_links(platform, [result])[0]

    @router.get("/me/feedback-approvals/{identifier}/attachments/{message}/{index}", include_in_schema=False)
    def approval_media(request: Request, identifier: str, message: str, index: int,
                       platform=Depends(platform_dependency), caller=Depends(caller_dependency)):
        approver(request, platform, caller)
        return media.download(platform._store.feedback_attachment(identifier, message, index, None, approval=True))

    @router.post("/me/feedback-approvals/{identifier}")
    def approval(request: Request, identifier: str, choice: FeedbackDecision,
                 platform=Depends(platform_dependency), caller=Depends(caller_dependency)):
        user = approver(request, platform, caller)
        row = platform._store.get_bug_report(identifier)
        if not row or not awaiting_decision(row):
            raise HTTPException(409, "This proposal is no longer pending")
        scope = request.app.state.bug_report_config.feedback_approval_thread
        if not scope:
            raise HTTPException(503, "Feedback approvals are not configured")
        now = utc_now()
        updated = platform._store.set_bug_report_status(identifier, {"decision": choice.decision,
            "reporter_user_id": row.get("reporter_user_id"), "decided_at": now, "expected_status": "escalated",
            "scope": {"repository": "yoav-zibin/course", "branch": "main", "thread_id": str(scope),
                      "api_origin": ["https", "buildplay.fun", 443]}, "expected_updated_at": choice.version},
            changed_by="portal-approver:" + user.id, now=now)
        if updated is None:
            raise HTTPException(409, "This proposal is no longer pending")
        arrivals.wake(identifier)
        return {"decision": choice.decision}

    private = APIRouter(include_in_schema=False,
                        dependencies=[Depends(automation_dependency)])

    @private.post("/admin/bug-reports/{identifier}/build")
    def restricted_build(identifier: str, request: Request,
                         version: Annotated[str, Body(min_length=1, max_length=100)],
                         approve_game: Annotated[bool, Body(strict=True)] = False,
                         delegate_game: Annotated[bool, Body(strict=True)] = False,
                         platform=Depends(platform_dependency)):
        from game_platform.report_build import ReportBuild
        wake_build = request.app.state.report_build_wake
        if wake_build is None:
            raise HTTPException(503, "Build is unavailable")
        result = ReportBuild(platform._store).poll(identifier, version, approve_game=approve_game,
                                                   delegate_game=delegate_game,
                                                   settings=request.app.state.bug_report_config)
        if result["stage"] == "running":
            wake_build.set()
        return result

    @private.post("/admin/bug-reports/{identifier}/investigation")
    def start_investigation(identifier: str, version: Annotated[str, Body(embed=True, min_length=1, max_length=100)],
                            platform=Depends(platform_dependency)):
        row = platform._store.set_bug_report_status(identifier, {"start_investigation": True,
            "expected_updated_at": version}, changed_by="feedback-worker", now=utc_now())
        if row is None:
            raise HTTPException(404, "Feedback not found")
        return {"accepted": True}

    @private.get("/admin/bug-reports/{identifier}/events")
    def private_events(identifier: str, after: int = Query(0, ge=0), platform=Depends(platform_dependency)):
        return platform._store.feedback_events(identifier, after, None)

    @private.get("/admin/bug-reports/{identifier}/audit")
    def audit_evidence(identifier: str, request: Request, platform=Depends(platform_dependency)):
        """Return only text needed to compare a trusted manual report with its handling."""
        store = platform._store
        row = store.get_bug_report(identifier)
        if not row or row.get("automatic") is not False or row["status"] == "deleted":
            return None
        reporter = row.get("reporter_user_id")
        identity = row.get("user")
        if (not reporter or not isinstance(identity, dict) or identity.get("id") != reporter
                or identity.get("is_guest") is not False):
            return None
        # Recheck the canonical account on every read. Approval of one proposal
        # and trust flags in submitted diagnostics grant no access.
        # Use a transaction read to bypass other workers' short-lived account caches.
        with platform._lock:
            user = store.get_user(reporter)
        if (not can_review_feedback(user, request.app.state.bug_report_config)
                or user.id != reporter or not user.linked_accounts):
            return None
        total = row.get("turn_count", 0)
        start = max(0, total - 128)
        turns = []
        while start + len(turns) < total:
            page = store.feedback_events(identifier, start + len(turns), reporter)
            if not page or page["total"] != total or not page["items"]:
                return None
            turns.extend({key: event[key] for key in ("role", "state", "at", "text") if key in event}
                         for event in page["items"])
        fields = ("text", "created_at", "updated_at", "status", "feedback_state",
                  "resolution", "changes_summary", "commit", "rolled_out_at")
        return {"trusted_report": {**{key: row[key] for key in fields if key in row},
                                   "earlier_turns_omitted": start, "timeline": turns}}

    @private.get("/admin/bug-reports/{identifier}/attachments/{message}/{index}")
    def private_media(identifier: str, message: str, index: int, platform=Depends(platform_dependency)):
        item = media.require_media(platform._store.feedback_attachment(identifier, message, index, None))
        return {"name": item["name"], "contents": media.model_content(item)}

    @private.post("/admin/bug-reports/{identifier}/events")
    def record_event(identifier: str, event: ReviewEvent, platform=Depends(platform_dependency)):
        row = platform._store.set_bug_report_status(identifier, {"timeline": event.model_dump(mode="json"),
            "event_id": "agent-" + str(event.id), "expected_updated_at": event.expected_updated_at},
            changed_by="feedback-worker", now=utc_now())
        if row is None:
            raise HTTPException(404, "Feedback not found")
        return {"accepted": True}

    @private.get("/admin/report-arrivals")
    async def report_arrivals(request: Request, cursor: str = Query(default="", max_length=100)):
        return await arrivals.poll(request, cursor)

    @private.get("/admin/bug-reports")
    def list_reports(status: Literal["open", "handling", "escalated", "handled", "deleted", "all"] = "open", limit: int = Query(default=50, ge=1, le=100),
                     cursor: str | None = None, platform=Depends(platform_dependency)):
        store = platform._store
        status = None if status == "all" else status
        scope = [getattr(store, "namespace", "local"), "bug-reports", status]
        try:
            after = decode_cursor(scope, cursor)
            page_size(limit)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        rows, next_after = store.list_bug_reports(status=status, limit=limit, after=after)
        return {"items": [reviewed_report(row) for row in rows],
                "next_cursor": encode_cursor(scope, next_after) if next_after else None}

    @private.get("/admin/bug-reports/{report_id}")
    def get_report(report_id: str, request: Request, platform=Depends(platform_dependency)):
        row = platform._store.get_bug_report(report_id)
        if row is None:
            raise HTTPException(404, "no bug report with that id")
        reporter = row.get("reporter_user_id")
        with platform._lock:
            user = platform._store.get_user(reporter) if reporter else None
        trusted = user.trusted_reporter if user and not user.replaced_by_user_id else False
        if row.get("automatic") is True:
            trusted = bool(user and user.id == reporter and user.linked_accounts and not user.deletion_started_at
                           and can_review_feedback(user, request.app.state.bug_report_config))
        result = {**reviewed_report(row), "trusted_reporter": trusted}
        # Older email-code logins kept the verified email in linked_accounts.
        # Resolve only credential links already present at submission.
        if (not row.get("contact_email") and row.get("automatic") is False
                and (row.get("authorization") or {}).get("decision") == "declined"
                and user and not user.replaced_by_user_id and (row.get("user") or {}).get("id") == user.id
                and "email" in (row["user"].get("linked_account_kinds") or [])):
            submitted = dt.datetime.fromisoformat(row["created_at"])
            result["decline_contact_email"] = next((a.identifier for a in user.linked_accounts
                if a.kind == "email" and a.linked_at <= submitted), None)
        return result

    @private.put("/admin/report-trust/{user_id}")
    def set_trust(user_id: uuid.UUID, trusted: bool, platform=Depends(platform_dependency)):
        with platform._lock:
            user = platform._store.get_user(str(user_id))
            if not user or user.replaced_by_user_id:
                raise HTTPException(404, "canonical user not found")
            platform._store.put_user(replace(user, trusted_reporter=trusted))
        return {"trusted": trusted}

    def reviewer_name(request):
        return getattr(request.state, "automation_name", "") or "admin"

    def update_review(report_id, payload, request, platform):
        if isinstance(payload, BugReportStatusChange) and payload.feedback and payload.feedback.game:
            game = platform.get_game(payload.feedback.game.id, include_code=False)
            payload.feedback.game.name = game.name
        change = payload.model_dump()
        if isinstance(payload, BugReportStatusChange) and payload.feedback:
            # Only an explicit worker decision replaces a previous limit flag.
            if "too_long" not in payload.feedback.model_fields_set:
                change["feedback"].pop("too_long")
        row = platform._store.set_bug_report_status(report_id, change, changed_by=reviewer_name(request),
                                                   now=dt.datetime.now(dt.timezone.utc).isoformat())
        if row is None:
            raise HTTPException(404, "no bug report with that id")
        return reviewed_report(row)

    @private.post("/admin/bug-reports/{report_id}/status")
    def set_status(report_id: str, payload: BugReportStatusChange, request: Request,
                   platform=Depends(platform_dependency)):
        return update_review(report_id, payload, request, platform)

    @private.post("/admin/bug-reports/{report_id}/assessment")
    def set_assessment(report_id: str, payload: BugReportAssessmentChange, request: Request,
                       platform=Depends(platform_dependency)):
        return update_review(report_id, payload, request, platform)

    @private.post("/admin/bug-reports/{report_id}/authorization")
    def set_authorization(report_id: str, payload: BugReportAuthorizationChange, request: Request,
                          platform=Depends(platform_dependency)):
        return update_review(report_id, payload, request, platform)

    router.include_router(private)
    return router
