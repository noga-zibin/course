"""Domain records for the game platform.

Records are immutable: the service builds updated copies with `dataclasses.replace` and
writes them back to the store, so a store never shares mutable state with its callers.
"""

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, field
from typing import Annotated, Any, Final, Literal

from pydantic import AliasChoices, Field, JsonValue

from game_platform.match_timing import MatchTiming

MIN_PLAYERS: Final = 1
MAX_PLAYERS: Final = 10
PHONE_IDENTIFIER: Final = re.compile(r"\+\d{7,15}(?!\d)")

MatchStatus = Literal["waiting_for_players", "ongoing", "over"]
MatchKind = Literal["computer", "pass_and_play", "multiplayer"]
SeatKind = Literal["human", "computer"]
# "timed_out": a speed match ended because a player ran out of time to move.
EndReason = Literal["finished", "player_left", "timed_out", "solo_computers_only", "rematch_declined", "tournament_cancelled"]


# Keep retired kinds readable for users with historical linked accounts.
LinkedAccountKind = Literal["club_email", "review", "google", "phone", "email", "instagram", "facebook", "apple", "microsoft", "github", "x", "discord", "tiktok", "linkedin", "wechat"]
TokenMovementReason = Literal[
    "sign_in_bonus", "daily_login", "started_match", "left_match", "match_ended",
    "match_payout", "account_merged", "account_deleted", "cosmetic_purchase",
    "mission_reward", "streak_freeze", "streak_revive",
    "match_win", "challenge_reward", "streak_bonus", "store_purchase",
    "daily_seed_prize", "pass_reward", "tournament_entry", "tournament_refund", "tournament_prize",
    "admin_grant",
]


@dataclass(frozen=True, kw_only=True)
class TokenMovement:
    """Permanent accounting event; IDs survive deletion of their related data."""

    id: str
    user_id: str
    amount: int
    balance_before: int
    reason: TokenMovementReason
    created_at: dt.datetime
    match_id: str | None = None
    # What produced the movement (a match id, a challenge source, a purchase
    # key). Defaults to empty so ledger rows written before sources existed
    # still load. Reward and purchase entries carry a deterministic id,
    # sha256(user|reason|source), so a replayed grant or charge is absorbed
    # by the insert-only ledger instead of paying twice (see core_rewards).
    source: str = ""


# Historical experiment kinds remain readable in persisted snapshots.
# Active experiment workflows accept campaign records only.
ExperimentKind = str
ExperimentEventKind = Literal[
    "click", "signup", "match_start", "returning_active"
]


GameVoteKind = Literal["up", "down"]


@dataclass(frozen=True, kw_only=True)
class GameVote:
    """One account's 👍 or 👎 for a game: one per account and game, replaced when the
    player changes it. [match_id] is the finished match that let them vote; [comment]
    is the optional "What could be better?" text sent with a 👎 (kept, but not listed,
    while the vote is 👍); [player_name] is the name shown to admins."""

    game_id: str
    user_id: str
    vote: GameVoteKind
    match_id: str
    comment: str = ""
    comment_at: dt.datetime | None = None
    player_name: str = ""
    created_at: dt.datetime
    updated_at: dt.datetime


@dataclass(frozen=True, kw_only=True)
class GameVoteTotals:
    """A game's vote counts, updated with every vote so nothing is ever recounted."""

    game_id: str
    up: int = 0
    down: int = 0


@dataclass(frozen=True, kw_only=True)
class DailySeedDay:
    """One day's Daily Seed challenge (see daily_seed.py).

    [date] is the America/New_York calendar day (YYYY-MM-DD). The game and
    its version are pinned when the day is created; [seed] is the uint32
    practice seed every challenge match of the day is played with.
    [finalized] flips exactly once, when the day is over and its prizes have
    been paid; finalization is lazy (the first daily-seed access on a later
    day), never a background job."""

    date: str
    game_id: str
    game_version: int
    seed: int
    created_at: dt.datetime
    participants: int | None = None
    quick_finishes: int = 0
    finalized: bool = False
    finalized_at: dt.datetime | None = None


@dataclass(frozen=True, kw_only=True)
class DailySeedAttempt:
    """A reserved ranked attempt: the server issued [match_id] to [user_id]
    for [date]'s challenge, and the client plays its local computer match
    under that id with the day's seed. [status] starts "reserved", becomes
    "verified" when the finished match synced back and its replay checked
    out, or "rejected" when the replay did not reproduce the record."""

    match_id: str
    user_id: str
    date: str
    game_id: str
    game_version: int
    created_at: dt.datetime
    status: str = "reserved"


@dataclass(frozen=True, kw_only=True)
class DailySeedResult:
    """A verified ranked result for one user on one day.

    [kind] is the player's result ("win", "draw" or "loss"); [margin] is the
    game's own score for the player's seat when the final state exposes one
    (else None); [moves] is the match's move count. [prize_tokens] is filled
    in when the day finalizes (0 until then and for unpinned ranks)."""

    date: str
    user_id: str
    match_id: str
    kind: str
    margin: float | None
    moves: int
    recorded_at: dt.datetime
    prize_tokens: int = 0


@dataclass(frozen=True, kw_only=True)
class DailySeedStreak:
    """A user's Daily Seed streak: consecutive America/New_York days with a
    verified ranked attempt. [last_day] is the most recent such day."""

    user_id: str
    current: int = 0
    best: int = 0
    last_day: str | None = None


@dataclass(frozen=True, kw_only=True)
class PerGameStats:
    """One player's competitive record in a single game.

    Accrued with the totals in PlayerStats, so per-game breakdowns never
    scan the match history (listings cap at 100).
    """

    game_id: str
    wins: int = 0
    losses: int = 0
    draws: int = 0


@dataclass(frozen=True, kw_only=True)
class PeriodStats:
    start: str
    wins: int = 0
    draws: int = 0
    losses: int = 0
    tokens_earned: int = 0


@dataclass(frozen=True, kw_only=True)
class PlayerStats:
    """One player's incremental competitive record.

    Updated inside the match finish transaction so request handlers never scan the match history to build it,
    because the query store caps match listings at 100.
    """

    user_id: str
    wins: int = 0
    losses: int = 0
    draws: int = 0
    matches_played: int = 0
    tokens_earned: int = 0
    weekly: PeriodStats | None = None
    monthly: PeriodStats | None = None
    played_game_ids: tuple[str, ...] = ()
    per_game: tuple[PerGameStats, ...] = ()
    last_played_at: dt.datetime | None = None
    # Pass tiers already claimed, by tier id. A claim that is replayed finds
    # its tier here and pays nothing again; old records without the field
    # validate with the empty default.
    claimed_pass_tiers: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class DailyChallengeProgress:
    """One user's progress on one daily challenge on one New York day."""

    id: str
    user_id: str
    day: str
    challenge_id: str
    progress: int = 0
    target: int = 0
    completed: bool = False
    rewarded: bool = False
    games_seen: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class LinkedAccount:
    """A third-party login linked to a user: a Google subject, a verified
    phone number (E.164), or a verified email address (lowercased)."""

    kind: LinkedAccountKind
    identifier: str
    linked_at: dt.datetime
    apple_grant: str = field(default="", repr=False)
    # Private profile fields from this identity only. Never include credentials
    # or serialize this map into LinkedAccountOut.
    provider_profile: dict[str, JsonValue] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        if self.kind == "github" and "location" in self.provider_profile:
            profile = self.provider_profile.copy()
            profile.pop("location")
            object.__setattr__(self, "provider_profile", profile)


USER_NOTIFICATION_LIMIT = 100


@dataclass(frozen=True, kw_only=True)
class UserNotification:
    """A bounded, private inbox entry; also the content of an optional push."""

    id: str
    event: str
    title: str
    body: str
    url: str
    created_at: dt.datetime
    read_at: dt.datetime | None = None
    # Optional for compatibility with entries stored before match grouping.
    match_id: str | None = None
    # Internal only. Older inbox entries need their match scope resolved.
    club_match: bool | None = None
    # Feedback reminders distinguish Clear all from reading a report update.
    cleared: bool = False
    tournament_starts_at: dt.datetime | None = None


def merge_user_notifications(
    target: tuple[UserNotification, ...], source: tuple[UserNotification, ...]
) -> tuple[UserNotification, ...]:
    """Keep the surviving account's copy of duplicate inbox entries."""
    entries_by_id = {entry.id: entry for entry in (*source, *target)}
    newest_first = sorted(
        entries_by_id.values(), key=lambda entry: (entry.created_at, entry.id), reverse=True
    )
    return tuple(newest_first[:USER_NOTIFICATION_LIMIT])


def merge_sharing_consents(target: dict[str, str], source: dict[str, str]) -> dict[str, str]:
    merged = target.copy()
    for purpose, choice in source.items():
        if purpose not in merged or merged[purpose] == "deny":
            merged[purpose] = choice
    return merged


@dataclass(frozen=True, kw_only=True)
class TournamentCampaignVisit:
    game_code: str
    facebook_group: str
    verified_at: dt.datetime
    registered_at: dt.datetime | None = None
    waiver_used_at: dt.datetime | None = None


@dataclass(frozen=True, kw_only=True)
class User:
    id: str
    # Pre-separation accounts always remain regular website/app accounts.
    account_type: Literal["regular", "club"] = "regular"
    display_name: str
    # Filled from the login provider when it shares them (Google shares name,
    # email and profile picture). Defaults to empty so older data files load.
    email: str = ""
    picture_url: str = ""
    # The language the user chose (a code from i18n.LOCALE_CODES); empty means none
    # chosen, so each request's Accept-Language decides. Defaults to empty so older data
    # files load.
    locale: str = ""
    # The portal theme the user chose (a key from daily_seed.THEME_KEYS is not
    # required — see service.THEME_KEYS); empty means the default theme.
    # Defaults to empty so older data files load.
    theme: str = ""
    blocked_user_ids: frozenset[str] = frozenset()
    block_guests: bool = False
    guest_block_prompt_seen: bool = False
    trusted_reporter: bool | None = None
    notifications_enabled: bool = True
    message_previews_enabled: bool = True
    # Missing means undecided. A fresh grant identifies queued reports made
    # before a withdrawal, even after automatic reporting is enabled again.
    sharing_consents: dict[str, str] = field(default_factory=dict)
    notification_prompt_seen: bool = False
    notification_reminder_after_ms: int = 0
    deletion_requested_at: dt.datetime | None = None
    deletion_scheduled_at: dt.datetime | None = None
    deletion_started_at: dt.datetime | None = None
    # Newest first, at most 100 entries. Lives in the existing user document so
    # reading the inbox never needs a collection scan or a new Firestore index.
    notifications: tuple[UserNotification, ...] = ()
    # Server-generated credential. Return only during signup or authenticated account flows.
    password: str
    # Expiring browser recovery digests. Only the browser holds the random token.
    browser_sessions: dict[str, int] = field(default_factory=dict, repr=False)
    # Defaults to empty so data files written before linked accounts existed still load.
    linked_accounts: tuple[LinkedAccount, ...] = ()
    # Set when this account was merged into another one. A replaced user is
    # never deleted (so old credentials keep authenticating), but every use of
    # it resolves to the surviving user. A replaced user holds no matches,
    # seats, moves, or linked accounts. Defaults to None so older data
    # files still load.
    replaced_by_user_id: str | None = None
    # The ids of every user this account replaced, oldest first. Merges always
    # flatten: when this user absorbs S, everyone S had replaced is repointed
    # directly at this user, so there are never replacement chains. Defaults to
    # empty so older data files still load.
    replaced_user_ids: tuple[str, ...] = ()
    # The first valid inviter from a chat or match link. This may name an
    # account that later merged into another account.
    # Defaults to None so older data files still load.
    invited_by_user_id: str | None = None
    # The match invite (Invite.token) the account was created through, if any, so
    # the invite can tell sign-ups from existing users. Defaults to None so older
    # data files load.
    invited_via_invite_token: str | None = None
    # Recruitment source (chat or match), and the match ID for match links.
    invite_source: int | None = None
    invited_via_match_id: str | None = None
    # Games the user saved to their library, most recently saved last. Defaults to
    # empty so older data files load.
    saved_game_ids: tuple[str, ...] = ()
    # First verified visit per promoted edition. Retained after withdrawal so
    # the Facebook campaign can only waive one entry fee per account.
    tournament_campaign_visits: dict[str, TournamentCampaignVisit] = field(default_factory=dict)
    # Recently played games, most recent first, with each game appearing once.
    # Defaults to empty so older account records load unchanged.
    recent_game_ids: tuple[str, ...] = ()
    recent_games_backfilled: bool = False
    # None until the account's historical match headers have been counted.
    started_game_counts: dict[str, int] | None = None
    user_code: str = ""
    friend_ids: frozenset[str] = frozenset()
    badge_dates: dict[str, str] = field(default_factory=dict)
    last_challenge: tuple[str, int, dt.datetime] | None = None
    created_game_ids: tuple[str, ...] = ()
    showcased_badges: tuple[str, ...] = ()
    # Existing field stores opponents without a known friend relationship.
    previous_opponent_ids: frozenset[str] = frozenset()
    # Random peers who have since been added to Friends, or met in a waiting
    # room. Ordinary random opponents already live in previous_opponent_ids.
    restricted_chat_ids: frozenset[str] = frozenset()
    chat_consent_ids: frozenset[str] = frozenset()
    opponent_groups_backfilled: bool = False
    token_balance: int = 0
    # Monotonic since rollout. Spending and account transfers never advance
    # this cursor, so a device can catch up on prizes awarded in its absence.
    token_credit_total: int = 0
    game_ratings: dict[str, int] = field(default_factory=dict)
    # Rated multiplayer matches finished per game; the first few are placement
    # matches before the player appears on that game's leaderboard.
    game_rated_counts: dict[str, int] = field(default_factory=dict)
    # Daily mission progress and streak (see engagement.py). Defaults to empty so
    # older accounts load.
    daily: dict[str, JsonValue] = field(default_factory=dict)
    # Awarded only after a successful Google, phone or email login. Persisted
    # separately from the balance so spending tokens cannot reset eligibility.
    # Older accounts receive the bonus on their next verified login.
    verified_login_bonus_granted: bool = False
    # None distinguishes legacy 1,000-token bonuses from the current reward
    # programme. Spending tokens never reduces this lifetime issued total.
    free_tokens_granted: int | None = None
    # UTC calendar day of the most recent verified-login reward.
    last_token_grant_day: str | None = None
    # Core rewards (see core_rewards): the current play streak, counted in
    # America/New_York calendar days and updated lazily when a match
    # finishes. Defaults so older data files load.
    streak_count: int = 0
    streak_last_play_day: str | None = None
    streak_best: int = 0
    # Store v1 items the user bought (core_rewards.STORE_CATALOG ids),
    # oldest first. Distinct from the cosmetics store ids above.
    owned_store_item_ids: tuple[str, ...] = ()
    # Reward tokens earned while minting was not allowed (guest account, or
    # a staked match). They are minted, once, when the account verifies.
    unminted_reward_tokens: int = 0
    # The store cosmetics (see cosmetics.py) the user has bought, oldest first.
    # Defaults to empty so older data files load.
    owned_cosmetic_ids: tuple[str, ...] = ()
    # Durable once-only claims; old users start with no collection claims.
    claimed_cosmetic_collection_ids: tuple[str, ...] = ()
    # The cosmetics the user is wearing: at most one per kind. Defaults to empty so
    # older data files load.
    equipped_cosmetic_ids: tuple[str, ...] = ()
    created_at: dt.datetime
    updated_at: dt.datetime

    def __post_init__(self) -> None:
        # Older phone logins could copy the verified number into the public
        # name. Protect those profiles on load, even before their next login.
        if self.display_name.startswith("+") and any(
            link.kind == "phone" and link.identifier == self.display_name for link in self.linked_accounts
        ):
            object.__setattr__(self, "display_name", "Player")

    @property
    def is_tester(self) -> bool:
        # The server-issued review identity marks existing and future testers.
        return any(account.kind == "review" for account in self.linked_accounts)

    def has_random_history(self, other: "User") -> bool:
        def met_randomly(owner, peer):
            ids = (peer.id, *peer.replaced_user_ids)
            return (not owner.previous_opponent_ids.isdisjoint(ids)
                    or not owner.restricted_chat_ids.isdisjoint(ids))

        return self.id != other.id and (met_randomly(self, other) or met_randomly(other, self))

    def has_mutual_chat_consent(self, other: "User") -> bool:
        return other.id in self.chat_consent_ids and self.id in other.chat_consent_ids

    def has_individual_block(self, other: "User") -> bool:
        return bool(self.blocked_user_ids.intersection((other.id, *other.replaced_user_ids)))

    def blocks(self, other: "User") -> bool:
        return self.id != other.id and (
            self.has_individual_block(other) or (self.block_guests and not other.linked_accounts)
        )

    def has_block_with(self, other: "User") -> bool:
        return self.account_type != other.account_type or self.blocks(other) or other.blocks(self)


@dataclass(frozen=True, kw_only=True)
class ExperimentVariant:
    id: str
    name: str
    key: str
    budget_usd: float | None = None
    spend_usd: float = 0.0


@dataclass(frozen=True, kw_only=True)
class Experiment:
    id: str
    name: str
    kind: ExperimentKind
    active: bool
    variants: tuple[ExperimentVariant, ...]
    created_at: dt.datetime
    updated_at: dt.datetime


@dataclass(frozen=True, kw_only=True)
class ExperimentAssignment:
    user_id: str
    experiment_id: str
    variant_id: str
    assigned_at: dt.datetime


@dataclass(frozen=True, kw_only=True)
class ExperimentEvent:
    id: str
    experiment_id: str
    variant_id: str
    kind: ExperimentEventKind
    user_id: str | None
    occurred_at: dt.datetime
    match_id: str | None = None
    count: int = 1


@dataclass(frozen=True, kw_only=True)
class GameRules:
    """The parts of a game that the server enforces during a match."""

    allowed_player_counts: tuple[int, ...]
    allows_leave_mid_match: bool
    allows_join_mid_match: bool
    supported_match_kinds: tuple[MatchKind, ...] | None = None

    def supports_match_kind(self, kind: MatchKind) -> bool:
        return self.supported_match_kinds is None or kind in self.supported_match_kinds

    @property
    def community_player_counts(self) -> tuple[int, ...]:
        """Supported community tables, with the default table first."""
        return tuple(sorted(
            count for count in self.allowed_player_counts
            if self.supports_match_kind("pass_and_play" if count == 1 else "multiplayer")
        ))

    @property
    def max_players(self) -> int:
        return max(self.allowed_player_counts)


@dataclass(frozen=True, kw_only=True)
class Game:
    """One playable version of a platform-owned game."""

    id: str
    # Starts at 1 and increases when the playable package changes.
    version: int
    name: str
    description: str
    rules: GameRules
    alternative_names: tuple[str, ...] = ()
    hidden_alternative_names: tuple[str, ...] = ()
    category: str | None = None
    popularity_score: float | None = None
    match_display: dict[str, JsonValue] | None = None
    home_category_while_new: bool | None = None
    all_state_public: bool = False
    # None uses the existing default for this version's state visibility.
    pass_and_play_handoff: bool | None = None
    # The game's client code (the innerHTML of its sandboxed iframe). The server never
    # executes it.
    code: str
    # The game's server code (docs/server-side-game-api.md): plain
    # JavaScript the server runs in QuickJS to decide states, moves and
    # payouts. Every game has it — the server runs every game's logic.
    # The field stays optional so older data files load.
    server_code: str | None = None
    # The import package POST /games stored with the game (translations, the
    # rules/UI text, tutorial, images, unit tests). Games
    # created before the Builder deletion carry the old builder workflow
    # instead; it is converted to this shape on load (see below).
    import_package: dict[str, JsonValue] | None = None
    # Draft 2020-12 schemas for the server-owned state, move, and player view.
    # None only on old records awaiting backfill.
    game_schemas: dict[str, JsonValue] | None = None
    created_at: dt.datetime
    updated_at: dt.datetime
    # Applies to the whole game, so it is set on every version read back from the store
    # once the game is deleted. Deleted games are kept because matches may use them.
    deleted: bool = False
    # Permanent public identifier allocated once for the whole game.
    game_code: str | None = None
    # Private Build attribution, shared across playable versions.
    creator_user_id: str | None = None
    # Current game-wide visibility, applied to every version read from the store.
    published: bool = True
    # Immutable first publication time of this playable version.
    version_published_at: dt.datetime | None = None

    @property
    def public_rules_state(self) -> bool:
        from game_platform.public_game_state import uses_public_rules_state

        return uses_public_rules_state(
            self.all_state_public, self.server_code,
            verified=(self.import_package or {}).get("public_rules_state") is True,
        )

    @property
    def is_declarative(self) -> bool:
        """Whether this stored version has the portable presentation contract."""
        return isinstance((self.import_package or {}).get("declarative_ui"), dict)

    @property
    def cover_digest(self) -> str | None:
        if not self.is_declarative:
            return None
        package = self.import_package or {}
        # Carousel projections retain only the digest, keeping SVGs out of the
        # shared catalog cache while still identifying the current cover.
        digest = package.get("cover_digest")
        if isinstance(digest, str):
            return digest
        images = package.get("images")
        if isinstance(images, list) and images and isinstance(images[0], dict):
            svg = images[0].get("svg")
            if isinstance(svg, str) and svg:
                return hashlib.sha256(svg.encode()).hexdigest()
        return None


def without_game_credentials(package: dict[str, Any]) -> dict[str, Any]:
    """Discard retired credentials when reading or rewriting old games."""
    retired = {"game_addition_request_id_and_secret", "game_addition_request_secret_hash"}
    if not retired.intersection(package):
        return package
    return {key: value for key, value in package.items() if key not in retired}


def import_package_from_legacy_workflow(workflow: dict[str, Any]) -> dict[str, Any]:
    """The import package for a game whose stored record still carries the old
    builder workflow (games imported before the Builder deletion). The workflow
    wrapped the same data in per-step artifacts; only the durable parts survive:
    translations, rules/UI text, tutorial, images and
    unit tests. Job, approval, history and conversation state are dropped.
    Applied at Game materialization in QueryStore._decode; a converted record
    is serialized with import_package (and without builder_workflow) on its
    next save. The JSON file store does not convert: its data files never
    carried workflows in practice."""
    artifacts = workflow.get("artifacts") or {}

    def value(step: str) -> dict[str, Any]:
        step_value = (artifacts.get(step) or {}).get("value")
        return step_value if isinstance(step_value, dict) else {}

    logic = value("logic")
    ui = value("ui")
    tutorial = value("tutorial")
    images = value("images")
    return {
        "translations": workflow.get("translations") or {},
        "rules_text": logic.get("text", ""),
        "ui_text": ui.get("text", ""),
        "tutorial": {"text": tutorial.get("text", ""), "html": tutorial.get("html", "")},
        "images": images.get("images", []) if isinstance(images, dict) else [],
        "unit_tests": value("tests"),
    }


@dataclass(frozen=True, kw_only=True)
class GameVersionError:
    """A failure of a game's server code (v2 Game API), recorded on the game
    version whose code failed so its author can find and fix it. Illegal moves
    (InvalidMove) are not recorded: they are the player's fault, not a bug."""

    id: str
    game_id: str
    game_version: int
    # The game function that was running ("newMatch", "applyMove", ...).
    function: str
    message: str
    created_at: dt.datetime


@dataclass(frozen=True, kw_only=True)
class Translation:
    """One text translated into one language, remembered so that the same text is never
    translated (and paid for) twice, whichever game or version it appears in. The key is
    the language and the hash of the source text (see translation.py)."""

    locale: str
    # sha256 of the source text, as translation.text_hash makes it.
    source_hash: str
    # The source text itself, so a reviewer can see what a translation is of.
    source: str
    text: str
    # "google" for a machine translation, "manual" for one an administrator wrote.
    provider: str
    created_at: dt.datetime
    # True once a person has looked at it (every manual one is).
    reviewed: bool = False


@dataclass(frozen=True, kw_only=True)
class GameTestSeeds:
    """The random-walk test seeds that failed for a game, replayed first on
    the next test run as regression seeds (v2 Game API, see game_testing.py)."""

    game_id: str
    seeds: tuple[int, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Seat:
    player_index: int
    kind: SeatKind
    # Pass-and-play guests and unclaimed random-opponent seats have no account.
    # Their identity in the rules comes from logic_player_id.
    user_id: str | None
    # Account ownership can change on merge; a game's opaque state may still
    # contain the original player ID. Keep that game identity stable.
    logic_player_id: str | None = None
    # Preserve the seat's index/identity after leaving; no bot takes it over.
    active: bool = True


@dataclass(frozen=True, kw_only=True)
class Move:
    move_number: int
    player_index: int
    made_by_user_id: str
    created_at: dt.datetime
    new_state: JsonValue
    # The seats that may make the next move; [None] ends the match.
    next_turn_player_indices: frozenset[int] | None
    # The game-defined move the player sent (the server computed
    # [new_state] from it by running the game's server code), and the id
    # of the player who moved ("computer-1", a user id, ...). Both
    # default to None so older data files load unchanged.
    move: JsonValue = None
    player_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class SeatTimeout:
    """A human seat in a speed match whose time to move ran out."""

    player_index: int
    user_id: str
    at: dt.datetime


@dataclass(frozen=True, kw_only=True)
class MatchReaction:
    """One transient in-match reaction. Reactions are never stored in match
    history: the platform keeps them in memory only, and only for a few
    seconds, so the other players' match poll can pick them up. The emote
    is one of REACTION_EMOTES: the site's puppy character in an expression
    the client draws as SVG."""

    id: str
    match_id: str
    sender_user_id: str
    sender_name: str
    emote: str
    created_at: dt.datetime


@dataclass(frozen=True, kw_only=True)
class Match:
    id: str
    game_id: str
    owner_user_id: str
    # The game version the match was created with. Its rules (and code) apply for the
    # whole match, even if the game is later updated or deleted.
    game_version: int
    status: MatchStatus
    seats: tuple[Seat, ...]
    state: JsonValue
    # The seats that may move now; [None] when the match isn't ongoing.
    turn_of_player_indices: frozenset[int] | None
    end_reason: EndReason | None
    moves: tuple[Move, ...]
    # Non-owners who "deleted" this match after it ended; it is excluded from their
    # match list only.
    hidden_for_user_ids: frozenset[str]
    created_at: dt.datetime
    updated_at: dt.datetime
    # The match created as a replay of this match, if any.
    rematch_match_id: str | None = None
    # Permanent URL code shared by players and spectators.
    invite_code: str | None = None

    # None turn means this legacy match has no recorded starting snapshot.
    initial_state: JsonValue = None
    initial_turn_player_indices: frozenset[int] | None = None
    bet_per_player: int = 0
    token_pot: int = 0
    token_payouts: dict[int, int] | None = None
    # Rules-reported outcome with stable seat indices for winners.
    outcome: dict[str, JsonValue] | None = None
    # Speed matches: the seconds each human seat with the turn has to move (60, 180
    # or 600); None for a regular match, which has no clock. Defaults so older data
    # files load.
    turn_seconds: int | None = None
    # When the current turn's clock started: the start, every accepted move, a
    # timeout takeover, or a person taking a seat that has the turn. Only set in
    # speed matches.
    turn_started_at: dt.datetime | None = None
    # Variant clock settings for friend matches and their rematches.
    timing: MatchTiming | None = None
    ready_by: dt.datetime | None = None
    ready_player_indices: frozenset[int] = frozenset()
    # Time banks hold the balance at the start of each seat's clock.
    time_banks_ms: tuple[int, ...] = ()
    player_turn_starts: Annotated[
        tuple[dt.datetime | None, ...],
        Field(validation_alias=AliasChoices("player_turn_starts", "bank_turn_starts")),
    ] = ()
    increment_seconds: int = 0
    delay_seconds: int = 0
    # Seats that ran out of time, oldest first; their people can still watch.
    timeouts: tuple[SeatTimeout, ...] = ()
    # The secret the server's per-call random seeds are derived from
    # (together with the move number), so a match can be replayed exactly
    # by the server. Server-only: never sent to clients. 0 only on
    # matches created before secret seeds, and older data files.
    seed: int = 0
    # Seed scheme version: 1 = the seed was derived from the match id, so
    # anyone who knew the id could recompute it and predict the match's
    # random outcomes; 2 = a random secret reduced to 32-bit call streams;
    # 3 = a 256-bit secret with separated ChaCha20 streams. Older matches
    # are rekeyed to 3 at their next gameplay move/start (Platform._rekey_seed).
    # Rekeying cannot hide cards already dealt by a legacy stream.
    seed_version: int = 1
    # A pending leave-with-tokens preview (the playerLeft result
    # stored by POST /matches/{id}/maybeLeave): a JSON object with the leaving
    # player's id, their payout, and the state that leaving would produce.
    # Cleared by any move; applied by POST /matches/{id}/playerLeft.
    # The state inside is server-only and is never sent to clients.
    pending_leave: JsonValue = None
    # Users the owner removed from the waiting room; they can't join this match
    # again (so they can't keep taking a seat to block its start).
    removed_user_ids: frozenset[str] = frozenset()
    # A rematch: the original match's players. While it waits, a seat is held for
    # each of them who hasn't joined yet, so a stranger can't take it.
    reserved_for_user_ids: frozenset[str] = frozenset()
    # Seat order for a paid rematch once all original players have accepted.
    rematch_player_order: tuple[str, ...] = ()
    # Direct invitations awaiting a player's acceptance.
    invited_opponent_ids: frozenset[str] = frozenset()
    # None is accepted only for pre-migration records. All newly written matches
    # declare their kind.
    match_kind: MatchKind | None = None
    # A host-selected seat limit for multiplayer. Legacy lobbies use the
    # pinned game's maximum when no limit was saved.
    target_player_count: int | None = None
    # Lower rating bound used to match players in a random-opponent lobby.
    matchmaking_elo_floor: int | None = None
    tester_matchmaking: bool = False
    # Community seats belong to a stable bucket of accounts, with no roster or host.
    community_match: bool = False
    club_id: str | None = None
    tournament_id: str | None = None
    tournament_bots: bool = False
    cloud_revision: int = 0
    # Owner-only, portable save for the two single-account modes. It contains
    # the local rules state and full replay, including turns made while offline.
    single_player_state: dict[str, JsonValue] | None = None
    # Query-store encoding only; never included in API responses. Keeping the
    # encoding separate prevents game-defined dictionaries being mistaken for it.
    single_player_state_compressed: str | None = None

    @property
    def vacant_random_seats(self) -> tuple[Seat, ...]:
        if self.matchmaking_elo_floor is None:
            return ()
        return tuple(seat for seat in self.seats
                     if seat.kind == "human" and seat.user_id is None and seat.logic_player_id is not None)

    @property
    def random_join_seat(self) -> Seat | None:
        if self.status != "ongoing" or not self.turn_of_player_indices:
            return None
        vacancies = self.vacant_random_seats
        if len(self.turn_of_player_indices) > 1:
            return next(iter(vacancies), None)
        return next((seat for seat in vacancies if seat.player_index in self.turn_of_player_indices), None)

    @property
    def matchmaking_paused(self) -> bool:
        return bool(self.vacant_random_seats and len(self.turn_of_player_indices or ()) > 1)

    @property
    def effective_match_kind(self) -> MatchKind:
        # A legacy or malformed computer roster must never become public just
        # because it still carries an old multiplayer/default discriminator.
        if self.tournament_bots and self.tournament_id:
            return "multiplayer"
        return "computer" if self.num_computer_opponents else self.match_kind or "multiplayer"

    def held_seats(self) -> int:
        """Seats a waiting rematch holds for original players not yet seated."""
        if self.status != "waiting_for_players":
            return 0
        return len(self.reserved_for_user_ids - set(self.human_user_ids))

    @property
    def awaiting_rematch_confirmation(self) -> bool:
        return bool(self.status == "waiting_for_players"
                    and self.bet_per_player and self.reserved_for_user_ids)

    def bank_deadline(self, player_index: int) -> dt.datetime | None:
        if self.status != "ongoing" or not self.time_banks_ms or not self.player_turn_starts:
            return None
        started = self.player_turn_starts[player_index]
        if started is None:
            return None
        return started + dt.timedelta(
            milliseconds=self.time_banks_ms[player_index], seconds=self.delay_seconds
        )

    def player_turn_deadline(self, player_index: int) -> dt.datetime | None:
        deadline = self.bank_deadline(player_index)
        started = self.player_turn_starts[player_index]
        if started is not None and self.turn_seconds is not None:
            cap = started + dt.timedelta(seconds=self.turn_seconds)
            return min(cap, deadline) if deadline is not None else cap
        return deadline

    @property
    def turn_deadline(self) -> dt.datetime | None:
        """When the human seats with the turn run out of time: only in an ongoing speed
        match where a human has the turn (computers never time out)."""
        if self.status == "ongoing" and self.player_turn_starts:
            return min((deadline for i in self.turn_of_player_indices or ()
                        if self.seats[i].kind == "human" and self.seats[i].active
                        and (deadline := self.player_turn_deadline(i)) is not None), default=None)
        if (
            self.turn_seconds is None
            or self.turn_started_at is None
            or self.status != "ongoing"
            or self.turn_of_player_indices is None
            or not any(
                seat.kind == "human" and seat.player_index in self.turn_of_player_indices
                for seat in self.seats
            )
        ):
            return None
        return self.turn_started_at + dt.timedelta(seconds=self.turn_seconds)

    def seat_of(self, user_id: str) -> Seat | None:
        return next((seat for seat in self.seats if seat.user_id == user_id), None)

    def community_seat_of(self, user_id: str | None) -> Seat | None:
        if not self.community_match or not user_id:
            return None
        digest = hashlib.sha256(f"{user_id}:{self.game_id}".encode()).digest()
        return self.seats[int.from_bytes(digest, "big") % len(self.seats)]

    def player_id_of(self, seat: Seat) -> str:
        """The v2 player id of a seat: a human's user id, or "computer-N" for
        the Nth computer seat (counting from 1, in seat order)."""
        if seat.logic_player_id is not None:
            return seat.logic_player_id
        if seat.kind == "human":
            assert seat.user_id is not None
            return seat.logic_player_id or seat.user_id
        computers = [s for s in self.seats if s.kind == "computer"]
        return f"computer-{computers.index(seat) + 1}"

    def seat_of_player_id(self, player_id: str) -> Seat | None:
        """The seat with the given v2 player id (see [player_id_of])."""
        return next(
            (seat for seat in self.seats if self.player_id_of(seat) == player_id),
            None,
        )

    @property
    def human_user_ids(self) -> tuple[str, ...]:
        return tuple(seat.user_id for seat in self.seats if seat.user_id is not None)

    @property
    def active_human_user_ids(self) -> tuple[str, ...]:
        return tuple(s.user_id for s in self.seats if s.kind == "human" and s.active and s.user_id is not None)

    @property
    def num_computer_opponents(self) -> int:
        return sum(1 for seat in self.seats if seat.kind == "computer")

    def involves(self, user_id: str) -> bool:
        if self.effective_match_kind != "multiplayer":
            return user_id == self.owner_user_id
        # Someone whose seat a computer took over after a timeout stays a viewer.
        return (
            user_id == self.owner_user_id
            or self.seat_of(user_id) is not None
            or any(timeout.user_id == user_id for timeout in self.timeouts)
        )


@dataclass(frozen=True, kw_only=True)
class InviteAcceptance:
    """Someone who opened an invite link and took a seat (or signed up) with it."""

    user_id: str
    accepted_at: dt.datetime
    # True when the account was created through this invite (a referral sign-up).
    signed_up: bool = False


@dataclass(frozen=True, kw_only=True)
class Invite:
    """A match's active URL code, with legacy referral metadata."""

    token: str
    match_id: str
    created_by_user_id: str
    recipient_user_id: str | None = None
    created_at: dt.datetime
    # None means no expiry.
    expires_at: dt.datetime | None = None
    # None means unlimited.
    max_uses: int | None = None
    revoked: bool = False
    # Who used the invite, oldest first; the referral record.
    acceptances: tuple[InviteAcceptance, ...] = ()
    # Permanent identity of this allocation, also used by historical records from before codes became permanent.
    allocation_id: str = ""
    # How many times the link was opened (GET /invites/{token}), whether or not
    # anyone joined; the top of the referral funnel.
    views: int = 0


# Feedback is a bug (in a game or the platform), a suggestion or feature request, or a
# problem: problematic content, like a bad game or a bad user.
FeedbackKind = Literal["bug", "suggestion", "problem"]
# "platform" is the website itself, with no target id.
FeedbackTargetType = Literal["user", "game", "match", "platform"]
# "open" until an admin (or, later, an agent) looks at it.
FeedbackStatus = Literal["open", "reviewed", "dismissed"]


@dataclass(frozen=True, kw_only=True)
class Feedback:
    """Someone's feedback on a user, a game, a match or the platform, in their own words.
    Private: only admins see feedback, and nobody is ever told who sent it."""

    id: str
    reporter_user_id: str
    target_type: FeedbackTargetType
    # Empty for the platform.
    target_id: str
    # Feedback saved before kinds existed was always a report of a problem.
    kind: FeedbackKind = "problem"
    # What it's about, in the sender's words (5 to 1000 characters, trimmed).
    text: str
    created_at: dt.datetime
    # Sending feedback of the same kind on the same target within 24 hours replaces
    # the text.
    updated_at: dt.datetime
    status: FeedbackStatus = "open"
    # The target's and the sender's names when it was sent, so the admin listing
    # doesn't look up every user and game.
    target_name: str = ""
    reporter_name: str = ""
    # When it was sent: a game's version; a match's game_id, game_version and
    # move_count; and the page it came from (as the website sent it).
    context: dict[str, str | int] = field(default_factory=dict)
    # Who last changed the status, and when (empty until an admin does).
    status_changed_by: str = ""
    status_changed_at: dt.datetime | None = None


@dataclass(frozen=True, kw_only=True)
class WebPushSubscription:
    """A browser's web push subscription, bound to a user.

    The endpoint and keys are the browser's push credentials: anyone holding them
    can send pushes to that browser, so they're kept as carefully as passwords.
    """

    id: str
    user_id: str
    # The push service's URL for this browser. Unique: one browser profile has one
    # endpoint, whoever is logged into it.
    endpoint: str
    delivery: Literal["webpush", "expo"] = "webpush"
    platform: Literal["android", "ios"] | None = None
    # The browser's P-256 public key and auth secret (base64url), used to encrypt
    # payloads for this subscription (RFC 8291).
    p256dh: str
    auth: str
    # When the browser says the subscription lapses; None means it didn't say.
    expiration_time: dt.datetime | None = None
    created_at: dt.datetime
    updated_at: dt.datetime
