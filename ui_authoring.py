"""Server-owned declarative play tests for a recorded game submission."""

import contextvars
import json
import os
import signal
import subprocess
import sys
import time
from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field

from game_platform import game_builder_javascript, game_traces as traces
from game_platform.declarative_ui import DeclarativeLogic, PlannerError
from game_platform.game_contract import ContractLogic
from game_platform.game_logic import GameLogicError, InvalidMoveError
from game_platform.game_ui_actions import Action, check_event, exercise_opening_bid, scene_event, ui_message
from game_platform.observability import log_event

MAX_PLAY_EVENTS = 16
MAX_REPLAY_BATCH_BYTES = 512 * 1024
MAX_REPLAY_BYTES = 32 * 1024 * 1024
OPENING_POLICY_OPT_IN = "BUILDPLAY_INITIAL_WIN_POLICY_PILOT"
OPENING_POLICY_MOVES = 200
OPENING_POLICY_SEARCH_SECONDS = 1.5
OPENING_POLICY_WORKER_TIMEOUT = 3
OPENING_POLICY_CLAIM_SECONDS = 5
RESTART_SEED_CANDIDATES = 6
RESTART_SEED_PLIES = 200
RESTART_SEED_SECONDS = 1.5
RESTART_SEED_CLAIM_SECONDS = 5


def authoring_seed(index, attempt):
    return 903 + index + 1009 * attempt


def next_seed_ordinal(progress):
    # Legacy progress used the public attempt number as the seed ordinal.
    return progress.get("seed_ordinal", progress["attempt"]) + 1


class ReplayBatch:
    """Append an ordered batch under the submission's private progress row.

    Group entries by scenario and attempt. A start and completed marker
    bracket a replay. Truncation disqualifies evidence that spans that batch.
    The parent row records the game and version on explicit publication.
    """

    def __init__(self, remaining):
        self.remaining = min(remaining, MAX_REPLAY_BATCH_BYTES)
        self.entries = []
        self.truncated = False

    def record(self, entry):
        if self.remaining < 3:
            self.truncated = True
            return
        # ASCII JSON makes the length a UTF-8 byte count and keeps even nested
        # move objects independent of Firestore's nested-field restrictions.
        encoded = json.dumps(entry, separators=(",", ":"))
        cost = len(encoded) + (1 if self.entries else 2)
        if cost > self.remaining:
            self.truncated = True
            return
        self.entries.append(encoded)
        self.remaining -= cost

    def write(self, store, ref, revision):
        if not self.entries:
            return 0
        text = "[" + ",".join(self.entries) + "]"
        store.raw_put(ref.collection("replay").document(f"{revision:08d}"),
                      {"text": text, "truncated": self.truncated})
        return len(text)


class PlayIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    submission_id: str = Field(max_length=32)
    revision: int | None = Field(default=None, ge=0)
    events: list[Action] = Field(default_factory=list, max_length=MAX_PLAY_EVENTS)
    restart: bool = False
    suggest: bool = False


def scenarios(body):
    counts = sorted(body.allowed_player_counts)
    outcomes = {(case.get("expected_outcome") or {}).get("kind") for case in body.unit_tests["cases"]}
    competitive = "win" in outcomes or (counts[-1] > 1 and not outcomes.intersection({"loss", "finished"}))
    passes = [
        {"mode": "pass_and_play", "num_players": count, "winner": seat}
        for count in traces.mode_player_counts(body, traces.MODE_PASS_AND_PLAY)
        for seat in (range(count) if competitive else (None,))
    ]
    computers = [
        {"mode": "against_computers", "num_players": count, "human_player_index": seat}
        for count, seat in traces.step4_required_pairs(body)
    ]
    multiplayer = [
        {"mode": "multiplayer", "num_players": count}
        for count in traces.mode_player_counts(body, traces.MODE_MULTIPLAYER)
    ]
    result = passes + computers + multiplayer
    display_samples = multiplayer or passes or computers
    missing = max(0, len(traces.RESOLUTIONS) - len(result))
    result.extend(display_samples[index % len(display_samples)] for index in range(missing))
    return [
        {**item, "viewport": viewport(index), "orientation": traces.ORIENTATIONS[index % 2]}
        for index, item in enumerate(result)
    ]


def viewport(index):
    display = traces.RESOLUTIONS[index % len(traces.RESOLUTIONS)]
    width, height = sorted((display["width"], display["height"]), reverse=bool(index % 2))
    return {**display, "width": width, "height": height}


def scenario_goal(item):
    if "human_player_index" in item:
        return {"type": "human_move", "player_index": item["human_player_index"]}
    if item.get("winner") is not None:
        return {"type": "win", "player_index": item["winner"]}
    return {"type": "finish"}


class Play:
    def __init__(self, body, progress, replay=None):
        self.body = body
        self.progress = progress
        self.plan = scenarios(body)
        self.logic = ContractLogic(body.server_code, body.unit_tests)
        self.ui = DeclarativeLogic(body.declarative_ui)
        self.replay = replay

    @property
    def current(self):
        return self.plan[self.progress["index"]]

    def record(self, kind, **fields):
        if self.replay is not None:
            self.replay.record({"kind": kind, "scenario": self.progress["index"],
                                "attempt": self.progress["attempt"], **fields})

    def start(self, *, seed_ordinal=None, seed_selection=None):
        self.progress.pop("retry_policy", None)
        self.progress.pop("initial_win_policy", None)
        self.progress.pop("restart_seed_selection", None)
        item = self.current
        human = item.get("human_player_index")
        players = [
            {"id": f"authoring-seat-{i}", "kind": "human" if human is None or human == i else "computer",
             "display_name": f"Seat {i + 1}", "max_loss": 0, "picture_url": ""}
            for i in range(item["num_players"])
        ]
        attempt = self.progress["attempt"]
        if seed_ordinal is None:
            seed_ordinal = attempt
        evidence = {}
        if seed_ordinal != attempt:
            evidence["seed_ordinal"] = seed_ordinal
        else:
            self.progress.pop("seed_ordinal", None)
        if seed_selection:
            evidence["restart_seed_selection"] = seed_selection
        seed = authoring_seed(self.progress["index"], seed_ordinal)
        ctx = {"players": players, "move_count": 0, "pot": 0}
        result = self.logic.call("newMatch", ctx=ctx, seed=seed)
        if result["turn"] is None:
            raise ValueError("The test match ended before any player could act")
        self.check_turn(result, -1)
        self.progress.update(ctx=ctx, seed=seed, result=result, locals=[None] * len(players),
                             failure=None, action_count=0)
        self.progress.update(evidence)
        self.record("start", seed=seed, players=players, pot=ctx["pot"],
                    configuration=item, goal=scenario_goal(item), **evidence)
        self.prepare_turn()

    def seat(self):
        active = self.progress["result"]["turn"][0]
        return next(i for i, p in enumerate(self.progress["ctx"]["players"]) if p["id"] == active)

    def check_turn(self, result, index):
        failure = traces.check_step_result(
            result, index=index,
            strict_single_turn=self.current["mode"] != traces.MODE_MULTIPLAYER,
        )
        if failure:
            raise ValueError(failure["error"])

    def move_result(self, seat, move):
        p = self.progress
        ctx = p["ctx"]
        seed = (p["seed"] + ctx["move_count"]) % 2**32
        result = self.logic.call(
            "applyMove", p["result"]["state"], ctx["players"][seat]["id"], move,
            ctx=ctx, seed=seed,
        )
        self.check_turn(result, ctx["move_count"])
        return result

    def apply_move(self, seat, move):
        p = self.progress
        ctx = p["ctx"]
        result = self.move_result(seat, move)
        seed = (p["seed"] + ctx["move_count"]) % 2**32
        self.record("move", seat=seat, ply=ctx["move_count"], seed=seed, move=move,
                    source="computer" if ctx["players"][seat]["kind"] == "computer" else "ui")
        p["result"] = result
        ctx["move_count"] += 1

    def prepare_turn(self):
        p = self.progress
        ctx = p["ctx"]
        seat = self.seat()
        human = self.current.get("human_player_index")
        while human is not None and seat != human:
            seed = (p["seed"] + ctx["move_count"]) % 2**32
            move = self.logic.call("computerMove", p["result"]["state"], ctx["players"][seat]["id"],
                                   ctx=ctx, seed=seed)
            self.apply_move(seat, move)
            if p["result"]["turn"] is None or ctx["move_count"] >= traces.MAX_MOVES_PER_MATCH:
                p["failure"] = "The computer played without giving the requested human seat a turn. Restart this scenario."
                return
            seat = self.seat()
        p["message"] = ui_message(
            self.logic, p["result"], ctx, seat, (p["seed"] + ctx["move_count"]) % 2**32,
            self.body.declarative_ui["strings"], public_rules_state=self.body.all_state_public,
        )
        p["message"]["test_viewport"] = self.current["viewport"]
        self.set_frame(seat, self.ui.reduce(p["message"], p["locals"][seat]))

    def set_frame(self, seat, frame):
        self.progress["scene"] = frame["scene"]
        self.progress["locals"][seat] = frame.get("local_state")

    def events(self, events):
        p = self.progress
        if p["failure"]:
            raise ValueError("Restart the current scenario before sending another event")
        applied = 0
        for event in events:
            seat = self.seat()
            check_event(p["scene"], event)
            controls = p["scene"].get("controls", [])
            frame = self.ui.reduce({"type": "ui_event", "event": event, "state_changed": p["message"]},
                                   p["locals"][seat])
            self.set_frame(seat, frame)
            self.record("event", seat=seat, event=event)
            applied += 1
            p["action_count"] += 1
            if "make_move" in frame:
                if any(c["id"] == event["id"] and c.get("local_only") for c in controls):
                    raise ValueError("A presentation-only control may not submit a move")
                self.apply_move(seat, frame["make_move"])
                if self.finish_turn():
                    break
            if p["action_count"] >= 4 * traces.MAX_MOVES_PER_MATCH:
                p["failure"] = "The scenario exceeded its UI action limit. Restart it."
                break
        return applied

    def finish_turn(self):
        p = self.progress
        result = p["result"]
        goal = scenario_goal(self.current)
        if goal["type"] == "human_move" or result["turn"] is None:
            outcome = result.get("outcome") or {}
            if goal["type"] == "win":
                target = p["ctx"]["players"][goal["player_index"]]["id"]
                if outcome.get("kind") != "win" or target not in outcome["winner_ids"]:
                    p["failure"] = f"The result did not meet the goal for player index {goal['player_index']}. Restart this scenario."
                    return True
            self.record("completed", moves=p["ctx"]["move_count"], outcome=outcome or None,
                        terminal=result["turn"] is None)
            p["completed"].append({"scenario": p["index"], "moves": p["ctx"]["move_count"],
                                   "outcome": outcome or None})
            p.update(index=p["index"] + 1, attempt=0)
            p.pop("seed_ordinal", None)
            p.pop("restart_seed_selection", None)
            if p["index"] < len(self.plan):
                self.start()
            return True
        if p["ctx"]["move_count"] >= traces.MAX_MOVES_PER_MATCH:
            p["failure"] = "The scenario exceeded its match move limit. Restart it."
            return True
        self.prepare_turn()
        return bool(p["failure"])

    def response(self):
        p = self.progress
        if p["index"] == len(self.plan):
            return {"status": "complete", "completed": p["completed"], "revision": p["revision"]}
        failure = p.get("failure")
        return {
            **({"restart_seed_selection": p["restart_seed_selection"]}
               if "restart_seed_selection" in p else {}),
            "status": "restart_required" if failure else "playing",
            "revision": p["revision"], "scenario": p["index"], "scenario_count": len(self.plan),
            "completed": p["completed"], "configuration": self.current,
            "goal": scenario_goal(self.current), "failure": failure,
            "scene": None if failure else p["scene"],
            "view": None if failure else p["message"]["view"],
            "player_index": None if failure else self.seat(),
            "move_count": p["ctx"]["move_count"],
            "outcome": p["result"].get("outcome") if failure else None,
        }


def progress_ref(store, submission_id):
    return store.ref(traces.TRACE_KIND, "ui:" + submission_id)


def retry_opening(move, choices, attempt, seat, winner):
    """Vary the first round of a failed win scenario using only visible legal moves."""
    if not attempt or winner is None or not isinstance(choices, list) or len(choices) < 2:
        return move
    # Identical bots can produce the same winner on every retry. Rotate the
    # opponents' opening choice and give the requested seat a different one.
    index = (attempt - 1) % len(choices)
    if seat == winner:
        return move if move != choices[index] else choices[(index + 1) % len(choices)]
    return choices[index]


def _policy_move(runner, variation):
    trial = runner.progress
    ctx, seat = trial["ctx"], runner.seat()
    winner = runner.current["winner"]
    computer = (variation % 3 == 0 and seat == winner) or (variation % 3 == 2 and seat != winner)
    callback = "computerMove" if computer else "randomMove"
    if not runner.logic.has(callback):
        callback = "randomMove" if computer else "computerMove"
    seed = (trial["seed"] + ctx["move_count"] + 7919 * variation) % 2**32
    return runner.logic.call(callback, trial["result"]["state"], ctx["players"][seat]["id"],
                             ctx=ctx, seed=seed)


def winning_continuation(runner, *, policy_only=False, opening=False):
    """Try bounded selector variations for a simulated pass-and-play case.

    Return moves or a selector number. Recorded play must still realize each move
    through the actual UI and meet the original goal at the original seed.
    """
    progress = runner.progress
    winner = runner.current.get("winner")
    if winner is None or progress["ctx"]["move_count"] >= 80:
        return {}
    if opening:
        if not policy_only or progress["attempt"] or progress["ctx"]["move_count"]:
            return {}
    elif not progress["attempt"]:
        return {}
    desired = progress["ctx"]["players"][winner]["id"]
    if opening:
        search_seconds, budget, limit = OPENING_POLICY_SEARCH_SECONDS, OPENING_POLICY_MOVES, 80
    elif policy_only:
        search_seconds, budget, limit = 20, 3000, traces.MAX_MOVES_PER_MATCH
    else:
        search_seconds, budget, limit = 1.5, 200, 80
    deadline = time.monotonic() + search_seconds
    try:
        for variation in range(6):
            trial = runner.progress = {**progress, "ctx": dict(progress["ctx"])}
            moves = {}
            while trial["result"]["turn"] is not None:
                played = trial["ctx"]["move_count"] - progress["ctx"]["move_count"]
                if budget <= 0 or time.monotonic() >= deadline:
                    return {}
                if played >= limit:
                    if opening:
                        break
                    return {}
                budget -= 1
                seat = runner.seat()
                move = _policy_move(runner, variation)
                if not policy_only:
                    moves[trial["ctx"]["move_count"]] = move
                runner.apply_move(seat, move)
            if trial["result"]["turn"] is not None:
                continue
            outcome = trial["result"].get("outcome") or {}
            if outcome.get("kind") == "win" and desired in outcome.get("winner_ids", []):
                return {"retry_policy": variation} if policy_only else moves
    except (ValueError, GameLogicError, InvalidMoveError):
        # The normal guided path supplies diagnostics for the actual move.
        return {}
    finally:
        runner.progress = progress
    return {}


def _planner_exit_kind(cause):
    """Keep only a bounded exit category, never the worker command or output."""
    if not isinstance(cause, subprocess.CalledProcessError):
        return "unknown"
    code = cause.returncode
    if code < 0:
        try:
            return signal.Signals(-code).name
        except ValueError:
            return "signal_other"
    return {1: "exit_1", 2: "exit_2"}.get(code, "exit_other")


def suggest_events(body, progress, *, diagnostic=None, initial_policy=None, reject_initial_policy=None):
    """Preview a bot's moves as UI events without advancing recorded play."""
    runner = Play(body, deepcopy(progress))
    scenario = runner.progress["index"]
    desired_winner = runner.current.get("winner")
    policy = None
    if diagnostic is not None and desired_winner is not None:
        policy = progress.get("retry_policy")
    using_initial_policy = (
        diagnostic is not None and desired_winner is not None and policy is None and initial_policy is not None
    )
    if using_initial_policy:
        policy = initial_policy
    plan = winning_continuation(runner) if diagnostic is not None and policy is None else {}
    private_failure = {}
    events = []
    while len(events) < MAX_PLAY_EVENTS:
        trial = runner.progress
        seat = runner.seat()
        ctx = trial["ctx"]
        move_number = ctx["move_count"]
        # Let opponents clear their starting areas before varying their moves.
        # Increase the variation after a redo so the requested seat has a
        # better chance of winning a long match without weakening validation.
        round_number = move_number // len(ctx["players"])
        interval = 2 if trial["attempt"] else 3
        # Even a short game can draw forever between two perfect policies.
        # On retries, diversify the opponent's early replies too. The goal
        # and the validated UI event path remain identical.
        vary_reply = trial["attempt"] and round_number and round_number < 12
        use_computer = (desired_winner in (None, seat) or
                        (not vary_reply and (round_number < 12 or round_number % interval != interval - 1)))
        callback = "computerMove" if use_computer else "randomMove"
        if not runner.logic.has(callback):
            callback = "randomMove" if callback == "computerMove" else "computerMove"
        phase = "rules"
        try:
            if policy is not None:
                move = _policy_move(runner, policy)
            elif move_number in plan:
                move = plan[move_number]
            else:
                move = runner.logic.call(callback, trial["result"]["state"], ctx["players"][seat]["id"],
                                         ctx=ctx, seed=(trial["seed"] + move_number) % 2**32)
            view = trial["message"]["view"]
            if (policy is None and move_number not in plan and not round_number
                    and desired_winner is not None and isinstance(view, dict)):
                choices = view.get("legal_moves")
                move = retry_opening(move, choices, trial["attempt"], seat, desired_winner)
                if move_number == 0:
                    move = exercise_opening_bid(move, choices)
            frame = {"scene": trial["scene"], "local_state": trial["locals"][seat]}
            phase = "presentation"
            # If the search already found another offered legal move, use
            # that path only when a fresh batch would otherwise stall. Replay
            # still checks every event and the original scenario goal.
            alternatives = (view.get("legal_moves") if not events and not plan and policy is None
                            and isinstance(view, dict) else None)
            path = scene_event(runner.ui, trial["message"], frame, move, alternatives=alternatives,
                               budget=180, depth=MAX_PLAY_EVENTS - len(events), return_path=True,
                               diagnose=diagnostic is not None and not events)
            if using_initial_policy and not events and (not path or len(path) > MAX_PLAY_EVENTS):
                raise ValueError("The opening policy has no usable first UI action")
            if len(events) + len(path) > MAX_PLAY_EVENTS:
                break
            phase = "replay"
            runner.events(path)
        except (ValueError, GameLogicError, InvalidMoveError) as exc:
            reason = exc.reason if isinstance(exc, PlannerError) else "failed"
            # A crashed worker says nothing about the saved policy. Do not
            # discard it and start another preview on the same request.
            if using_initial_policy and not events and reason != "worker_exit":
                if reject_initial_policy is not None:
                    reject_initial_policy()
                return suggest_events(body, progress, diagnostic=diagnostic)
            if diagnostic is not None:
                if events or reason == "worker_exit":
                    private_failure.update(phase=phase, reason=reason, event_count=len(events))
                    if reason == "worker_exit":
                        private_failure["exit_kind"] = _planner_exit_kind(exc.__cause__)
                        if private_failure["exit_kind"] == "SIGABRT":
                            marker = game_builder_javascript.aborted_planner_phase(exc.__cause__)
                            if marker:
                                private_failure["worker_phase"] = marker
            # A usable prefix must not trigger Build's suggestion_failure handling.
            if diagnostic is not None and not events:
                area = "rules" if phase == "rules" else "presentation"
                diagnostic.update(area=area, actor=seat, ply=move_number, seed=trial["seed"],
                                  problem=str(exc)[:1200])
                if isinstance(exc, PlannerError):
                    diagnostic["planner_failure"] = exc.reason
                diagnostic["view"] = json.dumps(progress["message"]["view"], ensure_ascii=False)[:1200]
                if area == "presentation" and "no offered UI action" in str(exc):
                    # Only synthetic player-visible input, never hidden server state.
                    replay = {"message": progress["message"], "move": move}
                    if len(json.dumps(replay)) <= 128_000:
                        diagnostic["replay"] = replay
            break
        events.extend(path)
        if trial["index"] != scenario or trial["failure"]:
            break
    if private_failure and sys.exc_info()[0] is None:
        # Keep both the private exception and ambient request ID out of logging.
        event = "guided_play_partial_preview" if events else "guided_play_planner_exit"
        contextvars.Context().run(log_event, event, file_only=True, **private_failure)
    return events


def suggest_deferred_events(store, submission, body, progress, *, target_revision, diagnostic):
    """Authorize a saved opening policy for this live suggestion only."""
    if (os.environ.get(OPENING_POLICY_OPT_IN) != "1" or not target_revision
            or target_revision != submission.get("target_revision")
            or target_revision != progress.get("target_revision") or progress["attempt"] != 0):
        return suggest_events(body, progress, diagnostic=diagnostic)

    fresh = opening_policy_progress(store, submission, body, progress, target_revision=target_revision)
    if fresh is None or fresh.get("initial_win_policy") is None:
        return suggest_events(body, progress if fresh is None else fresh, diagnostic=diagnostic)
    if fresh["ctx"]["move_count"] or fresh.get("action_count"):
        # The opening transaction checked the live target. Advanced previews
        # skip that transaction, so recheck the target before using its selector.
        with store.atomic():
            current = _opening_policy_target_matches(store, body.game_id, target_revision)
        if not current:
            return suggest_events(body, fresh, diagnostic=diagnostic)
    return suggest_events(
        body, fresh, diagnostic=diagnostic, initial_policy=fresh["initial_win_policy"],
        reject_initial_policy=lambda: _discard_initial_policy(store, submission, fresh),
    )


def _opening_policy_target_matches(store, game_id, target_revision):
    game = store.get_game_without_code(game_id)
    return (game is not None and not game.deleted and game.published
            and [game.version, traces._iso(game.updated_at)] == target_revision)


def _discard_initial_policy(store, submission, progress):
    from game_platform.service import ConflictError

    ref = progress_ref(store, submission["id"])
    try:
        with store.atomic():
            row = store.raw_get(ref)
            if not row or row.get("complete") or row.get("game_id"):
                return
            fresh = json.loads(traces._read_chunks(store, ref, row["chunks"]))
            binding = ("index", "attempt", "revision", "seed", "target_revision", "initial_win_policy")
            if any(fresh.get(key) != progress.get(key) for key in binding):
                return
            # Keep the claim so this opening cannot start another scout.
            del fresh["initial_win_policy"]
            chunks = traces._write_chunks(store, ref, traces.canonical_json(fresh))
            store.raw_put(ref, {**row, "chunks": chunks})
    except ConflictError:
        # This result belongs to an older response. A newer batch can decline
        # the selector independently without changing the replay.
        pass


def _long_retry_policy(store, ref, body, revision):
    """Search outside the transaction. Only a selector number crosses back."""
    with store.atomic():
        row = store.raw_get(ref)
        if not row or row.get("complete") or row.get("game_id"):
            return None
        prior = json.loads(traces._read_chunks(store, ref, row["chunks"]))
    if (prior["revision"] != revision or not prior.get("failure") or prior["ctx"]["move_count"] < 80
            or scenarios(body)[prior["index"]].get("winner") is None):
        return None
    return _policy_worker(body, prior["index"], next_seed_ordinal(prior))


def _closed_boolean_move_field(schema):
    """Recognize a complete two-payload move domain."""
    if not isinstance(schema, dict) or not isinstance(schema.get("properties"), dict):
        return None
    properties = schema["properties"]
    if len(properties) != 1:
        return None
    field = next(iter(properties))
    if schema == {"type": "object", "properties": {field: {"type": "boolean"}},
                  "required": [field], "additionalProperties": False}:
        return field
    return None


def _sole_action_restart_offset(body, index, attempt):
    field = _closed_boolean_move_field(body.unit_tests["move_schema"])
    if field is None:
        return None
    deadline = time.monotonic() + RESTART_SEED_SECONDS
    plies = 0
    for offset in range(RESTART_SEED_CANDIDATES):
        progress = {"index": index, "attempt": attempt, "completed": []}
        runner = Play(body, progress)
        if runner.current["mode"] != "pass_and_play" or runner.current.get("winner") is None:
            return None
        runner.start(seed_ordinal=attempt + offset)
        while progress["index"] == index and not progress["failure"]:
            if plies >= RESTART_SEED_PLIES or time.monotonic() >= deadline:
                return None
            plies += 1
            seat = runner.seat()
            legal = []
            for value in (False, True):
                move = {field: value}
                try:
                    runner.move_result(seat, move)
                except InvalidMoveError:
                    continue
                legal.append(move)
            if len(legal) != 1:
                # A strategic branch at any explored position declines the search.
                return None
            frame = {"scene": progress["scene"], "local_state": progress["locals"][seat]}
            path = scene_event(runner.ui, progress["message"], frame, legal[0],
                               budget=12, depth=1, return_path=True)
            if len(path) != 1 or path[0]["type"] != "tap":
                return None
            runner.events(path)
        if progress["index"] != index:
            return offset
        if progress["result"]["turn"] is not None:
            return None
    return None


def _claim_restart_seed(store, ref, submission, body, revision, target_revision):
    """Give one request per failed revision permission to start a scout."""
    if (revision is None or not body.game_id or not target_revision
            or target_revision != submission.get("target_revision")
            or _closed_boolean_move_field(body.unit_tests["move_schema"]) is None):
        return None
    claim_ref = ref.collection("restart_seed").document(str(revision))
    with store.atomic():
        row = store.raw_get(ref)
        if not row or row.get("complete") or row.get("game_id"):
            return None
        prior = json.loads(traces._read_chunks(store, ref, row["chunks"]))
        if (prior["revision"] != revision or prior.get("target_revision") != target_revision
                or not prior.get("failure") or prior["result"]["turn"] is not None
                or not _opening_policy_target_matches(store, body.game_id, target_revision)):
            return None
        index = prior["index"]
        config = scenarios(body)[index]
        goal = scenario_goal(config)
        if config["mode"] != "pass_and_play" or goal["type"] != "win":
            return None
        outcome = prior["result"].get("outcome") or {}
        target = prior["ctx"]["players"][goal["player_index"]]["id"]
        if outcome.get("kind") == "win" and target in outcome["winner_ids"]:
            return None
        claim = store.raw_get(claim_ref)
        if claim is not None:
            # A duplicate can still perform a regular restart. It cannot launch
            # a second scout, even if the original request has already exited.
            return claim_ref, claim, False
        claim = {"inputs_hash": submission["inputs_hash"], "target_revision": target_revision,
                 "failed_revision": revision, "scenario": index, "failed_attempt": prior["attempt"],
                 "next_seed_ordinal": next_seed_ordinal(prior), "status": "pending",
                 "expires_at": time.time() + RESTART_SEED_CLAIM_SECONDS}
        store.raw_put(claim_ref, claim)
        return claim_ref, claim, True


def _policy_worker(body, index, attempt, *, opening=None, restart_seed=False):
    from game_platform.game_builder_worker import environment

    data = {"body": {key: getattr(body, key) for key in (
        "server_code", "unit_tests", "allowed_player_counts", "all_state_public", "declarative_ui")},
            "index": index, "attempt": attempt}
    bounded = opening is not None or restart_seed
    if bounded:
        data["body"]["supported_match_kinds"] = body.supported_match_kinds
    if opening is not None:
        data["opening"] = opening
    flag, key, limit = "--retry-policy", "retry_policy", 6
    if restart_seed:
        flag, key, limit = "--sole-action-restart-seed", "offset", RESTART_SEED_CANDIDATES
    elif opening is not None:
        flag = "--initial-win-policy"
    try:
        result = subprocess.run([sys.executable, "-m", "game_platform.ui_authoring", flag],
                                input=json.dumps(data).encode(), env=environment(),
                                timeout=OPENING_POLICY_WORKER_TIMEOUT if bounded else 25,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        answer = json.loads(result.stdout)
        policy = answer.get(key) if isinstance(answer, dict) else None
        if type(policy) is int and 0 <= policy < limit:
            return policy
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def opening_policy_progress(store, submission, body, progress, *, target_revision):
    """Scout once for an untouched opening; keep simulated moves out of the replay."""
    if (os.environ.get(OPENING_POLICY_OPT_IN) != "1" or not submission.get("defer_publication")
            or not body.game_id or not target_revision or target_revision != submission.get("target_revision")
            or progress["attempt"] != 0 or progress.get("action_count") != 0
            or progress["ctx"]["move_count"] != 0 or type(progress.get("seed")) is not int):
        return progress
    index = progress["index"]
    config = scenarios(body)[index]
    if config["mode"] != "pass_and_play" or config["num_players"] != 2 or config.get("winner") is None:
        return progress

    from game_platform.service import ConflictError

    ref = progress_ref(store, submission["id"])
    claim_ref = ref.collection("opening_policy").document(str(index))
    opening = {"seed": progress["seed"], "configuration": config}
    binding = {"inputs_hash": submission["inputs_hash"], "target_revision": target_revision,
               "scenario": index, "attempt": 0, "revision": progress["revision"], **opening}

    def read_opening():
        row = store.raw_get(ref)
        if not row or row.get("complete") or row.get("game_id"):
            return None, None
        fresh = json.loads(traces._read_chunks(store, ref, row["chunks"]))
        if (fresh["index"], fresh["attempt"], fresh["revision"], fresh.get("seed"), fresh.get("action_count"),
                fresh["ctx"]["move_count"], fresh["target_revision"]) != (
                index, 0, binding["revision"], opening["seed"], 0, 0, target_revision):
            return None, None
        if not _opening_policy_target_matches(store, body.game_id, target_revision):
            return None, None
        return row, fresh

    try:
        with store.atomic():
            _, fresh = read_opening()
            if fresh is None:
                return None
            claim = store.raw_get(claim_ref)
            if claim is not None:
                if claim.get("binding") != binding:
                    return None
                if claim["status"] == "pending":
                    # A repeat suggestion must still work if the initiating
                    # worker exited. Stock offers supersede the pending scout.
                    store.raw_put(claim_ref, {**claim, "status": "stock"})
                return fresh
            claim = {"binding": binding, "status": "pending", "expires_at": time.time() + OPENING_POLICY_CLAIM_SECONDS}
            store.raw_put(claim_ref, claim)
    except ConflictError:
        return None

    policy = _policy_worker(body, index, 0, opening=opening)
    try:
        with store.atomic():
            row, fresh = read_opening()
            prior = store.raw_get(claim_ref)
            if prior != claim:
                return fresh
            if row is None or fresh is None or time.time() >= claim["expires_at"]:
                store.raw_put(claim_ref, {**claim, "status": "discarded"})
                return fresh
            if policy is not None:
                fresh["initial_win_policy"] = policy
                chunks = traces._write_chunks(store, ref, traces.canonical_json(fresh))
                store.raw_put(ref, {**row, "chunks": chunks})
            store.raw_put(claim_ref, {**claim, "status": "hit" if policy is not None else "miss", "selector": policy})
            return fresh
    except ConflictError:
        return None


def play(store, submission, body, payload, *, target_revision=None):
    ref = progress_ref(store, submission["id"])
    events = [event.model_dump(exclude_none=True) for event in payload.events]
    policy = None
    restart_claim = None
    offset = None
    if submission.get("defer_publication") and payload.restart and not events:
        restart_claim = _claim_restart_seed(store, ref, submission, body, payload.revision, target_revision)
        if restart_claim is None:
            policy = _long_retry_policy(store, ref, body, payload.revision)
        elif restart_claim[2]:
            _, claim, _ = restart_claim
            offset = _policy_worker(body, claim["scenario"], claim["next_seed_ordinal"], restart_seed=True)
            if not offset:
                policy = _long_retry_policy(store, ref, body, payload.revision)
    with store.atomic():
        row = store.raw_get(ref)
        replay_info = row.get("replay") if row else None
        if row is None and submission.get("defer_publication"):
            replay_info = {"format": 1, "bytes": 0, "truncated": False}
        replay = ReplayBatch(MAX_REPLAY_BYTES - replay_info["bytes"]) if replay_info else None
        if row is None:
            if payload.revision is not None or events or payload.restart:
                raise ValueError("Start the test with no revision or events")
            if not any(row.get("passed") for row in traces.rows_for_submission(
                store, submission["id"], kind="server_check"
            )):
                raise ValueError("Run the server check and wait for it to pass first")
            progress = {"index": 0, "attempt": 0, "revision": 0, "completed": [],
                        "target_revision": target_revision}
            runner = Play(body, progress, replay)
            runner.start()
        else:
            progress = json.loads(traces._read_chunks(store, ref, row["chunks"]))
            if row.get("game_id"):
                return progress, {"status": "published", "game_id": row["game_id"], "name": body.name,
                                  "version": row["version"], "completed": progress["completed"]}
            runner = Play(body, progress, replay)
            if (not events and not payload.restart) or progress["index"] == len(runner.plan):
                return progress, runner.response()
            if payload.revision != progress["revision"]:
                return progress, {**runner.response(), "stale_revision": True}
            if payload.restart:
                if events:
                    raise ValueError("Send restart without events")
                seed_ordinal = next_seed_ordinal(progress)
                seed_selection = None
                if restart_claim is not None:
                    claim_ref, claim, acquired = restart_claim
                    binding = (submission["inputs_hash"], progress.get("target_revision"), progress["revision"],
                               progress["index"], progress["attempt"], seed_ordinal)
                    if (claim["status"] == "pending" and store.raw_get(claim_ref) == claim
                            and binding == (claim["inputs_hash"], claim["target_revision"], claim["failed_revision"],
                                            claim["scenario"], claim["failed_attempt"], claim["next_seed_ordinal"])):
                        if (acquired and offset and time.time() < claim["expires_at"]
                                and _opening_policy_target_matches(store, body.game_id, target_revision)):
                            seed_ordinal += offset
                            seed_selection = {"reason": "sole_legal_action_assigned_win", "offset": offset,
                                              "failed_revision": progress["revision"], "scenario": progress["index"],
                                              "failed_attempt": progress["attempt"], "seed_ordinal": seed_ordinal}
                        store.raw_put(claim_ref, {**claim, "status": "selected" if seed_selection else "stock",
                                                  "seed_ordinal": seed_ordinal})
                progress["attempt"] += 1
                runner.start(seed_ordinal=seed_ordinal, seed_selection=seed_selection)
                if policy is not None:
                    progress["retry_policy"] = policy
            else:
                applied = runner.events(events)
            progress["revision"] += 1
        complete = progress["index"] == len(runner.plan)
        chunks = traces._write_chunks(store, ref, traces.canonical_json(progress))
        updated = {"chunks": chunks, "complete": complete}
        if replay is not None:
            written = replay.write(store, ref, progress["revision"])
            updated["replay"] = {**replay_info, "bytes": replay_info["bytes"] + written,
                                 "truncated": replay_info["truncated"] or replay.truncated}
        store.raw_put(ref, updated)
    response = runner.response()
    if events:
        response["events_applied"] = applied
    return progress, response


def _run_policy_worker(flag):
    from types import SimpleNamespace
    from game_platform.game_builder_worker import restrict

    opening = flag == "--initial-win-policy"
    restart_seed = flag == "--sole-action-restart-seed"
    restrict(cpu_seconds=2 if opening or restart_seed else 15)
    request = json.load(sys.stdin)
    candidate = SimpleNamespace(**request["body"])
    if restart_seed:
        try:
            offset = _sole_action_restart_offset(candidate, request["index"], request["attempt"])
        except (ValueError, GameLogicError, InvalidMoveError):
            offset = None
        print(json.dumps({"offset": offset}))
        return
    search = Play(candidate, {"index": request["index"], "attempt": request["attempt"]})
    if opening and (search.current != request["opening"]["configuration"]
                    or request["attempt"] != 0 or search.current["mode"] != "pass_and_play"
                    or search.current["num_players"] != 2 or search.current.get("winner") is None):
        raise ValueError("Invalid opening policy case")
    # Simulation only. The recorded path always runs with per-call isolation.
    search.logic = ContractLogic(candidate.server_code, candidate.unit_tests, isolate_calls=False)
    search.start()
    if opening and search.progress["seed"] != request["opening"]["seed"]:
        raise ValueError("Invalid opening policy seed")
    print(json.dumps(winning_continuation(search, policy_only=True, opening=opening)))


if __name__ == "__main__" and sys.argv[1:] in (
    ["--retry-policy"], ["--initial-win-policy"], ["--sole-action-restart-seed"],
):
    _run_policy_worker(sys.argv[1])
