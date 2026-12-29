"""Random-walk testing of a game's server code (v2 Game API, Phase 5).

The tester plays whole matches with the game's own move generators
(`computerMove` / `randomMove`): random player counts from the game's
rules, each player randomly a human or a computer with a random stake, a
random seed per walk. After every call it makes the checks the contract
requires — results the runner accepts, views for every player, payouts
that sum to the pot and go to humans only — and it fuzzes `applyMove`
with malformed moves, which must be rejected with InvalidMove (or
return a valid result), never crash. Game state transitions, generated moves
and views are run twice with
identical arguments and seed: the results must be identical, because
game logic must be deterministic given `ctx.random`.

A walk is fully derived from its seed, so a failing walk replays
exactly. The seeds of failing walks are returned in the report; the
platform stores them on the game and replays them first on the next
run, as regression seeds. If not even one walk finishes within the
exploration budget, the game is reported as too slow. Retained Build
paths are additional checks and never count as exploration.

See docs/server-side-game-api.md (the Testing section).
"""

import hashlib
import json
import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Final

from pydantic import BaseModel, Field, JsonValue

from game_platform.game_logic import (
    GameLogic,
    GameLogicError,
    InvalidMoveError,
)
from game_platform.models import GameRules
from game_platform.public_game_state import uses_public_rules_state

# Malformed moves thrown at applyMove: none of them is a move in any
# reasonable game format, so a correct game rejects each one with
# InvalidMove (returning a valid result instead is also allowed).
_FUZZ_MOVES: Final = (
    None,
    True,
    0,
    "move",
    [],
    {},
    {"__fuzz__": [1, 2, 3]},
)

# A leave/join is attempted on about this share of a walk's steps.
_EVENT_CHANCE: Final = 0.02

# How many distinct failures a report keeps.
MAX_FAILURES: Final = 10

# Private, per-request repair evidence. Keep a representative failure for
# each distinct diagnostic, never game states or whole validation reports.
MAX_REGRESSIONS: Final = 10
MAX_PATH_BYTES: Final = 64 * 1024


class ReplayMove(BaseModel, extra="forbid"):
    player_id: str = Field(min_length=1, max_length=100)
    move: JsonValue


class ReplayPath(BaseModel, extra="forbid"):
    seed: int = Field(strict=True, ge=0, lt=2**32)
    moves: list[ReplayMove] = Field(max_length=1000)


def import_failure(raw: str) -> tuple[str, list[dict]]:
    """Separate private replay paths from the diagnostic shown to Build."""
    try:
        detail = json.loads(raw)["detail"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return "Invalid game verification response", []
    if not isinstance(detail, dict) or "regressions" not in detail:
        return raw[:16000], []
    try:
        paths = detail["regressions"]
        if not isinstance(paths, list) or len(paths) > MAX_REGRESSIONS or not isinstance(detail["error"], str):
            raise ValueError
        validated = [ReplayPath.model_validate(path).model_dump() for path in paths]
        if any(len(json.dumps(path["moves"])) > MAX_PATH_BYTES for path in validated):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        return "Invalid repair evidence in game verification response", []
    return detail["error"][:16000], validated


def remember_path(paths, seed, moves):
    """Keep a bounded prefix even when a single move would exceed the cap.

    The seed always remains available to replay the whole simulation.
    """
    if paths is None or len(paths) >= MAX_REGRESSIONS:
        return
    path = {"seed": seed, "moves": []}
    remaining = MAX_PATH_BYTES
    for entry in moves:
        remaining -= len(json.dumps(entry)) + 2
        if remaining < 0:
            break
        path["moves"].append(entry)
    if path not in paths:
        paths.append(path)

# Stakes the walk's humans randomly play for; the pot is their sum.
_STAKES: Final = (0, 1, 10, 25, 100)

# The budget playerLeft calls get, as in live matches: a playerLeft may
# price its payout with ctx.estimateWinChance (see service.py).
_PLAYER_LEFT_TIME_LIMIT_SECONDS: Final = 2.0


@dataclass(frozen=True, kw_only=True)
class TestFailure:
    """One distinct way the game failed its tests, with everything the
    author (or the AI fix loop) needs to reproduce it: the walk's seed
    replays the whole walk, and [state] / [player_id] / [move] are the
    exact arguments of the failing call. [ctx] is the platform context
    at the time, [arguments] the exact arguments passed, [result] what
    the call returned (when it returned one), and [duration_ms] /
    [memory_used_bytes] what the call cost against its limits."""

    function: str
    message: str
    # The seed of the walk that failed; replaying it reproduces the walk.
    seed: int
    player_count: int
    # Moves completed in the walk when the failure happened.
    move_number: int
    state: JsonValue = None
    player_id: str | None = None
    move: JsonValue = None
    # The last few moves of the walk, oldest first, as {"player_id", "move"}.
    last_moves: tuple[JsonValue, ...] = ()
    # Reproduction detail: the ctx, the exact arguments, what the call
    # returned, and what it cost.
    ctx: JsonValue = None
    arguments: JsonValue = None
    result: JsonValue = None
    duration_ms: float = 0.0
    memory_used_bytes: int = 0
    time_limit_seconds: float = 0.0
    memory_limit_bytes: int = 0


def _state_hash(state: JsonValue) -> str:
    return hashlib.md5(
        json.dumps(state, sort_keys=True, default=str).encode(), usedforsecurity=False
    ).hexdigest()


@dataclass(frozen=True, kw_only=True)
class GameTestReport:
    """The outcome of testing one game's server code."""

    passed: bool
    walks_completed: int
    moves_made: int
    # Distinct states the walks reached, and how many of them were terminal
    # (turn null). Recorded for the /game-test trace metadata.
    states_visited: int = 0
    terminal_states: int = 0
    # True when no walk finished within the time budget.
    too_slow: bool
    failures: tuple[TestFailure, ...] = ()
    # The seeds of the walks that failed, in the order they ran; store
    # them and pass them back as regression seeds on the next run.
    failed_seeds: tuple[int, ...] = ()
    game_schemas: dict[str, JsonValue] | None = None


def test_server_code(
    server_code: str,
    *,
    game_schemas: dict[str, JsonValue],
    game_id: str = "unsaved",
    rules: GameRules,
    regression_seeds: tuple[int, ...] = (),
    build_regressions: list[dict] | None = None,
    budget_seconds: float = 10.0,
    first_walk_budget_seconds: float | None = None,
    max_walks: int = 1000,
    max_moves_per_walk: int = 1000,
    run_seed: int | None = None,
    contract: dict | None = None,
    public_rules_state: bool | None = None,
    sample_observer: Callable[[str, tuple[Any, ...], Any], None] | None = None,
) -> GameTestReport:
    """Tests [server_code] under [rules] with random walks, replaying
    [regression_seeds] first. Never raises for a broken game: every game
    bug becomes a failure in the report."""
    def make_logic():
        if contract:
            from game_platform.game_contract import ContractLogic
            return ContractLogic(server_code, contract, game_schemas=game_schemas,
                                 game_id=game_id, isolate_calls=False)
        return GameLogic(server_code, game_schemas=game_schemas, game_id=game_id, isolate_calls=False)
    public_rules_state = (
        (uses_public_rules_state(True, server_code) if public_rules_state is None else public_rules_state)
        and game_schemas.get("state") == game_schemas.get("view")
        and (not contract or contract["state_schema"] == contract["view_schema"])
    )
    first_walk_budget = max(budget_seconds, first_walk_budget_seconds) \
        if first_walk_budget_seconds is not None else budget_seconds
    throttled = build_regressions is not None and first_walk_budget_seconds is not None
    # Replays are extra checks, never credited as fresh walks. In particular
    # an HTTP client cannot supply a short winning path to replace exploration.
    replay_failures = _check_paths(
        make_logic(), rules, public_rules_state, build_regressions, max_moves_per_walk,
        budget_seconds=budget_seconds,
        cpu_budget=min(first_walk_budget, budget_seconds * len(build_regressions)) if throttled else None,
    ) if build_regressions else []
    # No JavaScript globals from replays may influence the fresh checks.
    logic = make_logic()
    master = random.Random(run_seed)
    started = time.monotonic()
    deadline = started + budget_seconds
    # A throttled Build validator can take two seconds of elapsed time to
    # receive one CPU second. Keep both clocks bounded. Ordinary checks and
    # subsequent walks always use the original elapsed-time budget.
    first_walk_cpu_deadline = time.process_time() + first_walk_budget if throttled else None
    first_walk_deadline = started + first_walk_budget * (2 if throttled else 1)
    walk_seeds = [
        *regression_seeds,
        *(master.getrandbits(32) for _ in range(max_walks)),
    ]
    failures: list[TestFailure] = list(replay_failures)
    seen: set[tuple[str, str]] = set()
    failed_seeds: list[int] = [failure.seed for failure in replay_failures]
    walks_completed = 0
    moves_made = 0
    states_seen: set[str] = set()
    terminal_seen: set[str] = set()
    for seed in walk_seeds:
        if walks_completed >= max_walks or time.monotonic() >= deadline:
            break
        walk = _Walk(
            logic,
            rules=rules,
            seed=seed,
            # A long real game may finish its first complete walk within a
            # separately bounded allowance. Further walks keep the ordinary
            # total budget, so fast imports do not spend this extra time.
            deadline=first_walk_deadline if walks_completed == 0 else deadline,
            cpu_deadline=first_walk_cpu_deadline if walks_completed == 0 else None,
            sample_observer=sample_observer,
            public_rules_state=public_rules_state,
        )
        if walk.run(max_moves_per_walk):
            walks_completed += 1
        moves_made += walk.move_count
        states_seen |= walk.states_seen
        terminal_seen |= walk.terminal_states
        for failure in walk.failures:
            key = (failure.function, failure.message)
            if key not in seen and len(failures) < MAX_FAILURES:
                seen.add(key)
                failures.append(failure)
                if build_regressions is not None:
                    remember_path(build_regressions, seed, walk.actions)
        if walk.failures and seed not in failed_seeds:
            failed_seeds.append(seed)
    too_slow = walks_completed == 0
    if too_slow and not failures:
        failures.append(
            TestFailure(
                function="test",
                message=(
                    "too slow: no random walk finished within the "
                    f"{first_walk_budget:g}-second test budget"
                    + (f" (CPU time, {2 * first_walk_budget:g}s elapsed maximum)" if throttled else "")
                ),
                seed=walk_seeds[0] if walk_seeds else 0,
                player_count=0,
                move_number=0,
            )
        )
    return GameTestReport(
        passed=not failures and not too_slow,
        walks_completed=walks_completed,
        moves_made=moves_made,
        states_visited=len(states_seen),
        terminal_states=len(terminal_seen),
        too_slow=too_slow,
        failures=tuple(failures),
        failed_seeds=tuple(failed_seeds),
    )


def _check_paths(logic, rules, public, paths, max_moves, *, budget_seconds, cpu_budget):
    """Share one allowance across retained paths and any selector reruns.

    Under Build throttling, allow up to two elapsed seconds per CPU second.
    The enclosing validator's process limits still bound the entire request.
    """
    deadline = time.monotonic() + (2 * cpu_budget if cpu_budget is not None else budget_seconds)
    cpu_deadline = time.process_time() + cpu_budget if cpu_budget is not None else None

    def expired():
        return time.monotonic() >= deadline or (cpu_deadline is not None and time.process_time() >= cpu_deadline)

    for path in paths:
        for moves in (path["moves"], ()):
            replay = _Walk(logic, rules=rules, seed=path["seed"], deadline=deadline, cpu_deadline=cpu_deadline,
                           public_rules_state=public, replay_moves=moves)
            completed = not expired() and replay.run(max_moves)
            if replay.failures:
                return replay.failures
            if not completed or expired():
                return [TestFailure(
                    function="test", message="Repair replay exceeded its time budget",
                    seed=path["seed"], player_count=0, move_number=replay.move_count)]
            # If bot behavior changed, also exercise the same seed with the
            # new selectors. Otherwise this replay already did both jobs.
            if not replay.overrode_move:
                break
    return []


def format_failure(failure: TestFailure) -> str:
    """Renders one failure as a reproduction report: what failed, the
    exact call (function, ctx, arguments), what it returned, what it
    cost against its limits, and the seed that replays the walk."""
    lines = [f"{failure.function}: {failure.message}"]
    lines.append(
        f"  seed {failure.seed} (replay the walk with this seed), "
        f"{failure.player_count} players, move {failure.move_number}"
    )
    if failure.ctx is not None:
        lines.append(f"  ctx: {json.dumps(failure.ctx, sort_keys=True)}")
    if failure.arguments is not None:
        lines.append(f"  arguments: {json.dumps(failure.arguments, sort_keys=True)}")
    if failure.result is not None:
        lines.append(f"  result: {json.dumps(failure.result, sort_keys=True)}")
    if failure.time_limit_seconds or failure.memory_limit_bytes:
        lines.append(
            f"  took {failure.duration_ms:.1f} ms "
            f"(limit {failure.time_limit_seconds * 1000:.0f} ms), "
            f"memory {failure.memory_used_bytes} bytes "
            f"(limit {failure.memory_limit_bytes} bytes)"
        )
    if failure.last_moves:
        lines.append(
            "  last moves: "
            + json.dumps(list(failure.last_moves), sort_keys=True)
        )
    return "\n".join(lines)


def format_report(report: "GameTestReport") -> str:
    """Renders a whole test report's failures as reproduction reports,
    one per distinct failure, plus the walk/move totals."""
    parts = [
        f"{report.walks_completed} walks, {report.moves_made} moves"
        + (", too slow" if report.too_slow else "")
    ]
    parts.extend(format_failure(failure) for failure in report.failures)
    return "\n".join(parts)


class _Walk:
    """One random walk: a whole match played by the game's own move
    generators, derived entirely from its seed."""

    def __init__(
        self,
        logic: GameLogic,
        *,
        rules: GameRules,
        seed: int,
        deadline: float,
        cpu_deadline: float | None = None,
        sample_observer: Callable[[str, tuple[Any, ...], Any], None] | None = None,
        public_rules_state: bool = False,
        replay_moves: list | tuple = (),
    ) -> None:
        self._logic = logic
        self._rules = rules
        self._seed = seed
        self._deadline = deadline
        self._cpu_deadline = cpu_deadline
        self._sample_observer = sample_observer
        self._public_rules_state = public_rules_state
        self._rng = random.Random(seed)
        self.failures: list[TestFailure] = []
        self.move_count = 0
        self.states_seen: set[str] = set()
        self.terminal_states: set[str] = set()
        self._call_number = 0
        self.actions: list[JsonValue] = []
        self._replay_moves = replay_moves
        self.overrode_move = False
        self._next_human = 1
        self._next_computer = 1
        count = self._rng.choice(rules.allowed_player_counts)
        solo = self._rng.random() < 0.5
        if rules.supported_match_kinds is not None:
            solo = rules.supports_match_kind("computer") and (
                solo or not any(rules.supports_match_kind(kind) for kind in ("multiplayer", "pass_and_play"))
            )
        self._players = [self._random_player(computer=solo and i > 0) for i in range(count)]
        self._player_count = len(self._players)
        self._pot = sum(player["max_loss"] for player in self._players)

    def _random_player(self, *, computer: bool = False) -> dict[str, Any]:
        if computer:
            number = self._next_computer
            self._next_computer += 1
            return {
                "id": f"computer-{number}",
                "kind": "computer",
                "display_name": f"Computer {number}",
                "picture_url": "",
                "max_loss": 0,
            }
        number = self._next_human
        self._next_human += 1
        return {
            "id": f"human-{number}",
            "kind": "human",
            "display_name": f"Human {number}",
            "picture_url": "",
            "max_loss": self._rng.choice(_STAKES),
        }

    def _ctx(self) -> dict[str, Any]:
        return {
            "players": [dict(player) for player in self._players],
            "pot": self._pot,
            "move_count": self.move_count,
        }

    def _call(
        self, function: str, *args: Any, time_limit_seconds: float | None = None
    ) -> Any:
        seed = (self._seed + self._call_number) % (2**32)
        self._call_number += 1
        return self._logic.call(
            function,
            *args,
            ctx=self._ctx(),
            seed=seed,
            time_limit_seconds=time_limit_seconds,
        )

    def _fail(
        self,
        function: str,
        message: str,
        *,
        state: JsonValue = None,
        player_id: str | None = None,
        move: JsonValue = None,
        arguments: JsonValue = None,
        result: JsonValue = None,
        ctx: JsonValue = None,
    ) -> None:
        """Records a failure with everything needed to reproduce it: the
        walk's seed, the ctx, the exact arguments, what the call returned
        (when it returned one), and what the call cost against its limits.
        Duration/memory come from the last QuickJS call the logic ran."""
        logic = self._logic
        self.failures.append(
            TestFailure(
                function=function,
                message=message,
                seed=self._seed,
                player_count=self._player_count,
                move_number=self.move_count,
                state=state,
                player_id=player_id,
                move=move,
                last_moves=tuple(self.actions[-5:]),
                ctx=ctx if ctx is not None else self._ctx(),
                arguments=arguments,
                result=result if result is not None else logic.last_call_result,
                duration_ms=round(logic.last_call_duration_seconds * 1000, 1),
                memory_used_bytes=logic.last_call_memory_used_bytes,
                time_limit_seconds=logic.last_call_time_limit_seconds,
                memory_limit_bytes=logic.last_call_memory_limit_bytes,
            )
        )

    def _call_or_fail(
        self,
        function: str,
        *args: Any,
        state: JsonValue = None,
        player_id: str | None = None,
        move: JsonValue = None,
        time_limit_seconds: float | None = None,
    ) -> tuple[bool, Any]:
        """One game call; a bug becomes a failure. Returns (ok, result)."""
        try:
            result = self._call(
                function, *args, time_limit_seconds=time_limit_seconds
            )
            if self._sample_observer is not None:
                self._sample_observer(function, args, result)
            return True, result
        except (GameLogicError, InvalidMoveError) as error:
            self._fail(
                function, str(error), state=state, player_id=player_id, move=move,
                arguments=list(args),
            )
            return False, None

    def _check_views(self, state: JsonValue) -> bool:
        """Check each private projection. Public state was validated as rules output."""
        if self._public_rules_state:
            return True
        for player_id in [*(p["id"] for p in self._players), None]:
            ok, result = self._call_or_fail(
                "viewFor", state, player_id, state=state, player_id=player_id
            )
            if not ok:
                return False
            if not self._check_deterministic("viewFor", result, state, player_id, state=state):
                return False
        return True

    def _check_deterministic(
        self, function: str, result: Any, *args: Any, state: JsonValue = None
    ) -> bool:
        """Re-runs the call that just produced [result] with the same
        arguments and seed; the results must be identical."""
        self._call_number -= 1  # the re-run reuses the original call's seed
        try:
            again = self._call(function, *args)
        except (GameLogicError, InvalidMoveError) as error:
            self._fail(
                function,
                f"non-deterministic: the first call succeeded but the "
                f"identical re-run failed: {error}",
                state=state,
                arguments=list(args),
                result=result,
            )
            return False
        if again != result:
            self._fail(
                function,
                "non-deterministic: two identical calls returned "
                "different results",
                state=state,
                arguments=list(args),
                result=result,
            )
            return False
        return True

    def run(self, max_moves: int) -> bool:
        """Plays the walk out. Returns False only when the time budget
        cut it short; a walk that fails its checks still ran to its end."""
        ok, result = self._call_or_fail("newMatch")
        if not ok:
            return True
        if not self._check_deterministic("newMatch", result):
            return True
        state: JsonValue = result.get("state")
        turn: list[str] | None = result.get("turn")
        self._note_state(state, turn)
        if not self._check_views(state):
            return True
        steps = 0
        while turn is not None:
            if steps >= max_moves:
                break
            if time.monotonic() >= self._deadline or (
                    self._cpu_deadline is not None and time.process_time() >= self._cpu_deadline):
                return False
            steps += 1
            event = self._maybe_event(state)
            if event is not None:
                failed, state, turn = event
                if failed or not self._players:
                    return True
                self._note_state(state, turn)
                continue
            ok, state, turn = self._step(state, turn)
            if not ok:
                return True
            self._note_state(state, turn)
        return True

    def _note_state(self, state: JsonValue, turn: list[str] | None) -> None:
        digest = _state_hash(state)
        self.states_seen.add(digest)
        if turn is None:
            self.terminal_states.add(digest)

    def _maybe_event(
        self, state: JsonValue
    ) -> tuple[bool, JsonValue, list[str] | None] | None:
        """Attempts a random join or leave for this step; returns
        (failed, state, turn) when one happened, else None."""
        if self._rng.random() >= _EVENT_CHANCE or len(self._players) < 2:
            return None
        humans = [p for p in self._players if p["kind"] == "human" and p.get("active", True)]
        if (
            self._rules.allows_leave_mid_match
            and humans
            and self._logic.has("playerLeft")
        ):
            return self._leave(state)
        if (
            self._rules.allows_join_mid_match
            and not any(p["kind"] == "computer" for p in self._players)
            and len(self._players) < max(self._rules.allowed_player_counts)
            and self._logic.has("playerJoined")
        ):
            return self._join(state)
        return None

    def _leave(
        self, state: JsonValue
    ) -> tuple[bool, JsonValue, list[str] | None]:
        humans = [p for p in self._players if p["kind"] == "human" and p.get("active", True)]
        leaver = self._rng.choice(humans)
        ok, result = self._call_or_fail(
            "playerLeft",
            state,
            leaver["id"],
            state=state,
            player_id=leaver["id"],
            time_limit_seconds=_PLAYER_LEFT_TIME_LIMIT_SECONDS,
        )
        if not ok:
            return True, state, None
        # Compare the full leave result using the same budget and seed.
        self._call_number -= 1
        ok, again = self._call_or_fail("playerLeft", state, leaver["id"], state=state,
                                     player_id=leaver["id"],
                                     time_limit_seconds=_PLAYER_LEFT_TIME_LIMIT_SECONDS)
        if not ok or again != result:
            if ok:
                self._fail("playerLeft", "non-deterministic leave result", state=state,
                           player_id=leaver["id"], arguments=[state, leaver["id"]],
                           result=result)
            return True, state, None
        self._pot -= sum((result.get("payouts") or {}).values())
        leaver["active"] = False
        self.move_count += 1
        self.actions.append({"player_id": leaver["id"], "move": {"type": "player_left"}})
        new_state = result.get("state")
        new_turn = result.get("turn")
        if not self._check_views(new_state):
            return True, state, None
        return False, new_state, new_turn

    def _join(
        self, state: JsonValue
    ) -> tuple[bool, JsonValue, list[str] | None]:
        joiner = self._random_player()
        # The ctx for playerJoined includes the joiner; the roster is
        # restored if the call fails.
        self._players.append(joiner)
        ok, result = self._call_or_fail(
            "playerJoined", state, joiner["id"], state=state, player_id=joiner["id"]
        )
        if not ok:
            self._players.pop()
            return True, state, None
        if not self._check_deterministic("playerJoined", result, state, joiner["id"], state=state):
            self._players.pop()
            return True, state, None
        self._pot += joiner["max_loss"]
        new_state: JsonValue = result.get("state")
        new_turn: list[str] | None = result.get("turn")
        if not self._check_views(new_state):
            return True, state, None
        return False, new_state, new_turn

    def _step(
        self, state: JsonValue, turn: list[str]
    ) -> tuple[bool, JsonValue, list[str] | None]:
        """One move of the walk; (ok, state, turn). A failure stops the
        walk (ok is False)."""
        mover = self._rng.choice(turn)
        if not self._fuzz(state, mover):
            return False, state, turn
        source = "computerMove" if self._rng.random() < 0.5 else "randomMove"
        if not self._logic.has(source):
            other = "randomMove" if source == "computerMove" else "computerMove"
            if self._logic.has(other):
                source = other
            else:
                self._fail(
                    "computerMove",
                    "the game defines neither computerMove nor randomMove, "
                    "so its matches cannot be play-tested",
                    state=state,
                    player_id=mover,
                )
                return False, state, turn
        ok, move = self._call_or_fail(
            source, state, mover, state=state, player_id=mover
        )
        if not ok:
            return False, state, turn
        if not self._check_deterministic(source, move, state, mover, state=state):
            return False, state, turn
        historical = False
        if self.move_count < len(self._replay_moves):
            saved = self._replay_moves[self.move_count]
            if saved["player_id"] != mover:
                # A corrected transition changed whose turn it is.
                self._replay_moves = ()
            elif saved["move"] != move:
                self.overrode_move = True
                historical = True
                move = saved["move"]
        try:
            result = self._call("applyMove", state, mover, move)
        except InvalidMoveError as error:
            if historical:
                # A repair may disallow a previously accepted move. Stop the
                # historical branch only if it is no longer offered. The
                # outer loop also runs this seed with today's selectors.
                view = state
                if not self._public_rules_state:
                    ok, view = self._call_or_fail("viewFor", state, mover, state=state, player_id=mover)
                    if not ok:
                        return False, state, turn
                offered = view.get("legal_moves") if isinstance(view, dict) else None
                if not isinstance(offered, list) or move not in offered:
                    return True, state, None
                source = "offered regression"
            # The game's own move generator produced a move its applyMove
            # rejects: a game bug, not a player's fault.
            self._fail(
                "applyMove",
                f"the game's own {source} move was rejected: {error}",
                state=state,
                player_id=mover,
                move=move,
                arguments=[state, mover, move],
            )
            return False, state, turn
        except GameLogicError as error:
            self.actions.append({"player_id": mover, "move": move})
            self._fail(
                "applyMove",
                str(error),
                state=state,
                player_id=mover,
                move=move,
                arguments=[state, mover, move],
            )
            return False, state, turn
        if self._sample_observer is not None:
            self._sample_observer("applyMove", (state, mover, move), result)
        if not self._check_deterministic(
            "applyMove", result, state, mover, move, state=state
        ):
            return False, state, turn
        self._pot -= sum((result.get("payouts") or {}).values())
        self.move_count += 1
        self.actions.append({"player_id": mover, "move": move})
        new_state: JsonValue = result.get("state")
        new_turn: list[str] | None = result.get("turn")
        if not self._check_views(new_state):
            return False, state, turn
        return True, new_state, new_turn

    def _fuzz(self, state: JsonValue, mover: str) -> bool:
        """Malformed moves must be rejected with InvalidMove (or return
        a valid result), never crash the game."""
        for move in self._rng.sample(_FUZZ_MOVES, 2):
            try:
                self._call("applyMove", state, mover, move)
            except InvalidMoveError:
                pass
            except GameLogicError as error:
                self._fail(
                    "applyMove",
                    f"a malformed move crashed the game instead of being "
                    f"rejected with InvalidMove: {error}",
                    state=state,
                    player_id=mover,
                    move=move,
                    arguments=[state, mover, move],
                )
                return False
        return True
