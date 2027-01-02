"""FastAPI routes for the game platform."""

import asyncio
import datetime as dt
import itertools
import hashlib
import html
import json
import logging
import mimetypes
import os
import re
import secrets
import threading
import time
from dataclasses import replace
from functools import lru_cache
from collections.abc import Awaitable, Callable, Sequence
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Final, Literal, cast
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from game_platform import core_rewards, daily_puzzle, daily_seed, puzzle_library, tournament, tournament_campaign
from game_platform.query_store import QueryStore, retry_transaction

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from google.api_core.exceptions import DeadlineExceeded, ServiceUnavailable
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, TypeAdapter, ValidationError

from game_platform.invariants import InvariantRequest, InvariantReport, check_invariants
from game_platform.game_codes import is_valid_game_code
from game_platform import i18n, match_board_preview, observability, portal_analytics, ratings, refresh_versions
from game_platform import ad_measurement, public_pages, web_funnel
from game_platform.resource_events import limit_hit
from game_platform.request_limits import GameValidationRate, RequestLimits
from game_platform.cosmetics import public_appearance
from game_platform.deploy.retain_portal_entry_scripts import ENTRY_PREFIX, HASHED_SCRIPT, is_archivable_asset
from game_platform.game_input_metrics import game_input_metrics
from game_platform.public_payload import PublicPayload, cached_public_payload
from game_platform.models import Match, MatchStatus, User
from game_platform.game_catalog import public_community_paths, public_game_text
from game_platform.read_cache import paced_rows
from game_platform.schemas import (
    BatchSubRequest,
    BatchSubResponse,
    GameStringsOut,
    BundleOut,
    CatalogOut,
    GamesTextOut,
    GameTextOut,
    CampaignLinkCreate,
    CampaignSpendUpdate,
    LocaleOut,
    LocalesOut,
    AuthConfigOut,
    AuthResponse,
    DailySeedLeaderboardOut,
    DailySeedStartOut,
    DailySeedTodayOut,
    DeletionRequest,
    EmailStart,
    ExperimentActiveUpdate,
    GameOut,
    GameSummaryOut,
    LegacyGameOut,
    LegacyGameDetailOut,
    GoogleLogin,
    GoogleLoginAttribution,
    GoogleRedirectLogin,
    MagicLinkConsume,
    MagicLinkStart,
    MagicLinkStarted,
    HealthOut,
    InviteCreate,
    MatchShare,
    OpponentInvite,
    PreviousOpponentOut,
    InviteOut,
    InviteViewOut,
    MatchCreate,
    MatchCategoryRemoval,
    MatchCategoryRemovalResult,
    MatchRemovalBatch,
    MatchRemovalResult,
    SinglePlayerSync,
    FeedbackCreate,
    FeedbackOut,
    FeedbackStatusChange,
    MatchOut,
    MatchReactionCreate,
    MatchReactionOut,
    MatchSummaryOut,
    CommunityMatchCreate,
    RandomOpponentMatch,
    MatchHistoryOut,
    MergeRequest,
    MoveCreate,
    MoveOut,
    PhoneStart,
    CustomPushOut,
    CustomPushRequest,
    PushConfigOut,
    NativePushSubscribe,
    NotificationsOut,
    UserNotificationOut,
    NotificationReadOut,
    PushSubscribe,
    PushSubscriptionOut,
    CosmeticOut,
    ReferralsOut,
    StoreOut,
    TranslationOut,
    TranslationSet,
    UserActivityOut,
    UserCreate,
    UserOut,
    UserUpdate,
    UserWithPasswordOut,
    VerificationStarted,
    VerifyCode,
    cosmetics_catalog,
    GameVoteCreate,
    GameVoteOut,
    StorePurchaseRequest,
    StoreLookRequest,
    AvatarChoiceRequest,
    PassClaimRequest,
    ShowcaseRequest,
    GameRatingsOut,
)
from game_platform.service import (
    BUNDLED_GAME_ID,
    CAMPAIGN_EXPERIMENT_ID,
    VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL,
    VERIFICATION_TTL_SECONDS,
    VerificationCapacityError,
    ConflictError,
    ForbiddenError,
    GamePlatform,
    LinkDecision,
    GameMessageError,
    InvalidRequestError,
    NoDailyChallenge,
    NotFoundError,
    PlatformError,
    TooManyRequestsError,
    StorageUnavailableError,
    UnauthorizedError,
    AccountDeletionInProgressError,
)
from game_platform.config import AuthConfig, BugReportConfig, PushConfig
from game_platform.models import LinkedAccountKind
from game_platform.oauth import ProviderError, verify_google_id_token, verify_google_redirect_token
from game_platform import oauth_providers
from game_platform.magic_links import (
    MAGIC_LINK_TTL_SECONDS,
    MagicLinkError,
    MagicLinkRateLimitError,
    MagicLinkStore,
)
from game_platform.oauth_providers import OAuthStateStore
from game_platform.push import vapid_public_key
from game_platform.senders import (
    CodeSender, EmailRecipientRejected, LogSender, PhoneRecipientRejected, SenderError,
    TwilioVerifyClient,
)

_STATUS_OF_ERROR: Final[tuple[tuple[type[PlatformError], HTTPStatus], ...]] = (
    (UnauthorizedError, HTTPStatus.UNAUTHORIZED),
    (ForbiddenError, HTTPStatus.FORBIDDEN),
    (NotFoundError, HTTPStatus.NOT_FOUND),
    (InvalidRequestError, HTTPStatus.BAD_REQUEST),
    (ConflictError, HTTPStatus.CONFLICT),
    (TooManyRequestsError, HTTPStatus.TOO_MANY_REQUESTS),
    (StorageUnavailableError, HTTPStatus.SERVICE_UNAVAILABLE),
)


async def _get_platform(request: Request) -> GamePlatform:
    """Read app state on the event loop to avoid a worker handoff per dependency lookup."""
    platform = request.app.state.platform
    assert isinstance(platform, GamePlatform)
    return platform


Platform = Annotated[GamePlatform, Depends(_get_platform)]


def _get_authenticated_user(
    platform: Platform,
    request: Request,
    x_user_id: Annotated[str | None, Header()] = None,
    x_user_password: Annotated[str | None, Header()] = None,
) -> User:
    from game_platform.club_auth import authorize
    user = platform.authenticate(user_id=x_user_id, password=x_user_password)
    authorize(platform, request, user)
    if "buildplay.identity" in request.scope:
        request.scope["buildplay.identity"]["user"] = (user.id, bool(user.linked_accounts))
    request.state.metrics_user_id = user.id
    if request.method == "POST" or (request.method == "PUT" and request.url.path.startswith("/messenger/rooms/")):
        portal_analytics.identify(request, user)
    # Apply private preferences only after verifying the account.
    if user.locale:
        request.state.locale = i18n.negotiate(
            explicit=request.query_params.get("lang"), saved=user.locale,
            accept_language=request.headers.get("accept-language"),
        )
    return user


def _get_caller_id(
    platform: Platform,
    request: Request,
    x_user_id: Annotated[str | None, Header()] = None,
    x_user_password: Annotated[str | None, Header()] = None,
) -> str:
    return _get_authenticated_user(platform, request, x_user_id, x_user_password).id


CallerId = Annotated[str, Depends(_get_caller_id)]


def _get_user_or_none(
    platform: Platform,
    request: Request,
    x_user_id: Annotated[str | None, Header()] = None,
    x_user_password: Annotated[str | None, Header()] = None,
) -> User | None:
    """Read public data anonymously unless the credentials verify."""
    try:
        return _get_authenticated_user(platform, request, x_user_id, x_user_password)
    except AccountDeletionInProgressError:
        raise
    except UnauthorizedError:
        return None


OptionalUser = Annotated[User | None, Depends(_get_user_or_none)]


def _get_caller_id_or_none(
    platform: Platform,
    request: Request,
    x_user_id: Annotated[str | None, Header()] = None,
    x_user_password: Annotated[str | None, Header()] = None,
) -> str | None:
    user = _get_user_or_none(platform, request, x_user_id, x_user_password)
    return user.id if user else None


OptionalCallerId = Annotated[str | None, Depends(_get_caller_id_or_none)]


def _get_caller_id_or_anonymous(
    platform: Platform,
    request: Request,
    x_user_id: Annotated[str | None, Header()] = None,
    x_user_password: Annotated[str | None, Header()] = None,
) -> str | None:
    """The caller's id when supplied credentials authenticate, otherwise anonymous.
    Invalid supplied credentials are rejected instead of silently ignored."""
    if x_user_id is None and x_user_password is None:
        return None
    return _get_authenticated_user(platform, request, x_user_id, x_user_password).id


LoginCaller = Annotated[str | None, Depends(_get_caller_id_or_anonymous)]


def _is_local_automation(request: Request) -> bool:
    if request.scope.get("buildplay.batch_item"):
        return False
    # Production binds a separate listener after slot activation. Public traffic
    # also arrives from a local peer (Caddy), but on a different server socket.
    server = request.scope.get("server")
    loopback = {"127.0.0.1", "::1"}
    if not server or server[0] not in loopback or not request.client or request.client.host not in loopback:
        return False
    port = request.app.state.automation_port
    if (port is not None and server[1] != port) or not request.client.port:
        return False
    # Reject browser requests (including forms and DNS rebinding) and proxies.
    if request.url.hostname not in loopback | {"localhost"}:
        return False
    if any(key in {"origin", "referer", "forwarded", "x-real-ip"} or
           key.startswith(("x-forwarded-", "sec-fetch-")) for key in request.headers):
        return False
    if "text/html" in request.headers.get("accept", "").lower():
        return False
    return True


def _require_local(request: Request) -> None:
    if not _is_local_automation(request):
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Direct loopback access is required.")


def _require_admin_automation(request: Request) -> None:
    _require_local(request)
    _check_automation_password(request)


def _check_automation_password(request: Request) -> None:
    expected = request.app.state.automation_digest
    values = request.headers.getlist("authorization")
    if not expected or len(values) != 1 or not secrets.compare_digest(
        hashlib.sha256(values[0].encode()).digest(), expected
    ):
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Administrator credentials required.")
    request.state.automation_name = request.headers.get("x-automation-name", "")[:200]


AdminAutomation = Annotated[None, Depends(_require_admin_automation)]

router = APIRouter()

# Health


@router.get("/health", responses={HTTPStatus.SERVICE_UNAVAILABLE: {"model": HealthOut}})
def health(platform: Platform, request: Request, response: Response) -> HealthOut:
    """Whether the server is up and saving its data: 200 when healthy, 503 when the
    data file can't be written (changes would be lost on restart). Public and cheap,
    for uptime checks and load balancers."""
    error = platform.storage_error()
    if error is not None:
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
    return HealthOut(
        status="ok" if error is None else "degraded",
        uptime_seconds=int(time.monotonic() - request.app.state.started_at),
        storage=error or "ok",
    )


@router.get("/agent-reference", include_in_schema=False, dependencies=[Depends(_require_local)])
def agent_reference_file(platform: Platform, response: Response, file: str = "catalog.jsonl",
                         game_id: str | None = None, locale: str = "en", offset: int = Query(0, ge=0)):
    """Direct VM readers get the same public projection as isolated tool calls."""
    from game_platform import agent_reference
    response.headers["Cache-Control"] = "no-store"
    if file in agent_reference.APP_FILES and game_id is None:
        result = agent_reference.read(file, locale=locale, offset=offset)
    else:
        store = platform._store
        if not hasattr(store, "builder_games"):
            raise HTTPException(404, "Reference unavailable.")
        try:
            games = store.builder_games()
        except RuntimeError:
            raise HTTPException(503, "Reference unavailable.") from None
        if file == "catalog.jsonl" and game_id is None:
            return agent_reference.index(games, offset)
        game = games.get(game_id)
        if game is None:
            raise HTTPException(404, "Reference unavailable.")
        result = agent_reference.read(file, game=game, locale=locale, offset=offset)
    if "error" in result:
        raise HTTPException(404, "Reference unavailable.")
    return result


# Batched reads

MAX_BATCH_REQUESTS: Final = 50
MAX_PARALLEL_BATCH_ITEMS: Final = 4

# Headers a sub-request inherits from the /batch call, so it behaves as if the
# caller had made it directly (auth, campaign, language). Hop-by-hop and
# content headers are not forwarded: a sub-request is always a GET with no body.
_BATCH_FORWARDED_HEADERS: Final = (
    "x-user-id",
    "x-user-password",
    "x-campaign-code",
    "x-visitor-id",
    "x-link-open",
    "x-portal-platform",
    "user-agent",
    "accept-language",
)
_BATCH_JSON_BODY: Final = TypeAdapter(JsonValue)


async def _dispatch_batch_item(request: Request, item: object, budget: list[int],
                               versions: refresh_versions.BatchVersions, index: int) -> BatchSubResponse:
    """Runs one batched GET through the app itself, so it gets the same routing,
    auth and error handling as a direct call, and returns its status and JSON
    body. A malformed item, a non-GET method or a /batch path is reported as a
    400 for that item alone, never for the whole batch."""
    if isinstance(item, str):
        method, path = "GET", item
    elif isinstance(item, dict):
        try:
            parsed = BatchSubRequest.model_validate(item)
        except ValueError:
            return BatchSubResponse(status=HTTPStatus.BAD_REQUEST, body={"detail": "each request must be an object with a path"})
        method, path = parsed.method, parsed.path
    else:
        return BatchSubResponse(status=HTTPStatus.BAD_REQUEST, body={"detail": "each request must be an object or a path string"})
    if method != "GET":
        return BatchSubResponse(status=HTTPStatus.BAD_REQUEST, body={"detail": "only GET requests can be batched"})
    if not isinstance(path, str) or not path.startswith("/"):
        return BatchSubResponse(status=HTTPStatus.BAD_REQUEST, body={"detail": "path must start with /"})
    if len(path) > 4096 or path.startswith("//") or any(ord(c) < 32 for c in path):
        limit_hit("batch_path")
        return BatchSubResponse(status=400, body={"detail": "invalid path"})
    split = urlsplit(path)
    if split.path.rstrip("/") == "/batch":
        return BatchSubResponse(status=HTTPStatus.BAD_REQUEST, body={"detail": "cannot batch /batch"})
    if (split.fragment or not re.match(r"^/(?:games|users|matches|v2/(?:games|matches|users|admin)|messenger|friends|invites|me|auth/me|admin)(?:/|$)", split.path)
            or "/attachments/" in split.path or split.path.endswith("/cover")):
        return BatchSubResponse(status=400, body={"detail": "only JSON player reads can be batched"})
    headers = [
        (name.encode(), request.headers[name].encode("latin-1"))
        for name in _BATCH_FORWARDED_HEADERS
        if name in request.headers
    ]
    versions.forward(index, headers)
    scope: Scope = {
        "type": "http",
        "http_version": request.scope.get("http_version", "1.1"),
        "method": "GET",
        "scheme": request.url.scheme,
        "buildplay.batch_item": True,
        "buildplay.identity": request.scope.get("buildplay.identity", {}),
        "path": split.path,
        "raw_path": split.path.encode(),
        "query_string": split.query.encode(),
        "root_path": "",
        "headers": headers,
        "client": request.client,
        "server": request.scope.get("server"),
        "state": {},
        "app": request.app,
    }
    sent_body = False

    async def receive() -> Message:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    status = HTTPStatus.INTERNAL_SERVER_ERROR
    chunks: list[bytes] = []

    async def send(message: Message) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            versions.capture(index, message)
        elif message["type"] == "http.response.body":
            chunk = message.get("body", b"")
            if 0 <= budget[0] < len(chunk):
                limit_hit("batch_response_bytes")
            budget[0] -= len(chunk)
            if budget[0] >= 0:
                chunks.append(chunk)

    await request.app(scope, receive, send)
    if budget[0] < 0:
        return BatchSubResponse(status=413, body={"detail": "read separately"})
    raw = b"".join(chunks)
    if not raw:
        return BatchSubResponse(status=status, body=None)
    try:
        # Parse and validate in one pass, then reuse the validated JSON tree.
        body = _BATCH_JSON_BODY.validate_json(raw)
    except ValidationError:
        # Preserve text responses and other encodings accepted by json.loads.
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = raw.decode("utf-8", "replace")
        return BatchSubResponse(status=status, body=body)
    return BatchSubResponse.model_construct(status=status, body=body)


@router.get("/batch")
async def batch_gets(request: Request, requests: str, response: Response) -> list[BatchSubResponse]:
    """Runs several GET requests in one call and returns their statuses and JSON
    bodies in request order. [requests] is a JSON array in the query string,
    each item an object {"method": "GET", "path": "/games"} or a bare path
    string. A sub-request that fails (unknown id, not found, not authorized)
    reports its own status and error body; it never fails the whole batch.
    At most 50 requests per call."""
    try:
        items = json.loads(requests)
    except (ValueError, RecursionError):
        raise HTTPException(HTTPStatus.BAD_REQUEST, "requests must be a JSON array") from None
    if not isinstance(items, list):
        raise HTTPException(HTTPStatus.BAD_REQUEST, "requests must be a JSON array") from None
    if len(items) > MAX_BATCH_REQUESTS:
        limit_hit("batch_operations")
        raise HTTPException(
            HTTPStatus.BAD_REQUEST, f"at most {MAX_BATCH_REQUESTS} requests per batch"
        )
    charge = request.scope.get("buildplay.charge")
    if charge and len(items) > 1 and not charge(len(items) - 1):
        raise HTTPException(429, "Request limit reached", headers={"Retry-After": "1", "X-BuildPlay-Busy": "1"})
    slots = asyncio.Semaphore(MAX_PARALLEL_BATCH_ITEMS)
    deadline = request.scope.get("buildplay.deadline", time.monotonic() + 1)
    budget = [4 * 1024 * 1024]

    versions = refresh_versions.BatchVersions(request, len(items))

    def timed_out():
        limit_hit("batch_timeout")
        return BatchSubResponse(status=429, body={"detail": "Server busy. Please retry"})

    async def run(index, item):
        try:
            await asyncio.wait_for(slots.acquire(), max(0, deadline - time.monotonic()))
        except TimeoutError:
            return timed_out()
        try:
            if time.monotonic() >= deadline:
                return timed_out()
            if budget[0] < 0:
                return BatchSubResponse(status=413, body={"detail": "read separately"})
            return await _dispatch_batch_item(request, item, budget, versions, index)
        finally:
            slots.release()

    results = await asyncio.gather(
        *(run(index, item) for index, item in enumerate(items)),
        return_exceptions=True,
    )
    if results and all(isinstance(row, BatchSubResponse) and row.status == 204 for row in results) and all(
        tag != "-" for tag in versions.versions
    ):
        empty = Response(status_code=204)
        versions.finish(empty)
        return empty
    versions.finish(response)
    return [
        result
        if isinstance(result, BatchSubResponse)
        else BatchSubResponse(
            status=HTTPStatus.INTERNAL_SERVER_ERROR, body={"detail": "internal server error"}
        )
        for result in results
    ]


# Browser error reports

MAX_CLIENT_ERROR_BYTES: Final = 4096


class ClientErrorReport(BaseModel):
    """What a page tells the server about an error it hit (no passwords, tokens or user
    data: the page sends the error's message, which is also cleaned here)."""

    model_config = ConfigDict(extra="ignore")
    kind: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
    message: Annotated[str, Field(max_length=1000)] = ""
    page: Annotated[str, Field(max_length=500)] = ""
    user_agent: Annotated[str, Field(max_length=500)] = ""


@router.post("/client-errors", status_code=HTTPStatus.ACCEPTED)
async def report_client_error(request: Request) -> dict[str, bool]:
    """Public. A page reports an error (a script error, or the device's storage being
    full) so it reaches the server's log as a `client_error` event. The body is small JSON
    (kind, message, page, user_agent); each client may send a few per minute (429 after)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_CLIENT_ERROR_BYTES:
        raise HTTPException(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "report too large")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_CLIENT_ERROR_BYTES:
            raise HTTPException(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "report too large")
    monitor: observability.Monitor = request.app.state.monitor
    client = observability.CLIENT.get() or "unknown"
    # Counted before the body is checked, so garbage can't be sent without limit either.
    if not monitor.take_client_error_slot(client):
        raise HTTPException(HTTPStatus.TOO_MANY_REQUESTS, "too many error reports; try again later")
    try:
        report = ClientErrorReport.model_validate_json(bytes(body))
    except ValueError:
        raise HTTPException(HTTPStatus.UNPROCESSABLE_ENTITY, "invalid error report") from None
    page = urlsplit(report.page)
    monitor.log_client_error(
        client,
        {
            "kind": report.kind,
            "message": observability.scrub_text(report.message, 500),
            # Only the path: a query or fragment may hold a token.
            "page": observability.scrub_text(page.path or report.page, 200),
            "user_agent": observability.scrub_text(
                report.user_agent or request.headers.get("user-agent", ""), 200
            ),
        },
    )
    return {"ok": True}


@router.get("/c/{campaign_code}")
def campaign_link(platform: Platform, request: Request, campaign_code: str) -> RedirectResponse:
    platform.record_campaign_click(campaign_code=campaign_code)
    params = {"campaign": campaign_code}
    for name in ("utm_source", "utm_medium", "utm_campaign"):
        value = request.query_params.get(name, "")
        if 0 < len(value) <= 100:
            params[name] = value
    return RedirectResponse(
        f"/portal?{urlencode(params)}",
        status_code=HTTPStatus.FOUND,
    )


def _match_out(
    platform: GamePlatform, match: Match, caller_id: str | None = None, *,
    include_ratings: bool = True,
) -> MatchOut:
    """A match for the API, stamped with the platform's time (for speed-match
    countdowns). Multiplayer returns public rules state or a private projection. Private
    single-player matches also return the owner's complete portable save so
    that account can resume its local rules runner on another device."""
    snapshot = (platform.single_player_snapshot(match)
                if caller_id == match.owner_user_id and match.effective_match_kind != "multiplayer"
                else None)
    view = replace(match, state=platform.view_state(match, caller_id), single_player_state=snapshot)
    now = platform.now()
    result = MatchOut.of(view, now=now)
    if match.rematch_match_id and not match.community_match:
        result.rematch_match_id = platform.visible_rematch_id(match, caller_id)
    community_seat = match.community_seat_of(caller_id)
    if community_seat is not None:
        result.community_player_index = community_seat.player_index
    if include_ratings:
        by_user = {}
        for player in result.players:
            user_id = player.user_id
            if user_id is None:
                continue
            if user_id not in by_user:
                try:
                    user = platform.get_user(user_id)
                    by_user[user_id] = user.game_ratings.get(match.game_id, ratings.INITIAL_RATING)
                except NotFoundError:
                    by_user[user_id] = None
            player.rating = by_user[user_id]
    result.can_respond_to_rematch = (
        match.awaiting_rematch_confirmation and caller_id != match.owner_user_id
        and caller_id in match.reserved_for_user_ids
    )
    result.can_accept_opponent_invite = platform.has_match_opponent_invite(match, caller_id)
    result.recent_reactions = [
        MatchReactionOut.of(reaction)
        for reaction in platform.recent_match_reactions(match.id, now=now)
    ]
    return result


def _match_summary_out(platform: GamePlatform, match: Match) -> MatchSummaryOut:
    """A match for a list: no state, so no per-match view work — see
    [MatchSummaryOut]."""
    return MatchSummaryOut.of(match, now=platform.now())


# Users


@router.post("/validation/invariants", tags=["validation"])
def validate_invariants(body: InvariantRequest) -> InvariantReport:
    """Validate a supplied closed dataset without accessing or modifying server data.

    Use raw snapshot-shaped records (seats, nested rules, and full move history).
    Credentials, code, and game state are not required. Missing references are
    errors; incomplete legacy first-turn history is reported as a warning.
    """
    return check_invariants(body)


@router.post("/users", status_code=HTTPStatus.CREATED)
def create_user(
    platform: Platform,
    body: UserCreate,
    x_campaign_code: Annotated[str | None, Header()] = None,
    x_visitor_id: Annotated[str | None, Header()] = None,
) -> UserWithPasswordOut:
    """Sign in to a configured shared test account, or create a new guest."""
    shared = platform.muse_guest_player(body.display_name)
    if shared is not None:
        return UserWithPasswordOut.of_user(shared)
    user = platform.create_user(
        display_name=body.display_name,
        locale=body.locale,
        invite_user_code=body.invite_user_code,
        invite_match_id=body.invite_match_id,
        invite_token=body.invite_token,
        campaign_code=x_campaign_code,
        visitor_id=x_visitor_id,
    )
    return UserWithPasswordOut.of_user(user)


@router.post("/analytics/website-visit", status_code=HTTPStatus.NO_CONTENT, include_in_schema=False)
def website_visit(request: Request, platform: Platform,
                  x_visitor_id: Annotated[str | None, Header()] = None,
                  x_web_visit_source: Annotated[str | None, Header()] = None) -> Response:
    if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        raise HTTPException(403, "Website visits must be same-origin")
    if x_web_visit_source not in web_funnel.SOURCES or not web_funnel.visitor(x_visitor_id):
        raise HTTPException(400, "Invalid website visit")
    with platform._lock:
        web_funnel.visit(platform._store, x_visitor_id, x_web_visit_source, platform.now(), request.headers)
    return Response(status_code=HTTPStatus.NO_CONTENT, headers={"Cache-Control": "no-store"})


@router.get("/admin/analytics/placements", include_in_schema=False)
def web_placements(platform: Platform, automation: AdminAutomation, start: int, end: int):
    if start < 0 or not 0 < end - start <= web_funnel.WINDOW_SECONDS:
        raise HTTPException(400, "Choose up to seven days of arrivals in Unix seconds")
    return JSONResponse(web_funnel.placement_report(platform._store, start, end),
                        headers={"Cache-Control": "private, no-store"})


@router.post("/analytics/ad-measurement", status_code=204, include_in_schema=False)
def ad_measurement_choice(request: Request, platform: Platform) -> Response:
    headers = request.headers
    choice = headers.get("x-ad-choice")
    if headers.get("sec-fetch-site") != "same-origin" or choice not in ("allow", "withdraw"):
        raise HTTPException(403, "Invalid measurement request")
    if choice == "allow" and headers.get("sec-gpc") == "1":
        raise HTTPException(403, "Privacy signal enabled")
    with platform._lock:
        accepted = ad_measurement.choice(
            platform._store, headers.get("x-visitor-id"), platform.now(), grant=choice == "allow",
            campaign=headers.get("x-campaign-code", ""), kind=headers.get("x-ad-kind", ""),
            click=headers.get("x-ad-click", ""))
    if not accepted:
        raise HTTPException(400, "Measurement unavailable")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/admin/ad-measurement/pending", include_in_schema=False)
def pending_ad_measurement(platform: Platform, automation: AdminAutomation, cursor: str | None = None):
    with platform._lock:
        batch = ad_measurement.pending(platform._store, platform.now(), cursor)
    return JSONResponse(batch, headers={"Cache-Control": "no-store"})


@router.post("/admin/ad-measurement/ack", status_code=204, include_in_schema=False)
def ack_ad_measurement(platform: Platform, automation: AdminAutomation,
                       x_ad_receipt: Annotated[str, Header(min_length=1)],
                       x_ad_transaction: Annotated[str, Header(min_length=1)]) -> Response:
    with platform._lock:
        ad_measurement.acknowledge(platform._store, x_ad_receipt, x_ad_transaction)
    return Response(status_code=204)


# The caller's own data. Declared before /users/{user_id} so "me" isn't taken for an id.


@router.post("/users/me/deletion-request")
def request_account_deletion(platform: Platform, caller_id: CallerId, body: DeletionRequest) -> UserOut:
    """Schedule confirmed account deletion after the 24-hour undo period."""
    return UserOut.of(platform.request_account_deletion(caller_id=caller_id, confirmed=body.confirmed), own=True)


@router.delete("/users/me/deletion-request")
def cancel_account_deletion(platform: Platform, caller_id: CallerId) -> UserOut:
    """Undo a deletion request before its deadline and before purge starts."""
    return UserOut.of(platform.cancel_account_deletion(caller_id=caller_id), own=True)


@router.post("/users/me/analytics/page/{page}", status_code=HTTPStatus.NO_CONTENT)
def analytics_page(page: str, request: Request, caller_id: CallerId) -> None:
    if page not in portal_analytics.PAGES:
        raise HTTPException(400, "Unknown page")
    analytics, _, dimensions = request.state.analytics_actor
    analytics.count("page/" + page, dimensions)


@router.get("/users/me/analytics")
def analytics_report(request: Request, response: Response,
                     caller: Annotated[User, Depends(_get_authenticated_user)],
                     metric: str = "live", dimension: str = "all",
                     start: int | None = None, end: int | None = None):
    from game_platform.bug_reports import can_review_feedback

    if not can_review_feedback(caller, request.app.state.bug_report_config):
        raise HTTPException(403, "Trusted access required")
    allowed = {"all", *portal_analytics.DIMENSIONS}
    if metric == "pages":
        allowed.add("page")
    if metric == "actions":
        allowed.add("action")
    if metric == "web_funnel":
        allowed = {"all"}
    params = request.query_params
    if (metric not in portal_analytics.METRICS or dimension not in allowed
            or any(key not in {"metric", "dimension", "start", "end", "lang"}
                   or len(params.getlist(key)) > 1 for key in params)):
        raise HTTPException(400, "Choose one metric and one breakdown")
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return request.app.state.analytics.report(metric, dimension, start, end)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/users/me/attention")
def attention_counts(platform: Platform, caller: Annotated[User, Depends(_get_authenticated_user)],
                     request: Request, response: Response) -> dict[str, int]:
    from game_platform import messenger_calls, messenger_inbox
    from game_platform.bug_reports import can_review_feedback, pending_approvals

    store = platform._store
    response.headers["Cache-Control"] = "private, no-store"
    daily = platform.daily_status(caller_id=caller.id)
    cleared_feedback = platform.cleared_feedback_reminders(caller)
    indexed = store.feedback_metadata(caller.id) if getattr(store, "scalable", False) else None
    counts = {
        "streak": int(daily["streak"] > 0 and not daily["counted_today"]),
        "chats": 0,
        "calls": 0,
        "matches": platform.count_unread_turns(caller),
        # Installed clients validate all three counts before displaying any badges.
        "build": 0,
        "feedback": sum(group == 3 and mid not in cleared_feedback for mid, group, _ in indexed)
        if indexed is not None else sum(
            1 for report in store.user_feedback(caller.id)
            if report["state"] == "pending_user" and not report["verification_requested"]
            and report["id"] not in cleared_feedback
        ),
    }
    if getattr(store, "scalable", False):
        counts["chats"] = messenger_inbox.unread_count(store, caller.id)
        counts["calls"] = messenger_calls.missed_count(store, caller.id)
    if can_review_feedback(caller, request.app.state.bug_report_config):
        counts["approvals"] = sum(1 for _ in pending_approvals(store))
    return counts


@router.get("/users/me/notifications")
def list_notifications(
    request: Request, platform: Platform, caller: Annotated[User, Depends(_get_authenticated_user)],
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Field(max_length=200)] = None,
) -> NotificationsOut:
    page = platform.list_notifications(caller=caller, limit=limit, cursor=cursor,
                                       native=portal_analytics.native_client(request))
    return NotificationsOut(
        items=[UserNotificationOut.of(item) for item in page["items"]],
        next_cursor=page["next_cursor"], unread_count=page["unread_count"],
    )


@router.post("/users/me/notifications/{through_id}/clear")
def clear_notifications(request: Request, platform: Platform, caller_id: CallerId, through_id: str) -> list[str]:
    return platform.clear_notifications(caller_id=caller_id, through_id=through_id,
                                        native=portal_analytics.native_client(request))


@router.post("/users/me/notifications/{notification_id}/read")
def read_notification(platform: Platform, caller_id: CallerId,
                      notification_id: str) -> NotificationReadOut:
    item, dismissed_ids = platform.read_notification(
        caller_id=caller_id, notification_id=notification_id,
    )
    return NotificationReadOut(
        **UserNotificationOut.of(item).model_dump(),
        dismissed_notification_ids=list(dismissed_ids),
    )


@router.post("/users/me/notifications/{notification_id}/dismiss")
def dismiss_notification(platform: Platform, caller_id: CallerId, notification_id: str) -> list[str]:
    """Dismiss the viewed inbox group while leaving message receipts to the chat."""
    _, dismissed_ids = platform.read_notification(
        caller_id=caller_id, notification_id=notification_id, acknowledge_message=False,
    )
    return list(dismissed_ids)


@router.get("/daily-puzzles/today")
def todays_puzzle(platform: Platform, caller_id: OptionalCallerId, game_id: str | None = None,
                  on_date: dt.date | None = None):
    day = daily_seed.day_of(platform.now()).isoformat()
    if on_date is not None:
        if not game_id or not 1 <= (dt.date.fromisoformat(day) - on_date).days <= puzzle_library.SIZE:
            raise HTTPException(400, "Invalid archive date")
        day = on_date.isoformat()
    if game_id:
        candidates = [game_id]
    elif caller_id:
        history = platform.puzzle_history(caller_id)
        games = platform.current_public_games()
        candidates = list(itertools.islice(
            daily_puzzle.weighted_order({k: n for k, n in history.items() if k in games},
                                        caller_id, day), 3))
    else:
        return None
    for candidate in candidates:
        replay = None
        try:
            game = platform.get_game(candidate)
            if game.deleted:
                continue
            if on_date is None:
                promoted, replay = puzzle_library.promotion(platform, game.id, day)
                if promoted:
                    return promoted
            puzzle = daily_puzzle.puzzle_for(game, day)
        except NotFoundError:
            continue
        except daily_puzzle.Busy:
            if replay:
                return replay
            raise HTTPException(503, headers={"Retry-After": "1"})
        if puzzle:
            return {k: puzzle[k] for k in ("game_id", "game_name", "date", "limit", "path", "reset_at")}
        if replay:
            return replay
    return None


def _pinned_puzzle(platform: GamePlatform, game_id: str, version: int, day: str, source: int):
    try:
        date = dt.date.fromisoformat(day)
    except ValueError:
        raise HTTPException(404)
    if (date.isoformat() != day or date > daily_seed.day_of(platform.now())
            or not 0 <= source < daily_puzzle.RETRY + daily_puzzle.ATTEMPTS or version < 1):
        raise HTTPException(404)
    game = platform.get_game_version(game_id, version)
    try:
        puzzle = (puzzle_library.position(platform, game, day, source) if not daily_puzzle.is_generated(source)
                  else daily_puzzle.puzzle_for(game, day, source))
    except daily_puzzle.Busy:
        raise HTTPException(503, headers={"Retry-After": "1"})
    if not puzzle:
        raise HTTPException(404, "puzzle unavailable")
    return game, puzzle


@router.get("/daily-puzzles/archive")
def puzzle_archive(platform: Platform, game_id: str, batch: int | None = Query(default=None, ge=1)):
    return puzzle_library.archive(platform, game_id, batch)


@router.get("/daily-puzzles/{game_id}/{version}/{day}/{source}")
def puzzle_position(platform: Platform, game_id: str, version: int, day: str, source: int):
    _, puzzle = _pinned_puzzle(platform, game_id, version, day, source)
    return {k: v for k, v in puzzle.items() if k != "_line"}


class PuzzleMoves(BaseModel):
    moves: list[JsonValue] = Field(max_length=4)


@router.post("/daily-puzzles/{game_id}/{version}/{day}/{source}/hint")
def puzzle_hint(platform: Platform, game_id: str, version: int, day: str, source: int, body: PuzzleMoves):
    _, puzzle = _pinned_puzzle(platform, game_id, version, day, source)
    return puzzle_library.hint(puzzle, body.moves)


class PuzzleTranscript(BaseModel):
    moves: list[JsonValue] = Field(min_length=1, max_length=32)


@router.post("/daily-puzzles/{game_id}/{version}/{day}/{source}/solve")
def puzzle_solve(platform: Platform, game_id: str, version: int, day: str, source: int, body: PuzzleTranscript):
    game, puzzle = _pinned_puzzle(platform, game_id, version, day, source)
    try:
        return puzzle_library.solved(game, puzzle, body.moves)
    except daily_puzzle.Busy:
        raise HTTPException(503, headers={"Retry-After": "1"})


@router.post("/daily-puzzles/{game_id}/{version}/{day}/{source}/play", status_code=204)
def puzzle_play(platform: Platform, game_id: str, version: int, day: str, source: int, body: PuzzleMoves):
    if len(body.moves) != 1:
        raise HTTPException(400, "Send the first move")
    game, puzzle = _pinned_puzzle(platform, game_id, version, day, source)
    puzzle_library.played(platform, game, puzzle, source, body.moves[0])


@router.get("/daily-seed/today")
def daily_seed_today(
    platform: Platform, caller_id: CallerId
) -> DailySeedTodayOut | None:
    """An empty catalog has no featured card. Starting still requires a game."""
    for retry in (False, True):
        try:
            return DailySeedTodayOut(**platform.daily_seed_today(caller_id=caller_id))
        except NoDailyChallenge:
            return None
        except (DeadlineExceeded, ServiceUnavailable) as error:
            # Retry after the platform releases its lock, without changing the RPC limit.
            if retry:
                raise HTTPException(503, "Daily Challenge temporarily unavailable",
                                    headers={"Retry-After": "1"}) from error


@router.post("/daily-seed/start")
def daily_seed_start(
    platform: Platform, caller_id: CallerId, expected_date: str | None = None
) -> DailySeedStartOut:
    """Reserves (or returns) the caller's ranked Daily Seed attempt."""
    return DailySeedStartOut(
        **platform.daily_seed_start(caller_id=caller_id, expected_date=expected_date)
    )


@router.get("/daily-seed/leaderboard")
def daily_seed_leaderboard(
    platform: Platform, caller_id: CallerId, day: str = "today"
) -> DailySeedLeaderboardOut:
    """The Daily Seed board for today or yesterday."""
    return DailySeedLeaderboardOut(
        **platform.daily_seed_leaderboard(caller_id=caller_id, day=day)
    )


@router.get("/users/me/saved-games")
def list_saved_games(platform: Platform, caller_id: CallerId) -> list[GameOut]:
    """The caller's library of saved games, most recently saved first."""
    return [GameOut.of(g) for g in platform.list_saved_games(caller_id=caller_id)]


@router.get("/users/me/recent-games")
def list_recent_games(platform: Platform, caller_id: CallerId) -> list[GameSummaryOut]:
    """The caller's recently played published games, most recent first."""
    return [
        GameSummaryOut.of(game)
        for game in platform.list_recent_games(caller_id=caller_id, include_code=False)
    ]


@router.post("/users/me/recent-games/{game_id}")
def record_recent_game(
    platform: Platform, caller_id: CallerId, game_id: str
) -> list[GameSummaryOut]:
    """Records a local practice game and returns the updated recent-games row."""
    return [
        GameSummaryOut.of(game)
        for game in platform.record_recent_game(caller_id=caller_id, game_id=game_id)
    ]


@router.put("/users/me/saved-games/{game_id}")
def save_game(platform: Platform, caller_id: CallerId, game_id: str) -> list[GameOut]:
    """Adds a game to the caller's library (idempotent); returns the library."""
    return [
        GameOut.of(g) for g in platform.save_game(caller_id=caller_id, game_id=game_id)
    ]


@router.delete("/users/me/saved-games/{game_id}")
def unsave_game(platform: Platform, caller_id: CallerId, game_id: str) -> list[GameOut]:
    """Removes a game from the caller's library (idempotent); returns the library."""
    return [
        GameOut.of(g)
        for g in platform.unsave_game(caller_id=caller_id, game_id=game_id)
    ]


@router.get("/leaderboard")
def leaderboard(platform: Platform, caller_id: OptionalCallerId, scope: str = "global",
                period: Literal["all", "monthly", "weekly"] = "all",
                metric: Literal["tokens", "wins"] = "wins") -> dict:
    """Player leaderboards: global, or friends (co-participants and the invite graph)."""
    if scope not in ("global", "friends"):
        raise InvalidRequestError("scope must be global or friends")
    return platform.leaderboard(scope=scope, period=period, metric=metric, caller_id=caller_id)


class SharingChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Literal["automatic", "report", "build", "agent"]
    allow: StrictBool


@router.get("/me/consents")
def sharing_consents(caller: Annotated[User, Depends(_get_authenticated_user)], response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "private, no-store"
    return caller.sharing_consents


@router.patch("/me/consents")
def change_sharing_consent(platform: Platform, caller_id: CallerId, body: SharingChoice,
                           response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "private, no-store"
    return platform.set_sharing_consent(caller_id, body.purpose, body.allow)


@router.get("/me/daily-panel")
def daily_panel(platform: Platform, caller_id: CallerId) -> dict:
    """The caller's daily panel: streak, daily challenges and grant state."""
    return platform.daily_panel(caller_id=caller_id)


@router.get("/me/record")
def my_record(platform: Platform, caller_id: CallerId) -> dict:
    """The caller's competitive record: totals, streak and per-game breakdown."""
    return platform.my_record(caller_id=caller_id)


@router.post("/me/achievements/showcase")
def showcase(platform: Platform, caller_id: CallerId, body: ShowcaseRequest) -> dict:
    return platform.showcase(caller_id=caller_id, badges=body.badges)


@router.post("/me/pass/claim")
def claim_pass_tier(platform: Platform, caller_id: CallerId, body: PassClaimRequest) -> dict:
    """Claims one finished pass tier; returns the updated record."""
    return platform.claim_pass_tier(caller_id=caller_id, tier_id=body.tier_id)


@router.get("/store/catalog")
def store_catalog(platform: Platform, caller_id: CallerId) -> dict:
    """The store v1 catalog: avatar items and frames, with ownership."""
    return platform.store_catalog(caller_id=caller_id)


@router.post("/store/purchase")
def store_purchase(platform: Platform, caller_id: CallerId, body: StorePurchaseRequest) -> StoreOut:
    """Buy a store v1 item; the idempotency key prevents a double charge."""
    user = platform.purchase_store_item(
        caller_id=caller_id, item_id=body.item_id, idempotency_key=body.idempotency_key)
    return StoreOut.of(user)


@router.get("/me/avatar")
def get_avatar(platform: Platform, caller_id: CallerId) -> dict:
    """The avatar picker: catalog, ownership and the current choice."""
    return platform.avatar_panel(caller_id=caller_id)


@router.post("/me/avatar")
def choose_avatar(platform: Platform, caller_id: CallerId, body: AvatarChoiceRequest) -> UserOut:
    """Persist an allow-list avatar choice on the caller's record."""
    user = platform.choose_avatar(caller_id=caller_id, picture_url=body.picture_url)
    return UserOut.of(user, own=True)


@router.get("/store/cosmetics")
def list_cosmetics() -> list[CosmeticOut]:
    """Everything sold in the token store."""
    return cosmetics_catalog()


@router.get("/users/me/store")
def get_store(platform: Platform, caller_id: CallerId) -> StoreOut:
    """The token store: the caller's balance, and which cosmetics they own and wear."""
    return StoreOut.of(platform.get_user(caller_id))


@router.get("/users/me/store/collections")
def cosmetic_collection_rewards(platform: Platform, caller_id: CallerId) -> dict:
    return platform.cosmetic_collection_rewards(caller_id=caller_id)


@router.post("/users/me/store/collections/{collection_id}/claim")
def claim_cosmetic_collection(platform: Platform, caller_id: CallerId, collection_id: str) -> dict:
    return platform.claim_cosmetic_collection(caller_id=caller_id, collection_id=collection_id)


@router.post("/users/me/store/look")
def apply_store_look(platform: Platform, caller_id: CallerId, body: StoreLookRequest) -> StoreOut:
    """Validate, optionally buy, and equip a complete look as one operation."""
    return StoreOut.of(platform.apply_cosmetic_look(
        caller_id=caller_id, cosmetic_ids=body.cosmetic_ids, buy_missing=body.buy_missing, replace_equipped=body.replace_equipped))


@router.post("/users/me/cosmetics/{cosmetic_id}")
def buy_cosmetic(platform: Platform, caller_id: CallerId, cosmetic_id: str) -> StoreOut:
    """Buys a cosmetic with tokens."""
    return StoreOut.of(platform.purchase_cosmetic(caller_id=caller_id, cosmetic_id=cosmetic_id))


@router.put("/users/me/equipped/{cosmetic_id}")
def equip_cosmetic(platform: Platform, caller_id: CallerId, cosmetic_id: str) -> StoreOut:
    """Wears an owned cosmetic, replacing any other cosmetic of its kind."""
    return StoreOut.of(platform.equip_cosmetic(caller_id=caller_id, cosmetic_id=cosmetic_id))


@router.delete("/users/me/equipped/{cosmetic_id}")
def unequip_cosmetic(platform: Platform, caller_id: CallerId, cosmetic_id: str) -> StoreOut:
    """Takes off a cosmetic (idempotent)."""
    return StoreOut.of(platform.unequip_cosmetic(caller_id=caller_id, cosmetic_id=cosmetic_id))


@router.get("/users/me/daily")
def get_daily(platform: Platform, caller_id: CallerId) -> dict[str, JsonValue]:
    """Today's missions, the streak and the price of protecting it."""
    return platform.daily_status(caller_id=caller_id)


@router.post("/users/me/daily/freeze")
def buy_streak_freeze(platform: Platform, caller_id: CallerId) -> dict[str, JsonValue]:
    """Buys a streak freeze, which covers one missed day."""
    return platform.buy_streak_freeze(caller_id=caller_id)


@router.post("/users/me/daily/revive")
def revive_streak(platform: Platform, caller_id: CallerId) -> dict[str, JsonValue]:
    """Buys back a streak lost in the last few days."""
    return platform.revive_streak(caller_id=caller_id)


@router.get("/users/me/referrals")
def referrals(platform: Platform, request: Request, caller_id: CallerId) -> ReferralsOut:
    """The caller's invite links and the people who came through them."""
    invites, referred = platform.referrals(caller_id=caller_id)
    base_url = _public_base_url(request)
    return ReferralsOut(
        invites_created=len(invites),
        views=sum(invite.views for invite in invites),
        acceptances=sum(len(invite.acceptances) for invite in invites),
        sign_ups=len(referred),
        referred_users=[UserOut.of(user) for user in referred],
        invites=[InviteOut.of_invite(i, base_url=base_url) for i in invites],
    )


@router.get("/users/me/recruitment")
def own_recruitment(platform: Platform, caller_id: CallerId) -> dict:
    """Permanent inviter ancestry, including deleted intermediate accounts."""
    from game_platform.recruitment_history import record_node, inviter_chain
    with platform._lock:
        node = record_node(platform._store, caller_id)
        return {"user_id": caller_id, "node": node,
                "inviter_chain": inviter_chain(platform._store, caller_id)}


@router.get("/users")
def list_users(
    platform: Platform, caller: OptionalUser, ids: str = ""
) -> list[UserOut]:
    """Public profiles for the comma-separated [ids] query parameter, in request
    order. The portal loads every visible player this way in a single call;
    fetching them one by one was the platform's worst slow-request offender
    under load, as dozens of near-instant calls queued behind each other.
    Unknown ids are skipped rather than failing the whole batch, and duplicate
    ids collapse.
    """
    wanted = list(
        dict.fromkeys(part.strip() for part in ids.split(",") if part.strip())
    )
    if len(wanted) > 200:
        raise InvalidRequestError("at most 200 user ids per request")
    return [
        UserOut.of(user, own=caller is not None and caller.id == user.id)
        for user in platform.get_users(wanted) if platform.can_view_profile(user, caller)
    ]


@router.get("/users/{user_id}")
def get_user(platform: Platform, user_id: str, caller: OptionalUser, response: Response,
             activity: bool = False) -> UserActivityOut | UserOut:
    """Any BuildPlay account can request a public profile with live activity."""
    user = platform.get_user(user_id)
    if not platform.can_view_profile(user, caller):
        raise NotFoundError("user not found")
    caller_id = caller.id if caller else None
    result = UserOut.of(user, own=caller_id == user.id)
    if not activity:
        return result

    response.headers["Cache-Control"] = "private, no-store"
    online = current_match = blocked_by_you = None
    if caller_id is not None and getattr(platform._store, "scalable", False):
        from game_platform.messenger import player_activity

        online, current_match, blocked_by_you = player_activity(platform, caller_id, user.id)
    return UserActivityOut(**result.model_dump(), showcased_badges=list(user.showcased_badges), online=online, current_match=current_match,
                           blocked_by_you=blocked_by_you)


@router.patch("/users/{user_id}")
def update_user(
    platform: Platform, caller_id: CallerId, user_id: str, body: UserUpdate
) -> UserOut:
    user = platform.update_user(
        caller_id=caller_id,
        user_id=user_id,
        display_name=body.display_name,
        locale=body.locale,
        theme=body.theme,
        picture_url=body.picture_url,
        notifications_enabled=body.notifications_enabled,
        message_previews_enabled=body.message_previews_enabled,
        notification_prompt_seen=body.notification_prompt_seen,
        snooze_notification_reminder=body.snooze_notification_reminder,
    )
    return UserOut.of(user, own=True)


@router.post("/users/{user_id}/merge")
def merge_users(
    platform: Platform, caller_id: CallerId, user_id: str, body: MergeRequest
) -> UserOut:
    """Merges the URL's user into [body.into_user_id]: its games, matches and linked
    logins move over, then it is marked as replaced by the surviving user (never
    deleted, so its old credentials keep working as an alias of the survivor).
    The stronger login method always survives (google > phone > email > guest);
    on ties the requested direction is kept. Authenticate as the URL's user,
    and pass the requested target's password as [body.into_password]: the caller
    must control both accounts."""
    user = platform.merge_users(
        caller_id=caller_id,
        from_user_id=user_id,
        into_user_id=body.into_user_id,
        into_password=body.into_password,
    )
    return UserOut.of(user, own=True)


# Third-party login

auth_router = APIRouter(prefix="/auth")


def _auth_config_of(request: Request) -> AuthConfig:
    config = request.app.state.auth_config
    assert isinstance(config, AuthConfig)
    return config


@auth_router.get("/config")
def auth_config(request: Request) -> AuthConfigOut:
    """Which login methods the website should offer. Public information."""
    config = _auth_config_of(request)
    return AuthConfigOut(
        google_client_id=config.google.client_id,
        google_redirect_origins=list(config.google.redirect_origins),
        phone_login_enabled=config.sms.provider != "log",
        phone_call_enabled=config.sms.provider == "verify" or (config.sms.provider == "twilio" and config.sms.twilio_voice_enabled),
        email_login_enabled=config.email.provider != "log",
        oauth_providers=[
            name
            for name in oauth_providers.PROVIDER_ORDER
            if (provider_config := config.oauth.get(name)) is not None
            and provider_config.client_id
            and (name != "apple" or oauth_providers.apple_configured(provider_config))
        ],
    )


@auth_router.get("/me")
def auth_me(platform: Platform, caller_id: CallerId) -> AuthResponse:
    """The caller's own profile, including linked logins."""
    response = AuthResponse.of(platform.get_user(caller_id))
    store = platform._store
    if getattr(store, "scalable", False):
        for login in response.linked_accounts:
            if login.kind == "google":
                contact = store.raw_get(store.ref("messenger_discovery", "subject/" + login.identifier))
                if contact:
                    login.google_email = contact.get("email")
    return response


@auth_router.post("/daily-login")
def daily_login(platform: Platform, caller_id: CallerId) -> UserOut:
    """Claim today's verified-session reward once, within the lifetime cap."""
    return UserOut.of(platform.claim_daily_login(caller_id=caller_id), own=True)


def _login_success(user: User, merged_from: str | None) -> AuthResponse:
    # A login may start anonymously or change accounts. Carry the receipt
    # through browser handoffs with the session it belongs to.
    response = AuthResponse.of(user, merged_from_user_id=merged_from)
    credits = getattr(portal_analytics.request_state.get(), "token_credits", {})
    response.tokens_credited = credits.pop(user.id, (0, 0))[0]
    return response


def _login_response(user: User | LinkDecision, merged_from: str | None) -> AuthResponse | LinkDecision:
    if isinstance(user, LinkDecision):
        return user
    return _login_success(user, merged_from)


class UnlinkLogin(BaseModel):
    kind: str
    identifier: str = Field(min_length=1)


@auth_router.post("/unlink")
def unlink_login(platform: Platform, caller_id: CallerId, body: UnlinkLogin) -> AuthResponse:
    return AuthResponse.of(platform.unlink_login(caller_id=caller_id, kind=body.kind, identifier=body.identifier))


class BrowserAccount(BaseModel):
    user_id: str
    password: str


@auth_router.post("/link/browser")
def link_browser(platform: Platform, caller_id: CallerId, body: BrowserAccount) -> AuthResponse | LinkDecision:
    return _login_response(*platform.link_browser_account(
        caller_id=caller_id, user_id=body.user_id, password=body.password
    ))


class LinkAction(BaseModel):
    ticket: str
    action: Literal["keep", "switch", "merge"]


@auth_router.post("/link/resolve")
def resolve_link(platform: Platform, caller_id: CallerId, body: LinkAction) -> AuthResponse | None:
    result = platform.resolve_link(caller_id=caller_id, ticket=body.ticket, action=body.action)
    if result is None:
        return None
    user, merged_from = result
    return _login_success(user, merged_from)


def _login_or_link(
    platform: Platform,
    *,
    kind: LinkedAccountKind,
    apple_grant: str = "",
    provider_fields: dict[str, JsonValue] | None = None,
    identifier: str,
    display_name: str,
    email: str = "",
    picture_url: str = "",
    as_user_id: str | None,
    invite_user_code: str | None = None,
    invite_match_id: str | None = None,
    invite_token: str | None = None,
    campaign_code: str | None = None,
    visitor_id: str | None = None,
) -> AuthResponse | LinkDecision:
    user, merged_from = platform.login_with_linked_account(
        kind=kind,
        apple_grant=apple_grant,
        provider_fields=provider_fields,
        identifier=identifier,
        display_name=display_name,
        email=email,
        picture_url=picture_url,
        as_user_id=as_user_id,
        invite_user_code=invite_user_code,
        invite_match_id=invite_match_id,
        invite_token=invite_token,
        campaign_code=campaign_code,
        visitor_id=visitor_id,
    )
    return _login_response(user, merged_from)


@auth_router.post("/google")
def auth_google(
    platform: Platform,
    request: Request,
    caller_id: LoginCaller,
    body: GoogleLogin,
    x_campaign_code: Annotated[str | None, Header()] = None,
    x_visitor_id: Annotated[str | None, Header()] = None,
) -> AuthResponse | LinkDecision:
    """Logs in with a Google ID token from the website's Sign in with Google button.
    Pass the caller's headers to link Google to the current account instead."""
    client_id = _auth_config_of(request).google.client_id
    if not client_id:
        raise HTTPException(
            HTTPStatus.NOT_IMPLEMENTED, "Google login is not configured"
        )
    try:
        profile = verify_google_id_token(body.id_token, client_id)
    except ProviderError as error:
        raise HTTPException(HTTPStatus.BAD_GATEWAY, str(error)) from error
    return _google_login(platform, profile, caller_id, body, x_campaign_code, x_visitor_id)


def _google_login(
    platform: Platform, profile: oauth_providers.ProviderProfile, caller_id: str | None,
    attribution: GoogleLoginAttribution, campaign_code: str | None, visitor_id: str | None,
) -> AuthResponse | LinkDecision:
    return _login_or_link(
        platform,
        kind="google",
        identifier=profile.identifier,
        provider_fields=profile.fields,
        display_name=profile.display_name,
        email=profile.email,
        picture_url=profile.picture_url,
        as_user_id=caller_id,
        invite_user_code=attribution.invite_user_code,
        invite_match_id=attribution.invite_match_id,
        invite_token=attribution.invite_token,
        campaign_code=campaign_code,
        visitor_id=visitor_id,
    )


def _google_redirect_return(ticket: str | None = None) -> HTMLResponse:
    nonce = secrets.token_urlsafe(24)
    # The Google credential stays server-side. Only the single-use ticket goes
    # back to the originating tab, and neither proof is put in a URL.
    return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>BuildPlay sign-in</title><p>Returning to BuildPlay…</p><a href="/portal">Continue to BuildPlay</a>
<script nonce="{nonce}">
let destination = '/portal';
try {{
  const intent = JSON.parse(sessionStorage.getItem('buildplay.google-redirect-intent'));
  const returnUrl = new URL(intent.url, location.origin);
  if (returnUrl.origin === location.origin && !returnUrl.pathname.startsWith('/auth/')) {{
    destination = returnUrl.href;
    sessionStorage.setItem('buildplay.google-redirect-result', JSON.stringify({{ticket: {json.dumps(ticket)}}}));
  }}
}} catch (error) {{}}
location.replace(destination);
</script></html>""", headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; base-uri 'none'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer",
    })


@auth_router.post("/google/redirect", include_in_schema=False)
async def google_redirect(request: Request) -> HTMLResponse:
    def rejected(reason: str) -> HTMLResponse:
        observability.log_event("google_redirect_rejected", reason=reason)
        return _google_redirect_return()

    config = _auth_config_of(request).google
    if not config.client_id or str(request.base_url).rstrip("/") not in config.redirect_origins:
        return rejected("origin_not_configured")
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/x-www-form-urlencoded":
        return rejected("unsupported_content_type")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16_384:
            return rejected("form_too_large")
        body.extend(chunk)
    try:
        form = parse_qs(body.decode("utf-8"), encoding="utf-8", errors="strict", max_num_fields=16)
    except (ValueError, UnicodeError):
        return rejected("invalid_form")
    csrf = request.cookies.get("g_csrf_token", "")
    csrf_values = form.get("g_csrf_token", [])
    credentials = form.get("credential", [])
    if len(credentials) != 1 or len(csrf_values) != 1:
        return rejected("missing_or_repeated_form_fields")
    if not csrf:
        return rejected("missing_csrf_cookie")
    if not secrets.compare_digest(csrf.encode(), csrf_values[0].encode()):
        return rejected("csrf_mismatch")
    try:
        profile, nonce = await run_in_threadpool(verify_google_redirect_token, credentials[0], config.client_id)
        ticket = request.app.state.oauth_state_store.issue(
            "google-redirect", "", None, profile=profile, nonce=nonce,
        )
    except ProviderError:
        return rejected("credential_verification_failed")
    return _google_redirect_return(ticket)


@auth_router.post("/google/redirect/exchange")
def google_redirect_exchange(
    platform: Platform, request: Request, response: Response, caller_id: LoginCaller, body: GoogleRedirectLogin,
    x_campaign_code: Annotated[str | None, Header()] = None,
    x_visitor_id: Annotated[str | None, Header()] = None,
) -> AuthResponse | LinkDecision:
    try:
        pending = request.app.state.oauth_state_store.consume(body.ticket, "google-redirect", nonce=body.nonce)
    except ProviderError as error:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(error)) from error
    assert pending.profile is not None
    response.headers["Cache-Control"] = "no-store"
    return _google_login(platform, pending.profile, caller_id, body, x_campaign_code, x_visitor_id)


def _client_address(request: Request) -> str | None:
    """The requester's IP address, for per-client rate limits. uvicorn already
    replaced it with the X-Forwarded-For client when a local reverse proxy sent the
    request (and ignores that header from anyone else, so clients can't forge it)."""
    return request.client.host if request.client else None


@auth_router.get("/phone/region")
def phone_login_region() -> dict[str, str | None]:
    """Keep older Portal bundles working with their manual country picker."""
    return {"country": None}


def _start_login_code(
    platform: GamePlatform, request: Request, kind: LinkedAccountKind, identifier: str
) -> tuple[str, str, str]:
    try:
        return platform.start_verification(kind=kind, identifier=identifier, client=_client_address(request))
    except VerificationCapacityError:
        try:
            send_alert = getattr(request.app.state.email_sender, "send_message", None)
            if send_alert is None:
                raise SenderError("Configured email sender cannot send alerts")
            send_alert(
                "yoav.zibin@gmail.com",
                "BuildPlay hourly login-code limit reached",
                f"A {kind} login-code request was blocked because BuildPlay reached its "
                f"site-wide limit of {VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL} codes per hour. "
                "The user will need to request a new code when capacity is available.",
            )
        except SenderError:
            logging.getLogger(__name__).exception("Could not email the login-code limit alert")
        raise


@auth_router.post("/phone/start")
def phone_start(
    platform: Platform, request: Request, body: PhoneStart
) -> VerificationStarted:
    config = _auth_config_of(request).sms
    if config.provider == "log":
        raise HTTPException(
            HTTPStatus.NOT_IMPLEMENTED, "phone login is not configured"
        )
    if body.delivery_method == "call" and config.provider == "twilio" and not config.twilio_voice_enabled:
        raise HTTPException(
            HTTPStatus.NOT_IMPLEMENTED, "phone login is not configured"
        )

    verification_id, local_code, number = _start_login_code(
        platform, request, "phone", body.phone_number
    )
    try:
        if config.provider == "verify":
            client = request.app.state.verify_client
            if client is None:
                raise SenderError("Twilio Verify is not configured")
            client.start_verification(number, body.delivery_method)
        else:
            sender = (
                request.app.state.voice_sender
                if body.delivery_method == "call"
                else request.app.state.sms_sender
            )
            sender.send_login_code(number, local_code)
    except PhoneRecipientRejected as error:
        raise HTTPException(
            HTTPStatus.BAD_REQUEST, "phone_number must be in E.164 format, e.g. +15551234567"
        ) from error
    except SenderError as error:
        raise HTTPException(
            HTTPStatus.BAD_GATEWAY, str(error)
        ) from error

    return VerificationStarted(
        verification_id=verification_id,
        expires_in_seconds=VERIFICATION_TTL_SECONDS,
    )


@auth_router.post("/phone/verify")
def phone_verify(
    platform: Platform, request: Request,
    caller_id: LoginCaller, body: VerifyCode,
    x_campaign_code: Annotated[str | None, Header()] = None,
    x_visitor_id: Annotated[str | None, Header()] = None,
) -> AuthResponse | LinkDecision:
    if _auth_config_of(request).sms.provider == "verify":
        number = platform.pending_external_phone(body.verification_id)
        client = request.app.state.verify_client
        if client is None:
            raise HTTPException(
                HTTPStatus.BAD_GATEWAY, "Twilio Verify is not configured"
            )
        try:
            approved = client.check_verification(number, body.code.strip())
        except SenderError as error:
            raise HTTPException(
                HTTPStatus.BAD_GATEWAY, str(error)
            ) from error

        user, merged_from = platform.finish_external_phone(
            body.verification_id,
            approved=approved,
            display_name=body.display_name,
            as_user_id=caller_id,
            invite_user_code=body.invite_user_code,
            invite_match_id=body.invite_match_id,
            invite_token=body.invite_token,
            campaign_code=x_campaign_code,
            visitor_id=x_visitor_id,
        )
    else:
        user, merged_from = platform.verify_code(
            verification_id=body.verification_id,
            code=body.code,
            display_name=body.display_name,
            as_user_id=caller_id,
            invite_user_code=body.invite_user_code,
            invite_match_id=body.invite_match_id,
            invite_token=body.invite_token,
            campaign_code=x_campaign_code,
            visitor_id=x_visitor_id,
        )
    return _login_response(user, merged_from)


club_auth_router = APIRouter(prefix="/api/clubs/auth")


@club_auth_router.post("/guest", status_code=201)
def club_guest(platform: Platform, body: UserCreate) -> UserWithPasswordOut:
    user = platform.create_user(display_name=body.display_name, account_type="club", locale=body.locale)
    return UserWithPasswordOut.of_user(user)


@club_auth_router.post("/email/start")
def club_email_start(platform: Platform, request: Request, body: EmailStart) -> VerificationStarted:
    from game_platform import review_accounts
    if _auth_config_of(request).email.provider == "log" or body.email.lower().endswith(review_accounts.DOMAIN):
        raise HTTPException(400, "Club email sign-in is unavailable for this address.")
    identity, code, address = _start_login_code(platform, request, "club_email", body.email)
    sender = request.app.state.email_sender
    try:
        if hasattr(sender, "enqueue"):
            sender.enqueue(address, "BuildPlay Clubs sign-in code",
                           f"Use this code only in BuildPlay Clubs. It expires in 10 minutes.\n\n{code}\n\n"
                           "Keep it private. If you didn’t request it, ignore this email.", "Login code", ttl=600)
        else:
            sender.send_login_code(address, code)
    except EmailRecipientRejected as error:
        raise HTTPException(400, str(error)) from error
    except SenderError as error:
        raise HTTPException(502, str(error)) from error
    return VerificationStarted(verification_id=identity, expires_in_seconds=VERIFICATION_TTL_SECONDS)


@club_auth_router.post("/email/verify")
def club_email_verify(platform: Platform, body: VerifyCode, caller_id: LoginCaller) -> AuthResponse:
    user, _ = platform.verify_code(verification_id=body.verification_id, code=body.code,
                                   club=True, display_name=body.display_name, as_user_id=caller_id)
    assert isinstance(user, User) and user.account_type == "club"
    return AuthResponse.of(user)


@auth_router.post("/email/start")
def email_start(
    platform: Platform, request: Request, body: EmailStart, caller_id: LoginCaller
) -> VerificationStarted | AuthResponse:
    """Start email verification, or redeem a dedicated store review alias."""
    from game_platform import review_accounts

    if body.email.lower().endswith(review_accounts.DOMAIN):
        store = review_accounts.identify(body.email)
        if not store or caller_id:
            raise InvalidRequestError("Use a valid review address while signed out")
        return AuthResponse.of(platform.review_player(store))
    if _auth_config_of(request).email.provider == "log":
        raise HTTPException(
            HTTPStatus.NOT_IMPLEMENTED, "email login is not configured"
        )
    verification_id, code, normalized = _start_login_code(
        platform, request, "email", body.email
    )
    try:
        request.app.state.email_sender.send_login_code(normalized, code)
    except EmailRecipientRejected as error:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(error)) from error
    except SenderError as error:
        raise HTTPException(HTTPStatus.BAD_GATEWAY, str(error)) from error
    return VerificationStarted(
        verification_id=verification_id,
        expires_in_seconds=VERIFICATION_TTL_SECONDS,
    )


@auth_router.post("/email/verify")
def email_verify(
    platform: Platform,
    caller_id: LoginCaller,
    body: VerifyCode,
    x_campaign_code: Annotated[str | None, Header()] = None,
    x_visitor_id: Annotated[str | None, Header()] = None,
) -> AuthResponse | LinkDecision:
    """Logs in with an emailed code. Pass the caller's headers to link the address to
    the current account instead."""
    user, merged_from = platform.verify_code(
        verification_id=body.verification_id,
        code=body.code,
        display_name=body.display_name,
        as_user_id=caller_id,
        invite_user_code=body.invite_user_code,
        invite_match_id=body.invite_match_id,
        invite_token=body.invite_token,
        campaign_code=x_campaign_code,
        visitor_id=x_visitor_id,
    )
    return _login_response(user, merged_from)


# Generic OAuth providers (oauth_providers.py) and email magic links


def _public_base(request: Request) -> str:
    return request.app.state.public_base_url or str(request.base_url).rstrip("/")


def _auth_handoff_response(auth: AuthResponse, request: Request) -> HTMLResponse:
    """Hands a fresh session to the portal page, following app_auth.py's
    browser handoff idea: the callback page posts the session to its opener
    and also leaves it in shared device storage for the portal to pick up,
    then goes
    to the portal. The credentials travel in the page body, never in a URL."""
    nonce = secrets.token_urlsafe(24)
    payload = json.dumps(auth.model_dump(mode="json")).replace("<", "\\u003c")
    origin = json.dumps(_public_base(request)).replace("<", "\\u003c")
    page = (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        "<title>Signing you in</title></head><body>"
        "<p>Signing you in...</p>"
        f'<script nonce="{nonce}" src="/static/shared/device-storage.js?v=1"></script><script nonce="{nonce}">'
        f"const auth = {payload};"
        f"try {{ if (window.opener) window.opener.postMessage({{type: 'buildplay-auth', auth}}, {origin}); }} catch (e) {{}}"
        "const go = () => location.replace('/portal');"
        "try { BuildPlayStorage.setItem('game-platform.auth-response', JSON.stringify(auth)).then(go, go); } catch (e) { go(); }"
        "</script></body></html>"
    )
    return HTMLResponse(page, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; base-uri 'none'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    })


def _auth_result(auth: AuthResponse, request: Request) -> Response:
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse(auth.model_dump(mode="json"), headers={"Cache-Control": "no-store"})
    return _auth_handoff_response(auth, request)


@auth_router.get("/review/muse", include_in_schema=False)
def muse_review_page() -> HTMLResponse:
    """Redeem the private alias from a fragment, which stays out of the GET request."""
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BuildPlay test sign-in</title>
<p id="status" role="status">Signing in to BuildPlay…</p>
<noscript>Enable JavaScript to use this sign-in link.</noscript>
<script nonce="{nonce}">
(async () => {{
  const key = new URLSearchParams(location.hash.slice(1)).get('key');
  history.replaceState(null, '', location.pathname);
  try {{
    if (!key) throw new Error();
    const response = await fetch(location.pathname, {{
      method: 'POST',
      credentials: 'omit',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{email: key}}),
    }});
    if (!response.ok) throw new Error();
    const auth = await response.json();
    sessionStorage.setItem('buildplay.muse-review-result', JSON.stringify(auth));
    location.replace('/portal');
  }} catch {{
    document.getElementById('status').textContent =
      'Could not sign in. Open your original BuildPlay test link to try again.';
  }}
}})();
</script>
</html>""", headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'"
        ),
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    })


@auth_router.post("/review/muse", include_in_schema=False)
def muse_review_sign_in(platform: Platform, body: EmailStart) -> JSONResponse:
    from game_platform import review_accounts

    key = review_accounts.identify(body.email)
    if key not in review_accounts.MUSE_KEYS:
        raise HTTPException(HTTPStatus.UNAUTHORIZED, "Invalid test sign-in link")
    auth = AuthResponse.of(platform.review_player(key))
    return JSONResponse(auth.model_dump(mode="json"), headers={"Cache-Control": "no-store"})


def _oauth_config(request: Request, provider: str):
    provider_def = oauth_providers.PROVIDERS.get(provider)
    if provider_def is None:
        raise HTTPException(HTTPStatus.NOT_FOUND, "unknown login provider")
    config = _auth_config_of(request).oauth.get(provider)
    if (config is None or not config.client_id
            or (provider == "apple" and not oauth_providers.apple_configured(config))):
        raise HTTPException(HTTPStatus.NOT_IMPLEMENTED, f"{provider} login is not configured")
    return provider_def, config


def _oauth_start_url(request: Request, provider: str, link_user_id: str | None = None, native: bool = False, app_challenge: str = "") -> str:
    provider_def, config = _oauth_config(request, provider)
    redirect_uri = config.redirect_uri or f"{_public_base(request)}/auth/oauth/{provider}/callback"
    verifier = challenge = None
    if provider_def.pkce_required:
        verifier, challenge = oauth_providers.generate_pkce()
    # Both production portal hosts serve the app, with independent browser
    # credentials. Providers may use a callback registered on only one host.
    production_origins = {"https://buildplay.fun", "https://www.buildplay.fun"}
    origin = request.headers.get("origin", "")
    callback = urlsplit(redirect_uri)
    portal_origin = origin if (link_user_id and not native and origin in production_origins
                               and f"{callback.scheme}://{callback.netloc}" in production_origins) else ""
    state = request.app.state.oauth_state_store.issue(
        provider, redirect_uri, verifier, link_user_id=link_user_id, native=native, portal_origin=portal_origin, app_challenge=app_challenge
    )
    return oauth_providers.build_authorize_url(
        provider_def,
        client_id=config.client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=challenge,
    )


@auth_router.get("/oauth/{provider}/start")
def oauth_start(request: Request, provider: str) -> RedirectResponse:
    return RedirectResponse(_oauth_start_url(request, provider), status_code=302, headers={"Cache-Control": "no-store"})


@auth_router.post("/oauth/{provider}/link")
def oauth_link_start(request: Request, provider: str, caller_id: CallerId, native: bool = False) -> JSONResponse:
    url = _oauth_start_url(request, provider, caller_id, native)
    return JSONResponse({"url": url}, headers={"Cache-Control": "no-store"})


class OAuthLinkProof(BaseModel):
    ticket: str


@auth_router.post("/oauth/{provider}/link/complete")
def oauth_link_complete(platform: Platform, request: Request, provider: str, caller_id: CallerId, body: OAuthLinkProof) -> JSONResponse:
    try:
        pending = request.app.state.oauth_state_store.consume(body.ticket, provider, link_user_id=caller_id)
    except ProviderError as error:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(error)) from error
    profile = pending.profile
    assert profile is not None
    auth = _oauth_profile_login(platform, provider, profile, caller_id)
    return JSONResponse(TypeAdapter(AuthResponse | LinkDecision).dump_python(auth, mode="json"),
                        headers={"Cache-Control": "no-store"})


class NativeProviderStart(BaseModel):
    challenge: str


class NativeProviderExchange(BaseModel):
    ticket: str
    verifier: str


@auth_router.post("/oauth/{provider}/native", include_in_schema=False)
def native_provider_start(request: Request, provider: str, body: NativeProviderStart) -> JSONResponse:
    if not re.fullmatch("[0-9a-f]{64}", body.challenge):
        raise HTTPException(400, "Invalid sign-in challenge")
    url = _oauth_start_url(request, provider, native=True, app_challenge=body.challenge)
    return JSONResponse({"url": url}, headers={"Cache-Control": "no-store"})


@auth_router.post("/oauth/{provider}/native/exchange", include_in_schema=False)
def native_provider_exchange(request: Request, platform: Platform, provider: str,
                             body: NativeProviderExchange) -> JSONResponse:
    _oauth_config(request, provider)
    if not re.fullmatch("[0-9a-f]{64}", body.verifier):
        raise HTTPException(400, "Invalid sign-in verifier")
    try:
        pending = request.app.state.oauth_state_store.consume(
            body.ticket, "app-login:" + provider,
            nonce=hashlib.sha256(body.verifier.encode()).hexdigest(),
        )
    except ProviderError as error:
        raise HTTPException(400, str(error)) from error
    assert pending.profile is not None
    auth = _oauth_profile_login(platform, provider, pending.profile, None)
    return JSONResponse(auth.model_dump(mode="json"), headers={"Cache-Control": "no-store"})


@auth_router.post("/oauth/apple/callback", include_in_schema=False)
async def apple_form_callback(request: Request, platform: Platform) -> Response:
    # Apple sends the optional first-consent name separately from the signed token.
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Expected a sign-in form")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 32768:
            raise HTTPException(413, "Sign-in response too large")
        data.extend(chunk)
    try:
        fields = parse_qs(data.decode(), max_num_fields=16)
    except ValueError:
        raise HTTPException(400, "Invalid sign-in form") from None
    if any(len(fields.get(key, [])) != 1 for key in ("code", "state")):
        raise HTTPException(400, "Sign-in cancelled or incomplete")
    users = fields.get("user", [])
    return await run_in_threadpool(
        _complete_oauth, platform, request, "apple", fields["code"][0], fields["state"][0],
        apple_user=users[0] if len(users) == 1 else "",
    )


@auth_router.get("/oauth/{provider}/callback")
def oauth_callback(
    platform: Platform,
    request: Request,
    provider: str,
    code: str = "",
    state: str = "",
) -> Response:
    return _complete_oauth(platform, request, provider, code, state)


def _complete_oauth(platform: Platform, request: Request, provider: str, code: str, state: str,
                    *, apple_user: str = "") -> Response:
    provider_def, config = _oauth_config(request, provider)
    if not code or not state:
        raise HTTPException(HTTPStatus.BAD_REQUEST, "missing code or state")
    try:
        pending = request.app.state.oauth_state_store.consume(state, provider)
    except ProviderError as error:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(error)) from error
    apple_factory = None
    if provider == "apple":
        apple_factory = lambda: oauth_providers.apple_client_secret(  # noqa: E731
            client_id=config.client_id,
            team_id=config.team_id,
            key_id=config.key_id,
            private_key_pem=config.private_key,
        )
    try:
        profile = oauth_providers.exchange_code(
            provider_def,
            client_id=config.client_id,
            client_secret=config.client_secret,
            code=code,
            redirect_uri=pending.redirect_uri,
            code_verifier=pending.code_verifier,
            apple_secret_factory=apple_factory,
            apple_grant_key=config.grant_encryption_key if provider == "apple" else "",
        )
    except ProviderError as error:
        raise HTTPException(HTTPStatus.BAD_GATEWAY, str(error)) from error
    if provider == "apple" and apple_user:
        profile = oauth_providers.with_apple_name(profile, apple_user)
    if pending.native and pending.app_challenge and pending.link_user_id is None:
        ticket = request.app.state.oauth_state_store.issue(
            "app-login:" + provider, "", None, profile=profile, nonce=pending.app_challenge,
        )
        query = urlencode({"state": state, "provider": provider, "ticket": ticket})
        return RedirectResponse("buildplay://oauth-login?" + query, status_code=303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    if pending.link_user_id is not None:
        ticket = request.app.state.oauth_state_store.verified_link(pending, profile)
        result = {"state": state, "provider": provider, "ticket": ticket}
        headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
        if pending.native:
            return RedirectResponse("buildplay://oauth-link?" + urlencode(result), status_code=302, headers=headers)
        # Completion still requires the account that started linking. Carry only
        # its short-lived, single-use proof back to the portal (outside the query).
        fragment = urlencode({"link-oauth": provider, "ticket": ticket})
        return RedirectResponse(f"{pending.portal_origin}/portal#{fragment}", status_code=303, headers=headers)
    return _auth_result(_oauth_profile_login(platform, provider, profile, None), request)


def _oauth_profile_login(platform: Platform, provider: str, profile: oauth_providers.ProviderProfile, caller_id: str | None) -> AuthResponse | LinkDecision:
    name = profile.display_name
    if not name and provider not in ("apple", "github", "discord"):
        name = profile.identifier
    return _login_or_link(
        platform,
        kind=provider,  # type: ignore[arg-type]
        identifier=profile.identifier,
        apple_grant=profile.apple_grant,
        provider_fields=profile.fields,
        display_name=name,
        email=profile.email,
        picture_url=profile.picture_url,
        as_user_id=caller_id,
    )


@auth_router.post("/email/magic/start")
def magic_link_start(
    request: Request, body: MagicLinkStart, caller_id: LoginCaller
) -> MagicLinkStarted:
    """Emails a signed, single-use sign-in link (15 minute TTL) to [body.email]."""
    from game_platform.review_accounts import DOMAIN
    if body.email.lower().endswith(DOMAIN):
        raise InvalidRequestError("Use the email sign-in button for review accounts")
    if _auth_config_of(request).email.provider == "log":
        raise HTTPException(
            HTTPStatus.NOT_IMPLEMENTED, "email login is not configured"
        )
    normalized = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise HTTPException(HTTPStatus.BAD_REQUEST, "email doesn't look like an email address")
    store: MagicLinkStore = request.app.state.magic_link_store
    try:
        token = store.issue(normalized, client=_client_address(request), link_user_id=caller_id)
    except MagicLinkRateLimitError as error:
        raise HTTPException(HTTPStatus.TOO_MANY_REQUESTS, str(error)) from error
    if caller_id is None:
        link = f"{_public_base(request)}/auth/email/magic/consume?token={token}"
        instruction = "Use this link to sign in to BuildPlay."
    else:
        link = f"{_public_base(request)}/portal#link-email={token}"
        instruction = "Open this link in the BuildPlay account where you requested it to add this email as a login."
    sender = request.app.state.email_sender
    try:
        if hasattr(sender, "send_message"):
            sender.send_message(
                normalized,
                "Your BuildPlay sign-in link",
                f"{instruction} It works once and "
                f"expires in 15 minutes.\n\n{link}\n\n"
                "If you didn't ask for this, just ignore this email.",
            )
        else:
            sender.send_login_code(normalized, link)
    except EmailRecipientRejected as error:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(error)) from error
    except SenderError as error:
        raise HTTPException(HTTPStatus.BAD_GATEWAY, str(error)) from error
    return MagicLinkStarted(expires_in_seconds=MAGIC_LINK_TTL_SECONDS)


def _consume_magic_link(
    platform: Platform,
    request: Request,
    *,
    token: str,
    require_bound: bool = False,
    display_name: str | None = None,
    as_user_id: str | None = None,
    invite_user_code: str | None = None,
    invite_match_id: str | None = None,
    invite_token: str | None = None,
) -> AuthResponse | LinkDecision:
    store: MagicLinkStore = request.app.state.magic_link_store
    try:
        email = store.consume(token, caller_id=as_user_id, require_bound=require_bound)
    except MagicLinkError as error:
        raise HTTPException(HTTPStatus.BAD_REQUEST, str(error)) from error
    return _login_or_link(
        platform,
        kind="email",
        identifier=email,
        display_name=display_name or email.split("@")[0],
        email=email,
        as_user_id=as_user_id,
        invite_user_code=invite_user_code,
        invite_match_id=invite_match_id,
        invite_token=invite_token,
    )


@auth_router.get("/email/magic/consume")
def magic_link_consume_get(
    platform: Platform, request: Request, token: str = ""
) -> Response:
    """The emailed link itself. Returns the session as JSON when the caller
    asks for JSON, otherwise hands it to the portal page like the OAuth
    callback does."""
    if not token:
        raise HTTPException(HTTPStatus.BAD_REQUEST, "missing token")
    auth = _consume_magic_link(platform, request, token=token)
    return _auth_result(auth, request)


@auth_router.post("/email/magic/consume")
def magic_link_consume_post(
    platform: Platform,
    request: Request,
    caller_id: LoginCaller,
    body: MagicLinkConsume,
    link: bool = False,
) -> AuthResponse | LinkDecision:
    return _consume_magic_link(
        platform,
        request,
        token=body.token,
        require_bound=link,
        display_name=body.display_name,
        as_user_id=caller_id,
        invite_user_code=body.invite_user_code,
        invite_match_id=body.invite_match_id,
        invite_token=body.invite_token,
    )



# Games (read-only here: games are created by the agent import, POST /games;
# there is no direct create endpoint).


@router.get("/legacy/games")
def list_legacy_games(
    platform: Platform,
    q: str = "",
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, object]:
    """Read-only HTML archive. Follow next_cursor even after an empty page."""
    if not 1 <= limit <= 100:
        raise InvalidRequestError("limit must be between 1 and 100")
    store = platform._store
    words = q.casefold().split()
    scope = ["legacy-html", words]
    if getattr(store, "scalable", False):
        filters = [("deleted", "==", False), ("published", "==", True)]
        try:
            result = store.page("games", filters=filters, limit=limit,
                                cursor=cursor, scope=scope)
        except ValueError as exc:
            raise InvalidRequestError(str(exc)) from exc
        games, next_cursor = result.items, result.next_cursor
    else:
        from game_platform.paging import decode_cursor, encode_cursor

        try:
            after = decode_cursor(scope, cursor)
        except ValueError as exc:
            raise InvalidRequestError(str(exc)) from exc
        games = sorted((game for game in store.list_games()
                        if game.id > (after or "")), key=lambda game: game.id)
        next_cursor = encode_cursor(scope, games[limit - 1].id) if len(games) > limit else None
        games = games[:limit]
    return {
        "items": [GameSummaryOut.of(game) for game in games
                  if not game.is_declarative
                  and all(word in f"{game.name} {game.description}".casefold() for word in words)],
        "next_cursor": next_cursor,
    }


@router.get("/legacy/games/{game_id}")
def get_legacy_game(
    platform: Platform, game_id: str, caller_id: OptionalCallerId, response: Response
) -> LegacyGameDetailOut:
    """All retained HTML versions and artifacts for migration; no submission secrets."""
    versions = platform.get_legacy_game_versions(game_id, caller_id=caller_id)
    response.headers["Cache-Control"] = "private, no-store"
    return LegacyGameDetailOut(
        **LegacyGameOut.of(versions[-1]).model_dump(),
        versions=[LegacyGameOut.of(game) for game in versions],
    )


_GAME_SUMMARY_LIST = TypeAdapter(list[GameSummaryOut])
_GAME_VERSION_LIST = TypeAdapter(list[GameOut])


def _render_legacy_catalog(games) -> PublicPayload:
    return PublicPayload.build(_GAME_SUMMARY_LIST.dump_json([GameSummaryOut.of(game) for game in paced_rows(games)]))


def preload_legacy_catalog(platform: GamePlatform, catalog) -> None:
    """Serve the first legacy request from the prepared public catalog."""
    seed = getattr(platform._store, "seed_legacy_catalog", None)
    if seed is not None and platform._bundle_games_ttl_seconds > 0:
        seed(_render_legacy_catalog(catalog.games.values()))


@router.get("/games")
def list_games(
    request: Request,
    platform: Platform,
    q: str = "",
) -> list[GameSummaryOut]:
    """Published games, oldest first. `q` searches names, alternative names and descriptions (every word
    must match, ignoring case). The list never includes code: with every game's
    client and server code included, it was over a megabyte, and nobody reads
    code from a list. Load one game in full from /games/{id}/versions/{version}."""
    if len(q) > 128:
        return [GameSummaryOut.of(game) for game in platform.list_games(query=q, include_code=False)]
    query = tuple(q.casefold().split())
    payload = cached_public_payload(platform, ("catalog-list", query),
                                    lambda: _render_legacy_catalog(platform.list_games(query=q, include_code=False)))
    return payload.response(request)


@router.get("/games/suggestions", include_in_schema=False)
def game_suggestions(
    platform: Platform,
    response: Response,
    q: str = "",
) -> list[GameSummaryOut]:
    """Find published games by title or search alias."""
    response.headers["Cache-Control"] = "no-store"
    if not q.strip() or len(q) > 120:
        return []
    return [GameSummaryOut.of(game, include_schemas=False)
            for game in platform.game_catalog().suggest(q)]


@router.get("/games/popular", include_in_schema=False)
def list_popular_games(request: Request, platform: Platform, limit: int = 8) -> list[GameSummaryOut]:
    """Games ranked by distinct players over the last seven days."""
    if not 1 <= limit <= 20:
        raise InvalidRequestError("limit must be between 1 and 20")
    catalog = platform.game_catalog()
    result = platform.page_popular_games(limit=limit, cursor=None, catalog=catalog)

    def render():
        summaries = [GameSummaryOut.of(game) for game in result.items]
        return PublicPayload.build(_GAME_SUMMARY_LIST.dump_json(summaries))

    key = ("catalog-popular", "legacy", catalog.response_revision, tuple(game.id for game in result.items))
    return cached_public_payload(platform, key, render).response(request)


@router.get("/games/{game_id}/leaderboard")
def game_leaderboard(platform: Platform, game_id: str, caller_id: OptionalCallerId) -> dict[str, JsonValue]:
    """Players ranked by their rating in this game, after their placement matches."""
    return platform.game_leaderboard(game_id=game_id, caller_id=caller_id)


@router.get("/games/{game_id}/vote")
def get_game_vote(platform: Platform, game_id: str, caller_id: OptionalCallerId) -> GameVoteOut:
    """Your 👍 / 👎 for a game (null if you haven't voted) and the game's rating once it
    has at least 5 votes ("92% 👍 · 25 ratings")."""
    return GameVoteOut(**platform.game_vote(game_id=game_id, caller_id=caller_id))


@router.put("/games/{game_id}/vote")
def vote_on_game(platform: Platform, caller_id: CallerId, game_id: str, body: GameVoteCreate) -> GameVoteOut:
    """Rates a game 👍 or 👎: one vote per account and game, and voting again replaces
    it. Any logged-in account, guests included. Your first vote needs the id of a match
    of this game that you played and that finished normally (400 otherwise). With a 👎
    you can add "What could be better?" (at most 500 characters), seen only by admins."""
    return GameVoteOut(**platform.vote_on_game(
        game_id=game_id, caller_id=caller_id, vote=body.vote, match_id=body.match_id, comment=body.comment,
    ))


@router.get("/games/versions")
def list_game_versions(
    request: Request, platform: Platform, caller_id: OptionalCallerId, refs: str = ""
) -> list[GameOut]:
    """Full games for the comma-separated [refs] query parameter, each ref of the
    form `game_id@version`, in request order. The portal loads every visible
    match's game this way in a single call; fetching them one by one was a top
    slow-request pattern under load (some 250 slow calls on 2026-10-30).
    Unknown, malformed, or not-visible refs are skipped rather than failing the
    whole batch, and duplicates collapse. Declared before /games/{game_id} so
    "versions" is not taken for a game id.
    """
    wanted: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for part in refs.split(","):
        game_id, at, version_text = part.strip().rpartition("@")
        if not at or not game_id:
            continue
        try:
            ref = (game_id, int(version_text))
        except ValueError:
            continue
        if ref not in seen:
            seen.add(ref)
            wanted.append(ref)
    if len(wanted) > 200:
        raise InvalidRequestError("at most 200 game versions per request")
    games = platform.get_game_versions(wanted, caller_id=caller_id)
    if len(games) != len(wanted) or any(not game.published or game.deleted for game in games):
        return Response(_GAME_VERSION_LIST.dump_json([GameOut.of(game) for game in games]),
                        media_type="application/json", headers={"Cache-Control": "private, no-store"})
    payload = cached_public_payload(
        platform, ("game-version-batch", tuple(wanted)),
        lambda: PublicPayload.build(_GAME_VERSION_LIST.dump_json([GameOut.of(game) for game in games])),
    )
    return payload.response(request)


@router.post("/games/{game_id}/unpublish")
def unpublish_game(platform: Platform, automation: AdminAutomation, game_id: str) -> GameOut:
    return GameOut.of(platform.unpublish_game(game_id=game_id))


@router.get("/games/ratings")
def list_game_ratings(platform: Platform, ids: str = "") -> GameRatingsOut:
    """Ratings for the comma-separated game [ids] (at most 100, e.g. a page of game
    cards): each game with at least 5 votes gets its number of votes and share of 👍
    ("92% 👍 · 25 ratings"); the others are left out. One batched read. Declared
    before /games/{game_id} so "ratings" is not taken for a game id."""
    return GameRatingsOut(**platform.game_ratings(game_ids=ids.split(",")))


@router.get("/games/{game_id}")
def get_game(request: Request, platform: Platform, game_id: str, caller_id: OptionalCallerId) -> GameOut:
    def render():
        game = platform.get_game(game_id, caller_id=caller_id)
        return PublicPayload.build(GameOut.of(game).model_dump_json().encode())
    return cached_public_payload(platform, ("game-detail", game_id), render).response(request)


@router.get("/games/by-code/{game_code}", response_model=GameOut)
def get_game_by_code(request: Request, platform: Platform, game_code: str) -> Response:
    def render():
        game = platform.get_game_by_code(game_code)
        return PublicPayload.build(GameOut.of(game).model_dump_json().encode())
    return cached_public_payload(platform, ("game-detail-by-code", game_code), render).response(request)


@router.get("/games/{game_id}/match-display")
def get_match_display(platform: Platform, game_id: str, caller_id: OptionalCallerId):
    game = platform.get_game(game_id, caller_id=caller_id, include_code=False)
    return {"game_id": game.id, "match_display": game.match_display}


@router.get("/games/{game_id}/versions/{version}")
def get_game_version(request: Request, platform: Platform, game_id: str, version: int, caller_id: OptionalCallerId) -> GameOut:
    game = platform.get_game_version(game_id, version, caller_id=caller_id)
    if not game.published or game.deleted:
        return GameOut.of(game)
    payload = cached_public_payload(platform, ("game-version", game_id, version),
                                    lambda: PublicPayload.build(GameOut.of(game).model_dump_json().encode()))
    return payload.response(request)


@router.get("/games/{game_id}/versions/{version}/strings")
def get_game_strings(
    request: Request,
    platform: Platform,
    game_id: str,
    version: int,
    caller_id: OptionalCallerId,
    lang: str | None = None,
) -> GameStringsOut:
    """The texts of this game version in the viewer's language (`lang`, else their saved
    language, else Accept-Language): its name, description and the game's own string
    table. A text is translated the first time it is asked for, then remembered. What
    cannot be translated comes back as the game wrote it, so a game can always show it."""
    locale = request.state.locale

    def strings():
        return GameStringsOut.of(platform.game_strings(game_id, version, locale, caller_id=caller_id))

    game = platform.get_game_version(game_id, version, caller_id=caller_id, include_code=False)
    if not game.published or game.deleted:
        return strings()
    payload = cached_public_payload(
        platform, ("i18n-game-version", locale, game_id, version),
        lambda: PublicPayload.build(strings().model_dump_json().encode()),
    )
    return payload.response(request)


@router.get("/games/{game_id}/versions/{version}/cover")
def get_game_cover(
    request: Request, platform: Platform, game_id: str, version: int,
    caller_id: OptionalCallerId,
) -> Response:
    """The game's cover image (the first image of its import package), as SVG.
    Imported games always carry their cover in the package."""
    game = platform.get_game_version(
        game_id, version, caller_id=caller_id, include_code=False, allow_stale_public_cover=True,
    )
    if game.version != version:
        # Cached catalog cards can outlive an unpinned version. Redirect to the
        # current public cover without caching that choice under the old URL.
        return RedirectResponse(
            GameSummaryOut.of(game, include_schemas=False).cover_url,
            headers={"Cache-Control": "private, no-store"},
        )
    images = (game.import_package or {}).get("images") or []
    if not images:
        raise HTTPException(404, "No approved cover")
    image = images[0]
    if isinstance(image, dict) and isinstance(image.get("svg"), str) and isinstance(image.get("caption"), str):
        svg, etag = _validated_cover(image["svg"], image["caption"])
    else:
        svg, etag = _encode_cover(image)
    headers = {
        "Content-Security-Policy": "default-src 'none'; sandbox", "X-Content-Type-Options": "nosniff",
        # Visibility may change, so public covers have a bounded lifetime rather
        # than immutable caching. Private/retired covers must never be shared.
        "Cache-Control": "public, max-age=3600" if game.published and not game.deleted else "private, no-store",
        "ETag": etag,
    }
    # Resolve visibility before accepting a validator from an earlier response.
    if game.published and not game.deleted:
        payload = _public_cover_payload(svg)
        return payload.response(request, media_type="image/svg+xml", headers=headers)
    if _etag_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=HTTPStatus.NOT_MODIFIED, headers=headers)
    return Response(svg, media_type="image/svg+xml", headers=headers)


@lru_cache(maxsize=256)
def _validated_cover(svg: str, caption: str) -> tuple[bytes, str]:
    """Validate and encode a cover once per exact image, after visibility checks."""
    return _encode_cover({"svg": svg, "caption": caption})


@lru_cache(maxsize=64)
def _public_cover_payload(svg: bytes) -> PublicPayload:
    return PublicPayload.build(svg)


def _encode_cover(image) -> tuple[bytes, str]:
    from game_platform.game_artifacts import validate_cover

    validate_cover(image)
    body = image["svg"].encode()
    return body, '"' + hashlib.sha256(body).hexdigest() + '"'


@router.delete("/games/{game_id}", status_code=HTTPStatus.NO_CONTENT)
def delete_game(platform: Platform, automation: AdminAutomation, game_id: str) -> None:
    platform.delete_game(game_id=game_id)


# Matches


# Feedback


@router.post("/feedback", status_code=HTTPStatus.CREATED)
def send_feedback(
    platform: Platform, caller_id: CallerId, body: FeedbackCreate, response: Response
) -> FeedbackOut:
    """Sends feedback on a user, a game, a match or the platform: a bug, a suggestion
    (or feature request) or a problem (problematic content), in your own words (5 to
    1000 characters). Any logged-in user, guests included; not on yourself or your own
    game. At most 20 a day (then 429); sending the same kind of feedback on the same
    target within 24 hours replaces your earlier text (200 instead of 201). Feedback is
    private: only admins see it."""
    feedback, created = platform.send_feedback(
        caller_id=caller_id,
        kind=body.kind,
        target_type=body.target_type,
        target_id=body.target_id,
        text=body.text,
        page=body.page,
    )
    if not created:
        response.status_code = HTTPStatus.OK
    return FeedbackOut.of(feedback)


@router.post("/matches", status_code=HTTPStatus.CREATED)
def create_match(
    platform: Platform, caller_id: CallerId, body: MatchCreate
) -> MatchOut:
    match = platform.create_match(
        caller_id=caller_id,
        game_id=body.game_id,
        bet_per_player=body.effective_bet_per_player,
        turn_seconds=body.turn_seconds,
        timing=body.timing,
        client_match_id=body.client_match_id,
        target_player_count=body.target_player_count,
    )
    return _match_out(platform, match, caller_id=caller_id)


@router.get("/matches")
def list_matches(
    platform: Platform,
    caller_id: CallerId,
    status: MatchStatus | None = None,
    game_id: str | None = None,
) -> list[MatchSummaryOut]:
    matches = platform.list_matches(caller_id=caller_id, status=status, game_id=game_id)
    return [_match_summary_out(platform, match) for match in matches]


@router.post("/matches/random-opponent")
def match_random_opponent(platform: Platform, caller_id: CallerId, body: RandomOpponentMatch) -> MatchOut:
    extra = {"request_id": body.request_id} if getattr(platform._store, "scalable", False) else {}
    match = platform.match_random_opponent(
        caller_id=caller_id, game_id=body.game_id, target_player_count=body.target_player_count,
        **extra,
    )
    return _match_out(platform, match, caller_id=caller_id)


@router.post("/matches/community")
def match_community(platform: Platform, caller_id: CallerId, body: CommunityMatchCreate) -> MatchOut:
    match = platform.match_community(
        caller_id=caller_id, game_id=body.game_id, target_player_count=body.target_player_count,
    )
    return _match_out(platform, match, caller_id=caller_id)


def _community_game(platform: GamePlatform, game_code: str, player_count: int | None):
    if not is_valid_game_code(game_code):
        raise NotFoundError("game not found")
    return platform.community_game(game_code, player_count)


@router.post("/matches/community/{game_code}")
def match_community_by_code(
    platform: Platform, caller_id: CallerId, game_code: str, player_count: int | None = None,
) -> MatchOut:
    game, count = _community_game(platform, game_code, player_count)
    match = platform.match_community(caller_id=caller_id, game_id=game.id, target_player_count=count)
    return _match_out(platform, match, caller_id=caller_id)


def _tournament_store(platform: GamePlatform) -> QueryStore:
    store = platform._store
    if not getattr(store, "scalable", False):
        raise HTTPException(503, "Tournaments require query storage")
    return cast(QueryStore, store)


@router.get("/v2/users/me/tournaments")
def my_tournaments(platform: Platform, caller_id: CallerId, request: Request, response: Response,
                   history: bool = False, cursor: str | None = None):
    response.headers["Cache-Control"] = "private, no-store"
    store = _tournament_store(platform)
    try:
        return tournament.personal_tournaments(
            store, platform._require_user(caller_id), platform.now(), history, cursor,
            regular_only=portal_analytics.native_client(request),
        )
    except ValueError as error:
        raise HTTPException(400, "Invalid personal tournament cursor") from error


@router.get("/tournaments/{game_code}")
def tournament_status(
    request: Request, game_code: str, platform: Platform, caller_id: OptionalCallerId, response: Response,
    edition: Annotated[str | None, Query(pattern=r"^[a-f0-9]{32}$")] = None,
    tier: tournament.Tier = "gift_card",
):
    response.headers["Cache-Control"] = "private, no-store"
    store = _tournament_store(platform)
    row = tournament.find(store, game_code, edition, tier)
    if (portal_analytics.native_client(request)
            and (row.get("tier", "gift_card") if row else tier) != "regular"):
        raise HTTPException(404, "Tournament not found")
    if row:
        result = tournament.view(store, row, caller_id, platform.now())
        try:
            game = platform.get_game(row["game_id"], include_code=False)
        except NotFoundError:
            return result
        if not game.deleted:
            result["cover_url"] = GameSummaryOut.of(game, include_schemas=False).cover_url
        return result
    if edition:
        raise HTTPException(404, "Tournament not found")
    game = platform.get_game_by_code(game_code, backfill=True)
    result = tournament.preview(store, game, game_code, tier, caller_id)
    result["cover_url"] = GameSummaryOut.of(game, include_schemas=False).cover_url
    return result


@router.get("/tournaments/{game_code}/history")
def tournament_history(game_code: str, platform: Platform, request: Request, response: Response,
                       tier: tournament.Tier = "gift_card", cursor: str | None = None):
    if not is_valid_game_code(game_code) or (tier == "gift_card" and portal_analytics.native_client(request)):
        raise HTTPException(404, "Tournament not found")
    response.headers["Vary"] = "X-Portal-Platform, User-Agent"
    response.headers["Cache-Control"] = "public, max-age=30"
    try:
        return tournament.history(_tournament_store(platform), game_code, tier, cursor)
    except ValueError as error:
        raise HTTPException(400, "Invalid tournament history cursor") from error


@router.post("/tournaments/{game_code}/enter")
def tournament_enter(game_code: str, body: tournament.EntryRequest, platform: Platform, caller_id: CallerId):
    _tournament_store(platform)
    game = platform.get_game_by_code(game_code, backfill=True)
    return tournament.registration(platform, game_code, caller_id, body, game)


@router.post("/tournaments/{game_code}/facebook-visit")
def tournament_facebook_visit(game_code: str, body: tournament_campaign.FacebookVisit,
                              platform: Platform, caller_id: CallerId):
    _tournament_store(platform)
    game = platform.get_game_by_code(game_code, backfill=True)
    return tournament.facebook_visit(platform, game, caller_id, body)


@router.get("/admin/tournament-promotions/{edition}", include_in_schema=False)
def tournament_promotion_report(
    edition: Annotated[str, PathParam(pattern=r"^[a-f0-9]{32}$")], platform: Platform, admin: AdminAutomation,
):
    return tournament_campaign.report(_tournament_store(platform), edition)


@router.post("/tournaments/{game_code}/leave")
def tournament_leave(game_code: str, body: tournament.LeaveRequest, platform: Platform, caller_id: CallerId):
    """Withdraw the indicated entry and refund its fee before the edition reaches its minimum."""
    _tournament_store(platform)
    return tournament.leave(platform, game_code, caller_id, body)


@router.post("/tournaments/{game_code}/ready")
def tournament_ready(game_code: str, body: tournament.ReadyRequest, platform: Platform, caller_id: CallerId):
    _tournament_store(platform)
    return tournament.ready(platform, game_code, caller_id, body)


@router.post("/admin/tournaments/gift-cards", include_in_schema=False)
def tournament_upload_cards(body: tournament.GiftCards, platform: Platform, request: Request):
    _require_local(request)
    expected = os.environ.get("BUILDPLAY_TOURNAMENT_UPLOAD_TOKEN", "")
    values = request.headers.getlist("authorization")
    if not expected or len(values) != 1 or not secrets.compare_digest(
        values[0].encode(), ("Bearer " + expected).encode()
    ):
        raise HTTPException(401, "Tournament inventory credentials required")
    return tournament.load_cards(_tournament_store(platform), body.cards, body.amount_usd)


@router.post("/admin/tournaments/games/{game_code}", status_code=201, include_in_schema=False)
def tournament_open(game_code: str, body: tournament.OpenTournament, platform: Platform, admin: AdminAutomation):
    _tournament_store(platform)
    game = platform.get_game_by_code(game_code, backfill=True)
    return tournament.open_tournament(platform, game, game_code, body)


@router.patch("/admin/tournaments/{tournament_id}/rules", include_in_schema=False)
def tournament_update_rules(
    tournament_id: Annotated[str, PathParam(pattern=r"^[a-f0-9]{32}$")],
    body: tournament.RuleUpdate, platform: Platform, admin: AdminAutomation,
):
    return tournament.update_rules(_tournament_store(platform), tournament_id, body)


@router.post("/admin/tournaments/{tournament_id}/complimentary-entry", include_in_schema=False)
def tournament_complimentary_entry(
    tournament_id: Annotated[str, PathParam(pattern=r"^[a-f0-9]{32}$")],
    body: tournament.ComplimentaryEntry, platform: Platform, admin: AdminAutomation,
):
    store = _tournament_store(platform)
    row = store.raw_get(store.ref("tournaments", tournament_id))
    if not row or row.get("tier", "gift_card") != "gift_card":
        raise HTTPException(404, "Tournament not found")
    game = platform.get_game_by_code(row["code"], backfill=True)
    entry = tournament.EntryRequest(tournament_id=tournament_id, entry_tokens=0, accept_rules=body.accept_rules,
                                    rules_revision=body.rules_revision)
    return tournament.registration(platform, row["code"], body.user_id, entry, game, complimentary=True)


@router.get("/admin/tournaments/{tournament_id}", include_in_schema=False)
def tournament_inspect(tournament_id: str, platform: Platform, admin: AdminAutomation):
    store = _tournament_store(platform)
    row = store.raw_get(store.ref("tournaments", tournament_id))
    if not row:
        raise HTTPException(404, "Tournament not found")
    return {key: value for key, value in row.items() if key != "card"}


@router.post("/admin/tournaments/{tournament_id}/resolve", include_in_schema=False)
def tournament_resolve(tournament_id: str, body: tournament.ResolvePair, platform: Platform, admin: AdminAutomation):
    _tournament_store(platform)
    return tournament.resolve(platform, tournament_id, body)


@router.post("/admin/tournaments/{tournament_id}/approve", include_in_schema=False)
def tournament_approve(tournament_id: str, platform: Platform, admin: AdminAutomation):
    _tournament_store(platform)
    return tournament.approve(platform, tournament_id)


@router.post("/admin/tournaments/{tournament_id}/resume", include_in_schema=False)
def tournament_resume(tournament_id: str, platform: Platform, admin: AdminAutomation):
    _tournament_store(platform)
    return tournament.resume(platform, tournament_id)


@router.post("/admin/tournaments/{tournament_id}/cancel", include_in_schema=False)
def tournament_cancel(tournament_id: str, platform: Platform, admin: AdminAutomation):
    _tournament_store(platform)
    return tournament.cancel(platform, tournament_id)


@router.get("/matches/random-opponent/bracket")
def matchmaking_bracket(platform: Platform, caller_id: CallerId, game_id: str) -> dict[str, int]:
    return platform.matchmaking_bracket(caller_id=caller_id, game_id=game_id)


@router.post("/matches/single-player-sync")
def sync_single_player(platform: Platform, caller_id: CallerId, body: SinglePlayerSync) -> MatchOut:
    match = platform.sync_single_player(
        caller_id=caller_id, snapshot=body.match, expected_revision=body.expected_revision)
    return _match_out(platform, match, caller_id=caller_id)


@router.get("/matches/{match_id}")
def get_match(platform: Platform, match_id: str, caller_id: OptionalCallerId,
              x_visitor_id: Annotated[str | None, Header()] = None,
              x_link_open: Annotated[str | None, Header()] = None) -> MatchOut:
    return _match_out(
        platform, platform.get_match(match_id, caller_id=caller_id, visitor_id=x_visitor_id,
                                     track_open=x_link_open == "1", ensure_invite=True),
        caller_id=caller_id,
    )


@router.get("/matches/{match_id}/game")
def get_match_game(platform: Platform, match_id: str, caller_id: OptionalCallerId) -> GameOut:
    """The retained game package, subject to the match's viewing permissions."""
    return GameOut.of(platform.get_match_game(match_id, caller_id=caller_id))


@router.delete("/matches/{match_id}", status_code=HTTPStatus.NO_CONTENT)
def delete_match(platform: Platform, caller_id: CallerId, match_id: str) -> None:
    platform.delete_match(caller_id=caller_id, match_id=match_id)


@router.post("/matches/remove-category")
def remove_match_category(platform: Platform, caller_id: CallerId,
                          body: MatchCategoryRemoval) -> MatchCategoryRemovalResult:
    removed, failures = platform.remove_match_category(caller_id=caller_id, category=body.category)
    return MatchCategoryRemovalResult(removed_ids=removed, failures=failures)


@router.post("/matches/bulk-remove")
def remove_matches(platform: Platform, caller_id: CallerId,
                   body: MatchRemovalBatch) -> list[MatchRemovalResult]:
    results = []
    unique = {target.id: target for target in body.matches}
    # Commit each independently so a stale or unauthorized match does not
    # roll back the rest of the player's confirmed selection.
    for target in unique.values():
        try:
            hide = platform.remove_confirmed_match(
                caller_id=caller_id, match_id=target.id, updated_at=target.updated_at)
        except (ForbiddenError, NotFoundError, ConflictError, InvalidRequestError):
            results.append(MatchRemovalResult(id=target.id, removed=False))
        else:
            results.append(MatchRemovalResult(id=target.id, removed=True, hide_permanently=hide))
    return results


@router.post("/matches/{match_id}/share", status_code=HTTPStatus.NO_CONTENT)
def share_match(platform: Platform, caller_id: OptionalCallerId, match_id: str,
                body: MatchShare, x_visitor_id: Annotated[str | None, Header()] = None) -> None:
    """Record an observed device sharing action, not recipient delivery."""
    platform.share_match(caller_id=caller_id, match_id=match_id,
                         channel=body.channel, visitor_id=x_visitor_id)


@router.post("/matches/{match_id}/join")
def join_match(platform: Platform, caller_id: CallerId, match_id: str,
               x_visitor_id: Annotated[str | None, Header()] = None) -> MatchOut:
    return _match_out(
        platform, platform.join_match(caller_id=caller_id, match_id=match_id, visitor_id=x_visitor_id),
        caller_id=caller_id,
    )


@router.get("/friends/{user_code}")
def preview_friend(platform: Platform, caller_id: CallerId, user_code: str) -> UserOut:
    return UserOut.of(platform.friend_by_code(caller_id, user_code, add=False))


class OwnChatInvite(BaseModel):
    id: str  # Older clients also skip opening a chat when the sender is the caller.
    self_invite: Literal[True] = True


@router.post("/friends/{user_code}")
def accept_chat_invite(platform: Platform, caller_id: CallerId, user_code: str) -> UserOut | OwnChatInvite:
    """Connect two players, or identify the caller's own link without adding a friend."""
    sender = platform.accept_chat_invite(caller_id, user_code)
    if sender.id == caller_id:
        return OwnChatInvite(id=caller_id)
    return UserOut.of(sender)


@router.put("/friends/{user_code}")
def add_friend(platform: Platform, caller_id: CallerId, user_code: str) -> UserOut:
    return UserOut.of(platform.friend_by_code(caller_id, user_code))


@router.get("/matches/{match_id}/previous-opponents")
def list_match_opponents(platform: Platform, caller_id: CallerId, match_id: str,
                         response: Response) -> list[PreviousOpponentOut]:
    response.headers["Cache-Control"] = "private, no-store"
    return [
        PreviousOpponentOut(user_id=user.id, user_code=platform.ensure_user_code(user).user_code,
                            display_name=user.display_name, **public_appearance(user),
                            rating=rating, invited=invited, is_friend=is_friend)
        for user, rating, invited, is_friend in platform.list_match_opponents(caller_id=caller_id, match_id=match_id)
    ]


@router.post("/matches/{match_id}/invite-opponent")
def invite_previous_opponent(
    platform: Platform, caller_id: CallerId, match_id: str, body: OpponentInvite,
) -> MatchOut:
    match = platform.invite_previous_opponent(caller_id=caller_id, match_id=match_id, user_id=body.user_id)
    return _match_out(platform, match, caller_id=caller_id)


@router.post("/matches/{match_id}/rematch")
def request_rematch(
    platform: Platform, caller_id: CallerId, match_id: str
) -> MatchOut:
    match = platform.request_rematch(caller_id=caller_id, match_id=match_id)
    return _match_out(platform, match, caller_id=caller_id)


@router.post("/matches/{match_id}/decline-rematch", status_code=HTTPStatus.NO_CONTENT)
def decline_rematch(platform: Platform, caller_id: CallerId, match_id: str) -> None:
    platform.decline_rematch(caller_id=caller_id, match_id=match_id)


@router.post("/matches/{match_id}/ready")
def ready_match(platform: Platform, caller_id: CallerId, match_id: str) -> MatchOut:
    match = platform.ready_match(caller_id=caller_id, match_id=match_id)
    return _match_out(platform, match, caller_id=caller_id)


@router.post("/matches/{match_id}/start")
def start_match(
    platform: Platform,
    caller_id: CallerId,
    match_id: str,
) -> MatchOut:
    match = platform.start_match(caller_id=caller_id, match_id=match_id)
    return _match_out(platform, match, caller_id=caller_id)


@router.post("/matches/{match_id}/leave")
def leave_match(platform: Platform, caller_id: CallerId, match_id: str) -> MatchOut:
    return _match_out(
        platform, platform.leave_match(caller_id=caller_id, match_id=match_id),
        caller_id=caller_id,
    )


@router.post("/matches/{match_id}/maybeLeave")
def maybe_leave(platform: Platform, caller_id: CallerId, match_id: str) -> MatchOut:
    """Previews leaving an ongoing v2 match: the response's
    pending_leave_payout is what leaving would pay the caller. The preview
    is stored on the match and changes nothing else."""
    return _match_out(
        platform, platform.maybe_leave(caller_id=caller_id, match_id=match_id),
        caller_id=caller_id,
    )


@router.post("/matches/{match_id}/playerLeft")
def player_left(platform: Platform, caller_id: CallerId, match_id: str) -> MatchOut:
    """Applies the caller's leave preview from maybeLeave, exactly as
    previewed."""
    return _match_out(
        platform, platform.confirm_leave(caller_id=caller_id, match_id=match_id),
        caller_id=caller_id,
    )


@router.post("/matches/{match_id}/hint")
def move_hint(
    platform: Platform, caller_id: CallerId, match_id: str, expected_move_count: int = Query(ge=0),
) -> dict[str, JsonValue]:
    """Suggest a visible move for a player whose full rules state is private."""
    return {"move": platform.move_hint(
        caller_id=caller_id, match_id=match_id, expected_move_count=expected_move_count,
    )}


@router.post("/matches/{match_id}/moves", status_code=HTTPStatus.CREATED)
def make_move(
    platform: Platform, caller_id: CallerId, match_id: str, body: MoveCreate,
    idempotency_key: str | None = Header(default=None, max_length=128),
) -> MatchOut:
    extra = {"request_id": idempotency_key} if getattr(platform._store, "scalable", False) else {}
    match = platform.make_move(
        **extra,
        caller_id=caller_id,
        match_id=match_id,
        expected_move_count=body.expected_move_count,
        move=body.move,
    )
    return _match_out(platform, match, caller_id=caller_id)


@router.post("/matches/{match_id}/reactions", status_code=HTTPStatus.CREATED)
def send_match_reaction(
    platform: Platform, caller_id: CallerId, match_id: str, body: MatchReactionCreate,
) -> MatchReactionOut:
    """Send one character-emote reaction to the other players of a
    multiplayer match. The reaction is transient: the other players'
    match poll picks it up for a few seconds, and it is never stored in
    match history."""
    return MatchReactionOut.of(
        platform.send_match_reaction(match_id, caller_id=caller_id, emote=body.emote)
    )


@router.delete("/matches/{match_id}/players/{user_id}")
def remove_player(
    platform: Platform, caller_id: CallerId, match_id: str, user_id: str
) -> MatchOut:
    """The owner removes a player from a match that hasn't started (like that
    player leaving), and they can't join it again."""
    match = platform.remove_player(caller_id=caller_id, match_id=match_id, user_id=user_id)
    return _match_out(platform, match, caller_id=caller_id)


@router.get("/matches/{match_id}/history")
def get_match_history(platform: Platform, match_id: str, caller_id: OptionalCallerId) -> MatchHistoryOut:
    # One match's moves: the query store reads them in bounded chunks behind
    # the lazy history, so the full list costs no dataset-sized read. Every
    # state is the caller's own view of it (see GamePlatform.view_history):
    # a full state never leaves the server.
    match = platform.get_match(match_id, caller_id=caller_id)
    initial_view, move_views = platform.view_history(match, caller_id)
    return MatchHistoryOut.of(match, initial_view, move_views, caller_id=caller_id)


@router.get("/matches/{match_id}/moves")
def list_moves(platform: Platform, match_id: str, caller_id: OptionalCallerId) -> list[MoveOut]:
    match = platform.get_match(match_id, caller_id=caller_id)
    _, move_views = platform.view_history(match, caller_id)
    return [
        MoveOut.of(move, caller_id=caller_id).model_copy(update={"new_state": view})
        for move, view in zip(match.moves, move_views)
    ]


# Every match has a permanent sharing URL.


def _public_base_url(request: Request) -> str:
    """Where invite links point: the configured public address, else this request's."""
    configured: str = request.app.state.public_base_url
    return configured or str(request.base_url)


@router.post("/matches/{match_id}/invites", status_code=HTTPStatus.CREATED)
def create_invite(
    platform: Platform,
    request: Request,
    caller_id: CallerId,
    match_id: str,
    body: InviteCreate | None = None,
) -> InviteOut:
    """Returns the match's automatically assigned invite link."""
    body = body if body is not None else InviteCreate()
    invite = platform.create_invite(
        caller_id=caller_id,
        match_id=match_id,
        expires_in_seconds=body.expires_in_seconds,
        max_uses=body.max_uses,
        recipient_user_id=body.recipient_user_id,
    )
    return InviteOut.of_invite(invite, base_url=_public_base_url(request))


@router.get("/users/me/invites")
def list_invites(
    platform: Platform, request: Request, caller_id: CallerId, match_id: str | None = None
) -> list[InviteOut]:
    """The match invites the caller created, optionally for one match."""
    base_url = _public_base_url(request)
    return [
        InviteOut.of_invite(invite, base_url=base_url)
        for invite in platform.list_invites(caller_id=caller_id, match_id=match_id)
    ]


@router.get("/invites/{token}")
def view_invite(platform: Platform, request: Request, token: str, caller_id: OptionalCallerId,
                x_visitor_id: Annotated[str | None, Header()] = None,
                x_link_open: Annotated[str | None, Header()] = None) -> InviteViewOut:
    """What an invite link opens: the match and who invited you. Public: the token is
    the secret. Each call counts as a view in the creator's referral stats."""
    view = platform.view_invite(token, caller_id=caller_id, visitor_id=x_visitor_id,
                                track_open=x_link_open != "0")
    reason = code = None
    if view.problem is not None:
        reason, code, _ = i18n.localize_error(view.problem, request.state.locale)
    return InviteViewOut(
        token=view.invite.token,
        match=_match_out(platform, view.match, caller_id=caller_id),
        game_name=view.game_name,
        created_by_user_id=view.inviter.id if view.inviter else "",
        created_by_display_name=view.inviter.display_name if view.inviter else "BuildPlay Tournament",
        expires_at=view.invite.expires_at,
        usable=view.problem is None,
        unusable_reason=reason,
        unusable_code=code,
    )


@router.post("/invites/{token}/accept")
def accept_invite(platform: Platform, caller_id: CallerId, token: str,
                  x_visitor_id: Annotated[str | None, Header()] = None) -> MatchOut:
    """Takes a seat in the invite's match. New users can sign up with POST /users
    {invite_token} first, which credits the inviter with the referral."""
    return _match_out(
        platform, platform.accept_invite(caller_id=caller_id, token=token, visitor_id=x_visitor_id),
        caller_id=caller_id,
    )


@router.post("/invites/{token}/revoke")
def revoke_invite(
    platform: Platform, request: Request, caller_id: CallerId, token: str
) -> InviteOut:
    """Stops the link from seating anyone else (its creator or the match's owner).
    The referral record is kept."""
    invite = platform.revoke_invite(caller_id=caller_id, token=token)
    return InviteOut.of_invite(invite, base_url=_public_base_url(request))


# Languages: the catalogs of texts that frontends show, so they all share translations.

i18n_router = APIRouter(prefix="/i18n")


@i18n_router.get("/locales")
def list_locales(request: Request) -> LocalesOut:
    """The supported languages: the code to pass as `lang` (or to save on a user), the
    language's own name for a picker, and its writing direction."""
    return _locale_payload().response(request)


@lru_cache(maxsize=1)
def _locale_payload() -> PublicPayload:
    locales = LocalesOut(default=i18n.DEFAULT_LOCALE,
                         locales=[LocaleOut.of(locale) for locale in i18n.LOCALES])
    return PublicPayload.build(locales.model_dump_json().encode())


@i18n_router.get("/games/{locale}")
def get_games_text(request: Request, platform: Platform, locale: str) -> GamesTextOut:
    """The names and descriptions of every published game in [locale], for a portal's game
    cards. Translated the first time they are asked for, then remembered; whatever cannot be
    translated is as its author wrote it."""
    code = i18n.normalize_locale(locale)
    if code is None:
        raise NotFoundError(f"language not supported: {locale}")
    def render():
        status, games = platform.games_text(code)
        result = GamesTextOut(
            locale=code,
            direction=i18n.get_locale(code).direction,
            status=status,  # type: ignore[arg-type]
            games={game_id: GameTextOut(**text) for game_id, text in games.items()},
        )
        return PublicPayload.build(result.model_dump_json().encode())

    return cached_public_payload(platform, ("i18n-games", code), render).response(request)


def _etag_matches(header: str | None, etag: str) -> bool:
    """Whether an If-None-Match header names [etag] (a strong comparison, as for GET)."""
    if not header:
        return False
    tags = [tag.strip() for tag in header.split(",")]
    return "*" in tags or etag in tags or f"W/{etag}" in tags


@i18n_router.get("/bundle/{locale}", response_model=BundleOut)
def get_bundle(request: Request, platform: Platform, locale: str) -> Response:
    """Everything a frontend needs in one language, in one response: the interface catalog
    (as `GET /i18n/{locale}`), and for every published game its name, description and the
    translated string table of its latest version. Replaces a request per game.

    Texts that have no translation yet are returned as the game wrote them, and the
    `status` (of the whole bundle and of each game) says so; the server translates them in
    the background, within the daily budget, and a later request has them. The ETag is a
    hash of the answer, so it changes when anything in it does (a new or corrected
    translation, a game published): send it back as If-None-Match to get a `304`. It is
    the same for every viewer, since only published games are included; a version the
    viewer is allowed to see but is not the latest published one is still answered by
    `GET /games/{id}/versions/{v}/strings`."""
    code = i18n.normalize_locale(locale)
    if code is None:
        raise NotFoundError(f"language not supported: {locale}")
    payload = cached_public_payload(
        platform, ("i18n-bundle", code), lambda: _render_game_bundle(platform, code),
    )
    return payload.response(request, headers={"Cache-Control": "no-cache"})


def preload_language_bundles(platform: GamePlatform) -> int:
    """Fill the HTTP bundle cache from the catalog and saved translations."""
    seed = getattr(platform._store, "seed_language_bundle", None)
    if seed is None or platform._bundle_games_ttl_seconds <= 0:
        return 0
    loaded = 0
    render = platform.startup_bundle_renderer()
    for code in i18n.LOCALE_CODES:
        try:
            bundle = render(code)
            seed(code, _encode_game_bundle(bundle, code),
                 refresh_on_read=(platform._translation.enabled
                                  and bundle.status in ("partial", "unavailable")))
            loaded += 1
        except Exception:
            logging.getLogger(__name__).exception("Could not preload language bundle %s", code)
    return loaded


def _render_game_bundle(platform: GamePlatform, code: str) -> PublicPayload:
    return _encode_game_bundle(platform.translation_bundle(code), code)


def _encode_game_bundle(bundle, code: str) -> PublicPayload:
    catalog = CatalogOut(
        locale=code,
        direction=i18n.get_locale(code).direction,
        version=i18n.catalog_version(code),
        interface_copy=i18n.interface_copy(code),
        messages=i18n.messages(code),
    )
    body = json.dumps(
        BundleOut.of(bundle, catalog).model_dump(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return PublicPayload.build(body)


@i18n_router.get("/{locale}", response_model=CatalogOut)
def get_catalog(
    request: Request, locale: str, prefix: str = "", fallback: bool = True
) -> Response:
    """Every text in one language, keyed by name: `error.*` (the platform's error
    messages), `status.*`, `end_reason.*` and `seat.*` (labels for API values) and `ui.*`
    (common portal and builder labels). `prefix` keeps only keys starting with it, e.g.
    `ui.`. Keys missing from a language are filled in from English unless `fallback` is
    false. Cacheable: send the ETag back as If-None-Match to get a 304 while nothing changed."""
    code = i18n.normalize_locale(locale)
    if code is None:
        raise NotFoundError(f"language not supported: {locale}")
    if len(prefix) > 128:
        payload, version = _catalog_payload.__wrapped__(code, prefix, fallback)
    else:
        payload, version = _catalog_payload(code, prefix, fallback)
    return payload.response(request, headers={"ETag": f'"{version}"', "Cache-Control": "no-cache"})


@lru_cache(maxsize=64)
def _catalog_payload(code: str, prefix: str, fallback: bool) -> tuple[PublicPayload, str]:
    version = i18n.catalog_version(code, fallback=fallback, prefix=prefix)
    body = CatalogOut(locale=code, direction=i18n.get_locale(code).direction, version=version,
                      interface_copy={} if prefix else i18n.interface_copy(code),
                      messages=i18n.messages(code, fallback=fallback, prefix=prefix))
    return PublicPayload.build(body.model_dump_json().encode()), version


# Web push notifications: browsers register subscriptions; the platform notifies them.

push_router = APIRouter(prefix="/push")


def _push_config_of(request: Request) -> PushConfig:
    config = request.app.state.push_config
    assert isinstance(config, PushConfig)
    return config


@push_router.get("/config")
def push_config(request: Request) -> PushConfigOut:
    """Whether web push is set up, and the VAPID public key the browser subscribes
    with (applicationServerKey). Public information."""
    config = _push_config_of(request)
    return PushConfigOut(
        enabled=config.provider != "log",
        native_enabled=config.native_enabled,
        vapid_public_key=vapid_public_key(config.vapid_private_key)
        if config.vapid_private_key
        else "",
    )


@push_router.post("/subscriptions")
def subscribe_push(
    platform: Platform, caller_id: CallerId, body: PushSubscribe, response: Response,
    request: Request,
) -> PushSubscriptionOut:
    """Registers (201) or refreshes (200) the caller's browser subscription, keyed by
    endpoint: a browser re-subscribing, or a different login on the same browser,
    updates the existing record."""
    if _push_config_of(request).provider == "webpush":
        from game_platform.push import validate_push_endpoint
        try:
            validate_push_endpoint(body.endpoint)
        except ValueError as error:
            raise HTTPException(HTTPStatus.UNPROCESSABLE_ENTITY, str(error)) from None
    subscription, created = platform.subscribe_push(
        caller_id=caller_id,
        endpoint=body.endpoint,
        p256dh=body.keys.p256dh,
        auth=body.keys.auth,
        expiration_time=body.expiration_time,
    )
    if created:
        response.status_code = HTTPStatus.CREATED
    return PushSubscriptionOut.of(subscription)


@push_router.post("/native-subscriptions")
def subscribe_native_push(
    platform: Platform, caller_id: CallerId, body: NativePushSubscribe,
    response: Response, request: Request,
) -> PushSubscriptionOut:
    if not _push_config_of(request).native_enabled:
        raise HTTPException(HTTPStatus.SERVICE_UNAVAILABLE, "native notifications are not enabled")
    subscription, created = platform.subscribe_push(
        caller_id=caller_id, endpoint="expo:" + body.token,
        p256dh="", auth="", expiration_time=None,
        delivery="expo", platform=body.platform,
    )
    if created:
        response.status_code = HTTPStatus.CREATED
    return PushSubscriptionOut.of(subscription)


@push_router.get("/subscriptions")
def list_push_subscriptions(
    platform: Platform, caller_id: CallerId
) -> list[PushSubscriptionOut]:
    """The caller's own subscriptions (one per browser that signed up)."""
    return [
        PushSubscriptionOut.of(subscription)
        for subscription in platform.list_push_subscriptions(caller_id=caller_id)
    ]


@push_router.delete("/subscriptions/{subscription_id}", status_code=HTTPStatus.NO_CONTENT)
def delete_push_subscription(
    platform: Platform, caller_id: CallerId, subscription_id: str
) -> None:
    platform.delete_push_subscription(caller_id=caller_id, subscription_id=subscription_id)


@push_router.delete("/subscriptions", status_code=HTTPStatus.NO_CONTENT)
def delete_push_subscription_by_endpoint(
    platform: Platform, caller_id: CallerId, endpoint: str
) -> None:
    """Unsubscribes a browser, which knows its endpoint but not the server's id.
    Idempotent: deleting an unknown endpoint succeeds too."""
    platform.delete_push_subscription_by_endpoint(caller_id=caller_id, endpoint=endpoint)


@push_router.post("/test", status_code=HTTPStatus.ACCEPTED)
def push_test(platform: Platform, caller_id: CallerId) -> None:
    """Queues a test notification to the caller's subscriptions (404 when they have
    none). With the "log" provider it's written to the server log instead."""
    platform.send_test_push(caller_id=caller_id)


# Portal resources and operational endpoints.

_STATIC_DIR: Final = Path(__file__).parent / "static"

debug_router = APIRouter(include_in_schema=False)


AdminAccess = Depends(_require_admin_automation)


@router.post("/admin/push/send", dependencies=[AdminAccess], include_in_schema=False,
             status_code=HTTPStatus.ACCEPTED)
def send_custom_push(platform: Platform, body: CustomPushRequest) -> CustomPushOut:
    """Queue a custom message through the normal inbox and push delivery paths."""
    notification_id = platform.send_custom_push(
        user_id=body.user_id, title=body.title, body=body.body, url=body.url,
    )
    return CustomPushOut(notification_id=notification_id)


def _maintenance_store(platform: Platform):
    store = platform._store
    if not getattr(store, "scalable", False):
        raise HTTPException(HTTPStatus.SERVICE_UNAVAILABLE, "Query storage is required.")
    return store


@router.get("/admin/maintenance", dependencies=[AdminAccess], include_in_schema=False)
def maintenance_health(platform: Platform):
    store = _maintenance_store(platform)
    if store.health() is not None:
        raise HTTPException(HTTPStatus.SERVICE_UNAVAILABLE, "Query storage is unavailable.")
    return {"mode": "check-config", "storage": "ok", "namespace": store.namespace,
            "write_mode": "ram-first" if getattr(store.client, "ram_first", False) else "synchronous"}


class TokenGrant(BaseModel):
    amount: int = Field(gt=0, le=1_000_000, strict=True)
    reference: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")


@router.post("/admin/users/{user_id}/token-grants", dependencies=[AdminAccess], include_in_schema=False)
def grant_tokens(platform: Platform, user_id: str, body: TokenGrant):
    store = _maintenance_store(platform)

    def operation():
        user = platform._require_user(user_id)
        if user.replaced_by_user_id:
            raise HTTPException(HTTPStatus.CONFLICT, "This account was merged.")
        entry_id = core_rewards.ledger_entry_id(user.id, "admin_grant", body.reference)
        previous = store.get_token_movement(entry_id)
        if previous is not None:
            if previous.amount != body.amount:
                raise HTTPException(HTTPStatus.CONFLICT, "This reference already has a different amount.")
            return {"credited": False, "token_balance": user.token_balance}
        platform._record_token_movement(user, body.amount, reason="admin_grant", source=body.reference)
        user = platform._credited_user(user, body.amount, updated_at=platform.now())
        store.put_user(user)
        return {"credited": True, "token_balance": user.token_balance}

    return retry_transaction(store, operation)


@router.delete("/admin/maintenance/game-versions/{game_id}/{version}",
               dependencies=[AdminAccess], include_in_schema=False,
               status_code=HTTPStatus.NO_CONTENT)
def retire_old_game_version(platform: Platform, game_id: str, version: int) -> None:
    store = _maintenance_store(platform)
    with platform._lock:
        current = store.get_game_without_code(game_id)
        if current is None or version >= current.version:
            raise HTTPException(HTTPStatus.CONFLICT, "Only older game versions can be retired.")
        if store.get_game_version_without_code(game_id, version) is None:
            return
        try:
            store.delete_game_version(game_id, version)
        except ValueError as exc:
            raise HTTPException(HTTPStatus.CONFLICT, str(exc)) from exc


@router.post("/admin/maintenance/account-deletions", dependencies=[AdminAccess],
             include_in_schema=False)
def maintenance_account_deletions(
    platform: Platform,
    limit: int = Query(25, ge=1, le=100),
    max_steps: int = Query(50_000, ge=1, le=100_000),
    max_seconds: int = Query(1800, ge=1, le=3000),
):
    from game_platform.account_deletion_worker import sweep

    _maintenance_store(platform)
    return sweep(platform, limit=limit, max_steps=max_steps, max_seconds=max_seconds)


@router.post("/admin/maintenance/match-codes", dependencies=[AdminAccess],
             include_in_schema=False)
def backfill_match_codes(platform: Platform, cursor: str | None = None):
    store = _maintenance_store(platform)
    page = store.page("matches", limit=20, cursor=cursor)
    checked = 0
    for item in page.items:
        with platform._lock:
            match = store.get_match(item.id)
            if match is not None:
                platform._ensure_match_invite(match)
                checked += 1
    if page.next_cursor is None:
        store.flush()
    return {"checked": checked, "next_cursor": page.next_cursor}


@router.post("/admin/maintenance/github-profile-locations", dependencies=[AdminAccess],
             include_in_schema=False)
def remove_github_profile_locations(
    platform: Platform,
    cursor: str | None = Query(None, max_length=256),
):
    store = _maintenance_store(platform)
    with platform._lock:
        checked, updated, next_cursor = store.remove_github_profile_locations(after=cursor)
    if next_cursor is None:
        store.flush()
    return {"checked": checked, "updated": updated, "next_cursor": next_cursor}


def _site_origin(request: Request) -> str:
    # Keep canonical URLs independent of incoming Host and proxy headers.
    return request.app.state.public_base_url.rstrip("/") or "https://buildplay.fun"


@debug_router.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
def robots(request: Request) -> Response:
    return Response(f"User-agent: *\nAllow: /\nSitemap: {_site_origin(request)}/sitemap.xml\n",
                    media_type="text/plain")


@debug_router.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
@debug_router.api_route("/sitemap-{part:int}.xml", methods=["GET", "HEAD"], include_in_schema=False)
def sitemap(request: Request, platform: Platform) -> Response:
    games = platform.current_public_games()
    puzzles = puzzle_library.sitemap_paths(platform, games)
    document = public_pages.sitemap(_site_origin(request), games, puzzles, request.path_params.get("part"))
    if document is None:
        raise HTTPException(404)
    return Response(document, media_type="application/xml", headers={"Cache-Control": "no-cache"})


def _public_player_page(locale: str, head: str, content: str) -> HTMLResponse:
    shell = (_STATIC_DIR / "app/index.html").read_text(encoding="utf-8")
    shell = shell.replace('<html lang="en">', f'<html lang="{locale}">', 1)
    shell = shell.replace("<title>BuildPlay</title>", head, 1)
    shell = shell.replace("</head>", '<link rel="stylesheet" href="/static/home.css?v=3"></head>', 1)
    shell = re.sub(r"<noscript>.*?</noscript>", "", shell, count=1, flags=re.S)
    return HTMLResponse(shell.replace("<body>", "<body>" + content, 1), headers={
        "Content-Language": locale, "Vary": "Accept-Language, X-User-Id", "Cache-Control": "no-cache",
    })


@debug_router.api_route("/", methods=["GET", "HEAD"])
def index(request: Request, platform: Platform) -> HTMLResponse:
    """Keep public information outside the React root while the player restores its session."""
    locale = _page_locale(request)
    direction = i18n.get_locale(locale).direction
    # Keep an explicit language choice when following server-rendered public links.
    language = f"?lang={locale}" if i18n.normalize_locale(request.query_params.get("lang")) else ""

    def text(key: str) -> str:
        return html.escape(i18n.translate(key, locale))

    catalog = platform.game_catalog()
    popular = catalog.popular_ids(now=platform.now())[:6]
    featured = ""
    if popular:
        featured = (f'<section><h2>{text("ui.games.category.popular")}</h2>'
                    f'<nav>{public_pages.game_links(catalog, popular)}</nav></section>')

    home = f"""<main id="buildplay-home" lang="{locale}" dir="{direction}">
  <div class="home-content">
    <header>
      <img src="/static/portal-icon-192.png" alt="" width="76" height="76">
      <h1>BuildPlay</h1>
    </header>
    <p class="purpose">{text("ui.home.purpose")}</p>
    <nav aria-label="{text("ui.portal.nav_games")}">
      <a class="play" href="/portal">{text("ui.home.play")}</a>
      <a href="/game-index{language}">{text("ui.home.browse")}</a>
    </nav>
    {featured}
    <section>
      <h2>{text("ui.home.data")}</h2>
      <p>{text("ui.home.identity")}</p>
      <p>{text("ui.home.activity")}</p>
      <p>{text("ui.home.contacts")}</p>
    </section>
    <footer>
      <a href="/privacy">{text("ui.home.privacy")}</a>
      <a href="/terms{language}">{text("ui.home.terms")}</a>
      <a href="/support{language}">{text("ui.public.support")}</a>
    </footer>
  </div>
</main>"""
    base = _site_origin(request)
    title = ("BuildPlay – Play Board and Card Games Online with Friends" if locale == "en"
             else "BuildPlay · " + i18n.translate("ui.home.browse", locale))
    head = public_pages.metadata(base + "/", title, i18n.translate("ui.home.purpose", locale),
                                 image=base + _PORTAL_LINK_ICON, schema={"@type": "WebSite", "name": "BuildPlay"})
    return _public_player_page(locale, head, home)


@debug_router.get("/portal")
@debug_router.get("/auth/app-login", include_in_schema=False)
def portal() -> FileResponse:
    return FileResponse(_STATIC_DIR / "app/index.html")


@debug_router.api_route("/static/avatars/{filename:path}", methods=["GET", "HEAD"], include_in_schema=False)
def avatar_png(request: Request, filename: str) -> Response:
    from game_platform import avatars
    catalog = avatars.current
    row = catalog.images.get(filename)
    if row is None:
        if catalog.blobs is None and "/static/avatars/" + filename in avatars.LOCAL_PATHS:
            # Local demos without Firestore have no user data or production artwork.
            return FileResponse(_STATIC_DIR / "portal-icon-192.png")
        raise HTTPException(404)
    etag = f'"{row.sha256}"'
    headers = {"ETag": etag, "Cache-Control": "public, no-cache", "X-Content-Type-Options": "nosniff"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    if request.method == "HEAD":
        return Response(media_type="image/png", headers={**headers, "Content-Length": str(row.size)})
    return Response(avatars.read_png(catalog, row), media_type="image/png", headers=headers)


@debug_router.get("/portal-entry.json", include_in_schema=False)
def current_portal_entry() -> FileResponse:
    # This URL is outside the service worker's precached app directory.
    return FileResponse(_STATIC_DIR / "app/entry.json", headers={"Cache-Control": "no-store"})


@debug_router.api_route("/game/{game_id}", methods=["GET", "HEAD"])
def game_page(game_id: str, request: Request, platform: Platform) -> Response:
    if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", game_id) is None:
        raise HTTPException(404, "game not found")
    catalog = platform.game_catalog()
    entry = catalog.games_by_code.get(game_id) or catalog.games.get(game_id)
    if entry is None:
        # A new sitemap URL can precede the next carousel refresh.
        games = platform.current_public_games()
        entry = games.get(game_id) or next((g for g in games.values() if g.game_code == game_id), None)
    if entry is None:
        # The offline starter works before the first match has placed it in storage.
        if game_id == BUNDLED_GAME_ID:
            return FileResponse(_STATIC_DIR / "app/index.html",
                                headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
        raise HTTPException(404, "game not found")
    if entry.game_code and entry.game_code != game_id:
        path = public_pages.game_path(entry)
        if request.url.query:
            path += "?" + request.url.query
        return RedirectResponse(path, status_code=308)

    # The small catalog omits translations and rules. Read only this game's header.
    game = platform.get_game(entry.id, include_code=False)
    if game.deleted:
        raise HTTPException(404, "game not found")
    locale, head, content = public_pages.game_document(
        _site_origin(request), game, catalog, i18n.normalize_locale(request.query_params.get("lang")),
    )
    return _public_player_page(locale, head, content)


_PORTAL_LINK_ICON = "/static/portal-icon-512.png"


def _portal_link_page(
    request: Request, title: str, description: str, *, board_image_path: str | None = None,
    board_alt: str = "Public match board on BuildPlay", canonical: str | None = None,
) -> HTMLResponse:
    base_url = _public_base_url(request).rstrip("/")
    properties = {
        "og:title": title,
        "og:description": description,
        "og:type": "website",
        "og:site_name": "BuildPlay",
        "og:url": canonical or base_url + request.url.path,
        "og:image": base_url + (board_image_path or _PORTAL_LINK_ICON),
        "og:image:alt": board_alt if board_image_path else "BuildPlay logo",
    }
    if board_image_path:
        width, height = match_board_preview.SIZE
        properties.update({"og:image:type": "image/jpeg", "og:image:width": str(width),
                           "og:image:height": str(height)})
    tags = [f'<meta property="{key}" content="{html.escape(value)}">' for key, value in properties.items()]
    card = "summary_large_image" if board_image_path else "summary"
    tags.extend((
        f'<meta name="description" content="{html.escape(description)}">',
        f'<meta name="twitter:card" content="{card}">',
    ))
    document = (_STATIC_DIR / "app/index.html").read_text(encoding="utf-8")
    if canonical:
        tags.append(f'<link rel="canonical" href="{html.escape(canonical)}">')
        document = document.replace("<title>BuildPlay</title>", f"<title>{html.escape(title)}</title>", 1)
    document = document.replace("<head>", "<head>\n" + "\n".join(tags) + "\n", 1)
    return HTMLResponse(document, headers={"Cache-Control": "no-store"})


@debug_router.api_route("/puzzle/{game_id}/{version}/{day}/{source}", methods=["GET", "HEAD"])
def puzzle_page(request: Request, platform: Platform, game_id: str, version: int, day: str, source: int):
    game, puzzle = _pinned_puzzle(platform, game_id, version, day, source)
    description = f"Can you win in {puzzle['limit']} moves? Play the puzzle for {day}."
    if puzzle.get("goal"):
        locale = _page_locale(request)
        moves = i18n.interface_copy(locale).get("{count} moves", "{count} moves")
        description = puzzle["goal"]["text"][locale] + " · " + moves.replace("{count}", str(puzzle["limit"]))
    return _portal_link_page(
        request, f"{game.name} · {puzzle.get('title') or day} · Daily Puzzle on BuildPlay", description,
        board_image_path=puzzle["path"] + "/preview.jpg", board_alt="Daily puzzle starting board",
        canonical=_site_origin(request) + puzzle["path"],
    )


@debug_router.api_route("/puzzle/{game_id}/{version}/{day}/{source}/preview.jpg", methods=["GET", "HEAD"])
async def puzzle_image(request: Request, platform: Platform, game_id: str, version: int, day: str, source: int):
    game, puzzle = await run_in_threadpool(_pinned_puzzle, platform, game_id, version, day, source)
    spec = (game.import_package or {}).get("declarative_ui")
    if not isinstance(spec, dict):
        raise HTTPException(404)
    key = ("daily-puzzle", puzzle["path"])
    pressure = request.app.state.game_validation_rate.background_pressure

    def render():
        return match_board_preview.render_board(
            spec, key, lambda: daily_puzzle.board_message(puzzle), pressure,
        )

    try:
        image = await request.app.state.puzzle_previews.get(key, render)
    except match_board_preview.BoardPreviewUnavailable:
        raise HTTPException(503, headers={"Retry-After": "2", "Cache-Control": "no-store"})
    if not image:
        raise HTTPException(404)
    return Response(image if request.method != "HEAD" else b"", media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "Content-Length": str(len(image)),
                             "X-Content-Type-Options": "nosniff"})


@debug_router.api_route("/community/{game_code}", methods=["GET", "HEAD"], include_in_schema=False)
@debug_router.api_route("/community/{game_code}/{player_count}", methods=["GET", "HEAD"], include_in_schema=False)
def community_match_page(
    game_code: str, request: Request, platform: Platform, player_count: int | None = None,
) -> HTMLResponse:
    game, count = _community_game(platform, game_code, player_count)
    title = f"{game.name} Community Match on BuildPlay"
    if count != game.rules.community_player_counts[0]:
        title = f"{game.name} {count}-Player Community Match on BuildPlay"
    return _portal_link_page(
        request, title,
        f"Join the shared {count}-player game of {game.name} and play your next move with the community.",
        canonical=_site_origin(request) + public_community_paths(game)[count],
    )


@router.api_route("/tournament/{game_code}", methods=["GET", "HEAD"], include_in_schema=False)
def tournament_page(game_code: str, request: Request, platform: Platform) -> HTMLResponse:
    store = platform._store
    row = tournament.find(store, game_code) if getattr(store, "scalable", False) else None
    if row:
        name = row["name"]
    else:
        game = platform.get_game_by_code(game_code, backfill=True)
        if tournament.table_size(game) is None:
            raise HTTPException(404, "Tournament not available for this game")
        name = game.name
    return _portal_link_page(
        request, f"{name} Tournament on BuildPlay",
        f"See the rules, schedule and bracket for the {name} tournament on BuildPlay.",
        canonical=_site_origin(request) + "/tournament/" + quote(game_code, safe=""),
    )


@debug_router.get("/user/{code}")
def user_link(code: str, request: Request, platform: Platform) -> HTMLResponse:
    if re.fullmatch(r"[a-z]{4,}", code) is None:
        raise HTTPException(404, "user code not found")
    name = platform.chat_link_display_name(code)
    title = f"{name} invites you to chat on BuildPlay" if name else "Chat on BuildPlay"
    return _portal_link_page(request, title, "Open BuildPlay to start a chat.")


@debug_router.get("/i/{token}")
@debug_router.get("/invite/{token}")
def legacy_invitation_page(token: str) -> FileResponse:
    """Let the browser player handle older invitation links at their original URL."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
        raise HTTPException(404, "invite not found")
    return FileResponse(_STATIC_DIR / "app/index.html")


@debug_router.get("/match/{code}")
def match_invite_link(code: str, request: Request, platform: Platform) -> HTMLResponse:
    """Keep the invite path intact for browser routing and native app links."""
    if re.fullmatch(r"[a-z]+", code) is None:
        raise HTTPException(404, "invite not found")
    preview = platform.match_link_preview(code)
    if preview is None:
        return _portal_link_page(request, "Match link on BuildPlay", "Open BuildPlay to view this match.")
    image_path = f"/match/{code}/preview.jpg?v={preview.board_revision}" if preview.board_revision else None
    if not preview.can_join:
        return _portal_link_page(request, f"Watch {preview.game_name} on BuildPlay",
                                 "Open BuildPlay to view this match.", board_image_path=image_path)
    name = preview.inviter_name
    title = (f"{name} invites you to play {preview.game_name} on BuildPlay" if name
             else f"Join a game of {preview.game_name} on BuildPlay")
    return _portal_link_page(request, title, "Open BuildPlay to join this match.", board_image_path=image_path)


@debug_router.api_route("/match/{code}/preview.jpg", methods=["GET", "HEAD"])
def match_board_image(code: str, request: Request, platform: Platform) -> Response:
    if not re.fullmatch(r"[a-z]+", code) or (shared := platform.shared_match(code)) is None:
        raise HTTPException(404, "match not found")
    _, match = shared
    revision = platform.shared_board_revision(match)
    if revision is None:
        raise HTTPException(404, "match board not found")
    try:
        image = match_board_preview.board_image(
            platform, match, revision, request.app.state.game_validation_rate.background_pressure,
        )
    except match_board_preview.BoardPreviewUnavailable:
        # Keep the share card usable and let later crawls try the board again.
        return RedirectResponse(_PORTAL_LINK_ICON, headers={"Cache-Control": "no-store"})
    if image is None:
        raise HTTPException(404, "match board not found")
    headers = {"Cache-Control": "public, max-age=60", "X-Content-Type-Options": "nosniff"}
    if request.method == "HEAD":
        return Response(media_type="image/jpeg", headers={**headers, "Content-Length": str(len(image))})
    return Response(image, media_type="image/jpeg", headers=headers)


@debug_router.get("/.well-known/apple-app-site-association")
def apple_app_site_association() -> FileResponse:
    return FileResponse(_STATIC_DIR / "app-links/apple-app-site-association",
                        media_type="application/json", headers={"Cache-Control": "public, max-age=3600"})


@debug_router.get("/.well-known/assetlinks.json")
def android_asset_links() -> FileResponse:
    return FileResponse(_STATIC_DIR / "app-links/assetlinks.json",
                        media_type="application/json", headers={"Cache-Control": "public, max-age=3600"})


@debug_router.get("/static/portal.html")
@debug_router.get("/static/welcome.html")
def legacy_portal_entry() -> FileResponse:
    # Old bookmarks, invites and installed PWAs keep their URL and storage origin.
    return FileResponse(_STATIC_DIR / "app/index.html")


@debug_router.get("/portal-worker.js")
@debug_router.get("/static/portal-sw.js")
def shared_portal_worker() -> FileResponse:
    return FileResponse(_STATIC_DIR / "app/worker.js", media_type="text/javascript",
                        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


@debug_router.get("/static/portal.webmanifest")
def legacy_portal_manifest() -> FileResponse:
    return FileResponse(_STATIC_DIR / "app/manifest.webmanifest", media_type="application/manifest+json")


_PUBLIC_PAGES = {
    "support": ("support", "help", "call"),
    "terms": ("terms", "rules", "protect"),
    "child-safety": ("safety", "protect"),
    "game-index": ("index",),
}


@router.api_route("/support", methods=["GET", "HEAD"], include_in_schema=False)
@router.api_route("/terms", methods=["GET", "HEAD"], include_in_schema=False)
@router.api_route("/child-safety", methods=["GET", "HEAD"], include_in_schema=False)
@router.api_route("/game-index", methods=["GET", "HEAD"], include_in_schema=False)
def player_information(request: Request, platform: Platform) -> HTMLResponse:
    """Public, sign-in independent resources for players and store reviewers."""
    locale = _page_locale(request)
    direction = i18n.get_locale(locale).direction
    page = request.url.path.rsplit("/", 1)[-1]
    heading, *paragraphs = _PUBLIC_PAGES[page]

    def text(key: str) -> str:
        return html.escape(i18n.translate("ui.public." + key, locale))

    title = text(heading)
    base = _site_origin(request)
    page_title = "BuildPlay · " + i18n.translate("ui.public." + heading, locale)
    body = "".join(f"<p>{text(key)}</p>" for key in paragraphs)
    if page == "game-index":
        games = platform.current_public_games()
        description = i18n.translate("ui.home.purpose", locale)
        if locale == "en":
            page_title = "Online Board and Card Games – Game Directory | BuildPlay"
            description = (f"Browse {len(games)} games on BuildPlay. Find a game, read the rules, "
                           "and play online in your browser.")
        language = "" if locale == "en" else "?lang=" + locale
        for game in sorted(games.values(), key=lambda item: item.name.casefold()):
            link = html.escape(base + public_pages.game_path(game) + language)
            body += (f'<article dir="auto"><h2><a href="{link}">{html.escape(game.name)}</a></h2>'
                     f'<p>{html.escape(public_game_text(game, game.description))}</p><small>v{game.version}</small></article>')
    else:
        description = i18n.translate("ui.public." + paragraphs[0], locale)
        body += (f'<h2>{text("report")}</h2><p>{text("instructions")}</p>'
                 '<a dir="ltr" href="mailto:admin@buildplay.fun">admin@buildplay.fun</a>')
    links = {path: values[0] for path, values in _PUBLIC_PAGES.items()}
    links.update({"privacy": "privacy", "delete-account": "delete"})
    nav = "".join(f'<a href="/{path}?lang={locale}">{text(key)}</a>'
                  for path, key in links.items() if path != page)
    return HTMLResponse(f"""<!doctype html>
<html lang="{locale}" dir="{direction}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{public_pages.metadata(base + "/" + page, page_title, description)}
<style>
body{{margin:3rem auto;padding:0 1.2rem;max-width:42rem;font:18px/1.6 system-ui;
background:#10141f;color:#eef0f5;overflow-wrap:anywhere}}
a{{color:#c6f432;text-underline-offset:.2em}}h1,h2{{line-height:1.2}}h2{{font-size:1.25rem}}
nav,article{{border-top:1px solid #43506a;padding:1rem 0;margin-top:2rem}}
nav{{display:flex;flex-wrap:wrap;gap:1rem}}nav a{{color:#95daff}}
</style></head><body><a href="/">BuildPlay</a><main><h1>{title}</h1>{body}</main>
<nav>{nav}</nav></body></html>""", headers={
        "Content-Language": locale, "Vary": "Accept-Language, X-User-Id", "Cache-Control": "no-cache",
    })


@debug_router.api_route("/privacy", methods=["GET", "HEAD"])
def privacy() -> FileResponse:
    return FileResponse(_STATIC_DIR / "privacy.html")


@debug_router.get("/google0a476c9d4d6a02ef.html")
def google_site_verification() -> FileResponse:
    return FileResponse(_STATIC_DIR / "google0a476c9d4d6a02ef.html")


@debug_router.api_route("/delete-account", methods=["GET", "HEAD"])
def delete_account() -> FileResponse:
    return FileResponse(_STATIC_DIR / "delete-account.html")


@debug_router.get("/admin/game-input-metrics", dependencies=[AdminAccess])
def admin_game_input_metrics() -> list[dict[str, str | int]]:
    """Process-local counts of per-game JSON Schema input failures."""
    return game_input_metrics()


@debug_router.get("/admin/puzzles/requests", dependencies=[AdminAccess])
def puzzle_requests(platform: Platform, cursor: str | None = None):
    return puzzle_library.requests(platform, cursor)


@debug_router.post("/admin/puzzles/{game_id}/{version}/{batch}", dependencies=[AdminAccess])
def publish_puzzles(platform: Platform, game_id: str, version: int, batch: int, body: list[dict],
                    review: bool = False):
    platform.get_game(game_id, include_code=False)
    game = platform.get_game_version(game_id, version)
    try:
        if review:
            return puzzle_library.review(platform, game, batch)
        return puzzle_library.publish(platform, game, batch, body)
    except daily_puzzle.Busy:
        raise HTTPException(503, headers={"Retry-After": "1"})


@debug_router.get("/admin/stats", dependencies=[AdminAccess])
def admin_stats(platform: Platform) -> dict[str, JsonValue]:
    """Aggregate user, game and match counts for operations."""
    return platform.stats()


@debug_router.get("/admin/translations", dependencies=[AdminAccess])
def admin_list_translations(platform: Platform, locale: str | None = None) -> list[TranslationOut]:
    """Every remembered translation of games' texts (of one language), to review them."""
    return [TranslationOut.of(item) for item in platform.list_translations(locale)]


@debug_router.put("/admin/translations", dependencies=[AdminAccess])
def admin_set_translation(platform: Platform, body: TranslationSet) -> TranslationOut:
    """Writes the translation of a text, replacing the machine one for good."""
    return TranslationOut.of(
        platform.set_translation(locale=body.locale, source=body.source, text=body.text)
    )


@debug_router.delete(
    "/admin/translations/{locale}/{source_hash}",
    dependencies=[AdminAccess],
    status_code=HTTPStatus.NO_CONTENT,
)
def admin_delete_translation(platform: Platform, locale: str, source_hash: str) -> None:
    """Forgets a translation: the text is machine-translated again when next asked for."""
    platform.delete_translation(locale, source_hash)


@debug_router.get("/admin/monitoring", dependencies=[AdminAccess])
def admin_monitoring(request: Request) -> dict[str, JsonValue]:
    """What the monitor sees now: requests in flight, sign-ups in the last minute,
    memory, and the alert thresholds."""
    return request.app.state.monitor.snapshot()


@debug_router.post("/admin/alerts/test", dependencies=[AdminAccess])
def admin_test_alert(
    request: Request, tier: Literal["minor", "major"] = "minor"
) -> dict[str, JsonValue]:
    """Writes a test alert to the log, to check that it reaches the right people: a
    "minor" one should send an email, a "major" one should page. Nothing else happens."""
    observability.log_event(
        "alert_test",
        f"this is a test of a {tier} alert; nobody needs to act",
        level=logging.CRITICAL if tier == "major" else logging.WARNING,
        alert=tier,
        test=True,
    )
    return {"logged": "alert_test", "alert": tier, "request_id": request.state.request_id}


@debug_router.get("/admin/experiments", dependencies=[AdminAccess])
def admin_experiment_stats(platform: Platform) -> dict[str, JsonValue]:
    return platform.experiment_stats()


@debug_router.post(
    "/admin/experiments/campaign-links",
    dependencies=[AdminAccess],
    status_code=HTTPStatus.CREATED,
)
def admin_create_campaign_link(
    platform: Platform, request: Request, body: CampaignLinkCreate
) -> dict[str, JsonValue]:
    _, variant = platform.add_experiment_variant(
        experiment_id=CAMPAIGN_EXPERIMENT_ID,
        name=body.name,
        key=body.key,
        budget_usd=body.budget_usd,
    )
    base_url = (
        request.app.state.public_base_url.rstrip("/")
        or str(request.base_url).rstrip("/")
    )
    return {
        "variant_id": variant.id,
        "name": variant.name,
        "key": variant.key,
        "url": f"{base_url}/c/{variant.key}",
        "budget_usd": variant.budget_usd,
    }


@debug_router.patch(
    "/admin/experiments/campaign-links/{variant_id}",
    dependencies=[AdminAccess],
)
def admin_set_campaign_spend(
    platform: Platform, variant_id: str, body: CampaignSpendUpdate
) -> dict[str, JsonValue]:
    variant = platform.set_campaign_spend(
        variant_id=variant_id, spend_usd=body.spend_usd
    )
    return {
        "variant_id": variant.id,
        "name": variant.name,
        "budget_usd": variant.budget_usd,
        "spend_usd": variant.spend_usd,
    }


@debug_router.delete(
    "/admin/experiments/{experiment_id}/variants/{variant_id}",
    dependencies=[AdminAccess],
    status_code=HTTPStatus.NO_CONTENT,
)
def admin_delete_experiment_variant(
    platform: Platform, experiment_id: str, variant_id: str
) -> None:
    platform.delete_experiment_variant(
        experiment_id=experiment_id, variant_id=variant_id
    )


@debug_router.patch(
    "/admin/experiments/{experiment_id}",
    dependencies=[AdminAccess],
)
def admin_set_experiment_active(
    platform: Platform, experiment_id: str, body: ExperimentActiveUpdate
) -> dict[str, JsonValue]:
    experiment = platform.set_experiment_active(
        experiment_id=experiment_id, active=body.active
    )
    return {
        "id": experiment.id,
        "name": experiment.name,
        "kind": experiment.kind,
        "active": experiment.active,
    }


@debug_router.get("/admin/recruitment/{user_id}", dependencies=[AdminAccess])
def historical_recruitment(platform: Platform, user_id: str) -> dict:
    from game_platform.recruitment_history import record_node, inviter_chain
    with platform._lock:
        if (platform._store.get_analytics("recruitment_nodes", user_id) is None
                and platform._store.get_user(user_id) is None):
            raise HTTPException(HTTPStatus.NOT_FOUND, "user not found")
        node = record_node(platform._store, user_id)
        return {"user_id": user_id, "node": node,
                "inviter_chain": inviter_chain(platform._store, user_id)}


@debug_router.get("/admin/conversion-funnel/invites", dependencies=[AdminAccess])
def historical_invite_allocations(platform: Platform, owner_user_id: str | None = None,
                                  match_id: str | None = None,
                                  limit: int = 50, cursor: str | None = None) -> dict:
    filters = []
    if owner_user_id:
        filters.append(("owner_user_id", "==", owner_user_id))
    if match_id:
        filters.append(("match_id", "==", match_id))
    try:
        page = platform._store.page_analytics("invite_history", filters=filters, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise InvalidRequestError(str(exc)) from exc
    return {"items": page.items, "next_cursor": page.next_cursor}


@debug_router.get("/admin/conversion-funnel/events", dependencies=[AdminAccess])
def historical_conversion_events(platform: Platform, owner_user_id: str | None = None,
                                 match_id: str | None = None,
                                 limit: int = 50, cursor: str | None = None) -> dict:
    filters = []
    if owner_user_id:
        filters.append(("owner_user_id", "==", owner_user_id))
    if match_id:
        filters.append(("match_id", "==", match_id))
    try:
        page = platform._store.page_analytics("funnel_events", filters=filters, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise InvalidRequestError(str(exc)) from exc
    return {"items": page.items, "next_cursor": page.next_cursor}


@debug_router.get("/admin/feedback", dependencies=[AdminAccess])
def admin_feedback(
    platform: Platform,
    kind: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    status: str | None = None,
) -> dict[str, JsonValue]:
    """Users' feedback, newest first, and the targets with the most "problem" reports.
    Filters: kind (bug, suggestion, problem), target_type (user, game, match, platform)
    with an optional target_id, and status."""
    return platform.admin_feedback(
        kind=kind or None,
        target_type=target_type or None,
        target_id=target_id or None,
        status=status or None,
    )


@debug_router.get("/admin/game-votes", dependencies=[AdminAccess])
def admin_game_votes(platform: Platform) -> dict[str, JsonValue]:
    """Games with at least 5 votes, lowest share of 👍 first, with their vote counts."""
    return platform.admin_game_votes()


@debug_router.get("/admin/game-votes/{game_id}/comments", dependencies=[AdminAccess])
def admin_game_vote_comments(platform: Platform, game_id: str) -> dict[str, JsonValue]:
    """A game's latest 👎 comments (up to 50), newest first, with the player's name."""
    return platform.admin_game_vote_comments(game_id=game_id)


@debug_router.post("/admin/feedback/{feedback_id}/status", dependencies=[AdminAccess])
def admin_set_feedback_status(
    platform: Platform,
    feedback_id: str,
    body: FeedbackStatusChange,
    request: Request,
) -> dict[str, JsonValue]:
    """Change feedback status and record the local reviewer's optional audit name."""
    return platform.admin_set_feedback_status(
        feedback_id=feedback_id,
        status=body.status,
        changed_by=getattr(request.state, "automation_name", ""),
    )


@debug_router.delete(
    "/admin/users/{user_id}",
    dependencies=[AdminAccess],
    status_code=HTTPStatus.NO_CONTENT,
)
def admin_delete_user(platform: Platform, user_id: str) -> None:
    platform.admin_delete_user(user_id)


@debug_router.delete(
    "/admin/games/{game_id}",
    dependencies=[AdminAccess],
    status_code=HTTPStatus.NO_CONTENT,
)
def admin_delete_game(platform: Platform, game_id: str) -> None:
    platform.admin_delete_game(game_id)


@debug_router.delete(
    "/admin/matches/{match_id}",
    dependencies=[AdminAccess],
    status_code=HTTPStatus.NO_CONTENT,
)
def admin_delete_match(platform: Platform, match_id: str) -> None:
    platform.admin_delete_match(match_id)


def _error_body(request: Request, message: str) -> dict[str, object]:
    """`detail` is the message in the request's language, `code` names it in every
    language, and `params` holds the values the message mentions."""
    locale = getattr(request.state, "locale", i18n.DEFAULT_LOCALE)
    text, code, params = i18n.localize_error(message, locale)
    body: dict[str, object] = {"detail": text, "code": code}
    if params:
        body["params"] = params
    return body


async def _game_message_body(request: Request, exc: GameMessageError) -> dict[str, object]:
    """A text the game's server wrote: `detail` is translated through the game version's
    table when a template matches (as written otherwise), `code` is `game_message`, and
    `message_key` and `params` name the template and the values it captured."""
    locale = getattr(request.state, "locale", i18n.DEFAULT_LOCALE)
    platform = request.app.state.platform
    text = None
    if locale != i18n.DEFAULT_LOCALE and exc.template is not None:
        text = await run_in_threadpool(platform.translate_game_message, exc, locale)
    body: dict[str, object] = {"detail": text or str(exc), "code": "game_message"}
    if exc.key is not None:
        body["message_key"] = exc.key
        if exc.params:
            body["params"] = exc.params
    return body


async def _handle_platform_error(request: Request, exc: Exception) -> JSONResponse:
    status = next(
        (status for kind, status in _STATUS_OF_ERROR if isinstance(exc, kind)),
        HTTPStatus.INTERNAL_SERVER_ERROR,
    )
    if status in (408, 413, 414, 429, 507):
        limit_hit(f"platform_{int(status)}")
    if isinstance(exc, GameMessageError):
        return JSONResponse(status_code=status, content=await _game_message_body(request, exc))
    return JSONResponse(status_code=status, content=_error_body(request, str(exc)))


async def _handle_unexpected_exception(request: Request, exc: Exception) -> Response:
    """A bug: request logging retains diagnostics, with private evidence omitted.
    The caller gets only the request id to quote when reporting it."""
    request_id = getattr(request.state, "request_id", None)
    if _is_html_navigation(request):
        content = (
            ""
            if request.method == "HEAD"
            else _error_page_content(HTTPStatus.INTERNAL_SERVER_ERROR, _page_locale(request))
        )
        return HTMLResponse(
            content,
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            headers={
                "Cache-Control": "no-store",
                "Content-Language": _page_locale(request),
                "Vary": "Accept-Language, X-User-Id",
                **({"X-Request-Id": request_id} if request_id else {}),
            },
        )
    return JSONResponse(
        status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
        content={"detail": "internal server error", "code": "internal_error", "request_id": request_id},
        headers={"Cache-Control": "private, no-store", **({"X-Request-Id": request_id} if request_id else {})},
    )


async def _handle_http_exception(request: Request, exc: Exception) -> Response:
    """Like Starlette's default handler, but with a localized `detail` and a `code`."""
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code in {HTTPStatus.NO_CONTENT, HTTPStatus.NOT_MODIFIED}:
        return Response(status_code=exc.status_code, headers=exc.headers)
    if exc.status_code in (408, 413, 414, 429, 507) and not getattr(exc, "limit_logged", False):
        limit_hit(f"endpoint_{int(exc.status_code)}")
    detail = exc.detail
    body = _error_body(request, detail) if isinstance(detail, str) else {"detail": detail}
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


def _is_html_navigation(request: Request) -> bool:
    """Only turn errors into pages when the caller asked to navigate to a page.

    App API calls use the default */* or application/json Accept header and keep
    their structured responses. Direct browser navigation asks for text/html.
    """
    accept = request.headers.get("accept", "").lower()
    return request.method in {"GET", "HEAD"} and (
        "text/html" in accept or request.headers.get("sec-fetch-dest") == "document"
    )


# Keep operational and app-link responses machine readable during navigation.
_RAW_PATHS: Final = frozenset({
    "/health",
    "/.well-known/apple-app-site-association",
    "/.well-known/assetlinks.json",
})


def _wants_raw_reply(request: Request) -> bool:
    """True for the operational routes, and for any address with ?raw=1."""
    path = request.url.path
    return (
        path in _RAW_PATHS
        or path.startswith("/admin/")
        or request.query_params.get("raw") == "1"
    )


def _page_locale(request: Request) -> str:
    """The language of a page the server builds: the one the request negotiated, else
    (when the error happened before that ran) the browser's own preference."""
    locale = getattr(request.state, "locale", None)
    if locale:
        return str(locale)
    return i18n.negotiate(
        explicit=request.query_params.get("lang"),
        saved=None,
        accept_language=request.headers.get("accept-language"),
    )


def _error_page_content(status_code: int, locale: str = i18n.DEFAULT_LOCALE) -> str:
    """The branded error page, written in [locale]."""

    def text(key: str, /, **params: object) -> str:
        return i18n.translate(key, locale, **params)

    if status_code == HTTPStatus.NOT_FOUND:
        kind = "not_found"
    elif status_code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
        kind = "denied"
    elif status_code == HTTPStatus.SERVICE_UNAVAILABLE:
        kind = "unavailable"
    else:
        kind = "error"
    title = text(f"ui.error_page.title_{kind}")
    message = text(f"ui.error_page.message_{kind}")
    label = text(f"ui.error_page.label_{kind}", code=status_code)
    direction = i18n.get_locale(locale).direction
    app_name = text("ui.app_name")
    from game_platform.site_pages import reporting_markup
    reporting = reporting_markup().decode()

    return f"""<!doctype html>
<html lang="{locale}" dir="{direction}">
  <head>
    {reporting}
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta name="theme-color" content="#10131d" />
    <title>{html.escape(label)} · {html.escape(app_name)}</title>
    <link rel="stylesheet" href="/static/error.css?v=2" />
  </head>
  <body class="error-page-body">
    <header class="topbar error-topbar">
      <a class="app-home-link" href="/portal" aria-label="{html.escape(text("ui.portal.home_aria"))}">
        <span class="app-brand-mark" aria-hidden="true">✳</span>
        <h1>{html.escape(app_name)}</h1>
      </a>
      <nav aria-label="{html.escape(app_name)}">
        <a href="/portal" aria-current="page">{html.escape(text("ui.error_page.play_games"))}</a>
      </nav>
      <span class="spacer"></span>
    </header>
    <main class="error-main">
      <section class="error-card" aria-labelledby="error-title">
        <div class="error-art" aria-hidden="true">
          <span class="error-orbit error-orbit-one"></span>
          <span class="error-orbit error-orbit-two"></span>
          <span class="error-spark error-spark-one">✦</span>
          <span class="error-spark error-spark-two">✧</span>
          <span class="error-game-mark">✳</span>
          <span class="error-code">{status_code}</span>
        </div>
        <p class="error-eyebrow">{html.escape(label)}</p>
        <h2 id="error-title">{html.escape(title)}</h2>
        <p class="error-message">{html.escape(message)}</p>
        <a class="error-home-button" href="/portal">{html.escape(text("ui.error_page.back"))} <span aria-hidden="true">{"←" if direction == "rtl" else "→"}</span></a>
        <p class="error-footnote">{html.escape(text("ui.error_page.footnote"))}</p>
      </section>
    </main>
  </body>
</html>"""


class _BrowserNavigationMiddleware:
    """Only browser navigations need the response stream used to render branded pages."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.browser = BaseHTTPMiddleware(app, dispatch=_branded_browser_responses)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and _is_html_navigation(Request(scope)):
            await self.browser(scope, receive, send)
        else:
            await self.app(scope, receive, send)


async def _branded_browser_responses(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Show a friendly HTML page instead of raw response data during navigation."""
    response = await call_next(request)
    if _wants_raw_reply(request):
        return response

    content_type = response.headers.get("content-type", "").lower()
    headers = {
        key: value
        for key, value in response.headers.items()
        if key.lower() in {"www-authenticate", "x-request-id", "retry-after"}
    }
    if response.status_code >= 400:
        headers["Cache-Control"] = "no-store"
        locale = _page_locale(request)
        headers["Content-Language"] = locale
        headers["Vary"] = "Accept-Language, X-User-Id"
        content = "" if request.method == "HEAD" else _error_page_content(
            response.status_code, locale)
        return HTMLResponse(content, status_code=response.status_code, headers=headers)

    # JSON routes are for the app's fetch calls, not standalone web pages. When
    # somebody opens one in the address bar, send them to the playable portal.
    if "json" in content_type:
        return RedirectResponse(
            "/portal",
            status_code=HTTPStatus.SEE_OTHER,
            headers={"Cache-Control": "no-store"},
        )
    return response


async def _choose_locale(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Start with public preferences. Authentication can supply a saved locale."""
    request.state.locale = i18n.negotiate(
        explicit=request.query_params.get("lang"),
        saved="",
        accept_language=request.headers.get("accept-language"),
    )
    if "x-web-visit-source" in request.headers:
        request.state.web_visit_headers = {
            key: request.headers[key] for key in ("x-web-visit-source", "x-web-placement", "sec-fetch-site", "user-agent")
            if key in request.headers
        }
    token = portal_analytics.request_state.set(request.state)
    try:
        response = await call_next(request)
    finally:
        portal_analytics.request_state.reset(token)
    if response.headers.get("content-type", "").startswith("application/json"):
        response.headers["Content-Language"] = request.state.locale
        if 200 <= response.status_code < 300:
            caller = getattr(request.state, "metrics_user_id", None)
            credited = getattr(request.state, "token_credits", {}).get(caller)
            if credited:
                amount, total = credited
                response.headers["X-BuildPlay-Tokens-Credited"] = str(amount)
                response.headers["X-BuildPlay-Token-Credit-Total"] = str(total)
        # GZip/CORS read a single Vary field when extending it. Consolidate
        # existing fields so they cannot discard the language/cache identity.
        response.headers["Vary"] = ", ".join(
            [*response.headers.getlist("vary"), "Accept-Language, X-User-Id"]
        )
    return response


class _PrivateResponseCacheMiddleware:
    """Prevent HTTP caches from retaining credentials, private views and admin data."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        headers = {name.lower() for name, _ in scope.get("headers", ())}
        sensitive = bool(headers & {b"x-user-id", b"x-user-password", b"x-game-secret", b"authorization"}) or (
            path == "/users" and scope["method"] == "POST"
            or (path == "/games" or path.startswith("/games/"))
            and scope["method"] not in ("GET", "HEAD", "OPTIONS")
            or path == "/batch"
            or any(path == prefix or path.startswith(prefix + "/")
                   for prefix in (
                       "/api/clubs", "/auth", "/matches", "/v2/matches", "/admin", "/v2/admin",
                       "/feedback", "/invites", "/game-test", "/game-server-bugs",
                       "/bug-reports", "/me", "/messenger", "/users/me", "/v2/users/me",
                   ))
        )

        async def send_private(message: Message) -> None:
            if sensitive and message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "private, no-store"
            await send(message)

        await self.app(scope, receive, send_private)


class _VersionedStaticCacheMiddleware:
    """Immutable caching for versioned static files.

    Portal bundles carry a fingerprint in their filename. Other scripts and
    styles use ?v= in their URL. Unversioned static files keep the default
    revalidation behaviour (see [_revalidate_pages]).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/static/"):
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        fingerprinted_script = path.startswith(ENTRY_PREFIX) and HASHED_SCRIPT.fullmatch(
            path.removeprefix(ENTRY_PREFIX)
        ) is not None
        if not fingerprinted_script and b"v=" not in scope.get("query_string", b""):
            await self.app(scope, receive, send)
            return

        async def send_immutable(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                content_type = headers.get("content-type", "").lower()
                # Admin HTML may have a version query too. It must reauthorize
                # every visit instead of being reused as an immutable asset.
                if fingerprinted_script:
                    if message["status"] == HTTPStatus.NOT_MODIFIED or (
                        message["status"] == HTTPStatus.OK and content_type.startswith("text/javascript")
                    ):
                        headers["Cache-Control"] = "public, max-age=31536000, immutable"
                elif not content_type.startswith("text/html") and not path.endswith(".html"):
                    headers["Cache-Control"] = "public, max-age=31536000, immutable"
            await send(message)

        await self.app(scope, receive, send_immutable)


async def _revalidate_pages(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Makes browsers check for newer pages and scripts on every load. Otherwise they
    may keep using a cached old script with a new page, which breaks it."""
    response = await call_next(request)
    endpoint = request.scope.get("endpoint")
    if endpoint in (user_link, match_invite_link) and response.status_code == HTTPStatus.OK:
        return response
    if endpoint in (match_board_image, puzzle_image, puzzle_page):
        return response
    if request.url.path.startswith("/v2/offline-copy/") or endpoint is avatar_png:
        # These routes explicitly set their caching policy by content digest.
        return response
    if (request.method == "GET" and endpoint is get_game_cover
            and response.status_code in (HTTPStatus.OK, HTTPStatus.NOT_MODIFIED)):
        # The cover endpoint explicitly chooses public caching or private
        # no-store after checking visibility. Other game data stays private.
        return response
    if request.url.path.startswith(("/games/", "/legacy/", "/matches/", "/users/me/", "/daily-puzzles/")):
        response.headers["Cache-Control"] = "private, no-store"
    elif request.method == "GET" and not response.headers.get(
        "content-type", ""
    ).startswith("application/json"):
        response.headers["Cache-Control"] = "no-cache"
        # FileResponse already sends an ETag (mtime+size) but never answers
        # 304 itself: return one here so an unchanged page costs no body.
        # Network navigations (including first visits outside service worker
        # control) can revalidate the file without downloading it again.
        etag = response.headers.get("etag")
        if etag and request.headers.get("if-none-match") == etag:
            return Response(
                status_code=HTTPStatus.NOT_MODIFIED,
                headers={"ETag": etag, "Cache-Control": "no-cache"},
            )
    return response


class _PortalStaticFiles(StaticFiles):
    """Prefer the selected release. Only hashed Expo assets can fall back."""

    def __init__(self, directory: Path, archive: Path | None):
        super().__init__(directory=directory, follow_symlink=True)
        self.archive = archive

    def lookup_path(self, path: str):
        result = super().lookup_path(path)
        if result[1] is not None or self.archive is None:
            return result
        relative = path.removeprefix("app/")
        if relative != path and is_archivable_asset(relative):
            asset = self.archive / relative
            try:
                if asset.resolve(strict=True) == asset:
                    return str(asset), asset.stat()
            except (FileNotFoundError, NotADirectoryError):
                pass
        return result


def create_app(
    platform: GamePlatform | None = None,
    *,
    debug_tools: bool = True,
    portal_asset_archive: Path | None = None,
    automation_port: int | None = None,
    resource_limits: bool = False,
    master_password: str = "",
    auth_config: AuthConfig | None = None,
    bug_report_config: BugReportConfig | None = None,
    push_config: PushConfig | None = None,
    sms_sender: CodeSender | None = None,
    voice_sender: CodeSender | None = None,
    verify_client: TwilioVerifyClient | None = None,
    email_sender: CodeSender | None = None,
    cors_allow_origins: Sequence[str] = ("*",),
    public_base_url: str = "",
    browser_audit_enabled: bool = False,
    pointer_audit_enabled: bool = False,
    game_builder_codex_user: str = "",
    game_builder_api_key: str | None = None,
    game_builder_credit_monitor=None,
    game_builder_origin: str = "",
    agent_usage=None,
    monitor: observability.Monitor | None = None,
) -> FastAPI:
    """[debug_tools] serves the Portal and operational APIs. Privileged
    operations require direct loopback and the master password.
    Game authoring only requires direct loopback.

    [cors_allow_origins] are the origins whose pages may call the API from a browser;
    empty adds no CORS headers, for when a reverse proxy already adds them (two
    `Access-Control-Allow-Origin` headers make browsers reject the response).

    [public_base_url] is where invite links point; empty uses the
    address each request came to.

    [monitor] counts requests and raises alerts (see docs/monitoring.md); every request
    is also given an id (the X-Request-Id header) and logged when it is slow or fails."""
    # Windows registry associations can otherwise break service-worker loading.
    mimetypes.init()
    mimetypes.add_type("text/javascript", ".js")
    app = FastAPI(title="BuildPlay", openapi_url=None, docs_url=None, redoc_url=None)
    # One authoring request and one public probe can validate concurrently.
    app.state.import_slots = threading.BoundedSemaphore(2)
    app.state.platform = platform if platform is not None else GamePlatform()
    app.state.automation_port = automation_port
    app.state.automation_digest = (
        hashlib.sha256(f"Bearer {master_password}".encode()).digest() if master_password.strip() else None
    )
    app.state.browser_audit_enabled = browser_audit_enabled
    app.state.pointer_audit_enabled = pointer_audit_enabled
    monitor = monitor if monitor is not None else observability.Monitor()
    app.state.monitor = monitor
    app.state.game_validation_rate = GameValidationRate(monitor.cpu_usage, monitor.background_cpu_pressure)
    app.state.puzzle_previews = match_board_preview.PuzzlePreviewQueue()
    observability.set_current(monitor)
    app.state.public_base_url = public_base_url
    app.state.started_at = time.monotonic()
    app.state.analytics = portal_analytics.Analytics(load_web_funnel=lambda start, end, now: web_funnel.report(
        app.state.platform._store, start, end, now))
    app.state.platform._store.acquisition = app.state.analytics.acquisition
    app.state.auth_config = auth_config if auth_config is not None else AuthConfig()
    app.state.platform._apple_oauth_config = app.state.auth_config.oauth.get("apple")
    app.state.bug_report_config = bug_report_config if bug_report_config is not None else BugReportConfig()
    from game_platform import live_updates
    live_updates.install(app)
    app.state.push_config = push_config if push_config is not None else PushConfig()
    app.state.sms_sender = sms_sender if sms_sender is not None else LogSender()
    app.state.voice_sender = voice_sender if voice_sender is not None else LogSender()
    app.state.verify_client = verify_client
    app.state.email_sender = email_sender if email_sender is not None else LogSender()
    app.state.oauth_state_store = OAuthStateStore()
    app.state.magic_link_store = MagicLinkStore()
    from game_platform.agent_import import make_router as make_import_router
    app.include_router(make_import_router(_get_platform, _require_local))
    from game_platform.declarative_ui import make_router as make_declarative_router
    app.include_router(make_declarative_router(_get_caller_id_or_anonymous))
    from game_platform.game_traces import make_router as make_game_test_router
    app.include_router(make_game_test_router(_get_platform, _require_local))
    from game_platform.game_browser_audit import make_router as make_browser_audit_router
    app.include_router(make_browser_audit_router(_get_platform, _require_local))
    from game_platform.game_proposals import make_router as make_proposals_router
    app.include_router(make_proposals_router(_get_platform, _require_admin_automation))
    from game_platform.bug_reports import make_router as make_bug_reports_router
    app.include_router(make_bug_reports_router(
        _get_platform, _require_admin_automation, _get_caller_id_or_anonymous))
    from game_platform.safety_reports import install as install_safety_reports
    install_safety_reports(app)
    from game_platform.game_builder import install as install_game_builder
    install_game_builder(app, codex_user=game_builder_codex_user, origin=game_builder_origin,
                         api_key=game_builder_api_key, credit_monitor=game_builder_credit_monitor,
                         usage=agent_usage)
    app.state.platform._tournament_review_key = game_builder_api_key
    from game_platform.personal_agent import install as install_personal_agent
    install_personal_agent(app, game_builder_codex_user, api_key=game_builder_api_key,
                           credit_monitor=game_builder_credit_monitor, usage=agent_usage)
    if agent_usage is not None:
        from game_platform.feedback_agent_model import install as install_feedback_model
        install_feedback_model(app, agent_usage, game_builder_api_key, game_builder_credit_monitor,
                               _require_local, _require_admin_automation)

        @app.post("/admin/agent-usage/{user_id}/verification")
        def reclassify_feedback_verification(
            user_id: str, admin: AdminAutomation,
            month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
            report: Annotated[str, Query(pattern=r"^[0-9a-f]{32}$")],
            call_ids: list[str],
        ):
            try:
                return agent_usage.reclassify_verification(user_id, month, report, call_ids)
            except ValueError as exc:
                raise HTTPException(400, "Invalid verification batch") from exc

        @app.get("/admin/agent-usage/{user_id}")
        def inspect_agent_usage(
            user_id: str, admin: AdminAutomation, response: Response,
            month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")] = None,
            limit: Annotated[int, Query(ge=1, le=100)] = 50,
            cursor: Annotated[str | None, Query(max_length=512)] = None,
        ):
            response.headers["Cache-Control"] = "private, no-store"
            try:
                return agent_usage.inspect(user_id, month, limit, cursor)
            except ValueError as exc:
                raise HTTPException(400, "Invalid usage cursor") from exc
    app.include_router(router)
    from game_platform.scaling_api import install as install_scaling_api
    install_scaling_api(app)
    from game_platform.messenger import install as install_messenger
    install_messenger(app)
    app.include_router(auth_router)
    from game_platform.app_auth import make_router as make_app_auth_router
    app.include_router(make_app_auth_router(_get_platform, _get_caller_id))
    from game_platform.browser_session import router as browser_session_router
    app.include_router(browser_session_router)
    app.include_router(i18n_router)
    app.include_router(push_router)
    app.add_middleware(refresh_versions.RefreshVersions)
    app.middleware("http")(_choose_locale)
    if debug_tools:
        app.include_router(debug_router)
        app.include_router(club_auth_router, include_in_schema=False)
        from game_platform.club_invitations import make_router as make_club_invitations
        app.include_router(make_club_invitations(_get_platform, _require_admin_automation, _site_origin),
                           include_in_schema=False)
        from game_platform.clubs import make_router as make_club_router
        app.include_router(make_club_router(_get_platform, _get_authenticated_user, _get_caller_id_or_none, _site_origin),
                           include_in_schema=False)
        # Build environments may symlink the packaged files.
        static_files = _PortalStaticFiles(_STATIC_DIR, portal_asset_archive)
        app.mount("/static", static_files, name="static")
        app.middleware("http")(_revalidate_pages)
    app.add_middleware(_BrowserNavigationMiddleware)
    from game_platform.site_pages import SitePagesMiddleware
    app.add_middleware(SitePagesMiddleware)
    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Validation inputs may include entire uploads, credentials or malformed
        # bytes. Keep field locations and actionable validation messages only.
        errors = []
        if len(exc.errors()) > 32:
            limit_hit("validation_error_count")
        if any(e.get("type") in {"too_long", "string_too_long", "bytes_too_long"} for e in exc.errors()):
            limit_hit("validation_size")
        for error in exc.errors()[:32]:
            loc = [part if isinstance(part, int) else str(part)[:128] for part in error.get("loc", ())[:16]]
            errors.append({"loc": loc, "msg": str(error.get("msg", "Invalid input"))[:512],
                           "type": error.get("type", "value_error"), "input": "<redacted>"})
        return Response(json.dumps({"detail": errors}), status_code=422, media_type="application/json")

    app.add_exception_handler(PlatformError, _handle_platform_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected_exception)
    # Added after the other middleware, so it wraps and times them.
    app.add_middleware(observability.RequestLogMiddleware, monitor=lambda: monitor)
    # Compression and static caching wrap the logged response on its way
    # out, so the request log above keeps recording readable bodies at
    # their full size while browsers receive gzipped bytes and may keep
    # versioned static files without revalidating them. (The locale
    # middleware streams responses without a content length, so every
    # response a client accepts gzip for is compressed; a small body
    # grows by a few bytes of gzip framing, which the large payloads —
    # game lists, match lists, the portal script — repay many times over.)
    app.add_middleware(_VersionedStaticCacheMiddleware)
    app.add_middleware(GZipMiddleware, compresslevel=6)
    app.add_middleware(_PrivateResponseCacheMiddleware)
    if resource_limits:
        app.add_middleware(RequestLimits, trusted=_is_local_automation,
                           gameplay_pressure=app.state.game_validation_rate.note_gameplay_pressure,
                           monitor=monitor)
    # Allow REST API requests from other domains (browser cross-origin requests).
    # Player APIs authenticate with explicit headers.
    if cors_allow_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_allow_origins),
            expose_headers=["X-BuildPlay-Tokens-Credited", "X-BuildPlay-Token-Credit-Total",
                            "X-BuildPlay-Busy", "Retry-After", "X-BuildPlay-Retry-Receipt",
                            refresh_versions.VERSION, refresh_versions.CLOCK],
            allow_methods=["*"],
            allow_headers=["*"],
        )
    return app
