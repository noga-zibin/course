"""Server-owned declarative play tests for a recorded game submission."""

import json
import math
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from game_platform import game_traces as traces
from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_contract import ContractLogic
from game_platform.tools.game_ui_driver import offered_events, ui_message


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: str = Field(max_length=12)
    id: str = Field(max_length=80)
    piece_id: str | None = Field(default=None, max_length=80)
    target_id: str | None = Field(default=None, max_length=80)
    delta: float | None = None
    factor: float | None = None
    value: Annotated[str, Field(max_length=4000)] | int | float | bool | None = None


class PlayIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    secret: str = Field(max_length=200)
    submission_id: str = Field(max_length=32)
    revision: int | None = Field(default=None, ge=0)
    events: list[Action] = Field(default_factory=list, max_length=16)
    restart: bool = False


def scenarios(body):
    counts = sorted(body.allowed_player_counts)
    outcomes = {(case.get("expected_outcome") or {}).get("kind") for case in body.unit_tests["cases"]}
    competitive = "win" in outcomes or (counts[-1] > 1 and not outcomes.intersection({"loss", "finished"}))
    passes = [
        {"mode": "pass_and_play", "num_players": count, "winner": seat}
        for count in counts for seat in (range(count) if competitive else (None,))
    ]
    computers = [
        {"mode": "against_computers", "num_players": count, "human_player_index": seat}
        for count, seat in traces.step4_required_pairs(body)
    ]
    multiplayer = [{"mode": "multiplayer", "num_players": count} for count in counts]
    result = passes + computers + multiplayer
    while len(result) < len(traces.RESOLUTIONS):
        result.append(multiplayer[(len(result) - len(passes) - len(computers)) % len(multiplayer)])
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


def check_event(scene, event):
    if event["type"] != "change":
        if event in offered_events(scene):
            return
        kind = event["type"]
        if kind in ("rotate", "scale"):
            key = "delta" if kind == "rotate" else "factor"
            value = event.get(key, 0)
            if event.keys() == {"type", "id", key} and (
                0 < abs(value) <= 360 if kind == "rotate" else 0 < value <= 100
            ) and any(piece["id"] == event["id"] and not piece.get("hidden")
                      and kind in piece.get("actions", []) for piece in scene.get("pieces", [])):
                return
    else:
        control = next((c for c in scene.get("controls", []) if c["id"] == event["id"]), None)
        value = event.get("value")
        if control and not control.get("disabled") and event.keys() == {"type", "id", "value"}:
            if control.get("kind") == "text" and isinstance(value, str) and len(value) <= 4000:
                return
            if control.get("kind") == "choice" and any(
                type(option["value"]) is type(value) and option["value"] == value
                for option in control.get("options", [])
            ):
                return
            if control.get("kind") == "number" and type(value) in (int, float):
                if math.isfinite(value) and control.get("min", value) <= value <= control.get("max", value):
                    step = control.get("step")
                    base = control.get("min", 0)
                    if not step:
                        return
                    steps = (value - base) / step
                    if math.isfinite(steps):
                        offset = round(steps) * step
                        tolerance = 4 * math.ulp(1.0) * max(abs(value), abs(base), abs(offset))
                        if abs(value - (base + offset)) <= tolerance:
                            return
    raise ValueError("The event is not offered by the current scene")


class Play:
    def __init__(self, body, progress):
        self.body = body
        self.progress = progress
        self.plan = scenarios(body)
        self.logic = ContractLogic(body.server_code, body.unit_tests)
        self.ui = DeclarativeLogic(body.declarative_ui)

    @property
    def current(self):
        return self.plan[self.progress["index"]]

    def start(self):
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
        result = self.logic.call(
            "applyMove", p["result"]["state"], ctx["players"][seat]["id"], move,
            ctx=ctx, seed=(p["seed"] + ctx["move_count"]) % 2**32,
        )
        self.check_turn(result, ctx["move_count"])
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


def play(store, submission, body, payload, *, target_revision=None):
    ref = progress_ref(store, submission["id"])
    events = [event.model_dump(exclude_none=True) for event in payload.events]
    with store.atomic():
        row = store.raw_get(ref)
        if row is None:
            if payload.revision is not None or events or payload.restart:
                raise ValueError("Start the test with no revision or events")
            if not any(row.get("passed") for row in traces.rows_for_submission(
                store, submission["id"], kind="server_check"
            )):
                raise ValueError("Run the server check and wait for it to pass first")
            progress = {"index": 0, "attempt": 0, "revision": 0, "completed": [],
                        "target_revision": target_revision}
            runner = Play(body, progress)
            runner.start()
        else:
            progress = json.loads(traces._read_chunks(store, ref, row["chunks"]))
            if row.get("game_id"):
                return progress, {"status": "published", "game_id": row["game_id"], "name": body.name,
                                  "version": row["version"], "completed": progress["completed"]}
            runner = Play(body, progress)
            if (not events and not payload.restart) or progress["index"] == len(runner.plan):
                return progress, runner.response()
            if payload.revision != progress["revision"]:
                return progress, {**runner.response(), "stale_revision": True}
            if payload.restart:
                if events:
                    raise ValueError("Send restart without events")
                progress["attempt"] += 1
                runner.start()
            else:
                applied = runner.events(events)
            progress["revision"] += 1
        complete = progress["index"] == len(runner.plan)
        chunks = traces._write_chunks(store, ref, traces.canonical_json(progress))
        store.raw_put(ref, {"chunks": chunks, "complete": complete})
    response = runner.response()
    if events:
        response["events_applied"] = applied
    return progress, response
