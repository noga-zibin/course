"""Database-backed coordination for the existing game rules and QuickJS service."""

import datetime as dt
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from dataclasses import replace
from typing import Any, cast
from pydantic import TypeAdapter
from game_platform import tournament
from game_platform.models import Match, User, UserNotification
from game_platform.push import NativeFirstPush, PushMessage, RoutedPushNotifier, route_pushes
from game_platform.user_entity_index import MatchRow

from game_platform.service import (
    GamePlatform,
    ConflictError,
    VerificationCapacityError,
    InvalidRequestError,
    NotFoundError,
    _normalize_identifier,
    VERIFICATION_MAX_STARTS_PER_HOUR,
    VERIFICATION_MAX_STARTS_PER_CLIENT_PER_HOUR,
    VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL,
    VERIFICATION_MAX_ATTEMPTS,
    VERIFICATION_TTL_SECONDS,
    FEEDBACK_ADMIN_LIMIT,
    FEEDBACK_WINDOW,
    RecentFeedback,
)

logger = logging.getLogger(__name__)

# Game runners and their schema validators are cached separately from bytecode.
# Evict the oldest runner when the version count reaches the limit.
LOGIC_CACHE_LIMIT = 2000


def _message_match_id(url):
    from urllib.parse import urlsplit, parse_qs
    parts = urlsplit(url)
    values = parse_qs(parts.fragment or parts.query)
    return next((values[name][0] for name in ("match", "rematch", "replay")
                 if values.get(name)), None)


class OutboxNotifier:
    def __init__(self, store, target, wake=None):
        self.store, self.target = store, target
        self.wake = wake

    def enqueue(self, messages):
        if self.target is None:
            return
        with self.store.atomic():
            work = route_pushes(messages) if isinstance(self.target, RoutedPushNotifier) else messages
            for item in work:
                grouped = isinstance(item, NativeFirstPush)
                message = item.native[0] if grouped else item
                self.store.raw_put(
                    self.store.ref("outbox", secrets.token_hex(16)),
                    {
                        "json": TypeAdapter(type(item)).dump_json(item).decode(),
                        "native_first": grouped,
                        "user_id": message.subscription.user_id,
                        "match_id": _message_match_id(message.url),
                        "due_at": dt.datetime.now(dt.timezone.utc),
                        "attempts": 0,
                    },
                )
            if messages and self.wake:
                self.store._local.uow["after"].append(self.wake)

    def close(self):
        pass


class ScalablePlatform(GamePlatform):
    """Preserves game semantics while moving coordination into Firestore."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._cache_lock = threading.Lock()
        self._delivery = self._push_notifier
        self._stop_workers = threading.Event()
        self._worker_event = threading.Event()
        self._worker_event.set()
        self._timer_lock = threading.Lock()
        self._timer = None
        self._timer_at = float("inf")
        self._push_notifier = OutboxNotifier(
            self._store, self._delivery, self._wake_after
        )
        self._worker = None
        self._store.token_ledger_wake = self._wake_after

    def _wake_after(self, delay=0.1):
        with self._timer_lock:
            if self._stop_workers.is_set():
                return
            target = time.monotonic() + max(0.1, delay)
            if target >= self._timer_at:
                return
            if self._timer:
                self._timer.cancel()
            self._timer_at = target

            def wake():
                with self._timer_lock:
                    self._timer_at = float("inf")
                self._worker_event.set()

            self._timer = threading.Timer(max(0.1, delay), wake)
            self._timer.daemon = True
            self._timer.start()

    def _logic_for(self, game):
        # GameLogic serializes access to its QuickJS context internally.
        with self._cache_lock:
            if (
                len(self._logic_cache) >= LOGIC_CACHE_LIMIT
                and (game.id, game.version) not in self._logic_cache
            ):
                self._logic_cache.pop(next(iter(self._logic_cache)), None)
            return super()._logic_for(game)

    def referrals(self, *, caller_id):
        with self._store.atomic():
            return (
                self._store.list_invites(created_by_user_id=caller_id),
                self._store.list_user_entities("users", caller_id),
            )

    def _normalize_library(self, user):
        """Move this user's legacy saved_game_ids into library entries, once,
        on first touch: a single user's list is small, so no offline job is
        needed. The caller holds the store transaction. Returns the user."""
        if not user.saved_game_ids:
            return user
        from game_platform.scaling_library import LibraryEntry, identity

        for game_id in user.saved_game_ids:
            key = identity(user.id, game_id)
            if self._store._get("libraries", key) is None:
                self._store._put(
                    "libraries",
                    key,
                    LibraryEntry(
                        user_id=user.id, game_id=game_id, saved_at=user.updated_at
                    ),
                )
        user = replace(user, saved_game_ids=())
        self._store.put_user(user)
        return user

    def ensure_library_normalized(self, caller_id):
        """Normalize the caller's legacy library if it still needs it (the
        paged saved-games endpoint calls this before reading entries)."""
        with self._store.atomic():
            self._normalize_library(self._require_user(caller_id))

    def set_saved_game(self, *, caller_id, game_id, saved):
        from game_platform.scaling_library import LibraryEntry, identity

        with self._store.atomic():
            user = self._normalize_library(self._require_user(caller_id))
            key = identity(caller_id, game_id)
            if saved:
                game = self._get_live_game(game_id)
                if not game.published:
                    raise NotFoundError("game not found")
                if self._store._get("libraries", key) is None:
                    self._store._put(
                        "libraries",
                        key,
                        LibraryEntry(
                            user_id=caller_id, game_id=game_id, saved_at=self._clock()
                        ),
                    )
            elif self._store._get("libraries", key) is not None:
                self._store._delete("libraries", key)

    def _saved_games(self, user):
        user = self._normalize_library(user)
        games = [
            self._store.get_game(entry.game_id)
            for entry in self._store.list_user_entities("libraries", user.id)
        ]
        return [
            game
            for game in games
            if game
            and game.is_declarative
            and not game.deleted
            and game.published
        ]

    def save_game(self, *, caller_id, game_id):
        with self._store.atomic():
            self.set_saved_game(caller_id=caller_id, game_id=game_id, saved=True)
            return self._saved_games(self._require_user(caller_id))

    def unsave_game(self, *, caller_id, game_id):
        with self._store.atomic():
            self.set_saved_game(caller_id=caller_id, game_id=game_id, saved=False)
            return self._saved_games(self._require_user(caller_id))

    def send_feedback(self, *, caller_id, kind, target_type, target_id, text, page=None):
        # Two Firestore reads in all: the login check, then one batch with the caller,
        # their daily-limit document, the target and its counters. One commit writes.
        text = self._feedback_text(kind, text)
        if target_type == "platform":
            target_id = ""
        with self._store.atomic():
            caller, record, entries, _ = self._store.feedback_inputs(
                caller_id, target_type, target_id
            )
            if caller is None:
                raise NotFoundError("user not found")
            caller = self._resolve_replaced(caller)
            target_id, name, context = self._feedback_target(
                caller, target_type, target_id, record
            )
            now = self._clock()
            recent = [
                RecentFeedback(
                    id=e["id"],
                    target_type=e["target_type"],
                    target_id=e["target_id"],
                    kind=e["kind"],
                    created_at=e["created_at"],
                )
                for e in entries
            ]
            feedback, repeat = self._new_feedback(
                caller, kind, target_type, target_id, name, text, context, page, recent, now
            )
            kept = [
                e
                for e in entries
                if now - e["created_at"] < FEEDBACK_WINDOW and e["id"] != feedback.id
            ]
            kept.append(
                {
                    "id": feedback.id,
                    "target_type": target_type,
                    "target_id": target_id,
                    "kind": kind,
                    "created_at": feedback.created_at,
                    "doc": None,
                }
            )
            self._store.save_feedback(
                feedback,
                entries=kept,
                replaced_doc=next((e.get("doc") for e in entries if e["id"] == feedback.id), None),
                new=repeat is None,
            )
        return feedback, repeat is None

    def admin_feedback(self, *, kind=None, target_type=None, target_id=None, status=None):
        # Two queries: the newest feedback, and the per-target counters.
        filters = [
            (field, "==", value)
            for field, value in (
                ("kind", kind),
                ("target_type", target_type),
                ("target_id", target_id),
                ("status", status),
            )
            if value is not None
        ]
        rows = self._store.feedback_page(filters=filters, limit=FEEDBACK_ADMIN_LIMIT + 1)
        stats = [
            {
                "target_type": s["target_type"],
                "target_id": s["target_id"],
                "target_name": s.get("target_name", ""),
                "reports": s.get("problem", 0),
                "last_reported_at": s["last_reported_at"],
            }
            for s in self._store.most_reported()
            if s.get("problem")
        ]
        return self._feedback_listing(
            rows[:FEEDBACK_ADMIN_LIMIT], len(rows) > FEEDBACK_ADMIN_LIMIT, stats
        )

    def admin_set_feedback_status(self, *, feedback_id, status, changed_by):
        # One Firestore read: a query for the feedback by id, inside the commit's
        # transaction. Its document keeps its name, so the listing order doesn't change.
        status, changed_by = self._feedback_status_change(status, changed_by)
        feedback = self._store.set_feedback_status(
            feedback_id, status=status, changed_by=changed_by, at=self._clock()
        )
        if feedback is None:
            raise NotFoundError("there is no such feedback")
        return self._feedback_row(feedback)

    def _merge_locked(self, *, source, into):
        from game_platform import scaling_accounts as jobs
        from game_platform.query_store import MOVE_ADAPTER

        # Small account operations retain the normal sign-in flow. Larger ones
        # refuse atomically and use the existing resumable maintenance path.
        ready = self._store.raw_get(
            self._store.collection("meta").document("account_lookups")
        )
        if not ready or not ready.get("ready"):
            raise ConflictError(
                "account lookup migration is required before online merging"
            )
        source, into = self._resolve_replaced(source), self._resolve_replaced(into)
        self._check_merge_deletion(source, into)
        if source.id == into.id:
            raise InvalidRequestError("cannot merge a user into itself")
        store = self._store
        matches = store._list_all(
            "matches", [("historical_participants", "array_contains", source.id)]
        )
        for match in matches:
            if (
                match.status != "over"
                and match.seat_of(source.id)
                and match.seat_of(into.id)
            ):
                raise ConflictError(
                    "wait until shared matches end before merging these accounts"
                )
        if sum(len(m.moves) for m in matches if m.single_player_state is None) > 250:
            raise ConflictError(
                "large account merge requires the resumable maintenance job"
            )
        for row in store._list_all(
            "push_subscriptions", [("user_id", "==", source.id)]
        ):
            store.put_push_subscription(replace(row, user_id=into.id))
        for match in matches:
            jobs._merge_match(store, match, source.id, into.id)
            if match.single_player_state is not None:
                continue
            ref = store.ref("matches", match.id)
            for index, move in enumerate(match.moves):
                if move.made_by_user_id == source.id:
                    store.raw_put(
                        ref.collection("moves").document(f"{index:012}"),
                        {
                            "json": MOVE_ADAPTER.dump_json(
                                replace(move, made_by_user_id=into.id)
                            ).decode()
                        },
                    )
            self._schedule_match(store.get_match(match.id))
        for row in store._list_all(
            "experiment_assignments", [("user_id", "==", source.id)]
        ):
            jobs._merge_assignment(store, row, source.id, into.id)
        for vote in store.list_user_game_votes(source.id):
            jobs.transfer_game_vote(store, vote, into)
        for row in store._list_all("libraries", [("user_id", "==", source.id)]):
            jobs._merge_library(store, row, source.id, into.id)
        for row in store._list_all(
            "invites", [("participants", "array_contains", source.id)]
        ):
            jobs._merge_invite(store, row, source.id, into.id)
        jobs._merge_finalize(store, {"source_id": source.id, "into_id": into.id}, today=self._utc_today())
        return store.get_user(into.id)

    def admin_delete_user(self, user_id):
        from game_platform import scaling_accounts as jobs
        from game_platform.scaling_library import identity

        with self._store.atomic():
            user = self._require_user(user_id)
            if self._resolve_replaced(user).deletion_requested_at is not None:
                raise ConflictError("use the scheduled account deletion or cancel its request first")
            store = self._store
            for match in store.list_matches_involving(user_id):
                if match.owner_user_id == user_id:
                    self._delete_match_and_invites(match.id)
                elif match.status != "over" and match.seat_of(user_id):
                    self.leave_match(caller_id=user_id, match_id=match.id)
            for row in store.list_push_subscriptions(user_id=user_id):
                store.delete_push_subscription(row.id)
            for row in store.list_invites(created_by_user_id=user_id):
                store.delete_invite(row.token)
            for row in store._list_all("libraries", [("user_id", "==", user_id)]):
                store._delete("libraries", identity(user_id, row.game_id))
            for account_id in (user_id, *user.replaced_user_ids):
                for row in store._list_all(
                    "experiment_assignments", [("user_id", "==", account_id)]
                ):
                    store.delete_experiment_assignment(
                        user_id=account_id, experiment_id=row.experiment_id
                    )
                for row in store._list_all(
                    "experiment_events", [("user_id", "==", account_id)]
                ):
                    store.delete_experiment_event(row.id)
            jobs._delete_finalize(store, {"user_id": user_id})

    def _schedule_computer_moves(self, match):
        self._schedule_match(match)

    def _save(self, match, *, payout_order=None):
        saved = super()._save(match, payout_order=payout_order)
        if saved.club_id and saved.status == "over":
            from game_platform.club_play import queue
            queue(self, saved.club_id, self.now())
        self._schedule_match(saved)
        return saved

    def _schedule_match(self, match):
        # One durable job per match. Revision fencing prevents an old job from
        # taking a turn after a human has already changed the match.
        if match.single_player_state is not None:
            ref = self._store.ref("jobs", match.id)
            if self._store.raw_get(ref):
                self._store.raw_put(ref, None)
            return
        game = self._store.get_game_version(match.game_id, match.game_version)
        if game is None or not game.is_declarative:
            ref = self._store.ref("jobs", match.id)
            if self._store.raw_get(ref):
                self._store.raw_put(ref, None)
            return
        computer = (
            game
            and game.server_code
            and match.status == "ongoing"
            and (match.tournament_bots or len(match.active_human_user_ids) == 1)
            and match.turn_of_player_indices
            and any(
                match.seats[i].kind == "computer" for i in match.turn_of_player_indices
            )
        )
        deadline = match.ready_by if match.status == "waiting_for_players" else match.turn_deadline
        ref = self._store.ref("jobs", match.id)
        if computer or deadline:
            row = self._store.raw_get(self._store.ref("matches", match.id))
            self._store.raw_put(
                ref,
                {
                    "kind": "match",
                    "match_id": match.id,
                    "revision": row["revision"],
                    "due_at": self._clock()
                    + dt.timedelta(seconds=max(0.1, self._computer_move_delay_seconds))
                    if computer
                    else deadline,
                    "lease": None,
                    "attempts": 0,
                },
            )
        elif self._store.raw_get(ref):
            self._store.raw_put(ref, None)
        if computer or deadline:
            due = self._store.raw_get(ref)["due_at"]
            delay = max(0.1, (due - self._clock()).total_seconds())
            self._store._local.uow["after"].append(lambda: self._wake_after(delay))

    def resume_computer_moves(self):
        # Pending jobs already persist. Do not enumerate matches at startup.
        if self._worker is None:
            self._worker = threading.Thread(
                target=self._work_loop, name="durable-match-worker", daemon=True
            )
            self._worker.start()

    def close_workers(self):
        self._stop_workers.set()
        self._worker_event.set()
        with self._timer_lock:
            if self._timer:
                self._timer.cancel()
        if self._worker:
            self._worker.join(timeout=15)

    def _work_loop(self):
        while not self._stop_workers.is_set():
            # Prompt local notifications; bounded recovery for another process's
            # committed work or a worker crash, without continuous idle queries.
            self._worker_event.wait(60)
            self._worker_event.clear()
            if self._stop_workers.is_set():
                break
            try:
                self.run_due_jobs()
                if not tournament.backfill_memberships(self._store):
                    self._wake_after(0.1)
                self.run_token_ledger()
                self.run_outbox()
                receipts_enabled = hasattr(self._delivery, "run_receipts") and getattr(
                    self._delivery, "receipts_enabled", True
                )
                if receipts_enabled:
                    self._delivery.run_receipts(limit=10)
                due = []
                for kind in ("jobs", "token_ledger_pending", "outbox", "push_receipts"):
                    if kind == "outbox" and self._delivery is None:
                        continue
                    if kind == "push_receipts" and not receipts_enabled:
                        continue
                    rows = list(
                        self._store.collection(kind)
                        .order_by("due_at")
                        .limit(1)
                        .stream()
                    )
                    if rows:
                        due.append(rows[0].to_dict()["due_at"])
                if due:
                    self._wake_after(
                        max(
                            0.1,
                            (
                                min(due) - dt.datetime.now(dt.timezone.utc)
                            ).total_seconds(),
                        )
                    )
            except Exception:
                logger.exception("durable worker paused after an error")
                self._wake_after(30)

    def run_token_ledger(self, limit=100):
        """Accounting delivery does not depend on optional push delivery."""
        return self._store.flush_token_movements(limit=limit)

    def run_outbox(self, limit=10):
        from google.cloud.firestore_v1.base_query import FieldFilter

        now = dt.datetime.now(dt.timezone.utc)
        for doc in (
            self._store.collection("outbox")
            .where(filter=FieldFilter("due_at", "<=", now))
            .order_by("due_at")
            .limit(limit)
            .stream()
        ):
            token = secrets.token_hex(16)
            try:
                with self._store.atomic():
                    row = self._store.raw_get(doc.reference)
                    if not row or row["due_at"] > now:
                        continue
                    row = {
                        **row,
                        "lease": token,
                        "due_at": dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=60),
                        "attempts": row.get("attempts", 0) + 1,
                    }
                    self._store.raw_put(doc.reference, row)
                if row.get("native_first"):
                    group = TypeAdapter(NativeFirstPush).validate_json(row["json"])
                    remaining, delay = self._delivery.advance(group)
                else:
                    message = TypeAdapter(PushMessage).validate_json(row["json"])
                    if hasattr(self._delivery, "deliver"):
                        self._delivery.deliver(message)
                    else:
                        self._delivery.enqueue([message])
                    remaining, delay = (), 0
                with self._store.atomic():
                    current = self._store.raw_get(doc.reference)
                    if current and current.get("lease") == token:
                        if remaining and isinstance(remaining[0], NativeFirstPush):
                            self._store.raw_put(doc.reference, {
                                **row, "json": TypeAdapter(NativeFirstPush).dump_json(remaining[0]).decode(),
                                "due_at": dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=delay),
                            })
                        else:
                            if remaining:
                                # Commit all browser fallback jobs with completion of the native group.
                                self._push_notifier.enqueue(remaining)
                            self._store.raw_put(doc.reference, None)
            except ConflictError:
                continue
            except Exception:
                logger.exception("push outbox delivery failed: %s", doc.id)

    def stats(self):
        from game_platform.scaling_dashboard import current

        return {
            "schema_version": 2,
            "generated_at": self._clock().isoformat(),
            "counts": self._store.counts(),
            "consistency": "shards read independently; near-real-time",
            "snapshot": current(self._store),
        }

    def experiment_stats(self):
        from game_platform.scaling_experiment_report import current, rebuild

        report = current(self._store)
        if report is not None:
            return report
        # No report has ever been built: build one now instead of refusing.
        # The rebuild is resumable and processes records one at a time in
        # bounded chunks, so driving it to completion here never loads the
        # dataset into memory; it only costs time on this first view. Later
        # views read the published report until an offline rebuild (the
        # scaling_tools experiment-dashboard command) refreshes it.
        for _ in range(100_000):
            if rebuild(self._store, run_id="online", max_records=100)["complete"]:
                break
        else:
            raise RuntimeError("experiment report build did not converge")
        report = current(self._store)
        if report is None:
            raise RuntimeError("experiment report build published nothing")
        return report

    def _advance_tournament_job(self, job, ref, token):
        from game_platform.query_store import QueryStore

        store = cast(QueryStore, self._store)

        def advance():
            current = store.raw_get(ref)
            if not current or current.get("lease") != token:
                return
            if job["kind"] == "club":
                from game_platform.clubs import advance_job
                advance_job(self, job["club_id"])
            else:
                tournament.advance(self, job["tournament_id"])
            final = store.raw_get(ref)
            if final and final.get("lease") == token:
                store.raw_put(ref, None)

        self._retry_transaction(advance)

    def run_due_jobs(self, limit=10):
        from google.cloud.firestore_v1.base_query import FieldFilter
        from game_platform.query_store import QueryStore

        store = cast(QueryStore, self._store)

        # Job due times are written on the platform clock (turn deadlines,
        # computer-move delays), so due-ness is measured on that same clock.
        # The wall clock would call a job due early whenever the two differ,
        # and processing a deadline job early consumes it without ending
        # the match.
        now = self._clock()
        docs = list(
            self._store.collection("jobs")
            .where(filter=FieldFilter("due_at", "<=", now))
            .order_by("due_at")
            .limit(limit)
            .stream()
        )
        for doc in docs:
            token = secrets.token_hex(16)
            try:
                with self._store.atomic():
                    job = self._store.raw_get(doc.reference)
                    if not job or job["due_at"] > now:
                        continue
                    job = {
                        **job,
                        "lease": token,
                        "due_at": now + dt.timedelta(seconds=60),
                        "attempts": job.get("attempts", 0) + 1,
                    }
                    self._store.raw_put(doc.reference, job)
                if job.get("kind") == "tournament_review":
                    tournament.finish_review(self, job["tournament_id"], token, doc.reference)
                    continue
                if job.get("kind") in ("tournament", "club"):
                    self._advance_tournament_job(job, doc.reference, token)
                    continue
                with self._store.atomic():
                    current = self._store.raw_get(doc.reference)
                    if not current or current.get("lease") != token:
                        continue
                    row = self._store.raw_get(
                        self._store.ref("matches", job["match_id"])
                    )
                    if row and row.get("revision") == job["revision"]:
                        match = self._store.get_match(job["match_id"])
                        game = self._store.get_game_version_without_code(
                            match.game_id, match.game_version
                        ) if match else None
                        if match and game and game.is_declarative and (match.status == "ongoing" or match.ready_by):
                            self._run_computer_moves(match.id)
                    final = self._store.raw_get(doc.reference)
                    if final and final.get("lease") == token:
                        self._store.raw_put(doc.reference, None)
            except ConflictError:
                continue
            except Exception:
                logger.exception("durable match job failed: %s", doc.id)
                # Lease expiry permits recovery. Surface poison jobs and stop
                # automatic retries after a bounded number of failures.
                with self._store.atomic():
                    current = self._store.raw_get(doc.reference)
                    if (
                        current
                        and current.get("lease") == token
                        and current.get("attempts", 0) >= 5
                    ):
                        self._store.raw_put(
                            self._store.ref("failed_jobs", doc.id), current
                        )
                        self._store.raw_put(doc.reference, None)
                        if current.get("kind") in ("tournament", "tournament_review"):
                            tournament_id = current["tournament_id"]
                            tournament_ref = store.ref("tournaments", tournament_id)
                            row = store.raw_get(tournament_ref)
                            if row and row.get("tier") == "regular":
                                if row["status"] in ("scheduled", "playing", "review"):
                                    tournament.start_refunds(self, row)
                                    store.raw_put(tournament_ref, row)
                            else:
                                tournament.alert(
                                    self, row or {"id": tournament_id}, "Tournament job failed",
                                    "The tournament worker exhausted its retries. Check the failed job.",
                                )

    def _note_signup(self, user_id: str) -> None:
        note_signup = super()._note_signup
        self._store._local.uow["after"].append(lambda: note_signup(user_id))

    def create_user(self, **kwargs) -> User:
        create = super().create_user
        return self._retry_transaction(lambda: create(**kwargs))

    def accept_chat_invite(self, caller_id: str, code: str) -> User:
        accept = super().accept_chat_invite
        return self._retry_transaction(lambda: accept(caller_id, code))

    def review_player(self, store: str) -> User:
        review = super().review_player
        return self._retry_transaction(lambda: review(store))

    def _has_link_history(self, user_id: str) -> bool:
        # Deleted matches keep participant metadata until cleanup. Usually a
        # single indexed read is enough, and no moves or saves are loaded.
        after, limit = None, 1
        while True:
            docs = self._store._query("matches", [("historical_participants", "array_contains", user_id)],
                                      limit=limit, after=after)
            if any(not doc.to_dict().get("tombstone") for doc in docs):
                return True
            if len(docs) < limit:
                return False
            after, limit = docs[-1].id, 25

    def login_with_linked_account(self, **kwargs):
        login = super().login_with_linked_account
        return self._retry_transaction(lambda: login(**kwargs))

    def authenticate(self, *, user_id: str | None, password: str | None) -> User:
        authenticate = super().authenticate
        if user_id is None or password is None:
            return authenticate(user_id=user_id, password=password)
        return self._retry_transaction(
            lambda: authenticate(user_id=user_id, password=password)
        )

    def _retry_storage_contention(self, operation):
        from google.api_core.exceptions import Aborted
        from game_platform.service import StorageUnavailableError

        try:
            return self._retry_transaction(operation)
        except ConflictError as error:
            # Exhausted transaction retries are temporary. A 409 on sync tells
            # clients to stop uploading and preserve a divergent device branch.
            if not isinstance(error.__cause__, Aborted):
                raise
            raise StorageUnavailableError("Storage temporarily busy. Try again shortly.") from error

    def daily_seed_today(self, *, caller_id: str) -> dict[str, Any]:
        # The first read of a day also finalizes prizes and creates the seed.
        # On contention, discard the candidate and read the winner's commit.
        today = super().daily_seed_today
        result = self._retry_storage_contention(lambda: today(caller_id=caller_id))
        assert result is not None
        return result

    def sync_single_player(self, *, caller_id: str, snapshot: dict, expected_revision: int = 0) -> Match:
        sync = super().sync_single_player
        saved = self._retry_storage_contention(lambda: sync(
            caller_id=caller_id, snapshot=snapshot, expected_revision=expected_revision,
        ))
        assert saved is not None
        return saved

    def make_move(self, *, request_id=None, **kwargs):
        return self._retry_transaction(lambda: self._make_move_once(request_id=request_id, **kwargs))

    def request_rematch(self, *, caller_id: str, match_id: str) -> Match:
        request_rematch = super().request_rematch
        return self._retry_transaction(
            lambda: request_rematch(caller_id=caller_id, match_id=match_id)
        )

    def ready_match(self, *, caller_id: str, match_id: str) -> Match:
        ready = super().ready_match
        saved = self._retry_transaction(lambda: ready(caller_id=caller_id, match_id=match_id))
        assert saved is not None
        return saved

    def join_match(self, **kwargs):
        join_match = super().join_match
        return self._retry_transaction(lambda: join_match(**kwargs))

    def match_community(self, **kwargs):
        match_community = super().match_community
        return self._retry_transaction(lambda: match_community(**kwargs))

    def match_random_opponent(self, *, caller_id, game_id, target_player_count, request_id=None):
        match_opponent = super().match_random_opponent

        def match_once():
            kwargs = {"caller_id": caller_id, "game_id": game_id, "target_player_count": target_player_count}
            if request_id is None:
                return match_opponent(**kwargs)
            ref = self._store.ref("requests", json.dumps([
                "random-opponent", caller_id, game_id, target_player_count, request_id,
            ]))
            previous = self._store.raw_get(ref)
            if previous:
                return self.get_match(previous["match_id"], caller_id=caller_id)
            result = match_opponent(**kwargs)
            self._store.raw_put(ref, {
                "user_id": caller_id,
                "match_id": result.id,
                "expires_at": dt.datetime.now(dt.UTC) + dt.timedelta(days=30),
            })
            return result

        return self._retry_transaction(match_once)

    def get_match(self, match_id, **kwargs):
        get = super().get_match
        return self._retry_transaction(lambda: get(match_id, **kwargs))

    def delete_match(self, *, caller_id: str, match_id: str) -> None:
        delete = super().delete_match
        self._retry_transaction(lambda: delete(caller_id=caller_id, match_id=match_id))

    def _remove_match_in_category(self, caller_id: str, match_id: str, category: MatchRow) -> bool:
        remove = super()._remove_match_in_category
        return bool(self._retry_transaction(lambda: remove(caller_id, match_id, category)))

    def accept_invite(self, *, caller_id: str, token: str, visitor_id: str | None = None) -> Match:
        accept = super().accept_invite
        match = self._retry_transaction(
            lambda: accept(caller_id=caller_id, token=token, visitor_id=visitor_id)
        )
        assert match is not None
        return match

    def view_invite(self, token, **kwargs):
        view = super().view_invite
        return self._retry_transaction(lambda: view(token, **kwargs))

    def subscribe_push(self, **kwargs):
        subscribe = super().subscribe_push
        return self._retry_transaction(lambda: subscribe(**kwargs))

    def clear_notifications(self, *, caller_id: str, through_id: str, native: bool = False) -> list[str]:
        clear = super().clear_notifications
        return self._retry_transaction(lambda: clear(caller_id=caller_id, through_id=through_id, native=native))

    def read_notification(self, *, caller_id: str, notification_id: str,
                          acknowledge_message: bool = True) -> tuple[UserNotification, tuple[str, ...]]:
        read = super().read_notification
        return self._retry_transaction(lambda: read(
            caller_id=caller_id, notification_id=notification_id,
            acknowledge_message=acknowledge_message,
        ))

    def _retry_transaction(self, operation):
        from game_platform.query_store import retry_transaction

        return retry_transaction(self._store, operation)

    def _make_move_once(self, *, request_id=None, **kwargs):
        if request_id is None:
            return super().make_move(**kwargs)
        if not 1 <= len(request_id) <= 128:
            raise InvalidRequestError("request ID must contain 1 to 128 characters")
        scope = json.dumps([kwargs["caller_id"], kwargs["match_id"], request_id])
        payload = json.dumps(kwargs, sort_keys=True, default=lambda x: sorted(x))
        digest = hashlib.sha256(payload.encode()).hexdigest()
        ref = self._store.ref("requests", scope)
        with self._store.atomic():
            previous = self._store.raw_get(ref)
            if previous:
                if previous["digest"] != digest:
                    raise ConflictError(
                        "request ID was already used with different move data"
                    )
                # The current match may include subsequent moves; do not reapply.
                return self.get_match(
                    match_id=kwargs["match_id"], caller_id=kwargs["caller_id"]
                )
            result = super().make_move(**kwargs)
            self._store.raw_put(
                ref,
                {
                    "digest": digest,
                    "match_id": result.id,
                    "user_id": kwargs["caller_id"],
                    "move_count": len(result.moves),
                    "expires_at": dt.datetime.now(dt.timezone.utc)
                    + dt.timedelta(days=30),
                },
            )
            return result

    def start_verification(self, *, kind, identifier, client=None):
        normalized = _normalize_identifier(kind=kind, identifier=identifier)
        now = self._clock()
        ref = self._store.ref("verification_limits", json.dumps([kind, normalized]))
        # Per-client sliding window, and a server-wide count per clock hour (one small
        # document per hour; see VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL).
        client_ref = (
            self._store.ref("verification_limits", json.dumps(["client", client]))
            if client
            else None
        )
        global_ref = self._store.ref(
            "verification_limits", json.dumps(["global", now.strftime("%Y-%m-%dT%H")])
        )
        with self._store.atomic():
            previous = self._store.raw_get(ref) or {}
            starts = [
                t
                for t in previous.get("starts", [])
                if (now - t).total_seconds() < 3600
            ]
            client_starts = [
                t
                for t in ((self._store.raw_get(client_ref) or {}) if client_ref else {}).get("starts", [])
                if (now - t).total_seconds() < 3600
            ]
            sent_this_hour = (self._store.raw_get(global_ref) or {}).get("count", 0)
            if (
                len(client_starts) >= VERIFICATION_MAX_STARTS_PER_CLIENT_PER_HOUR
                or len(starts) >= VERIFICATION_MAX_STARTS_PER_HOUR
            ):
                raise ConflictError("too many codes requested; try again later")
            if sent_this_hour >= VERIFICATION_MAX_STARTS_PER_HOUR_TOTAL:
                raise VerificationCapacityError()
            if client_ref is not None:
                self._store.raw_put(
                    client_ref,
                    {"starts": [*client_starts, now], "expires_at": now + dt.timedelta(hours=1)},
                )
            self._store.raw_put(
                global_ref,
                {"count": sent_this_hour + 1, "expires_at": now + dt.timedelta(hours=2)},
            )
            if previous.get("active_id"):
                self._store.raw_put(
                    self._store.ref("verifications", previous["active_id"]), None
                )
            identity, code = self._new_id(), self._new_verification_code()
            self._store.raw_put(
                self._store.ref("verifications", identity),
                {
                    "kind": kind,
                    "identifier": normalized,
                    "code_hash": hashlib.sha256((identity + code).encode()).hexdigest(),
                    "attempts": 0,
                    "expires_at": now + dt.timedelta(seconds=VERIFICATION_TTL_SECONDS),
                },
            )
            self._store.raw_put(
                ref,
                {
                    "starts": [*starts, now],
                    "active_id": identity,
                    "expires_at": now + dt.timedelta(hours=1),
                },
            )
        return identity, code, normalized

    def _pending_phone_record(self, verification_id):
        record = self._store.raw_get(self._store.ref("verifications", verification_id))
        if (not record or record["kind"] != "phone"
                or record["expires_at"] < self._clock()):
            raise NotFoundError("verification not found or expired")
        if record["attempts"] >= VERIFICATION_MAX_ATTEMPTS:
            raise ConflictError("too many wrong codes; request a new one")
        return record

    def pending_external_phone(self, verification_id):
        with self._store.atomic():
            return self._pending_phone_record(verification_id)["identifier"]

    def finish_external_phone(
        self, verification_id, *, approved, display_name=None, as_user_id=None,
        invite_user_code=None, invite_match_id=None, invite_token=None, campaign_code=None, visitor_id=None,
    ):
        # The provider check happens outside the transaction. Re-read the durable
        # challenge before consuming it, so retries/other instances cannot reuse it.
        ref = self._store.ref("verifications", verification_id)
        with self._store.atomic():
            record = self._pending_phone_record(verification_id)
            if not approved:
                self._store.raw_put(ref, {**record, "attempts": record["attempts"] + 1})
            else:
                result = self.login_with_linked_account(
                    kind="phone", identifier=record["identifier"],
                    display_name=display_name or "",
                    as_user_id=as_user_id, invite_user_code=invite_user_code, invite_match_id=invite_match_id,
                    invite_token=invite_token, campaign_code=campaign_code, visitor_id=visitor_id,
                )
                self._store.raw_put(ref, None)
        if not approved:
            raise InvalidRequestError("wrong code")
        return result

    def verify_code(
        self,
        *,
        verification_id,
        code,
        club=False,
        display_name=None,
        as_user_id=None,
        invite_user_code=None, invite_match_id=None,
        invite_token=None,
        campaign_code=None,
        visitor_id=None,
    ):
        ref = self._store.ref("verifications", verification_id)
        error = None
        with self._store.atomic():
            record = self._store.raw_get(ref)
            if record and (record["kind"] == "club_email") != club:
                raise NotFoundError("verification not found or expired")
            if not record or record["expires_at"] < self._clock():
                if record:
                    self._store.raw_put(ref, None)
                error = NotFoundError("verification not found or expired")
            elif record["attempts"] >= VERIFICATION_MAX_ATTEMPTS:
                self._store.raw_put(ref, None)
                error = ConflictError("too many wrong codes; request a new one")
            elif not hmac.compare_digest(
                record["code_hash"],
                hashlib.sha256((verification_id + code.strip()).encode()).hexdigest(),
            ):
                self._store.raw_put(ref, {**record, "attempts": record["attempts"] + 1})
                error = InvalidRequestError("wrong code")
            else:
                result = self.login_with_linked_account(
                    kind=record["kind"],
                    identifier=record["identifier"],
                    display_name=display_name or "",
                    as_user_id=as_user_id,
                    invite_user_code=invite_user_code,
                    invite_match_id=invite_match_id,
                    invite_token=invite_token,
                    campaign_code=campaign_code,
                    visitor_id=visitor_id,
                )
                self._store.raw_put(ref, None)
        if error:
            raise error  # Commit failed-attempt counters before returning 400.
        return result
