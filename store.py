"""Persistence for the game platform.

[Store] is the interface the service depends on; [InMemoryStore] keeps everything in
Python memory. A database-backed implementation can replace it later without touching
the service or the HTTP layer.
"""

import copy
import datetime as dt
import hashlib
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from game_platform import leaderboards, live_updates
from game_platform.game_codes import choose_game_code
from game_platform.models import (
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    Game,
    GameVote,
    GameVoteTotals,
    PlayerStats,
    DailyChallengeProgress,
    DailySeedAttempt,
    DailySeedDay,
    DailySeedResult,
    DailySeedStreak,
    GameTestSeeds,
    Translation,
    GameVersionError,
    Invite,
    LinkedAccountKind,
    Match,
    Feedback,
    User,
    TokenMovement,
    WebPushSubscription,
)
from game_platform.paging import Page, decode_cursor, encode_cursor, page_size


ANALYTICS_KINDS = frozenset({"recruitment_nodes", "invite_history", "funnel_events", "web_funnel",
                             "puzzle_books", "puzzle_positions", "clubs", "club_accounts", "club_seasons"})


def analytics_query(kind, filters=()):
    if kind not in ANALYTICS_KINDS:
        raise ValueError("unsupported analytics collection")
    if any(len(condition) != 3 or condition[1] != "==" for condition in filters):
        raise ValueError("analytics filters require equality conditions")


def analytics_row(kind, identity, row):
    analytics_query(kind)
    if not isinstance(identity, str) or not identity or not isinstance(row, dict):
        raise ValueError("analytics records require an ID and object")
    if row.get("id", identity) != identity:
        raise ValueError("analytics record ID differs from its key")
    return copy.deepcopy({**row, "id": identity})


def record_match_deletion(store, match):
    if match is None or match.effective_match_kind != "multiplayer":
        return
    from game_platform.conversion_funnel import record_event
    now = dt.datetime.now(dt.UTC)
    fields = {"match_id": match.id, "owner_user_id": match.owner_user_id,
              "participant_user_ids": list(match.human_user_ids)}
    if match.status != "waiting_for_players" and match.state is not None:
        record_event(store, "match_started", identity="started:" + match.id,
                     at=match.created_at, recovered_on_delete=True, **fields)
    record_event(store, "match_deleted", identity="deleted-match:" + match.id, at=now, **fields)


class Store(Protocol):
    def get_analytics(self, kind, identity) -> dict[str, Any] | None: ...

    def put_analytics(self, kind, identity, row) -> None: ...

    def page_analytics(self, kind, *, filters=(), limit=50, cursor=None, scope=None) -> Page: ...

    def list_analytics(self, kind, *, filters=()) -> list[dict[str, Any]]: ...

    def append_token_movement(self, movement: TokenMovement) -> None:
        """Insert an accounting event; never update or delete an existing row."""
        ...

    def list_token_movements(self, *, limit: int = 100) -> list[TokenMovement]: ...

    def create_bug_report(self, row: dict[str, Any], *, rate_keys: list[str],
                          idempotent: bool = False) -> bool | dict[str, Any]:
        """Save atomically, return an existing receipt on retry, or False for automatic deduplication."""
        ...

    def get_bug_report(self, report_id: str) -> dict[str, Any] | None: ...

    def user_feedback(self, user_id: str) -> list[dict]: ...

    def feedback_events(self, report_id: str, after: int, user_id: str | None, *, approval: bool = False) -> dict | None: ...

    def feedback_attachment(self, report_id: str, message: str, index: int, user_id: str | None, *, approval: bool = False) -> dict | None: ...

    def list_bug_reports(self, *, status: str | None, limit: int, after: str | None = None, mail_stage: str | None = None) -> tuple[list[dict[str, Any]], str | None]: ...

    def set_bug_report_status(self, report_id: str, change: dict[str, Any], *, changed_by: str, now: str) -> dict[str, Any] | None: ...

    def put_game_server_bug(self, row: dict[str, Any]) -> None: ...

    def get_game_server_bug(self, bug_id: str) -> dict[str, Any] | None: ...

    def list_game_server_bugs(
        self, *, examined: bool | None, limit: int, after: str | None = None
    ) -> tuple[list[dict[str, Any]], str | None]: ...

    def examine_game_server_bug(
        self, bug_id: str, review: dict[str, Any]
    ) -> dict[str, Any] | None: ...

    def user_code_is_claimed(self, code: str) -> bool: ...
    def user_id_for_code(self, code: str) -> str | None: ...
    def put_user(self, user: User) -> None: ...

    def get_user(self, user_id: str) -> User | None: ...

    def get_user_by_linked_account(
        self, kind: LinkedAccountKind, identifier: str
    ) -> User | None: ...

    def list_users(self) -> list[User]: ...

    def delete_user(self, user_id: str) -> None:
        """Removes a user. Callers move the user's data elsewhere first."""
        ...

    def add_game_version(
        self, game: Game, *, assign_code: bool = False, requested_game_code: str | None = None,
    ) -> Game:
        """Store a new version. Submission can reserve a permanent code in the same operation."""
        ...

    def ensure_game_codes(self) -> int: ...

    def game_id_by_code(self, code: str) -> str | None: ...

    def put_game_version(self, game: Game) -> None:
        """Replaces an existing game version in place, also updating the catalog
        if this is the latest version."""
        ...

    def get_game(self, game_id: str) -> Game | None:
        """The latest version of a game, including deleted games."""
        ...

    def get_game_version(self, game_id: str, version: int) -> Game | None:
        """A specific version of a game, including deleted games."""
        ...

    def list_games(self, *, include_unpublished: bool = False) -> list[Game]:
        """Latest versions of games that weren't deleted, oldest game first."""
        ...

    def set_game_published(self, game_id: str, published: bool) -> None: ...

    def delete_game(self, game_id: str) -> None:
        """Marks the game deleted and hides it from [list_games]. Its versions are kept,
        since matches may still use them."""
        ...

    def delete_game_version(self, game_id: str, version: int, *, allow_latest: bool = False) -> None:
        """Deletes one version of a game, permanently. Refuses (ValueError) when the
        version does not exist, when it is the game's latest version unless
        [allow_latest] is set, and when any match still pins that (game_id,
        version) — callers must delete those matches first. A deleted version's
        number is never reused: later versions keep their numbers."""
        ...

    def put_match(self, match: Match) -> None: ...

    def get_match(self, match_id: str) -> Match | None: ...

    def get_community_match(self, game_id: str, player_count: int) -> Match | None: ...

    def get_random_lobby(self, game_id: str, player_count: int, elo_floor: int, *, caller_id: str, tester: bool = False) -> Match | None: ...
    def get_random_opening_for_user(self, user_id: str, game_id: str, player_count: int) -> Match | None: ...

    def list_matches_involving(self, user_id: str) -> list[Match]:
        """Matches that [user_id] owns or holds a seat in, oldest first."""
        ...

    def list_matches_for_game(self, game_id: str) -> list[Match]:
        """Matches played with [game_id], oldest first."""
        ...

    def delete_match(self, match_id: str) -> None: ...

    def list_all_game_versions(self) -> list[Game]:
        """Every version of every game, including deleted games."""
        ...

    def list_all_matches(self) -> list[Match]: ...

    def put_push_subscription(self, subscription: WebPushSubscription) -> None: ...

    def get_push_subscription(self, subscription_id: str) -> WebPushSubscription | None: ...

    def get_push_subscription_by_endpoint(self, endpoint: str) -> WebPushSubscription | None: ...

    def list_push_subscriptions(self, *, user_id: str) -> list[WebPushSubscription]: ...

    def delete_push_subscription(self, subscription_id: str) -> None: ...

    def delete_push_subscription_by_endpoint(self, endpoint: str) -> None: ...

    def add_game_version_error(self, error: GameVersionError) -> None:
        """Records a server-code failure on a game version (v2 Game API)."""
        ...

    def list_game_version_errors(
        self, *, game_id: str, version: int
    ) -> list[GameVersionError]:
        """The recorded server-code failures of one game version, oldest first."""
        ...

    def put_game_test_seeds(self, record: GameTestSeeds) -> None:
        """Stores the failed random-walk test seeds of a game."""
        ...

    def get_game_test_seeds(self, game_id: str) -> GameTestSeeds | None: ...

    def get_translations(
        self, locale: str, source_hashes: Sequence[str]
    ) -> dict[str, Translation]:
        """The remembered translations into [locale] of the texts with these hashes,
        by hash. Texts never translated are missing."""
        ...

    def put_translations(self, translations: Sequence[Translation]) -> None:
        """Remembers translations, replacing any for the same language and text."""
        ...

    def delete_translation(self, locale: str, source_hash: str) -> None: ...

    def list_translations(self, locale: str | None = None) -> list[Translation]:
        """Every remembered translation, optionally of one language, oldest first."""
        ...

    def list_game_test_seeds(self) -> list[GameTestSeeds]: ...

    def put_daily_seed_day(self, record: DailySeedDay) -> None:
        """Stores (or replaces) one day's Daily Seed challenge."""
        ...

    def get_daily_seed_day(self, date: str) -> DailySeedDay | None: ...

    def list_daily_seed_days(self) -> list[DailySeedDay]:
        """Every Daily Seed day, oldest first."""
        ...

    def put_daily_seed_attempt(self, record: DailySeedAttempt) -> None:
        """Stores (or replaces) a reserved Daily Seed attempt, by match id."""
        ...

    def get_daily_seed_attempt(self, match_id: str) -> DailySeedAttempt | None: ...

    def get_daily_seed_attempt_by_user_day(
        self, user_id: str, date: str
    ) -> DailySeedAttempt | None: ...

    def put_daily_seed_result(self, record: DailySeedResult) -> None:
        """Stores (or replaces) a verified Daily Seed result, by day + user."""
        ...

    def get_daily_seed_result(
        self, date: str, user_id: str
    ) -> DailySeedResult | None: ...

    def list_daily_seed_results(self, date: str) -> list[DailySeedResult]:
        """Every verified result of one day, oldest first."""
        ...

    def put_daily_seed_streak(self, record: DailySeedStreak) -> None: ...

    def get_daily_seed_streak(self, user_id: str) -> DailySeedStreak | None: ...

    def put_invite(self, invite: Invite) -> None: ...

    def get_invite(self, token: str) -> Invite | None: ...

    def list_invites(
        self, *, created_by_user_id: str | None = None, match_id: str | None = None
    ) -> list[Invite]:
        """Invites matching every given filter, oldest first."""
        ...

    def delete_invite(self, token: str) -> None: ...

    def put_experiment(self, experiment: Experiment) -> None: ...

    def list_experiments(self) -> list[Experiment]: ...

    def put_experiment_assignment(self, assignment: ExperimentAssignment) -> None: ...

    def get_experiment_assignment(
        self, *, user_id: str, experiment_id: str
    ) -> ExperimentAssignment | None: ...

    def list_experiment_assignments(self) -> list[ExperimentAssignment]: ...

    def delete_experiment_assignment(
        self, *, user_id: str, experiment_id: str
    ) -> None: ...

    def put_experiment_event(self, event: ExperimentEvent) -> None: ...

    def list_experiment_events(self) -> list[ExperimentEvent]: ...

    def delete_experiment_event(self, event_id: str) -> None: ...

    def get_weekly_players(self, game_id: str) -> dict:
        """A game's recent players by day (see engagement.add_player)."""
        ...

    def put_weekly_players(self, game_id: str, days: dict) -> None: ...

    def list_weekly_players(self) -> dict[str, dict]: ...

    def get_leaderboard(self, game_id: str) -> list[dict]:
        """A game's ranked players, best first (see engagement.ranked)."""
        ...

    def put_leaderboard(self, game_id: str, entries: list[dict]) -> None: ...

    def get_game_vote(self, game_id: str, user_id: str) -> tuple[GameVote | None, GameVoteTotals]:
        """[user_id]'s vote for [game_id] (None if they haven't voted) and the game's
        totals, in one read."""
        ...

    def put_game_vote(self, vote: GameVote, totals: GameVoteTotals, *, replaces_user_id: str | None = None) -> None:
        """Saves a vote and its game's new totals together."""
        ...

    def game_vote_totals(self, game_ids: list[str]) -> dict[str, GameVoteTotals]:
        """The totals of the games that have votes, in one read."""
        ...

    def list_game_vote_totals(self) -> list[GameVoteTotals]: ...

    def list_user_game_votes(self, user_id: str) -> list[GameVote]: ...

    def list_game_votes(self, game_id: str) -> list[GameVote]: ...
    def put_player_stats(self, stats: PlayerStats) -> None: ...

    def get_player_stats(self, user_id: str) -> PlayerStats | None: ...

    def list_player_stats(self, *, limit: int = 100, period: str = "all", start: str = "",
                          metric: str = "wins", after: str = "") -> list[PlayerStats]: ...

    def referred_user_ids(self, user_id: str) -> set[str]: ...

    def put_daily_challenge_progress(self, progress: DailyChallengeProgress) -> None: ...

    def get_daily_challenge_progress(self, progress_id: str) -> DailyChallengeProgress | None: ...

    def list_daily_challenge_progress(self, *, user_id: str, day: str) -> list[DailyChallengeProgress]: ...

    def get_token_movement(self, movement_id: str) -> TokenMovement | None: ...

    def put_feedback(self, feedback: Feedback) -> None: ...

    def get_feedback(self, feedback_id: str) -> Feedback | None: ...

    def list_feedback(self) -> list[Feedback]: ...

    def list_recent_feedback(
        self, reporter_user_id: str, *, since: dt.datetime, until: dt.datetime
    ) -> list[Feedback]:
        """[reporter_user_id]'s feedback created from [since] through [until]."""
        ...


def transfer_game_vote(store: Store, source: GameVote, survivor: User) -> None:
    """Move a vote once. When both accounts voted, retain the latest choice and its comment."""
    existing, totals = store.get_game_vote(source.game_id, survivor.id)
    kept = source
    if existing is not None:
        kept = max((existing, source), key=lambda vote: vote.updated_at)
        dropped = source if kept is existing else existing
        totals = replace(totals, up=totals.up - (dropped.vote == "up"),
                         down=totals.down - (dropped.vote == "down"))
    store.put_game_vote(replace(kept, user_id=survivor.id, player_name=survivor.display_name),
                        totals, replaces_user_id=source.user_id)


@dataclass(frozen=True, kw_only=True)
class Snapshot:
    """Everything in an [InMemoryStore], e.g. to save it to a file."""

    users: tuple[User, ...]
    # Every version of every game, oldest first, without the [deleted] flag.
    game_versions: tuple[Game, ...]
    deleted_game_ids: tuple[str, ...]
    matches: tuple[Match, ...]
    unpublished_game_ids: tuple[str, ...] = ()
    game_codes: dict[str, str] = field(default_factory=dict)
    # Optional so existing data files load without a migration. The browsers that
    # signed up for web push notifications.
    push_subscriptions: tuple[WebPushSubscription, ...] = ()
    # Optional so existing data files load without a migration. Match invite links,
    # with who used them (referrals).
    invites: tuple[Invite, ...] = ()
    # Optional so existing data files load without a migration. Server-code
    # failures recorded on game versions (v2 Game API).
    game_version_errors: tuple[GameVersionError, ...] = ()
    # Private reproductions and completed reviews, absent from older files.
    game_server_bugs: tuple[dict[str, Any], ...] = ()
    bug_reports: tuple[dict[str, Any], ...] = ()
    bug_report_limits: dict[str, dict[str, Any]] | None = field(default_factory=dict)
    # Optional so existing data files load without a migration. Failed
    # random-walk test seeds per game, replayed as regression seeds.
    game_test_seeds: tuple[GameTestSeeds, ...] = ()
    # Optional so existing data files load without a translation memory.
    translations: tuple[Translation, ...] = ()
    # Optional so existing data files load without an experiment framework.
    experiments: tuple[Experiment, ...] = ()
    experiment_assignments: tuple[ExperimentAssignment, ...] = ()
    experiment_events: tuple[ExperimentEvent, ...] = ()
    # Optional so existing data files load without a migration. Admin-only data.
    feedback: tuple[Feedback, ...] = ()
    game_votes: tuple[GameVote, ...] = ()
    leaderboards: dict[str, list[dict]] = field(default_factory=dict)
    weekly_players: dict[str, dict] = field(default_factory=dict)
    token_movements: tuple[TokenMovement, ...] = ()
    # Optional so existing data files load without a migration.
    player_stats: tuple[PlayerStats, ...] = ()
    daily_challenge_progress: tuple[DailyChallengeProgress, ...] = ()
    # Optional so existing data files load without a migration. The Daily
    # Seed challenge (see daily_seed.py): one record per day, per reserved
    # attempt, per verified result, and per user's streak.
    daily_seed_days: tuple[DailySeedDay, ...] = ()
    daily_seed_attempts: tuple[DailySeedAttempt, ...] = ()
    daily_seed_results: tuple[DailySeedResult, ...] = ()
    daily_seed_streaks: tuple[DailySeedStreak, ...] = ()
    # Durable ID-only recruitment and invitation history, independent of the
    # lifecycle of account credentials, matches, and reusable URL codes.
    recruitment_nodes: tuple[dict[str, Any], ...] = ()
    invite_history: tuple[dict[str, Any], ...] = ()
    funnel_events: tuple[dict[str, Any], ...] = ()
    web_funnel: tuple[dict[str, Any], ...] = ()
    puzzle_positions: tuple[dict[str, Any], ...] = ()
    puzzle_books: tuple[dict[str, Any], ...] = ()
    clubs: tuple[dict[str, Any], ...] = ()
    club_accounts: tuple[dict[str, Any], ...] = ()
    club_seasons: tuple[dict[str, Any], ...] = ()
    retired_user_codes: tuple[str, ...] = ()
    retired_match_codes: tuple[str, ...] = ()


class InMemoryStore:
    """A [Store] backed by dicts. Not thread-safe on its own; callers serialize access."""

    def __init__(self) -> None:
        # Share the service's operation boundary with background push cleanup.
        self.operation_lock = threading.RLock()
        # Dicts preserve insertion order, so listings come out oldest first.
        self._users: dict[str, User] = {}
        self._analytics: dict[str, dict[str, dict[str, Any]]] = {kind: {} for kind in ANALYTICS_KINDS}
        self._token_movements: dict[str, TokenMovement] = {}
        self._user_ids_by_linked_account: dict[
            tuple[LinkedAccountKind, str], dict[str, None]
        ] = {}
        # All versions of each game, oldest first. A slot holds None once that
        # version was deleted (see [delete_game_version]): slots keep every
        # surviving version at index version - 1, so version numbers are never
        # reused and a snapshot reload can restore the same gaps.
        self._game_versions: dict[str, list[Game | None]] = {}
        self._game_codes: dict[str, str] = {}
        self._deleted_game_ids: set[str] = set()
        self._matches: dict[str, Match] = {}
        self._match_ids_by_user: dict[str, set[str]] = {}
        self._match_order: dict[str, int] = {}
        self._next_match_order = 0
        self._unpublished_game_ids: set[str] = set()
        self._push_subscriptions: dict[str, WebPushSubscription] = {}
        # Secondary index, endpoint -> subscription id; endpoints are unique.
        self._push_subscription_ids_by_endpoint: dict[str, str] = {}
        self._user_codes: dict[str, str | None] = {}
        self._retired_match_codes: set[str] = set()
        self._invites: dict[str, Invite] = {}
        self._game_version_errors: list[GameVersionError] = []
        self._game_server_bugs: dict[str, dict[str, Any]] = {}
        self._game_server_bug_lock = threading.RLock()
        self._bug_reports: dict[str, dict[str, Any]] = {}
        self._bug_report_limits: dict[str, dict[str, Any]] = {}
        self._bug_report_lock = threading.RLock()
        self._game_test_seeds: dict[str, GameTestSeeds] = {}
        self._translations: dict[tuple[str, str], Translation] = {}
        self._experiments: dict[str, Experiment] = {}
        self._experiment_assignments: dict[tuple[str, str], ExperimentAssignment] = {}
        self._experiment_events: dict[str, ExperimentEvent] = {}
        self._game_votes: dict[tuple[str, str], GameVote] = {}
        self._leaderboards: dict[str, list[dict]] = {}
        self._weekly_players: dict[str, dict] = {}
        self._game_vote_totals: dict[str, GameVoteTotals] = {}
        self._player_stats: dict[str, PlayerStats] = {}
        self._daily_challenge_progress: dict[str, DailyChallengeProgress] = {}
        self._daily_seed_days: dict[str, DailySeedDay] = {}
        self._daily_seed_attempts: dict[str, DailySeedAttempt] = {}
        self._daily_seed_results: dict[tuple[str, str], DailySeedResult] = {}
        self._daily_seed_streaks: dict[str, DailySeedStreak] = {}
        self._feedback: dict[str, Feedback] = {}

    @classmethod
    def of_snapshot(cls, snapshot: Snapshot) -> "InMemoryStore":
        store = cls()
        store._user_codes.update(dict.fromkeys(snapshot.retired_user_codes))
        store._retired_match_codes.update(snapshot.retired_match_codes)
        for kind in ANALYTICS_KINDS:
            for row in getattr(snapshot, kind):
                store.put_analytics(kind, row["id"], row)
        for movement in snapshot.token_movements:
            store.append_token_movement(movement)
        for user in snapshot.users:
            store.put_user(user)
        store._game_codes.update(snapshot.game_codes)
        codes_by_game = {game_id: code for code, game_id in store._game_codes.items()}
        for game in snapshot.game_versions:
            if game.game_code:
                store._game_codes[game.game_code] = game.id
                codes_by_game[game.id] = game.game_code
        for game in snapshot.game_versions:
            if code := codes_by_game.get(game.id):
                game = replace(game, game_code=code)
            versions = store._game_versions.setdefault(game.id, [])
            # A snapshot omits deleted versions; restore their empty slots so
            # the surviving versions keep their numbers on reload.
            while len(versions) < game.version - 1:
                versions.append(None)
            store.add_game_version(replace(game, deleted=False), requested_game_code=game.game_code)
        for user in snapshot.users:
            if not user.replaced_by_user_id:
                for game_id in user.created_game_ids:
                    store._set_game_creator(game_id, user.id)
        store._deleted_game_ids.update(snapshot.deleted_game_ids)
        store._unpublished_game_ids.update(snapshot.unpublished_game_ids)
        for match in snapshot.matches:
            store.put_match(match)
        for subscription in snapshot.push_subscriptions:
            store.put_push_subscription(subscription)
        for invite in snapshot.invites:
            store.put_invite(invite)
        store._game_version_errors.extend(snapshot.game_version_errors)
        for row in snapshot.game_server_bugs:
            store.put_game_server_bug(row)
        store._bug_reports = {row["id"]: copy.deepcopy(row) for row in snapshot.bug_reports}
        store._bug_report_limits = copy.deepcopy(snapshot.bug_report_limits or {})
        for record in snapshot.game_test_seeds:
            store.put_game_test_seeds(record)
        store.put_translations(snapshot.translations)
        for experiment in snapshot.experiments:
            store.put_experiment(experiment)
        for assignment in snapshot.experiment_assignments:
            store.put_experiment_assignment(assignment)
        for event in snapshot.experiment_events:
            store.put_experiment_event(event)
        for feedback in snapshot.feedback:
            store.put_feedback(feedback)
        for vote in snapshot.game_votes:
            store._game_votes[(vote.game_id, vote.user_id)] = vote
        store._game_vote_totals = store._count_game_votes()
        store._leaderboards = {game: list(rows) for game, rows in snapshot.leaderboards.items()}
        store._weekly_players = dict(snapshot.weekly_players)
        legacy = any(row.weekly is None and row.monthly is None for row in snapshot.player_stats)
        history = leaderboards.backfill(
            ((match, store.get_analytics("funnel_events", "completed:" + match.id)) for match in snapshot.matches),
            snapshot.token_movements,
        ) if legacy else {}
        for stats in snapshot.player_stats:
            if stats.weekly is None and stats.monthly is None and stats.user_id in history:
                recent = history[stats.user_id]
                stats = replace(stats, weekly=recent.weekly, monthly=recent.monthly)
            store.put_player_stats(stats)
        for progress in snapshot.daily_challenge_progress:
            store.put_daily_challenge_progress(progress)
        for record in snapshot.daily_seed_days:
            store.put_daily_seed_day(record)
        for record in snapshot.daily_seed_attempts:
            store.put_daily_seed_attempt(record)
        for record in snapshot.daily_seed_results:
            store.put_daily_seed_result(record)
        for record in snapshot.daily_seed_streaks:
            store.put_daily_seed_streak(record)
        return store

    def snapshot(self) -> Snapshot:
        # Records are immutable, so a shallow copy is a consistent snapshot.
        return Snapshot(
            retired_user_codes=tuple(sorted(code for code, owner in self._user_codes.items() if owner is None)),
            retired_match_codes=tuple(sorted(self._retired_match_codes)),
            recruitment_nodes=tuple(copy.deepcopy(list(self._analytics["recruitment_nodes"].values()))),
            invite_history=tuple(copy.deepcopy(list(self._analytics["invite_history"].values()))),
            funnel_events=tuple(copy.deepcopy(list(self._analytics["funnel_events"].values()))),
            web_funnel=tuple(copy.deepcopy(list(self._analytics["web_funnel"].values()))),
            puzzle_positions=tuple(copy.deepcopy(list(self._analytics["puzzle_positions"].values()))),
            clubs=tuple(copy.deepcopy(list(self._analytics["clubs"].values()))),
            club_accounts=tuple(copy.deepcopy(list(self._analytics["club_accounts"].values()))),
            club_seasons=tuple(copy.deepcopy(list(self._analytics["club_seasons"].values()))),
            puzzle_books=tuple(copy.deepcopy(list(self._analytics["puzzle_books"].values()))),
            users=tuple(self._users.values()),
            token_movements=tuple(self._token_movements.values()),
            game_versions=tuple(
                game
                for versions in self._game_versions.values()
                for game in versions
                if game is not None
            ),
            deleted_game_ids=tuple(sorted(self._deleted_game_ids)),
            matches=tuple(self._matches.values()),
            unpublished_game_ids=tuple(sorted(self._unpublished_game_ids)),
            game_codes=dict(self._game_codes),
            push_subscriptions=tuple(self._push_subscriptions.values()),
            invites=tuple(self._invites.values()),
            game_version_errors=tuple(self._game_version_errors),
            game_server_bugs=tuple(copy.deepcopy(list(self._game_server_bugs.values()))),
            bug_reports=tuple(copy.deepcopy(list(self._bug_reports.values()))),
            bug_report_limits=copy.deepcopy(self._bug_report_limits),
            game_test_seeds=tuple(self._game_test_seeds.values()),
            translations=tuple(self._translations.values()),
            experiments=tuple(self._experiments.values()),
            experiment_assignments=tuple(self._experiment_assignments.values()),
            experiment_events=tuple(self._experiment_events.values()),
            feedback=tuple(self._feedback.values()),
            game_votes=tuple(self._game_votes.values()),
            leaderboards=dict(self._leaderboards),
            weekly_players=dict(self._weekly_players),
            player_stats=tuple(self._player_stats.values()),
            daily_challenge_progress=tuple(self._daily_challenge_progress.values()),
            daily_seed_days=tuple(self._daily_seed_days.values()),
            daily_seed_attempts=tuple(self._daily_seed_attempts.values()),
            daily_seed_results=tuple(self._daily_seed_results.values()),
            daily_seed_streaks=tuple(self._daily_seed_streaks.values()),
        )

    def get_analytics(self, kind, identity):
        analytics_query(kind)
        return copy.deepcopy(self._analytics[kind].get(identity))

    def put_analytics(self, kind, identity, row):
        row = analytics_row(kind, identity, row)
        prior = self._analytics[kind].get(identity)
        if kind == "funnel_events" and prior is not None and prior != row:
            raise ValueError("funnel events are insert-only")
        self._analytics[kind][identity] = row

    def page_analytics(self, kind, *, filters=(), limit=50, cursor=None, scope=None):
        analytics_query(kind, filters)
        page_size(limit)
        query_scope = ["memory", kind, list(filters), scope]
        after = decode_cursor(query_scope, cursor)
        rows = sorted(self._analytics[kind].items(), key=lambda item: hashlib.sha256(item[0].encode()).hexdigest())
        selected = [(hashlib.sha256(identity.encode()).hexdigest(), row)
                    for identity, row in rows
                    if (after is None or hashlib.sha256(identity.encode()).hexdigest() > after)
                    and all(row.get(field) == value for field, _op, value in filters)]
        return Page([copy.deepcopy(row) for _identity, row in selected[:limit]],
                    encode_cursor(query_scope, selected[limit - 1][0]) if len(selected) > limit else None)

    def list_analytics(self, kind, *, filters=()):
        result, cursor = [], None
        while True:
            page = self.page_analytics(kind, filters=filters, limit=100, cursor=cursor)
            result.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                return result

    def append_token_movement(self, movement: TokenMovement) -> None:
        previous = self._token_movements.get(movement.id)
        if previous is not None and previous != movement:
            raise ValueError("token ledger is insert-only")
        self._token_movements.setdefault(movement.id, movement)

    def list_token_movements(self, *, limit: int = 100) -> list[TokenMovement]:
        if not 1 <= limit <= 100:
            raise ValueError("token ledger limit must be between 1 and 100")
        return list(self._token_movements.values())[:limit]

    def put_experiment(self, experiment: Experiment) -> None:
        self._experiments[experiment.id] = experiment

    def list_experiments(self) -> list[Experiment]:
        return list(self._experiments.values())

    def put_experiment_assignment(self, assignment: ExperimentAssignment) -> None:
        self._experiment_assignments[
            (assignment.user_id, assignment.experiment_id)
        ] = assignment

    def get_experiment_assignment(
        self, *, user_id: str, experiment_id: str
    ) -> ExperimentAssignment | None:
        return self._experiment_assignments.get((user_id, experiment_id))

    def list_experiment_assignments(self) -> list[ExperimentAssignment]:
        return list(self._experiment_assignments.values())

    def delete_experiment_assignment(
        self, *, user_id: str, experiment_id: str
    ) -> None:
        self._experiment_assignments.pop((user_id, experiment_id), None)

    def put_experiment_event(self, event: ExperimentEvent) -> None:
        self._experiment_events[event.id] = event

    def list_experiment_events(self) -> list[ExperimentEvent]:
        return list(self._experiment_events.values())

    def delete_experiment_event(self, event_id: str) -> None:
        self._experiment_events.pop(event_id, None)

    def get_weekly_players(self, game_id: str) -> dict:
        return {day: list(players) for day, players in self._weekly_players.get(game_id, {}).items()}

    def put_weekly_players(self, game_id: str, days: dict) -> None:
        self._weekly_players[game_id] = {day: list(players) for day, players in days.items()}

    def list_weekly_players(self) -> dict[str, dict]:
        return dict(self._weekly_players)

    def get_leaderboard(self, game_id: str) -> list[dict]:
        return [dict(row) for row in self._leaderboards.get(game_id, [])]

    def put_leaderboard(self, game_id: str, entries: list[dict]) -> None:
        self._leaderboards[game_id] = [dict(row) for row in entries]

    def _count_game_votes(self) -> dict[str, GameVoteTotals]:
        """Totals recounted from the votes (only when loading a saved snapshot)."""
        totals: dict[str, GameVoteTotals] = {}
        for vote in self._game_votes.values():
            old = totals.get(vote.game_id, GameVoteTotals(game_id=vote.game_id))
            totals[vote.game_id] = GameVoteTotals(
                game_id=vote.game_id, up=old.up + (vote.vote == "up"), down=old.down + (vote.vote == "down")
            )
        return totals

    def get_game_vote(self, game_id: str, user_id: str) -> tuple[GameVote | None, GameVoteTotals]:
        return (
            self._game_votes.get((game_id, user_id)),
            self._game_vote_totals.get(game_id, GameVoteTotals(game_id=game_id)),
        )

    def put_game_vote(self, vote: GameVote, totals: GameVoteTotals, *, replaces_user_id: str | None = None) -> None:
        if replaces_user_id:
            self._game_votes.pop((vote.game_id, replaces_user_id), None)
        self._game_votes[(vote.game_id, vote.user_id)] = vote
        self._game_vote_totals[totals.game_id] = totals

    def game_vote_totals(self, game_ids: list[str]) -> dict[str, GameVoteTotals]:
        return {game_id: self._game_vote_totals[game_id] for game_id in game_ids if game_id in self._game_vote_totals}

    def list_game_vote_totals(self) -> list[GameVoteTotals]:
        return list(self._game_vote_totals.values())

    def list_user_game_votes(self, user_id: str) -> list[GameVote]:
        return [vote for (_, uid), vote in self._game_votes.items() if uid == user_id]

    def list_game_votes(self, game_id: str) -> list[GameVote]:
        return [vote for (gid, _), vote in self._game_votes.items() if gid == game_id]
    def put_player_stats(self, stats: PlayerStats) -> None:
        self._player_stats[stats.user_id] = stats

    def get_player_stats(self, user_id: str) -> PlayerStats | None:
        return self._player_stats.get(user_id)

    def referred_user_ids(self, user_id: str) -> set[str]:
        return {user.id for user in self._users.values() if user.invited_by_user_id == user_id}

    def list_player_stats(self, *, limit: int = 100, period: str = "all", start: str = "",
                          metric: str = "wins", after: str = "") -> list[PlayerStats]:
        if limit < 1:
            raise ValueError("player stats limit must be positive")
        players = (row for row in self._player_stats.values()
                   if not ((user := self.get_user(row.user_id)) and user.is_tester))
        return leaderboards.ranked(players, period, start, metric, after)[:limit]

    def put_daily_challenge_progress(self, progress: DailyChallengeProgress) -> None:
        self._daily_challenge_progress[progress.id] = progress

    def get_daily_challenge_progress(self, progress_id: str) -> DailyChallengeProgress | None:
        return self._daily_challenge_progress.get(progress_id)

    def list_daily_challenge_progress(self, *, user_id: str, day: str) -> list[DailyChallengeProgress]:
        return [
            progress for progress in self._daily_challenge_progress.values()
            if progress.user_id == user_id and progress.day == day
        ]

    def get_token_movement(self, movement_id: str) -> TokenMovement | None:
        return self._token_movements.get(movement_id)

    def put_feedback(self, feedback: Feedback) -> None:
        self._feedback[feedback.id] = feedback

    def get_feedback(self, feedback_id: str) -> Feedback | None:
        return self._feedback.get(feedback_id)

    def list_feedback(self) -> list[Feedback]:
        return list(self._feedback.values())

    def list_recent_feedback(
        self, reporter_user_id: str, *, since: dt.datetime, until: dt.datetime
    ) -> list[Feedback]:
        return [
            feedback
            for feedback in self._feedback.values()
            if feedback.reporter_user_id == reporter_user_id and since <= feedback.created_at <= until
        ]

    def user_code_is_claimed(self, code: str) -> bool:
        return code in self._user_codes

    def user_id_for_code(self, code: str) -> str | None:
        return self._user_codes.get(code)

    def put_user(self, user: User) -> None:
        if user.user_code:
            self._user_codes[user.user_code] = user.id
        previous = self._users.get(user.id)
        old_accounts = (
            {(account.kind, account.identifier) for account in previous.linked_accounts}
            if previous is not None
            else set()
        )
        new_accounts = {
            (account.kind, account.identifier) for account in user.linked_accounts
        }
        for account_key in old_accounts - new_accounts:
            user_ids = self._user_ids_by_linked_account[account_key]
            user_ids.pop(user.id, None)
            if not user_ids:
                del self._user_ids_by_linked_account[account_key]
        for account_key in new_accounts - old_accounts:
            self._user_ids_by_linked_account.setdefault(account_key, {})[user.id] = None
        self._users[user.id] = user
        if previous and previous.notifications != user.notifications:
            live_updates.changed(self, ("user", user.id), "notifications")
        if not user.replaced_by_user_id and (not previous or previous.created_game_ids != user.created_game_ids):
            for game_id in user.created_game_ids:
                self._set_game_creator(game_id, user.id)
        if previous and (old_accounts != new_accounts or previous.replaced_by_user_id != user.replaced_by_user_id):
            if acquisition := getattr(self, "acquisition", None):
                acquisition.changed(user)

    def get_user(self, user_id: str) -> User | None:
        return self._users.get(user_id)

    def get_user_by_linked_account(
        self, kind: LinkedAccountKind, identifier: str
    ) -> User | None:
        user_ids = self._user_ids_by_linked_account.get((kind, identifier))
        if not user_ids:
            return None
        return self._users[next(iter(user_ids))]

    def list_users(self) -> list[User]:
        return list(self._users.values())

    def delete_user(self, user_id: str) -> None:
        from game_platform.recruitment_history import mark_deleted
        mark_deleted(self, user_id, at=dt.datetime.now(dt.UTC))
        user = self._users.pop(user_id, None)
        if user:
            for game_id in user.created_game_ids:
                game = self._latest_version(game_id)
                if game and game.creator_user_id == user_id:
                    self._set_game_creator(game_id, None)
        if acquisition := getattr(self, "acquisition", None):
            acquisition.deleted(user_id)
        if user and user.user_code:
            self._user_codes[user.user_code] = None
        if user is None:
            return
        for account in user.linked_accounts:
            account_key = (account.kind, account.identifier)
            user_ids = self._user_ids_by_linked_account[account_key]
            user_ids.pop(user_id, None)
            if not user_ids:
                del self._user_ids_by_linked_account[account_key]

    def add_game_version(
        self, game: Game, *, assign_code: bool = False, requested_game_code: str | None = None,
    ) -> Game:
        versions = self._game_versions.get(game.id, [])
        assert game.version == len(versions) + 1, (game.id, game.version)
        latest = self._latest_version(game.id)
        code = latest.game_code if latest is not None else None
        if code is None and (assign_code or requested_game_code is not None):
            code = self._reserve_game_code(game, requested=requested_game_code)
            if latest is not None:
                versions = [replace(version, game_code=code) if version is not None else None
                            for version in versions]
        game = replace(game, game_code=code,
                       creator_user_id=latest.creator_user_id if latest else game.creator_user_id)
        versions.append(game)
        self._game_versions[game.id] = versions
        return game

    def _reserve_game_code(self, game: Game, *, requested: str | None = None) -> str:
        code = choose_game_code(game, self._game_codes.get, requested=requested)
        self._game_codes[code] = game.id
        return code

    def ensure_game_codes(self) -> int:
        with self.operation_lock:
            games = [game for game_id in self._game_versions
                     if (game := self.get_game(game_id)) is not None
                     and not game.deleted and game.is_declarative and game.game_code is None]
            games.sort(key=lambda game: (not game.published, game.created_at, game.id))
            for game in games:
                code = self._reserve_game_code(game)
                self._game_versions[game.id] = [
                    replace(version, game_code=code) if version is not None else None
                    for version in self._game_versions[game.id]
                ]
            return len(games)

    def game_id_by_code(self, code: str) -> str | None:
        with self.operation_lock:
            return self._game_codes.get(code)

    def _set_game_creator(self, game_id, user_id):
        versions = self._game_versions.get(game_id, [])
        for index, game in enumerate(versions):
            if game:
                versions[index] = replace(game, creator_user_id=user_id)

    def put_game_version(self, game: Game) -> None:
        versions = self._game_versions.get(game.id)
        assert (
            versions is not None
            and 1 <= game.version <= len(versions)
            and versions[game.version - 1] is not None
        ), (
            game.id,
            game.version,
        )
        previous = versions[game.version - 1]
        assert previous is not None
        versions[game.version - 1] = replace(
            game, creator_user_id=previous.creator_user_id, game_code=previous.game_code,
        )

    def _latest_version(self, game_id: str) -> Game | None:
        versions = self._game_versions.get(game_id, [])
        for game in reversed(versions):
            if game is not None:
                return game
        return None

    def delete_game_version(
        self, game_id: str, version: int, *, allow_latest: bool = False
    ) -> None:
        versions = self._game_versions.get(game_id)
        if (
            versions is None
            or not 1 <= version <= len(versions)
            or versions[version - 1] is None
        ):
            raise ValueError(f"no such game version: {game_id}@{version}")
        latest = self._latest_version(game_id)
        if latest is not None and version == latest.version and not allow_latest:
            raise ValueError(
                f"refusing to delete the latest version {game_id}@{version}; "
                "pass allow_latest=True to delete it"
            )
        pinned = [
            match
            for match in self._matches.values()
            if match.game_id == game_id and match.game_version == version
        ]
        if pinned:
            raise ValueError(
                f"refusing to delete {game_id}@{version}: pinned by "
                f"{len(pinned)} match(es); delete the matches first"
            )
        versions[version - 1] = None

    def get_game(self, game_id: str) -> Game | None:
        latest = self._latest_version(game_id)
        return self._with_deleted_flag(latest) if latest is not None else None

    def get_game_version(self, game_id: str, version: int) -> Game | None:
        versions = self._game_versions.get(game_id, [])
        if not 1 <= version <= len(versions):
            return None
        game = versions[version - 1]
        if game is None:
            return None
        latest = self._latest_version(game_id)
        return self._with_deleted_flag(replace(game, match_display=latest.match_display if latest else None))

    def _with_deleted_flag(self, game: Game) -> Game:
        return replace(game, deleted=game.id in self._deleted_game_ids,
                       published=game.id not in self._unpublished_game_ids)

    def list_games(self, *, include_unpublished: bool = False) -> list[Game]:
        games = []
        for game_id, versions in self._game_versions.items():
            latest = self._latest_version(game_id)
            if latest is None:
                continue
            if game_id not in self._deleted_game_ids and (
                include_unpublished or game_id not in self._unpublished_game_ids
            ):
                games.append(self._with_deleted_flag(latest))
        return games

    def set_game_published(self, game_id: str, published: bool) -> None:
        if published:
            self._unpublished_game_ids.discard(game_id)
        else:
            self._unpublished_game_ids.add(game_id)

    def delete_game(self, game_id: str) -> None:
        self._deleted_game_ids.add(game_id)

    def put_match(self, match: Match) -> None:
        previous = self._matches.get(match.id)
        previous_users = self._users_in_match(previous) if previous is not None else set()
        current_users = self._users_in_match(match)
        for user_id in previous_users - current_users:
            match_ids = self._match_ids_by_user[user_id]
            match_ids.discard(match.id)
            if not match_ids:
                del self._match_ids_by_user[user_id]
        for user_id in current_users - previous_users:
            self._match_ids_by_user.setdefault(user_id, set()).add(match.id)
        if previous is None:
            self._match_order[match.id] = self._next_match_order
            self._next_match_order += 1
        self._matches[match.id] = match
        live_updates.changed(self, ("match", match.id), "board")
        for uid in previous_users | current_users:
            live_updates.changed(self, ("user", uid), "matches")

    @staticmethod
    def _users_in_match(match: Match) -> set[str]:
        if match.community_match:
            return set()
        return {
            match.owner_user_id,
            *(seat.user_id for seat in match.seats if seat.user_id is not None),
            *(timeout.user_id for timeout in match.timeouts),
        }

    def get_match(self, match_id: str) -> Match | None:
        return self._matches.get(match_id)

    def get_community_match(self, game_id: str, player_count: int) -> Match | None:
        return next((match for match in reversed(self._matches.values())
                     if match.community_match and match.game_id == game_id
                     and match.target_player_count == player_count), None)

    def get_random_lobby(self, game_id: str, player_count: int, elo_floor: int, *, caller_id: str, tester: bool = False) -> Match | None:
        return next((match for match in self._matches.values()
                     if (match.status == "waiting_for_players"
                         or (match.random_join_seat is not None and match.seat_of(caller_id) is None))
                     and (match.game_id, match.target_player_count, match.matchmaking_elo_floor)
                     == (game_id, player_count, elo_floor)
                     and match.tester_matchmaking == tester
                     and (tester or not any(
                         (player := self.get_user(uid)) and player.is_tester for uid in match.human_user_ids
                     ))), None)

    def get_random_opening_for_user(self, user_id: str, game_id: str, player_count: int) -> Match | None:
        return next((match for match in self.list_matches_involving(user_id)
                     if match.status == "ongoing" and match.vacant_random_seats
                     and (match.game_id, match.target_player_count) == (game_id, player_count)
                     and user_id in match.active_human_user_ids), None)

    def list_matches_involving(self, user_id: str) -> list[Match]:
        return [
            self._matches[match_id]
            for match_id in sorted(
                self._match_ids_by_user.get(user_id, ()),
                key=self._match_order.__getitem__,
            )
        ]

    def list_matches_for_game(self, game_id: str) -> list[Match]:
        return [
            match
            for match in sorted(
                self._matches.values(), key=lambda m: self._match_order[m.id]
            )
            if match.game_id == game_id
        ]

    def delete_match(self, match_id: str) -> None:
        record_match_deletion(self, self._matches.get(match_id))
        match = self._matches.pop(match_id, None)
        if match is None:
            return
        for user_id in self._users_in_match(match):
            match_ids = self._match_ids_by_user[user_id]
            match_ids.discard(match_id)
            if not match_ids:
                del self._match_ids_by_user[user_id]
        del self._match_order[match_id]
        live_updates.changed(self, ("match", match_id), "board")
        for uid in self._users_in_match(match):
            live_updates.changed(self, ("user", uid), "matches")

    def list_all_game_versions(self) -> list[Game]:
        return [
            self._with_deleted_flag(game)
            for versions in self._game_versions.values()
            for game in versions
            if game is not None
        ]

    def list_all_matches(self) -> list[Match]:
        return list(self._matches.values())

    def add_game_version_error(self, error: GameVersionError) -> None:
        self._game_version_errors.append(error)

    def put_game_server_bug(self, row: dict[str, Any]) -> None:
        with self._game_server_bug_lock:
            self._game_server_bugs[row["id"]] = copy.deepcopy(row)

    def create_bug_report(self, row, *, rate_keys, idempotent=False):
        from game_platform.bug_reports import prepare_report_limits
        with self._bug_report_lock:
            if idempotent and (existing := self._bug_reports.get(row["id"])) is not None:
                return {name: existing[name] for name in ("id", "status", "created_at")}
            updates = prepare_report_limits({key: self._bug_report_limits.get(key) for key in rate_keys}, row)
            if updates is None:
                return False
            self._bug_reports[row["id"]] = copy.deepcopy(row)
            self._bug_report_limits.update(updates)
            live_updates.feedback_changed(self, row)
            return True

    def get_bug_report(self, report_id):
        with self._bug_report_lock:
            row = self._bug_reports.get(report_id)
            return copy.deepcopy({key: value for key, value in row.items()
                                  if key not in ("initial_media", "reply_media")}) if row else None

    def user_feedback(self, user_id):
        from game_platform.bug_reports import public_summary
        with self._bug_report_lock:
            rows = [public_summary(row) for row in self._bug_reports.values()
                    if row.get("reporter_user_id") == user_id and not row.get("automatic") and row["status"] != "deleted"]
            return sorted(rows, key=lambda r: (r["created_at"], r["id"]), reverse=True)

    def feedback_events(self, report_id, after, user_id, *, approval=False):
        from game_platform.bug_reports import awaiting_decision, build_view

        with self._bug_report_lock:
            row = self._bug_reports.get(report_id)
            if not row or (approval and not awaiting_decision(row)) or (user_id and (row.get("reporter_user_id") != user_id or row.get("automatic") or row["status"] == "deleted")):
                return None
            events = row.get("conversation", [])
            return {"items": copy.deepcopy(events[after:after + 16]), "total": len(events), **build_view(row), "state": row.get("feedback_state") or row["status"]}

    def feedback_attachment(self, report_id, message, index, user_id, *, approval=False):
        from game_platform.bug_reports import awaiting_decision
        from game_platform.agent_attachments import valid_media_key
        if not valid_media_key(message, index):
            return None
        with self._bug_report_lock:
            row = self._bug_reports.get(report_id)
            if (not row or row["status"] == "deleted" or row.get("automatic")
                    or (approval and not awaiting_decision(row)) or (user_id and row.get("reporter_user_id") != user_id)):
                return None
            files = row.get("initial_media", []) if message == "initial" else row.get("reply_media", {}).get(message, [])
            return copy.deepcopy(files[index]) if index < len(files) else None

    def list_bug_reports(self, *, status, limit, after=None, mail_stage=None):
        from game_platform.bug_reports import report_summary
        from game_platform.paging import page_size
        page_size(limit)
        order = lambda report_id: hashlib.sha256(report_id.encode()).hexdigest()
        with self._bug_report_lock:
            rows = [row for report_id, row in sorted(self._bug_reports.items(), key=lambda item: order(item[0]))
                    if (after is None or order(report_id) > order(after))
                    and (status is None or row["status"] == status)
                    and (mail_stage is None or row.get("mail_stage") == mail_stage)]
            selected = rows[:limit]
            return [copy.deepcopy(report_summary(row)) for row in selected], selected[-1]["id"] if len(rows) > limit else None

    def set_bug_report_status(self, report_id, change, *, changed_by, now):
        from game_platform.bug_reports import changed_report, conversation_event, notify_feedback, report_summary
        with self._bug_report_lock:
            row = self._bug_reports.get(report_id)
            if row is None:
                return None
            updated = changed_report(row, change, changed_by=changed_by, now=now)
            event = conversation_event(row, change, now)
            if event:
                events = row.get("conversation", [])
                key = change.get("event_id")
                if key and any(e.get("id") == key for e in events):
                    return copy.deepcopy(report_summary(row))
                updated = {**updated, "turn_count": len(events) + 1,
                           "conversation": [*events, {**event, "id": key or str(len(events) + 1)}]}
                if change.get("attachments"):
                    updated["reply_media"] = {**row.get("reply_media", {}), key: change["attachments"]}
                if not change.get("timeline", {}).get("historical"):
                    notify_feedback(self, updated, event, now)
            live_updates.feedback_changed(self, updated, row)
            row = updated
            self._bug_reports[report_id] = row
            return copy.deepcopy(report_summary(row))

    def get_game_server_bug(self, bug_id: str) -> dict[str, Any] | None:
        with self._game_server_bug_lock:
            return copy.deepcopy(self._game_server_bugs.get(bug_id))

    def list_game_server_bugs(
        self, *, examined: bool | None, limit: int, after: str | None = None
    ) -> tuple[list[dict[str, Any]], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        # Match Firestore's hashed document-name ordering. The public cursor
        # carries the original id; callers never need to know this encoding.
        def order(bug_id):
            return hashlib.sha256(bug_id.encode()).hexdigest()

        with self._game_server_bug_lock:
            rows = [
                row
                for bug_id, row in sorted(
                    self._game_server_bugs.items(), key=lambda item: order(item[0])
                )
                if (after is None or order(bug_id) > order(after))
                and (examined is None or row.get("examined", False) == examined)
            ]
            selected = rows[:limit]
            cursor = selected[-1]["id"] if len(rows) > limit else None
            return [
                copy.deepcopy({k: v for k, v in row.items() if k != "evidence"})
                for row in selected
            ], cursor

    def examine_game_server_bug(
        self, bug_id: str, review: dict[str, Any]
    ) -> dict[str, Any] | None:
        with self._game_server_bug_lock:
            row = self._game_server_bugs.get(bug_id)
            if row is None:
                return None
            if row.get("examined"):
                if row.get("review") != review:
                    raise ValueError("this game server bug was already examined")
            else:
                row.update(
                    examined=True,
                    examined_at=(review.get("examined_at")
                                 or dt.datetime.now(dt.timezone.utc).isoformat()),
                    review=copy.deepcopy(review),
                )
            return copy.deepcopy(row)

    def list_game_version_errors(
        self, *, game_id: str, version: int
    ) -> list[GameVersionError]:
        return [
            error
            for error in self._game_version_errors
            if error.game_id == game_id and error.game_version == version
        ]

    def put_game_test_seeds(self, record: GameTestSeeds) -> None:
        self._game_test_seeds[record.game_id] = record

    def get_game_test_seeds(self, game_id: str) -> GameTestSeeds | None:
        return self._game_test_seeds.get(game_id)

    def list_game_test_seeds(self) -> list[GameTestSeeds]:
        return list(self._game_test_seeds.values())

    def put_daily_seed_day(self, record: DailySeedDay) -> None:
        self._daily_seed_days[record.date] = record

    def get_daily_seed_day(self, date: str) -> DailySeedDay | None:
        return self._daily_seed_days.get(date)

    def list_daily_seed_days(self) -> list[DailySeedDay]:
        return list(self._daily_seed_days.values())

    def put_daily_seed_attempt(self, record: DailySeedAttempt) -> None:
        self._daily_seed_attempts[record.match_id] = record

    def get_daily_seed_attempt(self, match_id: str) -> DailySeedAttempt | None:
        return self._daily_seed_attempts.get(match_id)

    def get_daily_seed_attempt_by_user_day(
        self, user_id: str, date: str
    ) -> DailySeedAttempt | None:
        for record in self._daily_seed_attempts.values():
            if record.user_id == user_id and record.date == date:
                return record
        return None

    def put_daily_seed_result(self, record: DailySeedResult) -> None:
        self._daily_seed_results[(record.date, record.user_id)] = record

    def get_daily_seed_result(
        self, date: str, user_id: str
    ) -> DailySeedResult | None:
        return self._daily_seed_results.get((date, user_id))

    def list_daily_seed_results(self, date: str) -> list[DailySeedResult]:
        return [
            record
            for record in self._daily_seed_results.values()
            if record.date == date
        ]

    def put_daily_seed_streak(self, record: DailySeedStreak) -> None:
        self._daily_seed_streaks[record.user_id] = record

    def get_daily_seed_streak(self, user_id: str) -> DailySeedStreak | None:
        return self._daily_seed_streaks.get(user_id)

    def get_translations(
        self, locale: str, source_hashes: Sequence[str]
    ) -> dict[str, Translation]:
        found = {}
        for source_hash in source_hashes:
            translation = self._translations.get((locale, source_hash))
            if translation is not None:
                found[source_hash] = translation
        return found

    def put_translations(self, translations: Sequence[Translation]) -> None:
        for translation in translations:
            self._translations[(translation.locale, translation.source_hash)] = translation

    def delete_translation(self, locale: str, source_hash: str) -> None:
        self._translations.pop((locale, source_hash), None)

    def list_translations(self, locale: str | None = None) -> list[Translation]:
        return [
            translation
            for translation in self._translations.values()
            if locale is None or translation.locale == locale
        ]

    def put_push_subscription(self, subscription: WebPushSubscription) -> None:
        old = self._push_subscriptions.get(subscription.id)
        if old is not None:
            self._push_subscription_ids_by_endpoint.pop(old.endpoint, None)
        same_endpoint = self._push_subscription_ids_by_endpoint.get(
            subscription.endpoint
        )
        if same_endpoint is not None and same_endpoint != subscription.id:
            # Endpoints are unique: a browser re-subscribing replaces the old record.
            del self._push_subscriptions[same_endpoint]
        self._push_subscriptions[subscription.id] = subscription
        self._push_subscription_ids_by_endpoint[subscription.endpoint] = subscription.id

    def get_push_subscription(self, subscription_id: str) -> WebPushSubscription | None:
        return self._push_subscriptions.get(subscription_id)

    def get_push_subscription_by_endpoint(self, endpoint: str) -> WebPushSubscription | None:
        subscription_id = self._push_subscription_ids_by_endpoint.get(endpoint)
        return self._push_subscriptions.get(subscription_id) if subscription_id else None

    def list_push_subscriptions(self, *, user_id: str) -> list[WebPushSubscription]:
        return [s for s in self._push_subscriptions.values() if s.user_id == user_id]

    def delete_push_subscription(self, subscription_id: str) -> None:
        old = self._push_subscriptions.pop(subscription_id, None)
        if old is not None:
            self._push_subscription_ids_by_endpoint.pop(old.endpoint, None)

    def delete_push_subscription_by_endpoint(self, endpoint: str) -> None:
        subscription_id = self._push_subscription_ids_by_endpoint.pop(endpoint, None)
        if subscription_id is not None:
            self._push_subscriptions.pop(subscription_id, None)

    def put_invite(self, invite: Invite) -> None:
        self._invites[invite.token] = invite

    def get_invite(self, token: str) -> Invite | None:
        return self._invites.get(token)

    def list_invites(
        self, *, created_by_user_id: str | None = None, match_id: str | None = None
    ) -> list[Invite]:
        return [
            invite
            for invite in self._invites.values()
            if (created_by_user_id is None or invite.created_by_user_id == created_by_user_id)
            and (match_id is None or invite.match_id == match_id)
        ]

    def delete_invite(self, token: str) -> None:
        from game_platform.conversion_funnel import archive_invite
        invite = self._invites.get(token)
        if invite is not None:
            archive_invite(self, invite, at=dt.datetime.now(dt.UTC), event="released")
            self._retired_match_codes.add(token)
        self._invites.pop(token, None)

    def invite_code_is_claimed(self, token: str) -> bool:
        return token in self._invites or token in self._retired_match_codes
