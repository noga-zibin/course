"""A [Store] that keeps everything in memory and saves it somewhere in the background.

Reads and writes are served from an [InMemoryStore]. After a change, a background
thread calls [SavingStore._save] with a snapshot of everything, at most once per
[min_write_interval_seconds], so a burst of changes costs one save. [close] saves any
pending changes; changes made less than [min_write_interval_seconds] before a crash
can be lost. Subclasses decide where the data goes (a JSON file, Firestore).
"""

import datetime as dt
import logging
import threading
from collections.abc import Sequence
from typing import Any

from game_platform import observability

from game_platform.models import (
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    Game,
    GameTestSeeds,
    Translation,
    GameVersionError,
    Invite,
    LinkedAccountKind,
    Match,
    Feedback,
    User,
    TokenMovement,
    PlayerStats,
    DailyChallengeProgress,
    DailySeedAttempt,
    DailySeedDay,
    DailySeedResult,
    DailySeedStreak,
    WebPushSubscription,
    GameVote,
    GameVoteTotals,
)
from game_platform.store import InMemoryStore, Snapshot

logger = logging.getLogger(__name__)


class SavingStore:
    def __init__(
        self,
        inner: InMemoryStore,
        *,
        min_write_interval_seconds: float,
        writer_name: str,
    ) -> None:
        """[inner] holds the data loaded at startup. [writer_name] names the
        background thread and identifies the destination in log messages."""
        self._inner = inner
        self._min_write_interval_seconds = min_write_interval_seconds
        self._writer_name = writer_name
        # Why the last save failed, or None after a successful one. For health checks.
        self.last_write_error: str | None = None
        self._consecutive_failures = 0
        # The platform holds this across an entire read/modify/write operation,
        # so a wallet credit cannot be snapshotted before its pot is settled.
        # Reentrant store calls within that operation acquire the same lock.
        self._lock = threading.RLock()
        self.operation_lock = self._lock
        # Serializes saves, so the destination always ends up with the latest snapshot.
        self._write_lock = threading.Lock()
        # Whether there are changes that haven't been saved; guarded by [_lock].
        self._dirty = False
        # Wakes the writer thread after a change or when closing.
        self._wakeup = threading.Event()
        self._closing = threading.Event()
        self._writer = threading.Thread(
            target=self._write_loop, name=writer_name, daemon=True
        )
        self._writer.start()

    def _save(self, snapshot: Snapshot) -> None:
        """Saves [snapshot]; raises on failure, and the save is retried. Called with
        [_write_lock] held, never concurrently."""
        raise NotImplementedError

    def close(self) -> None:
        """Stops the writer thread and saves any pending changes."""
        self._closing.set()
        self._wakeup.set()
        self._writer.join()
        self.flush()

    def flush(self) -> None:
        """Saves now if anything changed since the last save."""
        # Always acquire the operation lock first, including during disk I/O.
        # A flush inside an operation must not wait for a writer holding the
        # write lock while that writer waits for this operation to finish.
        with self._lock, self._write_lock:
            if not self._dirty:
                return
            self._dirty = False
            snapshot = self._inner.snapshot()
            try:
                self._save(snapshot)
                self.last_write_error = None
                if self._consecutive_failures:
                    observability.log_event(
                        "data_save_recovered",
                        f"saved {self._writer_name} again after "
                        f"{self._consecutive_failures} failures",
                        log=logger,
                        failures=self._consecutive_failures,
                    )
                    self._consecutive_failures = 0
            except Exception as error:
                self._consecutive_failures += 1
                # The first failure is retried and may be a blip (minor); three in a row
                # means changes are piling up in memory and would be lost (major).
                observability.log_event(
                    "data_save_failed",
                    f"Failed to save ({self._writer_name}); will retry",
                    level=logging.ERROR,
                    alert="major" if self._consecutive_failures >= 3 else "minor",
                    exc_info=True,
                    log=logger,
                    destination=self._writer_name,
                    consecutive_failures=self._consecutive_failures,
                )
                self.last_write_error = type(error).__name__
                with self._lock:
                    self._set_dirty()

    def _set_dirty(self) -> None:
        """Callers must hold [_lock]."""
        self._dirty = True
        self._wakeup.set()

    def _write_loop(self) -> None:
        while True:
            self._wakeup.wait()
            # Changes made after this point set [_wakeup] again, so none are missed.
            self._wakeup.clear()
            if self._closing.is_set():
                return
            self.flush()
            # Rate-limits saves; returns early (true) when closing.
            if self._closing.wait(self._min_write_interval_seconds):
                return

    # [Store] interface: reads delegate; writes delegate and schedule a save.

    def get_analytics(self, kind, identity):
        with self._lock:
            return self._inner.get_analytics(kind, identity)

    def put_analytics(self, kind, identity, row):
        with self._lock:
            self._inner.put_analytics(kind, identity, row)
            self._set_dirty()

    def page_analytics(self, kind, *, filters=(), limit=50, cursor=None, scope=None):
        with self._lock:
            return self._inner.page_analytics(kind, filters=filters, limit=limit, cursor=cursor, scope=scope)

    def list_analytics(self, kind, *, filters=()):
        with self._lock:
            return self._inner.list_analytics(kind, filters=filters)

    def append_token_movement(self, movement: TokenMovement) -> None:
        with self._lock:
            self._inner.append_token_movement(movement)
            self._set_dirty()

    def list_token_movements(self, *, limit: int = 100) -> list[TokenMovement]:
        with self._lock:
            return self._inner.list_token_movements(limit=limit)

    def create_bug_report(self, row, *, rate_keys, idempotent=False):
        with self._lock:
            created = self._inner.create_bug_report(row, rate_keys=rate_keys, idempotent=idempotent)
            if created is True:
                self._set_dirty()
            return created

    def feedback_attachment(self, report_id, message, index, user_id, *, approval=False):
        return self._inner.feedback_attachment(report_id, message, index, user_id, approval=approval)

    def get_bug_report(self, report_id):
        with self._lock:
            return self._inner.get_bug_report(report_id)

    def user_feedback(self, user_id):
        with self._lock:
            return self._inner.user_feedback(user_id)

    def feedback_events(self, report_id, after, user_id, *, approval=False):
        with self._lock:
            return self._inner.feedback_events(report_id, after, user_id, approval=approval)

    def list_bug_reports(self, *, status, limit, after=None, mail_stage=None):
        with self._lock:
            return self._inner.list_bug_reports(status=status, limit=limit, after=after, mail_stage=mail_stage)

    def set_bug_report_status(self, report_id, change, *, changed_by, now):
        with self._lock:
            row = self._inner.set_bug_report_status(report_id, change, changed_by=changed_by, now=now)
            if row is not None:
                self._set_dirty()
            return row

    def put_player_stats(self, stats: PlayerStats) -> None:
        with self._lock:
            self._inner.put_player_stats(stats)
            self._set_dirty()

    def get_player_stats(self, user_id: str):
        with self._lock:
            return self._inner.get_player_stats(user_id)

    def referred_user_ids(self, user_id: str) -> set[str]:
        with self._lock:
            return self._inner.referred_user_ids(user_id)

    def list_player_stats(self, *, limit: int = 100, period: str = "all", start: str = "",
                          metric: str = "wins", after: str = ""):
        with self._lock:
            return self._inner.list_player_stats(limit=limit, period=period, start=start, metric=metric, after=after)

    def put_daily_challenge_progress(self, progress: DailyChallengeProgress) -> None:
        with self._lock:
            self._inner.put_daily_challenge_progress(progress)
            self._set_dirty()

    def get_daily_challenge_progress(self, progress_id: str):
        with self._lock:
            return self._inner.get_daily_challenge_progress(progress_id)

    def list_daily_challenge_progress(self, *, user_id: str, day: str):
        with self._lock:
            return self._inner.list_daily_challenge_progress(user_id=user_id, day=day)

    def get_token_movement(self, movement_id: str):
        with self._lock:
            return self._inner.get_token_movement(movement_id)

    def user_code_is_claimed(self, code):
        with self._lock:
            return self._inner.user_code_is_claimed(code)

    def user_id_for_code(self, code):
        with self._lock:
            return self._inner.user_id_for_code(code)

    @property
    def acquisition(self):
        return getattr(self._inner, "acquisition", None)

    @acquisition.setter
    def acquisition(self, value):
        self._inner.acquisition = value

    def put_user(self, user: User) -> None:
        with self._lock:
            self._inner.put_user(user)
            self._set_dirty()

    def get_user(self, user_id: str) -> User | None:
        with self._lock:
            return self._inner.get_user(user_id)

    def get_user_by_linked_account(
        self, kind: LinkedAccountKind, identifier: str
    ) -> User | None:
        with self._lock:
            return self._inner.get_user_by_linked_account(kind, identifier)

    def list_users(self) -> list[User]:
        with self._lock:
            return self._inner.list_users()

    def delete_user(self, user_id: str) -> None:
        with self._lock:
            self._inner.delete_user(user_id)
            self._set_dirty()

    def add_game_version(
        self, game: Game, *, assign_code: bool = False, requested_game_code: str | None = None,
    ) -> Game:
        with self._lock:
            game = self._inner.add_game_version(
                game, assign_code=assign_code, requested_game_code=requested_game_code,
            )
            self._set_dirty()
            return game

    def ensure_game_codes(self) -> int:
        with self._lock:
            assigned = self._inner.ensure_game_codes()
            if assigned:
                self._set_dirty()
            return assigned

    def game_id_by_code(self, code: str) -> str | None:
        with self._lock:
            return self._inner.game_id_by_code(code)

    def put_game_version(self, game: Game) -> None:
        with self._lock:
            self._inner.put_game_version(game)
            self._set_dirty()

    def get_game(self, game_id: str) -> Game | None:
        with self._lock:
            return self._inner.get_game(game_id)

    def get_game_version(self, game_id: str, version: int) -> Game | None:
        with self._lock:
            return self._inner.get_game_version(game_id, version)

    def list_games(self, *, include_unpublished: bool = False) -> list[Game]:
        with self._lock:
            return self._inner.list_games(include_unpublished=include_unpublished)

    def set_game_published(self, game_id: str, published: bool) -> None:
        with self._lock:
            self._inner.set_game_published(game_id, published)
            self._set_dirty()

    def delete_game(self, game_id: str) -> None:
        with self._lock:
            self._inner.delete_game(game_id)
            self._set_dirty()

    def delete_game_version(
        self, game_id: str, version: int, *, allow_latest: bool = False
    ) -> None:
        """Deletes one version via the in-memory store; the next save drops the
        version's document (Firestore) or JSON record (file). Guards (latest,
        pinned matches) are the inner store's."""
        with self._lock:
            self._inner.delete_game_version(
                game_id, version, allow_latest=allow_latest
            )
            self._set_dirty()

    def put_match(self, match: Match) -> None:
        with self._lock:
            self._inner.put_match(match)
            self._set_dirty()

    def get_match(self, match_id: str) -> Match | None:
        with self._lock:
            return self._inner.get_match(match_id)

    def get_community_match(self, game_id: str, player_count: int) -> Match | None:
        with self._lock:
            return self._inner.get_community_match(game_id, player_count)

    def get_random_lobby(self, game_id: str, player_count: int, elo_floor: int, *, caller_id: str, tester: bool = False) -> Match | None:
        with self._lock:
            return self._inner.get_random_lobby(game_id, player_count, elo_floor, caller_id=caller_id, tester=tester)

    def get_random_opening_for_user(self, user_id: str, game_id: str, player_count: int) -> Match | None:
        with self._lock:
            return self._inner.get_random_opening_for_user(user_id, game_id, player_count)

    def list_matches_involving(self, user_id: str) -> list[Match]:
        with self._lock:
            return self._inner.list_matches_involving(user_id)

    def list_matches_for_game(self, game_id: str) -> list[Match]:
        with self._lock:
            return self._inner.list_matches_for_game(game_id)

    def delete_match(self, match_id: str) -> None:
        with self._lock:
            self._inner.delete_match(match_id)
            self._set_dirty()

    def list_all_game_versions(self) -> list[Game]:
        with self._lock:
            return self._inner.list_all_game_versions()

    def list_all_matches(self) -> list[Match]:
        with self._lock:
            return self._inner.list_all_matches()

    def add_game_version_error(self, error: GameVersionError) -> None:
        with self._lock:
            self._inner.add_game_version_error(error)
            self._set_dirty()

    def put_game_server_bug(self, row: dict[str, Any]) -> None:
        with self._lock:
            self._inner.put_game_server_bug(row)
            self._set_dirty()

    def get_game_server_bug(self, bug_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._inner.get_game_server_bug(bug_id)

    def list_game_server_bugs(self, *, examined, limit, after=None):
        with self._lock:
            return self._inner.list_game_server_bugs(
                examined=examined, limit=limit, after=after
            )

    def examine_game_server_bug(self, bug_id, review):
        with self._lock:
            row = self._inner.examine_game_server_bug(bug_id, review)
            if row is not None:
                self._set_dirty()
            return row

    def list_game_version_errors(
        self, *, game_id: str, version: int
    ) -> list[GameVersionError]:
        with self._lock:
            return self._inner.list_game_version_errors(
                game_id=game_id, version=version
            )

    def put_game_test_seeds(self, record: GameTestSeeds) -> None:
        with self._lock:
            self._inner.put_game_test_seeds(record)
            self._set_dirty()

    def get_game_test_seeds(self, game_id: str) -> GameTestSeeds | None:
        with self._lock:
            return self._inner.get_game_test_seeds(game_id)

    def list_game_test_seeds(self) -> list[GameTestSeeds]:
        with self._lock:
            return self._inner.list_game_test_seeds()

    def put_daily_seed_day(self, record: DailySeedDay) -> None:
        with self._lock:
            self._inner.put_daily_seed_day(record)
            self._set_dirty()

    def get_daily_seed_day(self, date: str) -> DailySeedDay | None:
        with self._lock:
            return self._inner.get_daily_seed_day(date)

    def list_daily_seed_days(self) -> list[DailySeedDay]:
        with self._lock:
            return self._inner.list_daily_seed_days()

    def put_daily_seed_attempt(self, record: DailySeedAttempt) -> None:
        with self._lock:
            self._inner.put_daily_seed_attempt(record)
            self._set_dirty()

    def get_daily_seed_attempt(self, match_id: str) -> DailySeedAttempt | None:
        with self._lock:
            return self._inner.get_daily_seed_attempt(match_id)

    def get_daily_seed_attempt_by_user_day(
        self, user_id: str, date: str
    ) -> DailySeedAttempt | None:
        with self._lock:
            return self._inner.get_daily_seed_attempt_by_user_day(user_id, date)

    def put_daily_seed_result(self, record: DailySeedResult) -> None:
        with self._lock:
            self._inner.put_daily_seed_result(record)
            self._set_dirty()

    def get_daily_seed_result(
        self, date: str, user_id: str
    ) -> DailySeedResult | None:
        with self._lock:
            return self._inner.get_daily_seed_result(date, user_id)

    def list_daily_seed_results(self, date: str) -> list[DailySeedResult]:
        with self._lock:
            return self._inner.list_daily_seed_results(date)

    def put_daily_seed_streak(self, record: DailySeedStreak) -> None:
        with self._lock:
            self._inner.put_daily_seed_streak(record)
            self._set_dirty()

    def get_daily_seed_streak(self, user_id: str) -> DailySeedStreak | None:
        with self._lock:
            return self._inner.get_daily_seed_streak(user_id)

    def get_translations(
        self, locale: str, source_hashes: Sequence[str]
    ) -> dict[str, Translation]:
        with self._lock:
            return self._inner.get_translations(locale, source_hashes)

    def put_translations(self, translations: Sequence[Translation]) -> None:
        if not translations:
            return
        with self._lock:
            self._inner.put_translations(translations)
            self._set_dirty()

    def delete_translation(self, locale: str, source_hash: str) -> None:
        with self._lock:
            self._inner.delete_translation(locale, source_hash)
            self._set_dirty()

    def list_translations(self, locale: str | None = None) -> list[Translation]:
        with self._lock:
            return self._inner.list_translations(locale)

    def put_push_subscription(self, subscription: WebPushSubscription) -> None:
        with self._lock:
            self._inner.put_push_subscription(subscription)
            self._set_dirty()

    def get_push_subscription(self, subscription_id: str) -> WebPushSubscription | None:
        with self._lock:
            return self._inner.get_push_subscription(subscription_id)

    def get_push_subscription_by_endpoint(self, endpoint: str) -> WebPushSubscription | None:
        with self._lock:
            return self._inner.get_push_subscription_by_endpoint(endpoint)

    def list_push_subscriptions(self, *, user_id: str) -> list[WebPushSubscription]:
        with self._lock:
            return self._inner.list_push_subscriptions(user_id=user_id)

    def delete_push_subscription(self, subscription_id: str) -> None:
        with self._lock:
            self._inner.delete_push_subscription(subscription_id)
            self._set_dirty()

    def delete_push_subscription_by_endpoint(self, endpoint: str) -> None:
        with self._lock:
            self._inner.delete_push_subscription_by_endpoint(endpoint)
            self._set_dirty()

    def invite_code_is_claimed(self, token: str) -> bool:
        with self._lock:
            return self._inner.invite_code_is_claimed(token)

    def put_invite(self, invite: Invite) -> None:
        with self._lock:
            self._inner.put_invite(invite)
            self._set_dirty()

    def get_invite(self, token: str) -> Invite | None:
        with self._lock:
            return self._inner.get_invite(token)

    def list_invites(
        self, *, created_by_user_id: str | None = None, match_id: str | None = None
    ) -> list[Invite]:
        with self._lock:
            return self._inner.list_invites(
                created_by_user_id=created_by_user_id, match_id=match_id
            )

    def delete_invite(self, token: str) -> None:
        with self._lock:
            self._inner.delete_invite(token)
            self._set_dirty()

    def put_experiment(self, experiment: Experiment) -> None:
        with self._lock:
            self._inner.put_experiment(experiment)
            self._set_dirty()

    def list_experiments(self) -> list[Experiment]:
        with self._lock:
            return self._inner.list_experiments()

    def put_experiment_assignment(self, assignment: ExperimentAssignment) -> None:
        with self._lock:
            self._inner.put_experiment_assignment(assignment)
            self._set_dirty()

    def get_experiment_assignment(
        self, *, user_id: str, experiment_id: str
    ) -> ExperimentAssignment | None:
        with self._lock:
            return self._inner.get_experiment_assignment(
                user_id=user_id, experiment_id=experiment_id
            )

    def list_experiment_assignments(self) -> list[ExperimentAssignment]:
        with self._lock:
            return self._inner.list_experiment_assignments()

    def delete_experiment_assignment(
        self, *, user_id: str, experiment_id: str
    ) -> None:
        with self._lock:
            self._inner.delete_experiment_assignment(
                user_id=user_id, experiment_id=experiment_id
            )
            self._set_dirty()

    def put_experiment_event(self, event: ExperimentEvent) -> None:
        with self._lock:
            self._inner.put_experiment_event(event)
            self._set_dirty()

    def list_experiment_events(self) -> list[ExperimentEvent]:
        with self._lock:
            return self._inner.list_experiment_events()

    def delete_experiment_event(self, event_id: str) -> None:
        with self._lock:
            self._inner.delete_experiment_event(event_id)
            self._set_dirty()

    def get_weekly_players(self, game_id: str) -> dict:
        with self._lock:
            return self._inner.get_weekly_players(game_id)

    def put_weekly_players(self, game_id: str, days: dict) -> None:
        with self._lock:
            self._inner.put_weekly_players(game_id, days)
            self._set_dirty()

    def list_weekly_players(self) -> dict[str, dict]:
        with self._lock:
            return self._inner.list_weekly_players()

    def get_leaderboard(self, game_id: str) -> list[dict]:
        with self._lock:
            return self._inner.get_leaderboard(game_id)

    def put_leaderboard(self, game_id: str, entries: list[dict]) -> None:
        with self._lock:
            self._inner.put_leaderboard(game_id, entries)
            self._set_dirty()

    def get_game_vote(self, game_id: str, user_id: str) -> tuple[GameVote | None, GameVoteTotals]:
        with self._lock:
            return self._inner.get_game_vote(game_id, user_id)

    def put_game_vote(self, vote: GameVote, totals: GameVoteTotals, *, replaces_user_id: str | None = None) -> None:
        with self._lock:
            self._inner.put_game_vote(vote, totals, replaces_user_id=replaces_user_id)
            self._set_dirty()

    def game_vote_totals(self, game_ids: list[str]) -> dict[str, GameVoteTotals]:
        with self._lock:
            return self._inner.game_vote_totals(game_ids)

    def list_game_vote_totals(self) -> list[GameVoteTotals]:
        with self._lock:
            return self._inner.list_game_vote_totals()

    def list_user_game_votes(self, user_id: str) -> list[GameVote]:
        with self._lock:
            return self._inner.list_user_game_votes(user_id)

    def list_game_votes(self, game_id: str) -> list[GameVote]:
        with self._lock:
            return self._inner.list_game_votes(game_id)

    def put_feedback(self, feedback: Feedback) -> None:
        with self._lock:
            self._inner.put_feedback(feedback)
            self._set_dirty()

    def get_feedback(self, feedback_id: str) -> Feedback | None:
        with self._lock:
            return self._inner.get_feedback(feedback_id)

    def list_feedback(self) -> list[Feedback]:
        with self._lock:
            return self._inner.list_feedback()

    def list_recent_feedback(
        self, reporter_user_id: str, *, since: dt.datetime, until: dt.datetime
    ) -> list[Feedback]:
        with self._lock:
            return self._inner.list_recent_feedback(reporter_user_id, since=since, until=until)
