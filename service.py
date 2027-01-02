"""Business rules of the game platform, independent of HTTP.

Every public method takes the caller's user id (already authenticated) where identity
matters, and raises a subclass of [PlatformError] when a request can't be honored.
"""

import collections
from game_platform.move_history import append_move, history_prefix
from game_platform import achievements, conversion_funnel, engagement, ratings, recruitment_history
from game_platform import web_funnel
import datetime as dt
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from functools import cache
from typing import Any, Final, Literal, cast
from urllib.parse import parse_qs, urlsplit

from pydantic import JsonValue

from game_platform.game_catalog import GameCatalog, public_game_text
from game_platform.read_cache import paced_rows, pause_refresh
from game_platform.paging import Page, decode_cursor, encode_cursor, page_size

import logging

from game_platform import daily_seed, game_messages, game_text, i18n, observability
from game_platform import avatars, live_updates, portal_analytics, user_entity_index
from game_platform.avatars import user_avatar, STORE_AVATARS, computer_avatar
from game_platform import core_rewards, leaderboards
from game_platform.game_codes import GameCodeTaken, InvalidGameCode, is_valid_game_code
from game_platform.cosmetics import Cosmetic, display_picture, find_cosmetic, merged_cosmetics, public_appearance
from game_platform.match_timing import MatchTiming
from game_platform.models import (
    PHONE_IDENTIFIER,
    merge_sharing_consents,
    merge_user_notifications,
    USER_NOTIFICATION_LIMIT,
    Experiment,
    ExperimentEvent,
    ExperimentEventKind,
    ExperimentVariant,
    Game,
    GameRules,
    GameTestSeeds,
    GameVersionError,
    Invite,
    InviteAcceptance,
    LinkedAccount,
    LinkedAccountKind,
    Match,
    MatchKind,
    MatchReaction,
    Feedback,
    MatchStatus,
    Move,
    SeatTimeout,
    Seat,
    Translation,
    TokenMovement,
    TokenMovementReason,
    PlayerStats,
    PerGameStats,
    DailyChallengeProgress,
    DailySeedAttempt,
    DailySeedDay,
    DailySeedResult,
    DailySeedStreak,
    User,
    UserNotification,
    WebPushSubscription,
    GameVote,
    GameVoteTotals,
)
from game_platform.game_logic import (
    TIME_LIMIT_SECONDS,
    GameLogic,
    GameLogicError,
    GameLogicTimeout,
    InvalidMoveError,
)
from game_platform.game_testing import (
    GameTestReport,
    test_server_code,
)
from game_platform.push import LogPushNotifier, PushMessage, PushNotifier
from game_platform.store import InMemoryStore, Store, transfer_game_vote
from game_platform import translation as translation_module
from game_platform.translation import Translator, TranslationService


@dataclass(frozen=True, kw_only=True)
class InviteView:
    """What an invite link shows to whoever opens it."""

    invite: Invite
    match: Match
    game_name: str
    inviter: User | None
    # Why the invite can't seat anyone new (an English error message), or None.
    problem: str | None


@dataclass(frozen=True, kw_only=True)
class MatchLinkPreview:
    game_name: str
    inviter_name: str | None
    can_join: bool
    board_revision: str | None


@dataclass(frozen=True, kw_only=True)
class GameStrings:
    """A game version's texts in one language (see game_text.py and translation.py)."""

    game_id: str
    game_version: int
    locale: str
    # "source" (the language wanted needs no translation), "translated", "partial" or
    # "unavailable" (no translator, or it failed): see translation.Translated.
    status: str
    name: str
    description: str
    # The game's string table with each text in [locale] where there is a translation, and
    # as the game wrote it where there is not. Empty when the game has no table.
    strings: dict[str, str]
    # Whether the game has a string table (a game without one shows only its own texts).
    translatable: bool
    # Why the game may translate badly (game_text.lint), in plain words.
    warnings: list[str]


@dataclass(frozen=True, kw_only=True)
class BundleGame:
    """One published game's texts in a [TranslationBundle]."""

    version: int
    name: str
    description: str
    # "source", "translated", "partial" or "unavailable", for this game's texts alone.
    status: str
    # Whether the game has a string table; [strings] is empty if not.
    translatable: bool
    strings: dict[str, str]


@dataclass(frozen=True, kw_only=True)
class TranslationBundle:
    """Everything a portal needs to show games in one language, in one piece."""

    locale: str
    # "source", "translated", "partial" or "unavailable", for all the texts together.
    status: str
    games: dict[str, BundleGame]


@dataclass(frozen=True, kw_only=True)
class AllData:
    users: list[User]
    # Every version of every game, including deleted games.
    game_versions: list[Game]
    matches: list[Match]
    # Server-code failures recorded on game versions (v2 Game API), admin-only.
    game_version_errors: list[GameVersionError] = ()
    # Failed random-walk test seeds per game (v2 Game API), admin-only.
    game_test_seeds: list[GameTestSeeds] = ()


BUNDLED_GAME_ID = "bundled-tictactoe"


class PlatformError(Exception):
    pass


class UnauthorizedError(PlatformError):
    """The caller did not identify itself as a known user."""


class AccountDeletionInProgressError(UnauthorizedError):
    """An authenticated account is frozen while its deletion is purged."""


class ForbiddenError(PlatformError):
    """The caller is known but not allowed to do this."""


class NotFoundError(PlatformError):
    pass


class InvalidRequestError(PlatformError):
    """The request's values don't make sense for the resource it targets."""


class GameExecutionError(PlatformError):
    """A game's server code failed or produced an invalid result."""


class NoDailyChallenge(InvalidRequestError):
    """The published catalog currently has no game for a ranked challenge."""


class GameMessageError(InvalidRequestError):
    """A text the game's own server code wrote (the reason of an InvalidMove): answered 400
    like InvalidRequestError, and translated for the viewer through the game version's string
    table (see game_messages.py). [key] and [params] are set when a template of the table
    matches the text; [template] is that template in English."""

    def __init__(
        self,
        message: str,
        *,
        game_id: str,
        game_version: int,
        key: str | None = None,
        template: str | None = None,
        params: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.game_id = game_id
        self.game_version = game_version
        self.key = key
        self.template = template
        self.params = params or {}


class ConflictError(PlatformError):
    """The resource's current state doesn't allow this transition."""


class VerificationCapacityError(ConflictError):
    """The site-wide hourly login-code allowance is exhausted."""

    def __init__(self) -> None:
        super().__init__("too many codes requested; try again later")


class TooManyRequestsError(PlatformError):
    """The caller did this too often; trying again later works."""


class StorageUnavailableError(PlatformError):
    """A storage dependency needs recovery before this operation can proceed."""


# Match String.trim() in Portal's playerLink. Python's default strip keeps
# U+FEFF and removes extra controls such as U+0085.
_PORTAL_TRIM_CHARS: Final = (
    " \t\n\v\f\r\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
    "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)


# In-match reactions: the character emote a player may send during a match,
# the cooldown between one player's sends in the same match, and how long a
# reaction stays visible to the other players' match poll. Reactions are
# transient by design and are never stored in match history. The emotes are
# the site's puppy character in different expressions (laugh, cheer, wow,
# love, cool, good game), drawn as SVG on the client; the server only
# carries the emote id.
ANIMAL_REACTIONS = ("🐶", "🐱", "🐰", "🦊", "🐼", "🐯")
REACTION_EMOTES: tuple[str, ...] = ("laugh", "cheer", "wow", "love", "cool", "gg")
REACTION_COOLDOWN_SECONDS = 3
REACTION_TTL_SECONDS = 10


# Feedback: the text's length after trimming, and how many messages one person can
# send in a rolling 24 hours (sending the same kind of feedback on the same target
# again within 24 hours updates it instead), and how many the admin listing shows.
# Computer-move chains hold the platform lock while they run. A chain may
# spend at most this long per run (after a minimum burst of actions, so
# short chains still finish synchronously) before it continues on a timer.
_CHAIN_TIME_BUDGET_SECONDS: Final = 0.25
_CHAIN_MIN_ACTIONS_PER_RUN: Final = 64
# A chain killed by a game-call timeout is re-armed this many times (with
# this delay) before the platform gives up on it until the next trigger.
_CHAIN_TIMEOUT_RETRY_LIMIT: Final = 3
_CHAIN_TIMEOUT_RETRY_DELAY_SECONDS: Final = 5.0

FEEDBACK_TEXT_MIN: Final = 5
FEEDBACK_TEXT_MAX: Final = 1000
FEEDBACK_PER_DAY: Final = 20
FEEDBACK_WINDOW: Final = dt.timedelta(hours=24)
FEEDBACK_ADMIN_LIMIT: Final = 200
FEEDBACK_KINDS: Final = ("bug", "suggestion", "problem")
FEEDBACK_TARGET_TYPES: Final = ("user", "game", "match", "platform")
FEEDBACK_STATUSES: Final = ("open", "reviewed", "dismissed")
# The name recorded for an admin who typed none in the login box.
FEEDBACK_ADMIN_NAME: Final = "admin"
GAME_VOTE_KINDS: Final = ("up", "down")
GAME_VOTE_COMMENT_MAX: Final = 500
# A game's rating is shown (and listed for admins) once it has this many votes.
GAME_VOTE_MIN_SHOWN: Final = 5
GAME_VOTE_ADMIN_COMMENTS: Final = 50
# At most this many games per GET /games/ratings (a page of game cards).
GAME_RATINGS_MAX_IDS: Final = 100


@dataclass(frozen=True, kw_only=True)
class RecentFeedback:
    """One of a person's feedback messages in the last 24 hours: enough to apply the
    daily limit and to find a repeat, without loading the message itself."""

    id: str
    target_type: str
    target_id: str
    kind: str
    created_at: dt.datetime


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _new_id() -> str:
    return str(uuid.uuid4())


def _new_seed() -> int:
    return secrets.randbits(256)


def _new_password() -> str:
    return secrets.token_urlsafe(16)


def _new_invite_token() -> str:
    return "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(INVITE_CODE_LENGTH))


INVITE_CODE_LENGTH: Final = 4
INVITE_ATTEMPTS_PER_LENGTH: Final = 5

# The portal themes a user can pick in their account settings; "" is the
# default theme. The portal maps each key to a palette (see
# frontends/portal/src/ui/theme.ts); the server only stores the choice.
THEME_KEYS: Final = ("", "gamenight", "fun")

def _new_verification_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


# Speed matches: the allowed seconds per move (1, 3 or 10 minutes). None is a regular
# match with no clock. Kept as a list so more choices can be added later.
SPEED_TURN_SECONDS: Final = (60, 180, 600)

# playerLeft calls get a longer time budget than other game functions:
# a playerLeft may price its payout with ctx.estimateWinChance, whose
# Monte-Carlo walks take about a second.
PLAYER_LEFT_TIME_LIMIT_SECONDS: Final = 2.0
HARD_MOVE_BUDGET_MS: Final = 4000

# How many failed random-walk test seeds are kept per game and replayed
# first on the next test run (regression seeds, Phase 5).
MAX_STORED_TEST_SEEDS: Final = 20
CAMPAIGN_EXPERIMENT_ID: Final = "ad-campaigns"
RETURNING_WINDOW: Final = dt.timedelta(days=7)
PILOT_CAMPAIGNS: Final = (
    ExperimentVariant(
        id="campaign-pilot-a",
        name="Pilot campaign A",
        key="pilot-a",
        budget_usd=100,
    ),
    ExperimentVariant(
        id="campaign-pilot-b",
        name="Pilot campaign B",
        key="pilot-b",
        budget_usd=100,
    ),
    ExperimentVariant(
        id="campaign-pilot-c",
        name="Pilot campaign C",
        key="pilot-c",
        budget_usd=100,
    ),
)


# Sentinel for "argument not passed" in update_game: server_code/game_schemas
# may be explicitly set to None (removing them), so None cannot mean "unchanged".
UNSET: Final = object()
# Login codes sent by text/email live this long, survive this many wrong guesses, and
# can be re-requested this often per identifier (sliding window of one hour).
VERIFICATION_TTL_SECONDS: Final = 600
VERIFICATION_MAX_ATTEMPTS: Final = 5
VERIFICATION_MAX_STARTS_PER_HOUR: Final = 5
# Every code sent costs money (an SMS) or reputation (an email), so one client (IP
# address) may only ask for this many codes an hour, whatever the destinations, and
# the whole server sends at most this many: a script looping over phone numbers
# can't run up a bill.
VERIFICATION_MAX_STARTS_PER_CLIENT_PER_HOUR: Final = 10
VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL: Final = 60

# Survivor precedence when two accounts merge: the user with the strongest
# login method survives, so a Google account is never merged away into a guest
# account. Guests have no linked accounts.
_ACCOUNT_KIND_RANK: Final = {
    "google": 3, "apple": 3, "microsoft": 3,
    "phone": 2, "instagram": 2, "facebook": 2, "github": 2, "x": 2,
    "discord": 2, "tiktok": 2, "linkedin": 2, "wechat": 2,
    "email": 1,
}


def _account_rank(user: User) -> int:
    """The strength of a user's best linked login method (0 for guests)."""
    return max(
        (_ACCOUNT_KIND_RANK.get(account.kind, 0) for account in user.linked_accounts),
        default=0,
    )


def _dedupe(ids: tuple[str, ...]) -> tuple[str, ...]:
    """Removes duplicates, keeping the first occurrence of each id."""
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return tuple(out)


def _cosmetic_kind(cosmetic_id: str) -> str | None:
    cosmetic = find_cosmetic(cosmetic_id)
    return cosmetic.kind if cosmetic is not None else None


def _normalize_identifier(*, kind: str, identifier: str) -> str:
    """Validates and canonicalizes a phone number or email address."""
    if kind == "phone":
        normalized = re.sub(r"[\s\-().]", "", identifier)
        if not PHONE_IDENTIFIER.fullmatch(normalized):
            raise InvalidRequestError(
                "phone_number must be in E.164 format, e.g. +15551234567"
            )
        return normalized
    if kind in ("email", "club_email"):
        normalized = identifier.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise InvalidRequestError("email doesn't look like an email address")
        return normalized
    raise InvalidRequestError(f"unknown verification kind: {kind!r}")


def _clean_display_name(name: str) -> str:
    """An absent provider name stays empty until account creation."""
    return name.strip()[:200].rstrip()


def _refresh_profile_from_provider(
    user: User, *, display_name: str, email: str, picture_url: str
) -> User:
    """Refreshes provider name/email while retaining the account's picture.

    A picture the account already holds, whether a catalog avatar chosen in
    the picker or a provider picture, is never discarded by a login refresh;
    only a missing picture is filled from the catalog.
    """
    updates: dict = {}
    if display_name and display_name != user.display_name:
        updates["display_name"] = display_name
    if email and email != user.email:
        updates["email"] = email
    if not user.picture_url:
        updates["picture_url"] = user_avatar(user.picture_url)
    return replace(user, **updates) if updates else user


@dataclass(frozen=True)
class LinkDecision:
    merge_ticket: str
    display_name: str
    token_balance: int


@dataclass(frozen=True)
class _PendingLink:
    caller_id: str
    other_id: str
    deadline: float
    # Bind the proof to the verified identity, including its link generation.
    identities: tuple[tuple[str, str, dt.datetime], ...]
    finish: Callable[[User], User]


@dataclass(kw_only=True)
class _Verification:
    """A pending login-code check. Kept in memory only: a restart invalidates codes,
    and the owner just requests a new one."""

    id: str
    kind: LinkedAccountKind
    identifier: str
    code: str
    created_at: dt.datetime
    attempts: int = 0


def _waiting_seats(
    *, human_user_ids: Sequence[str], num_computer_opponents: int
) -> tuple[Seat, ...]:
    """Before a match starts, humans sit in join order followed by the computers."""
    humans = [
        Seat(player_index=index, kind="human", user_id=user_id)
        for index, user_id in enumerate(human_user_ids)
    ]
    computers = [
        Seat(player_index=len(humans) + index, kind="computer", user_id=None)
        for index in range(num_computer_opponents)
    ]
    return (*humans, *computers)


def _replace_seat(seats: tuple[Seat, ...], new_seat: Seat) -> tuple[Seat, ...]:
    return tuple(
        new_seat if seat.player_index == new_seat.player_index else seat
        for seat in seats
    )


def _iter_all_game_versions(store):
    """Yield every game version, paging when the store supports it.

    QueryStore caps unpaginated lists at 100 records (LEGACY_LIMIT), so
    list_all_game_versions() raises once the store holds more than 100
    versions — which crashes platform startup. Stores that expose the
    paginated ``page`` API (the query backend) are walked page by page;
    everything else keeps the old single-list call.
    """
    page = getattr(store, "page", None)
    if callable(page):
        cursor = None
        while True:
            result = page("game_versions", limit=100, cursor=cursor)
            yield from result.items
            cursor = result.next_cursor
            if not cursor:
                return
    else:
        yield from store.list_all_game_versions()


class GamePlatform:
    RECENT_GAME_LIMIT = 8

    def __init__(
        self,
        *,
        store: Store | None = None,
        clock: Callable[[], dt.datetime] = _utc_now,
        new_id: Callable[[], str] = _new_id,
        new_notification_id: Callable[[], str] = _new_id,
        new_password: Callable[[], str] = _new_password,
        new_verification_code: Callable[[], str] = _new_verification_code,
        new_user_code: Callable[[], str] = _new_invite_token,
        new_invite_token: Callable[[], str] = _new_invite_token,
        new_invite_allocation_id: Callable[[], str] = _new_id,
        new_seed: Callable[[], int] = _new_seed,
        push_notifier: PushNotifier | None = None,
        max_push_subscriptions_per_user: int = 10,
        computer_move_delay_seconds: float = 0.1,
        translator: Translator | None = None,
        translation_daily_character_limit: int = 200_000,
        bundle_wait_seconds: float = 3.0,
        bundle_games_ttl_seconds: float = 10.0,
        require_game_strings: bool = False,
        check_game_schemas: bool = True,
        trusted_reporter_contacts: frozenset[str] = frozenset(),
        muse_review_names: dict[str, str] | None = None,
    ) -> None:
        from game_platform.review_accounts import validate_muse_names

        self._muse_review_names = validate_muse_names(muse_review_names or {})
        self._muse_guest_keys = {name: key for key, name in self._muse_review_names.items()}
        self._trusted_reporter_contacts = trusted_reporter_contacts
        self._store: Store = store if store is not None else InMemoryStore()
        missing_game_schemas = sorted(
            (game.id, game.version)
            for game in (_iter_all_game_versions(self._store) if check_game_schemas else ())
            if game.server_code is not None and game.game_schemas is None
        )
        if missing_game_schemas:
            sample = ", ".join(
                f"{game_id}@{version}"
                for game_id, version in missing_game_schemas[:20]
            )
            remaining = len(missing_game_schemas) - 20
            details = f"{sample}, and {remaining} more" if remaining > 0 else sample
            logging.getLogger(__name__).error(
                "%d server-side game versions are missing required game_schemas: %s. "
                "Starting in degraded mode: schema-less game logic remains blocked; "
                "add game_schemas to these versions before re-enabling those games.",
                len(missing_game_schemas),
                details,
            )
        self._tournament_review_key: str | None = None
        self._clock = clock
        self._translation = TranslationService(
            self._store,
            translator,
            clock=clock,
            daily_character_limit=translation_daily_character_limit,
        )
        # Translation bundles (see translation_bundle): how long a request waits for the
        # translator, and how long the list of games is reused between requests.
        self._bundle_wait_seconds = bundle_wait_seconds
        # translation.require_strings: refuse client code without a passing string table.
        self._require_game_strings = require_game_strings
        self._bundle_games_ttl_seconds = bundle_games_ttl_seconds
        self._bundle_games: tuple[float, list[Game]] | None = None
        self._bundle_tables: dict[tuple[str, int], tuple[dict[str, str] | None]] = {}
        # All locales share source tables. Build them once after startup rather
        # than letting simultaneous bundle requests each fetch every version.
        self._bundle_source_lock = threading.Lock()
        # The compiled server-text templates of each game version (game_messages.py), kept
        # in memory: a version's code never changes.
        self._server_templates: dict[tuple[str, int], tuple[game_messages.Template, ...]] = {}
        self._bundle_jobs: dict[str, threading.Event] = {}
        self._bundle_jobs_lock = threading.Lock()
        self._new_id = new_id
        # Transient in-match reactions, kept in memory only and pruned after
        # REACTION_TTL_SECONDS. Never persisted and never part of match
        # history; the other players' match poll picks them up.
        self._match_reactions: dict[str, list[MatchReaction]] = {}
        self._match_reaction_sent_at: dict[tuple[str, str], dt.datetime] = {}
        # Inbox entries must not consume IDs reserved for users, games or
        # matches by deterministic imports and fixtures.
        self._new_notification_id = new_notification_id
        self._new_password = new_password
        self._new_verification_code = new_verification_code
        self._new_user_code = new_user_code
        self._new_invite_token = new_invite_token
        self._new_invite_allocation_id = new_invite_allocation_id
        self._new_seed = new_seed
        self._push_notifier = (
            push_notifier if push_notifier is not None else LogPushNotifier()
        )
        self._max_push_subscriptions_per_user = max_push_subscriptions_per_user
        # How long the server waits before a computer opponent moves in a v2
        # match, so humans can watch the game unfold. Zero moves immediately
        # (tests use zero: no timers, fully deterministic).
        self._computer_move_delay_seconds = computer_move_delay_seconds
        # One QuickJS runner per game version; versions are immutable, so a
        # cached runner's code can never go stale.
        self._logic_cache: dict[tuple[str, int], GameLogic] = {}
        # Consecutive computer-chain timeouts per match, so a stalled chain
        # is re-armed a bounded number of times instead of dying silently.
        self._chain_timeout_retries: dict[str, int] = {}
        self._link_lock = threading.Lock()
        self._pending_links: dict[str, _PendingLink] = {}
        self._verifications: dict[str, _Verification] = {}
        self._verification_starts: dict[str, list[dt.datetime]] = {}
        self._verification_client_starts: dict[str, list[dt.datetime]] = {}
        # Each public method is a read-modify-write on the store; the server handles
        # requests on a thread pool, so serialize them. Reentrant, because verifying a
        # code and merging accounts compose smaller locked operations.
        self._lock = getattr(self._store, "operation_lock", None) or threading.RLock()
        self._normalize_user_avatars()

    def _ensure_campaign_experiment(
        self, *, created_at: dt.datetime | None = None
    ) -> None:
        with self._lock:
            existing = {experiment.id for experiment in self._store.list_experiments()}
            if CAMPAIGN_EXPERIMENT_ID not in existing:
                now = created_at or self._clock()
                self._store.put_experiment(
                    Experiment(
                        id=CAMPAIGN_EXPERIMENT_ID,
                        name="Advertisement campaigns",
                        kind="campaign",
                        active=True,
                        variants=PILOT_CAMPAIGNS,
                        created_at=now,
                        updated_at=now,
                    )
                )

    def _active_experiment(self, experiment_id: str) -> Experiment:
        self._ensure_campaign_experiment()
        experiment = next(
            (
                experiment
                for experiment in self._store.list_experiments()
                if experiment.id == experiment_id and experiment.kind == "campaign"
            ),
            None,
        )
        if experiment is None:
            raise NotFoundError("experiment not found")
        return experiment

    def list_experiments(self) -> list[Experiment]:
        self._ensure_campaign_experiment()
        with self._lock:
            return [
                experiment for experiment in self._store.list_experiments()
                if experiment.kind == "campaign"
            ]

    def set_experiment_active(self, *, experiment_id: str, active: bool) -> Experiment:
        with self._lock:
            experiment = self._active_experiment(experiment_id)
            updated = replace(
                experiment, active=active, updated_at=self._clock()
            )
            self._store.put_experiment(updated)
            return updated

    def add_experiment_variant(
        self,
        *,
        experiment_id: str,
        name: str,
        key: str,
        budget_usd: float | None = None,
    ) -> tuple[Experiment, ExperimentVariant]:
        with self._lock:
            experiment = self._active_experiment(experiment_id)
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", key):
                raise InvalidRequestError(
                    "variant key must be 1-50 lowercase letters, digits or hyphens"
                )
            if any(variant.key == key for variant in experiment.variants):
                raise ConflictError("a variant with that key already exists")
            if experiment.kind == "campaign" and (
                budget_usd is None
                or not isinstance(budget_usd, (int, float))
                or isinstance(budget_usd, bool)
                or not math.isfinite(budget_usd)
                or budget_usd < 0
                or budget_usd > 100
            ):
                raise InvalidRequestError("campaign budget must be between $0 and $100")
            variant = ExperimentVariant(
                id=self._new_id(),
                name=name.strip(),
                key=key,
                budget_usd=budget_usd,
            )
            updated = replace(
                experiment,
                variants=(*experiment.variants, variant),
                updated_at=self._clock(),
            )
            self._store.put_experiment(updated)
            return updated, variant

    def set_campaign_spend(self, *, variant_id: str, spend_usd: float) -> ExperimentVariant:
        with self._lock:
            experiment = self._active_experiment(CAMPAIGN_EXPERIMENT_ID)
            variant = next(
                (item for item in experiment.variants if item.id == variant_id), None
            )
            if variant is None:
                raise NotFoundError("campaign link not found")
            if (
                not isinstance(spend_usd, (int, float))
                or isinstance(spend_usd, bool)
                or not math.isfinite(spend_usd)
                or spend_usd < 0
                or (variant.budget_usd is not None and spend_usd > variant.budget_usd)
            ):
                raise InvalidRequestError("spend must be between $0 and the campaign budget")
            updated_variant = replace(variant, spend_usd=float(spend_usd))
            updated_experiment = replace(
                experiment,
                variants=tuple(
                    updated_variant if item.id == variant_id else item
                    for item in experiment.variants
                ),
                updated_at=self._clock(),
            )
            self._store.put_experiment(updated_experiment)
            return updated_variant

    def delete_experiment_variant(
        self, *, experiment_id: str, variant_id: str
    ) -> None:
        with self._lock:
            experiment = self._active_experiment(experiment_id)
            variant = next(
                (item for item in experiment.variants if item.id == variant_id), None
            )
            if variant is None:
                raise NotFoundError("experiment not found")

            self._store.put_experiment(
                replace(
                    experiment,
                    variants=tuple(
                        item for item in experiment.variants if item.id != variant_id
                    ),
                    updated_at=self._clock(),
                )
            )
            for assignment in self._store.list_experiment_assignments():
                if (
                    assignment.experiment_id == experiment_id
                    and assignment.variant_id == variant_id
                ):
                    self._store.delete_experiment_assignment(
                        user_id=assignment.user_id,
                        experiment_id=experiment_id,
                    )
            for event in self._store.list_experiment_events():
                if (
                    event.experiment_id == experiment_id
                    and event.variant_id == variant_id
                ):
                    self._store.delete_experiment_event(event.id)

    def _record_experiment_event(
        self,
        *,
        experiment_id: str,
        variant_id: str,
        kind: ExperimentEventKind,
        user_id: str | None,
        match_id: str | None = None,
        occurred_at: dt.datetime | None = None,
    ) -> ExperimentEvent:
        events = [] if getattr(self._store, "scalable", False) else self._store.list_experiment_events()
        duplicate = next(
            (
                event
                for event in events
                if event.experiment_id == experiment_id
                and event.variant_id == variant_id
                and event.kind == kind
                and event.user_id == user_id
                and event.match_id == match_id
            ),
            None,
        )
        if duplicate is not None:
            return duplicate
        event_identity = json.dumps(
            [experiment_id, variant_id, kind, user_id, match_id],
            separators=(",", ":"),
        )
        event_id = hashlib.sha256(event_identity.encode()).hexdigest()
        if getattr(self._store, "scalable", False):
            existing = self._store._get("experiment_events", f"experiment-event:{event_id}")
            if existing is not None:
                return existing
        event = ExperimentEvent(
            id=f"experiment-event:{event_id}",
            experiment_id=experiment_id,
            variant_id=variant_id,
            kind=kind,
            user_id=user_id,
            occurred_at=occurred_at or self._clock(),
            match_id=match_id,
        )
        self._store.put_experiment_event(event)
        return event

    def record_campaign_click(self, *, campaign_code: str) -> None:
        with self._lock:
            experiment = self._active_experiment(CAMPAIGN_EXPERIMENT_ID)
            if not experiment.active:
                raise NotFoundError("campaign link not found")
            variant = next(
                (v for v in experiment.variants if v.key == campaign_code), None
            )
            if variant is None:
                raise NotFoundError("campaign link not found")
            now = self._clock()
            event_id = f"click:{experiment.id}:{variant.id}:{now.date().isoformat()}"
            existing = self._store._get("experiment_events", event_id) if getattr(self._store, "scalable", False) else next(
                (
                    event
                    for event in self._store.list_experiment_events()
                    if event.id == event_id
                ),
                None,
            )
            if existing is None:
                self._store.put_experiment_event(
                    ExperimentEvent(
                        id=event_id,
                        experiment_id=experiment.id,
                        variant_id=variant.id,
                        kind="click",
                        user_id=None,
                        occurred_at=now,
                    )
                )
            else:
                self._store.put_experiment_event(
                    replace(existing, count=existing.count + 1)
                )

    def record_new_user(
        self,
        *,
        user_id: str,
        campaign_code: str | None,
        occurred_at: dt.datetime | None = None,
    ) -> None:
        with self._lock:
            self._ensure_campaign_experiment(created_at=occurred_at)
            if campaign_code:
                campaign = next(
                    (
                        item
                        for item in self._store.list_experiments()
                        if item.id == CAMPAIGN_EXPERIMENT_ID and item.active
                    ),
                    None,
                )
                campaign_variant = (
                    next(
                        (v for v in campaign.variants if v.key == campaign_code),
                        None,
                    )
                    if campaign is not None
                    else None
                )
                if campaign is not None and campaign_variant is not None:
                    self._record_experiment_event(
                        experiment_id=campaign.id,
                        variant_id=campaign_variant.id,
                        kind="signup",
                        user_id=user_id,
                        occurred_at=occurred_at,
                    )

    def record_match_start(
        self, *, user_id: str, match_id: str, occurred_at: dt.datetime
    ) -> None:
        self._ensure_campaign_experiment(created_at=occurred_at)
        with self._lock:
            experiments = self._store.list_experiments()
            campaign = next(
                (experiment for experiment in experiments if experiment.id == CAMPAIGN_EXPERIMENT_ID),
                None,
            )
            account = self._store.get_user(user_id)
            survivor_ids = {
                user_id,
                *(account.replaced_user_ids if account is not None else ()),
            }
            events = (self._store.experiment_signups(survivor_ids, CAMPAIGN_EXPERIMENT_ID)
                      if getattr(self._store, "scalable", False) else self._store.list_experiment_events())
            campaign_signups = (
                [
                    event
                    for event in events
                    if campaign is not None
                    and event.experiment_id == campaign.id
                    and event.kind == "signup"
                    and event.user_id in survivor_ids
                ]
                if campaign is not None
                else []
            )
            campaign_signup = max(
                campaign_signups, key=lambda event: event.occurred_at, default=None
            )
            if campaign_signup is not None:
                self._record_experiment_event(
                    experiment_id=campaign.id,
                    variant_id=campaign_signup.variant_id,
                    kind="match_start",
                    user_id=user_id,
                    match_id=match_id,
                    occurred_at=occurred_at,
                )
            if campaign is not None and campaign.active:
                returning_signups = [
                    event
                    for event in campaign_signups
                    if event.occurred_at + RETURNING_WINDOW <= occurred_at
                    and event.occurred_at + RETURNING_WINDOW * 2 > occurred_at
                ]
                if returning_signups:
                    self._record_experiment_event(
                        experiment_id=campaign.id,
                        variant_id=campaign_signup.variant_id,
                        kind="returning_active",
                        user_id=user_id,
                        occurred_at=occurred_at,
                    )

    def experiment_stats(self) -> dict[str, JsonValue]:
        self._ensure_campaign_experiment()
        with self._lock:
            experiments = self._store.list_experiments()
            assignments = self._store.list_experiment_assignments()
            events = self._store.list_experiment_events()
            users = self._store.list_users()
            now = self._clock()
        user_by_id = {user.id: user for user in users}

        def canonical(user_id: str | None) -> str | None:
            user = user_by_id.get(user_id or "")
            return (
                user.replaced_by_user_id
                if user is not None and user.replaced_by_user_id
                else user_id
            )

        def report(experiment_id: str) -> list[JsonValue]:
            experiment = next(
                (item for item in experiments if item.id == experiment_id), None
            )
            if experiment is None:
                return []
            rows: list[JsonValue] = []
            for variant in experiment.variants:
                variant_assignments = [
                    item
                    for item in assignments
                    if item.experiment_id == experiment.id
                    and item.variant_id == variant.id
                    and item.user_id in user_by_id
                    and user_by_id[item.user_id].replaced_by_user_id is None
                ]
                variant_events = [
                    item
                    for item in events
                    if item.experiment_id == experiment.id
                    and item.variant_id == variant.id
                ]
                clicks = sum(
                    item.count for item in variant_events if item.kind == "click"
                )
                signups = {
                    canonical(item.user_id)
                    for item in variant_events
                    if item.kind == "signup"
                } - {None}
                started = {
                    canonical(item.user_id)
                    for item in variant_events
                    if item.kind == "match_start"
                } - {None}
                returns = {
                    canonical(item.user_id)
                    for item in variant_events
                    if item.kind == "returning_active"
                } - {None}
                rows.append(
                    {
                        "variant_id": variant.id,
                        "name": variant.name,
                        "key": variant.key,
                        "link": f"/c/{variant.key}"
                        if experiment.kind == "campaign"
                        else None,
                        "budget_usd": variant.budget_usd,
                        "spend_usd": variant.spend_usd,
                        "assigned": len(variant_assignments),
                        "clicks": clicks,
                        "signups": len(signups),
                        "match_starts": sum(
                            item.kind == "match_start" for item in variant_events
                        ),
                        "users_started_match": len(started),
                        "returning_active_users": len(returns),
                        "signup_rate": round(len(signups) * 100 / clicks, 1)
                        if clicks
                        else 0,
                        "match_start_rate": round(len(started) * 100 / len(signups), 1)
                        if signups
                        else 0,
                        "return_rate": round(len(returns) * 100 / len(signups), 1)
                        if signups
                        else 0,
                        "cost_per_signup_usd": round(
                            variant.spend_usd / len(signups), 2
                        )
                        if signups and variant.spend_usd
                        else None,
                        "cost_per_match_user_usd": round(
                            variant.spend_usd / len(started), 2
                        )
                        if started and variant.spend_usd
                        else None,
                        "cost_per_returning_user_usd": round(
                            variant.spend_usd / len(returns), 2
                        )
                        if returns and variant.spend_usd
                        else None,
                    }
                )
            return rows

        return {
            "generated_at": now.isoformat(),
            "campaign_experiment": {
                "id": CAMPAIGN_EXPERIMENT_ID,
                "name": next(
                    (item.name for item in experiments if item.id == CAMPAIGN_EXPERIMENT_ID),
                    "Advertisement campaigns",
                ),
                "active": next(
                    (item.active for item in experiments if item.id == CAMPAIGN_EXPERIMENT_ID),
                    False,
                ),
                "variants": report(CAMPAIGN_EXPERIMENT_ID),
            },
        }

    # Users

    def create_user(
        self,
        *,
        display_name: str,
        account_type: Literal["regular", "club"] = "regular",
        email: str = "",
        picture_url: str = "",
        linked_accounts: tuple[LinkedAccount, ...] = (),
        locale: str = "",
        invite_user_code: str | None = None,
        invite_match_id: str | None = None,
        invite_token: str | None = None,
        campaign_code: str | None = None,
        visitor_id: str | None = None,
    ) -> User:
        """Create an account, optionally recruited by a shared match or chat URL.

        Unknown links never block signup. The server resolves the match owner
        or the account registered to the shared chat code.
        """
        with self._lock:
            now = self._clock()
            user_id = self._new_id()
            if any((link.kind == "club_email") != (account_type == "club") for link in linked_accounts):
                raise InvalidRequestError("Account changed. Verify the login again.")
            user = User(
                id=user_id, account_type=account_type,
                # Clubs has no regular friend/referral link.
                user_code="" if account_type == "club" else self._unused_short_code(
                    self._new_user_code, self._store.user_code_is_claimed),
                display_name=display_name,
                email=email,
                picture_url=user_avatar(picture_url.strip()),
                locale=locale,
                password=self._new_password(),
                linked_accounts=linked_accounts,
                created_at=now,
                updated_at=now,
            )
            self._store.put_user(user)
            if account_type == "club":
                return user
            recruitment_history.record_node(self._store, user.id, created_at=user.created_at)
            user = self._attribute_recruitment(
                user, invite_token=invite_token, invite_match_id=invite_match_id, invite_user_code=invite_user_code, signup=True, visitor_id=visitor_id)
            user = self._accept_chat_invite_on_login(user, invite_user_code)
            headers = getattr(portal_analytics.request_state.get(), "web_visit_headers", {})
            website_visitor = web_funnel.signup(
                self._store, visitor_id, headers.get("x-web-visit-source"), now,
                user_id=user.id, campaign=campaign_code, headers=headers, linked=bool(linked_accounts))
            conversion_funnel.record_event(self._store, "account_created", at=now,
                identity="signup:" + user.id, user_id=user.id, visitor_id=visitor_id,
                invite_source=user.invite_source, match_id=user.invited_via_match_id, owner_user_id=user.invited_by_user_id,
                invite_allocation_id=self._allocation_for_token(invite_token),
                website_visitor=True if website_visitor else None)
            if acquisition := getattr(self._store, "acquisition", None):
                if getattr(self._store, "scalable", False):
                    self._store._local.uow["after"].append(lambda: acquisition.signup(user))
                else:
                    acquisition.signup(user)
            self._note_signup(user.id)
            self.record_new_user(
                user_id=user.id,
                campaign_code=campaign_code,
                occurred_at=user.created_at,
            )
            return user

    def _note_signup(self, user_id: str) -> None:
        observability.current().note_signup(user_id)

    def set_sharing_consent(self, caller_id: str, purpose: str, allow: bool) -> dict[str, str]:
        with self._lock:
            user = self.get_user(caller_id)
            choices = user.sharing_consents.copy()
            if allow and choices.get(purpose, "").startswith("allow:"):
                return choices
            choices[purpose] = "allow:" + secrets.token_hex(16) if allow else "deny"
            self._store.put_user(replace(user, sharing_consents=choices, updated_at=self._clock()))
            return choices

    def update_user(
        self,
        *,
        caller_id: str,
        user_id: str,
        display_name: str | None = None,
        locale: str | None = None,
        theme: str | None = None,
        picture_url: str | None = None,
        notifications_enabled: bool | None = None,
        message_previews_enabled: bool | None = None,
        notification_prompt_seen: bool | None = None,
        snooze_notification_reminder: bool | None = None,
    ) -> User:
        """Changes the given fields of a user; [None] leaves a field as it is."""
        with self._lock:
            user = self._resolve_replaced(self._require_user(user_id))
            if user.id != caller_id:
                raise ForbiddenError("users can only change themselves")
            changes: dict[str, Any] = {}
            if display_name is not None and display_name != user.display_name:
                changes["display_name"] = display_name
            if locale is not None and locale != user.locale:
                changes["locale"] = locale
            if theme is not None and theme != user.theme:
                if theme not in THEME_KEYS:
                    raise InvalidRequestError("unknown theme")
                changes["theme"] = theme
            if picture_url is not None and picture_url != user.picture_url:
                self._check_avatar(user, picture_url)
                changes["picture_url"] = picture_url
            if message_previews_enabled is not None:
                changes["message_previews_enabled"] = message_previews_enabled
            if notifications_enabled is not None:
                changes["notifications_enabled"] = notifications_enabled
            if notification_prompt_seen is not None:
                changes["notification_prompt_seen"] = notification_prompt_seen
            if not changes and not snooze_notification_reminder:
                return user
            now = self._clock()
            if snooze_notification_reminder:
                changes["notification_reminder_after_ms"] = int((now + dt.timedelta(days=7)).timestamp() * 1000)
                changes["notification_prompt_seen"] = True
            user = replace(user, updated_at=now, **changes)
            self._store.put_user(user)
            return user

    @staticmethod
    def _unused_short_code(generate: Callable[[], str], claimed: Callable[[str], bool]) -> str:
        collisions = 0
        while True:
            code = generate()
            if re.fullmatch(r"[a-z]{4}", code) is None:
                raise InvalidRequestError("invite codes must be four lowercase letters")
            code += "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz")
                            for _ in range(collisions // INVITE_ATTEMPTS_PER_LENGTH))
            if not claimed(code):
                return code
            collisions += 1

    def ensure_user_code(self, user: User) -> User:
        if user.account_type == "club" or user.user_code:
            return user
        with self._lock:
            user = self.get_user(user.id)
            if not user.user_code:
                user = replace(user, user_code=self._unused_short_code(self._new_user_code, self._store.user_code_is_claimed))
                self._store.put_user(user)
            return user

    def chat_link_display_name(self, code: str) -> str | None:
        user_id = self._store.user_id_for_code(code)
        user = self._opponent_account(user_id) if user_id else None
        return user.display_name if user else None

    def _chat_inviter(self, player: User, code: str) -> User:
        uid = self._store.user_id_for_code(code.strip().lower())
        inviter = self._opponent_account(uid) if uid else None
        if inviter is None:
            raise NotFoundError("user code not found")
        if player.has_block_with(inviter):
            raise ForbiddenError("friend unavailable")
        return inviter

    @staticmethod
    def _with_friend(owner: User, friend: User) -> User:
        aliases = {friend.id, *friend.replaced_user_ids}
        friends = (owner.friend_ids - aliases) | {friend.id}
        previous = owner.previous_opponent_ids - aliases
        if friends == owner.friend_ids and previous == owner.previous_opponent_ids:
            return owner
        return replace(owner, friend_ids=friends, previous_opponent_ids=previous,
                       restricted_chat_ids=owner.restricted_chat_ids | (owner.previous_opponent_ids & aliases))

    def friend_by_code(self, caller_id: str, code: str, *, add: bool = True) -> User:
        with self._lock:
            owner = self._resolve_replaced(self._require_user(caller_id))
            friend = self._chat_inviter(owner, code)
            if friend.id == owner.id:
                raise InvalidRequestError("choose another player's code")
            if add and (saved := self._with_friend(owner, friend)) is not owner:
                self._store.put_user(saved)
            return friend

    def accept_chat_invite(self, caller_id: str, code: str) -> User:
        """Accept an invite link and return its sender for the direct chat."""
        with self._lock:
            player = self._resolve_replaced(self._require_user(caller_id))
            inviter = self._chat_inviter(player, code)
            self._connect_chat_invite(player, inviter)
            return inviter

    def _accept_chat_invite_on_login(self, player: User, code: str | None) -> User:
        if not code:
            return player
        try:
            inviter = self._chat_inviter(player, code)
        except (NotFoundError, ForbiddenError):
            # A stale or blocked invite cannot prevent sign-in.
            return player
        return self._connect_chat_invite(player, inviter)

    def _connect_chat_invite(self, player: User, inviter: User) -> User:
        """Save both sides and the sender's notice in the caller's transaction."""
        # Opening one's own link (including a merged account's code) is a no-op.
        if player.id == inviter.id:
            return player
        saved_player = self._with_friend(player, inviter)
        if saved_player is not player:
            self._store.put_user(saved_player)
        saved_inviter = self._with_friend(inviter, player)
        if saved_inviter is inviter:
            return saved_player
        # A replay or an old alias of an existing friend is already connected.
        if inviter.friend_ids.intersection((player.id, *player.replaced_user_ids)):
            self._store.put_user(saved_inviter)
            return saved_player
        locale = i18n.normalize_locale(inviter.locale) or i18n.DEFAULT_LOCALE
        entry = UserNotification(
            id=self._new_notification_id(), event="chat_invite_accepted", title="BuildPlay",
            body=i18n.translate("notify.chat_invite_accepted", locale, name=player.display_name),
            url=f"/portal#friend={player.id}", created_at=self._clock(),
        )
        self._store.put_user(replace(saved_inviter, notifications=(entry, *inviter.notifications)[:USER_NOTIFICATION_LIMIT]))
        if inviter.notifications_enabled:
            messages = [PushMessage(
                subscription=subscription, title=entry.title, body=entry.body, url=entry.url,
                tag=f"chat-invite-{player.id}", notification_id=entry.id,
            ) for subscription in self._store.list_push_subscriptions(user_id=inviter.id)]
            if messages:
                self._push_notifier.enqueue(messages)
        return saved_player

    def get_user(self, user_id: str) -> User:
        # Reads only, so no lock: on Firestore the lock is a transaction (a round trip to
        # begin it, one to roll it back, and a lock on every document read), which is
        # costly for the most frequent call there is.
        user = self._store.get_user(user_id)
        if user is None:
            raise NotFoundError("user not found")
        try:
            return self._resolve_replaced(user)
        except AccountDeletionInProgressError:
            raise NotFoundError("user not found") from None

    def get_users(self, user_ids: list[str]) -> list[User]:
        """The users for [user_ids], in request order, skipping unknown ids.

        Backs the portal's batched profile fetch: one API call instead of one
        request per visible player. Reads only, so no lock (see get_user); with
        the query store each id in the batch is a single document read.
        """
        users = []
        for user_id in user_ids:
            user = self._store.get_user(user_id)
            if user is not None:
                try:
                    users.append(self._resolve_replaced(user))
                except (NotFoundError, AccountDeletionInProgressError):
                    continue
        return users

    @staticmethod
    def can_view_profile(user: User, caller: User | None) -> bool:
        if user.account_type != (caller.account_type if caller else "regular"):
            return False
        return not user.is_tester or bool(caller and caller.is_tester)

    def authenticate(self, *, user_id: str | None, password: str | None) -> User:
        """Checks the caller's credentials. The error doesn't say which part was wrong,
        so it can't be used to find out which user ids exist.

        A replaced user still authenticates with its old credentials; the
        returned user is the surviving account it was merged into.

        Query-store authentication uses a fresh transaction so a separate purge
        worker cannot leave old credentials authenticated by the read cache.
        """
        if user_id is None or password is None:
            raise UnauthorizedError("missing or invalid X-User-Id / X-User-Password headers")
        with self._lock:
            user = self._store.get_user(user_id)
            if (
                user is None
                or not hmac.compare_digest(password.encode(), user.password.encode())
            ):
                raise UnauthorizedError("missing or invalid X-User-Id / X-User-Password headers")
            try:
                return self.ensure_user_code(self._resolve_replaced(user))
            except NotFoundError:
                raise UnauthorizedError("missing or invalid X-User-Id / X-User-Password headers") from None

    def request_account_deletion(self, *, caller_id: str, confirmed: bool) -> User:
        from game_platform import account_deletion
        return account_deletion.request(self, caller_id, confirmed=confirmed)

    def cancel_account_deletion(self, *, caller_id: str) -> User:
        from game_platform import account_deletion
        return account_deletion.cancel(self, caller_id)

    # Third-party login and account merging

    def _require_user(self, user_id: str) -> User:
        user = self._store.get_user(user_id)
        if user is None:
            raise NotFoundError("user not found")
        # Keep the raw alias for callers proving its password, while resolving
        # its survivor to verify that both still exist and can accept writes.
        self._resolve_replaced(user)
        return user

    def _find_by_linked_account(
        self, kind: LinkedAccountKind, identifier: str
    ) -> User | None:
        if getattr(self._store, "scalable", False):
            return self._store.find_linked_account(kind, identifier)
        return self._store.get_user_by_linked_account(kind, identifier)

    def _resolve_replaced(self, user: User) -> User:
        """Returns the surviving user for a replaced account.

        Normal merges flatten to one hop. The bounded walk also fails closed
        for missing survivors, cycles, or a purge claim on any account in a
        legacy chain. Callers issuing credentials hold the operation lock so
        these reads consult the current transaction rather than the cache.
        """
        seen = set()
        while True:
            if user.id in seen or len(seen) >= 16:
                raise NotFoundError("user not found")
            seen.add(user.id)
            if user.deletion_started_at is not None:
                raise AccountDeletionInProgressError("the account is being deleted")
            if user.replaced_by_user_id is None:
                return user
            survivor = self._store.get_user(user.replaced_by_user_id)
            if survivor is None or survivor.account_type != user.account_type:
                raise NotFoundError("user not found")
            user = survivor

    @staticmethod
    def _check_merge_deletion(source: User, into: User) -> None:
        if source.account_type != into.account_type:
            # A target in another account space is not visible here.
            raise NotFoundError("user not found")
        if any(a.kind == "review" for user in (source, into) for a in user.linked_accounts):
            raise ConflictError("Shared review players cannot be merged")
        if any(user.deletion_requested_at is not None or user.deletion_scheduled_at is not None
               or user.deletion_started_at is not None for user in (source, into)):
            raise ConflictError("cancel the account deletion request before merging accounts")

    def _normalize_user_avatars(self) -> None:
        if getattr(self._store, "scalable", False):
            return
        with self._lock:
            for user in self._store.list_users():
                # Only a missing picture is backfilled. A catalog choice
                # (picker or store avatar) and a provider picture are the
                # user's own and survive startup untouched.
                if not user.picture_url:
                    self._store.put_user(replace(user, picture_url=user_avatar(user.picture_url)))

    def _recruitment_match(self, *, invite_token: str | None = None,
                           invite_match_id: str | None = None) -> Match | None:
        """Resolve a shared URL without requiring an empty seat or joining it."""
        if invite_token:
            try:
                invite = self._get_invite(invite_token)
            except NotFoundError:
                return None
            invite_match_id = invite.match_id
        match = self._store.get_match(invite_match_id) if invite_match_id else None
        return (match if match and not match.club_id and match.effective_match_kind == "multiplayer"
                and match.matchmaking_elo_floor is None else None)

    def _attribute_recruitment(self, user: User, *, match: Match | None = None,
                               invite_token: str | None = None,
                               invite_user_code: str | None = None,
                               invite_match_id: str | None = None,
                               signup: bool = False, visitor_id: str | None = None) -> User:
        """Persist the first match owner only; never make self-referrals or cycles.

        The caller holds the operation lock (a transaction in query mode), so two
        simultaneous opens cannot overwrite the first successful attribution.
        Only signup stores a token: existing visitors are not new signups in the
        per-invite acceptance statistics.
        """
        if user.invited_by_user_id is not None:
            return user
        # Match reads already have the match and the resolved caller. Private
        # matches and a caller's own match cannot add recruitment attribution.
        if match is not None and (match.club_id or match.effective_match_kind != "multiplayer"
                                  or match.matchmaking_elo_floor is not None or match.owner_user_id == user.id):
            return user
        historical = self._store.get_analytics("recruitment_nodes", user.id)
        if historical and historical.get("inviter_user_id"):
            return user
        match = match or self._recruitment_match(
            invite_token=invite_token, invite_match_id=invite_match_id)
        if match:
            owner_id = self._existing_user_id(match.owner_user_id)
            source = recruitment_history.MATCH_INVITE
        elif signup and invite_user_code and re.fullmatch(r"[a-z]{4,128}", invite_user_code):
            uid = self._store.user_id_for_code(invite_user_code)
            inviter = self._opponent_account(uid) if uid else None
            owner_id = inviter.id if inviter and not inviter.deletion_started_at else None
            source = recruitment_history.CHAT_INVITE
        else:
            return user
        match_id = match.id if match else None
        if (owner_id is None or self._invited_by_descendant(inviter_id=owner_id, user_id=user.id)
                or user.id in recruitment_history.inviter_chain(self._store, owner_id)):
            return user
        user = replace(user, invited_by_user_id=owner_id,
                       invited_via_match_id=match_id, invite_source=source,
                       invited_via_invite_token=(invite_token or match.invite_code) if signup and match else None,
                       updated_at=self._clock())
        self._store.put_user(user)
        owner = self._store.get_user(owner_id)
        if owner and "invite" not in owner.badge_dates:
            self._store.put_user(achievements.award(owner, core_rewards.day_ny(user.updated_at), "invite"))
        recruitment_history.record_attribution(self._store, user.id, owner_id,
            via_match_id=match_id, invite_source=source, at=user.updated_at, created_at=user.created_at)
        conversion_funnel.record_event(self._store, "recruited", at=user.updated_at,
            identity="recruited:" + user.id, user_id=user.id, owner_user_id=owner_id,
            match_id=match_id, invite_source=source, visitor_id=visitor_id, on_signup=signup,
            invite_allocation_id=self._allocation_for_token(invite_token))
        return user

    def _allocation_for_token(self, token):
        invite = self._store.get_invite(token) if token else None
        return conversion_funnel.allocation_id(invite) if invite else None

    def _existing_user_id(self, user_id: str | None) -> str | None:
        """[user_id] resolved to its surviving account, or None when there is no such
        user. The caller holds the lock."""
        if not user_id:
            return None
        user = self._store.get_user(user_id)
        return None if user is None else self._resolve_replaced(user).id

    def _inviter_of(self, user: User) -> str | None:
        """Who invited [user], resolved through merges; None if nobody did (or the
        inviter resolves to [user] itself). The caller holds the lock."""
        inviter = self._existing_user_id(user.invited_by_user_id)
        return None if inviter == user.id else inviter

    def _invited_by_descendant(self, *, inviter_id: str, user_id: str) -> bool:
        """Whether [inviter_id] is [user_id] or someone [user_id] brought in, directly
        or through others; making [inviter_id] the inviter of [user_id] would then
        create a cycle. The caller holds the lock."""
        seen: set[str] = set()
        current: str | None = inviter_id
        while current is not None and current not in seen:
            if current == user_id:
                return True
            seen.add(current)
            user = self._store.get_user(current)
            current = None if user is None else self._inviter_of(user)
        return False

    def start_verification(
        self, *, kind: LinkedAccountKind, identifier: str, client: str | None = None
    ) -> tuple[str, str, str]:
        """Starts a login-code check for a phone number or email address. Returns
        (verification_id, code, normalized_identifier); the API layer sends the code
        through the configured sender. [client] identifies the requester (its IP
        address) for the per-client limit."""
        with self._lock:
            normalized = _normalize_identifier(kind=kind, identifier=identifier)
            now = self._clock()
            self._prune_verifications(now)
            starts = self._verification_starts.get(normalized, [])
            client_starts = self._verification_client_starts.get(client or "", [])
            if (
                (client and len(client_starts) >= VERIFICATION_MAX_STARTS_PER_CLIENT_PER_HOUR)
                or len(starts) >= VERIFICATION_MAX_STARTS_PER_HOUR
            ):
                raise ConflictError("too many codes requested; try again later")
            if sum(map(len, self._verification_starts.values())) >= VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL:
                raise VerificationCapacityError()
            for verification_id, verification in list(self._verifications.items()):
                if verification.identifier == normalized and verification.kind == kind:
                    del self._verifications[verification_id]
            verification_id = self._new_id()
            code = self._new_verification_code()
            self._verifications[verification_id] = _Verification(
                id=verification_id,
                kind=kind,
                identifier=normalized,
                code=code,
                created_at=now,
            )
            self._verification_starts[normalized] = [*starts, now]
            if client:
                self._verification_client_starts[client] = [*client_starts, now]
            return verification_id, code, normalized

    def _prune_verifications(self, now: dt.datetime) -> None:
        """Forgets code requests older than the one-hour window and expired codes, so
        the tables only hold the last hour (at most the global limit's worth). The
        caller holds the lock."""
        for table in (self._verification_starts, self._verification_client_starts):
            for key, times in list(table.items()):
                recent = [when for when in times if (now - when).total_seconds() < 3600]
                if recent:
                    table[key] = recent
                else:
                    del table[key]
        for verification_id, verification in list(self._verifications.items()):
            if (now - verification.created_at).total_seconds() > VERIFICATION_TTL_SECONDS:
                del self._verifications[verification_id]

    def _external_phone_pending(self, verification_id: str) -> _Verification:
        entry = self._verifications.get(verification_id)
        if entry is None or entry.kind != "phone":
            raise NotFoundError("verification not found or expired")
        if (self._clock() - entry.created_at).total_seconds() > VERIFICATION_TTL_SECONDS:
            del self._verifications[verification_id]
            raise NotFoundError("verification not found or expired")
        if entry.attempts >= VERIFICATION_MAX_ATTEMPTS:
            raise ConflictError("too many wrong codes; request a new one")
        return entry

    def pending_external_phone(self, verification_id: str) -> str:
        with self._lock:
            return self._external_phone_pending(verification_id).identifier

    def finish_external_phone(
        self, verification_id: str, *, approved: bool,
        display_name: str | None = None,
        as_user_id: str | None = None,
        invite_user_code: str | None = None,
        invite_match_id: str | None = None,
        invite_token: str | None = None,
        campaign_code: str | None = None,
        visitor_id: str | None = None,
    ) -> tuple[User | LinkDecision, str | None]:
        with self._lock:
            entry = self._external_phone_pending(verification_id)
            if not approved:
                entry.attempts += 1
                raise InvalidRequestError("wrong code")
            del self._verifications[verification_id]
            return self.login_with_linked_account(
                kind="phone",
                identifier=entry.identifier,
                display_name=display_name or "",
                as_user_id=as_user_id,
                invite_user_code=invite_user_code,
                invite_match_id=invite_match_id,
                invite_token=invite_token,
                campaign_code=campaign_code,
                visitor_id=visitor_id,
            )

    def verify_code(
        self,
        *,
        verification_id: str,
        code: str,
        club: bool = False,
        display_name: str | None = None,
        as_user_id: str | None = None,
        invite_user_code: str | None = None,
        invite_match_id: str | None = None,
        invite_token: str | None = None,
        campaign_code: str | None = None,
        visitor_id: str | None = None,
    ) -> tuple[User | LinkDecision, str | None]:
        """Checks a login code, then logs the owner in (see
        [login_with_linked_account]). Returns (user, merged_from_user_id)."""
        with self._lock:
            verification = self._verifications.get(verification_id)
            if verification is None or (verification.kind == "club_email") != club:
                raise NotFoundError("verification not found or expired")
            if (
                self._clock() - verification.created_at
            ).total_seconds() > VERIFICATION_TTL_SECONDS:
                del self._verifications[verification_id]
                raise NotFoundError("verification not found or expired")
            if verification.attempts >= VERIFICATION_MAX_ATTEMPTS:
                del self._verifications[verification_id]
                raise ConflictError("too many wrong codes; request a new one")
            if not hmac.compare_digest(code.strip(), verification.code):
                verification.attempts += 1
                raise InvalidRequestError("wrong code")
            del self._verifications[verification_id]
            return self.login_with_linked_account(
                kind=verification.kind,
                identifier=verification.identifier,
                display_name=display_name or "",
                as_user_id=as_user_id,
                invite_user_code=invite_user_code,
                invite_match_id=invite_match_id,
                invite_token=invite_token,
                campaign_code=campaign_code,
                visitor_id=visitor_id,
            )

    def muse_guest_player(self, display_name: str) -> User | None:
        """Resolve a publicly enabled Muse review identity by its configured guest name."""
        key = self._muse_guest_keys.get(display_name)
        return self.review_player(key) if key is not None else None

    def review_player(self, store: str) -> User:
        """Resolve a dedicated demo identity, seeding its wallet exactly once."""
        from game_platform.review_accounts import NAMES, STARTING_TOKENS

        if store not in STARTING_TOKENS:
            raise InvalidRequestError("Unknown review player")
        with self._lock:
            user = self._find_by_linked_account("review", store)
            if user is not None:
                if (user.replaced_by_user_id or len(user.linked_accounts) != 1
                        or user.linked_accounts[0].kind != "review"
                        or user.linked_accounts[0].identifier != store):
                    raise ConflictError("Review player unavailable")
                return user
            linked = LinkedAccount(kind="review", identifier=store, linked_at=self._clock())
            name = self._muse_review_names.get(store, NAMES.get(store, "Shared test player"))
            user = self.create_user(display_name=name, linked_accounts=(linked,))
            amount = STARTING_TOKENS[store]
            self._record_token_movement(user, amount, reason="sign_in_bonus", source="review-start")
            user = replace(user, token_balance=amount, verified_login_bonus_granted=True,
                           free_tokens_granted=amount)
            self._store.put_user(user)
            return user

    def login_with_linked_account(
        self,
        *,
        kind: LinkedAccountKind,
        apple_grant: str = "",
        provider_fields: dict[str, JsonValue] | None = None,
        identifier: str,
        display_name: str,
        email: str = "",
        picture_url: str = "",
        as_user_id: str | None = None,
        invite_user_code: str | None = None,
        invite_match_id: str | None = None,
        invite_token: str | None = None,
        campaign_code: str | None = None,
        visitor_id: str | None = None,
    ) -> tuple[User | LinkDecision, str | None]:
        """Logs in with a verified provider identity, phone number or email.

        With [as_user_id] None this is a plain login: a new user is created on first
        use. With [as_user_id] set (the caller is logged in as that user) the
        credential is linked to that account instead; if it already belongs to a
        different user with tokens or matches, return a decision before merging.
        When merging, the one with the stronger
        login method survives (google > phone > email > guest). Each social
        login keeps its own provider profile, independent of the player's
        chosen name and avatar. A shared match can recruit either a new account
        or an existing account without an inviter.
        The first verified day credits 10 tokens; later login days credit 10,
        up to 100 tokens issued across the account's lifetime.
        Returns (user, merged_from_user_id).
        """
        if kind == "club_email":
            return self._club_login(identifier, display_name, as_user_id), None
        social = kind in ("apple", "google", "github", "discord")
        profile = dict(provider_fields or {}) if social else {}
        supplied_name = _clean_display_name(display_name)
        if social:
            if supplied_name:
                profile["display_name"] = supplied_name
            if email.strip():
                profile["email"] = email.strip()
            if picture_url.strip():
                profile["picture_url"] = picture_url.strip()

        def update_link(link: LinkedAccount) -> LinkedAccount:
            if not social or link.kind != kind or link.identifier != identifier:
                return link
            # Sign-ins may omit previously supplied fields, especially Apple's
            # one-time name. Keep that data on the matching subject after merges.
            saved = link.provider_profile.copy()
            if profile.get("email") and profile["email"] != saved.get("email"):
                for flag in ("email_verified", "is_private_email", "verified"):
                    saved.pop(flag, None)
            return replace(link, provider_profile={**saved, **profile},
                           apple_grant=apple_grant if kind == "apple" and apple_grant else link.apple_grant)

        def finish_login(account: User) -> User:
            links = tuple(update_link(link) for link in account.linked_accounts)
            if links != account.linked_accounts:
                account = replace(account, linked_accounts=links)
                self._store.put_user(account)
            account = self._accept_chat_invite_on_login(account, invite_user_code)
            # Google supplies email only after validating the email_verified claim.
            # Other provider profile fields and the saved profile are not proof.
            contact = identifier if kind in ("email", "phone") else email if kind == "google" else ""
            if account.trusted_reporter is None and contact.strip().lower() in self._trusted_reporter_contacts:
                account = replace(account, trusted_reporter=True, updated_at=self._clock())
                self._store.put_user(account)
            if kind == "google" and email and getattr(self._store, "scalable", False):
                from game_platform.messenger import update_google_contact
                update_google_contact(self, account.id, identifier, email)
            return self._grant_verified_login_bonus(account)

        with self._lock:
            if as_user_id is not None:
                caller = self._resolve_replaced(self._require_user(as_user_id))
                if caller.account_type != "regular":
                    raise NotFoundError("user not found")
                as_user_id = caller.id
                if any(a.kind == "review" for a in self._require_user(as_user_id).linked_accounts):
                    raise InvalidRequestError("Cannot link personal logins to shared review players")
            if kind == "review":
                raise InvalidRequestError("Review identities cannot be linked")
            user = self._find_by_linked_account(kind, identifier)
            if user is not None:
                user = self._resolve_replaced(user)
                if user.account_type != "regular":
                    raise NotFoundError("user not found")
            if user is None:
                linked = update_link(LinkedAccount(
                    kind=kind, identifier=identifier, linked_at=self._clock()
                ))
                if as_user_id is None:
                    initial_name = supplied_name
                    if kind == "email" and not initial_name:
                        initial_name = _clean_display_name(identifier.split("@")[0])
                    user = self.create_user(
                        display_name=initial_name or "Player",
                        email=email.strip(),
                        picture_url=picture_url.strip(),
                        linked_accounts=(linked,),
                        invite_user_code=invite_user_code,
                        invite_match_id=invite_match_id,
                        invite_token=invite_token,
                        campaign_code=campaign_code,
                        visitor_id=visitor_id,
                    )
                    return finish_login(user), None
                owner = self._require_user(as_user_id)
                owner = replace(
                    owner,
                    linked_accounts=(*owner.linked_accounts, linked),
                    updated_at=self._clock(),
                )
                self._store.put_user(owner)
                owner = self._attribute_recruitment(owner, invite_token=invite_token, invite_match_id=invite_match_id, visitor_id=visitor_id)
                return finish_login(owner), None
            if as_user_id is None or as_user_id == user.id:
                # Refresh names that still follow this provider. Linking a new
                # identity and editing a name must both survive the next login.
                refresh_name = supplied_name
                if kind in ("email", "phone") and supplied_name == "Player":
                    # Older clients send the placeholder even on repeat login.
                    refresh_name = ""
                if social and user.display_name != "Player":
                    previous = next(link.provider_profile for link in user.linked_accounts
                                    if link.kind == kind and link.identifier == identifier)
                    if kind == "apple" or user.display_name != previous.get("display_name"):
                        refresh_name = ""
                refresh_email = email.strip()
                if kind == "apple" and user.email and (
                    profile.get("is_private_email") in (True, "true")
                    or refresh_email.lower().endswith(("@privaterelay.appleid.com", "@private.icloud.com"))
                ):
                    refresh_email = ""
                refreshed = _refresh_profile_from_provider(
                    user,
                    display_name=refresh_name,
                    email=refresh_email,
                    picture_url=picture_url.strip(),
                )
                if refreshed is not user:
                    refreshed = replace(refreshed, updated_at=self._clock())
                    self._store.put_user(refreshed)
                refreshed = self._attribute_recruitment(refreshed, invite_token=invite_token, invite_match_id=invite_match_id, visitor_id=visitor_id)
                return finish_login(refreshed), None
            def finish_link(account: User) -> User:
                account = self._attribute_recruitment(account, invite_token=invite_token,
                                                     invite_match_id=invite_match_id, visitor_id=visitor_id)
                return finish_login(account)

            links = tuple(a for a in user.linked_accounts if (a.kind, a.identifier) == (kind, identifier))
            return self._link_existing(as_user_id, user, links, finish_link)

    def _club_login(self, identifier: str, display_name: str, as_user_id: str | None) -> User:
        # A verified club code can only restore a Clubs identity or upgrade
        # its current guest. Never merge, promote a trusted contact or link
        # a regular provider, even if both email addresses are identical.
        with self._lock:
            guest = self.get_user(as_user_id) if as_user_id else None
            if guest and guest.account_type != "club":
                raise NotFoundError("user not found")
            existing = self._find_by_linked_account("club_email", identifier)
            if existing:
                user = self._resolve_replaced(existing)
                if user.account_type != "club" or (guest and guest.id != user.id):
                    raise ConflictError("Account changed. Verify the login again.")
                return user
            now = self._clock()
            link = LinkedAccount(kind="club_email", identifier=identifier, linked_at=now)
            if guest:
                if guest.linked_accounts:
                    raise ConflictError("Account changed. Verify the login again.")
                user = replace(guest, email=identifier, linked_accounts=(link,), updated_at=now)
                self._store.put_user(user)
                return user
            return self.create_user(account_type="club", display_name=_clean_display_name(display_name) or "Player",
                                    email=identifier, linked_accounts=(link,))

    def link_browser_account(self, *, caller_id: str, user_id: str, password: str):
        """The app browser has already completed sign-in and issued a session."""
        with self._lock:
            target = self._store.get_user(user_id)
            if target and target.account_type != "regular":
                raise NotFoundError("user not found")
            other = self.authenticate(user_id=user_id, password=password)
            if other.id == caller_id:
                return other, None
            return self._link_existing(caller_id, other, other.linked_accounts, lambda user: user)

    def _link_existing(self, caller_id: str, other: User, links: tuple[LinkedAccount, ...],
                       finish: Callable[[User], User]) -> tuple[User | LinkDecision, str | None]:
        current = self._require_user(caller_id)
        if current.replaced_by_user_id or not links:
            raise ConflictError("Account changed. Verify the login again.")
        self._check_merge_deletion(current, other)
        # Check before any sign-in reward. Include hidden and completed matches.
        if not other.token_balance and not self._has_link_history(other.id):
            return self._merge_link(current, other, finish)

        # Like OAuth callback tickets, these proofs are process-local, short
        # lived and single use. Never send the other session to the client.
        with self._link_lock:
            now = time.monotonic()
            self._pending_links = {k: v for k, v in self._pending_links.items() if v.deadline > now}
            if len(self._pending_links) >= 1000:
                raise ConflictError("Too many pending logins. Try again shortly.")
            ticket = secrets.token_urlsafe(32)
            self._pending_links[ticket] = _PendingLink(
                current.id, other.id, now + 600,
                tuple((a.kind, a.identifier, a.linked_at) for a in links), finish,
            )
        return LinkDecision(ticket, other.display_name, other.token_balance), None

    def _has_link_history(self, user_id: str) -> bool:
        return bool(self._store.list_matches_involving(user_id))

    def _merge_link(self, current: User, other: User, finish: Callable[[User], User]):
        source, into = self._merge_pair(other, current, prefer_first_as_source=True)
        return finish(self._merge_locked(source=source, into=into)), source.id

    def resolve_link(self, *, caller_id: str, ticket: str, action: Literal["keep", "switch", "merge"]):
        with self._link_lock:
            pending = self._pending_links.get(ticket)
            if not pending or pending.caller_id != caller_id or pending.deadline <= time.monotonic():
                raise ConflictError("This link request expired or was already used. Verify the login again.")
            del self._pending_links[ticket]
        if action == "keep":
            return None
        with self._lock:
            current = self._require_user(caller_id)
            other = self._require_user(pending.other_id)
            identities = {(a.kind, a.identifier, a.linked_at) for a in other.linked_accounts}
            if (current.replaced_by_user_id or other.replaced_by_user_id
                    or not identities.issuperset(pending.identities)):
                raise ConflictError("Account changed. Verify the login again.")
            if action == "switch":
                return pending.finish(other), None
            if action != "merge":
                raise InvalidRequestError("Unknown link action")
            return self._merge_link(current, other, pending.finish)

    def unlink_login(self, *, caller_id: str, kind: str, identifier: str) -> User:
        with self._lock:
            user = self._require_user(caller_id)
            if user.replaced_by_user_id or any(a.kind == "review" for a in user.linked_accounts):
                raise ConflictError("Cannot unlink this login")
            remaining = tuple(a for a in user.linked_accounts if (a.kind, a.identifier) != (kind, identifier))
            if len(remaining) == len(user.linked_accounts):
                raise NotFoundError("Login is no longer linked to this account")
            updated = replace(user, linked_accounts=remaining, updated_at=self._clock())
            self._store.put_user(updated)
            if kind == "google" and getattr(self._store, "scalable", False):
                from game_platform.messenger import update_google_contact
                update_google_contact(self, user.id, identifier, "")
            return updated

    def _grant_verified_login_bonus(self, user: User) -> User:
        """Award one verified-login reward per UTC day, with the lock held.

        The marker and balance are saved together; query mode commits them in
        the same transaction as identity linking and verification consumption.
        """
        if not user.linked_accounts:
            return user
        if user.unminted_reward_tokens:
            # Backfill: rewards earned as a guest (or in staked matches) are
            # minted once, now that the account can hold them. The ledger
            # entry id is deterministic, so a replay cannot mint twice.
            amount = user.unminted_reward_tokens
            if self._award_tokens(user, amount, reason="match_win", source=f"backfill:{user.id}"):
                user = self._credited_user(user, amount, unminted_reward_tokens=0, updated_at=self._clock())
                self._store.put_user(user)
        # Shared test wallets can start empty and must stay empty across sign-ins.
        if any(link.kind == "review" for link in user.linked_accounts):
            return user
        issued = core_rewards.lifetime_free_tokens_issued(user)
        first = not user.verified_login_bonus_granted
        today = self._clock().astimezone(dt.timezone.utc).date().isoformat()
        if issued >= 100 or not first and user.last_token_grant_day and user.last_token_grant_day >= today:
            return user
        amount = min(10, 100 - issued)
        self._record_token_movement(
            user, amount, reason="sign_in_bonus" if first else "daily_login",
        )
        user = self._credited_user(
            user, amount,
            verified_login_bonus_granted=True,
            free_tokens_granted=issued + amount,
            last_token_grant_day=today,
            updated_at=self._clock(),
        )
        self._store.put_user(user)
        return user

    def claim_daily_login(self, *, caller_id: str) -> User:
        """A retained verified session records a visit without logging out."""
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            return self._grant_verified_login_bonus(user)

    def merge_users(
        self,
        *,
        caller_id: str,
        from_user_id: str,
        into_user_id: str,
        into_password: str,
    ) -> User:
        """Merges [from_user_id] into [into_user_id]: matches (owner, seats,
        hidden flags and move authors) and linked accounts move over,
        then the source user is marked as replaced by the surviving user instead of
        being deleted, so its old credentials keep working as an alias of the
        survivor. The stronger login method always survives (google > phone >
        email > guest); on ties the requested direction is kept.

        The caller must prove control of BOTH accounts: they authenticate as the
        requested source user, and [into_password] must be the target's
        password. Otherwise anyone could merge their own account into a victim's
        public user id and, since the replaced account's credentials then resolve
        to the survivor, act as the victim. Returns the surviving user.
        """
        with self._lock:
            if from_user_id == into_user_id:
                raise InvalidRequestError("cannot merge a user into itself")
            source = self._require_user(from_user_id)
            if self._resolve_replaced(source).id != caller_id:
                raise ForbiddenError("only the source user can request the merge")
            target = self._require_user(into_user_id)
            # Reject an out-of-scope target before checking its credentials,
            # picking a survivor or starting backend-specific merge work.
            if source.account_type != target.account_type:
                raise NotFoundError("user not found")
            if not hmac.compare_digest(
                into_password.encode(), target.password.encode()
            ):
                raise ForbiddenError(
                    "into_password is not the target account's password"
                )
            source, target = self._merge_pair(
                source, target, prefer_first_as_source=True
            )
            return self._merge_locked(source=source, into=target)

    def _merge_pair(
        self, first: User, second: User, *, prefer_first_as_source: bool
    ) -> tuple[User, User]:
        """Resolves replaced users to their survivor and applies the survivor-rank rule.

        Returns (source, target): [source] is the user that will be marked as
        replaced by [target]. The higher-ranked login method survives; on ties
        the requested direction is kept. Raises InvalidRequestError when both
        resolve to the same user. The caller holds the lock.
        """
        first = self._resolve_replaced(first)
        second = self._resolve_replaced(second)
        if first.id == second.id:
            raise InvalidRequestError("cannot merge a user into itself")
        if _account_rank(second) > _account_rank(first):
            return first, second  # first is replaced by the stronger second
        if _account_rank(first) > _account_rank(second):
            return second, first  # second is replaced by the stronger first
        return (first, second) if prefer_first_as_source else (second, first)

    def _merge_locked(self, *, source: User, into: User) -> User:
        """Moves everything of [source] into [into], then marks [source] as replaced
        by [into] instead of deleting it. The source keeps its password and display
        name (so old credentials still authenticate and resolve to the survivor)
        but holds no matches, seats, moves, or linked accounts afterwards.
        Everyone [source] had replaced is repointed directly at [into] too, so
        there are never replacement chains. The caller holds the lock.
        """
        into = self._resolve_replaced(into)
        source = self._resolve_replaced(source)
        self._check_merge_deletion(source, into)
        if source.id == into.id:
            raise InvalidRequestError("cannot merge a user into itself")
        from_user_id, into_user_id = source.id, into.id
        for match in self._store.list_matches_involving(from_user_id):
            if match.status != "over" and match.seat_of(from_user_id) is not None and match.seat_of(into_user_id) is not None:
                raise ConflictError("wait until shared matches end before merging these accounts")
        for vote in self._store.list_user_game_votes(from_user_id):
            transfer_game_vote(self._store, vote, into)
        for assignment in self._store.list_experiment_assignments():
            if assignment.user_id != from_user_id:
                continue
            if self._store.get_experiment_assignment(
                user_id=into_user_id, experiment_id=assignment.experiment_id
            ) is None:
                self._store.put_experiment_assignment(
                    replace(assignment, user_id=into_user_id)
                )
            self._store.delete_experiment_assignment(
                user_id=from_user_id, experiment_id=assignment.experiment_id
            )
        for match in self._store.list_all_matches():
            updated = match
            if match.single_player_state is not None and match.owner_user_id == from_user_id:
                from game_platform.single_player import transfer_save
                updated = replace(updated, single_player_state=transfer_save(
                    match.single_player_state, from_user_id, into_user_id))
            if match.owner_user_id == from_user_id:
                updated = replace(updated, owner_user_id=into_user_id)
            if any(seat.user_id == from_user_id for seat in updated.seats):
                updated = replace(
                    updated,
                    seats=tuple(
                        replace(seat, user_id=into_user_id,
                                logic_player_id=match.player_id_of(seat))
                        if seat.user_id == from_user_id
                        else seat
                        for seat in updated.seats
                    ),
                )
            if from_user_id in updated.hidden_for_user_ids:
                updated = replace(
                    updated,
                    hidden_for_user_ids=(updated.hidden_for_user_ids - {from_user_id})
                    | {into_user_id},
                )
            if any(
                move.made_by_user_id == from_user_id for move in updated.moves
            ):
                updated = replace(
                    updated,
                    moves=tuple(
                        replace(move, made_by_user_id=into_user_id)
                        if move.made_by_user_id == from_user_id
                        else move
                        for move in updated.moves
                    ),
                )
            if any(timeout.user_id == from_user_id for timeout in updated.timeouts):
                updated = replace(updated, timeouts=tuple(
                    replace(timeout, user_id=into_user_id)
                    if timeout.user_id == from_user_id else timeout
                    for timeout in updated.timeouts
                ))
            if updated is not match:
                self._save(updated)
        for subscription in self._store.list_push_subscriptions(user_id=from_user_id):
            self._store.put_push_subscription(
                replace(subscription, user_id=into_user_id)
            )
        for invite in self._store.list_invites():
            updated_invite = invite
            if invite.created_by_user_id == from_user_id:
                updated_invite = replace(updated_invite, created_by_user_id=into_user_id)
            if invite.recipient_user_id == from_user_id:
                updated_invite = replace(updated_invite, recipient_user_id=into_user_id)
            if any(a.user_id == from_user_id for a in invite.acceptances):
                updated_invite = replace(
                    updated_invite,
                    acceptances=tuple(
                        replace(a, user_id=into_user_id) if a.user_id == from_user_id else a
                        for a in invite.acceptances
                    ),
                )
            if updated_invite is not invite:
                self._store.put_invite(updated_invite)
        have = {
            (account.kind, account.identifier) for account in into.linked_accounts
        }
        moved = tuple(
            account
            for account in source.linked_accounts
            if (account.kind, account.identifier) not in have
        )
        # Flatten: everyone the source had replaced, plus the source itself, now
        # points directly at the survivor. There are never replacement chains.
        absorbed = (from_user_id, *source.replaced_user_ids)
        replaced_ids = _dedupe((*into.replaced_user_ids, *absorbed))
        # Referral lookups resolve merged-away inviters to the survivor. If only
        # the source was invited, the survivor inherits that inviter when it can
        # do so without creating a cycle.
        invited_by = into.invited_by_user_id
        attribution = into
        if self._inviter_of(into) is None:
            source_inviter = self._inviter_of(source)
            if source_inviter is not None and not self._invited_by_descendant(
                inviter_id=source_inviter, user_id=into_user_id
            ):
                invited_by = source_inviter
                attribution = source
        today = self._utc_today()
        from game_platform.tournament_campaign import merge_visits

        owned_cosmetics, worn_cosmetics, refund = merged_cosmetics(into, source)
        self._record_token_movement(into, source.token_balance, reason="account_merged")
        self._record_token_movement(into, refund, reason="account_merged")
        into = replace(
            into,
            blocked_user_ids=into.blocked_user_ids | source.blocked_user_ids,
            block_guests=into.block_guests or source.block_guests,
            guest_block_prompt_seen=into.guest_block_prompt_seen or source.guest_block_prompt_seen,
            notifications_enabled=into.notifications_enabled and source.notifications_enabled,
            message_previews_enabled=into.message_previews_enabled and source.message_previews_enabled,
            sharing_consents=merge_sharing_consents(into.sharing_consents, source.sharing_consents),
            notification_prompt_seen=into.notification_prompt_seen or source.notification_prompt_seen,
            notification_reminder_after_ms=max(into.notification_reminder_after_ms, source.notification_reminder_after_ms),
            notifications=merge_user_notifications(into.notifications, source.notifications),
            linked_accounts=(*into.linked_accounts, *moved),
            token_balance=into.token_balance + source.token_balance + refund,
            unminted_reward_tokens=into.unminted_reward_tokens + source.unminted_reward_tokens,
            badge_dates={**source.badge_dates, **into.badge_dates},
            created_game_ids=_dedupe((*into.created_game_ids, *source.created_game_ids)),
            showcased_badges=_dedupe((*into.showcased_badges, *source.showcased_badges))[:3],
            game_ratings=ratings.merge_ratings(into.game_ratings, source.game_ratings),
            game_rated_counts={
                game: into.game_rated_counts.get(game, 0) + source.game_rated_counts.get(game, 0)
                for game in {*into.game_rated_counts, *source.game_rated_counts}
            },
            daily=engagement.merge(into.daily, source.daily, today),
            friend_ids=(into.friend_ids | source.friend_ids) - {into.id, *replaced_ids},
            restricted_chat_ids=(into.restricted_chat_ids | source.restricted_chat_ids
                                 | ((into.previous_opponent_ids | source.previous_opponent_ids)
                                    & (into.friend_ids | source.friend_ids))),
            previous_opponent_ids=(into.previous_opponent_ids | source.previous_opponent_ids)
            - {into.id, *replaced_ids} - into.friend_ids - source.friend_ids,
            opponent_groups_backfilled=(
                into.opponent_groups_backfilled and source.opponent_groups_backfilled
            ),
            verified_login_bonus_granted=(
                into.verified_login_bonus_granted or source.verified_login_bonus_granted
            ),
            free_tokens_granted=(
                core_rewards.lifetime_free_tokens_issued(into) + core_rewards.lifetime_free_tokens_issued(source)
            ),
            last_token_grant_day=max(
                (day for day in (into.last_token_grant_day, source.last_token_grant_day) if day),
                default=None,
            ),
            replaced_user_ids=replaced_ids,
            saved_game_ids=_dedupe((*into.saved_game_ids, *source.saved_game_ids)),
            tournament_campaign_visits=merge_visits(into.tournament_campaign_visits,
                                                    source.tournament_campaign_visits),
            recent_game_ids=_dedupe(
                (*into.recent_game_ids, *source.recent_game_ids)
            ),
            recent_games_backfilled=into.recent_games_backfilled and source.recent_games_backfilled,
            started_game_counts=None,  # Rebuild for the merged set of accounts.
            owned_cosmetic_ids=owned_cosmetics,
            claimed_cosmetic_collection_ids=tuple(dict.fromkeys((*into.claimed_cosmetic_collection_ids, *source.claimed_cosmetic_collection_ids))),
            equipped_cosmetic_ids=worn_cosmetics,
            invited_by_user_id=invited_by,
            invited_via_invite_token=attribution.invited_via_invite_token,
            invited_via_match_id=attribution.invited_via_match_id, invite_source=attribution.invite_source,
            updated_at=self._clock(),
        )
        self._store.put_user(into)
        engagement.reindex_merged_player(self._store, source, into)
        recruitment_history.mark_merged(self._store, source.id, into.id, at=self._clock())
        # The durable graph also collapses ancestry inside a merged account.
        # Keep the live pointer aligned, including an inviter deleted earlier.
        node = self._store.get_analytics("recruitment_nodes", into.id)
        if node is not None:
            parent, via = node.get("inviter_user_id"), node.get("via_match_id")
            token = next((account.invited_via_invite_token for account in (into, source)
                          if account.invited_by_user_id == parent and account.invited_via_match_id == via), None)
            into = replace(into, invited_by_user_id=parent,
                           invited_via_match_id=via, invited_via_invite_token=token, invite_source=node.get("invite_source") or (1 if via else None))
            self._store.put_user(into)
        # Never delete the source: mark it as replaced so its old credentials
        # keep authenticating, resolving to the survivor on every use. It keeps
        # its password and display name but holds nothing else.
        for uid in absorbed:
            old = self._store.get_user(uid)
            if old is None or old.id == into_user_id:
                continue
            if uid == from_user_id:
                self._record_token_movement(old, -old.token_balance, reason="account_merged")
                old = replace(
                    old,
                    replaced_by_user_id=into_user_id,
                    created_game_ids=(),
                    game_ratings={},
                    game_rated_counts={},
                    daily={},
                    friend_ids=frozenset(),
                    previous_opponent_ids=frozenset(),
                    restricted_chat_ids=frozenset(),
                    chat_consent_ids=frozenset(),
                    notifications=(),
                    linked_accounts=(),
                    tournament_campaign_visits={},
                    replaced_user_ids=(),
                    token_balance=0,
                    unminted_reward_tokens=0,
                    claimed_cosmetic_collection_ids=(),
                    owned_cosmetic_ids=(),
                    equipped_cosmetic_ids=(),
                    updated_at=self._clock(),
                )
            else:
                old = replace(
                    old,
                    replaced_by_user_id=into_user_id,
                    updated_at=self._clock(),
                )
            self._store.put_user(old)
        return into

    def _require_translatable(self, code: str | None, server_code: str | None = None) -> None:
        """translation.require_strings: client code that fails game_text.lint is refused,
        with the checker's problems in plain words. Games with no client code are exempt;
        the admin and migration paths and example data never call this."""
        if not self._require_game_strings or not code or not code.strip():
            return
        problems = game_text.lint(code, server_code)
        if problems:
            shown = "; ".join(problems[:5])
            if len(problems) > 5:
                shown += f"; and {len(problems) - 5} more"
            raise InvalidRequestError(f"the game's texts cannot be translated: {shown}")

    # Games (public versions; existing clients continue to publish with POST/PATCH).

    def create_game(
        self,
        *,
        name: str,
        game_code: str | None = None,
        description: str,
        rules: GameRules,
        alternative_names: tuple[str, ...] = (),
        hidden_alternative_names: tuple[str, ...] = (),
        category: str | None = None,
        popularity_score: float | None = None,
        match_display: dict[str, JsonValue] | None | object = UNSET,
        all_state_public: bool = False,
        pass_and_play_handoff: bool | None = None,
        code: str,
        server_code: str | None = None,
        game_schemas: dict[str, JsonValue] | None = None,
        import_package: dict[str, JsonValue] | None = None,
        _check_strings: bool = True,
    ) -> Game:
        if all_state_public and pass_and_play_handoff is not None:
            raise InvalidRequestError("pass_and_play_handoff is only for games with hidden state")
        if not isinstance((import_package or {}).get("declarative_ui"), dict):
            raise InvalidRequestError("HTML games are read-only; submit a declarative_ui package")
        server_code = server_code or None
        if _check_strings:
            self._require_translatable(code, server_code)
        if server_code is None:
            # Every game runs its logic on the server: a game without
            # server code cannot be created.
            raise InvalidRequestError("a game needs server_code")
        if game_schemas is None:
            raise InvalidRequestError(
                "a game with server code needs its game_schemas; give them when creating the game"
            )
        with self._lock:
            now = self._clock()
            game = Game(
                id=self._new_id(),
                version=1,
                name=name,
                description=description,
                alternative_names=alternative_names,
                hidden_alternative_names=hidden_alternative_names,
                category=category,
                popularity_score=popularity_score,
                match_display=None if match_display is UNSET else match_display,
                rules=rules,
                all_state_public=all_state_public,
                pass_and_play_handoff=pass_and_play_handoff,
                code=code,
                server_code=server_code,
                import_package=import_package,
                game_schemas=game_schemas,
                created_at=now,
                updated_at=now,
            )
            try:
                return self._store.add_game_version(game, assign_code=True, requested_game_code=game_code)
            except GameCodeTaken as exc:
                raise ConflictError(str(exc)) from exc
            except InvalidGameCode as exc:
                raise InvalidRequestError(str(exc)) from exc

    def import_agent_game(
        self,
        *,
        name: str,
        game_code: str | None = None,
        description: str,
        rules: GameRules,
        alternative_names: tuple[str, ...] | None = None,
        hidden_alternative_names: tuple[str, ...] | None = None,
        category: str | None = None,
        popularity_score: float | None = None,
        match_display: dict[str, JsonValue] | None | object = UNSET,
        all_state_public: bool = False,
        pass_and_play_handoff: bool | None | object = UNSET,
        code: str,
        server_code: str | None = None,
        game_schemas: dict[str, JsonValue] | None = None,
        import_package: dict[str, JsonValue] | None = None,
        existing_game_id: str | None = None,
        _expected_game: Game | None = None,
    ) -> Game:
        """Create a platform game or update the explicit game authorized by the caller."""
        with self._lock:
            existing = None
            if existing_game_id is not None:
                existing = self.find_game_by_id(existing_game_id)
                if existing is None:
                    raise InvalidRequestError(f"no game with id {existing_game_id}")
            if _expected_game is not None and existing != _expected_game:
                raise ConflictError("game changed during validation; retry the PATCH against its latest content")
            if existing is not None:
                game = self.update_game(
                    game_id=existing.id,
                    name=name,
                    description=description,
                    alternative_names=alternative_names,
                    hidden_alternative_names=hidden_alternative_names,
                    category=category,
                    popularity_score=popularity_score,
                    match_display=match_display,
                    allowed_player_counts=rules.allowed_player_counts,
                    supported_match_kinds=rules.supported_match_kinds,
                    allows_leave_mid_match=rules.allows_leave_mid_match,
                    allows_join_mid_match=rules.allows_join_mid_match,
                    all_state_public=all_state_public,
                    pass_and_play_handoff=pass_and_play_handoff,
                    code=code,
                    server_code=server_code,
                    game_schemas=game_schemas,
                    _publishing=True,
                    _import_package=import_package,
                )
                if not game.published:
                    self._store.set_game_published(game.id, True)
                    game = replace(game, published=True)
            else:
                game = self.create_game(
                    name=name,
                    game_code=game_code,
                    description=description,
                    alternative_names=alternative_names or (),
                    hidden_alternative_names=hidden_alternative_names or (),
                    category=category,
                    popularity_score=popularity_score,
                    match_display=match_display,
                    rules=rules,
                    all_state_public=all_state_public,
                    pass_and_play_handoff=None if pass_and_play_handoff is UNSET else pass_and_play_handoff,
                    code=code,
                    server_code=server_code,
                    game_schemas=game_schemas,
                    import_package=import_package,
                )
            return game

    def find_game_by_id(self, game_id: str) -> Game | None:
        """The non-deleted game with [game_id], published or not, or None."""
        if not game_id:
            return None
        with self._lock:
            game = self._store.get_game(game_id)
            return game if game is not None and not game.deleted else None

    def get_legacy_game_versions(
        self, game_id: str, *, caller_id: str | None = None
    ) -> list[Game]:
        """Retained HTML versions for migration, including a migrated game's history."""
        def read():
            current = self._get_game(game_id)
            if current.deleted or not current.published:
                raise NotFoundError("game not found")
            versions = [
                game for version in range(1, current.version + 1)
                if (game := self._store.get_game_version(game_id, version)) is not None
                and not game.is_declarative
            ]
            if not versions:
                raise NotFoundError("legacy game not found")
            return versions
        return self._plain_read(read)

    def get_game(
        self, game_id: str, *, caller_id: str | None = None, include_code: bool = True,
    ) -> Game:
        reader = self._store.get_game
        if not include_code:
            reader = getattr(self._store, 'get_game_without_code', reader)

        def read() -> Game:
            game = reader(game_id)
            if game is None or not game.is_declarative:
                raise NotFoundError('game not found')
            if not game.published:
                raise NotFoundError("game not found")
            return game

        return self._plain_read(read)

    def get_game_version(
        self, game_id: str, version: int, *, caller_id: str | None = None,
        include_code: bool = True, allow_stale_public_cover: bool = False,
    ) -> Game:
        """Old versions stay available, even after the game is deleted, because matches
        created with them still need their code. Covers can skip code loading and
        use the ordinary read cache; the same visibility checks still apply."""
        reader = self._store.get_game_version
        if not include_code:
            reader = getattr(self._store, "get_game_cover_metadata", reader)

        def read() -> Game:
            game = reader(game_id, version)
            if game is None and allow_stale_public_cover and version > 0:
                current_reader = getattr(self._store, "get_game_without_code", self._store.get_game)
                current = current_reader(game_id)
                if (current and current.is_declarative and current.published and not current.deleted
                        and version < current.version and current.cover_digest):
                    return current
            if game is None or not game.is_declarative:
                raise NotFoundError("game version not found")
            if not game.published:
                if caller_id is None or not (self._store.has_game_membership(caller_id, game_id, version)
                    if getattr(self._store, "scalable", False) else any(
                    match.game_id == game_id and match.game_version == version
                    for match in self._store.list_matches_involving(caller_id)
                )):
                    raise NotFoundError("game version not found")
            return game

        return self._plain_read(read)

    def get_game_versions(
        self, refs: list[tuple[str, int]], *, caller_id: str | None = None
    ) -> list[Game]:
        """The game versions for [refs] ((game_id, version) pairs), in request
        order, skipping any that don't exist or aren't visible to the caller.

        Backs the portal's batched version fetch: one API call instead of one
        request per game on screen. Every ref goes through [get_game_version],
        so the visibility rules are exactly the single-fetch ones.
        """
        games = []
        for game_id, version in refs:
            try:
                games.append(
                    self.get_game_version(game_id, version, caller_id=caller_id)
                )
            except NotFoundError:
                continue
        return games

    def game_strings(
        self, game_id: str, version: int, locale: str, *, caller_id: str | None = None
    ) -> GameStrings:
        """The texts of one game version in [locale]: its name, its description and its
        string table. Texts are translated the first time they are asked for and
        remembered. Anything that cannot be translated is returned as the game wrote it, so
        this never fails because of the translator."""
        game = self.get_game_version(game_id, version, caller_id=caller_id)
        try:
            table = game_text.extract_strings(game.code)
        except game_text.StringsError:
            table = None
        warnings = game_text.lint(game.code)
        prepared = self._prepared_translation(game, i18n.normalize_locale(locale) or i18n.DEFAULT_LOCALE, table or {})
        if prepared:
            return GameStrings(game_id=game.id, game_version=game.version,
                locale=i18n.normalize_locale(locale) or i18n.DEFAULT_LOCALE, status='translated',
                name=public_game_text(game, prepared['display_name']),
                description=public_game_text(game, prepared['short_description']),
                strings={key: public_game_text(game, text) for key, text in prepared['client_strings'].items()}, translatable=table is not None, warnings=warnings)
        # Not under the platform's lock: translating may wait for Google.
        translated = self._translation.translate(
            [game.name, game.description, *(table or {}).values()], locale
        )
        shown = lambda text: translated.texts.get(text, text)  # noqa: E731
        return GameStrings(
            game_id=game.id,
            game_version=game.version,
            locale=i18n.normalize_locale(locale) or i18n.DEFAULT_LOCALE,
            status=translated.status,
            name=public_game_text(game, shown(game.name)),
            description=public_game_text(game, shown(game.description)),
            strings={key: public_game_text(game, shown(text)) for key, text in (table or {}).items()},
            translatable=table is not None,
            warnings=warnings,
        )

    def _game_message_error(self, game: Game, message: str) -> GameMessageError:
        """The 400 for a move the game's server rejected with [message]."""
        found = None
        try:
            found = game_messages.match(self._templates_of(game), message)
        except Exception:  # noqa: BLE001 - a text we cannot match is shown as written
            logging.getLogger(__name__).exception("matching a game message failed")
        return GameMessageError(
            message,
            game_id=game.id,
            game_version=game.version,
            key=found.key if found else None,
            template=found.template if found else None,
            params=found.params if found else None,
        )

    def _templates_of(self, game: Game) -> tuple[game_messages.Template, ...]:
        cache_key = (game.id, game.version)
        templates = self._server_templates.get(cache_key)
        if templates is None:
            try:
                table = game_text.extract_strings(game.code or "")
            except game_text.StringsError:
                table = None
            templates = game_messages.compile_templates(table)
            if game.code:
                self._server_templates[cache_key] = templates
        return templates

    def translate_game_message(self, error: GameMessageError, locale: str) -> str | None:
        """The text of [error] in [locale] (the matching template translated, the captured
        values put back as written), or None when it stays as the game wrote it: English, no
        matching template, no translator, a translation that failed. Never raises."""
        try:
            if error.template is None or i18n.normalize_locale(locale) in (None, i18n.DEFAULT_LOCALE):
                return None
            code = i18n.normalize_locale(locale)
            game = self._plain_read(lambda: self._store.get_game_version(error.game_id, error.game_version))
            prepared = self._prepared_translation(game, code) if game is not None else None
            own_text = prepared["client_strings"].get(error.key) if prepared and error.key is not None else None
            if own_text:
                return game_messages.fill(own_text, error.params)
            translated = self._translation.translate([error.template], locale)
            text = translated.texts.get(error.template)
            if not text:
                return None
            return game_messages.fill(text, error.params)
        except Exception:  # noqa: BLE001 - translation must never fail a request
            logging.getLogger(__name__).exception("translating a game message failed")
            return None

    @staticmethod
    def _prepared_translation(game: Game, locale: str, table: dict[str, str] | None = None) -> dict[str, Any] | None:
        """Author translations are scoped to their game, never global text hashes."""
        package = game.import_package
        translations = package.get("translations") if isinstance(package, dict) else None
        prepared = translations.get(locale) if isinstance(translations, dict) else None
        if not isinstance(prepared, dict) or not all(
            isinstance(prepared.get(field), str) for field in ("display_name", "short_description")
        ):
            return None
        strings = prepared.get("client_strings")
        if not isinstance(strings, dict) or not all(isinstance(value, str) for value in strings.values()):
            return None
        if table is not None and set(strings) != set(table):
            return None
        return prepared

    @staticmethod
    def _translation_status(statuses: Sequence[str]) -> str:
        if not statuses or all(status == "source" for status in statuses):
            return "source"
        if all(status in ("translated", "source") for status in statuses):
            return "translated"
        return "partial" if any(status in ("translated", "partial") for status in statuses) else "unavailable"

    def translation_bundle(self, locale: str, *, request_translation: bool = True) -> TranslationBundle:
        """The names, descriptions and string tables of the published games in [locale],
        all at once. Reads only memory once the games are known (the translations are in
        memory, and so are the tables of versions seen before). Texts without a translation
        are asked from the translator in the background; this waits for it only for a
        short while, and returns the originals for what is still missing, with a status."""
        code = i18n.normalize_locale(locale)
        if code is None:
            raise NotFoundError(f"language not supported: {locale}")
        return self._render_translation_bundle(
            code, *self._bundle_sources(), request_translation=request_translation,
        )

    def startup_bundle_renderer(self) -> Callable[[str], TranslationBundle]:
        """Share one source snapshot across locales in a single offline preload.

        Keep the cache local to this batch. A later preload or live refresh must
        read current publication and translation metadata. Failed loads retry
        on the next locale.
        """
        sources = cache(self._bundle_sources)

        def render(code: str) -> TranslationBundle:
            return self._render_translation_bundle(code, *sources(), request_translation=False)

        return render

    def _bundle_sources(self) -> tuple[list[Game], dict[str, dict[str, str] | None]]:
        # Never hold the table lock between pages or while pacing a refresh.
        games = self._bundle_published_games()
        prefetch = getattr(self._store, 'prefetch_game_versions', None)
        tables = {}
        prefetched = False
        for offset in range(0, len(games), 32):
            batch = games[offset:offset + 32]
            if prefetched and any(not game.code and (game.id, game.version) not in self._bundle_tables
                                  for game in batch):
                pause_refresh(1)
            # Coalesce concurrent locales and extract each batch while its
            # code is still hot in the bounded deployment read cache.
            with self._bundle_source_lock:
                missing = [(game.id, game.version) for game in batch
                           if not game.code and (game.id, game.version) not in self._bundle_tables]
                if prefetch is not None and missing:
                    self._plain_read(lambda: prefetch(missing))
                    prefetched = True
                tables.update((game.id, self._bundle_table(game)) for game in batch)
        return games, tables

    def _render_translation_bundle(
        self, code: str, games: list[Game], tables: dict[str, dict[str, str] | None],
        *, request_translation: bool,
    ) -> TranslationBundle:
        prepared = {game.id: self._prepared_translation(game, code, tables[game.id]) for game in games}
        wanted = [
            text
            for game in games if prepared[game.id] is None
            for text in (game.name, game.description, *(tables[game.id] or {}).values())
        ]
        translated = (self._translate_for_bundle(wanted, code) if request_translation
                      else self._translation.translate(wanted, code, remote=False))
        shown = lambda text: translated.texts.get(text, text)  # noqa: E731

        def status_of(texts: list[str]) -> str:
            if translated.status == "source":
                return "source"
            known = [text for text in texts if text.strip() and text in translated.texts]
            wanted_here = [text for text in texts if text.strip()]
            if len(known) == len(wanted_here):
                return "translated"
            return "partial" if known else "unavailable"

        entries = {}
        for game in paced_rows(games):
            table = tables[game.id]
            texts = [game.name, game.description, *(table or {}).values()]
            own = prepared[game.id]
            strings = own["client_strings"] if own else {key: shown(text) for key, text in (table or {}).items()}
            entries[game.id] = BundleGame(
                version=game.version,
                name=public_game_text(game, own["display_name"] if own else shown(game.name)),
                description=public_game_text(game, own["short_description"] if own else shown(game.description)),
                status=("source" if code == i18n.DEFAULT_LOCALE else "translated") if own else status_of(texts),
                translatable=table is not None,
                strings={key: public_game_text(game, text) for key, text in strings.items()},
            )
        return TranslationBundle(locale=code, status=self._translation_status([entry.status for entry in entries.values()]), games=entries)

    def _bundle_published_games(self) -> list[Game]:
        # The single-writer store already holds the published text and
        # translations. Avoid decoding every game's UI and tests on refresh.
        resident = getattr(self._store, "resident_public_games", None)
        if resident is not None and (games := resident()) is not None:
            return games
        # QueryStore already refreshes the public catalog queries in the
        # background and invalidates them on a local visibility change.
        if getattr(self._store, "public_game_payload", None) is not None:
            return self.list_games(include_code=False)
        now = time.monotonic()
        cached = self._bundle_games
        if cached is not None and now < cached[0]:
            return cached[1]
        # Games without their code where the store can: the code is only needed for the
        # string table, which is remembered per version.
        lister = getattr(self._store, "list_games_without_code", None) or self._store.list_games
        games = [game for game in self._plain_read(lambda: lister())
                 if game.is_declarative]
        self._bundle_games = (now + self._bundle_games_ttl_seconds, games)
        return games

    def _plain_read(self, read: Callable[[], Any]) -> Any:
        """Runs a read of the store. A scalable store (Firestore queries) reads without a
        transaction, so the platform lock, which would open one, is not taken for it."""
        if getattr(self._store, "scalable", False):
            return read()
        with self._lock:
            return read()

    def _bundle_table(self, game: Game) -> dict[str, str] | None:
        key = (game.id, game.version)
        if key not in self._bundle_tables:
            # A version's code never changes, so its table is read once.
            code = game.code
            if not code:
                full = self._plain_read(lambda: self._store.get_game_version(game.id, game.version))
                code = full.code if full is not None else ""
            try:
                table = game_text.extract_strings(code)
            except game_text.StringsError:
                table = None
            self._bundle_tables[key] = (table,)
        return self._bundle_tables[key][0]

    def _translate_for_bundle(self, texts: list[str], code: str) -> Any:
        """Translations of [texts], waiting at most [bundle_wait_seconds] for the
        translator. What it translates after that is there for the next request."""
        found = self._translation.translate(texts, code, remote=False)
        if found.status in ("translated", "source") or not self._translation.enabled:
            return found
        with self._bundle_jobs_lock:
            job = self._bundle_jobs.get(code)
            if job is None or job.is_set():
                job = self._bundle_jobs[code] = threading.Event()

                def run(done: threading.Event = job) -> None:
                    try:
                        self._translation.translate(texts, code)
                    except Exception:  # noqa: BLE001 - a background job must not die loudly
                        logging.getLogger(__name__).exception("bundle translation failed")
                    finally:
                        done.set()

                threading.Thread(target=run, name=f"bundle-translate-{code}", daemon=True).start()
        job.wait(self._bundle_wait_seconds)
        return self._translation.translate(texts, code, remote=False)

    def list_translations(self, locale: str | None = None) -> list[Translation]:
        """Every remembered translation (of one language), for the backoffice."""
        return sorted(self._store.list_translations(locale), key=lambda item: (item.locale, item.source))

    def set_translation(self, *, locale: str, source: str, text: str) -> Translation:
        """An administrator's translation of [source], which replaces a machine one and is
        never replaced by one again."""
        code = i18n.normalize_locale(locale)
        if code is None or code == i18n.DEFAULT_LOCALE:
            raise InvalidRequestError(f"{locale!r} is not a language that texts are translated into")
        if not source.strip() or not text.strip():
            raise InvalidRequestError("both the text and its translation are needed")
        if translation_module.placeholders_of(text) != translation_module.placeholders_of(source):
            raise InvalidRequestError("the translation must keep the text's placeholders (the words in curly braces)")
        translation = Translation(
            locale=code,
            source_hash=translation_module.text_hash(source),
            source=source,
            text=text,
            provider="manual",
            created_at=self._clock(),
            reviewed=True,
        )
        self._store.put_translations([translation])
        return translation

    def set_translations(self, *, translations: Sequence[tuple[str, str, str]]) -> list[Translation]:
        """Stores administrator-supplied global translations in one write.

        Game authors must keep their translations in their own import package.
        Every triple is checked the way [set_translation]
        checks one: the locale must be a language texts are translated into, both texts
        must be non-empty, and the translation must keep the source's placeholders.
        English is the source language, so it is never a target here."""
        records = self._translation_records(translations)
        if records:
            self._store.put_translations(records)
        return records

    def _translation_records(self, translations: Sequence[tuple[str, str, str]]) -> list[Translation]:
        """Validate a complete batch without persisting any of its entries."""
        records: list[Translation] = []
        for locale, source, text in translations:
            code = i18n.normalize_locale(locale)
            if code is None or code == i18n.DEFAULT_LOCALE:
                raise InvalidRequestError(f"{locale!r} is not a language that texts are translated into")
            if not source.strip() or not text.strip():
                raise InvalidRequestError("both the text and its translation are needed")
            if translation_module.placeholders_of(text) != translation_module.placeholders_of(source):
                raise InvalidRequestError("the translation must keep the text's placeholders (the words in curly braces)")
            records.append(Translation(
                locale=code,
                source_hash=translation_module.text_hash(source),
                source=source,
                text=text,
                provider="manual",
                created_at=self._clock(),
                reviewed=True,
            ))
        return records

    def delete_translation(self, locale: str, source_hash: str) -> None:
        """Forgets a translation: the text is translated again next time it is asked for."""
        self._store.delete_translation(locale, source_hash)

    def games_text(self, locale: str) -> tuple[str, dict[str, dict[str, str]]]:
        """(status, {game id: {"name", "description"}}) for the published games, in [locale]:
        what a portal shows on its game cards. Like [game_strings], it never fails because
        of the translator."""
        games = self.list_games(include_code=False)
        code = i18n.normalize_locale(locale) or i18n.DEFAULT_LOCALE
        prepared = {game.id: self._prepared_translation(game, code) for game in games}
        fallback = [game for game in games if prepared[game.id] is None]
        translated = self._translation.translate(
            [text for game in fallback for text in (game.name, game.description)], locale
        )
        shown = lambda text: translated.texts.get(text, text)  # noqa: E731
        status = self._translation_status([
            *([translated.status] if fallback else []),
            *("source" if code == i18n.DEFAULT_LOCALE else "translated" for game in games if prepared[game.id] is not None),
        ])
        return status, {
            game.id: {
                "name": prepared[game.id]["display_name"] if prepared[game.id] else shown(game.name),
                "description": prepared[game.id]["short_description"] if prepared[game.id] else shown(game.description),
            }
            for game in games
        }

    def unpublish_game(self, *, game_id: str) -> Game:
        # No drafts anymore: unpublishing is a pure flag flip. Re-publishing
        # happens through the authenticated PATCH update path.
        with self._lock:
            game = self._get_writable_game(game_id)
            if not game.is_declarative:
                raise InvalidRequestError("HTML games are read-only; submit a declarative_ui package")
            if game.deleted:
                raise NotFoundError("game not found")
            self._store.set_game_published(game_id, False)
            return self._get_game(game_id)

    def list_games(
        self, *, query: str = '', include_code: bool = True,
    ) -> list[Game]:
        """Published platform games. A [query] matches names, search aliases
        and descriptions, ignoring case."""
        words = query.casefold().split()
        reader = self._store.list_games
        if not include_code:
            reader = getattr(self._store, 'list_games_without_code', reader)
        games = self._plain_read(lambda: reader())
        return [game for game in games
                if game.is_declarative and all(
                    word in ' '.join((game.name, game.description, *game.alternative_names,
                                      *game.hidden_alternative_names)).casefold()
                    for word in words)]

    def game_catalog(self) -> GameCatalog:
        cached = getattr(self._store, "game_catalog", None)
        if cached is not None:
            return cached()
        read = getattr(self._store, "list_games_without_code", self._store.list_games)
        games, weekly_players = self._plain_read(lambda: (read(), self._store.list_weekly_players()))
        catalog = GameCatalog.build(games)
        catalog.weekly_players.update(weekly_players)
        return catalog

    def current_public_games(self) -> dict[str, Game]:
        current = getattr(self._store, "current_public_games", None)
        if current is not None:
            return current()
        # Local stores also need the public translations omitted by the carousel.
        from game_platform.agent_reference import project_games
        games = self.list_games(include_code=False)
        return project_games(games, GameCatalog.build(games))

    def page_game_category(self, category: str, *, limit: int, cursor: str | None,
                           catalog: GameCatalog | None = None) -> Page[Game]:
        page_size(limit)
        from game_platform.app_content import sources_for
        sources = sources_for(category)
        scope = ["game-category", category]
        if sources != (category,):
            scope.append(list(sources))
        start = int(decode_cursor(scope, cursor) or 0)
        if start < 0:
            raise ValueError("invalid game category cursor")
        if catalog is None:
            catalog = self.game_catalog()
        if any(key not in catalog.rows for key in sources):
            raise NotFoundError("game category not found")
        now = self._clock()
        ids = tuple(dict.fromkeys(game for key in sources for game in catalog.category_ids(key, now=now)))
        return self._page_catalog_games(catalog, ids, scope, start, limit)

    @staticmethod
    def _page_catalog_games(catalog: GameCatalog, ids: tuple[str, ...], scope: object,
                            start: int, limit: int) -> Page[Game]:
        end = start + limit
        return Page(
            [catalog.games[game_id] for game_id in ids[start:end]],
            encode_cursor(scope, str(end)) if end < len(ids) else None,
        )

    def page_popular_games(self, *, limit: int, cursor: str | None,
                           catalog: GameCatalog | None = None) -> Page[Game]:
        page_size(limit)
        scope = ["weekly-popular-games", getattr(self._store, "namespace", None)]
        start = int(decode_cursor(scope, cursor) or 0)
        if start < 0:
            raise ValueError("invalid popularity cursor")
        if catalog is None:
            catalog = self.game_catalog()
        return self._page_catalog_games(catalog, catalog.popular_ids(now=self._clock()), scope, start, limit)

    def _record_started_match_activity(self, match: Match) -> None:
        for user_id in match.human_user_ids:
            self._record_recent_game_for_user(user_id, match.game_id, occurred_at=match.updated_at, start=match)
        if match.effective_match_kind == "multiplayer":
            self._record_previous_opponents(
                match.active_human_user_ids,
                friends=match.matchmaking_elo_floor is None and not match.tournament_id and not match.club_id,
            )

    def _opponent_account(self, user_id: str) -> User | None:
        user = self._store.get_user(user_id)
        try:
            return self._resolve_replaced(user) if user is not None else None
        except (NotFoundError, AccountDeletionInProgressError):
            return None

    def _record_previous_opponents(
        self, user_ids: Iterable[str], *, friends: bool, joining_user_id: str | None = None,
    ) -> None:
        users = {}
        for user_id in user_ids:
            if (user := self._opponent_account(user_id)) is not None:
                users[user.id] = user
        for user in users.values():
            opponents = users.keys() - {user.id}
            if joining_user_id is not None and user.id != joining_user_id:
                opponents &= {joining_user_id}
            friend_ids = user.friend_ids | opponents if friends else user.friend_ids
            random_ids = (user.previous_opponent_ids | opponents) - friend_ids
            if friend_ids != user.friend_ids or random_ids != user.previous_opponent_ids:
                self._store.put_user(replace(
                    user, friend_ids=friend_ids, previous_opponent_ids=random_ids,
                    restricted_chat_ids=(user.restricted_chat_ids | user.previous_opponent_ids) - random_ids,
                ))

    def _record_recent_game_for_user(
        self, user_id: str, game_id: str, *, occurred_at: dt.datetime | None = None, start: Match | None = None
    ) -> None:
        """Moves [game_id] to the front of a user's played-game history."""
        user = self._store.get_user(user_id)
        if user is None:
            return
        user = self._resolve_replaced(user)
        if start:
            web_funnel.match_started(self._store, user, start)
        recent = _dedupe((game_id, *user.recent_game_ids))
        # Count one independent start after a verified challenge. A replay
        # of the same seed or a delayed upload of an older match is excluded.
        replay = False
        if start and user.last_challenge:
            featured, seed, completed = user.last_challenge
            if (featured == game_id and completed < start.created_at <= completed + dt.timedelta(days=7)
                    and (start.single_player_state or {}).get("practiceSeed") != seed):
                user = replace(user, last_challenge=None)
                replay = True
                portal_analytics.after_commit(self._store, "challenge_replay")
        counts = user.started_game_counts
        if start and counts is not None:
            counts = {**counts, game_id: counts.get(game_id, 0) + 1}
        if replay or recent != user.recent_game_ids:
            self._store.put_user(replace(user, recent_game_ids=recent, started_game_counts=counts,
                                         updated_at=occurred_at or self._clock()))
        elif start and (counts is not None or getattr(self._store, "scalable", False)):
            # Even before counts exist, advance the query store's document
            # revision so a concurrent scan retries. Preserve the profile timestamp.
            self._store.put_user(replace(user, started_game_counts=counts))

    def update_game(
        self,
        *,
        game_id: str,
        name: str | None = None,
        description: str | None = None,
        alternative_names: tuple[str, ...] | None = None,
        hidden_alternative_names: tuple[str, ...] | None = None,
        category: str | None = None,
        popularity_score: float | None = None,
        match_display: dict[str, JsonValue] | None | object = UNSET,
        allowed_player_counts: tuple[int, ...] | None = None,
        supported_match_kinds: tuple[MatchKind, ...] | None | object = UNSET,
        allows_leave_mid_match: bool | None = None,
        allows_join_mid_match: bool | None = None,
        all_state_public: bool | None = None,
        pass_and_play_handoff: bool | None | object = UNSET,
        code: str | None = None,
        server_code: str | None | object = UNSET,
        game_schemas: dict[str, JsonValue] | None | object = UNSET,
        _publishing: bool = False,
        _import_package: Any = UNSET,
    ) -> Game:
        """Updates the latest game. Changes to its playable package create a new version.

        Fields left as [None] are unchanged, except [server_code]: it is
        unchanged unless a value is passed explicitly, and it can never be
        removed — every game runs its logic on the server.
        """
        with self._lock:
            game = self._get_writable_game(game_id)
            if not game.published and not _publishing:
                raise ConflictError("game is unpublished; use PATCH /games/{game_id} to publish it")
            server_code_value = (
                game.server_code
                if server_code is UNSET
                else server_code or None
            )
            if server_code_value is None:
                raise InvalidRequestError(
                    "a game needs server_code; it cannot be removed"
                )
            game_schemas_value = game.game_schemas if game_schemas is UNSET else game_schemas
            rules = game.rules
            public_state = game.all_state_public if all_state_public is None else all_state_public
            handoff = pass_and_play_handoff
            if handoff is UNSET:
                handoff = None if public_state else game.pass_and_play_handoff
            if public_state and handoff is not None:
                raise InvalidRequestError("pass_and_play_handoff is only for games with hidden state")
            updated = replace(
                game,
                name=name if name is not None else game.name,
                alternative_names=game.alternative_names if alternative_names is None else alternative_names,
                hidden_alternative_names=game.hidden_alternative_names
                if hidden_alternative_names is None else hidden_alternative_names,
                category=game.category if category is None else category,
                popularity_score=game.popularity_score if popularity_score is None else popularity_score,
                match_display=game.match_display if match_display is UNSET else match_display,
                description=description
                if description is not None
                else game.description,
                all_state_public=public_state,
                pass_and_play_handoff=handoff,
                rules=GameRules(
                    allowed_player_counts=allowed_player_counts
                    if allowed_player_counts is not None
                    else rules.allowed_player_counts,
                    supported_match_kinds=(rules.supported_match_kinds
                                           if supported_match_kinds is UNSET else supported_match_kinds),
                    allows_leave_mid_match=allows_leave_mid_match
                    if allows_leave_mid_match is not None
                    else rules.allows_leave_mid_match,
                    allows_join_mid_match=allows_join_mid_match
                    if allows_join_mid_match is not None
                    else rules.allows_join_mid_match,
                ),
                import_package=game.import_package if _import_package is UNSET else _import_package,
                code=code if code is not None else game.code,
                server_code=server_code_value,
                game_schemas=game_schemas_value,
            )
            if not updated.is_declarative:
                raise InvalidRequestError("HTML games are read-only; submit a declarative_ui package")
            if updated.game_schemas is None:
                raise InvalidRequestError(
                    "a game with server code needs its game_schemas; give them when updating the game"
                )
            if updated == game:
                return game
            if (
                _import_package is UNSET
                and (game.import_package or {}).get("declarative_ui") is not None
                and (
                    updated.code != game.code
                    or updated.server_code != game.server_code
                    or updated.game_schemas != game.game_schemas
                    or updated.rules != game.rules
                )
            ):
                # The portable scene contract lives with the tested import
                # package. A partial code/rules patch would leave native hosts
                # rendering the previous spec against a different game.
                raise InvalidRequestError(
                    "Update declarative game code, rules or schemas through "
                    "PATCH /games/{game_id} over loopback"
                )
            server_contract_changed = (
                updated.server_code != game.server_code
                or updated.game_schemas != game.game_schemas
                or updated.rules != game.rules
                or (updated.import_package or {}).get("unit_tests")
                != (game.import_package or {}).get("unit_tests")
            )
            client_code_changed = updated.code != game.code
            if client_code_changed:
                self._require_translatable(updated.code, updated.server_code)
            if server_contract_changed:
                self._gate_server_code(
                    game_id,
                    updated.server_code,
                    updated.rules,
                    updated.game_schemas,
                    contract=(updated.import_package or {}).get("unit_tests")
                    if _import_package is not UNSET
                    else None,
                    public_rules_state=updated.public_rules_state,
                )
            # Matches and offline clients pin the executable package and its
            # state-visibility policy to a game version.
            playable_package_changed = (
                server_contract_changed
                or client_code_changed
                or updated.all_state_public != game.all_state_public
                or updated.public_rules_state != game.public_rules_state
                or updated.pass_and_play_handoff != game.pass_and_play_handoff
                or (updated.import_package or {}).get("declarative_ui")
                != (game.import_package or {}).get("declarative_ui")
            )
            updated = replace(updated, updated_at=self._clock())
            if playable_package_changed:
                updated = replace(updated, version=game.version + 1, version_published_at=updated.updated_at)
                updated = self._store.add_game_version(updated, assign_code=not game.is_declarative)
            else:
                self._store.put_game_version(updated)
            return updated

    def delete_game(self, *, game_id: str) -> None:
        with self._lock:
            game = self._get_writable_game(game_id)
            if not game.is_declarative:
                raise InvalidRequestError("HTML games are read-only; submit a declarative_ui package")
            self._store.delete_game(game_id)

    # Matches

    def create_match(
        self,
        *,
        caller_id: str,
        game_id: str,
        bet_per_player: int = 0,
        turn_seconds: int | None = None,
        timing: MatchTiming | None = None,
        client_match_id: str | None = None,
        target_player_count: int | None = None,
    ) -> Match:
        """[turn_seconds] makes a speed match (see SPEED_TURN_SECONDS); None is a
        regular match with no time limit."""
        with self._lock:
            effective_turn = timing.turn_seconds if timing is not None else turn_seconds
            if client_match_id is not None:
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", client_match_id):
                    raise InvalidRequestError("invalid client_match_id")
                self._check_client_match_not_deleted(client_match_id)
                previous = self._store.get_match(client_match_id)
                if previous is not None:
                    if previous.matchmaking_elo_floor is not None or (
                            previous.owner_user_id, previous.game_id, previous.bet_per_player,
                            previous.turn_seconds, previous.target_player_count, previous.timing) != (
                                caller_id, game_id, bet_per_player, effective_turn, target_player_count, timing):
                        raise ConflictError("client_match_id is already used by a different match")
                    return previous
            if turn_seconds is not None and (
                type(turn_seconds) is not int or turn_seconds not in SPEED_TURN_SECONDS
            ):
                raise InvalidRequestError(
                    "turn_seconds must be 60, 180 or 600 (or null for a regular match)"
                )
            game = self._get_live_game(game_id)
            if not game.published:
                raise NotFoundError("game not found")
            if type(bet_per_player) is not int or not 0 <= bet_per_player <= 1000000:
                raise InvalidRequestError("invalid token stake")
            if game.rules.max_players == 1 and (bet_per_player or turn_seconds is not None or timing is not None):
                raise InvalidRequestError("single-player matches have no stakes or server clock")
            if target_player_count is not None and (
                type(target_player_count) is not int or target_player_count < 2
                or target_player_count not in game.rules.allowed_player_counts
            ):
                raise InvalidRequestError("the target player count must be supported by the game")
            return self._new_match(
                game,
                caller_id=caller_id,
                bet_per_player=bet_per_player,
                turn_seconds=effective_turn,
                timing=timing,
                client_match_id=client_match_id,
                target_player_count=target_player_count,
            )

    def get_game_by_code(self, game_code: str, *, include_code: bool = True, backfill: bool = False) -> Game:
        if not is_valid_game_code(game_code):
            raise NotFoundError("game not found")
        game_id = self._plain_read(lambda: self._store.game_id_by_code(game_code))
        if game_id is None and backfill:
            self._store.ensure_game_codes()
            game_id = self._plain_read(lambda: self._store.game_id_by_code(game_code))
        if game_id is None:
            raise NotFoundError("game not found")
        game = self.get_game(game_id, include_code=include_code)
        if game.deleted:
            raise NotFoundError("game not found")
        return game

    def community_game(self, game_code: str, player_count: int | None = None) -> tuple[Game, int]:
        game = self.get_game_by_code(game_code, include_code=False, backfill=True)
        supported = game.rules.community_player_counts
        if not supported or (player_count is not None and player_count not in supported):
            raise NotFoundError("the target player count must be supported by the game")
        return game, player_count if player_count is not None else supported[0]

    def match_community(self, *, caller_id: str, game_id: str, target_player_count: int) -> Match:
        with self._lock:
            self._resolve_replaced(self._require_user(caller_id))
            return self._open_community_match(game_id, target_player_count)

    def _open_community_match(
        self, game_id: str, player_count: int,
    ) -> Match:
        """Join the active round or initialize its successor under the store lock."""
        game = self._get_live_game(game_id)
        if not game.published:
            raise NotFoundError("game not found")
        current = self._store.get_community_match(game_id, player_count)
        if current is not None and current.status == "ongoing":
            return current
        kind = "pass_and_play" if player_count == 1 else "multiplayer"
        if not game.is_declarative:
            raise InvalidRequestError("HTML games no longer support matches")
        if not game.server_code:
            raise InvalidRequestError("a game needs server_code")
        if (not game.rules.supports_match_kind(kind)
                or player_count not in game.rules.allowed_player_counts):
            raise InvalidRequestError("the target player count must be supported by the game")

        match_id = self._new_id()
        now = self._clock()
        match = Match(
            id=match_id, game_id=game.id, game_version=game.version, owner_user_id="",
            match_kind="multiplayer", community_match=True, target_player_count=player_count,
            status="waiting_for_players", state=None, turn_of_player_indices=None,
            end_reason=None, moves=(), hidden_for_user_ids=frozenset(),
            created_at=now, updated_at=now, seed=self._new_seed(), seed_version=3,
            seats=tuple(
                Seat(player_index=index, kind="human", user_id=None,
                     logic_player_id=f"{match_id}:seat:{index}")
                for index in range(player_count)
            ),
        )
        started = self._begin_match(match, game)
        assert started is not None
        if current is not None:
            self._store.put_match(replace(current, rematch_match_id=started.id))
        return started

    def match_random_opponent(
        self, *, caller_id: str, game_id: str, target_player_count: int,
    ) -> Match:
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            game = self._get_live_game(game_id)
            if not game.published:
                raise NotFoundError("game not found")
            if not game.rules.supports_match_kind("multiplayer"):
                raise InvalidRequestError("this game version does not support multiplayer")
            if not game.server_code or target_player_count < 2 or (
                target_player_count not in game.rules.allowed_player_counts
            ):
                raise InvalidRequestError("the target player count must be supported by the game")
            opening = self._store.get_random_opening_for_user(user.id, game_id, target_player_count)
            if opening is not None:
                return opening
            elo_floor = self._matchmaking_elo_floor(user, game_id)
            lobby = self._store.get_random_lobby(
                game_id, target_player_count, elo_floor, caller_id=user.id, tester=user.is_tester)
            if lobby is not None:
                if lobby.random_join_seat is not None:
                    # Keep the original rating bracket once play has begun.
                    return self._join(lobby, caller_id=user.id, random_opponent=True)
                # Other matches may change Elo while a player waits. Recheck
                # each seat in the same transaction that fills the lobby.
                eligible = []
                for user_id in lobby.human_user_ids:
                    player = self._opponent_account(user_id)
                    if (player is not None and player.id == user_id
                            and player.is_tester == user.is_tester
                            and self._matchmaking_elo_floor(player, game_id) == elo_floor):
                        eligible.append(user_id)
                if not eligible:
                    self._delete_match_and_invites(lobby.id)
                else:
                    if tuple(eligible) != lobby.human_user_ids:
                        lobby = self._resize_random_lobby(lobby, eligible)
                    if lobby.seat_of(user.id) is not None:
                        return lobby
                    return self._join(lobby, caller_id=user.id, random_opponent=True)
            return self._new_match(game, caller_id=user.id, target_player_count=target_player_count,
                                   matchmaking_elo_floor=elo_floor, tester_matchmaking=user.is_tester)

    @staticmethod
    def _matchmaking_elo_floor(user: User, game_id: str) -> int:
        rating = user.game_ratings.get(game_id, ratings.INITIAL_RATING)
        return rating // 100 * 100

    def matchmaking_bracket(self, *, caller_id: str, game_id: str) -> dict[str, int]:
        game = self._get_live_game(game_id)
        if not game.published:
            raise NotFoundError("game not found")
        lower = self._matchmaking_elo_floor(self.get_user(caller_id), game_id)
        return {"lower": lower, "upper": lower + 99}

    def _resize_random_lobby(self, match: Match, players: list[str]) -> Match:
        owner = match.owner_user_id if match.owner_user_id in players else players[0]
        if owner != match.owner_user_id and match.invite_code:
            invite = self._store.get_invite(match.invite_code)
            if invite and invite.match_id == match.id:
                self._store.put_invite(replace(invite, created_by_user_id=owner))
        return self._save(replace(match, owner_user_id=owner,
                                  seats=_waiting_seats(human_user_ids=players, num_computer_opponents=0)))

    def _new_match(
        self,
        game: Game,
        *,
        caller_id: str,
        bet_per_player: int = 0,
        turn_seconds: int | None = None,
        timing: MatchTiming | None = None,
        client_match_id: str | None = None,
        target_player_count: int | None = None,
        matchmaking_elo_floor: int | None = None,
        tester_matchmaking: bool = False,
    ) -> Match:
        """Stores a new waiting match of [game] owned (and first seated) by [caller_id].
        The caller holds the lock and has checked the game."""
        if not game.is_declarative:
            raise InvalidRequestError("HTML games no longer support matches")
        kind = "pass_and_play" if game.rules.max_players == 1 else "multiplayer"
        if not game.rules.supports_match_kind(kind):
            raise InvalidRequestError("this game version does not support multiplayer")
        now = self._clock()
        match_id = client_match_id or self._new_id()
        # The seed is a per-match server secret and never sent to clients.
        seed = self._new_seed()
        seed_version = 3
        match = Match(
            id=match_id,
            game_id=game.id,
            owner_user_id=caller_id,
            match_kind=kind,
            target_player_count=target_player_count,
            matchmaking_elo_floor=matchmaking_elo_floor,
            tester_matchmaking=tester_matchmaking,
            game_version=game.version,
            status="waiting_for_players",
            seats=_waiting_seats(
                human_user_ids=[caller_id],
                num_computer_opponents=0,
            ),
            state=None,
            turn_of_player_indices=None,
            end_reason=None,
            moves=(),
            hidden_for_user_ids=frozenset(),
            created_at=now,
            updated_at=now,
            bet_per_player=bet_per_player,
            turn_seconds=turn_seconds,
            timing=timing,
            seed=seed,
            seed_version=seed_version,
        )
        if game.server_code and bet_per_player:
            self._check_can_stake(caller_id, bet_per_player)
        if matchmaking_elo_floor is not None and target_player_count is not None:
            opening_seats = tuple(
                Seat(player_index=index, kind="human", user_id=None,
                     logic_player_id=f"{match.id}:seat:{index}")
                for index in range(target_player_count)
            )
            opening = self._begin_match(replace(match, seats=opening_seats), game, random_opening=True)
            if opening is not None:
                self.record_match_start(
                    user_id=caller_id, match_id=opening.id, occurred_at=opening.updated_at,
                )
                return opening
        match = self._assign_match_invite(match)
        if game.server_code and bet_per_player:
            # A v2 match takes each human's stake as they join — the
            # creator now, everyone else in _join — so the pot is real
            # from the start, leaving the waiting room refunds it, and
            # deleting a waiting match refunds everyone (Phase 4).
            self._deduct_stake(caller_id, bet_per_player, match_id=match.id)
            match = replace(match, token_pot=bet_per_player)
        self._store.put_match(match)
        return match

    def get_match(self, match_id: str, *, caller_id: str | None = None,
                  visitor_id: str | None = None, track_open: bool = False,
                  ensure_invite: bool = False, attribute_recruitment: bool = True) -> Match:
        with self._lock:
            match = self._get_match(match_id)
            if match.community_match:
                return match
            self._check_test_match_viewer(match, caller_id)
            if ensure_invite:
                match = self._ensure_match_invite(match)
            if caller_id is not None and attribute_recruitment:
                self._attribute_recruitment(self._resolve_replaced(self._require_user(caller_id)), match=match, visitor_id=visitor_id)
            if track_open and match.matchmaking_elo_floor is None:
                conversion_funnel.link_opened(self._store, match, at=self._clock(),
                    user_id=caller_id, visitor_id=visitor_id)
            return match

    def _prune_match_reactions(self, match_id: str, now: dt.datetime) -> None:
        """Drop reactions older than REACTION_TTL_SECONDS for one match."""
        kept = [
            reaction
            for reaction in self._match_reactions.get(match_id, [])
            if (now - reaction.created_at).total_seconds() < REACTION_TTL_SECONDS
        ]
        if kept:
            self._match_reactions[match_id] = kept
        else:
            self._match_reactions.pop(match_id, None)

    def send_match_reaction(
        self, match_id: str, *, caller_id: str, emote: str
    ) -> MatchReaction:
        """Send one character-emote reaction to the other players of a
        multiplayer match. Reactions are transient: they live in memory
        only, are visible to the other players' match poll for
        REACTION_TTL_SECONDS, and are never stored in match history. A
        short per-player cooldown keeps one player from flooding the
        match."""
        with self._lock:
            match = self._get_match(match_id)
            if not self.can_access_club_match(match, caller_id):
                raise NotFoundError("match not found")
            if match.effective_match_kind != "multiplayer":
                raise ConflictError("reactions are only for multiplayer matches")
            seat = match.seat_of(caller_id)
            if seat is None or seat.kind != "human":
                raise ForbiddenError("only players of this match can react")
            if match.status == "over":
                raise ConflictError("the match is over")
            if emote not in REACTION_EMOTES and emote not in ANIMAL_REACTIONS:
                raise InvalidRequestError("that reaction is not available")
            now = self._clock()
            last_sent = self._match_reaction_sent_at.get((match_id, caller_id))
            if last_sent is not None and (now - last_sent).total_seconds() < REACTION_COOLDOWN_SECONDS:
                raise TooManyRequestsError("wait a moment before reacting again")
            user = self._resolve_replaced(self._require_user(caller_id))
            reaction = MatchReaction(
                id=self._new_id(),
                match_id=match_id,
                sender_user_id=caller_id,
                sender_name=user.display_name,
                emote=emote,
                created_at=now,
            )
            def show_on_board():
                self._prune_match_reactions(match_id, now)
                self._match_reactions.setdefault(match_id, []).append(reaction)
                self._match_reaction_sent_at[(match_id, caller_id)] = now
                live_updates.changed(self._store, ("match", match_id), "board")

            if emote in ANIMAL_REACTIONS:
                from game_platform.messenger import deliver, ensure_store, thread

                store = ensure_store(self)
                members = {self._resolve_replaced(self._require_user(uid)).id for uid in match.active_human_user_ids}
                if user.id not in members or not 2 <= len(members) <= 8:
                    raise ConflictError("no active match conversation")
                deliver(self, thread(self, members), user.id, "text", emote, reaction.id, preset_reaction=True)
                store._local.uow["after"].append(show_on_board)
            else:
                show_on_board()
            return reaction

    def recent_match_reactions(
        self, match_id: str, *, now: dt.datetime
    ) -> list[MatchReaction]:
        """Reactions from the last REACTION_TTL_SECONDS, for the match
        detail response. Anyone who can view the match can see them."""
        with self._lock:
            self._prune_match_reactions(match_id, now)
            return list(self._match_reactions.get(match_id, []))

    def can_access_club_match(self, match: Match, caller_id: str | None) -> bool:
        # Legacy seats remain reserved until the player moves the membership.
        if not match.club_id:
            return True
        player = self._store.get_user(caller_id) if caller_id and match.seat_of(caller_id) else None
        return bool(player and player.account_type == "club")

    def _check_match_viewer(self, match: Match, caller_id: str | None) -> None:
        if not self.can_access_club_match(match, caller_id):
            raise NotFoundError("match not found")
        if match.matchmaking_elo_floor is not None and (caller_id is None or match.seat_of(caller_id) is None):
            raise NotFoundError("match not found")
        if match.effective_match_kind != "multiplayer" and caller_id != match.owner_user_id:
            raise NotFoundError("match not found")

    def _check_test_match_viewer(self, match: Match, caller_id: str | None) -> None:
        players = set(match.human_user_ids) | {match.owner_user_id}
        if not self.can_access_club_match(match, caller_id):
            raise NotFoundError("match not found")
        if caller_id in players or match.community_match or match.tournament_id:
            return
        caller = self._store.get_user(caller_id) if caller_id else None
        if any((user := self._store.get_user(uid)) and not self.can_view_profile(user, caller)
               for uid in filter(None, players)):
            raise NotFoundError("match not found")

    def _check_client_match_not_deleted(self, match_id: str) -> None:
        if getattr(self._store, "scalable", False):
            if self._store.client_match_id_was_deleted(match_id):
                raise ConflictError("this match was deleted; create a new match")

    # Daily Seed (see daily_seed.py and models.DailySeedDay). The day's
    # game, pinned version and seed are created lazily on the first
    # daily-seed access of the day, and every earlier unfinalized day is
    # finalized (its prizes paid) at the same moment — there is no
    # background job, and finalization happens exactly once per day.

    def _daily_seed_today(self) -> tuple[str, dt.date]:
        today = daily_seed.day_of(self._clock())
        return daily_seed.day_string(today), today

    @staticmethod
    def _daily_seed_eligible(game: Game) -> bool:
        return (
            game.published
            and not game.deleted
            and game.is_declarative
            and game.rules.supports_match_kind("computer")
            and any(count >= 2 for count in game.rules.allowed_player_counts)
        )

    def _daily_seed_eligible_games(self) -> list[Game]:
        # Only shortlisted candidates need their code and full rules loaded.
        read = getattr(self._store, "daily_seed_game_headers", self._store.list_games)
        return sorted(
            (game for game in read() if self._daily_seed_eligible(game)),
            key=lambda game: game.id,
        )

    def _public_daily_seed_results(self, day: str):
        results = self._store.list_daily_seed_results(day)
        return [result for result in results
                if not ((user := self._store.get_user(result.user_id)) and user.is_tester)]

    def _finalize_daily_seed_day(self, record: DailySeedDay) -> DailySeedDay:
        if record.finalized:
            return record
        entries = daily_seed.rank_results(
            self._public_daily_seed_results(record.date), prizes=True
        )
        for entry in entries:
            if entry.prize_tokens:
                self._store.put_daily_seed_result(
                    replace(entry.result, prize_tokens=entry.prize_tokens)
                )
                self._credit_tokens(
                    entry.result.user_id,
                    entry.prize_tokens,
                    reason="daily_seed_prize",
                    match_id=entry.result.match_id,
                )
        record = replace(record, finalized=True, finalized_at=self._clock())
        self._store.put_daily_seed_day(record)
        return record

    def _ensure_daily_seed_day(
        self, day: str, day_date: dt.date
    ) -> DailySeedDay:
        # Games opens this on every visit. Only roll the history once per day.
        existing = self._store.get_daily_seed_day(day)
        if existing is not None:
            return existing
        history = self._store.list_daily_seed_days()
        for record in history:
            if record.date < day and not record.finalized:
                self._finalize_daily_seed_day(record)
        eligible = self._daily_seed_eligible_games()
        if not eligible:
            raise NoDailyChallenge(
                "no game is eligible for today's Daily Seed"
            )
        window_start = daily_seed.day_string(
            day_date - dt.timedelta(days=daily_seed.ROTATION_EXCLUSION_DAYS)
        )
        recent = {
            record.game_id
            for record in history
            if record.date >= window_start
        }
        pool = [game for game in eligible if game.id not in recent] or eligible
        seed = self._new_seed() & 0xFFFFFFFF
        # Bound cold-start reads. Prefer a guided, two-seat game with good
        # player feedback and no recorded errors on this version.
        sample = []
        for candidates in (pool, [g for g in eligible if g.id in recent] if pool is not eligible else []):
            for index in range(len(candidates)):
                candidate = candidates[(seed + index) % len(candidates)]
                full = self._store.get_game(candidate.id)
                # A publication can change after the in-memory shortlist was built.
                if full and full.server_code and self._daily_seed_eligible(full):
                    sample.append(full)
                    if len(sample) == 6:
                        break
            if sample:
                break
        if not sample:
            raise NoDailyChallenge("no game is eligible for today's Daily Seed")
        votes = self._store.game_vote_totals([g.id for g in sample])

        # Prior play is a better signal than the number of turns. Include
        # sync time, so this is a soft preference, never a cutoff.
        previous = {(r.game_id, r.game_version): r for r in sorted(history, key=lambda r: r.date)}

        def quality(candidate):
            counts = votes.get(candidate.id)
            approval = (counts.up + 2) / (counts.up + counts.down + 4) if counts else .5
            package = candidate.import_package or {}
            prior = previous.get((candidate.id, candidate.version))
            quick = (prior.quick_finishes + 2) / (prior.participants + 4) if prior and prior.participants else .5
            return (not self._store.list_game_version_errors(game_id=candidate.id, version=candidate.version),
                    approval + .5 * quick + .2 * (2 in candidate.rules.allowed_player_counts)
                    + .2 * bool(package.get("tutorial")))

        game = max(sample, key=quality)
        record = DailySeedDay(
            date=day,
            game_id=game.id,
            game_version=game.version,
            seed=seed, participants=0,
            created_at=self._clock(),
        )
        self._store.put_daily_seed_day(record)
        return record

    def _daily_seed_view(
        self, record: DailySeedDay, user_id: str
    ) -> dict[str, Any]:
        reader = getattr(self._store, "get_game_version_without_code", self._store.get_game_version)
        game = reader(record.game_id, record.game_version)
        attempt = self._store.get_daily_seed_attempt_by_user_day(
            user_id, record.date
        )
        result = self._store.get_daily_seed_result(record.date, user_id)
        streak = self._store.get_daily_seed_streak(user_id)
        rank = None
        participants = record.participants
        if result is not None or participants is None:
            results = self._public_daily_seed_results(record.date)
            participants = len(results)
            for entry in daily_seed.rank_results(results, prizes=False):
                if entry.result.user_id == user_id:
                    rank = entry.rank
                    break
        return {
            "date": record.date,
            "participants": participants,
            "reset_at": daily_seed.reset_at(record.date),
            "game_id": record.game_id,
            "game_version": record.game_version,
            "game_name": game.name if game is not None else record.game_id,
            "has_cover": bool(game and (game.import_package or {}).get("images")),
            "seed": record.seed,
            "prize_pool_tokens": daily_seed.PRIZE_POOL_TOKENS,
            "prizes": list(daily_seed.PRIZE_BY_PLACE),
            "status": (
                "ranked"
                if result is not None
                else "rejected"
                if attempt is not None and attempt.status == "rejected"
                else "started"
                if attempt is not None
                else "not_played"
            ),
            "attempt_match_id": attempt.match_id if attempt else None,
            "result": (
                None
                if result is None
                else {
                    "kind": result.kind,
                    "margin": result.margin,
                    "moves": result.moves,
                    "rank": rank,
                    "prize_tokens": result.prize_tokens,
                }
            ),
            "streak": {
                "current": streak.current if streak and streak.last_day and (
                    dt.date.fromisoformat(record.date) - dt.date.fromisoformat(streak.last_day)
                ).days <= 1 else 0,
                "best": streak.best if streak else 0,
            },
        }

    def daily_seed_today(self, *, caller_id: str) -> dict[str, Any]:
        """Today's challenge and the caller's standing in it."""
        with self._lock:
            self._require_user(caller_id)
            day, day_date = self._daily_seed_today()
            record = self._ensure_daily_seed_day(day, day_date)
            return self._daily_seed_view(record, caller_id)

    def daily_seed_start(self, *, caller_id: str, expected_date: str | None = None) -> dict[str, Any]:
        """Reserves the caller's ranked attempt for today (idempotent).

        The client plays its local computer match under the returned match
        id with the day's seed as its practiceSeed and the pinned game
        version; when the finished match syncs back, the play is replayed
        and verified server-side before any result is recorded (see
        [_record_daily_seed_result]). Starting again after the ranked
        attempt is used up returns the same reservation with
        ranked = False: further matches are practice and are never
        scored."""
        with self._lock:
            self._require_user(caller_id)
            day, day_date = self._daily_seed_today()
            if expected_date is not None and expected_date != day:
                raise ConflictError("The Daily Challenge has changed. Open the new challenge to play.")
            record = self._ensure_daily_seed_day(day, day_date)
            attempt = self._store.get_daily_seed_attempt_by_user_day(
                caller_id, day
            )
            if attempt is None:
                reader = getattr(self._store, "get_game_without_code", self._store.get_game)
                current = reader(record.game_id)
                if (current is None or current.deleted or not current.published
                        or current.version != record.game_version):
                    raise ConflictError("no game is eligible for today's Daily Seed")
                attempt = DailySeedAttempt(
                    match_id=self._new_id(),
                    user_id=caller_id,
                    date=day,
                    game_id=record.game_id,
                    game_version=record.game_version,
                    created_at=self._clock(),
                )
                self._store.put_daily_seed_attempt(attempt)
                portal_analytics.after_commit(self._store, "challenge_start")
            view = self._daily_seed_view(record, caller_id)
            view["match_id"] = attempt.match_id
            view["ranked"] = attempt.status == "reserved"
            view["has_cloud_save"] = view["ranked"] and self._store.get_match(attempt.match_id) is not None
            return view

    def daily_seed_leaderboard(
        self, *, caller_id: str, day: str
    ) -> dict[str, Any]:
        """The ranked board for "today" or "yesterday"."""
        with self._lock:
            caller = self._require_user(caller_id)
            today, today_date = self._daily_seed_today()
            if day == "today":
                target = today
            elif day == "yesterday":
                target = daily_seed.day_string(
                    today_date - dt.timedelta(days=1)
                )
            else:
                raise InvalidRequestError("day must be 'today' or 'yesterday'")
            # Ensuring today finalizes yesterday (and any earlier day).
            self._ensure_daily_seed_day(today, today_date)
            record = self._store.get_daily_seed_day(target)
            game = (
                self._store.get_game_version(record.game_id, record.game_version)
                if record is not None
                else None
            )
            entries = []
            for entry in daily_seed.rank_results(
                self._public_daily_seed_results(target), prizes=False
            ):
                user = self._store.get_user(entry.result.user_id)
                entries.append(
                    {
                        "rank": entry.rank,
                        "user_id": entry.result.user_id,
                        "display_name": user.display_name if user else "",
                        **(public_appearance(user) if user else {}),
                        "kind": entry.result.kind,
                        "margin": entry.result.margin,
                        "moves": entry.result.moves,
                        "prize_tokens": entry.result.prize_tokens,
                        "is_caller": entry.result.user_id == caller_id,
                        "is_friend": entry.result.user_id in caller.friend_ids,
                    }
                )
            return {
                "date": target,
                "game_id": record.game_id if record else None,
                "game_version": record.game_version if record else None,
                "game_name": (
                    game.name
                    if game is not None
                    else record.game_id
                    if record is not None
                    else None
                ),
                "finalized": bool(record and record.finalized),
                "entries": entries,
            }

    def _record_daily_seed_result(self, match: Match) -> None:
        """Records a ranked result when a reserved challenge match syncs
        back finished. Fully guarded: verification can never break
        single-player syncing."""
        try:
            self._verify_daily_seed_result(match)
        except Exception:
            logging.getLogger(__name__).exception(
                "daily seed verification failed for match %s", match.id
            )

    def _verify_daily_seed_result(self, match: Match) -> None:
        attempt = self._store.get_daily_seed_attempt(match.id)
        if attempt is None or attempt.status != "reserved":
            return
        if match.status != "over" or match.single_player_state is None:
            return
        snapshot = match.single_player_state
        day = self._store.get_daily_seed_day(attempt.date)
        verified = (
            day is not None
            and not day.finalized
            and attempt.date == self._daily_seed_today()[0]
            and match.owner_user_id == attempt.user_id
            and match.game_id == attempt.game_id
            and match.game_version == attempt.game_version
            and "computer_difficulty" not in snapshot
            and snapshot.get("practiceSeed") == day.seed
            and self._replay_daily_seed_match(match, snapshot)
        )
        if not verified:
            self._store.put_daily_seed_attempt(
                replace(attempt, status="rejected")
            )
            return
        human_seat = next(
            seat for seat in match.seats if seat.user_id == attempt.user_id
        )
        state = snapshot["logicState"]
        margins = [
            daily_seed.extract_margin(
                state,
                seat_index=seat.player_index,
                player_id=match.player_id_of(seat),
            )
            for seat in match.seats
        ]
        result = DailySeedResult(
            date=attempt.date,
            user_id=attempt.user_id,
            match_id=match.id,
            kind=daily_seed.result_kind(
                match.outcome or {"kind": "finished"},
                seat_index=human_seat.player_index,
                margins=margins,
            ),
            margin=margins[human_seat.player_index],
            moves=len(match.moves),
            recorded_at=self._clock(),
        )
        self._store.put_daily_seed_result(result)
        user = self._store.get_user(attempt.user_id)
        if day.participants is not None and not (user and user.is_tester):
            quick = result.recorded_at - attempt.created_at <= dt.timedelta(minutes=5)
            self._store.put_daily_seed_day(replace(
                day, participants=day.participants + 1,
                quick_finishes=day.quick_finishes + int(quick),
            ))
        self._store.put_daily_seed_attempt(replace(attempt, status="verified"))
        streak = self._store.get_daily_seed_streak(attempt.user_id) or (
            DailySeedStreak(user_id=attempt.user_id)
        )
        yesterday = daily_seed.day_string(
            dt.date.fromisoformat(attempt.date) - dt.timedelta(days=1)
        )
        current, best = daily_seed.next_streak(
            current=streak.current,
            best=streak.best,
            last_day=streak.last_day,
            day=attempt.date,
            yesterday=yesterday,
        )
        self._store.put_daily_seed_streak(
            replace(streak, current=current, best=best, last_day=attempt.date)
        )
        player = self._store.get_user(attempt.user_id)
        if player:
            self._store.put_user(replace(player, last_challenge=(day.game_id, day.seed, result.recorded_at)))
        if match.end_reason == "finished":
            self._record_daily(attempt.user_id, {"challenge_finish": 1}, match_id=match.id,
                               pays=False, game_id=match.game_id)
        portal_analytics.after_commit(self._store, "challenge_finish")
        if streak.last_day == yesterday:
            portal_analytics.after_commit(self._store, "challenge_return")

    @staticmethod
    def _daily_seed_resolved_outcome(
        result: dict[str, Any], players: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        """The snapshot outcome a raw logic result resolves to, mirroring
        the portal's resolveRulesOutcome (winner ids become seat indices;
        only exact shapes resolve)."""
        raw = result.get("outcome")
        if raw is None:
            return None
        if (
            isinstance(raw, dict)
            and raw.get("kind") == "win"
            and set(raw) == {"kind", "winner_ids"}
            and isinstance(raw["winner_ids"], list)
            and raw["winner_ids"]
        ):
            indices = []
            for player_id in raw["winner_ids"]:
                seat = next(
                    (
                        player["player_index"]
                        for player in players
                        if player["id"] == player_id
                    ),
                    None,
                )
                if seat is None:
                    return {"kind": "invalid"}
                indices.append(seat)
            return {"kind": "win", "winner_indices": indices}
        if (
            isinstance(raw, dict)
            and raw.get("kind") in ("draw", "loss", "finished")
            and set(raw) == {"kind"}
        ):
            return {"kind": raw["kind"]}
        return {"kind": "invalid"}

    def _replay_daily_seed_match(self, match: Match, snapshot: dict) -> bool:
        """Replays a finished local computer match exactly as the portal
        client played it (callGame / practiceResult / practiceComputers in
        frontends/portal/src/core/index.ts): the same ctx, the call seed
        (practiceSeed + move_count) mod 2**32, and time frozen at the
        match's creation. True only when the opening view and turn, every
        move's resulting view and turn, the final logic state and the
        resolved outcome all reproduce the record exactly. A resigned
        match verifies through its last recorded move."""
        game = self._store.get_game_version(match.game_id, match.game_version)
        if (
            game is None
            or not game.server_code
            or game.game_schemas is None
        ):
            return False
        players = snapshot["players"]
        ids = [player["id"] for player in players]
        created = dt.datetime.fromisoformat(
            snapshot["created_at"].replace("Z", "+00:00")
        )
        epoch = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
        delta = created - epoch
        millis = (
            delta.days * 86_400_000
            + delta.seconds * 1000
            + delta.microseconds // 1000
        )
        now = epoch + dt.timedelta(milliseconds=millis)
        seed = snapshot["practiceSeed"]
        logic = GameLogic(
            game.server_code,
            game_schemas=game.game_schemas,
            game_id=game.id,
            game_version=game.version,
        )

        def ctx(move_count: int) -> dict[str, Any]:
            return {
                "players": [
                    {
                        "id": player["id"],
                        "kind": player["kind"],
                        "active": player.get("active") is not False,
                        "display_name": player.get("name")
                        or f"Player {index + 1}",
                        "picture_url": "",
                        "max_loss": 0,
                    }
                    for index, player in enumerate(players)
                ],
                "pot": 0,
                "move_count": move_count,
            }

        def call(function: str, args: list, move_count: int) -> Any:
            return logic.call(
                function,
                *args,
                ctx=ctx(move_count),
                seed=(seed + move_count) & 0xFFFFFFFF,
                now=now,
            )

        def view(state: Any, move_count: int) -> Any:
            if game.public_rules_state:
                return state
            human_id = next(
                player["id"] for player in players if player["kind"] == "human"
            )
            return call("viewFor", [state, human_id], move_count)

        def turn_indices(result: dict) -> list[int] | None:
            turn = result.get("turn")
            if turn is None:
                return None
            return [ids.index(player_id) for player_id in turn]

        try:
            result = call("newMatch", [], 0)
            if not isinstance(result, dict) or "state" not in result:
                return False
            state = result["state"]
            if view(state, 0) != snapshot["initialState"]:
                return False
            if turn_indices(result) != snapshot["initialTurn"]:
                return False
            for number, move in enumerate(snapshot["moves"], 1):
                player = players[move["player_index"]]
                if player["kind"] == "computer":
                    move_value = call(
                        "computerMove", [state, player["id"]], number - 1
                    )
                elif "move" in move:
                    move_value = move["move"]
                else:
                    return False
                result = call(
                    "applyMove",
                    [state, player["id"], move_value],
                    number - 1,
                )
                if not isinstance(result, dict) or "state" not in result:
                    return False
                state = result["state"]
                if view(state, number) != move["new_state"]:
                    return False
                if turn_indices(result) != move["next_turn_player_indices"]:
                    return False
            if state != snapshot["logicState"]:
                return False
            if match.end_reason == "player_left":
                return True
            if turn_indices(result) is not None:
                return False
            return (
                self._daily_seed_resolved_outcome(result, players)
                == snapshot.get("outcome")
            )
        except Exception:
            return False

    def sync_single_player(self, *, caller_id: str, snapshot: dict,
                           expected_revision: int = 0) -> Match:
        """Atomically save an owner-only local branch with optimistic concurrency.

        Identical retries survive lost acknowledgements. A different device cannot
        overwrite newer progress: the caller must resolve a revision conflict.
        """
        from game_platform.single_player import encode_save, validate_save, save_seats, save_moves
        with self._lock:
            self._require_user(caller_id)
            game_id = snapshot.get("game_id")
            version = snapshot.get("game_version")
            if not isinstance(game_id, str) or type(version) is not int:
                raise InvalidRequestError("game_id and game_version are required")
            bundled = game_id == BUNDLED_GAME_ID and version in (1, 2, 3, 4)
            if bundled:
                self._ensure_bundled_game(version)
            game = self._store.get_game_version(game_id, version)
            if game is None or not game.is_declarative:
                raise NotFoundError("game version not found")
            try:
                snapshot = validate_save(snapshot, caller_id, game)
            except (ValueError, TypeError, OverflowError) as error:
                raise InvalidRequestError(str(error)) from error
            previous = self._store.get_match(snapshot["id"])
            self._check_client_match_not_deleted(snapshot["id"])
            if previous is not None:
                self._check_match_viewer(previous, caller_id)
                if (previous.owner_user_id != caller_id
                        or previous.effective_match_kind == "multiplayer"
                        or previous.bet_per_player or previous.token_pot):
                    raise ConflictError("this match cannot accept a single-player save")
                if previous.single_player_state is not None and "computer_difficulty" not in snapshot:
                    # Older clients can resume a portable save but omit new
                    # metadata when they upload their locally recorded turns.
                    previous_difficulty = previous.single_player_state.get("computer_difficulty")
                    if previous_difficulty is not None:
                        snapshot["computer_difficulty"] = previous_difficulty
                        try:
                            encode_save(snapshot)
                        except ValueError as error:
                            raise InvalidRequestError(str(error)) from error
                if previous.single_player_state == snapshot:
                    return previous
                if (previous.game_id, previous.game_version, previous.effective_match_kind) != (
                        game.id, game.version, snapshot["match_kind"]):
                    raise ConflictError("a saved match's game and kind cannot change")
                if previous.cloud_revision != expected_revision:
                    raise ConflictError("single-player cloud revision changed; preserve and resolve the local branch")
                if previous.single_player_state is not None:
                    old = previous.single_player_state
                    if old.get("end_reason") == "player_left":
                        raise ConflictError("a resigned computer match cannot change")
                    if old.get("computer_difficulty") != snapshot.get("computer_difficulty"):
                        raise ConflictError("a saved match's computer difficulty cannot change")
                    if (old["players"] != snapshot["players"]
                            or old["created_at"] != snapshot["created_at"]
                            or snapshot["moves"][:len(old["moves"])] != old["moves"]):
                        raise ConflictError("a saved match's roster and recorded history cannot be replaced")
            elif expected_revision != 0:
                raise ConflictError("single-player cloud save no longer exists")
            elif not bundled and (game.deleted or not game.published):
                # An uploaded snapshot alone does not prove access to a
                # retired game. Bundled versions ship with the Portal itself.
                raise NotFoundError("game version not found")
            created = (previous.created_at if previous is not None else
                       dt.datetime.fromisoformat(snapshot["created_at"].replace("Z", "+00:00")))
            if not bundled and (previous is None or previous.status == "waiting_for_players"):
                self._check_single_player_start_version(game, caller_id, snapshot["id"], created)
            match = Match(
                id=snapshot["id"], game_id=game.id, game_version=game.version,
                owner_user_id=caller_id, match_kind=snapshot["match_kind"],
                cloud_revision=(previous.cloud_revision if previous else 0) + 1,
                single_player_state=snapshot, status=snapshot["status"],
                invite_code=previous.invite_code if previous else None,
                seats=save_seats(snapshot), state=snapshot["logicState"],
                initial_state=snapshot["initialState"],
                initial_turn_player_indices=(None if snapshot["initialTurn"] is None else
                                             frozenset(snapshot["initialTurn"])),
                turn_of_player_indices=(None if snapshot["turn_of_player_indices"] is None else
                                         frozenset(snapshot["turn_of_player_indices"])),
                end_reason=("player_left" if snapshot.get("end_reason") == "player_left"
                            else "finished" if snapshot["status"] == "over" else None),
                outcome=snapshot.get("outcome"),
                moves=save_moves(snapshot, caller_id, created),
                hidden_for_user_ids=frozenset(), created_at=created, updated_at=self._clock(),
            )
            match = self._assign_match_invite(match)
            self._store.put_match(match)
            first_save = previous is None or previous.status == "waiting_for_players"
            self._record_recent_game_for_user(caller_id, game.id, occurred_at=match.updated_at,
                                              start=match if first_save else None)
            if first_save:
                portal_analytics.after_commit(self._store, match.effective_match_kind)
            self._record_single_player_missions(previous, match, snapshot, caller_id)
            self._record_daily_seed_result(match)
            return match

    def _check_single_player_start_version(
        self, game: Game, owner_id: str, match_id: str, created: dt.datetime,
    ) -> None:
        # A device can sync a match for the first time after it has been played offline.
        reader = getattr(self._store, "get_game_without_code", self._store.get_game)
        current = reader(game.id)
        if current is None or current.deleted or not current.published:
            raise NotFoundError("game version not found")
        if game.version == current.version:
            return
        version_reader = getattr(self._store, "get_game_version_without_code", self._store.get_game_version)
        successor = version_reader(game.id, game.version + 1) or current
        superseded_at = successor.version_published_at or successor.updated_at
        if created < superseded_at:
            return
        attempt = self._store.get_daily_seed_attempt(match_id)
        if (attempt is not None and attempt.user_id == owner_id
                and attempt.game_id == game.id and attempt.game_version == game.version
                and attempt.created_at < superseded_at):
            return
        raise ConflictError("start a new single-player match to play again")

    def _ensure_bundled_game(self, version: int) -> None:
        """Retain the exact trusted rules shipped in every app, once per store."""
        game_id = BUNDLED_GAME_ID
        if self._store.get_game_version(game_id, version) is not None:
            return
        current = self._store.get_game(game_id)
        if current is not None and version <= current.version:
            return
        if version > (current.version if current else 0) + 1:
            self._ensure_bundled_game(version - 1)
        from pathlib import Path
        source = Path(__file__).parent / "frontends/portal/src/core"
        package = json.loads((source / "bundled-tictactoe.json").read_text())
        if version in (3, 4):
            package.update(json.loads((source / "bundled-tictactoe-public.json").read_text()))
            package["game_schemas"]["view"] = package["game_schemas"]["state"]
            if version == 4:
                update = json.loads((source / "bundled-tictactoe-difficulty.json").read_text())
                assert version == update["version"]
                package["version"] = version
                package["server_code"] += update["server_code_suffix"]
                package["public_rules_state"] = True
        elif version == 2:
            update = json.loads((source / "bundled-tictactoe-outcome.json").read_text())
            assert version == update["version"]
            package["version"] = version
            package["server_code"] += update["server_code_suffix"]
        now = self._clock()
        game = Game(
            id=package["id"], version=package["version"], name=package["name"],
            description=package["description"], code="", server_code=package["server_code"],
            game_schemas=package["game_schemas"], import_package=package,
            all_state_public=True, rules=GameRules(
                allowed_player_counts=tuple(package["allowed_player_counts"]),
                allows_leave_mid_match=False, allows_join_mid_match=False),
            created_at=current.created_at if current else now, updated_at=now,
            # Keeping bundled rules for portable matches must preserve catalog visibility.
            published=current.published if current else True,
            deleted=current.deleted if current else False,
        )
        self._store.add_game_version(game, assign_code=current is None)

    def single_player_snapshot(self, match: Match) -> dict | None:
        """An owner can continue a retained legacy practice in the local runner.

        New portable saves preserve their original client random stream. Legacy
        server practice adopts a fresh local stream after its retained board;
        the former server secret never leaves the server.
        """
        if match.effective_match_kind == "multiplayer" or match.status == "waiting_for_players":
            return None
        if match.single_player_state is not None:
            return match.single_player_state
        initial, views = self.view_history(match, match.owner_user_id)
        owner = self._store.get_user(match.owner_user_id)
        return {
            "id": match.id, "game_id": match.game_id, "game_version": match.game_version,
            "owner_user_id": match.owner_user_id, "match_kind": match.effective_match_kind,
            "localMode": "computer" if match.effective_match_kind == "computer" else "pass",
            "players": [{"player_index": seat.player_index, "id": match.player_id_of(seat),
                         "kind": seat.kind, "user_id": seat.user_id, "active": seat.active,
                         "name": (owner.display_name if owner and seat.user_id == owner.id else
                                  f"Player {seat.player_index + 1}" if seat.kind == "human" else
                                  f"Computer {seat.player_index + 1}")}
                        for seat in match.seats],
            "logicState": match.state, "state": self.view_state(match, match.owner_user_id),
            "practiceSeed": int.from_bytes(hashlib.sha256(match.id.encode()).digest()[:4], "big"),
            "moves": [{"move_number": move.move_number, "player_index": move.player_index,
                       "new_state": view, "next_turn_player_indices": (
                           None if move.next_turn_player_indices is None else sorted(move.next_turn_player_indices)),
                       "move": move.move}
                      for move, view in zip(match.moves, views)],
            "initialState": initial,
            "initialTurn": (None if match.initial_turn_player_indices is None else
                            sorted(match.initial_turn_player_indices)),
            "turn_of_player_indices": (None if match.turn_of_player_indices is None else
                                        sorted(match.turn_of_player_indices)),
            "move_count": len(match.moves), "status": match.status,
            "outcome": match.outcome, "end_reason": match.end_reason,
            "created_at": match.created_at.isoformat(), "awaitingHandoff": False,
        }

    def get_match_game(self, match_id: str, *, caller_id: str | None = None) -> Game:
        """The pinned renderer and rules needed to open a public match.

        Matches outlive game publication. The match reference exposes only its
        own retained version, including after the game is unpublished or deleted.
        """
        with self._lock:
            match = self._get_match(match_id)
            self._check_test_match_viewer(match, caller_id)
            game = self._store.get_game_version(match.game_id, match.game_version)
            if game is None or not game.is_declarative:
                raise NotFoundError("game version not found")
            return game

    def count_unread_turns(self, caller: User) -> int:
        """Count each playable match once, only while its update is unread."""
        with self._lock:
            unread = {item.match_id for item in self._notification_entries(caller, include_read=False)
                      if item.read_at is None and item.match_id}
        if not unread:
            return 0
        caller_id = caller.id
        store = self._store
        now = self.now()

        def actionable(match: Match) -> bool:
            if (match.id not in unread or match.status != "ongoing" or match.effective_match_kind != "multiplayer"
                    or match.matchmaking_paused or caller_id in match.hidden_for_user_ids
                    or not self.can_access_club_match(match, caller_id)):
                return False
            seat = match.seat_of(caller_id)
            deadline = match.turn_deadline
            return (seat is not None and seat.active and seat.kind == "human"
                    and seat.player_index in (match.turn_of_player_indices or ())
                    and (deadline is None or deadline > now)
                    and self._match_is_declarative(match))

        if not getattr(store, "scalable", False):
            with self._lock:
                return sum(1 for match in store.list_matches_involving(caller_id) if actionable(match))

        filters = [("visible_to", "array_contains", caller_id), ("status", "==", "ongoing")]
        total = 0
        cursor = None
        while True:
            page = store.page("matches", filters=filters, limit=100, cursor=cursor, scope=caller_id)
            total += sum(1 for match in page.items if actionable(match))
            cursor = page.next_cursor
            if cursor is None:
                return total

    def list_matches(
        self, *, caller_id: str, status: MatchStatus | None, game_id: str | None
    ) -> list[Match]:
        with self._lock:
            list_visible = getattr(self._store, "list_visible_matches_involving",
                                   self._store.list_matches_involving)
            return [
                match
                for match in map(
                    self._enforce_clock,
                    (match for match in list_visible(caller_id)
                     if self.can_access_club_match(match, caller_id) and self._match_is_declarative(match))
                )
                if caller_id not in match.hidden_for_user_ids
                and (match.effective_match_kind == "multiplayer" or match.owner_user_id == caller_id)
                and (status is None or match.status == status)
                and (game_id is None or match.game_id == game_id)
            ]

    def join_match(self, *, caller_id: str, match_id: str, visitor_id: str | None = None) -> Match:
        with self._lock:
            match = self._get_match(match_id)
            if match.community_match:
                self._resolve_replaced(self._require_user(caller_id))
                return self._open_community_match(match.game_id, len(match.seats))
            self._check_test_match_viewer(match, caller_id)
            return self._join(match, caller_id=caller_id, visitor_id=visitor_id)

    def _join(
        self, match: Match, *, caller_id: str, visitor_id: str | None = None,
        added_by_owner: bool = False, random_opponent: bool = False,
    ) -> Match:
        """Seats [caller_id] in [match]. The caller holds the lock."""
        if match.club_id or match.tournament_id or match.ready_by is not None or (
                match.timing is not None and match.status == "ongoing"
        ):
            raise ForbiddenError("this match is view only")
        if not self._match_is_declarative(match):
            raise NotFoundError("match not found")
        if match.effective_match_kind != "multiplayer":
            raise ForbiddenError("single-player matches cannot be joined")
        if match.matchmaking_elo_floor is not None and not random_opponent:
            raise NotFoundError("match not found")
        if match.seat_of(caller_id) is not None:
            raise ConflictError("you are already a player in this match")
        if caller_id in match.removed_user_ids:
            raise ForbiddenError("you were removed from this match")
        if match.awaiting_rematch_confirmation and caller_id not in match.reserved_for_user_ids:
            raise ForbiddenError("only the original players can join this rematch")
        if (
            caller_id not in match.reserved_for_user_ids
            and match.held_seats()
            and len(match.seats) + match.held_seats() >= self._match_capacity(match)
        ):
            # A rematch holds a seat for each original player who hasn't come back.
            raise ConflictError("the remaining seats are held for the original players")
        if not self._get_game(match.game_id).published:
            raise ConflictError("this game is no longer published")
        if match.status == "over":
            raise ConflictError("the match is over")
        if match.num_computer_opponents:
            raise ConflictError("this legacy computer match cannot accept human opponents")
        if match.status == "waiting_for_players":
            game = self._game_for_match_start(match.game_id, match.effective_match_kind)
            target = match.target_player_count
            if match.awaiting_rematch_confirmation:
                target = len(match.reserved_for_user_ids)
            if target is not None and target not in game.rules.allowed_player_counts:
                raise ConflictError("the target player count must be supported by the game")
            match = replace(match, game_version=game.version)
        else:
            game = self._store.get_game_version(match.game_id, match.game_version)
            assert game is not None
        auto_start = False
        clock_restart = None
        opening_seat = match.random_join_seat if random_opponent else None
        if opening_seat is not None:
            seats = _replace_seat(match.seats, replace(opening_seat, user_id=caller_id))
        elif match.status == "ongoing":
            seats = self._take_seat_mid_match(match, user_id=caller_id)
            # Taking a seat that has the turn gives its new player a full turn.
            joined = next(seat for seat in seats if seat.user_id == caller_id)
            if match.turn_seconds and joined.player_index in (match.turn_of_player_indices or ()):
                clock_restart = self._clock()
        else:
            capacity = match.target_player_count or game.rules.max_players
            if len(match.seats) >= capacity:
                raise ConflictError("the match is full")
            target_count = (len(match.reserved_for_user_ids)
                            if match.awaiting_rematch_confirmation else capacity)
            auto_start = len(match.seats) + 1 == target_count
            human_user_ids = (*match.human_user_ids, caller_id)
            if auto_start and match.rematch_player_order:
                # Accounts can merge after accepting. Keep the rotation while
                # seating only the accounts that are actually in the lobby.
                accepted = set(human_user_ids)
                order = []
                for user_id in match.rematch_player_order:
                    if user_id not in accepted:
                        survivor = self._opponent_account(user_id)
                        if survivor is None:
                            raise ConflictError("the original players are no longer available for a rematch")
                        user_id = survivor.id
                    order.append(user_id)
                if len(order) != len(accepted) or set(order) != accepted:
                    raise ConflictError("the original players are no longer available for a rematch")
                human_user_ids = tuple(order)
            elif auto_start and not (added_by_owner or random_opponent):
                human_user_ids = (caller_id, *match.human_user_ids)
            seats = _waiting_seats(
                human_user_ids=human_user_ids,
                num_computer_opponents=0,
            )
        if match.status == "ongoing":
            # playerJoined may draw cards or dice as well. Upgrade legacy
            # public/32-bit streams before saving and invoking that callback.
            match = self._rekey_seed(match)
        # A match takes the joiner's stake as they join, in the waiting room
        # and mid-match alike. The pot grows by the stake, so nobody holds
        # a seat in a paid match (and a share of its pot, or of its refund)
        # without having paid in.
        stake = match.bet_per_player
        joined_match = replace(
            match,
            seats=seats,
            rematch_player_order=() if auto_start else match.rematch_player_order,
            invited_opponent_ids=match.invited_opponent_ids - self._opponent_invites_for(match, caller_id),
            turn_started_at=clock_restart or match.turn_started_at,
            # A join invalidates any pending leave preview.
            pending_leave=None,
        )
        invite_allocation_id = self._allocation_for_token(match.invite_code)
        check_in = bool(auto_start and match.timing and match.timing.ready_seconds)
        if auto_start and not check_in:
            if not game.server_code:
                raise ConflictError("the match's game has no server code")
            saved = self._begin_match(joined_match, game, joining_user_id=caller_id)
            assert saved is not None
            self.record_match_start(
                user_id=caller_id, match_id=saved.id, occurred_at=saved.updated_at,
            )
        else:
            if stake:
                self._deduct_stake(caller_id, stake, match_id=match.id)
            joined_match = replace(joined_match, token_pot=match.token_pot + stake)
            saved = self._open_match_check_in(joined_match) if check_in else self._save(joined_match)
        if match.status == "ongoing":
            if (
                opening_seat is None
                and game.server_code
                and self._has_logic_function(game, match, "playerJoined")
            ):
                # The game decides what a mid-match join does to its state
                # (deal the new player in, spectate until the next round...).
                result = self._call_logic(
                    game, saved, "playerJoined", saved.state, caller_id
                )
                pot, payouts = self._pay_logic_result(saved, result)
                turn = self._turn_indices(saved, result)
                saved = self._save(
                    replace(
                        saved,
                        state=result.get("state"),
                        turn_of_player_indices=turn,
                        status="ongoing" if turn is not None else "over",
                        end_reason=None if turn is not None else "finished",
                        outcome=self._logic_outcome(saved, result),
                        token_pot=pot,
                        token_payouts=payouts,
                        turn_started_at=self._clock() if turn is not None and saved.turn_seconds else None,
                    )
                )
            self._record_recent_game_for_user(caller_id, saved.game_id, occurred_at=saved.updated_at, start=saved)
            self._record_previous_opponents(joined_match.active_human_user_ids, friends=joined_match.matchmaking_elo_floor is None, joining_user_id=caller_id)
            if opening_seat is not None:
                self.record_match_start(
                    user_id=caller_id, match_id=saved.id, occurred_at=saved.updated_at,
                )
        elif not auto_start and match.matchmaking_elo_floor is not None:
            # A larger random lobby has a conversation even before it fills.
            for uid in saved.active_human_user_ids:
                user = self._require_user(uid)
                peers = set(saved.active_human_user_ids) - {uid} if uid == caller_id else {caller_id}
                restricted = user.restricted_chat_ids | (peers - user.friend_ids - user.previous_opponent_ids)
                if restricted != user.restricted_chat_ids:
                    self._store.put_user(replace(user, restricted_chat_ids=restricted))
        from game_platform.messenger import record_roster_match
        record_roster_match(self, saved, caller_id, "joined")
        if not added_by_owner:
            joiner = self._store.get_user(caller_id)
            self._notify_match_event(
                "notify.random_match_started" if random_opponent and auto_start else "notify.player_joined",
                match=saved,
                recipient_ids=[
                    user_id for user_id in saved.human_user_ids if user_id != caller_id
                ],
                actor_id=caller_id, actor_name=joiner.display_name if joiner is not None else "",
                tag_suffix="join",
            )
        conversion_funnel.record_event(self._store, "match_joined", at=self._clock(),
            identity=f"join:{match.id}:{caller_id}", match_id=match.id,
            owner_user_id=match.owner_user_id, user_id=caller_id, visitor_id=visitor_id,
            invite_allocation_id=invite_allocation_id)
        return saved

    def _opponent_invites_for(self, match: Match, user_id: str | None) -> frozenset[str]:
        if user_id is None or not match.invited_opponent_ids:
            return frozenset()
        user = self._opponent_account(user_id)
        if user is None:
            return frozenset()
        return match.invited_opponent_ids & {user.id, *user.replaced_user_ids}

    def has_match_opponent_invite(self, match: Match, user_id: str | None) -> bool:
        return match.status == "waiting_for_players" and bool(self._opponent_invites_for(match, user_id))

    def _opponent_invite_match(self, caller_id: str, match_id: str) -> Match:
        match = self._store.get_match(match_id)
        if match is None or not self.can_access_club_match(match, caller_id) or not self._match_is_declarative(match):
            raise NotFoundError("match not found")
        if match.owner_user_id != caller_id:
            raise ForbiddenError("only the match's owner can do this")
        return match

    @staticmethod
    def _check_opponent_invite_lobby(match: Match) -> None:
        if (match.effective_match_kind != "multiplayer" or match.awaiting_rematch_confirmation
                or match.matchmaking_elo_floor is not None
                or match.ready_by is not None
                or match.status != "waiting_for_players" or not match.seat_of(match.owner_user_id)):
            raise ConflictError("previous opponents can only be invited to an open multiplayer lobby")

    def list_match_opponents(
        self, *, caller_id: str, match_id: str,
    ) -> list[tuple[User, int, bool, bool]]:
        def read_lobby() -> Match | None:
            match = self._opponent_invite_match(caller_id, match_id)
            # The last guest can join before the host's lobby read arrives,
            # or during backfill. Check-in also closes the lobby before play starts.
            if (match.effective_match_kind == "multiplayer"
                    and (match.status in ("ongoing", "over") or match.ready_by is not None)
                    and match.matchmaking_elo_floor is None and match.seat_of(caller_id)):
                return None
            self._check_opponent_invite_lobby(match)
            return match

        if self._plain_read(read_lobby) is None:
            return []
        self._backfill_previous_opponents(caller_id)

        def read():
            match = read_lobby()
            if match is None:
                return []
            owner = self._require_user(caller_id)
            excluded = {caller_id, *match.human_user_ids, *match.removed_user_ids}
            users = {}
            for user_id in sorted(owner.previous_opponent_ids | owner.friend_ids):
                user = self._opponent_account(user_id)
                if (user is None or (user.is_tester and not owner.is_tester)
                        or owner.has_block_with(user) or excluded.intersection((user.id, *user.replaced_user_ids))):
                    continue
                users[user.id] = user
            return [
                (user, user.game_ratings.get(match.game_id, ratings.INITIAL_RATING),
                 bool(match.invited_opponent_ids.intersection((user.id, *user.replaced_user_ids))),
                 not owner.friend_ids.isdisjoint((user.id, *user.replaced_user_ids)))
                for user in sorted(users.values(), key=lambda user: (user.display_name.casefold(), user.id))
            ]

        return self._plain_read(read)

    def invite_previous_opponent(self, *, caller_id: str, match_id: str, user_id: str) -> Match:
        self._plain_read(lambda: self._opponent_invite_match(caller_id, match_id))
        self._backfill_previous_opponents(caller_id)
        with self._lock:
            match = self._opponent_invite_match(caller_id, match_id)
            owner = self._require_user(caller_id)
            known = owner.friend_ids | owner.previous_opponent_ids
            player = self._opponent_account(user_id)
            if (player is None or player.id == caller_id
                    or known.isdisjoint((player.id, *player.replaced_user_ids))
                    and not any(self._opponent_account(uid) == player for uid in known)):
                raise NotFoundError("previous opponent not found")
            if owner.has_block_with(player):
                raise ForbiddenError("friend unavailable")
            player_ids = {player.id, *player.replaced_user_ids}
            if not player_ids.isdisjoint(match.human_user_ids):
                return match
            self._check_opponent_invite_lobby(match)
            if not player_ids.isdisjoint(match.removed_user_ids):
                raise ForbiddenError("this opponent was removed from this match")
            if not player_ids.isdisjoint(match.invited_opponent_ids):
                return match
            if len(match.seats) >= self._match_capacity(match):
                raise ConflictError("the match is full")
            if not self._get_game(match.game_id).published:
                raise ConflictError("this game is no longer published")
            if match.bet_per_player == 0 and match.turn_seconds is None and match.timing is None:
                match = self._join(match, caller_id=player.id, added_by_owner=True)
                event = "notify.opponent_added"
            else:
                match = self._save(replace(match, invited_opponent_ids=match.invited_opponent_ids | {player.id}))
                event = "notify.opponent_invited"
            self._notify_match_event(event, match=match, recipient_ids=[player.id],
                                     actor_id=caller_id, actor_name=owner.display_name, tag_suffix="opponent-invite")
            return match

    def _rematch_rounds(self, match: Match) -> tuple[Match, Match | None]:
        """Find the last finished round and any live successor under the match lock."""
        seen = {match.id}
        while match.rematch_match_id and match.rematch_match_id not in seen:
            try:
                successor = self._get_match(match.rematch_match_id)
            except NotFoundError:
                # A player can delete a lobby or a free rematch.
                break
            if successor.status != "over":
                return match, successor
            # A declined lobby never seated everyone. Retry from the played
            # round, and never substitute a different roster from a later game.
            if (successor.end_reason == "rematch_declined"
                    or set(successor.human_user_ids) != set(match.human_user_ids)):
                break
            seen.add(successor.id)
            match = successor
        return match, None

    def visible_rematch_id(self, match: Match, caller_id: str | None) -> str | None:
        """Show players the current rematch, including a pending stake request."""
        with self._lock:
            _, live = self._rematch_rounds(match)
            if caller_id in match.human_user_ids:
                return live.id if live is not None else match.rematch_match_id
            if live is None or live.status != "ongoing":
                return None
            try:
                self._check_test_match_viewer(live, caller_id)
            except NotFoundError:
                return None
            return live.id

    def request_rematch(self, *, caller_id: str, match_id: str) -> Match:
        with self._lock:
            match = self._get_match(match_id)
            if match.club_id or match.tournament_id:
                raise ForbiddenError("this match is view only")
            self._check_match_viewer(match, caller_id)
            if match.community_match:
                self._resolve_replaced(self._require_user(caller_id))
                if match.status != "over":
                    raise ConflictError("a rematch can only be requested after the match ends")
                return self._open_community_match(match.game_id, len(match.seats))
            if match.effective_match_kind != "multiplayer":
                raise ConflictError("start a new single-player match to play again")
            # Resignation deactivates a seat for moves, not for future rounds.
            if caller_id not in match.human_user_ids:
                raise ForbiddenError("you are not a player in this match")
            if match.status != "over":
                raise ConflictError(
                    "a rematch can only be requested after the match ends"
                )
            if match.vacant_random_seats:
                raise ConflictError("the original players are no longer available for a rematch")

            original = match
            match, existing = self._rematch_rounds(match)
            # The pot can be zero after payouts or refunds.
            stake = match.bet_per_player
            if existing is not None:
                # Older free rematches could wait in a lobby. Start it in place
                # when it has no outside players and allows the original roster.
                can_start_legacy_lobby = (
                    existing.status == "waiting_for_players" and not stake and existing.timing is None
                    and set(existing.human_user_ids).issubset(match.human_user_ids)
                    and existing.removed_user_ids.isdisjoint(match.human_user_ids)
                )
                if not can_start_legacy_lobby:
                    if existing.seat_of(caller_id) is not None:
                        self._check_match_viewer(existing, caller_id)
                        return existing
                    return self._join(existing, caller_id=caller_id,
                                      random_opponent=match.matchmaking_elo_floor is not None)

            try:
                game = self._game_for_match_start(match.game_id, "multiplayer")
            except (NotFoundError, ConflictError):
                raise ConflictError("this game is no longer available for rematches") from None
            players = [uid for uid in match.human_user_ids if self._store.get_user(uid) is not None]
            if len(players) not in game.rules.allowed_player_counts or len(players) < 2:
                counts = list(game.rules.allowed_player_counts)
                raise ConflictError(f"the match has {len(players)} players but the game allows {counts}")
            target = match.target_player_count
            if target is not None and target not in game.rules.allowed_player_counts:
                target = len(players)
            players = players[1:] + players[:1]
            if stake:
                self._check_can_stake(caller_id, stake)
            seats = _waiting_seats(
                human_user_ids=[caller_id] if stake else players,
                num_computer_opponents=0,
            )
            if existing is not None:
                rematch = replace(existing, seats=seats, game_version=game.version, target_player_count=target)
            else:
                now = self._clock()
                rematch = Match(
                    id=self._new_id(),
                    game_id=match.game_id,
                    owner_user_id=caller_id,
                    match_kind="multiplayer",
                    game_version=game.version,
                    status="waiting_for_players",
                    seats=seats,
                    state=None,
                    turn_of_player_indices=None,
                    end_reason=None,
                    moves=(),
                    hidden_for_user_ids=frozenset(),
                    created_at=now,
                    updated_at=now,
                    turn_seconds=match.turn_seconds,
                    timing=match.timing,
                    bet_per_player=stake,
                    token_pot=stake,
                    reserved_for_user_ids=frozenset(players) if stake else frozenset(),
                    rematch_player_order=tuple(players) if stake else (),
                    target_player_count=target,
                    matchmaking_elo_floor=match.matchmaking_elo_floor,
                )
            if stake:
                rematch = self._assign_match_invite(rematch)
                self._deduct_stake(caller_id, stake, match_id=rematch.id)
                self._store.put_match(rematch)
            elif rematch.timing and rematch.timing.ready_seconds:
                rematch = self._open_match_check_in(rematch)
            else:
                rematch = self._begin_match(rematch, game)
                assert rematch is not None
                rematch = self._ensure_match_invite(rematch)
                from game_platform.messenger import record_roster_match
                record_roster_match(self, rematch, caller_id, "rematch")
                self.record_match_start(user_id=caller_id, match_id=rematch.id, occurred_at=rematch.updated_at)
            self._save(replace(match, rematch_match_id=rematch.id))
            # Shortcuts must lead through the last finished round. If the new
            # round is deleted or declined, all boards must retry from there.
            if original.id != match.id and original.rematch_match_id != match.id:
                self._store.put_match(replace(original, rematch_match_id=match.id))
            requester = self._require_user(caller_id)
            self._notify_match_event(
                "notify.rematch_request" if rematch.status == "waiting_for_players" else "notify.rematch_started",
                match=rematch,
                recipient_ids=[uid for uid in players if uid != caller_id],
                actor_id=caller_id, actor_name=requester.display_name, tag_suffix="rematch",
            )
            return rematch

    def decline_rematch(self, *, caller_id: str, match_id: str) -> None:
        with self._lock:
            match = self._get_match(match_id)
            if caller_id not in match.reserved_for_user_ids or caller_id == match.owner_user_id:
                raise ForbiddenError("only an invited opponent can decline this rematch")
            if not match.awaiting_rematch_confirmation:
                raise ConflictError("the rematch has already started")
            self._refund_held_pot(match)
            self._save(replace(match, status="over", end_reason="rematch_declined", token_pot=0))

    def _check_can_stake(self, user_id: str, amount: int) -> None:
        """Raises unless [user_id] already has [amount] tokens to stake."""
        user = self._store.get_user(user_id)
        if user is None:
            raise NotFoundError("player not found")
        if user.token_balance < amount:
            raise ConflictError("a player has insufficient tokens")

    def _record_token_movement(
        self, user: User, amount: int, *, reason: TokenMovementReason,
        match_id: str | None = None, source: str = "",
    ) -> None:
        """Save a movement alongside its balance change, before background export.

        Query storage stages this durable event in the same transaction as the
        user and match. Its worker materializes the permanent, insert-only row.
        Movements with a [source] get the deterministic id
        sha256(user|reason|source) from core_rewards, which makes reward and
        purchase entries idempotent; legacy movements keep random ids.
        """
        if not amount:
            return
        entry_id = (
            core_rewards.ledger_entry_id(user.id, reason, source)
            if source else str(uuid.uuid4())
        )
        self._store.append_token_movement(TokenMovement(
            id=entry_id, user_id=user.id, amount=amount,
            balance_before=user.token_balance, reason=reason, match_id=match_id,
            source=source,
            created_at=self._clock(),
        ))

    def _credited_user(self, user: User, amount: int, **changes: Any) -> User:
        """Apply a recorded credit to both the wallet and its private running total."""
        total = user.token_credit_total + amount
        # One move can pay several players and several rewards per player.
        # Only count committed credits, never an aborted transaction attempt.
        state = portal_analytics.request_state.get()
        if state is not None and amount > 0:
            def credit() -> None:
                credits = getattr(state, "token_credits", {})
                credits[user.id] = (credits.get(user.id, (0, 0))[0] + amount, total)
                state.token_credits = credits

            transaction = getattr(getattr(self._store, "_local", None), "uow", None)
            if transaction is not None:
                transaction["after"].append(credit)
            else:
                credit()
        return replace(user, token_balance=user.token_balance + amount, token_credit_total=total, **changes)

    def _ledger_entry_exists(self, entry_id: str) -> bool:
        getter = getattr(self._store, "get_token_movement", None)
        if getter is not None:
            return getter(entry_id) is not None
        return any(m.id == entry_id for m in self._store.list_token_movements(limit=100))

    def _award_tokens(
        self, user: User, amount: int, *, reason: TokenMovementReason,
        source: str, match_id: str | None = None,
    ) -> bool:
        """Record an idempotent reward entry for [user]; True when it is new.

        The caller credits the balance only when this returns True, so a
        replayed finish, challenge or backfill never pays twice.
        """
        if amount <= 0:
            return False
        entry_id = core_rewards.ledger_entry_id(user.id, reason, source)
        if self._ledger_entry_exists(entry_id):
            return False
        self._record_token_movement(user, amount, reason=reason, source=source, match_id=match_id)
        return True

    def _deduct_stake(self, user_id: str, amount: int, *, match_id: str) -> None:
        """Takes [amount] tokens from a player entering a paid match."""
        user = self._store.get_user(user_id)
        if user is None:
            raise NotFoundError("player not found")
        if user.token_balance < amount:
            raise ConflictError("a player has insufficient tokens")
        self._record_token_movement(user, -amount, reason="started_match", match_id=match_id)
        self._store.put_user(
            replace(
                user,
                token_balance=user.token_balance - amount,
            )
        )

    def _credit_tokens(
        self, user_id: str, amount: int, *, reason: TokenMovementReason,
        match_id: str,
    ) -> None:
        """Gives [amount] tokens back to a player (a payout, a settlement
        share, a refund). A missing user is skipped: their account is gone,
        and a payout must not fail the match over it."""
        if not amount:
            return
        user = self._store.get_user(user_id)
        if user is not None:
            self._record_token_movement(user, amount, reason=reason, match_id=match_id)
            self._store.put_user(self._credited_user(user, amount))

    def _fund_match_tokens(self, match: Match) -> list[str]:
        humans = [seat.user_id for seat in match.seats if seat.kind == "human"]
        if match.bet_per_player and len(humans) != len(match.seats):
            raise InvalidRequestError("computer opponents cannot enter paid matches")
        if len(set(humans)) != len(humans):
            raise InvalidRequestError("duplicate accounts cannot wager against themselves")
        for uid in humans:
            self._check_can_stake(uid, match.bet_per_player)
        for uid in humans:
            self._deduct_stake(uid, match.bet_per_player, match_id=match.id)
        return humans

    # Server-side game logic (v2 Game API, docs/server-side-game-api.md).
    # Everything in this section runs with the platform lock held.

    def _run_game_tests(
        self,
        *,
        server_code: str,
        game_schemas: dict[str, JsonValue],
        rules: GameRules,
        game_id: str | None,
        budget_seconds: float = 10.0,
        contract: dict[str, JsonValue] | None = None,
        public_rules_state: bool = False,
    ) -> GameTestReport:
        stored = (
            self._store.get_game_test_seeds(game_id) if game_id else None
        )
        if contract is None:
            source = self._store.get_game(game_id) if game_id else None
            contract = (getattr(source, 'import_package', None) or {}).get('unit_tests')
        if contract:
            from game_platform.game_contract import verify_examples
            from game_platform.game_testing import TestFailure
            examples = verify_examples(server_code, contract, public_rules_state=public_rules_state)
            failures = [result for result in examples if not result['passed']]
            if failures:
                return GameTestReport(passed=False, walks_completed=0, moves_made=0, too_slow=False,
                    failures=tuple(TestFailure(function='approved_example', message=result['name'] + ': ' + result['error'],
                        seed=0, player_count=0, move_number=0) for result in failures))
        report = test_server_code(
            server_code,
            game_schemas=game_schemas,
            game_id=game_id or "unsaved",
            rules=rules,
            regression_seeds=stored.seeds if stored else (),
            contract=contract,
            public_rules_state=public_rules_state,
            budget_seconds=budget_seconds,
        )
        if game_id:
            self._store.put_game_test_seeds(
                GameTestSeeds(
                    game_id=game_id,
                    seeds=report.failed_seeds[:MAX_STORED_TEST_SEEDS],
                )
            )
        return report

    def _gate_server_code(
        self,
        game_id: str,
        server_code: str,
        rules: GameRules,
        game_schemas: dict[str, JsonValue] | None,
        *,
        budget_seconds: float = 10.0,
        contract: dict[str, JsonValue] | None = None,
        public_rules_state: bool = False,
    ) -> None:
        """The publish gate (Phase 5): server code about to be published
        must pass the random-walk tests, or publishing is refused. The schemas are
        given, never generated here."""
        if game_schemas is None:
            raise InvalidRequestError(
                "a game with server code needs its game_schemas; give them when creating the game"
            )
        report = self._run_game_tests(
            server_code=server_code,
            game_schemas=game_schemas,
            rules=rules,
            game_id=game_id,
            budget_seconds=budget_seconds,
            contract=contract,
            public_rules_state=public_rules_state,
        )
        if report.passed:
            return
        first = report.failures[0]
        summary = f"{first.function}: {first.message.splitlines()[0][:160]}"
        raise InvalidRequestError(
            f"the game's server code failed its tests: {summary} "
            f"(seed {first.seed})"
        )

    def _logic_for(self, game: Game) -> GameLogic:
        key = (game.id, game.version)
        logic = self._logic_cache.get(key)
        if logic is None:
            if game.game_schemas is None:
                error = GameLogicError(
                    f"game {game.id} version {game.version} has no game_schemas; "
                    "add game_schemas to it before enabling this game"
                )
                error.bug_report = {"kind": "invalid_game_schemas", "phase": "load"}
                raise error
            contract = (game.import_package or {}).get('unit_tests')
            if contract:
                from game_platform.game_contract import ContractLogic
                logic = ContractLogic(
                    game.server_code or "",
                    contract,
                    game_schemas=game.game_schemas,
                    game_id=game.id,
                    game_version=game.version,
                )
            else:
                logic = GameLogic(
                    game.server_code or "",
                    game_schemas=game.game_schemas,
                    game_id=game.id,
                    game_version=game.version,
                )
            self._logic_cache[key] = logic
        return logic

    def _has_logic_function(self, game: Game, match: Match, function: str) -> bool:
        try:
            return self._logic_for(game).has(function)
        except GameLogicError as error:
            self._record_logic_error(game, function, error, match=match)
            raise GameExecutionError(f"the game's server code failed in {function}") from error

    def _game_ctx(self, match: Match, *, pot: int | None = None) -> dict[str, Any]:
        """The ctx every game function receives: who is playing (by player
        id), the pot, and how many moves have been made."""
        players: list[dict[str, Any]] = []
        for seat in match.seats:
            player_id = match.player_id_of(seat)
            if seat.kind == "human":
                user = self._store.get_user(seat.user_id) if seat.user_id is not None else None
                players.append(
                    {
                        "id": player_id,
                        "kind": "human",
                        "display_name": user.display_name if user else "",
                        "picture_url": display_picture(user) if user else "",
                        "max_loss": match.bet_per_player,
                        "active": seat.active,
                    }
                )
            else:
                number = seat.player_index + 1 if match.tournament_bots else player_id.rsplit("-", 1)[-1]
                players.append(
                    {
                        "id": player_id,
                        "kind": "computer",
                        "display_name": f"Computer {number}",
                        "picture_url": computer_avatar(player_id),
                        "max_loss": 0,
                        "active": seat.active,
                    }
                )
        return {
            "players": players,
            "pot": match.token_pot if pot is None else pot,
            "move_count": len(match.moves),
            **({"computer_difficulty": "medium"} if match.tournament_bots else {}),
        }

    def _call_seed(self, match: Match) -> int:
        """The seed for the next logic call (see [_call_seed_at])."""
        return self._call_seed_at(match, len(match.moves))

    def _call_seed_at(self, match: Match, move_number: int) -> int:
        """The seed for the logic call made with [move_number] moves on the
        match: derived from the match's secret seed and the move number
        (-1 is reserved for initialization),
        so calls differ within a match but a replay with the same secret
        reproduces every call exactly. The derivation is a hash of the
        secret, so observed random outcomes reveal nothing about the
        seeds of later calls."""
        if getattr(match, "seed_version", 1) >= 2:
            digest = hashlib.sha256(
                f"call-seed:{match.seed}:{move_number}".encode()
            ).digest()
            return int.from_bytes(digest if match.seed_version >= 3 else digest[:4], "big")
        # Legacy matches (seed derived from the public match id, or 0) are
        # rekeyed before any state-changing logic call; this branch only
        # serves read-only calls (views, logs) until then.
        return (match.seed + move_number) % (2**32)

    def _rekey_seed(self, match: Match) -> Match:
        """Upgrades public/32-bit legacy streams to a fresh 256-bit secret.
        This protects future draws; it cannot erase information about a
        previously dealt legacy deck. Called before a match's
        state-changing logic calls; the caller saves the returned match,
        so the rekey persists."""
        if match.seed_version >= 3:
            return match
        return replace(match, seed=self._new_seed(), seed_version=3)

    def _view_seed(self, match: Match, player_id: str | None) -> int:
        # A view may legitimately use randomness. It must not reveal the RNG
        # stream used by applyMove, nor another player's randomized view.
        digest = hashlib.sha256(
            f"view-seed:{match.seed}:{len(match.moves)}:{player_id}".encode()
        ).digest()
        return int.from_bytes(digest, "big")

    def _logic_seed(self, match: Match, function: str) -> int:
        if function == "applyMove":
            return self._call_seed(match)
        if function == "newMatch":
            return self._call_seed_at(match, -1)
        roster = [(match.player_id_of(seat), seat.active) for seat in match.seats]
        digest = hashlib.sha256(
            f"function-seed:{match.seed}:{function}:{len(match.moves)}:{roster}".encode()
        ).digest()
        return int.from_bytes(digest, "big")

    def _call_logic(
        self,
        game: Game,
        match: Match,
        function: str,
        *args: Any,
        time_limit_seconds: float | None = None,
        move_hint: bool = False,
    ) -> Any:
        """Runs one game function; records bug-level failures on the game
        version and raises a PlatformError for them. InvalidMove passes
        through: it is the player's fault, not a bug."""
        started = time.perf_counter()
        ctx = self._game_ctx(match)
        if move_hint:
            # Override only this decision, including when tournament bots play on Medium.
            ctx.update(computer_difficulty="hard", computer_move_budget_ms=HARD_MOVE_BUDGET_MS,
                       public_rules_state=game.public_rules_state)
            time_limit_seconds = HARD_MOVE_BUDGET_MS / 1000
        invocation = {"ctx": ctx, "seed": self._logic_seed(match, function),
                      "now": self._clock(), "time_limit_seconds": time_limit_seconds}
        try:
            result = self._logic_for(game).call(
                function,
                *args,
                **invocation,
            )
        except InvalidMoveError as error:
            self._log_illegal_move(game, match, function, args, error)
            raise
        except GameLogicError as error:
            self._record_logic_error(game, function, error, match=match, args=args, invocation=invocation)
            raise GameExecutionError(
                f"the game's server code failed in {function}"
            ) from error
        self._log_if_slow(
            game, match, function, args,
            (time.perf_counter() - started) * 1000, time_limit_seconds,
        )
        return result

    def _record_logic_error(
        self,
        game: Game,
        function: str,
        error: Exception,
        *,
        match: Match | None = None,
        args: Sequence[Any] | None = None,
        invocation: dict[str, Any] | None = None,
    ) -> None:
        evidence = getattr(error, "bug_report", None)
        if isinstance(error, InvalidMoveError):
            evidence = getattr(error, "rejected_call_report", None)
            if evidence is not None:
                evidence = {**evidence, "kind": "invalid_computer_move"}
        if evidence is not None and invocation is not None and evidence.get("phase") == "load":
            evidence = {**evidence, "arguments": list(args or ()),
                        "function": function,
                        "ctx": invocation["ctx"], "seed": str(invocation["seed"]),
                        "seed_type": "integer", "effective_seed": GameLogic._effective_seed(invocation["seed"]),
                        "frozen_time_millis": int(invocation["now"].timestamp() * 1000),
                        "input_json": json.dumps({"args": list(args or ()), "ctx": invocation["ctx"]})}
        self._log_logic_error(game, function, error, match, args, evidence=evidence)
        self._store.add_game_version_error(
            GameVersionError(
                id=self._new_id(),
                game_id=game.id,
                game_version=game.version,
                function=function,
                message=str(error)[:2000],
                created_at=self._clock(),
            )
        )

    def _game_log_fields(self, game: Game, match: Match | None, function: str) -> dict[str, Any]:
        """Who and what a game-function log line is about, to find it again."""
        fields: dict[str, Any] = {
            "game_id": game.id,
            "game_version": game.version,
            "game_name": game.name,
            "function": function,
        }
        if match is not None:
            fields.update(
                match_id=match.id,
                move_count=len(match.moves),
                # With the state and the seed, a call can be repeated exactly.
                seed=self._logic_seed(match, function) if function != "viewFor" else None,
            )
        return fields

    def _log_logic_error(
        self,
        game: Game,
        function: str,
        error: Exception,
        match: Match | None,
        args: Sequence[Any] | None,
        *,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        """A bug in a game's server code: a timeout, too much memory, an exception, a
        bad result, or a computer's move that the game itself rejects. Logged with the
        function's inputs, so it can be reproduced."""
        monitor = observability.current()
        limit = monitor.config.max_logged_game_input_bytes
        text = str(error).lower()
        if isinstance(error, InvalidMoveError):
            event = "computer_illegal_move"
        elif isinstance(error, GameLogicTimeout):
            event = "game_function_timeout"
        elif "memory" in text:
            event = "game_function_memory"
        else:
            event = "game_function_error"
        monitor.count("game_errors")
        fields = self._game_log_fields(game, match, function)
        if match is not None:
            fields["ctx"] = observability.capture(self._game_ctx(match), limit)
        if args is not None:
            fields["inputs"] = observability.capture(list(args), limit, keep_long_strings=True)
        if evidence is not None:
            from game_platform.game_replay_log import log_replay

            fields.update(log_replay(game, function, match, evidence))
            for metric in ("duration_seconds", "time_limit_seconds",
                           "memory_used_bytes", "memory_limit_bytes"):
                if metric in evidence:
                    fields[metric] = evidence[metric]
        else:
            fields["replay_available"] = False
        observability.log_event(
            event,
            f"{function} failed in {game.name} v{game.version}: {str(error)[:300]}",
            level=logging.ERROR,
            alert="minor",
            error=str(error)[:2000],
            error_type=type(error).__name__,
            **fields,
        )

    def _log_illegal_move(
        self,
        game: Game,
        match: Match,
        function: str,
        args: Sequence[Any],
        error: InvalidMoveError,
    ) -> None:
        """The game rejected a move. That is usually a player's mistake, so it is only
        counted and logged (a computer's rejected move is a bug: see above)."""
        player_id = args[1] if len(args) > 1 else None
        if isinstance(player_id, str) and player_id.startswith("computer-"):
            return
        monitor = observability.current()
        monitor.count("illegal_moves")
        observability.log_event(
            "illegal_move",
            f"{function} rejected a move in {game.name}: {error.message[:200]}",
            level=logging.INFO,
            reason=error.message[:500],
            player_id=player_id,
            move=observability.capture(args[2] if len(args) > 2 else None, 2048),
            inputs=observability.capture(list(args), monitor.config.max_logged_body_bytes),
            **self._game_log_fields(game, match, function),
        )

    def _log_if_slow(
        self,
        game: Game,
        match: Match,
        function: str,
        args: Sequence[Any],
        elapsed_ms: float,
        time_limit_seconds: float | None,
    ) -> None:
        """A game function that ran, but took a worrying share of its time limit."""
        monitor = observability.current()
        limit_ms = (time_limit_seconds or TIME_LIMIT_SECONDS) * 1000
        # "Slow" scales with the limit: playerLeft is allowed 2 s, other calls 100 ms.
        slow_ms = monitor.config.game_function_slow_ms * limit_ms / (TIME_LIMIT_SECONDS * 1000)
        if elapsed_ms < slow_ms:
            return
        monitor.count("game_slow_calls")
        observability.log_event(
            "game_function_slow",
            f"{function} took {elapsed_ms:.0f} ms in {game.name} (limit {limit_ms:.0f} ms)",
            level=logging.WARNING,
            elapsed_ms=round(elapsed_ms, 1),
            limit_ms=round(limit_ms),
            inputs=observability.capture(
                list(args), monitor.config.max_logged_game_input_bytes, keep_long_strings=True
            ),
            **self._game_log_fields(game, match, function),
        )

    def _turn_indices(
        self, match: Match, result: Any
    ) -> frozenset[int] | None:
        """A logic result's turn (player ids) as seat indices; None ends the
        match. The runner has already checked the ids are players."""
        turn = result.get("turn")
        if turn is None:
            return None
        return frozenset(
            match.seat_of_player_id(player_id).player_index for player_id in turn
        )

    def _apply_logic_result(
        self,
        match: Match,
        *,
        result: Any,
        mover_seat: Seat,
        move: JsonValue,
        made_by_user_id: str,
        leaving: bool = False,
        move_received_at: dt.datetime | None = None,
        payout_order: dict[int, int | Fraction] | None = None,
    ) -> Match:
        """Saves the match a logic result describes: the new state, the move
        that produced it, the next turn, and — when the match ends — the
        token payouts the game returned, credited to the human players."""
        turn_indices = self._turn_indices(match, result)
        pot, payouts_by_index = self._pay_logic_result(
            match, result, reason="left_match" if leaving else "match_ended",
        )
        now = self._clock()
        banks = match.time_banks_ms
        starts = match.player_turn_starts
        if starts and move_received_at is not None:
            mover = mover_seat.player_index
            updated_banks = list(banks)
            updated_starts: list[dt.datetime | None] = []
            for i, started in enumerate(starts):
                has_turn = i in (turn_indices or ())
                # Simultaneous turns retain their elapsed time unless that seat moved.
                if i != mover and started is not None and has_turn:
                    updated_starts.append(started)
                    continue
                if banks and started is not None:
                    elapsed = move_received_at - started - dt.timedelta(seconds=match.delay_seconds)
                    used_ms = max(0, elapsed // dt.timedelta(milliseconds=1))
                    bonus_ms = match.increment_seconds * 1000 if i == mover and not leaving else 0
                    updated_banks[i] = max(0, banks[i] - used_ms) + bonus_ms
                updated_starts.append(now if has_turn else None)
            banks = tuple(updated_banks)
            starts = tuple(updated_starts)
        record = Move(
            move_number=len(match.moves) + 1,
            player_index=mover_seat.player_index,
            made_by_user_id=made_by_user_id,
            created_at=now,
            new_state=result.get("state"),
            next_turn_player_indices=turn_indices,
            move=move,
            player_id=match.player_id_of(mover_seat),
        )
        return self._save(
            replace(
                match,
                state=result.get("state"),
                seats=(
                    _replace_seat(match.seats, replace(mover_seat, active=False))
                    if leaving else match.seats
                ),
                moves=append_move(match.moves, record),
                turn_of_player_indices=turn_indices,
                status="ongoing" if turn_indices is not None else "over",
                end_reason=(
                    None if turn_indices is not None
                    else "player_left" if leaving else "finished"
                ),
                outcome=self._logic_outcome(match, result),
                token_pot=pot,
                token_payouts=payouts_by_index,
                pending_leave=None,
                turn_started_at=now if turn_indices is not None and match.turn_seconds else None,
                time_banks_ms=banks,
                player_turn_starts=starts,
            ),
            payout_order=payout_order,
        )

    @staticmethod
    def _logic_outcome(match: Match, result: dict[str, Any]) -> dict[str, JsonValue] | None:
        outcome = result.get("outcome")
        if outcome is None:
            return None
        resolved: dict[str, JsonValue] = {"kind": outcome["kind"]}
        indices = {match.player_id_of(seat): seat.player_index for seat in match.seats}
        if outcome["kind"] == "win":
            resolved["winner_indices"] = [indices[player_id] for player_id in outcome["winner_ids"]]
        if match.tournament_bots and "ranked_ids" in result:
            resolved["ranked_indices"] = [indices[player_id] for player_id in result["ranked_ids"]]
        return resolved

    def _pay_logic_result(
        self, match: Match, result: dict[str, Any], *,
        reason: TokenMovementReason = "match_ended",
    ) -> tuple[int, dict[int, int] | None]:
        """Validate the entire distribution before transferring any tokens."""
        GameLogic._validate_result("applyMove", result, self._game_ctx(match))
        if reason == "match_ended" and result.get("turn") is not None:
            reason = "match_payout"
        payouts = dict(match.token_payouts or {})
        raw = result.get("payouts") or {}
        for player_id, amount in raw.items():
            seat = match.seat_of_player_id(player_id)
            self._credit_tokens(seat.user_id or "", amount, reason=reason, match_id=match.id)
            payouts[seat.player_index] = payouts.get(seat.player_index, 0) + amount
        return match.token_pot - sum(raw.values()), payouts if raw else match.token_payouts

    def _notify_after_move(
        self, *, before: Match, saved: Match, mover_user_id: str
    ) -> None:
        """The notifications a move causes."""
        if saved.status == "over":
            self._notify_match_event(
                "notify.match_over",
                match=saved,
                recipient_ids=[
                    user_id
                    for user_id in saved.human_user_ids
                    if user_id != mover_user_id
                ], actor_id=mover_user_id,
                tag_suffix="over",
            )
        elif not saved.matchmaking_paused:
            mover = self._store.get_user(mover_user_id) if mover_user_id else None
            gained = (saved.turn_of_player_indices or frozenset()) - (
                before.turn_of_player_indices or frozenset()
            )
            self._notify_match_event(
                "notify.turn",
                match=saved,
                recipient_ids=[
                    seat.user_id
                    for seat in saved.seats
                    if seat.player_index in gained
                    and seat.user_id is not None
                    and seat.user_id != mover_user_id
                ],
                actor_id=mover_user_id, actor_name=mover.display_name if mover is not None else "",
                tag_suffix="turn",
            )

    def _begin_match(
        self, match: Match, game: Game, *, joining_user_id: str | None = None,
        random_opening: bool = False,
    ) -> Match | None:
        """Starts a match: runs newMatch, saves the result, and lets any
        computer with the first turn move. The pot is already staked —
        matches take each human's stake as they join (see [_new_match]
        and [_join]) — except matches created before that, which are
        funded here, all at once."""
        if len(match.seats) not in game.rules.allowed_player_counts:
            counts = list(game.rules.allowed_player_counts)
            raise ConflictError(f"the match has {len(match.seats)} players but the game allows {counts}")
        target = match.target_player_count
        if target is not None and target not in game.rules.allowed_player_counts:
            target = len(match.seats)
        match = replace(match, game_version=game.version, target_player_count=target)
        if match.timing is not None:
            timing = match.timing
            bank = timing.bank_seconds
            match = replace(
                match, ready_by=None, ready_player_indices=frozenset(),
                time_banks_ms=(bank * 1000,) * len(match.seats) if bank is not None else (),
                player_turn_starts=(None,) * len(match.seats),
                increment_seconds=timing.increment_seconds, delay_seconds=timing.delay_seconds,
            )
        match = self._rekey_seed(match)
        fund_legacy_pot = bool(match.bet_per_player and not match.token_pot)
        joining_stake = match.bet_per_player if joining_user_id is not None else 0
        if joining_user_id is not None and joining_stake:
            self._check_can_stake(joining_user_id, joining_stake)
        pot = match.token_pot
        if fund_legacy_pot:
            pot = match.bet_per_player * len(match.human_user_ids)
        else:
            pot += joining_stake
        funded_view = replace(match, token_pot=pot)
        invocation = {"ctx": self._game_ctx(funded_view),
                      "seed": self._logic_seed(match, "newMatch"), "now": self._clock()}
        try:
            result = self._logic_for(game).call(
                "newMatch",
                # Initialization must not reveal/reuse the first move's RNG.
                **invocation,
            )
            turn_indices = self._turn_indices(match, result)
            if random_opening:
                if turn_indices is None or len(turn_indices) != 1:
                    return None
                # Claim the seat chosen by newMatch and preserve its rules ID.
                (first_index,) = turn_indices
                first_seat = replace(match.seats[first_index], user_id=match.owner_user_id)
                match = self._assign_match_invite(
                    replace(match, seats=_replace_seat(match.seats, first_seat))
                )
                funded_view = replace(match, token_pot=pot)
            # Initialize and validate the game before charging anyone. Stores
            # backed by a local file do not roll back a failed operation.
            if fund_legacy_pot:
                self._fund_match_tokens(match)
            elif joining_user_id is not None and joining_stake:
                self._deduct_stake(joining_user_id, joining_stake, match_id=match.id)
            pot, payouts = self._pay_logic_result(funded_view, result)
        except GameLogicError as error:
            self._record_logic_error(game, "newMatch", error, match=funded_view, args=(), invocation=invocation)
            raise PlatformError(
                "the game's server code failed in newMatch"
            ) from error
        started_at = self._clock() if match.turn_seconds or match.player_turn_starts else None
        saved = self._save(
            replace(
                match,
                status="ongoing" if turn_indices is not None else "over",
                invited_opponent_ids=frozenset(),
                end_reason=None if turn_indices is not None else "finished",
                outcome=self._logic_outcome(match, result),
                state=result.get("state"),
                initial_state=result.get("state"),
                initial_turn_player_indices=turn_indices,
                turn_of_player_indices=turn_indices,
                token_pot=pot,
                token_payouts=payouts,
                turn_started_at=started_at if match.turn_seconds else None,
                player_turn_starts=tuple(
                    started_at if i in (turn_indices or ()) else None
                    for i in range(len(match.player_turn_starts))
                ),
            )
        )
        portal_analytics.after_commit(self._store, saved.effective_match_kind)
        self._record_started_match_activity(saved)
        self._schedule_computer_moves(saved)
        return self._store.get_match(match.id) or saved

    def _schedule_computer_moves(self, match: Match) -> None:
        """Arranges for the computer seats holding the turn of a v2 match to
        move: immediately when the configured delay is zero, otherwise on a
        timer, so the moves happen even if no human is online to watch."""
        if match.single_player_state is not None:
            return
        game = self._store.get_game_version(match.game_id, match.game_version)
        if (
            game is None
            or not game.is_declarative
            or not game.server_code
            or match.status != "ongoing"
            or (not match.tournament_bots and len(match.active_human_user_ids) != 1)
            or not match.turn_of_player_indices
            or not any(
                match.seats[index].kind == "computer"
                for index in match.turn_of_player_indices
            )
        ):
            return
        if self._computer_move_delay_seconds <= 0:
            self._run_computer_moves(match.id)
            return
        timer = threading.Timer(
            self._computer_move_delay_seconds,
            self._run_computer_moves,
            args=(match.id,),
        )
        timer.daemon = True
        timer.start()

    def resume_computer_moves(self) -> None:
        """Schedules computer moves for every ongoing match that is
        waiting on a computer seat. Moves are arranged on timers as play
        advances, and a server restart loses those timers, which would
        leave such a match stuck on the computer's turn forever; called
        once at startup so those matches pick up where they left off."""
        for match in self._store.list_all_matches():
            if match.status == "ongoing":
                self._schedule_computer_moves(match)

    def _run_computer_moves(self, match_id: str) -> None:
        """Moves every computer seat that holds the turn, one after another,
        until a human is to move or the match ends. A game whose computer
        logic fails is recorded and the match is left as it was."""
        with self._lock:
            match = self._store.get_match(match_id)
            if match is not None and match.single_player_state is not None:
                return
            if match is not None and not self._match_is_declarative(match):
                return
            if match is not None:
                match = self._enforce_clock(match)
                match = self._rekey_seed(match)
            if (match is None or match.status != "ongoing"
                    or (not match.tournament_bots and len(match.active_human_user_ids) != 1)):
                return
            game = self._store.get_game_version(match.game_id, match.game_version)
            if game is None or not game.server_code:
                return
            current = match
            # Games could in principle pass the turn between computers
            # forever; the cap keeps a broken game from wedging the server.
            # The chain also holds the platform lock the whole time, so it
            # is bounded by time as well: past a minimum burst of actions, a
            # chain that has held the lock longer than the budget continues
            # on a timer instead of starving every other request.
            # The same chain runs on the scalable (durable-job) store: the
            # job's revision fence is checked when the job is claimed, the
            # match is re-read under the lock at entry, and every action
            # saves through the store before the next one is computed, so
            # one job run may advance all consecutive computer turns instead
            # of paying the move delay again for each computer seat.
            started = time.perf_counter()
            actions = 0
            for _ in range(1000):
                if (
                    current.status != "ongoing"
                    or not current.turn_of_player_indices
                ):
                    return
                computer_seats = [
                    seat
                    for seat in current.seats
                    if seat.player_index in current.turn_of_player_indices
                    and seat.kind == "computer"
                ]
                if not computer_seats:
                    return
                if (
                    actions >= _CHAIN_MIN_ACTIONS_PER_RUN
                    and time.perf_counter() - started > _CHAIN_TIME_BUDGET_SECONDS
                ):
                    break
                seat = computer_seats[0]
                player_id = current.player_id_of(seat)
                try:
                    move = self._call_logic(
                        game, current, "computerMove", current.state, player_id
                    )
                    result = self._call_logic(
                        game,
                        current,
                        "applyMove",
                        current.state,
                        player_id,
                        move,
                    )
                except InvalidMoveError as error:
                    # A computer move the game itself rejects is a game bug.
                    self._record_logic_error(
                        game, "applyMove", error,
                        match=current, args=(current.state, player_id, move),
                    )
                    return
                except PlatformError as error:
                    # Already recorded by _call_logic; leave the match as is.
                    # A timeout can be transient load, though: re-arm the
                    # chain a bounded number of times instead of leaving the
                    # match stuck on the computer's turn until a restart.
                    if isinstance(error.__cause__, GameLogicTimeout):
                        retries = self._chain_timeout_retries.get(match_id, 0) + 1
                        if retries <= _CHAIN_TIMEOUT_RETRY_LIMIT:
                            self._chain_timeout_retries[match_id] = retries
                            self._schedule_chain_continuation(
                                match_id,
                                delay_seconds=_CHAIN_TIMEOUT_RETRY_DELAY_SECONDS,
                            )
                    return
                before = current
                current = self._apply_logic_result(
                    current,
                    result=result,
                    mover_seat=seat,
                    move=move,
                    made_by_user_id="",
                    move_received_at=self._clock() if current.tournament_bots and current.player_turn_starts else None,
                )
                self._notify_after_move(
                    before=before, saved=current, mover_user_id=""
                )
                actions += 1
                self._chain_timeout_retries.pop(match_id, None)
                if getattr(self._store, "scalable", False):
                    # The query store fences every save on the persisted
                    # move history, whose count only advances when the match
                    # is re-read; a chain that kept applying moves to the
                    # in-memory record would be rejected as stale on its
                    # second action. This process's committed writes are
                    # written through to its read cache, so the re-read is
                    # the just-saved record — the same fresh start the next
                    # durable job would get.
                    refreshed = self._store.get_match(match_id)
                    if refreshed is None:
                        return
                    current = refreshed
            # The loop stopped (time budget or action cap) while a computer
            # may still hold the turn: continue on a timer, with the lock
            # released in between.
            if (
                current.status == "ongoing"
                and current.turn_of_player_indices
                and any(
                    current.seats[index].kind == "computer"
                    for index in current.turn_of_player_indices
                )
            ):
                self._schedule_chain_continuation(match_id)

    def _schedule_chain_continuation(
        self, match_id: str, *, delay_seconds: float | None = None
    ) -> None:
        """Runs the next slice of a computer-move chain on a timer. Always a
        timer, even when the configured move delay is zero: the point is to
        release the platform lock between slices, not to pace the game."""
        delay = (
            self._computer_move_delay_seconds
            if delay_seconds is None
            else delay_seconds
        )
        timer = threading.Timer(
            max(delay, 0.02), self._run_computer_moves, args=(match_id,)
        )
        timer.daemon = True
        timer.start()

    def view_state(self, match: Match, caller_id: str | None) -> JsonValue:
        """Return public rules state or the projection for this seated player or spectator."""
        if match.single_player_state is not None and caller_id == match.owner_user_id:
            return match.single_player_state.get("state")
        if match.state is None:
            return None
        game = self._store.get_game_version(match.game_id, match.game_version)
        if game is None or not game.is_declarative:
            # Retired HTML games and missing records never execute a view.
            return None
        if not game.server_code:
            # No server code, no view (every game has server code; this
            # covers records that predate that requirement).
            return None
        if game.public_rules_state:
            return match.state
        seat = match.community_seat_of(caller_id)
        if caller_id and not match.community_match:
            seat = match.seat_of(caller_id)
        # Whose eyes: an active seat (or a seat in a finished match) sees
        # through its own viewFor; everyone else — no seat, or a seat
        # that left an ongoing match — spectates through viewFor with no
        # player, the game's public view.
        own_view = seat is not None and (seat.active or match.status != "ongoing")
        player_id = match.player_id_of(seat) if own_view else None
        invocation = {"ctx": self._game_ctx(match), "seed": self._view_seed(match, player_id),
                      "now": self._clock()}
        try:
            return self._logic_for(game).call(
                "viewFor",
                match.state,
                player_id,
                **invocation,
            )
        except (GameLogicError, InvalidMoveError) as error:
            self._record_logic_error(
                game, "viewFor", error,
                match=match, args=(match.state, player_id), invocation=invocation,
            )
            return None

    def can_view_saved_history(self, match: Match, caller_id: str | None) -> bool:
        if caller_id == match.owner_user_id:
            return True
        game = self._store.get_game_version(match.game_id, match.game_version)
        return bool(game and game.public_rules_state)

    def view_history(
        self, match: Match, caller_id: str | None
    ) -> tuple[JsonValue, list[JsonValue]]:
        """Use the live visibility policy for the initial state and each move.

        Private projections use the original historical move count and the
        caller's seat, including the spectator projection for callers without one.
        """
        if match.single_player_state is not None:
            # Device histories contain seat projections, not full historical rules state.
            if not self.can_view_saved_history(match, caller_id):
                return None, [None] * len(match.moves)
            snapshot = match.single_player_state
            return snapshot.get("initialState"), [move.get("new_state") for move in snapshot["moves"]]
        moves = list(match.moves)
        initial_view = self.view_state(
            replace(match, state=match.initial_state, moves=()), caller_id
        )
        move_views = [
            self.view_state(
                replace(match, state=move.new_state, moves=history_prefix(moves, index + 1)),
                caller_id,
            )
            for index, move in enumerate(moves)
        ]
        return initial_view, move_views

    def _open_match_check_in(self, match: Match) -> Match:
        assert match.timing is not None and match.timing.ready_seconds > 0
        deadline = self._clock() + dt.timedelta(seconds=match.timing.ready_seconds)
        return self._save(replace(match, ready_by=deadline, reserved_for_user_ids=frozenset()))

    def ready_match(self, *, caller_id: str, match_id: str) -> Match:
        with self._lock:
            match = self._get_match(match_id)
            seat = self._get_seat(match, caller_id)
            if match.timing is not None and match.status == "ongoing":
                return match
            if match.ready_by is None:
                raise ConflictError("the match is not ongoing")
            ready = match.ready_player_indices | {seat.player_index}
            if ready == match.ready_player_indices:
                return match
            match = replace(match, ready_player_indices=ready)
            if len(ready) < len(match.seats):
                return self._save(match)
            game = self._game_for_match_start(match.game_id, match.effective_match_kind)
            started = self._begin_match(match, game)
            assert started is not None
            self.record_match_start(user_id=caller_id, match_id=started.id, occurred_at=started.updated_at)
            return started

    def start_match(
        self,
        *,
        caller_id: str,
        match_id: str,
    ) -> Match:
        with self._lock:
            match = self._get_owned_match(caller_id=caller_id, match_id=match_id)
            if match.club_id or match.tournament_id or match.ready_by is not None:
                raise ForbiddenError("this match is view only")
            if match.status != "waiting_for_players":
                raise ConflictError("the match has already started")
            if match.matchmaking_elo_floor is not None:
                raise ConflictError("random-opponent matches start when all seats are filled")
            if match.awaiting_rematch_confirmation:
                raise ConflictError("all original players must accept this rematch")
            if match.num_computer_opponents and len(match.human_user_ids) != 1:
                raise ConflictError("computer opponents are only supported in single-player matches")
            num_players = len(match.seats)
            if match.effective_match_kind == "multiplayer" and num_players < 2:
                raise ConflictError("multiplayer matches need at least two human players")
            game = self._game_for_match_start(match.game_id, match.effective_match_kind)
            allowed_player_counts = game.rules.allowed_player_counts
            if num_players not in allowed_player_counts:
                raise ConflictError(
                    f"the match has {num_players} players but the game allows "
                    f"{list(allowed_player_counts)}"
                )
            if match.timing and match.timing.ready_seconds:
                return self._open_match_check_in(replace(match, game_version=game.version))
            # The match starts itself: the game's newMatch decides the
            # state and the first turn.
            started = self._begin_match(match, game)
            assert started is not None
            self.record_match_start(
                user_id=caller_id,
                match_id=started.id,
                occurred_at=started.updated_at,
            )
            return started

    def remove_player(self, *, caller_id: str, match_id: str, user_id: str) -> Match:
        """The owner removes [user_id] from the waiting room, exactly as if they
        had left it (their seat is freed, and a v2 stake taken on joining is
        refunded), and bars them from joining this match again. This is how an
        owner gets rid of a player who can't, or won't, let the match start."""
        with self._lock:
            match = self._get_owned_match(caller_id=caller_id, match_id=match_id)
            if match.tournament_id or match.ready_by is not None:
                raise ForbiddenError("this match is view only")
            if match.status != "waiting_for_players":
                raise ConflictError("players can only be removed before the match starts")
            if match.matchmaking_elo_floor is not None:
                raise ForbiddenError("players cannot be removed from random-opponent matches")
            if user_id == caller_id:
                raise ConflictError(
                    "the owner cannot remove themselves; delete the match instead"
                )
            if match.seat_of(user_id) is None:
                raise NotFoundError("that user is not a player in this match")
            left = self.leave_match(caller_id=user_id, match_id=match_id)
            return self._save(
                replace(left, removed_user_ids=left.removed_user_ids | {user_id})
            )

    def leave_match(self, *, caller_id: str, match_id: str) -> Match:
        with self._lock:
            match = self._get_match(match_id)
            self._check_match_viewer(match, caller_id)
            if match.single_player_state is not None:
                raise ConflictError("delete a single-player save instead of leaving its seats")
            seat = self._get_seat(match, caller_id)
            if match.status == "over":
                raise ConflictError("the match is over")
            game = self._store.get_game_version(match.game_id, match.game_version)
            if game is None or not game.server_code:
                raise ConflictError("the match's game has no server code")
            # A leave is settled by the game's own playerLeft (or the
            # platform's equal split when the game does not decide
            # payouts): see the leave section below.
            return self._leave_match(
                match, game, seat=seat, caller_id=caller_id
            )

    # Leaving a match (Phase 4): the game's playerLeft decides what a
    # leaver is paid, the pot is settled when too few humans remain, and
    # the maybeLeave/playerLeft endpoints let the portal confirm the
    # payout with the player before anything changes.

    def _leave_match(
        self, match: Match, game: Game, *, seat: Seat, caller_id: str
    ) -> Match:
        """Leaving a match. In the waiting room the leaver's stake is
        refunded and their seat freed. Mid-match, the game's playerLeft
        decides the complete result; without that handler the match ends
        and the pot is split equally."""
        if match.status == "waiting_for_players":
            if match.tournament_id or match.ready_by is not None:
                raise ForbiddenError("this match is view only")
            if match.matchmaking_elo_floor is not None:
                return self._leave_random_lobby(match, caller_id)
            if caller_id == match.owner_user_id:
                raise ConflictError(
                    "the owner cannot leave a match that has not started; "
                    "delete it instead"
                )
            # The stake was taken when the player joined; a match created
            # before stakes were taken at join time has an empty pot and
            # nothing to refund.
            staked = (
                match.bet_per_player
                if match.token_pot >= match.bet_per_player
                else 0
            )
            self._credit_tokens(caller_id, staked, reason="left_match", match_id=match.id)
            remaining_humans = [
                user_id
                for user_id in match.human_user_ids
                if user_id != caller_id
            ]
            return self._save(
                replace(
                    match,
                    seats=_waiting_seats(
                        human_user_ids=remaining_humans,
                        num_computer_opponents=match.num_computer_opponents,
                    ),
                    token_pot=match.token_pot - staked,
                    pending_leave=None,
                )
            )
        # Leaving can run random game logic. Persist the upgraded secret
        # with its result, just as an ordinary move does.
        match = self._rekey_seed(match)
        preview = self._compute_leave_preview(match, game, caller_id)
        return self._apply_leave_preview(
            match, seat=seat, caller_id=caller_id, preview=preview
        )

    def _leave_random_lobby(self, match: Match, caller_id: str) -> Match:
        remaining = [user_id for user_id in match.human_user_ids if user_id != caller_id]
        if remaining:
            return self._resize_random_lobby(match, remaining)
        self._delete_match_and_invites(match.id)
        return match

    def _compute_leave_preview(
        self, match: Match, game: Game, caller_id: str
    ) -> dict[str, Any]:
        """Computes the game's playerLeft (or default split) for [caller_id]
        without changing the match: their payout, and the state and
        turn it would produce. This is what maybeLeave stores on the
        match and what leaving applies, so a confirmed leave pays exactly
        what was previewed. A game bug is recorded and answered 500; a
        game refusing the leave with InvalidMove is answered 400."""
        # The rules see the full roster. An unfilled opening with only one
        # other account ends when either account leaves.
        ends_opening = bool(match.vacant_random_seats and len(match.active_human_user_ids) < 3)
        if match.tournament_id or (match.club_id and len(match.seats) == 2):
            return {"player_id": caller_id, "payout": 0, "end": not match.tournament_bots,
                    "move_count": len(match.moves)}
        has_leave_hook = not ends_opening and self._has_logic_function(game, match, "playerLeft")
        if has_leave_hook:
            try:
                result = self._call_logic(
                    game,
                    match,
                    "playerLeft",
                    match.state,
                    match.player_id_of(self._get_seat(match, caller_id)),
                    time_limit_seconds=PLAYER_LEFT_TIME_LIMIT_SECONDS,
                )
            except InvalidMoveError as error:
                raise self._game_message_error(game, error.message) from error
        else:
            # Games without a leave hook use the same result and commit path.
            # Quote the complete split, including remainder tokens, up front.
            humans = [s for s in match.seats if s.kind == "human" and s.active]
            share, extra = divmod(match.token_pot, len(humans))
            result = {"state": match.state, "turn": None, "payouts": {
                match.player_id_of(s): share + (i < extra)
                for i, s in enumerate(humans)
            }}
        return {
            "player_id": caller_id,
            "payout": (result.get("payouts") or {}).get(match.player_id_of(self._get_seat(match, caller_id)), 0),
            "payouts": result.get("payouts") or {},
            "state": result.get("state"),
            "turn": result.get("turn"),
            **({"outcome": result["outcome"]} if "outcome" in result else {}),
            **({} if has_leave_hook else {"equal_split": True}),
            "move_count": len(match.moves),
        }

    def _apply_leave_preview(
        self, match: Match, *, seat: Seat, caller_id: str, preview: dict[str, Any]
    ) -> Match:
        """Apply the complete quoted result once, without creating a bot."""
        if preview.get("move_count", len(match.moves)) != len(match.moves):
            raise ConflictError("the match changed since this leave was previewed")
        if match.tournament_bots:
            saved = self._replace_tournament_players(match, {seat.player_index})
            self._notify_leave(saved, caller_id=caller_id)
            return saved
        if match.tournament_id or (match.club_id and len(match.seats) == 2):
            remaining = [player.player_index for player in match.seats
                         if player.active and player.player_index != seat.player_index]
            saved = self._save(replace(
                match, status="over", end_reason="player_left",
                turn_of_player_indices=None, pending_leave=None,
                outcome={"kind": "win", "winner_indices": remaining} if remaining else {"kind": "draw"},
            ))
            self._notify_leave(saved, caller_id=caller_id)
            return saved
        result = {"state": match.state if preview.get("end") else preview.get("state"),
                  "turn": preview.get("turn"),
                  "payouts": preview.get("payouts", {})}
        if "outcome" in preview:
            result["outcome"] = preview["outcome"]
        if "payouts" not in preview:
            # A preview persisted before this release used the legacy contract.
            GameLogic._validate_result("legacyPlayerLeft", {"payout": preview.get("payout", 0)}, self._game_ctx(match))
            result = GameLogic._legacy_leave_result(
                {**result, "payout": preview.get("payout", 0)},
                match.player_id_of(seat), self._game_ctx(match))
        try:
            GameLogic._validate_result("playerLeft", result, self._game_ctx(match))
        except GameLogicError as error:
            raise GameExecutionError(str(error)) from error
        turn = self._turn_indices(match, result)
        if turn is not None and (seat.player_index in turn or len(match.active_human_user_ids) < 3):
            raise GameExecutionError("playerLeft must exclude the leaver and end when fewer than two humans remain")
        payout_order = None
        if preview.get("equal_split"):
            payout_order = ratings.split_payout_order(match, {
                s.player_index for s in match.seats if s.kind == "human" and s.active
            })
        saved = self._apply_logic_result(
            match, result=result, mover_seat=seat, made_by_user_id=caller_id,
            move={"type": "player_left"}, leaving=True, payout_order=payout_order,
            move_received_at=self._clock() if match.player_turn_starts else None,
        )
        self._notify_leave(saved, caller_id=caller_id)
        return saved

    def _settle_pot(
        self,
        pot: int,
        payouts: dict[int, int],
        *,
        recipients: list[Seat],
        match_id: str,
        reason: TokenMovementReason = "match_ended",
        fixed: dict[int, int] | None = None,
        fallback: tuple[str, int] | None = None,
    ) -> dict[int, int]:
        """Pays out everything left in a pot of [pot] tokens and returns
        the updated per-seat payouts record. [fixed] amounts (by seat
        index) are paid exactly — a preview promised them; what remains
        is split equally among the other [recipients] (in seat order, the
        first seats get the remainder tokens). When there is nobody to
        split among, [fallback] — a (user id, seat index) pair — receives
        what is left, so a match never ends still holding tokens."""
        if pot <= 0:
            return payouts
        remaining = pot
        fixed = fixed or {}
        by_index = {seat.player_index: seat for seat in recipients}
        for index, amount in fixed.items():
            fixed_seat = by_index.get(index)
            if fixed_seat is None or not amount:
                continue
            self._credit_tokens(fixed_seat.user_id or "", amount, reason=reason, match_id=match_id)
            payouts[index] = payouts.get(index, 0) + amount
            remaining -= amount
        others = [seat for seat in recipients if seat.player_index not in fixed]
        if remaining > 0 and others:
            share, extra = divmod(remaining, len(others))
            for position, other in enumerate(others):
                amount = share + (1 if position < extra else 0)
                if amount:
                    self._credit_tokens(other.user_id or "", amount, reason=reason, match_id=match_id)
                    payouts[other.player_index] = (
                        payouts.get(other.player_index, 0) + amount
                    )
            remaining = 0
        if remaining > 0 and fallback is not None:
            user_id, index = fallback
            self._credit_tokens(user_id, remaining, reason=reason, match_id=match_id)
            payouts[index] = payouts.get(index, 0) + remaining
        return payouts

    def _notify_leave(self, saved: Match, *, caller_id: str) -> None:
        """The notifications a leave causes."""
        others = [
            user_id for user_id in saved.human_user_ids if user_id != caller_id
        ]
        if saved.status == "over":
            self._notify_match_event(
                "notify.match_over",
                match=saved,
                recipient_ids=others, actor_id=caller_id,
                tag_suffix="over",
            )
        elif saved.status == "ongoing":
            leaver = self._store.get_user(caller_id)
            self._notify_match_event(
                "notify.player_left",
                match=saved,
                recipient_ids=others,
                actor_id=caller_id, actor_name=leaver.display_name if leaver is not None else "",
                tag_suffix="left",
            )

    def maybe_leave(self, *, caller_id: str, match_id: str) -> Match:
        """Previews leaving an ongoing match (POST
        /matches/{id}/maybeLeave): computes what leaving would pay the
        caller — the game's playerLeft, or the platform's equal split
        when the game does not decide payouts — and stores it on the
        match as its pending leave. Nothing else changes; any move or
        join clears the preview, and [confirm_leave] applies it exactly."""
        with self._lock:
            match = self._get_match(match_id)
            self._check_match_viewer(match, caller_id)
            if match.single_player_state is not None:
                raise ConflictError("delete a single-player save instead of leaving its seats")
            self._get_seat(match, caller_id)
            if match.status == "over":
                raise ConflictError("the match is over")
            if match.status != "ongoing":
                raise ConflictError("the match has not started")
            game = self._store.get_game_version(match.game_id, match.game_version)
            if game is None or not game.server_code:
                raise ConflictError(
                    "the match's game has no server code"
                )
            # A preview and its confirmation must use the same private stream.
            match = self._rekey_seed(match)
            preview = self._compute_leave_preview(match, game, caller_id)
            return self._save(replace(match, pending_leave=preview))

    def confirm_leave(self, *, caller_id: str, match_id: str) -> Match:
        """Applies the caller's stored leave preview (POST
        /matches/{id}/playerLeft), exactly as previewed. A preview only
        stands until the next move or join, so what is applied here is
        never stale."""
        with self._lock:
            match = self._get_match(match_id)
            self._check_match_viewer(match, caller_id)
            if match.single_player_state is not None:
                raise ConflictError("delete a single-player save instead of leaving its seats")
            seat = self._get_seat(match, caller_id)
            if match.status == "over":
                raise ConflictError("the match is over")
            if match.status != "ongoing":
                raise ConflictError("the match has not started")
            preview = match.pending_leave
            if not isinstance(preview, dict) or preview.get("player_id") != caller_id:
                raise ConflictError(
                    "you have no leave to confirm; preview it with maybeLeave first"
                )
            return self._apply_leave_preview(
                match, seat=seat, caller_id=caller_id, preview=preview
            )

    def _check_move_access(self, match: Match, caller_id: str) -> None:
        self._check_match_viewer(match, caller_id)
        if match.tournament_id:
            from game_platform.query_store import QueryStore

            if not getattr(self._store, "scalable", False):
                raise ForbiddenError("this match is view only")
            store = cast(QueryStore, self._store)
            row = store.raw_get(store.ref("tournaments", match.tournament_id))
            if not row or row["status"] not in ("playing", "paused"):
                raise ForbiddenError("this match is view only")
            humans = [seat for seat in match.seats if seat.kind == "human"]
            opponents = [self._opponent_account(seat.user_id or "") for seat in humans]
            if len({user.id for user in opponents if user is not None}) != len(humans):
                raise ForbiddenError("this match is view only")
        if match.single_player_state is not None:
            raise ConflictError("save single-player turns with /matches/single-player-sync")
        if any(t.user_id == caller_id for t in match.timeouts) and (
            match.seat_of(caller_id) is None or match.end_reason == "timed_out"
        ):
            raise ConflictError("your time to move ran out")

    def move_hint(self, *, caller_id: str, match_id: str, expected_move_count: int) -> JsonValue:
        """Choose from the acting player's visible moves without applying one."""
        with self._lock:
            user = self._require_user(caller_id)
            match = self._get_match(match_id)
            self._check_move_access(match, caller_id)
            if match.status != "ongoing":
                raise ConflictError("the match is not ongoing")
            if len(match.moves) != expected_move_count:
                raise ConflictError(f"expected {expected_move_count} moves but the match has {len(match.moves)}")
            if match.community_match:
                caller_id = self._resolve_replaced(user).id
                seat = match.community_seat_of(caller_id)
            else:
                seat = self._get_seat(match, caller_id)
            if (match.matchmaking_paused or not seat or not seat.active
                    or seat.player_index not in (match.turn_of_player_indices or ())):
                raise ForbiddenError("it is not your turn")
            game = self._store.get_game_version(match.game_id, match.game_version)
            if game is None or not game.server_code:
                raise ConflictError("the match's game has no server code")
            if not self._has_logic_function(game, match, "computerMove"):
                return None
            choice = self._call_logic(
                game, match, "computerMove", match.state, match.player_id_of(seat), move_hint=True,
            )
            if choice is None:
                return None
            view = self.view_state(match, caller_id)
            options = view.get("legal_moves", view.get("legal")) if isinstance(view, dict) else None
            if isinstance(options, list) and options:
                from game_platform.game_traces import canonical_json

                target = canonical_json(choice)
                return next((option for option in options if canonical_json(option) == target), None)

            # Older private games expose actions only through their UI. Verify the
            # exact suggestion against this player's view before returning anything.
            spec = (game.import_package or {}).get("declarative_ui")
            if view is None or not isinstance(spec, dict):
                return None
            message = self._board_message(match, view, seat.player_index)
            message["strings"] = spec.get("strings", {})

        from game_platform.declarative_ui import DeclarativeLogic
        from game_platform.game_ui_actions import replay_actions, scene_event

        try:
            ui = DeclarativeLogic(spec)
            frame = ui.reduce(message)
            path = scene_event(ui, message, frame, choice, budget=64, depth=5, return_path=True)
            # Free-form values supplied by the bot cannot prove the action
            # was visible. Only replay gestures on already offered elements.
            if any(event["type"] not in ("tap", "drop", "flip") for event in path):
                return None
            return replay_actions(ui, message, frame, choice, path)["make_move"]
        except (KeyError, TypeError, ValueError):
            return None

    def make_move(
        self,
        *,
        caller_id: str,
        match_id: str,
        expected_move_count: int | None,
        move: JsonValue = None,
    ) -> Match:
        """Records a move by one of the players whose turn it is.

        Any player in the turn set may move; the move is recorded for that
        player's seat. [move] is all that is sent and only the seat's own
        player may move — the server runs the game's code to compute the
        new state, and moves computer seats itself. [expected_move_count],
        if given, guards against two clients submitting the same move.
        """
        with self._lock:
            user = self._require_user(caller_id)
            # Reading the match applies any timeout first (see _enforce_clock).
            match = self._get_match(match_id)
            self._check_move_access(match, caller_id)
            if match.community_match:
                user = self._resolve_replaced(user)
                if expected_move_count is None:
                    raise InvalidRequestError("expected_move_count is required for community moves")
                if 0 <= expected_move_count < len(match.moves):
                    return match
                seat = match.community_seat_of(user.id)
                assert seat is not None
            else:
                seat = self._get_seat(match, caller_id)
            if match.status != "ongoing" or match.turn_of_player_indices is None:
                raise ConflictError("the match is not ongoing")
            if expected_move_count is not None and expected_move_count != len(match.moves):
                raise ConflictError(
                    f"expected {expected_move_count} moves but the match has "
                    f"{len(match.moves)}"
                )
            game = self._store.get_game_version(match.game_id, match.game_version)
            if game is None or not game.server_code:
                raise ConflictError("the match's game has no server code")
            saved = self._make_move(
                match, game, seat=seat, caller_id=caller_id, move=move
            )
            if match.community_match:
                web_funnel.match_started(self._store, user, saved)
            return saved

    def _make_move(
        self,
        match: Match,
        game: Game,
        *,
        seat: Seat,
        caller_id: str,
        move: JsonValue,
    ) -> Match:
        """Apply a move for the caller's seat and save it under the match lock."""
        match = self._rekey_seed(match)
        if match.matchmaking_paused:
            raise ConflictError("it is not your turn")
        if seat.player_index not in (match.turn_of_player_indices or frozenset()):
            raise ForbiddenError("it is not your turn")
        received_at = self._clock() if match.player_turn_starts else None
        deadline = match.turn_deadline if received_at is not None else None
        if deadline is not None and received_at is not None and received_at >= deadline:
            message = ("your time to move ran out"
                       if match.player_turn_deadline(seat.player_index) == deadline else "the match is over")
            raise ConflictError(message)
        try:
            result = self._call_logic(
                game, match, "applyMove", match.state, match.player_id_of(seat), move
            )
        except InvalidMoveError as error:
            raise self._game_message_error(game, error.message) from error
        saved = self._apply_logic_result(
            match,
            result=result,
            mover_seat=seat,
            move_received_at=received_at,
            move=move,
            # Shared rounds record the seat without collecting an account roster.
            made_by_user_id="" if match.community_match else caller_id,
        )
        if match.community_match:
            return saved
        self._notify_after_move(before=match, saved=saved, mover_user_id=caller_id)
        self._schedule_computer_moves(saved)
        return self._store.get_match(match.id) or saved

    def remove_match_category(self, *, caller_id: str, category: user_entity_index.MatchRow):
        candidate_ids = getattr(self._store, "match_row_candidate_ids", None)
        if candidate_ids is not None:
            ids = candidate_ids(caller_id, category)
        else:
            with self._lock:
                ids = [match.id for match in self._store.list_matches_involving(caller_id)
                       if user_entity_index.match_row(match, caller_id) == category]
        removed = []
        failures = 0
        # Each match commits independently. Recheck the category under the
        # same lock as the mutation because turns and membership can change.
        for match_id in ids:
            try:
                if self._remove_match_in_category(caller_id, match_id, category):
                    removed.append(match_id)
            except (ForbiddenError, ConflictError, InvalidRequestError, GameExecutionError):
                failures += 1
            except NotFoundError:
                continue
        return removed, failures

    def _remove_match_in_category(self, caller_id: str, match_id: str,
                                  category: user_entity_index.MatchRow) -> bool:
        with self._lock:
            match = self._get_match(match_id)
            if (caller_id in match.hidden_for_user_ids or match.community_match or match.tournament_id
                    or user_entity_index.match_row(match, caller_id) != category):
                return False
            if category in ("computer", "pass_and_play"):
                if match.owner_user_id != caller_id:
                    return False
                self.delete_match(caller_id=caller_id, match_id=match_id)
            elif category == "finished":
                if match.seat_of(caller_id) is None:
                    return False
                self.delete_match(caller_id=caller_id, match_id=match_id)
            elif category == "waiting":
                if caller_id not in match.active_human_user_ids:
                    return False
                if match.matchmaking_elo_floor is None and match.owner_user_id == caller_id:
                    self.delete_match(caller_id=caller_id, match_id=match_id)
                else:
                    self.leave_match(caller_id=caller_id, match_id=match_id)
            else:
                if caller_id not in match.active_human_user_ids:
                    return False
                if match.token_pot:
                    raise ConflictError(
                        "an ongoing paid match cannot be deleted; preview and confirm leaving instead"
                    )
                self.leave_match(caller_id=caller_id, match_id=match_id)
                # Reload the persisted move history before writing visibility.
                left = self._get_match(match_id)
                self._save(replace(left, hidden_for_user_ids=left.hidden_for_user_ids | {caller_id}))
                self._remove_match_notifications(match_id, (caller_id,))
            return True

    def remove_confirmed_match(self, *, caller_id: str, match_id: str,
                               updated_at: dt.datetime) -> bool:
        """Remove an unchanged selection, returning whether to hide it locally."""
        with self._lock:
            match = self._get_match(match_id)
            self._check_match_viewer(match, caller_id)
            if match.updated_at != updated_at:
                raise ConflictError("the match changed after selection")
            if match.effective_match_kind != "multiplayer" or match.status == "over":
                self.delete_match(caller_id=caller_id, match_id=match_id)
                return True
            if match.status != "waiting_for_players":
                raise ConflictError("ongoing multiplayer matches require the normal leave action")
            if match.matchmaking_elo_floor is None and match.owner_user_id == caller_id:
                self.delete_match(caller_id=caller_id, match_id=match_id)
                return True
            self.leave_match(caller_id=caller_id, match_id=match_id)
            return False

    def delete_match(self, *, caller_id: str, match_id: str) -> None:
        """A player may cancel a waiting or free match. Paid ongoing games
        use normal leaving/settlement, so deletion cannot bypass their payout
        rules. Once over, deleting only hides the match from the caller's list.
        Creating a match gives no delete rights on its own."""
        with self._lock:
            match = self._get_match(match_id)
            if not self.can_access_club_match(match, caller_id):
                raise NotFoundError("match not found")
            if match.tournament_id:
                raise ForbiddenError("this match is view only")
            if match.effective_match_kind != "multiplayer":
                self._check_match_viewer(match, caller_id)
                self._delete_match_and_invites(match_id)
                return
            if match.status != "over" and caller_id in match.active_human_user_ids:
                if match.club_id:
                    raise ConflictError("ongoing multiplayer matches require the normal leave action")
                if match.matchmaking_elo_floor is not None and match.status == "waiting_for_players":
                    self._leave_random_lobby(match, caller_id)
                    return
                if match.status == "ongoing" and match.token_pot > 0:
                    raise ConflictError(
                        "an ongoing paid match cannot be deleted; preview and confirm leaving instead"
                    )
                # Only waiting matches may refund held stakes on player delete.
                self._delete_match_and_invites(match_id)
                return
            if match.status != "over":
                raise ForbiddenError(
                    "only a player in the match can delete it"
                )
            # A finished match stays in a departed player's history until
            # they hide it, even though their original seat is inactive.
            seat = match.seat_of(caller_id)
            if seat is None or seat.kind != "human":
                raise ForbiddenError("you are not a player in this match")
            self._save(
                replace(
                    match,
                    hidden_for_user_ids=match.hidden_for_user_ids | {caller_id},
                )
            )
            self._remove_match_notifications(match_id, (caller_id,))

    # Match codes are permanent across status changes.

    def _assign_match_invite(self, match: Match, *, at: dt.datetime | None = None) -> Match:
        """Reserve an unused code inside the match transaction.

        QueryStore includes the absent code document in its read set, so two
        processes choosing the same code cannot overwrite one another's match.
        """
        if match.invite_code is not None:
            return match
        at = at if at is not None else match.created_at
        claimed = getattr(self._store, "invite_code_is_claimed", None)
        if claimed is None:
            claimed = lambda code: self._store.get_invite(code) is not None
        code = self._unused_short_code(self._new_invite_token, claimed)
        invite = Invite(
            token=code, allocation_id=self._new_invite_allocation_id(),
            match_id=match.id,
            created_by_user_id=match.owner_user_id,
            created_at=at,
            expires_at=None,
        )
        self._store.put_invite(invite)
        conversion_funnel.archive_invite(self._store, invite)
        conversion_funnel.record_event(self._store, "invite_created", at=at,
            identity="invite:" + invite.allocation_id, match_id=match.id,
            owner_user_id=match.owner_user_id, invite_allocation_id=invite.allocation_id)
        return replace(match, invite_code=code)

    def _ensure_match_invite(self, match: Match) -> Match:
        if match.invite_code:
            invite = self._store.get_invite(match.invite_code)
            if invite and invite.match_id == match.id and not invite.revoked:
                if invite.expires_at is not None:
                    self._store.put_invite(replace(invite, expires_at=None))
                return match
        updated = self._assign_match_invite(replace(match, invite_code=None), at=self._clock())
        self._store.put_match(updated)
        return updated

    def create_invite(
        self,
        *,
        caller_id: str,
        match_id: str,
        expires_in_seconds: int | None = None,
        max_uses: int | None = None,
        recipient_user_id: str | None = None,
    ) -> Invite:
        """Compatibility endpoint: return the match's shared URL code.

        Codes belong to matches, so old per-invite expiration and use options
        no longer create independent allocations.
        """
        with self._lock:
            match = self._get_match(match_id)
            if not match.involves(caller_id):
                raise ForbiddenError("you are not a player in this match")
            if recipient_user_id is not None:
                raise InvalidRequestError("targeted invites are no longer supported; share the match URL")
            match = self._ensure_match_invite(match)
            return self._get_invite(match.invite_code)

    def share_match(self, *, caller_id: str | None, match_id: str, channel: str,
                    visitor_id: str | None = None) -> None:
        with self._lock:
            match = self._get_match(match_id)
            if channel not in {"copy_code", "share_link"}:
                raise InvalidRequestError("unsupported sharing channel")
            conversion_funnel.record_event(self._store, "invite_shared", at=self._clock(),
                match_id=match.id, owner_user_id=match.owner_user_id,
                user_id=caller_id, visitor_id=visitor_id, channel=channel,
                invite_allocation_id=self._allocation_for_token(match.invite_code))

    def shared_match(self, token: str) -> tuple[Invite, Match] | None:
        """Resolve a public spectator link without opening it or counting a view."""
        try:
            invite = self._get_invite(token)
        except NotFoundError:
            return None
        if invite.recipient_user_id is not None:
            return None
        match = self._store.get_match(invite.match_id)
        if match is None:
            return None
        try:
            self._check_test_match_viewer(match, None)
        except NotFoundError:
            return None
        return invite, match

    def match_link_preview(self, token: str) -> MatchLinkPreview | None:
        """Read public invite metadata without loading game code."""
        shared = self.shared_match(token)
        if shared is None:
            return None
        invite, match = shared
        read_game = getattr(self._store, "get_game_version_without_code", self._store.get_game_version)
        game = read_game(match.game_id, match.game_version)
        if game is None or not game.is_declarative:
            return None
        board_revision = self.shared_board_revision(match) if game.published else None
        try:
            self._check_invite_usable(invite, match)
        except ConflictError:
            return MatchLinkPreview(game_name=game.name, inviter_name=None, can_join=False,
                                    board_revision=board_revision)
        inviter = self._opponent_account(invite.created_by_user_id)
        return MatchLinkPreview(
            game_name=game.name, inviter_name=inviter.display_name if inviter else None, can_join=True,
            board_revision=board_revision,
        )

    @staticmethod
    def shared_board_revision(match: Match) -> str | None:
        if match.state is None or match.status not in ("ongoing", "over"):
            return None
        return (f"{match.game_version}-{len(match.moves)}-{match.cloud_revision}-"
                f"{match.status}-{match.updated_at.timestamp():.6f}")

    def spectator_board_message(self, match: Match) -> dict[str, Any] | None:
        view = self.view_state(match, None)
        return None if view is None else self._board_message(match, view, None)

    def _board_message(self, match: Match, view: JsonValue, actor: int | None) -> dict[str, Any]:
        from game_platform.move_history import last_move_player_index

        ctx = self._game_ctx(match)
        turns = None if match.turn_of_player_indices is None else sorted(match.turn_of_player_indices)
        return {
            "type": "state_changed", "view": view, "state": view, "status": match.status,
            "my_player_index": actor, "acting_for_player_index": actor,
            "turn_of_player_indices": turns, "turn_of_player_index": turns[0] if turns else None,
            "end_reason": match.end_reason, "move_count": ctx["move_count"],
            "last_move_player_index": last_move_player_index(match.moves),
            "token_pot": ctx["pot"], "replay": None, "local_play_mode": None,
            "presentation_history": [],
            "players": [
                {"player_id": player["id"], "player_index": seat.player_index,
                 "kind": player["kind"], "name": player["display_name"], "active": player["active"]}
                for seat, player in zip(match.seats, ctx["players"], strict=True)
            ],
        }

    def view_invite(self, token: str, *, caller_id: str | None = None,
                    visitor_id: str | None = None, track_open: bool = True) -> InviteView:
        """Opens a shared match and reports whether its invite can seat someone.
        Counted as a view in the creator's referral stats."""
        with self._lock:
            invite = self._get_invite(token)
            match = self._get_match(invite.match_id)
            if not caller_id or invite.recipient_user_id != caller_id:
                self._check_test_match_viewer(match, caller_id)
            invite = self._store.get_invite(token) or invite  # A clock timeout can update the expiry.
            if caller_id is not None:
                self._attribute_recruitment(self._resolve_replaced(self._require_user(caller_id)), match=match, visitor_id=visitor_id)
            if track_open:
                conversion_funnel.link_opened(self._store, match, at=self._clock(),
                    user_id=caller_id, visitor_id=visitor_id, invite=invite)
            invite = replace(invite, views=invite.views + 1)
            self._store.put_invite(invite)
            conversion_funnel.archive_invite(self._store, invite)
            game = self._store.get_game_version(match.game_id, match.game_version)
            try:
                self._check_invite_usable(invite, match, caller_id=caller_id)
                problem = None
            except PlatformError as error:
                problem = str(error)
            return InviteView(
                invite=invite,
                match=match,
                game_name=game.name if game is not None else "",
                inviter=self._opponent_account(invite.created_by_user_id) if match.tournament_id else
                self._resolve_replaced(self._require_user(invite.created_by_user_id)),
                problem=problem,
            )

    def check_invite_exists(self, token: str) -> None:
        """Raises NotFoundError unless [token] names an invite. Doesn't count a view."""
        with self._lock:
            self._get_invite(token)

    def accept_invite(self, *, caller_id: str, token: str, visitor_id: str | None = None) -> Match:
        """Join when a seat is available; otherwise open the match as a viewer."""
        with self._lock:
            invite = self._get_invite(token)
            match = self._get_match(invite.match_id)
            if invite.recipient_user_id != caller_id:
                self._check_test_match_viewer(match, caller_id)
            self._attribute_recruitment(self._resolve_replaced(self._require_user(caller_id)), match=match, visitor_id=visitor_id)
            if match.seat_of(caller_id) is not None:
                return match
            if (match.effective_match_kind != "multiplayer" or match.matchmaking_elo_floor is not None
                    or match.awaiting_rematch_confirmation or self.has_match_opponent_invite(match, caller_id)
                    or match.invite_code == token and match.status != "waiting_for_players"):
                return match
            # A valid but full lobby remains viewable, including rematches
            # whose remaining seats are reserved for their original players.
            held = 0 if caller_id in match.reserved_for_user_ids else match.held_seats()
            if match.status == "waiting_for_players" and len(match.seats) + held >= self._match_capacity(match):
                return match
            self._check_invite_usable(invite, match, caller_id=caller_id)
            joined = self._join(match, caller_id=caller_id, visitor_id=visitor_id)
            user = self._store.get_user(caller_id)
            acceptance = InviteAcceptance(
                user_id=caller_id,
                accepted_at=self._clock(),
                signed_up=(user is not None and user.invited_via_match_id == match.id
                           and user.invited_via_invite_token == token),
            )
            current = self._store.get_invite(token) or invite
            accepted = replace(current, acceptances=(*current.acceptances, acceptance))
            self._store.put_invite(accepted)
            conversion_funnel.archive_invite(self._store, accepted)
            return joined

    def revoke_invite(self, *, caller_id: str, token: str) -> Invite:
        with self._lock:
            invite = self._get_invite(token)
            match = self._store.get_match(invite.match_id)
            if caller_id != invite.created_by_user_id and (
                match is None or caller_id != match.owner_user_id
            ):
                raise ForbiddenError(
                    "only the invite's creator or the match's owner can revoke it"
                )
            if match and match.invite_code == token:
                raise ConflictError("permanent match links cannot be revoked")
            revoked = replace(invite, revoked=True)
            self._store.put_invite(revoked)
            conversion_funnel.archive_invite(self._store, revoked, at=self._clock(), event="revoked")
            conversion_funnel.record_event(self._store, "invite_revoked", at=self._clock(),
                identity="revoked:" + conversion_funnel.allocation_id(invite),
                match_id=invite.match_id, owner_user_id=match.owner_user_id if match else invite.created_by_user_id,
                user_id=caller_id, invite_allocation_id=conversion_funnel.allocation_id(invite))
            return revoked

    def list_invites(
        self, *, caller_id: str, match_id: str | None = None
    ) -> list[Invite]:
        """The invites the caller created, oldest first, optionally for one match."""
        with self._lock:
            return self._store.list_invites(
                created_by_user_id=caller_id, match_id=match_id
            )

    def referrals(self, *, caller_id: str) -> tuple[list[Invite], list[User]]:
        """The caller's match invites and the accounts they recruited."""
        with self._lock:
            invites = self._store.list_invites(created_by_user_id=caller_id)
            referred = [
                user
                for user in self._store.list_users()
                if user.replaced_by_user_id is None
                and self._inviter_of(user) == caller_id
            ]
            return invites, referred

    def _get_invite(self, token: str) -> Invite:
        invite = self._store.get_invite(token)
        if (invite is None or invite.revoked
                or (invite.expires_at is not None and self._clock() >= invite.expires_at)):
            raise NotFoundError("invite not found")
        return invite

    def _check_invite_usable(self, invite: Invite, match: Match, *, caller_id: str | None = None) -> None:
        """Raises unless someone new could take a seat with [invite] now."""
        if match.club_id or match.tournament_id or match.ready_by is not None or (
                match.timing is not None and match.status == "ongoing"
        ):
            raise ConflictError("this match is view only")
        if match.effective_match_kind != "multiplayer" or match.matchmaking_elo_floor is not None:
            raise ConflictError("this match is view only")
        if invite.revoked:
            raise ConflictError("this invite link was revoked")
        if invite.expires_at is not None and self._clock() >= invite.expires_at:
            raise ConflictError("this invite link has expired")
        if invite.max_uses is not None and len(invite.acceptances) >= invite.max_uses:
            raise ConflictError("this invite link has been used up")
        if match.awaiting_rematch_confirmation:
            raise ConflictError("all original players must accept this rematch")
        if match.status == "over":
            raise ConflictError("the match is over")
        if match.invite_code == invite.token and match.status == "ongoing":
            raise ConflictError("the match has already started")
        held = 0 if caller_id in match.reserved_for_user_ids else match.held_seats()
        if match.status == "waiting_for_players" and len(match.seats) + held >= self._match_capacity(match):
            raise ConflictError("the match is full")

    def _delete_match_and_invites(self, match_id: str) -> None:
        """Deletes a match and its invites, first giving back any tokens it still
        holds, so no deletion path (a player's, an admin's, deleting the owner's
        account) can make a stake disappear. The caller holds the lock."""
        match = self._store.get_match(match_id)
        invites = tuple(self._store.list_invites(match_id=match_id))
        if match is not None:
            self._refund_held_pot(match)
            if match.effective_match_kind == "multiplayer":
                recipients = (
                    *match.human_user_ids, match.owner_user_id,
                    *match.invited_opponent_ids, *match.reserved_for_user_ids,
                    *(timeout.user_id for timeout in match.timeouts),
                    *(invite.recipient_user_id for invite in invites if invite.recipient_user_id),
                )
                self._remove_match_notifications(match_id, recipients)
        for invite in invites:
            self._store.delete_invite(invite.token)
        self._store.delete_match(match_id)

    @staticmethod
    def _held_pot(match: Match) -> int:
        """Tokens the match holds that nobody has been paid yet: the pot of
        a waiting (stakes are taken on joining) or ongoing match. A settled
        match holds nothing, even where [token_pot] still records its size."""
        if match.status == "over":
            return 0
        return match.token_pot

    def _refund_held_pot(self, match: Match) -> None:
        """Splits what [match] still holds equally among its humans (each gets
        their stake back), like a timeout does. The caller holds the lock and is
        about to delete the match."""
        held = self._held_pot(match)
        if held <= 0:
            return
        humans = [s for s in match.seats if s.kind == "human"]
        self._settle_pot(
            held, {}, recipients=[s for s in humans if s.active] or humans,
            match_id=match.id, reason="left_match",
        )

    # Saved games: each user's library of games to come back to

    def save_game(self, *, caller_id: str, game_id: str) -> list[Game]:
        """Adds a game to the caller's library (idempotent); returns the library."""
        with self._lock:
            game = self._get_live_game(game_id)
            if not game.published:
                raise NotFoundError("game not found")
            user = self._require_user(caller_id)
            if game_id not in user.saved_game_ids:
                user = replace(
                    user,
                    saved_game_ids=(*user.saved_game_ids, game_id),
                    updated_at=self._clock(),
                )
                self._store.put_user(user)
            return self._saved_games(user)

    def unsave_game(self, *, caller_id: str, game_id: str) -> list[Game]:
        """Removes a game from the caller's library (idempotent)."""
        with self._lock:
            user = self._require_user(caller_id)
            if game_id in user.saved_game_ids:
                user = replace(
                    user,
                    saved_game_ids=tuple(
                        saved for saved in user.saved_game_ids if saved != game_id
                    ),
                    updated_at=self._clock(),
                )
                self._store.put_user(user)
            return self._saved_games(user)

    def list_saved_games(self, *, caller_id: str) -> list[Game]:
        with self._lock:
            return self._saved_games(self._require_user(caller_id))

    def list_recent_games(self, *, caller_id: str, include_code: bool = True) -> list[Game]:
        """Returns the user's recently played, currently published games."""
        read_game = self._store.get_game
        if not include_code:
            read_game = getattr(self._store, 'get_game_without_code', read_game)

        def read() -> list[Game]:
            user = self._resolve_replaced(self._require_user(caller_id))
            games = (
                read_game(game_id)
                for game_id in user.recent_game_ids[: self.RECENT_GAME_LIMIT]
            )
            return [
                game
                for game in games
                if game is not None and game.is_declarative and game.published and not game.deleted
            ]
        return self._plain_read(read)

    def record_recent_game(self, *, caller_id: str, game_id: str) -> list[Game]:
        """Records a local practice game in the user's server-side history."""
        with self._lock:
            game = self._get_live_game(game_id)
            if not game.published:
                raise NotFoundError("game not found")
            self._require_user(caller_id)
            self._record_recent_game_for_user(caller_id, game.id)
            return self.list_recent_games(caller_id=caller_id)

    def page_recent_games(self, *, caller_id: str, limit: int, cursor: str | None) -> Page[Game]:
        page_size(limit)
        scope = ["recent-games", caller_id]
        start = int(decode_cursor(scope, cursor) or 0)
        if start < 0:
            raise ValueError("invalid recent games cursor")
        user = self._plain_read(lambda: self._resolve_replaced(self._require_user(caller_id)))
        if not user.recent_games_backfilled:
            user = self._backfill_recent_games(caller_id)
        ids = user.recent_game_ids
        if start >= len(ids):
            return Page([])
        catalog = self.game_catalog()
        games = []
        for index in range(start, len(ids)):
            if (game := catalog.games.get(ids[index])) is None:
                continue
            if len(games) == limit:
                return Page(games, encode_cursor(scope, str(index)))
            games.append(game)
        return Page(games)

    def puzzle_history(self, caller_id: str) -> dict[str, int]:
        user = self._backfill_recent_games(caller_id)
        return user.started_game_counts or {}

    def _backfill_recent_games(self, caller_id: str) -> User:
        store = self._store

        def load_user():
            return self._resolve_replaced(self._require_user(caller_id))

        def game_activity(user_id):
            iterate = getattr(store, "iter_played_game_activity", None)
            if iterate is not None:
                yield from iterate(user_id)
                return
            for match in store.list_matches_involving(user_id):
                if match.status == "ongoing" or (
                    match.status == "over" and (
                        match.moves or match.initial_state is not None
                        or match.initial_turn_player_indices is not None
                        or match.end_reason == "finished"
                    )
                ):
                    yield match.id, match.game_id, match.updated_at

        while True:
            user = self._plain_read(load_user)
            if user.recent_games_backfilled and user.started_game_counts is not None:
                return user
            accounts = (user.id, *user.replaced_user_ids)
            revision_for = getattr(store, "user_revision", None)
            revision = revision_for(user.id) if revision_for else None

            def read_history():
                counts: collections.Counter[str] = collections.Counter()
                latest: dict[str, dt.datetime] = {}
                seen = set()
                for user_id in accounts:
                    for match_id, game_id, played_at in game_activity(user_id):
                        # A tournament player can move from the current to the
                        # historical participant index between the two scans.
                        if match_id in seen:
                            continue
                        seen.add(match_id)
                        counts[game_id] += 1
                        if game_id not in latest or latest[game_id] < played_at:
                            latest[game_id] = played_at
                return dict(counts), sorted(latest, key=lambda game_id: (latest[game_id], game_id), reverse=True)

            def merge_history() -> User | None:
                current = load_user()
                if current.recent_games_backfilled and current.started_game_counts is not None:
                    return current
                if accounts != (current.id, *current.replaced_user_ids):
                    return None
                if revision_for and revision_for(current.id) != revision:
                    return None
                updated = replace(current, recent_games_backfilled=True, started_game_counts=counts,
                                  recent_game_ids=_dedupe((*current.recent_game_ids, *historical_ids)))
                store.put_user(updated)
                return updated

            if getattr(store, "scalable", False):
                from game_platform.query_store import retry_transaction

                counts, historical_ids = read_history()
                result = retry_transaction(store, merge_history)
            else:
                with self._lock:
                    counts, historical_ids = read_history()
                    result = merge_history()
            if result is not None:
                return result

    def _backfill_previous_opponents(self, caller_id: str) -> None:
        store = self._store

        def load_user():
            return self._resolve_replaced(self._require_user(caller_id))

        def previous_opponents(user_ids: tuple[str, ...]) -> tuple[set[str], set[str]]:
            friends, opponents = set(), set()
            for user_id in user_ids:
                if getattr(store, "scalable", False):
                    for row in store.iter_started_match_headers(user_id):
                        seats = row["seats"]
                        tournament = row.get("tournament_id")
                        if not (tournament and row.get("tournament_bots")) and (
                            row.get("match_kind") not in (None, "multiplayer")
                            or any(seat["kind"] == "computer" for seat in seats)
                        ):
                            continue
                        players = {seat["user_id"] for seat in seats if seat["kind"] == "human" and seat.get("user_id")}
                        if user_id in players:
                            group = friends if row.get("matchmaking_elo_floor") is None and not tournament and not row.get("club_id") else opponents
                            group.update(players)
                else:
                    for match in store.list_matches_involving(user_id):
                        if (match.effective_match_kind == "multiplayer"
                                and user_id in match.human_user_ids
                                and (match.status == "ongoing" or match.status == "over" and (
                                    match.moves or match.initial_state is not None
                                    or match.initial_turn_player_indices is not None
                                    or match.end_reason == "finished"
                                ))):
                            group = friends if match.matchmaking_elo_floor is None and not match.club_id else opponents
                            group.update(match.human_user_ids)
            return friends.difference(user_ids), opponents.difference(user_ids)

        while True:
            user = self._plain_read(load_user)
            if user.opponent_groups_backfilled:
                return
            accounts = (user.id, *user.replaced_user_ids)
            friend_ids, historical_ids = self._plain_read(lambda: previous_opponents(accounts))
            with self._lock:
                current = load_user()
                if current.opponent_groups_backfilled:
                    return
                if accounts != (current.id, *current.replaced_user_ids):
                    continue
                store.put_user(replace(
                    current, opponent_groups_backfilled=True,
                    friend_ids=current.friend_ids | friend_ids,
                    restricted_chat_ids=current.restricted_chat_ids | (current.previous_opponent_ids & friend_ids),
                    previous_opponent_ids=(current.previous_opponent_ids | historical_ids) - current.friend_ids - friend_ids,
                ))
                return

    def _saved_games(self, user: User) -> list[Game]:
        """The user's saved games that can still be played, most recently saved
        first. Deleted or unpublished games are skipped but stay saved, so they
        reappear if republished."""
        games = (self._store.get_game(game_id) for game_id in reversed(user.saved_game_ids))
        return [
            game
            for game in games
            if game is not None
            and game.is_declarative
            and not game.deleted
            and game.published
        ]

    # The token store

    def cosmetic_collection_rewards(self, *, caller_id: str) -> dict:
        from game_platform.cosmetics import SHOP_COLLECTIONS
        user = self._resolve_replaced(self._require_user(caller_id))
        owned = set(user.owned_cosmetic_ids)
        return {"verification_required": not bool(user.linked_accounts),
                "token_balance": user.token_balance,
                "collections": [dict(id=collection["id"],
                    owned_count=sum(item in owned for item in collection["items"]),
                    total=len(collection["items"]), reward_tokens=collection["reward_tokens"],
                    complete=all(item in owned for item in collection["items"]),
                    claimed=collection["id"] in user.claimed_cosmetic_collection_ids)
                    for collection in SHOP_COLLECTIONS]}

    def claim_cosmetic_collection(self, *, caller_id: str, collection_id: str) -> dict:
        from game_platform.cosmetics import SHOP_COLLECTIONS
        collection = next((item for item in SHOP_COLLECTIONS if item["id"] == collection_id), None)
        if collection is None:
            raise NotFoundError("collection not found")
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            if collection_id not in user.claimed_cosmetic_collection_ids:
                if not set(collection["items"]).issubset(user.owned_cosmetic_ids):
                    raise ConflictError("own every item in this collection before claiming its reward")
                self._reward_or_defer(user, collection["reward_tokens"], reason="challenge_reward",
                    source=f"cosmetic_collection:{collection_id}", match_id=None, staked=False)
                current = self._store.get_user(user.id) or user
                self._store.put_user(replace(current,
                    claimed_cosmetic_collection_ids=(*current.claimed_cosmetic_collection_ids, collection_id),
                    updated_at=self._clock()))
        return self.cosmetic_collection_rewards(caller_id=caller_id)

    def apply_cosmetic_look(self, *, caller_id: str, cosmetic_ids: list[str], buy_missing: bool = False, replace_equipped: bool = False) -> User:
        """All prices and ownership come from the server. Validate the entire
        selection before any debit; retries charge only items still unowned.
        The existing operation lock supplies the query store transaction.
        """
        if not 1 <= len(cosmetic_ids) <= 5 or len(set(cosmetic_ids)) != len(cosmetic_ids):
            raise InvalidRequestError("select one to five different cosmetics")
        items = [self._get_cosmetic(cid) for cid in cosmetic_ids]
        kinds = {item.kind for item in items}
        if len(kinds) != len(items):
            raise InvalidRequestError("select at most one cosmetic of each kind")
        with self._lock:
            user = self._require_user(caller_id)
            missing = [item for item in items if item.id not in user.owned_cosmetic_ids]
            if missing and not buy_missing:
                raise ConflictError("you don't own every cosmetic in this look")
            if any(not item.available for item in missing):
                raise ConflictError("this cosmetic is no longer for sale")
            cost = sum(item.price for item in missing)
            if user.token_balance < cost:
                raise ConflictError("you don't have enough tokens for this look")
            if cost:
                self._record_token_movement(user, -cost, reason="cosmetic_purchase")
            if missing:
                user = achievements.award(user, core_rewards.day_ny(self._clock()), "wardrobe")
            user = replace(
                user,
                token_balance=user.token_balance - cost,
                owned_cosmetic_ids=(*user.owned_cosmetic_ids, *(item.id for item in missing)),
                equipped_cosmetic_ids=(
                    *(cid for cid in user.equipped_cosmetic_ids if not replace_equipped and _cosmetic_kind(cid) not in kinds),
                    *(item.id for item in items),
                ),
                updated_at=self._clock(),
            )
            self._store.put_user(user)
            return user

    def purchase_cosmetic(self, *, caller_id: str, cosmetic_id: str) -> User:
        """Spends tokens on a cosmetic."""
        cosmetic = self._get_cosmetic(cosmetic_id)
        with self._lock:
            user = self._require_user(caller_id)
            if cosmetic.id in user.owned_cosmetic_ids:
                raise ConflictError("you already own this cosmetic")
            if not cosmetic.available:
                raise ConflictError("this cosmetic is no longer for sale")
            if user.token_balance < cosmetic.price:
                raise ConflictError("you don't have enough tokens")
            self._record_token_movement(user, -cosmetic.price, reason="cosmetic_purchase")
            user = achievements.award(user, core_rewards.day_ny(self._clock()), "wardrobe")
            user = replace(
                user,
                token_balance=user.token_balance - cosmetic.price,
                owned_cosmetic_ids=(*user.owned_cosmetic_ids, cosmetic.id),
                updated_at=self._clock(),
            )
            self._store.put_user(user)
            return user

    def equip_cosmetic(self, *, caller_id: str, cosmetic_id: str) -> User:
        """Wears an owned cosmetic in place of any other cosmetic of its kind."""
        cosmetic = self._get_cosmetic(cosmetic_id)
        with self._lock:
            user = self._require_user(caller_id)
            if cosmetic.id not in user.owned_cosmetic_ids:
                raise ConflictError("you don't own this cosmetic")
            user = replace(
                user,
                equipped_cosmetic_ids=(
                    *(
                        worn
                        for worn in user.equipped_cosmetic_ids
                        if _cosmetic_kind(worn) != cosmetic.kind
                    ),
                    cosmetic.id,
                ),
                updated_at=self._clock(),
            )
            self._store.put_user(user)
            return user

    def unequip_cosmetic(self, *, caller_id: str, cosmetic_id: str) -> User:
        """Takes off a cosmetic (idempotent)."""
        with self._lock:
            user = self._require_user(caller_id)
            if cosmetic_id in user.equipped_cosmetic_ids:
                user = replace(
                    user,
                    equipped_cosmetic_ids=tuple(
                        worn for worn in user.equipped_cosmetic_ids if worn != cosmetic_id
                    ),
                    updated_at=self._clock(),
                )
                self._store.put_user(user)
            return user

    def _get_cosmetic(self, cosmetic_id: str) -> Cosmetic:
        cosmetic = find_cosmetic(cosmetic_id)
        if cosmetic is None:
            raise NotFoundError("cosmetic not found")
        return cosmetic

    # Web push notifications

    def subscribe_push(
        self,
        *,
        caller_id: str,
        endpoint: str,
        p256dh: str,
        auth: str,
        expiration_time: dt.datetime | None,
        delivery: Literal["webpush", "expo"] = "webpush",
        platform: Literal["android", "ios"] | None = None,
    ) -> tuple[WebPushSubscription, bool]:
        """Registers or refreshes the caller's browser push subscription.

        The endpoint identifies the browser: re-subscribing with a known endpoint
        updates keys and owner in place (a browser profile is shared by every account
        logged into it) and keeps the subscription's id. Returns (subscription,
        created).
        """
        with self._lock:
            now = self._clock()
            existing = self._store.get_push_subscription_by_endpoint(endpoint)
            if existing is not None:
                subscription = replace(
                    existing,
                    user_id=caller_id,
                    p256dh=p256dh,
                    auth=auth,
                    expiration_time=expiration_time,
                    delivery=delivery,
                    platform=platform,
                    updated_at=now,
                )
            else:
                subscription = WebPushSubscription(
                    id=self._new_id(),
                    user_id=caller_id,
                    endpoint=endpoint,
                    p256dh=p256dh,
                    auth=auth,
                    expiration_time=expiration_time,
                    delivery=delivery,
                    platform=platform,
                    created_at=now,
                    updated_at=now,
                )
            self._store.put_push_subscription(subscription)
            # Apply the same bound to account reassignment as to new endpoints.
            # Retain the device currently being registered, even if its endpoint
            # was first created under a different account a long time ago.
            mine = self._store.list_push_subscriptions(user_id=caller_id)
            excess = len(mine) - self._max_push_subscriptions_per_user
            if excess > 0:
                others = [item for item in mine if item.id != subscription.id]
                for old in sorted(others, key=lambda s: s.created_at)[:excess]:
                    self._store.delete_push_subscription(old.id)
            return subscription, existing is None

    def list_push_subscriptions(self, *, caller_id: str) -> list[WebPushSubscription]:
        with self._lock:
            return self._store.list_push_subscriptions(user_id=caller_id)

    def delete_push_subscription(self, *, caller_id: str, subscription_id: str) -> None:
        with self._lock:
            subscription = self._store.get_push_subscription(subscription_id)
            if subscription is None:
                raise NotFoundError("push subscription not found")
            if subscription.user_id != caller_id:
                raise ForbiddenError(
                    "you can only delete your own push subscriptions"
                )
            self._store.delete_push_subscription(subscription_id)

    def delete_push_subscription_by_endpoint(
        self, *, caller_id: str, endpoint: str
    ) -> None:
        """Unsubscribes a browser, which knows its endpoint but not the server's id.
        Idempotent: deleting an unknown endpoint is a no-op."""
        with self._lock:
            subscription = self._store.get_push_subscription_by_endpoint(endpoint)
            if subscription is None:
                return
            if subscription.user_id != caller_id:
                raise ForbiddenError(
                    "you can only delete your own push subscriptions"
                )
            self._store.delete_push_subscription_by_endpoint(endpoint)

    def send_test_push(self, *, caller_id: str) -> None:
        """Queues a test notification to all of the caller's subscriptions."""
        with self._lock:
            user = self._require_user(caller_id)
            if not user.notifications_enabled:
                raise ConflictError("notifications are turned off")
            subscriptions = self._store.list_push_subscriptions(user_id=caller_id)
            if not subscriptions:
                raise NotFoundError("push subscription not found")
            locale = i18n.normalize_locale(user.locale) or i18n.DEFAULT_LOCALE
            self._push_notifier.enqueue(
                [
                    PushMessage(
                        subscription=subscription,
                        title="BuildPlay",
                        body=i18n.translate("notify.test", locale),
                        url="/static/portal.html",
                        tag="test",
                    )
                    for subscription in subscriptions
                ]
            )

    def send_custom_push(self, *, user_id: str, title: str, body: str, url: str) -> str:
        """Save an inbox entry and queue a push to one account with delivery enabled."""
        with self._lock:
            user = self._require_user(user_id)
            if user.replaced_by_user_id is not None:
                raise NotFoundError("user not found")
            if not user.notifications_enabled:
                raise ConflictError("notifications are turned off")
            subscriptions = self._store.list_push_subscriptions(user_id=user_id)
            if self._prize_tournament_url(url, custom=True):
                subscriptions = [item for item in subscriptions if item.delivery == "webpush"]
            if not subscriptions:
                raise NotFoundError("push subscription not found")
            entry = UserNotification(
                id=self._new_notification_id(), event="announcement",
                title=title, body=body, url=url, created_at=self._clock(),
            )
            self._store.put_user(replace(
                user, notifications=(entry, *user.notifications)[:USER_NOTIFICATION_LIMIT],
            ))
            self._push_notifier.enqueue([
                PushMessage(subscription=subscription, title=title, body=body, url=url,
                            tag=f"announcement-{entry.id}", notification_id=entry.id)
                for subscription in subscriptions
            ])
            return entry.id

    @staticmethod
    def _match_over_notification_key(match: Match, user_id: str) -> str:
        outcome = match.outcome or {}
        kind = outcome.get("kind")
        seat = match.seat_of(user_id)
        if seat is not None:
            if kind == "win":
                winners = outcome.get("winner_indices")
                if isinstance(winners, list) and winners:
                    return "ui.match.you_won" if seat.player_index in winners else "ui.match.you_lost"
            elif kind == "loss":
                return "ui.match.you_lost"
        if kind == "draw":
            return "ui.match.draw"
        if kind == "finished":
            return "end_reason.finished"
        return "notify.match_over"

    def _prize_tournament_url(self, url: str, *, custom: bool = False) -> bool:
        if not url.startswith("/tournament/"):
            return False
        # Match the Portal router's first tier parameter, including blank values.
        target = urlsplit(url)
        query = parse_qs(target.query, keep_blank_values=True)
        regular = query.get("tier", [""])[0] == "regular"
        edition = query.get("edition", [""])[0]
        if custom and re.fullmatch(r"[a-f0-9]{32}", edition) and getattr(self._store, "scalable", False):
            # Portal resolves promotion links to the promoted prize edition first.
            group = query.get("facebook_group", [""])[0].strip(_PORTAL_TRIM_CHARS)
            if (not regular and query.get("utm_source", [""])[0] == "facebook"
                    and query.get("utm_campaign", [""])[0] == "tournament_promotion"
                    and 0 < len(group) <= 120 and not any(unicodedata.category(c) in {"Cc", "Cf"} for c in group)):
                return True
            # Custom links can omit or contradict the tier. Like tournament_status,
            # use the requested edition. Server-generated notices already encode it.
            from game_platform import tournament

            code = target.path.removeprefix("/tournament/").rstrip("/")
            row = tournament.find(self._store, code, edition)
            return not row or row.get("tier") != "regular"
        return not regular

    def _notify_match_event(
        self,
        key: str,
        *,
        match: Match,
        recipient_ids: Iterable[str],
        actor_id: str = "",
        actor_name: str = "",
        tag_suffix: str,
        url: str | None = None,
    ) -> None:
        """Queues a localized notification to every push subscription of every
        recipient. [key] is an i18n catalog key whose {game}/{name} placeholders are
        filled with the match's game name and [actor_name]. The caller holds the
        lock; delivery itself is the notifier's background work, off the request path.
        """
        if match.effective_match_kind != "multiplayer":
            return
        game = self._store.get_game_version(match.game_id, match.game_version)
        game_name = game.name if game is not None else ""
        target_url = url or f"/match/{match.invite_code or self._ensure_match_invite(match).invite_code}"
        messages = []
        for user_id in dict.fromkeys(recipient_ids):
            user = self._store.get_user(user_id)
            if user is None or actor_id in user.blocked_user_ids or (match.club_id and user.account_type != "club"):
                continue
            locale = i18n.normalize_locale(user.locale) or i18n.DEFAULT_LOCALE
            name = actor_name
            if key == "notify.turn" and not name:
                mover = match.moves[-1] if match.moves else None
                seat = next((seat for seat in match.seats if mover is not None
                             and seat.player_index == mover.player_index), None)
                if seat is not None and seat.kind == "computer":
                    number = seat.player_index + 1 if match.tournament_bots else match.player_id_of(seat).rsplit("-", 1)[-1]
                    name = i18n.translate("ui.match.computer_name", locale, number=number)
                else:
                    name = i18n.translate("notify.opponent", locale)
            body_key = self._match_over_notification_key(match, user_id) if key == "notify.match_over" else key
            entry = UserNotification(
                id=self._new_notification_id(), event=key.removeprefix("notify."),
                title=game_name,
                body=i18n.translate(body_key, locale, game=game_name, name=name),
                url=target_url, created_at=self._clock(),
                match_id=match.id, club_match=bool(match.club_id),
            )
            self._store.put_user(replace(
                user, notifications=(entry, *user.notifications)[:USER_NOTIFICATION_LIMIT],
            ))
            if not user.notifications_enabled:
                continue
            for subscription in self._store.list_push_subscriptions(user_id=user_id):
                if subscription.delivery == "expo" and self._prize_tournament_url(target_url):
                    continue
                messages.append(PushMessage(
                    subscription=subscription,
                    title=entry.title,
                    body=entry.body,
                    url=target_url,
                    tag=f"match-{match.id}-{tag_suffix}",
                    notification_id=entry.id,
                ))
        if messages:
            self._push_notifier.enqueue(messages)

    def _notification_match_id(self, item: UserNotification) -> str | None:
        if item.event == "announcement":
            # Announcements keep their own inbox entries even with match links.
            return None
        if item.match_id is not None:
            return item.match_id
        # Existing inboxes have no grouping field. Preserve their original
        # notification IDs while resolving the server's historical link forms.
        target = urlsplit(item.url)
        values = parse_qs(target.fragment) | parse_qs(target.query)
        for key in ("match", "rematch"):
            if values.get(key):
                return values[key][0]
        invite_path = re.fullmatch(r"/(?:i|invite|match)/([^/]+)", target.path)
        if invite_path:
            invite = self._store.get_invite(invite_path.group(1))
            return invite.match_id if invite is not None else None
        return None

    def _notification_entries(self, user: User, *, include_read: bool = True) -> tuple[UserNotification, ...]:
        entries = []
        for item in user.notifications:
            if include_read or item.read_at is None:
                match_id = self._notification_match_id(item)
                if item.match_id != match_id:
                    item = replace(item, match_id=match_id)
            entries.append(item)
        return tuple(entries)

    def _remove_match_notifications(self, match_id: str, recipient_ids: Iterable[str]) -> None:
        for user_id in dict.fromkeys(recipient_ids):
            user = self._store.get_user(user_id)
            if user is None:
                continue
            remaining = tuple(
                item for item in user.notifications if self._notification_match_id(item) != match_id
            )
            if remaining != user.notifications:
                self._store.put_user(replace(user, notifications=remaining))

    @staticmethod
    def _notification_group(item: UserNotification) -> tuple[str, str]:
        if item.event == "announcement":
            return "notification", item.id
        if item.match_id:
            return "match", item.match_id
        fields = parse_qs(urlsplit(item.url).fragment)
        if item.event == "feedback":
            report = fields.get("feedback", [""])[0]
            if re.fullmatch(r"[0-9a-f]{32}", report):
                return "feedback", report
        if item.event not in ("audio", "video"):
            room = fields.get("chat", [""])[0]
            if re.fullmatch(r"[0-9a-f]{64}", room):
                return "chat", room
        return "notification", item.id

    def _hidden_club_notification_ids(self, user: User, entries: Sequence[UserNotification]) -> set[str]:
        """Check resolved links even after a pre-split seat has transferred."""
        if user.account_type != "regular":
            return set()
        legacy = {item.match_id for item in entries if item.match_id and item.club_match is None}
        hidden: set[str] = set()
        if legacy:
            lookup = getattr(self._store, "club_match_ids", None)
            if lookup:
                hidden = lookup(legacy)
            else:
                hidden = {mid for mid in legacy if (match := self._store.get_match(mid)) and match.club_id}
        return {item.id for item in entries if item.club_match or item.match_id in hidden}

    def list_notifications(self, *, caller: User, limit: int = 20,
                           cursor: str | None = None, native: bool = False) -> dict[str, Any]:
        """Unread updates, newest per match, from the fresh authenticated account."""
        entries = caller.notifications
        if any(item.read_at is None and (
            item.match_id is not None if item.event == "announcement" else item.match_id is None
        ) for item in entries):
            # Resolve historical links and clear inferred announcement matches
            # while reading the inbox in the same transaction.
            with self._lock:
                user = self._require_user(caller.id)
                entries = self._notification_entries(user, include_read=False)
        start = 0
        if cursor is not None:
            index = next((i for i, item in enumerate(entries) if item.id == cursor), None)
            if index is None:
                raise InvalidRequestError("invalid notification cursor")
            start = index + 1
        seen: set[tuple[str, str]] = set()
        unread = []
        for index, item in enumerate(entries):
            if item.read_at is not None:
                continue
            if native and self._prize_tournament_url(item.url, custom=item.event == "announcement"):
                continue
            group = self._notification_group(item)
            if group in seen:
                continue
            seen.add(group)
            unread.append((index, item))
        hidden = self._hidden_club_notification_ids(caller, [item for _, item in unread])
        unread = [(index, item) for index, item in unread if item.id not in hidden]
        available = [item for index, item in unread if index >= start]
        page = available[:limit]
        return {
            "items": page,
            "next_cursor": page[-1].id if page and len(available) > len(page) else None,
            "unread_count": len(unread),
        }

    def cleared_feedback_reminders(self, caller: User) -> set[str]:
        """Only Clear all on the latest report update silences a pending reply."""
        latest = {}
        for entry in caller.notifications:
            if entry.event == "feedback":
                kind, key = self._notification_group(entry)
                if kind == "feedback":
                    latest.setdefault(key, entry.cleared)
        return {key for key, cleared in latest.items() if cleared}

    def clear_notifications(self, *, caller_id: str, through_id: str, native: bool = False) -> list[str]:
        """Dismiss the inbox snapshot and its page badges, preserving new arrivals."""
        with self._lock:
            user = self._require_user(caller_id)
            entries = user.notifications
            index = next((i for i, item in enumerate(entries) if item.id == through_id), None)
            if index is None:
                raise InvalidRequestError("notification snapshot expired")
            now = self._clock()
            snapshot = self._notification_entries(user)[index:]
            hidden = self._hidden_club_notification_ids(user, snapshot)
            if through_id in hidden:
                raise InvalidRequestError("notification snapshot expired")
            older = [item for item in snapshot if item.id not in hidden and (
                not native or not self._prize_tournament_url(item.url, custom=item.event == "announcement"))]
            dismissed = {item.id: item for item in older}
            updated = tuple(item if item.read_at or item.id not in dismissed else replace(
                dismissed[item.id], read_at=now, cleared=True,
            ) for item in entries)
            if updated != entries:
                if getattr(self._store, "scalable", False):
                    from game_platform.messenger import clear_notification_badges
                    clear_notification_badges(self._store, caller_id, older)
                self._store.put_user(replace(user, notifications=updated))
            return [item.id for item in older]

    def read_notification(self, *, caller_id: str, notification_id: str,
                          acknowledge_message: bool = True) -> tuple[UserNotification, tuple[str, ...]]:
        with self._lock:
            user = self._require_user(caller_id)
            entries = self._notification_entries(user)
            index = next((i for i, item in enumerate(entries) if item.id == notification_id), None)
            if index is None:
                raise NotFoundError("notification not found")
            item = entries[index]
            if self._hidden_club_notification_ids(user, [item]):
                raise NotFoundError("notification not found")
            if acknowledge_message and getattr(self._store, "scalable", False):
                from game_platform.messenger import acknowledge, clear_notification_badges
                fields = parse_qs(urlsplit(item.url).fragment)
                if all(key in fields for key in ("chat", "sender", "message")):
                    acknowledge(self._store, caller_id, fields["chat"][0], fields["sender"][0], fields["message"][0], "read")
                    if item.event in ("audio", "video"):
                        clear_notification_badges(self._store, caller_id, [item])
            group = self._notification_group(item)
            dismissed_ids = tuple(entry.id for entry in entries[index:]
                                  if self._notification_group(entry) == group)
            now = self._clock()
            updated = tuple(
                replace(entry, read_at=now) if entry.id in dismissed_ids and entry.read_at is None
                else entry for entry in entries
            )
            if updated != user.notifications:
                self._store.put_user(replace(user, notifications=updated))
            return updated[index], dismissed_ids

    # Debugging

    def storage_error(self) -> str | None:
        """Why the data isn't being saved, or None when it is (or the store has no
        file). Taking the lock also proves requests aren't stuck behind it."""
        if getattr(self._store, "scalable", False):
            return self._store.health()
        with self._lock:
            return getattr(self._store, "last_write_error", None)

    def all_data(self) -> AllData:
        """A consistent snapshot of everything in the store, for debugging tools."""
        with self._lock:
            return AllData(
                users=self._store.list_users(),
                game_versions=self._store.list_all_game_versions(),
                matches=self._store.list_all_matches(),
                game_version_errors=[
                    error
                    for game in self._store.list_all_game_versions()
                    for error in self._store.list_game_version_errors(
                        game_id=game.id, version=game.version
                    )
                ],
                game_test_seeds=self._store.list_game_test_seeds(),
            )

    def stats(self) -> dict[str, JsonValue]:
        """Aggregate numbers about users, games and matches, for the backoffice."""
        with self._lock:
            now = self._clock()
            users = self._store.list_users()
            versions = self._store.list_all_game_versions()
            matches = self._store.list_all_matches()

        def last_days(timestamps: Sequence[dt.datetime], days: int = 14) -> list[JsonValue]:
            today = now.date()
            counts = {today - dt.timedelta(days=d): 0 for d in range(days - 1, -1, -1)}
            for timestamp in timestamps:
                if timestamp.date() in counts:
                    counts[timestamp.date()] += 1
            return [{"date": day.isoformat(), "count": n} for day, n in counts.items()]

        latest = {game.id: game for game in versions}  # later versions overwrite
        live = [game for game in latest.values() if not game.deleted]
        players = {uid for match in matches for uid in match.human_user_ids}
        owners = {match.owner_user_id for match in matches}
        by_status = {"waiting_for_players": 0, "ongoing": 0, "over": 0}
        matches_per_game: dict[str, int] = {}
        for match in matches:
            by_status[match.status] += 1
            matches_per_game[match.game_id] = matches_per_game.get(match.game_id, 0) + 1
        total_moves = sum(len(match.moves) for match in matches)
        finished = [m for m in matches if m.status == "over"]
        return {
            "generated_at": now.isoformat(),
            "users": {
                "total": len(users),
                "guests_only": sum(1 for u in users if not u.linked_accounts),
                "with_google": sum(
                    1 for u in users if any(a.kind == "google" for a in u.linked_accounts)
                ),
                "with_email": sum(
                    1 for u in users if any(a.kind == "email" for a in u.linked_accounts)
                ),
                "with_phone": sum(
                    1 for u in users if any(a.kind == "phone" for a in u.linked_accounts)
                ),
                "by_locale": {
                    (code or "unset"): count
                    for code, count in sorted(
                        collections.Counter(u.locale for u in users).items()
                    )
                },
                "who_played_a_match": len(players | owners),
                "new_per_day": last_days([u.created_at for u in users]),
            },
            "games": {
                "total": len(latest),
                "live": len(live),
                "deleted": len(latest) - len(live),
                "versions": len(versions),
                "new_per_day": last_days(
                    [g.created_at for g in versions if g.version == 1]
                ),
                "per_game": [
                    {
                        "game_id": game.id,
                        "name": game.name,
                        "versions": game.version,
                        "matches": matches_per_game.get(game.id, 0),
                        "deleted": game.deleted,
                    }
                    for game in sorted(
                        latest.values(),
                        key=lambda g: -matches_per_game.get(g.id, 0),
                    )
                ],
            },
            "matches": {
                "total": len(matches),
                "by_status": dict(by_status),
                "computer_seats": sum(m.num_computer_opponents for m in matches),
                "human_seats": sum(len(m.human_user_ids) for m in matches),
                "total_moves": total_moves,
                "avg_moves_per_match": round(total_moves / len(matches), 1)
                if matches
                else 0,
                "ended_because_a_player_left": sum(
                    1 for m in finished if m.end_reason == "player_left"
                ),
                "new_per_day": last_days([m.created_at for m in matches]),
            },
        }

    # Feedback: users' bugs, suggestions and reports of problems, about users, games,
    # matches or the platform

    def send_feedback(
        self,
        *,
        caller_id: str,
        kind: str,
        target_type: str,
        target_id: str,
        text: str,
        page: str | None = None,
    ) -> tuple[Feedback, bool]:
        """Records [caller_id]'s feedback; returns it and whether it's new. Sending the
        same kind of feedback on the same target again within 24 hours replaces the
        earlier text instead. Feedback is private: only admins list it."""
        text = self._feedback_text(kind, text)
        with self._lock:
            caller = self._resolve_replaced(self._require_user(caller_id))
            record = self._feedback_target_record(target_type, target_id)
            target_id, target_name, context = self._feedback_target(caller, target_type, target_id, record)
            now = self._clock()
            recent = [
                RecentFeedback(
                    id=f.id, target_type=f.target_type, target_id=f.target_id, kind=f.kind, created_at=f.created_at
                )
                for f in self._store.list_recent_feedback(caller.id, since=now - FEEDBACK_WINDOW, until=now)
            ]
            feedback, repeat = self._new_feedback(
                caller, kind, target_type, target_id, target_name, text, context, page, recent, now
            )
            self._store.put_feedback(feedback)
            return feedback, repeat is None

    @staticmethod
    def _feedback_text(kind: str, text: str) -> str:
        """The trimmed text; raises InvalidRequestError for a wrong kind or length."""
        if kind not in FEEDBACK_KINDS:
            raise InvalidRequestError("kind must be bug, suggestion or problem")
        text = (text or "").strip()
        if len(text) < FEEDBACK_TEXT_MIN:
            raise InvalidRequestError("the feedback is too short: write at least 5 characters")
        if len(text) > FEEDBACK_TEXT_MAX:
            raise InvalidRequestError("the feedback is too long: use at most 1000 characters")
        return text

    def _feedback_target_record(self, target_type: str, target_id: str) -> User | Game | Match | None:
        """The stored user, game or match that feedback is about (None for the platform
        or when it doesn't exist). The caller holds the lock."""
        if not target_id:
            return None
        if target_type == "user":
            return self._store.get_user(target_id)
        if target_type == "game":
            return self._store.get_game(target_id)
        if target_type == "match":
            return self._store.get_match(target_id)
        return None

    def _feedback_target(
        self, caller: User, target_type: str, target_id: str, record: User | Game | Match | None
    ) -> tuple[str, str, dict]:
        """The target's id (a merged-away user resolves to the survivor), its name and
        the context to save; raises InvalidRequestError when it doesn't exist (for this
        caller) or is the caller's own. [record] is what [_feedback_target_record] read."""
        missing = InvalidRequestError("there is no such user, game or match")
        if target_type == "platform":
            return "", "Platform", {}
        if target_type == "user":
            if not isinstance(record, User):
                raise missing
            user = self._resolve_replaced(record)
            if user.id == caller.id:
                raise InvalidRequestError("you can't send feedback about yourself")
            return user.id, user.display_name, {}
        if target_type == "game":
            if not isinstance(record, Game) or record.deleted or not record.published:
                raise missing
            return record.id, record.name, {"game_version": record.version}
        if target_type == "match":
            if not isinstance(record, Match):
                raise missing
            # Record the game reference without reading the package.
            return record.id, "", {
                "game_id": record.game_id,
                "game_version": record.game_version,
                "move_count": len(record.moves),
            }
        raise InvalidRequestError("target_type must be user, game, match or platform")

    def _new_feedback(
        self,
        caller: User,
        kind: str,
        target_type: str,
        target_id: str,
        target_name: str,
        text: str,
        context: dict,
        page: str | None,
        recent: list[RecentFeedback],
        now: dt.datetime,
    ) -> tuple[Feedback, RecentFeedback | None]:
        """The feedback to save and the earlier message it replaces (None when it's new);
        raises TooManyRequestsError past the daily limit. [recent] is the caller's
        feedback from the last 24 hours."""
        recent = [r for r in recent if now - r.created_at < FEEDBACK_WINDOW]
        repeat = next(
            (r for r in recent if (r.target_type, r.target_id, r.kind) == (target_type, target_id, kind)),
            None,
        )
        if repeat is None and len(recent) >= FEEDBACK_PER_DAY:
            raise TooManyRequestsError("you can send at most 20 feedback messages a day; try again tomorrow")
        if page and page.strip():
            context = {**context, "page": page.strip()[:300]}
        feedback = Feedback(
            id=repeat.id if repeat else self._new_id(),
            reporter_user_id=caller.id,
            target_type=target_type,
            target_id=target_id,
            kind=kind,
            text=text,
            created_at=repeat.created_at if repeat else now,
            updated_at=now,
            target_name=target_name,
            reporter_name=caller.display_name,
            context=context,
        )
        return feedback, repeat

    # Game votes (👍 / 👎 after a match)

    def game_vote(self, *, game_id: str, caller_id: str | None) -> dict:
        """[caller_id]'s vote for a visible game (None if they haven't voted or aren't
        logged in) and the game's rating: one read of the vote and the totals."""
        game = self.get_game(game_id, caller_id=caller_id, include_code=False)
        vote, totals = self._plain_read(lambda: self._store.get_game_vote(game.id, caller_id or ""))
        return self._game_vote_out(game.id, vote if caller_id else None, totals)

    def vote_on_game(
        self,
        *,
        game_id: str,
        caller_id: str,
        vote: str,
        match_id: str | None = None,
        comment: str | None = None,
    ) -> dict:
        """Records [caller_id]'s 👍 ("up") or 👎 ("down") for a game, replacing their
        earlier vote. A first vote needs [match_id]: a match of this game that the caller
        played and that finished normally. [comment] ("What could be better?", at most
        500 characters) goes with a 👎 and stays saved, but unlisted, if the vote later
        becomes 👍; None keeps the earlier comment and "" removes it."""
        if vote not in GAME_VOTE_KINDS:
            raise InvalidRequestError("vote must be up or down")
        if comment is not None:
            comment = comment.strip()
            if len(comment) > GAME_VOTE_COMMENT_MAX:
                raise InvalidRequestError("the comment is too long: use at most 500 characters")
            if comment and vote != "down":
                raise InvalidRequestError("a comment goes with a thumbs-down vote")
        # The game, the caller and the match come from the read cache (the match is
        # over, so it can't change); only the vote and the totals are read in the
        # transaction, in one batch.
        game = self.get_game(game_id, caller_id=caller_id, include_code=False)
        caller = self._resolve_replaced(self._require_user(caller_id))
        match = self._store.get_match(match_id) if match_id else None
        with self._lock:
            old, totals = self._store.get_game_vote(game.id, caller.id)
            if old is None:
                # A merge may have moved this vote since the initial account read.
                active = self._resolve_replaced(self._require_user(caller.id))
                if active.id != caller.id:
                    caller = active
                    old, totals = self._store.get_game_vote(game.id, caller.id)
            if old is None:
                self._check_vote_match(game.id, caller.id, match)
            now = self._clock()
            if comment is None:
                text, comment_at = (old.comment, old.comment_at) if old else ("", None)
            else:
                text, comment_at = comment, (now if comment else None)
            new = GameVote(
                game_id=game.id,
                user_id=caller.id,
                vote=vote,
                match_id=old.match_id if old else match.id,
                comment=text,
                comment_at=comment_at,
                player_name=caller.display_name,
                created_at=old.created_at if old else now,
                updated_at=now,
            )
            totals = GameVoteTotals(
                game_id=game.id,
                up=max(0, totals.up + (vote == "up") - (old is not None and old.vote == "up")),
                down=max(0, totals.down + (vote == "down") - (old is not None and old.vote == "down")),
            )
            self._store.put_game_vote(new, totals)
        return self._game_vote_out(game.id, new, totals)

    @staticmethod
    def _check_vote_match(game_id: str, user_id: str, match: Match | None) -> None:
        """Raises unless [match] is a finished match of [game_id] that [user_id] played."""
        # The owner of a match against computers or of pass and play played it too, even
        # where seats carry no account.
        played = match is not None and (
            match.owner_user_id == user_id or any(seat.user_id == user_id for seat in match.seats))
        if not played or match.game_id != game_id:
            raise InvalidRequestError("finish a match of this game to rate it")
        if match.status != "over" or match.end_reason != "finished":
            raise InvalidRequestError("you can rate a game after a match of it finishes")

    def game_ratings(self, *, game_ids: list[str]) -> dict:
        """The rating of each of [game_ids] (a page of game cards) that has at least 5
        votes, in one batched read of the games' totals; the rest are left out."""
        wanted = list(dict.fromkeys(game_id for game_id in game_ids if game_id))[:GAME_RATINGS_MAX_IDS]
        totals = self._plain_read(lambda: self._store.game_vote_totals(wanted)) if wanted else {}
        ratings = {}
        for game_id, counts in totals.items():
            count = counts.up + counts.down
            if count >= GAME_VOTE_MIN_SHOWN:
                ratings[game_id] = {"ratings": count, "percent_up": round(100 * counts.up / count)}
        return {"ratings": ratings}

    @staticmethod
    def _game_vote_out(game_id: str, vote: GameVote | None, totals: GameVoteTotals) -> dict:
        count = totals.up + totals.down
        return {
            "game_id": game_id,
            "my_vote": vote.vote if vote else None,
            "my_comment": vote.comment if vote and vote.vote == "down" else "",
            "ratings": count if count >= GAME_VOTE_MIN_SHOWN else None,
            "percent_up": round(100 * totals.up / count) if count >= GAME_VOTE_MIN_SHOWN else None,
        }

    def admin_game_votes(self) -> dict:
        """Games with at least 5 votes, lowest share of 👍 first, with their counts."""
        rows = []
        for totals in self._plain_read(self._store.list_game_vote_totals):
            count = totals.up + totals.down
            if count < GAME_VOTE_MIN_SHOWN:
                continue
            read_game = getattr(self._store, "get_game_without_code", self._store.get_game)
            game = self._plain_read(lambda: read_game(totals.game_id))
            rows.append({
                "game_id": totals.game_id,
                "name": game.name if game is not None else totals.game_id,
                "up": totals.up,
                "down": totals.down,
                "ratings": count,
                "percent_up": round(100 * totals.up / count),
            })
        rows.sort(key=lambda row: (row["up"] / row["ratings"], -row["ratings"], row["name"]))
        return {"games": rows, "min_ratings": GAME_VOTE_MIN_SHOWN}

    def admin_game_vote_comments(self, *, game_id: str) -> dict:
        """A game's latest 👎 comments (up to 50), newest first; a comment whose vote
        is now 👍 isn't listed."""
        votes = self._plain_read(lambda: self._store.list_game_votes(game_id))
        comments = sorted(
            (v for v in votes if v.vote == "down" and v.comment),
            key=lambda v: (v.comment_at or v.updated_at, v.user_id),
            reverse=True,
        )
        return {
            "game_id": game_id,
            "comments": [
                {"player_name": v.player_name, "user_id": v.user_id, "comment": v.comment,
                 "at": (v.comment_at or v.updated_at).isoformat()}
                for v in comments[:GAME_VOTE_ADMIN_COMMENTS]
            ],
        }

    def admin_feedback(
        self,
        *,
        kind: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        status: str | None = None,
    ) -> dict:
        """The newest feedback (up to 200) matching the filters (kind, target_type and
        target_id, status), and the 20 targets with the most "problem" reports."""
        with self._lock:
            matching = sorted(
                (
                    f
                    for f in self._store.list_feedback()
                    if (kind is None or f.kind == kind)
                    and (target_type is None or f.target_type == target_type)
                    and (target_id is None or f.target_id == target_id)
                    and (status is None or f.status == status)
                ),
                key=lambda f: (f.updated_at, f.id),
                reverse=True,
            )
            stats: dict[tuple[str, str], dict] = {}
            for f in sorted(self._store.list_feedback(), key=lambda f: f.created_at):
                if f.kind != "problem":
                    continue
                entry = stats.setdefault(
                    (f.target_type, f.target_id),
                    {"target_type": f.target_type, "target_id": f.target_id, "reports": 0},
                )
                entry.update(reports=entry["reports"] + 1, target_name=f.target_name, last_reported_at=f.created_at)
            return self._feedback_listing(
                matching[:FEEDBACK_ADMIN_LIMIT], len(matching) > FEEDBACK_ADMIN_LIMIT, list(stats.values())
            )

    def admin_set_feedback_status(self, *, feedback_id: str, status: str, changed_by: str) -> dict:
        """Record the feedback status, automation identity and time."""
        status, changed_by = self._feedback_status_change(status, changed_by)
        with self._lock:
            feedback = self._store.get_feedback(feedback_id)
            if feedback is None:
                raise NotFoundError("there is no such feedback")
            feedback = replace(feedback, status=status, status_changed_by=changed_by, status_changed_at=self._clock())
            self._store.put_feedback(feedback)
        return self._feedback_row(feedback)

    @staticmethod
    def _feedback_status_change(status: str, changed_by: str) -> tuple[str, str]:
        """The checked status and admin name; raises InvalidRequestError for a wrong status."""
        if status not in FEEDBACK_STATUSES:
            raise InvalidRequestError("status must be open, reviewed or dismissed")
        return status, (changed_by or "").strip()[:80] or FEEDBACK_ADMIN_NAME

    @staticmethod
    def _feedback_row(f: Feedback) -> dict:
        """One feedback as the admin listing shows it."""
        return {
            "id": f.id,
            "kind": f.kind,
            "target_type": f.target_type,
            "target_id": f.target_id,
            "target_name": f.target_name,
            "reporter_user_id": f.reporter_user_id,
            "reporter_name": f.reporter_name,
            "text": f.text,
            "status": f.status,
            "status_changed_by": f.status_changed_by,
            "status_changed_at": f.status_changed_at.isoformat() if f.status_changed_at else None,
            "context": f.context,
            "created_at": f.created_at.isoformat(),
            "updated_at": f.updated_at.isoformat(),
        }

    @staticmethod
    def _feedback_listing(rows: list[Feedback], more: bool, stats: list[dict]) -> dict:
        """The admin listing: [rows] newest first, whether there are [more], and the 20
        most reported of [stats] (one {target_type, target_id, target_name, reports,
        last_reported_at} per target)."""
        most = sorted(
            (s for s in stats if s["reports"] > 0),
            key=lambda s: (-s["reports"], -s["last_reported_at"].timestamp()),
        )[:20]
        return {
            "count": len(rows),
            "more": more,
            "most_reported": [
                {**s, "last_reported_at": s["last_reported_at"].isoformat()} for s in most
            ],
            "feedback": [GamePlatform._feedback_row(f) for f in rows],
        }

    def admin_delete_user(self, user_id: str) -> None:
        """Deletes a user and their owned matches, preserving all platform games.
        Elsewhere, they leave the matches they're seated in."""
        with self._lock:
            user = self._require_user(user_id)
            if self._resolve_replaced(user).deletion_requested_at is not None:
                raise ConflictError("use the scheduled account deletion or cancel its request first")
            for match in self._store.list_matches_involving(user_id):
                if match.owner_user_id == user_id:
                    self._delete_match_and_invites(match.id)
                elif match.status != "over" and match.seat_of(user_id) is not None:
                    self.leave_match(caller_id=user_id, match_id=match.id)
            for subscription in self._store.list_push_subscriptions(user_id=user_id):
                self._store.delete_push_subscription(subscription.id)
            for invite in self._store.list_invites(created_by_user_id=user_id):
                self._store.delete_invite(invite.token)
            # Historical recruitment keeps the original inviter IDs after deletion.
            deleted = self._require_user(user_id)
            deleted_ids = {user_id, *deleted.replaced_user_ids}
            for account_id in deleted_ids:
                for assignment in self._store.list_experiment_assignments():
                    if assignment.user_id == account_id:
                        self._store.delete_experiment_assignment(
                            user_id=account_id,
                            experiment_id=assignment.experiment_id,
                        )
                for event in self._store.list_experiment_events():
                    if event.user_id == account_id:
                        self._store.delete_experiment_event(event.id)
            deleted = self._store.get_user(user_id)
            if deleted is not None:
                self._record_token_movement(deleted, -deleted.token_balance, reason="account_deleted")
            self._store.delete_user(user_id)

    def admin_delete_game(self, game_id: str) -> None:
        with self._lock:
            if self._get_game(game_id).deleted:
                raise ConflictError("the game has been deleted")
            for match in self._store.list_matches_for_game(game_id):
                self._delete_match_and_invites(match.id)
            self._store.delete_game(game_id)

    def admin_delete_match(self, match_id: str) -> None:
        with self._lock:
            self._get_match(match_id)
            self._delete_match_and_invites(match_id)

    # Helpers; callers must hold [_lock].

    def _get_game(self, game_id: str) -> Game:
        game = self._store.get_game(game_id)
        if game is None:
            raise NotFoundError("game not found")
        return game

    def _rules_of(self, match: Match) -> GameRules:
        game = self._store.get_game_version(match.game_id, match.game_version)
        if game is None:
            raise RuntimeError(
                f"match {match.id} refers to missing game version "
                f"{match.game_id} v{match.game_version}"
            )
        return game.rules

    def _get_live_game(self, game_id: str) -> Game:
        game = self._get_game(game_id)
        if game.deleted:
            raise ConflictError("the game has been deleted")
        if not game.is_declarative:
            raise NotFoundError("game not found")
        return game

    def _game_for_match_start(self, game_id: str, kind: MatchKind) -> Game:
        game = self._get_live_game(game_id)
        if not game.published:
            raise ConflictError("this game is no longer published")
        if not game.server_code:
            raise ConflictError("the match's game has no server code")
        if not game.rules.supports_match_kind(kind):
            if kind == "multiplayer":
                raise ConflictError("this game version does not support multiplayer")
            raise ConflictError("start a new single-player match to play again")
        return game

    def _get_writable_game(self, game_id: str) -> Game:
        """Load a game for a capability-authorized write, including HTML migration."""
        game = self._get_game(game_id)
        if game.deleted:
            raise ConflictError("the game has been deleted")
        return game

    def _match_is_declarative(self, match: Match) -> bool:
        reader = getattr(self._store, "get_game_version_without_code", self._store.get_game_version)
        game = reader(match.game_id, match.game_version)
        return game is not None and game.is_declarative

    def _get_match(self, match_id: str) -> Match:
        """The match, with any speed-match timeout applied. The caller holds the lock."""
        match = self._store.get_match(match_id)
        if match is None or not self._match_is_declarative(match):
            raise NotFoundError("match not found")
        return self._enforce_clock(match)

    def now(self) -> dt.datetime:
        """The platform's current time (what speed-match deadlines are measured
        against)."""
        return self._clock()

    def _enforce_clock(self, match: Match) -> Match:
        """End unsupported legacy rosters or expired speed matches once.

        Checked on reads and moves under the lock (a transaction in query mode).
        """
        if (not match.tournament_bots and match.status == "ongoing" and match.num_computer_opponents
                and len(match.active_human_user_ids) != 1):
            payouts = self._settle_pot(
                match.token_pot, dict(match.token_payouts or {}),
                recipients=[s for s in match.seats if s.kind == "human" and s.active],
                match_id=match.id)
            return self._save(replace(
                match, status="over", turn_of_player_indices=None,
                end_reason="solo_computers_only", token_pot=0,
                token_payouts=payouts or match.token_payouts, pending_leave=None))
        check_in = match.ready_by is not None and match.status == "waiting_for_players"
        deadline = match.ready_by if check_in else match.turn_deadline
        if deadline is None:
            return match
        now = self._clock()
        if now < deadline:
            return match
        turn = match.turn_of_player_indices or frozenset()
        if check_in:
            late = [seat for seat in match.seats if seat.player_index not in match.ready_player_indices]
        else:
            late = [seat for seat in match.seats
                    if seat.player_index in turn and seat.kind == "human" and seat.active
                    and (not match.player_turn_starts or match.player_turn_deadline(seat.player_index) == deadline)]
        timeouts = tuple(
            SeatTimeout(player_index=seat.player_index, user_id=seat.user_id, at=deadline)
            for seat in late
            if seat.user_id is not None
        )
        updated = replace(match, timeouts=(*match.timeouts, *timeouts))
        if match.tournament_bots and not check_in:
            return self._replace_tournament_players(updated, {seat.player_index for seat in late})
        # Timeouts never turn a multiplayer seat into a bot. Settle the
        # outstanding pot before ending; repeated reads cannot pay twice.
        # The players who let the clock run out get nothing: the pot goes to
        # the players who were waiting for them, split evenly. Only when
        # every active human held the turn — nobody was waiting — is the pot
        # refunded evenly to all of them.
        humans = [s for s in updated.seats if s.kind == "human" and s.active]
        late_indices = {seat.player_index for seat in late}
        waiting = [s for s in humans if s.player_index not in late_indices]
        recipients = humans if check_in else waiting or humans
        payouts = self._settle_pot(
            updated.token_pot, dict(updated.token_payouts or {}),
            recipients=recipients, match_id=updated.id)
        payout_order = ratings.split_payout_order(
            updated, {seat.player_index for seat in recipients}, rank_without_tokens=bool(waiting),
        ) if recipients else None
        updated = replace(self._ended_by_timeout(updated, late_indices), token_pot=0,
                          token_payouts=payouts if updated.token_pot else updated.token_payouts,
                          pending_leave=None)
        saved = self._save(updated, payout_order=payout_order)
        self._notify_match_event(
            "notify.match_over", match=saved,
            recipient_ids=[*saved.human_user_ids, *(t.user_id for t in saved.timeouts)],
            tag_suffix="over",
        )
        return saved

    def _replace_tournament_players(self, match: Match, indices: set[int]) -> Match:
        saved = self._save(replace(
            match, pending_leave=None,
            removed_user_ids=match.removed_user_ids | {
                seat.user_id for seat in match.seats if seat.player_index in indices and seat.user_id
            },
            seats=tuple(replace(seat, kind="computer", user_id=None) if seat.player_index in indices else seat
                        for seat in match.seats),
        ))
        if not getattr(self._store, "scalable", False):
            self._schedule_computer_moves(saved)
            return self._store.get_match(saved.id) or saved
        return saved

    def _ended_by_timeout(self, match: Match, late: set[int]) -> Match:
        if match.club_id or match.tournament_id or match.timing is not None:
            waiting = [seat.player_index for seat in match.seats if seat.active and seat.player_index not in late]
            outcome = {"kind": "win", "winner_indices": waiting} if waiting else {"kind": "draw"}
            match = replace(match, outcome=outcome)
        return replace(
            match, status="over", turn_of_player_indices=None, end_reason="timed_out",
            ready_by=None, ready_player_indices=frozenset(),
        )

    def _get_owned_match(self, *, caller_id: str, match_id: str) -> Match:
        match = self._get_match(match_id)
        if match.owner_user_id != caller_id:
            raise ForbiddenError("only the match's owner can do this")
        return match

    def _get_seat(self, match: Match, user_id: str) -> Seat:
        seat = match.seat_of(user_id)
        if seat is None or not seat.active:
            raise ForbiddenError("you are not a player in this match")
        return seat

    def _check_player_indices(
        self, match: Match, player_indices: frozenset[int]
    ) -> None:
        for player_index in sorted(player_indices):
            if not 0 <= player_index < len(match.seats):
                raise InvalidRequestError(
                    f"player index {player_index} is not a seat in this match"
                )

    def _match_capacity(self, match: Match) -> int:
        return match.target_player_count or self._rules_of(match).max_players

    def _take_seat_mid_match(self, match: Match, *, user_id: str) -> tuple[Seat, ...]:
        rules = self._rules_of(match)
        if not rules.allows_join_mid_match:
            raise ConflictError("this game does not allow joining a match in progress")
        if len(match.seats) < (match.target_player_count or rules.max_players):
            new_seat = Seat(
                player_index=len(match.seats), kind="human", user_id=user_id
            )
            return (*match.seats, new_seat)
        raise ConflictError("the match is full")

    def _update_match_ratings(
        self, match: Match, payout_order: dict[int, int | Fraction] | None,
    ) -> None:
        if match.club_id or match.vacant_random_seats or (match.tournament_bots and match.num_computer_opponents):
            return
        if match.end_reason == "timed_out" and not self._enough_mission_moves(match):
            return
        order = ratings.result_order(match, payout_order)
        if order is None:
            return
        players: dict[int, User] = {}
        seen: set[str] = set()
        for seat in match.seats:
            if seat.kind != "human" or not seat.user_id or seat.user_id in seen:
                continue
            user = self._store.get_user(seat.user_id)
            if user is not None and user.replaced_by_user_id is None and user.deletion_started_at is None:
                players[seat.player_index] = user
                seen.add(user.id)
        if len(players) < 2:
            return
        board = self._store.get_leaderboard(match.game_id)
        before = {
            index: user.game_ratings.get(match.game_id, ratings.INITIAL_RATING)
            for index, user in players.items()
        }
        placed_testers = set()
        for index, rating in ratings.updated_ratings(before, order).items():
            user = players[index]
            count = user.game_rated_counts.get(match.game_id, 0) + 1
            self._store.put_user(replace(
                user, game_ratings={**user.game_ratings, match.game_id: rating},
                game_rated_counts={**user.game_rated_counts, match.game_id: count},
            ))
            if not user.is_tester:
                board = engagement.ranked(board, user.id, rating, count)
            elif count >= engagement.PLACEMENT_MATCHES:
                placed_testers.add(user.id)
        self._store.put_leaderboard(match.game_id, board)
        if placed_testers:
            # Testers complete placements without appearing on public boards.
            # A test creator can earn Audience from another test player's placement.
            game = self._store.get_game(match.game_id)
            if game and game.creator_user_id and placed_testers.difference({game.creator_user_id}):
                creator = self._store.get_user(game.creator_user_id)
                if (creator and creator.is_tester and not creator.replaced_by_user_id
                        and not creator.deletion_started_at and "audience" not in creator.badge_dates):
                    self._store.put_user(achievements.award(
                        creator, core_rewards.day_ny(self._clock()), "audience"))

    # ---- Daily missions and streaks (engagement.py) ----

    def _utc_today(self) -> dt.date:
        return self._clock().astimezone(dt.timezone.utc).date()

    def _record_daily(self, user_id: str, events: dict[str, int], *, match_id: str,
                      pays: bool, game_id: str, opponents: tuple[str, ...] = ()) -> None:
        """Add mission progress, paying a verified account for newly finished
        paying missions. Saves only when something changed."""
        user = self._store.get_user(user_id)
        if user is None or user.replaced_by_user_id is not None or user.deletion_started_at is not None:
            return
        now = self._clock().astimezone(dt.timezone.utc)
        today = now.date()
        before = engagement.roll(user.daily, today)
        new_game = events.get("moves") and game_id not in before.get("played", [])
        if new_game:
            events = {**events, "games": 1}
        state, earned = engagement.record(
            user.daily, today, events, pays=pays and bool(user.linked_accounts),
            friend_ids=user.friend_ids.intersection(opponents) - {user_id})
        # The account remembers today's games, so each counts the player once a
        # day without reading the game's document on every move.
        if new_game:
            if not user.is_tester:
                self._record_weekly_player(game_id, user.id, today)
            state["played"] = [*state.get("played", []), game_id][-200:]
        if state == user.daily and not earned:
            return
        if not user.is_tester:
            if state["last_day"] != before["last_day"]:
                portal_analytics.after_commit(self._store, "streak_saved")
            if "challenge_finish" in state["done"] and "challenge_finish" not in before["done"]:
                portal_analytics.after_commit(self._store, "challenge_mission_finish")
        self._record_token_movement(user, earned, reason="mission_reward", match_id=match_id)
        self._store.put_user(self._credited_user(user, earned, daily=state))

    def _record_match_missions(self, previous: Match, match: Match) -> None:
        """Credit moves and multiplayer finishes for the remaining players."""
        people = match.effective_match_kind == "multiplayer" and not match.vacant_random_seats
        humans = [s.user_id for s in match.seats if s.kind == "human" and s.user_id]
        made: dict[str, int] = {}
        for move in match.moves[len(previous.moves):]:
            if move.move == {"type": "player_left"}:
                continue
            if move.made_by_user_id is not None and move.made_by_user_id in humans:
                made[move.made_by_user_id] = made.get(move.made_by_user_id, 0) + 1
        finishers = ()
        finish_mission = None
        if previous.status != "over" and match.status == "over":
            if people and self._enough_mission_moves(match):
                finishers = match.active_human_user_ids
                finish_mission = "people_finish"
            elif match.effective_match_kind == "computer" and match.end_reason == "finished":
                finishers = match.active_human_user_ids
                finish_mission = "computer_finish"
        for user_id in dict.fromkeys([*made, *finishers]):
            events: dict[str, int] = {}
            count = made.get(user_id, 0)
            others = [other for other in humans if other != user_id]
            if count:
                events["moves"] = count
            if user_id in finishers:
                if finish_mission == "people_finish" and others:
                    events["people_finish"] = 1
                elif finish_mission == "computer_finish" and (count or any(
                        move.made_by_user_id == user_id and move.move != {"type": "player_left"}
                        for move in previous.moves
                )):
                    events["computer_finish"] = 1
            # Tokens need every opponent to be a verified account too.
            verified = bool(others) and all(
                (other_user := self._store.get_user(other)) is not None and other_user.linked_accounts
                for other in others
            )
            self._record_daily(user_id, events, match_id=match.id, pays=people and verified,
                               game_id=match.game_id, opponents=match.active_human_user_ids if people else ())

    @staticmethod
    def _enough_mission_moves(match: Match) -> bool:
        minimum = engagement.MIN_MOVES_FOR_WIN
        if len(match.moves) < minimum:
            return False
        # Each departed seat contributes at most one departure record. Only a
        # short game near the threshold needs a history read.
        departures = sum(not seat.active for seat in match.seats)
        if len(match.moves) - departures >= minimum:
            return True
        return sum(move.move != {"type": "player_left"} for move in match.moves) >= minimum

    def _record_single_player_missions(
        self, previous: Match | None, match: Match, snapshot: dict, caller_id: str,
    ) -> None:
        """Credit synced play without issuing a direct reward for a local result."""
        mine = {p["player_index"] for p in snapshot["players"] if p["kind"] == "human"}
        seen = len(previous.moves) if previous is not None else 0
        count = sum(1 for move in match.moves[seen:] if move.player_index in mine)
        events = {"moves": count} if count else {}
        if (match.match_kind == "computer" and match.end_reason == "finished"
                and (previous is None or previous.status != "over")
                and (count or any(move.player_index in mine for move in match.moves[:seen]))):
            challenge = snapshot.get("dailySeed")
            # Ranked attempts, including saves from older clients, must pass replay.
            if self._store.get_daily_seed_attempt(match.id) is None:
                if isinstance(challenge, dict) and challenge.get("ranked") is False:
                    day, _ = self._daily_seed_today()
                    if challenge.get("date") == day:
                        record = self._store.get_daily_seed_day(day)
                        if record is not None and not record.finalized and record.game_id == match.game_id:
                            events["challenge_finish"] = 1
                elif not (isinstance(challenge, dict) and challenge.get("ranked") is True):
                    events["computer_finish"] = 1
        if events:
            self._record_daily(caller_id, events, match_id=match.id, pays=False, game_id=match.game_id)

    # ---- Game rankings ----

    @staticmethod
    def _visible_leaderboard_places(
        board: list[dict], caller_id: str | None, visible_user: Callable[[str], User | None],
    ) -> tuple[list[tuple[User, dict]], int | None]:
        """Return the visible top places and the caller's rank on the stored board."""
        find_caller = caller_id is not None and any(row["user_id"] == caller_id for row in board)
        places: list[tuple[User, dict]] = []
        rank = 0
        caller_rank = None
        for row in board:
            if rank >= engagement.LEADERBOARD_SHOWN and (not find_caller or caller_rank is not None):
                break
            user = visible_user(row["user_id"])
            if user is None:
                continue
            rank += 1
            if user.id == caller_id:
                caller_rank = rank
            if rank <= engagement.LEADERBOARD_SHOWN:
                places.append((user, row))
        return places, caller_rank

    # ---- Popular games this week ----

    def _record_weekly_player(self, game_id: str, user_id: str, today: dt.date) -> None:
        # Only a digest is kept: the count needs no account identity.
        player = hashlib.sha256(user_id.encode()).hexdigest()[:16]
        days = engagement.add_player(self._store.get_weekly_players(game_id), today, player)
        if days is not None:
            self._store.put_weekly_players(game_id, days)

    def daily_status(self, *, caller_id: str) -> dict:
        user = self._resolve_replaced(self._require_user(caller_id))
        return {**engagement.view(user.daily, self._utc_today()),
                "token_balance": user.token_balance,
                "rewards_eligible": bool(user.linked_accounts)}

    def _buy_streak_item(self, caller_id: str, price: int, reason: TokenMovementReason, change) -> dict:
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            try:
                state = change(user.daily, self._utc_today())
            except ValueError as error:
                raise ConflictError(str(error)) from error
            if user.token_balance < price:
                raise ConflictError("you don't have enough tokens")
            self._record_token_movement(user, -price, reason=reason)
            self._store.put_user(replace(
                user, daily=state, token_balance=user.token_balance - price, updated_at=self._clock(),
            ))
        return self.daily_status(caller_id=caller_id)

    def buy_streak_freeze(self, *, caller_id: str) -> dict:
        return self._buy_streak_item(caller_id, engagement.FREEZE_PRICE, "streak_freeze", engagement.add_freeze)

    def revive_streak(self, *, caller_id: str) -> dict:
        return self._buy_streak_item(caller_id, engagement.REVIVE_PRICE, "streak_revive", engagement.revive)

    def game_leaderboard(self, *, game_id: str, caller_id: str | None) -> dict:
        """The top players by rating, and where the caller stands."""
        if self._store.get_game(game_id) is None:
            raise NotFoundError("game not found")
        caller = self._store.get_user(caller_id) if caller_id else None
        if caller is not None:
            caller = self._resolve_replaced(caller)
        resolved_caller_id = caller.id if caller is not None else None
        hidden = caller.blocked_user_ids if caller is not None else frozenset()

        def visible_user(user_id: str) -> User | None:
            if user_id in hidden:
                return None
            user = self._store.get_user(user_id)
            if (user is None or user.is_tester or user.replaced_by_user_id is not None
                    or user.deletion_started_at is not None):
                return None
            return user

        board = self._store.get_leaderboard(game_id)
        places, caller_rank = self._visible_leaderboard_places(board, resolved_caller_id, visible_user)
        entries = [
            {"rank": rank, "display_name": user.display_name, **public_appearance(user),
             "rating": row["rating"], "matches": row["matches"], "you": user.id == resolved_caller_id}
            for rank, (user, row) in enumerate(places, 1)
        ]
        mine = None
        if caller is not None:
            mine = {"rank": caller_rank, "rating": caller.game_ratings.get(game_id),
                    "matches": caller.game_rated_counts.get(game_id, 0)}
        return {"game_id": game_id, "placement_matches": engagement.PLACEMENT_MATCHES,
                "entries": entries, "you": mine}

    def _save(
        self, match: Match, *, payout_order: dict[int, int | Fraction] | None = None,
    ) -> Match:
        if match.community_match:
            match = replace(match, updated_at=self._clock())
            self._store.put_match(match)
            return match
        finish_previous = self._store.get_match(match.id) if match.status == "over" else None
        previous = None
        if match.effective_match_kind == "multiplayer" and (match.invite_code or match.end_reason != "rematch_declined"):
            previous = self._store.get_match(match.id)
        if match.effective_match_kind == "multiplayer" and match.end_reason != "rematch_declined":
            if match.status == "over" and (previous is None or previous.status != "over"):
                self._update_match_ratings(match, payout_order)
            common = {"match_id": match.id, "owner_user_id": match.owner_user_id,
                      "participant_user_ids": list(match.human_user_ids),
                      "invite_allocation_id": self._allocation_for_token(match.invite_code)}
            if (previous is None or previous.status == "waiting_for_players") and match.status != "waiting_for_players":
                conversion_funnel.record_event(self._store, "match_started", at=self._clock(),
                    identity="started:" + match.id, **common)
            if previous is not None and not previous.moves and match.moves:
                conversion_funnel.record_event(self._store, "match_played", at=self._clock(),
                    identity="played:" + match.id, user_id=match.moves[0].made_by_user_id, **common)
            if previous is not None and len(match.moves) > len(previous.moves):
                # Stable event IDs identify first play without reading old move
                # pages. QueryStore histories can contain millions of moves.
                played = set()
                for move in match.moves[len(previous.moves):]:
                    actor = move.made_by_user_id
                    if actor is not None and actor not in played:
                        conversion_funnel.record_event(self._store, "player_played", at=move.created_at,
                            identity=f"player-played:{match.id}:{actor}", user_id=actor,
                            match_id=match.id, owner_user_id=match.owner_user_id,
                            invite_allocation_id=common["invite_allocation_id"])
                        played.add(actor)
            if previous is not None and previous.status != "over" and match.status == "over":
                conversion_funnel.record_event(self._store, "match_completed", at=self._clock(),
                    identity="completed:" + match.id, end_reason=match.end_reason, **common)
        match = self._assign_match_invite(replace(match, updated_at=self._clock()))
        if match.effective_match_kind != "multiplayer":
            match = replace(match, cloud_revision=match.cloud_revision + 1)
        before = previous
        if before is None and match.moves and match.single_player_state is None:
            before = self._store.get_match(match.id)
        self._store.put_match(match)
        if before is not None and match.end_reason != "rematch_declined" and (
                len(match.moves) > len(before.moves) or before.status != match.status):
            self._record_match_missions(before, match)
        if match.status == "over" and (finish_previous is None or finish_previous.status != "over"):
            self._record_match_finish(match)
        return match

    # Core rewards (core_rewards.py): stats, streaks, challenges, minting.

    def _record_match_finish(self, match: Match) -> None:
        """Accrue stats, streak and challenge progress for a finished match.

        Runs inside the finish transaction (the caller holds the platform
        lock and has just saved the match). Only a finished match with at
        least two human seats counts competitively. Guests and staked
        matches never mint: their rewards accrue as unminted balance and
        are paid when the account verifies (see _grant_verified_login_bonus).
        """
        if not leaderboards.competitive(match):
            return
        humans = [seat for seat in match.seats if seat.kind == "human" and seat.user_id]
        winners = set(core_rewards.winner_seat_indices(match))
        staked = bool(match.bet_per_player)
        now = self._clock()
        today = core_rewards.day_ny(now)
        for seat in humans:
            user = self._store.get_user(seat.user_id)
            if user is None:
                continue
            user = self._resolve_replaced(user)
            won = seat.player_index in winners
            stats = self._store.get_player_stats(user.id) or PlayerStats(user_id=user.id)
            prior = next((row for row in stats.per_game if row.game_id == match.game_id), None)
            per_game = tuple(sorted(
                (
                    *(
                        row for row in stats.per_game
                        if row.game_id != match.game_id
                    ),
                    PerGameStats(
                        game_id=match.game_id,
                        wins=(prior.wins if prior else 0) + (1 if won else 0),
                        losses=(prior.losses if prior else 0) + (0 if won or not winners else 1),
                        draws=(prior.draws if prior else 0) + (1 if not winners else 0),
                    ),
                ),
                key=lambda row: row.game_id,
            ))
            previous_stats = stats
            stats = replace(
                stats,
                wins=stats.wins + (1 if won else 0),
                losses=stats.losses + (0 if won or not winners else 1),
                draws=stats.draws + (1 if not winners else 0),
                matches_played=stats.matches_played + 1,
                played_game_ids=tuple(dict.fromkeys((*stats.played_game_ids, match.game_id))),
                per_game=per_game,
                last_played_at=now,
            )
            awarded = achievements.match_awards(user, previous_stats, stats, today, match.human_user_ids)
            if awarded is not user:
                user = awarded
                self._store.put_user(user)
            count, last_day, best = core_rewards.updated_streak(user, today=today)
            if (count, last_day, best) != (user.streak_count, user.streak_last_play_day, user.streak_best):
                user = replace(user, streak_count=count, streak_last_play_day=last_day,
                               streak_best=best, updated_at=now)
                self._store.put_user(user)
            earned = 0
            if won:
                earned += self._reward_or_defer(
                    user, core_rewards.WIN_REWARD_TOKENS, reason="match_win",
                    source=f"match:{match.id}", match_id=match.id, staked=staked)
                user = self._store.get_user(user.id) or user
            earned += self._advance_challenges(user, match=match, won=won, today=today, staked=staked)
            stats = replace(stats, tokens_earned=stats.tokens_earned + earned)
            self._store.put_player_stats(leaderboards.accrue(
                stats, now, wins=int(won), draws=int(not winners),
                losses=int(bool(winners) and not won), tokens=earned))

    def _reward_or_defer(
        self, user: User, amount: int, *, reason: TokenMovementReason,
        source: str, match_id: str | None, staked: bool,
    ) -> int:
        """Mint [amount] for a verified user in an unstaked context, else
        accrue it as unminted. Returns the amount minted."""
        if amount <= 0:
            return 0
        if staked or not user.linked_accounts:
            self._store.put_user(replace(
                user, unminted_reward_tokens=user.unminted_reward_tokens + amount,
                updated_at=self._clock()))
            return 0
        if self._award_tokens(user, amount, reason=reason, source=source, match_id=match_id):
            self._store.put_user(self._credited_user(user, amount, updated_at=self._clock()))
            return amount
        return 0

    def _advance_challenges(
        self, user: User, *, match: Match, won: bool, today: str, staked: bool,
    ) -> int:
        """Update this player's progress and return only newly minted challenge tokens."""
        minted = 0
        for definition in core_rewards.CHALLENGES:
            progress_id = f"{user.id}|{today}|{definition.id}"
            progress = self._store.get_daily_challenge_progress(progress_id) or DailyChallengeProgress(
                id=progress_id, user_id=user.id, day=today,
                challenge_id=definition.id, target=definition.target)
            games_seen = progress.games_seen
            value = progress.progress
            if definition.id == "win-1":
                value = max(value, 1 if won else value)
            elif definition.id == "play-3-games":
                games_seen = tuple(dict.fromkeys((*games_seen, match.game_id)))
                value = len(games_seen)
            elif definition.id == "keep-streak":
                value = 1 if user.streak_count >= 2 else value
            completed = progress.completed or value >= definition.target
            rewarded = progress.rewarded
            if completed and not rewarded:
                current = self._store.get_user(user.id) or user
                minted += self._reward_or_defer(
                    current, definition.reward, reason="challenge_reward",
                    source=f"challenge:{today}:{definition.id}:{user.id}",
                    match_id=match.id, staked=staked)
                rewarded = True
            self._store.put_daily_challenge_progress(replace(
                progress, progress=value, games_seen=games_seen,
                completed=completed, rewarded=rewarded))
        return minted

    def _global_standings(self, period: str, start: str, metric: str):
        # Continue past blocked or retired profiles until 20 visible places are filled.
        after = ""
        while True:
            page = self._store.list_player_stats(period=period, start=start, metric=metric,
                                                 after=after, limit=engagement.LEADERBOARD_SHOWN)
            yield from page
            if len(page) < engagement.LEADERBOARD_SHOWN:
                return
            after = leaderboards.order(page[-1], period, metric)

    def leaderboard(self, *, scope: str = "global", period: str = "all", metric: str = "wins",
                    caller_id: str | None = None) -> dict[str, Any]:
        if scope == "friends":
            if caller_id is None:
                raise UnauthorizedError("sign in to see the friends leaderboard")
            if getattr(self._store, "scalable", False):
                self._backfill_previous_opponents(caller_id)
        with self._lock:
            caller = self._resolve_replaced(self._require_user(caller_id)) if caller_id else None
            start = leaderboards.period_start(period, self._utc_today())
            if scope == "friends" and caller:
                friend_ids = set(caller.friend_ids | caller.previous_opponent_ids) | {caller.id}
                friend_ids.update(self._store.referred_user_ids(caller.id))
                if caller.invited_by_user_id:
                    friend_ids.add(caller.invited_by_user_id)
                if not getattr(self._store, "scalable", False) and not caller.opponent_groups_backfilled:
                    for match in self._store.list_matches_involving(caller.id):
                        friend_ids.update(match.human_user_ids)
                players = (stats for uid in friend_ids if (stats := self._store.get_player_stats(uid)))
                standings = leaderboards.ranked(players, period, start, metric)
            else:
                standings = self._global_standings(period, start, metric)

            rows = []
            for player in standings:
                if caller and player.user_id in caller.blocked_user_ids:
                    continue
                user = self._store.get_user(player.user_id)
                if not user or user.is_tester or user.replaced_by_user_id or user.deletion_started_at:
                    continue
                row = leaderboards.score(player, period)
                if row is None or row.start != start:
                    continue
                rows.append({
                    "user_id": user.id, "display_name": user.display_name, **public_appearance(user),
                    "wins": row.wins, "losses": row.losses, "draws": row.draws,
                    "matches_played": row.wins + row.losses + row.draws,
                    "tokens_earned": row.tokens_earned,
                })
                if len(rows) == engagement.LEADERBOARD_SHOWN:
                    break
            return {"scope": scope, "period": period, "metric": metric, "entries": rows}

    def my_record(self, *, caller_id: str) -> dict[str, Any]:
        """The caller's competitive record: accrued totals, streak and per-game breakdown.

        Built from PlayerStats only, never a match scan. A player with no
        finished competitive matches gets a zeroed record, not an error.
        Win rate is wins over matches played, and is null until the first
        finished match.
        """
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            stats = self._store.get_player_stats(user.id) or PlayerStats(user_id=user.id)
            played = [
                {
                    "game_id": row.game_id,
                    "wins": row.wins,
                    "losses": row.losses,
                    "draws": row.draws,
                    "matches": row.wins + row.losses + row.draws,
                }
                for row in stats.per_game
            ]
            played.sort(key=lambda row: (-row["matches"], row["game_id"]))
            daily = self.daily_status(caller_id=caller_id)
            rewards = self._pass_view(user, stats, streak_best=daily["best_streak"])
            # Only builders have community activity to reconcile. Once earned,
            # these badges never require another lookup.
            if user.created_game_ids:
                found = []
                if "audience" not in user.badge_dates and any(
                    row["user_id"] != user.id for game_id in user.created_game_ids
                    for row in self._store.get_leaderboard(game_id)
                ):
                    found.append("audience")
                if "applause" not in user.badge_dates and any(
                    counts.up >= 2 for counts in self._store.game_vote_totals(list(user.created_game_ids)).values()
                ):
                    found.append("applause")
                if found:
                    user = achievements.award(user, core_rewards.day_ny(self._clock()), *found)
                    self._store.put_user(user)
            return {
                "showcased_badges": list(user.showcased_badges),
                "badges": achievements.collection(user, stats, rewards["tiers"]),
                "user_id": user.id,
                "display_name": user.display_name,
                **public_appearance(user),
                "wins": stats.wins,
                "losses": stats.losses,
                "draws": stats.draws,
                "matches_played": stats.matches_played,
                "win_rate": (stats.wins / stats.matches_played) if stats.matches_played else None,
                "tokens_earned": stats.tokens_earned,
                "weekly": (asdict(stats.weekly) if stats.weekly and
                           stats.weekly.start == engagement.week_of(self._utc_today()) else None),
                "streak": {
                    "count": user.streak_count,
                    "best": user.streak_best,
                    "last_play_day": user.streak_last_play_day,
                },
                "last_played_at": stats.last_played_at.isoformat() if stats.last_played_at else None,
                "played_games": played,
                # The streak the player actually sees (home badge) with its
                # freeze/revive safety nets, and the pass track. Both reuse
                # the same sources as the daily panel and the store, so the
                # record never shows a second, competing streak or reward
                # number: the competitive streak above stays for history,
                # the daily streak below is the one the player keeps alive.
                "daily": daily,
                "pass": rewards,
            }

    def showcase(self, *, caller_id: str, badges: list[str]) -> dict:
        with self._lock:
            record = self.my_record(caller_id=caller_id)
            earned = {b["id"] for b in record["badges"] if b["done"]}
            if len(badges) > 3 or len(set(badges)) != len(badges) or not earned.issuperset(badges):
                raise InvalidRequestError("Choose up to three different earned badges.")
            user = self._resolve_replaced(self._require_user(caller_id))
            self._store.put_user(replace(user, showcased_badges=tuple(badges), updated_at=self._clock()))
            return {**record, "showcased_badges": badges}

    def _pass_view(self, user: User, stats: PlayerStats, *, streak_best: int) -> dict[str, Any]:
        """The pass track: every tier with progress, and how many are claimed."""
        tiers = [asdict(state) for state in core_rewards.pass_tier_states(stats, streak_best=streak_best)]
        return {
            "tiers": tiers,
            "claimed": sum(1 for tier in tiers if tier["claimed"]),
            "total": len(tiers),
        }

    def claim_pass_tier(self, *, caller_id: str, tier_id: str) -> dict[str, Any]:
        """Claim one finished pass tier. Token rewards mint (or defer for a
        guest, like match wins); cosmetic rewards grant ownership free. A
        cosmetic the player already owns pays its token price instead, so the
        claim is never a wasted rung. Replaying a claim returns the current
        record without paying again.
        """
        tier = core_rewards.PASS_TIER_BY_ID.get(tier_id)
        if tier is None:
            raise NotFoundError("reward milestone not found")
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            stats = self._store.get_player_stats(user.id) or PlayerStats(user_id=user.id)
            if tier.id not in stats.claimed_pass_tiers:
                daily = self.daily_status(caller_id=caller_id)
                state = next(
                    (row for row in core_rewards.pass_tier_states(stats, streak_best=daily["best_streak"])
                     if row.id == tier.id),
                    None,
                )
                if state is None or not state.done:
                    raise ConflictError("this milestone is not complete yet")
                minted = 0
                if tier.reward_item_id:
                    item = core_rewards.PASS_ITEM_BY_ID[tier.reward_item_id]
                    if item.id in user.owned_store_item_ids or item.id in user.owned_cosmetic_ids:
                        minted = self._reward_or_defer(
                            user, item.price, reason="pass_reward",
                            source=f"pass:{tier.id}:duplicate", match_id=None, staked=False)
                        user = self._store.get_user(user.id) or user
                    else:
                        owned_cosmetics = user.owned_cosmetic_ids
                        if find_cosmetic(item.id) is not None and item.id not in owned_cosmetics:
                            owned_cosmetics = (*owned_cosmetics, item.id)
                        user = achievements.award(user, core_rewards.day_ny(self._clock()), "wardrobe")
                        user = replace(
                            user,
                            owned_store_item_ids=(*user.owned_store_item_ids, item.id),
                            owned_cosmetic_ids=owned_cosmetics,
                            updated_at=self._clock(),
                        )
                        self._store.put_user(user)
                else:
                    minted = self._reward_or_defer(
                        user, tier.reward_tokens, reason="pass_reward",
                        source=f"pass:{tier.id}", match_id=None, staked=False)
                    user = self._store.get_user(user.id) or user
                stats = replace(
                    stats,
                    claimed_pass_tiers=(*stats.claimed_pass_tiers, tier.id),
                    tokens_earned=stats.tokens_earned + minted,
                )
                if minted:
                    stats = leaderboards.accrue(stats, self._clock(), tokens=minted)
                self._store.put_player_stats(stats)
        # A replayed claim changes nothing; the record below is current either way.
        return self.my_record(caller_id=caller_id)

    def daily_panel(self, *, caller_id: str) -> dict[str, Any]:
        """The caller's daily panel: streak, challenges and grant state."""
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            now = self._clock()
            today = core_rewards.day_ny(now)
            progress = {
                row.challenge_id: row
                for row in self._store.list_daily_challenge_progress(user_id=user.id, day=today)
            }
            issued = core_rewards.lifetime_free_tokens_issued(user)
            utc_today = now.astimezone(dt.timezone.utc).date().isoformat()
            can_claim = bool(
                user.linked_accounts and not any(link.kind == "review" for link in user.linked_accounts)
                and issued < core_rewards.DAILY_GRANT_LIFETIME_CAP
                and (not user.verified_login_bonus_granted
                     or not user.last_token_grant_day or user.last_token_grant_day < utc_today))
            return {
                "day": today,
                "token_balance": user.token_balance,
                "unminted_reward_tokens": user.unminted_reward_tokens,
                "streak": {
                    "count": user.streak_count,
                    "best": user.streak_best,
                    "last_play_day": user.streak_last_play_day,
                },
                "daily_grant": {
                    "amount": core_rewards.DAILY_GRANT_TOKENS,
                    "can_claim": can_claim,
                    "lifetime_issued": issued,
                    "lifetime_cap": core_rewards.DAILY_GRANT_LIFETIME_CAP,
                },
                "challenges": [
                    {
                        "id": definition.id,
                        "name": definition.name,
                        "target": definition.target,
                        "reward": definition.reward,
                        "progress": progress[definition.id].progress if definition.id in progress else 0,
                        "completed": progress[definition.id].completed if definition.id in progress else False,
                        "rewarded": progress[definition.id].rewarded if definition.id in progress else False,
                    }
                    for definition in core_rewards.CHALLENGES
                ],
            }

    def store_catalog(self, *, caller_id: str | None = None) -> dict[str, Any]:
        """The store v1 catalog, with the caller's ownership when known."""
        owned: set[str] = set()
        balance = None
        if caller_id is not None:
            with self._lock:
                user = self._resolve_replaced(self._require_user(caller_id))
                owned = set(user.owned_store_item_ids) | set(user.owned_cosmetic_ids)
                balance = user.token_balance
        return {
            "token_balance": balance,
            "items": [
                {"id": item.id, "kind": item.kind, "name": item.name,
                 "price": item.price, "picture": item.picture,
                 "owned": item.id in owned}
                for item in core_rewards.STORE_CATALOG
            ],
        }

    def purchase_store_item(
        self, *, caller_id: str, item_id: str, idempotency_key: str = "",
    ) -> User:
        """Buy a store v1 item. The purchase ledger entry id derives from
        the idempotency key (or the item), so a replayed purchase returns
        the current record without charging again."""
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            item = core_rewards.STORE_ITEM_BY_ID.get(item_id)
            if item is None:
                raise NotFoundError("store item not found")
            source = f"purchase:{idempotency_key}" if idempotency_key else f"store:{item.id}:{user.id}"
            entry_id = core_rewards.ledger_entry_id(user.id, "store_purchase", source)
            if self._ledger_entry_exists(entry_id):
                return user
            if item.id in user.owned_store_item_ids or item.id in user.owned_cosmetic_ids:
                raise ConflictError("you already own this item")
            if user.token_balance < item.price:
                raise ConflictError("you don't have enough tokens")
            self._record_token_movement(
                user, -item.price, reason="store_purchase", source=source)
            owned_cosmetics = user.owned_cosmetic_ids
            if find_cosmetic(item.id) is not None and item.id not in owned_cosmetics:
                owned_cosmetics = (*owned_cosmetics, item.id)
            user = achievements.award(user, core_rewards.day_ny(self._clock()), "wardrobe")
            user = replace(
                user,
                token_balance=user.token_balance - item.price,
                owned_store_item_ids=(*user.owned_store_item_ids, item.id),
                owned_cosmetic_ids=owned_cosmetics,
                updated_at=self._clock(),
            )
            self._store.put_user(user)
            return user

    def avatar_panel(self, *, caller_id: str) -> dict[str, Any]:
        """The avatar picker: the catalog, what the caller owns, and their
        current persisted choice."""
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            owned_pictures = {
                item.picture for item in core_rewards.STORE_CATALOG
                if item.kind == "avatar" and item.id in user.owned_store_item_ids
            }
            owned_pictures |= {
                cosmetic.picture for cosmetic in
                (find_cosmetic(cid) for cid in user.owned_cosmetic_ids)
                if cosmetic is not None and cosmetic.kind == "avatar"
            }
            return {
                "picture_url": user.picture_url,
                "catalog": [
                    {"picture_url": picture, "name": avatars.picture_name(picture),
                     "owned": picture in avatars.current.users or picture in owned_pictures,
                     "selected": picture == user.picture_url}
                    for picture in (*avatars.current.users, *STORE_AVATARS)
                ],
            }

    def _check_avatar(self, user, picture_url):
        if picture_url in avatars.current.users:
            return
        if picture_url not in STORE_AVATARS:
            raise InvalidRequestError("picture_url is not a catalog avatar")
        item = core_rewards._avatar_item_id(picture_url)
        if item not in user.owned_store_item_ids and item not in user.owned_cosmetic_ids:
            raise ConflictError("you don't own this avatar")

    def choose_avatar(self, *, caller_id: str, picture_url: str) -> User:
        """Persist an allow-list avatar choice on the caller's record."""
        with self._lock:
            user = self._resolve_replaced(self._require_user(caller_id))
            self._check_avatar(user, picture_url)
            return self.update_user(
                caller_id=caller_id, user_id=user.id, picture_url=picture_url)
