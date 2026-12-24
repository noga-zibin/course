"""Server-owned declarative play tests for a recorded game submission."""

import json
import subprocess
import sys
import time
from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field

from game_platform import game_traces as traces
from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_contract import ContractLogic
from game_platform.game_logic import GameLogicError, InvalidMoveError
from game_platform.game_ui_actions import Action, check_event, exercise_opening_bid, scene_event, ui_message

MAX_PLAY_EVENTS = 16
MAX_REPLAY_BATCH_BYTES = 512 * 1024
MAX_REPLAY_BYTES = 32 * 1024 * 1024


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

    def start(self):
        self.progress.pop("retry_policy", None)
        item = self.current
        human = item.get("human_player_index")
        players = [
            {"id": f"authoring-seat-{i}", "kind": "human" if human is None or human == i else "computer",
             "display_name": f"Seat {i + 1}", "max_loss": 0, "picture_url": ""}
            for i in range(item["num_players"])
        ]
        seed = 903 + self.progress["index"] + 1009 * self.progress["attempt"]
        ctx = {"players": players, "move_count": 0, "pot": 0}
        result = self.logic.call("newMatch", ctx=ctx, seed=seed)
        if result["turn"] is None:
            raise ValueError("The test match ended before any player could act")
        self.check_turn(result, -1)
        self.progress.update(ctx=ctx, seed=seed, result=result, locals=[None] * len(players),
                             failure=None, action_count=0)
        self.record("start", seed=seed, players=players, pot=ctx["pot"],
                    configuration=item, goal=scenario_goal(item))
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

    def apply_move(self, seat, move):
        p = self.progress
        ctx = p["ctx"]
        seed = (p["seed"] + ctx["move_count"]) % 2**32
        result = self.logic.call(
            "applyMove", p["result"]["state"], ctx["players"][seat]["id"], move,
            ctx=ctx, seed=seed,
        )
        self.check_turn(result, ctx["move_count"])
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


def winning_continuation(runner, *, policy_only=False):
    """Try bounded selector variations for a simulated pass-and-play retry.

    Return moves or a selector number. Recorded play must still realize each move
    through the actual UI and meet the original goal at the original seed.
    """
    progress = runner.progress
    winner = runner.current.get("winner")
    if winner is None or not progress["attempt"] or progress["ctx"]["move_count"] >= 80:
        return {}
    desired = progress["ctx"]["players"][winner]["id"]
    deadline = time.monotonic() + (20 if policy_only else 1.5)
    budget = 3000 if policy_only else 200
    limit = traces.MAX_MOVES_PER_MATCH if policy_only else 80
    try:
        for variation in range(6):
            trial = runner.progress = {**progress, "ctx": dict(progress["ctx"])}
            moves = {}
            while trial["result"]["turn"] is not None:
                played = trial["ctx"]["move_count"] - progress["ctx"]["move_count"]
                if budget <= 0 or played >= limit or time.monotonic() >= deadline:
                    return {}
                budget -= 1
                seat = runner.seat()
                move = _policy_move(runner, variation)
                if not policy_only:
                    moves[trial["ctx"]["move_count"]] = move
                runner.apply_move(seat, move)
            outcome = trial["result"].get("outcome") or {}
            if outcome.get("kind") == "win" and desired in outcome.get("winner_ids", []):
                return {"retry_policy": variation} if policy_only else moves
    except (ValueError, GameLogicError, InvalidMoveError):
        # The normal guided path supplies diagnostics for the actual move.
        return {}
    finally:
        runner.progress = progress
    return {}


def suggest_events(body, progress, *, diagnostic=None):
    """Preview a bot's moves as UI events without advancing recorded play."""
    runner = Play(body, deepcopy(progress))
    scenario = runner.progress["index"]
    desired_winner = runner.current.get("winner")
    policy = progress.get("retry_policy") if diagnostic is not None and desired_winner is not None else None
    plan = winning_continuation(runner) if diagnostic is not None and policy is None else {}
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
        area = "rules"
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
            area = "presentation"
            # If the search already found another offered legal move, use
            # that path only when a fresh batch would otherwise stall. Replay
            # still checks every event and the original scenario goal.
            alternatives = (view.get("legal_moves") if not events and not plan and policy is None
                            and isinstance(view, dict) else None)
            path = scene_event(runner.ui, trial["message"], frame, move, alternatives=alternatives,
                               budget=180, depth=MAX_PLAY_EVENTS - len(events), return_path=True,
                               diagnose=diagnostic is not None and not events)
            if len(events) + len(path) > MAX_PLAY_EVENTS:
                break
            runner.events(path)
        except (ValueError, GameLogicError, InvalidMoveError) as exc:
            if diagnostic is not None and not events:
                diagnostic.update(area=area, actor=seat, ply=move_number, seed=trial["seed"],
                                  problem=str(exc)[:1200],
                                  view=json.dumps(progress["message"]["view"], ensure_ascii=False)[:1200])
                if area == "presentation" and "no offered UI action" in str(exc):
                    # Only synthetic player-visible input, never hidden server state.
                    replay = {"message": progress["message"], "move": move}
                    if len(json.dumps(replay)) <= 128_000:
                        diagnostic["replay"] = replay
            break
        events.extend(path)
        if trial["index"] != scenario or trial["failure"]:
            break
    return events


def _long_retry_policy(store, ref, body, revision):
    """Search outside the transaction. Only a selector number crosses back."""
    from game_platform.game_builder_worker import environment

    with store.atomic():
        row = store.raw_get(ref)
        if not row or row.get("complete") or row.get("game_id"):
            return None
        prior = json.loads(traces._read_chunks(store, ref, row["chunks"]))
    if (prior["revision"] != revision or not prior.get("failure") or prior["ctx"]["move_count"] < 80
            or scenarios(body)[prior["index"]].get("winner") is None):
        return None
    data = {"body": {key: getattr(body, key) for key in (
        "server_code", "unit_tests", "allowed_player_counts", "all_state_public", "declarative_ui")},
            "index": prior["index"], "attempt": prior["attempt"] + 1}
    try:
        result = subprocess.run([sys.executable, "-m", "game_platform.ui_authoring", "--retry-policy"],
                                input=json.dumps(data).encode(), env=environment(), timeout=25,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        answer = json.loads(result.stdout)
        policy = answer.get("retry_policy") if isinstance(answer, dict) else None
        if type(policy) is int and 0 <= policy < 6:
            return policy
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def play(store, submission, body, payload, *, target_revision=None):
    ref = progress_ref(store, submission["id"])
    events = [event.model_dump(exclude_none=True) for event in payload.events]
    policy = None
    if submission.get("defer_publication") and payload.restart and not events:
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
                progress["attempt"] += 1
                runner.start()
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


if __name__ == "__main__" and sys.argv[1:] == ["--retry-policy"]:
    from types import SimpleNamespace
    from game_platform.game_builder_worker import restrict

    restrict(cpu_seconds=15)
    request = json.load(sys.stdin)
    candidate = SimpleNamespace(**request["body"])
    search = Play(candidate, {"index": request["index"], "attempt": request["attempt"]})
    # Simulation only. The recorded path always runs with per-call isolation.
    search.logic = ContractLogic(candidate.server_code, candidate.unit_tests, isolate_calls=False)
    search.start()
    print(json.dumps(winning_continuation(search, policy_only=True)))
