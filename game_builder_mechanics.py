"""Run Build mechanic cases in a bounded process against real game and UI VMs.

A separate JS generator requests one move at a time. Its only inputs are copies
of host observations. Only edge cases can install one schema-checked fixture.
The host always executes the actual transition, renderer and assertions.
"""
from __future__ import annotations

from collections import Counter, deque
import hashlib
import json
from pathlib import Path
import subprocess
import sys

MAX_MECHANICS = 30
MAX_CASES = 60
MAX_STEPS = 2000
MAX_BYTES = 8 * 1024 * 1024
KINDS = ("positive", "negative", "edge")

CASE_INSTRUCTIONS = """Supply 3–60 cases. Fields: mechanic (1-based checklist index), kind
(positive, negative or edge), players (supported count), seed (integer 0..4294967295),
script (JS generator BODY up to 8192 UTF-8 bytes). Cover EACH mechanic with at least
one positive or edge case. Include all three kinds across the suite. Use actual rule
fields and assert a specific consequence of the tested mechanic, including boundaries.
Check tie handling against the chosen rules. Joint winners use kind=win with all
winning IDs, even if everyone wins. A draw means there is no winner.
No server helpers, independent randomness or clock. The host starts every case
from a fresh seeded newMatch. start is {state,turn,view,moves,player,seat,
players,outcome,ply}. state is full synthetic state, turn is player IDs or null, view
is first actor's view, moves is its legal_moves (or legal when present), player is
the actor ID, seat its zero-based index, players the roster, ply the move count.
For random setup evidence, the FIRST request may be
const draws=yield {opening_draws:true}; to read the first 16 raw random values
actually drawn by a replay of this synthetic newMatch (fewer if it used fewer).
Assert the sequence and its effect on start, then make the required real move.
Use seeds in exploration to find a branch. No checkpoint or fixture in that case.
For simultaneous privacy checks, const other = yield {view_for:1}; returns just
the view for synthetic seat 1 at the current ply. Use {view_for:null} for a spectator.
In a private case or probe, yield {view_for:seat,same_view_with:otherState}
to require identical complete projections including choices. Copy the current server
state, swap only genuinely unknown facts while preserving all invariants, and explain
the swap. The comparison costs one extra step and never changes the position.
Compare visible fields against hidden information immediately after a private action,
before the turn passes. Up to 32 view queries per case, including after the final
move. The UI pass independently renders each requested view and reports its visible
pieces, scene labels and actions to the reviewer. In UI tests use
yield {view_for:0,labels:{score:'3'}} to require exact scene label text by ID.
Off-turn, spectator and finished views can only interact with local_only controls.
This returns the usual server view. Queries never advance play. Each move yields the resulting
observation. Example for a game that rotates turns:
let r=start; const m=r.moves[0]; r=yield {move:m}; return r.seat===(start.seat+1)%r.players.length;
Use your game's real mechanics. Return boolean true only on success. Positive and edge must
end with an explicit {move:...}. Its exact move must also work via the UI. Negative
must end with yield {reject:...} for a SCHEMA-VALID illegal move, then return true
after checking the rejection position. For out-of-turn use {reject:move,seat:index}.
Rejection leaves the observation unchanged. For setup only, yield {bot:'randomMove'}
or {bot:'computerMove'} or explicit moves. No more than 1000 requests per case,
2000 total plus up to 2000 repeated plain moves on identical seeded opening paths.
Prefer short paths. Each action uses (seed + ply + 1) modulo 2^32.
For rare branches use kind=edge. ONLY as the first yield, including in a probe, you may
install one test fixture: const s=JSON.parse(JSON.stringify(start.state)); /* arrange s */
const before=yield {fixture:{state:s,seat:actingSeat,ply:moveCount,reason:'why this position is plausible'}};
Derive actingSeat and moveCount for the position. Set every corresponding turn, phase
and actor field in s as well. The host sets the external turn and calls the game's view
for that seat. It never rewrites state or refreshes cached choices. A copied opening can
still point at a different actor. Probe one instance of a shared setup before reusing it.
Keep reason within 350 characters. Supply the entire schema-valid nonterminal state,
including its valid legal_moves when public. The host supplies the roster.
Keep all invariants including counts, ownership, resources and prior scores. Before
submitting, cross-check the complete legal choices and all recorded history against
this position. Trace each transfer, removal and score to its recorded owner and check
that any preceding action was legal given mandatory alternatives. Derive related
fields together. Audit every field inherited from start.state. When moving or
reassigning objects, rebuild or clear dependent setup records, remembered facts,
cached summaries and visibility for all seats and spectators. Repeat this audit
when a rules change starts reading a previously unused field.
For ordered history, start the fixture earlier and play a short legal sequence
so the server generates related fields. If constructing history, first lay out
the turns in order. Derive the actor, ply, placements, sequence IDs and counters
from that same chronology. Never number by current container when IDs record
time. Check each owner's last opportunity to act and account for skipped or extra
actions. Explain the timeline briefly in reason. Check a shared setup BEFORE
submitting it: once accepted, cases are retained across repairs.
The host will label this synthetic. Do not set the result, winner or consequence you are testing.
Explicitly play the triggering move from before, then assert the actual result.
Edge cases and probes can additionally yield up to four {reject:...} checks of
schema-valid illegal choices. A fixture must first play a real legal move, so the
game generates the position being tested. Each rejection returns the unchanged
observation. Then play a legal alternative with {move:...} and check its effect.
Fixtures cannot replace the regular positive or negative cases. They test a transition, not reachability.
The worker finds UI events automatically for the final move. For complex gestures
you can supply an explicit events array of 1–32 UI events with any move. For a
fixture action outside a list of suggestions supply the actual events. Each such
sequence must replay through the UI and emit exactly its move in the UI pass."""


def validate_mechanics(mechanics):
    if (not isinstance(mechanics, list) or not 1 <= len(mechanics) <= MAX_MECHANICS
            or any(not isinstance(m, str) or not m.strip() or len(m) > 500 for m in mechanics)
            or len({" ".join(m.casefold().split()) for m in mechanics}) != len(mechanics)):
        raise ValueError("Supply 1–30 distinct nonempty mechanics of up to 500 characters each.")


def _check_path(events):
    if not isinstance(events, list) or not 1 <= len(events) <= 32 or not all(isinstance(e, dict) for e in events):
        raise ValueError("Supply 1–32 UI event objects in events or omit it.")


def validate_cases(mechanics, cases, *, explore=False):
    validate_mechanics(mechanics)
    if not isinstance(cases, list) or not (len(cases) == 1 if explore else 3 <= len(cases) <= MAX_CASES):
        raise ValueError("Supply 3–60 mechanic cases.")
    required = {"mechanic", "kind", "players", "seed", "script"}
    for index, case in enumerate(cases, 1):
        if (not isinstance(case, dict) or case.keys() - {"events"} != required
                or type(case["mechanic"]) is not int or not 1 <= case["mechanic"] <= len(mechanics)
                or case["kind"] not in KINDS
                or type(case["players"]) is not int or not 1 <= case["players"] <= 10
                or type(case["seed"]) is not int or not 0 <= case["seed"] <= 0xffffffff
                or not isinstance(case["script"], str) or not case["script"].strip()
                or len(case["script"].encode("utf-8")) > 8192):
            raise ValueError(f"Invalid mechanic case {index}. Check index, kind, players, seed and script.")
        if "events" in case:
            _check_path(case["events"])
    if explore:
        return
    missing = set(range(1, len(mechanics) + 1)) - {c["mechanic"] for c in cases if c["kind"] != "negative"}
    if missing:
        raise ValueError(f"Missing positive or edge cases for mechanics {sorted(missing)}.")
    kinds = set(KINDS) - {c["kind"] for c in cases}
    if kinds:
        raise ValueError(f"Missing case kinds: {sorted(kinds)}.")


BRANCH_SEARCH = """
function* findBranch(root, depth, matches) {
    if (!Number.isInteger(depth) || depth < 1 || depth > 8) throw Error("Choose depth 1 to 8");
    let left = 200 - (root.ply - start.ply);
    function* visit(before, path) {
        if (!before.turn || path.length >= depth) return null;
        if (!Array.isArray(before.moves)) throw Error("Branch search needs listed choices");
        for (let i = 0; i < before.moves.length && left >= 2; i++) {
            left -= 2;
            const move = before.moves[i], after = yield {move}, indices = [...path, i];
            if (matches(before, move, after)) return {indices, move, ply:after.ply, outcome:after.outcome};
            const hit = yield* visit(after, indices);
            if (hit) return hit;
            yield {rewind:1};
        }
        return null;
    }
    return yield* visit(root, []);
}
"""


def explore_position(draft, *, players, seed, script, seeds=1, checkpoint=None, ui=False, capture_seat=None):
    if type(seeds) is not int or not 1 <= seeds <= 32:
        return {"error": "Choose 1 to 32 consecutive seeds."}
    if isinstance(script, str) and "findBranch" in script:
        script += "\n" + BRANCH_SEARCH
    case = dict(mechanic=1, kind="positive", players=players, seed=seed, script=script)
    result = _execute(draft, ["Explore"], [case], ui=ui and seeds == 1, explore=seeds,
                      checkpoint=checkpoint, capture_seat=capture_seat)
    return {k: result[k] for k in ("sample", "seed", "error", "ply", "excerpt", "ui_path",
                                     "enabled_before_each_event", "offered_events", "target_move",
                                     "views_checked", "explicit_paths", "opening_draws", "capture", "attempted", "before") if k in result}


def verify(draft, mechanics, cases, *, ui=False):
    return _execute(draft, mechanics, cases, ui=ui, explore=False)


def diagnose_repair(draft, mechanics, cases, first, *, ui):
    """Find another error quickly. A clean suffix can never supply acceptance evidence."""
    if type(first) is not int or not 1 <= first <= len(cases):
        raise ValueError("Choose an existing case for the repair.")
    result = _execute(draft, mechanics, cases, ui=ui, explore=False, diagnostic_start=first)
    if result.get("diagnostic_complete") is True:
        return None
    return {**{k: v for k, v in result.items() if k not in ("evidence", "coverage")}, "ok": False}


def _execute(draft, mechanics, cases, *, ui, explore, checkpoint=None, capture_seat=None, diagnostic_start=None):
    """Never execute untrusted tests, rules or rendering in the host process."""
    try:
        validate_cases(mechanics, cases, explore=explore)
        fields = ("server_code", "allowed_player_counts", "all_state_public", "unit_tests")
        candidate = {key: draft[key] for key in fields if key in draft}
        if ui:
            candidate["declarative_ui"] = draft["declarative_ui"]
        data = json.dumps(dict(draft=candidate, mechanics=mechanics, cases=cases, ui=ui, explore=explore,
                               checkpoint=checkpoint, capture_seat=capture_seat, diagnostic_start=diagnostic_start),
                          allow_nan=False, ensure_ascii=False).encode()
        if len(data) > MAX_BYTES:
            raise ValueError("Mechanic verification input exceeds 8 MiB.")
        result = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).absolute())],
                                env={} if sys.platform == "linux" else None,
                                input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=12 if explore else 70, check=True)
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Mechanic verification timed out. Shorten setup or specify UI events."}
    except subprocess.CalledProcessError as exc:
        status = f"signal {-exc.returncode}" if exc.returncode < 0 else f"status {exc.returncode}"
        return {"ok": False, "error": f"Mechanic verification worker stopped with {status}."}
    except OSError:
        return {"ok": False, "error": "The mechanic verification worker could not start."}
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        return {"ok": False, "error": str(exc)[:1500]}


def _generator(script):
    import quickjs
    from game_platform.game_logic import STACK_LIMIT_BYTES

    vm = quickjs.Context()
    vm.set_memory_limit(32 * 1024 * 1024)
    vm.set_max_stack_size(STACK_LIMIT_BYTES)
    vm.set_time_limit(.1)
    # No Python callbacks. Compile only the generator body, outside the
    # lexical scope of the driver. Advance it with serialized copies.
    create = vm.eval("""(source => {
        Date = undefined;
        Math.random = () => { throw Error("Use the seeded game"); };
        const parse = JSON.parse, encode = JSON.stringify;
        const run = new (function*(){}).constructor("start", '"use strict";\\n' + source);
        let iterator;
        return packet => {
            const step = parse(packet);
            if (!iterator) iterator = run(step);
            const {done, value} = iterator.next(step);
            return encode([done, value]);
        };
    })""")
    advance = create(script)

    def step(observation):
        packet = json.dumps(observation, allow_nan=False, separators=(",", ":"))
        if len(packet) > MAX_BYTES:
            raise ValueError("Observation too large for a mechanic case.")
        raw = advance(packet)
        if not isinstance(raw, str) or len(raw.encode()) > 65536:
            raise ValueError("Each generator request must fit in 64 KiB.")
        return json.loads(raw)
    return step


def _observe(logic, public, result, ctx, seed):
    state, turn = result["state"], result["turn"]
    player = turn[0] if turn else None
    seat = [p["id"] for p in ctx["players"]].index(player) if player else None
    view = state if public else (logic.call("viewFor", state, player, ctx=ctx, seed=seed) if player else None)
    moves = view.get("legal_moves", view.get("legal")) if isinstance(view, dict) else None
    return dict(state=state, turn=turn, view=view, moves=moves, player=player, seat=seat,
                players=ctx["players"], outcome=result.get("outcome"), ply=ctx["move_count"])


def _excerpt(value, size):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))[:size]


def _ui_path(ui, logic, public, case, target, failure, local=None):
    from game_platform.game_ui_actions import offered_events, replay_actions, scene_event, ui_message

    before, ctx, seat, action = target
    message = ui_message(logic, before, ctx, seat, case["seed"], ui.spec.get("strings"),
                         public_rules_state=public)
    frame = ui.reduce(message, local)
    move = action["move"]
    controls = []

    def observe(scene):
        controls.append({c["id"]: not c.get("disabled") for c in scene.get("controls", [])})

    try:
        path = case.get("events", action.get("events"))
        if path is None:
            path = scene_event(ui, message, frame, move, budget=800, depth=16, return_path=True,
                               diagnose=True, distinct_targets=True)
        submitted = replay_actions(ui, message, frame, move, path, distinct_targets=True,
                                   observe=observe)
    except Exception:
        failure["offered_events"] = _excerpt(offered_events(frame["scene"], move)[:32], 1600)
        failure["target_move"] = _excerpt(move, 600)
        raise
    return path, controls, submitted.get("local_state")


def _changed_fields(left, right):
    from game_platform.game_traces import canonical_json

    if not isinstance(left, dict) or not isinstance(right, dict):
        return [] if canonical_json(left) == canonical_json(right) else ["(whole value)"]
    return sorted(k for k in left.keys() | right.keys() if k not in left or k not in right
                  or canonical_json(left[k]) != canonical_json(right[k]))


def _inspect_view(logic, public, ui, result, ctx, seat, seed, request, local=None):
    from game_platform.declarative_ui import visible_pieces
    from game_platform.game_ui_actions import (
        Action, ambiguous_destinations, ambiguous_event, check_event, offered_events, ui_message,
    )

    message = ui_message(logic, result, ctx, seat, seed, ui.spec.get("strings") if ui else None,
                         public_rules_state=public)
    record = {"ply": ctx["move_count"], "seat": seat}
    if "same_view_with" in request:
        other = request["same_view_with"]
        changed = _changed_fields(result["state"], other)
        if public or not isinstance(other, dict) or not changed:
            raise ValueError("same_view_with needs a different private state at this ply.")
        logic.check("state_schema", other)
        # Only the real position drives play. The alternate enters viewFor in
        # an independent VM with the same seat, roster, move count and seed.
        alternate = ui_message(logic, {**result, "state": other}, ctx, seat, seed)["view"]
        fields = _changed_fields(message["view"], alternate)
        if fields:
            raise ValueError("Private projections differ. Check the swap and the information available "
                             "before the reveal. Changed view fields: " + _excerpt(fields, 400))
        record["same_view_checked"] = _excerpt(changed, 400)
    if ui is not None:
        frame = ui.reduce(message, local)
        if request.get("continue_ui"):
            record["continued_from_ply"] = ctx["move_count"] - 1
        # Capture the actual state-change instructions before any local events.
        # A reconnect or reduced-motion render can go straight to the final scene.
        for field in ("timeline", "animations", "last_move_animations"):
            if frame.get(field):
                record[field] = _excerpt(frame[field], 2000)
        # Local navigation starts from the requested seat's real projection.
        # No frame or local state from this check survives into actual play.
        # Match the renderer's idle event gate on each successive scene. Keep
        # the original scene for visibility assertions and defensive probes.
        active = message["acting_for_player_index"] is not None and message["status"] == "ongoing"

        def interactive(scene):
            if active:
                return scene
            return {"controls": [c for c in scene.get("controls", []) if c.get("local_only")]}

        events = request.get("events", [])
        for action in events:
            event = Action.model_validate(action).model_dump(exclude_none=True)
            try:
                check_event(interactive(frame["scene"]), event)
            except ValueError as exc:
                if active:
                    raise
                raise ValueError(f"Event {event['id']} is not offered. Off-turn, spectator and finished "
                                 "views require an enabled local_only control for navigation.") from exc
            if ambiguous_event(event, ambiguous_destinations(frame["scene"])):
                raise ValueError("Overlapping destinations in local UI path.")
            frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                              frame.get("local_state"))
            if "make_move" in frame:
                raise ValueError("Local view events cannot submit a move. Use a real move case instead.")
        scene = frame["scene"]
        if "unavailable_tap" in request:
            # Negative check only. Never forward it to the game, the normal
            # replay path, a browser, or an API. Discard the resulting frame.
            tap = {"type": "tap", "id": request["unavailable_tap"]}
            if tap in offered_events(scene):
                raise ValueError("The supposedly unavailable tap is offered.")
            ignored = ui.reduce({"type": "ui_event", "event": tap, "state_changed": message},
                                frame.get("local_state"))
            if ignored.get("make_move") is not None:
                raise ValueError("The unavailable tap emitted a move.")
            record["unavailable_tap_checked"] = tap["id"]
        pieces = [p for p in visible_pieces(scene).values() if p.get("opacity", 1) > 0]
        labels = {label["id"]: label["text"] for label in scene.get("labels", [])}
        if labels:
            record["labels"] = _excerpt(labels, 600)
        if "labels" in request:
            actual = {key: labels.get(key) for key in request["labels"]}
            if request["labels"] != actual:
                raise ValueError("Rendered scene label mismatch: " + _excerpt(actual, 800))
            record["labels_checked"] = actual
        enabled_scene = interactive(scene)
        if events or "unavailable_tap" in request:
            record["local_path"] = _excerpt(events, 600)
            record["visible_pieces"] = _excerpt([[p["id"], p["type"], p.get("text")] for p in pieces], 1600)
            record["offered_taps"] = _excerpt([e["id"] for e in offered_events(enabled_scene)
                                               if e["type"] == "tap"], 600)
        if "visible" in request:
            by_id = {p["id"]: p for p in pieces}
            if set(request["visible"]) - by_id.keys():
                raise ValueError("Expected visible piece missing after local UI events.")
            record["visible_checked"] = _excerpt([by_id[key] for key in request["visible"]], 1200)
        record.update(
            acting=message["acting_for_player_index"],
            controls=sum(not c.get("disabled") for c in enabled_scene.get("controls", [])),
            targets=sum(not t.get("disabled") for t in enabled_scene.get("targets", [])),
            actionable_pieces=sum(bool(p.get("actions") or p.get("move_targets")) for p in pieces) if active else 0,
            drop_choices=sum(len(p.get("move_targets", [])) for p in pieces) if active else 0,
            piece_types=_excerpt(Counter(p["type"] for p in pieces), 320),
            piece_text_counts=_excerpt(Counter(p.get("text", "") for p in pieces), 320),
        )
    return message["view"], record


def _settlement_checks(logic, target, result, seed):
    """Replay the real terminal action with synthetic platform balances and rosters."""
    before, ctx, seat, action = target
    actor = ctx["players"][seat]["id"]
    winners = set((result.get("outcome") or {}).get("winner_ids", []))
    roster = [p["id"] for p in ctx["players"]]
    # Cover all humans, no payable winner, and a subset of payable winners.
    human_sets = [roster]
    if winners and winners != set(roster):
        human_sets.append([pid for pid in roster if pid not in winners])
    if len(winners) > 1:
        human_sets.append([pid for pid in roster if pid != next(p for p in roster if p in winners)])
    probes = []
    for humans in human_sets:
        players = [{**p, "kind": "human" if p["id"] in humans else "computer"} for p in ctx["players"]]
        pot = 101
        replay = logic.call("applyMove", before["state"], actor, action["move"],
                            ctx={**ctx, "players": players, "pot": pot},
                            seed=(seed + ctx["move_count"] + 1) & 0xffffffff)
        if any(replay.get(k) != result.get(k) for k in ("state", "turn", "outcome")):
            raise ValueError("Platform balances or seat types changed the result of the same terminal move.")
        recipients = [pid for pid in humans if pid in winners] or humans
        share, remainder = divmod(pot, len(recipients))
        expected = {pid: share + (i < remainder) for i, pid in enumerate(recipients)}
        if replay.get("payouts") != expected:
            raise ValueError("Use standard platform settlement for the terminal outcome. "
                             "Keep in-game scores separate and omit custom payouts.")
        probes.append({"pot": pot, "human_seats": [i for i, pid in enumerate(roster) if pid in humans],
                       "payouts_by_seat": [expected.get(pid, 0) for pid in roster]})
    return probes


def _fixture(value, ctx, logic, limit):
    if not isinstance(value, dict) or value.keys() != {"state", "seat", "ply", "reason"}:
        raise ValueError("A fixture requires only state, seat, ply and reason.")
    state, seat, ply, reason = (value[k] for k in ("state", "seat", "ply", "reason"))
    if (not isinstance(state, dict) or type(seat) is not int or not 0 <= seat < len(ctx["players"])
            or type(ply) is not int or not 0 <= ply < limit or not isinstance(reason, str)
            or not 1 <= len(reason.strip()) <= 350):
        raise ValueError("Use a valid fixture seat, move count and brief reason.")
    logic.check("state_schema", state)
    return {"state": state, "turn": [ctx["players"][seat]["id"]]}, {**ctx, "move_count": ply}


def _array_totals(state):
    # Arithmetic evidence only. Which fields, if any, represent conserved
    # quantities depends on the rules and must be checked independently.
    return {key: sum(values) for key, values in list(state.items())[:24]
            if len(key) <= 40 and isinstance(values, list) and values
            and all(type(n) is int and abs(n) <= 2**31 for n in values)}


def _opening_draws(logic, ctx, seed, original):
    """Instrument only a second, disposable initialization in the synthetic worker."""
    from game_platform.game_contract import ContractLogic

    if type(seed) is not int or not 0 <= seed < 2**32 or ctx["move_count"] != 0:
        raise ValueError("Opening evidence requires a synthetic numeric seed at ply zero.")
    probe = ContractLogic(logic._server_code, logic.contract, isolate_calls=False)
    probe.load()
    # Keep the recorder in the VM. There is no Python callback and the
    # original game and its uninstrumented replay remain authoritative.
    read = probe._context.eval("""(() => {
        const next = __random, encode = JSON.stringify, seen = [];
        Math.random = __random = function() {
            const value = next();
            if (seen.length < 16) seen.push(value);
            return value;
        };
        return () => encode(seen);
    })()""")
    replayed = probe.call("newMatch", ctx=ctx, seed=seed)
    if json.dumps(replayed, sort_keys=True) != json.dumps(original, sort_keys=True):
        raise ValueError("Traced newMatch differed from the original initialization.")
    draws = json.loads(read())
    if (not isinstance(draws, list) or len(draws) > 16
            or any(type(x) not in (float, int) or not 0 <= x < 1 for x in draws)):
        raise ValueError("Invalid opening evidence.")
    return draws


class _OpeningReplay:
    """Count identical seeded prefixes within this verification only. Never cache results."""

    def __init__(self):
        self.seen = set()
        self.repeated = 0

    def repeats(self, seed, players, trace):
        key = (seed, players, trace.digest())
        if key in self.seen and self.repeated < MAX_STEPS:
            self.repeated += 1
            return True
        self.seen.add(key)
        return False


def _run_case(case, logic, public, ui, budget, failure, *, explore=False, checkpoint=None, capture_seat=None,
              opening_replay=None):
    from game_platform.game_logic import InvalidMoveError
    from game_platform.game_traces import MAX_MOVES_PER_MATCH
    from game_platform.game_walkthrough import _players

    seed = case["seed"]
    if checkpoint is not None:
        if not explore or explore != 1:
            raise ValueError("Only single-seed exploration can resume a rehearsal.")
        ctx, result = checkpoint["ctx"], checkpoint["result"]
    else:
        ctx = {"players": _players(case["players"]), "pot": 0, "move_count": 0}
        result = logic.call("newMatch", ctx=ctx, seed=seed)
    generate = _generator(case["script"])
    trace = hashlib.sha256()
    prefix = None
    rejection_keys = []
    target_key = None

    def record_request(value):
        trace.update(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n")
        failure["failed_requests_hash"] = trace.hexdigest()

    def step(frame):
        nonlocal prefix
        done, request = generate(frame)
        if not done:
            if case["kind"] == "edge":
                prefix = trace.hexdigest()
            record_request(["request", request])
        return done, request

    recent = deque(maxlen=4)
    history = deque(maxlen=8)
    target = None
    negative = case["kind"] == "negative"
    rejected = []
    inspected = []
    explicit_paths = []
    fixture = None
    opening = None
    first = True
    previous_ui = target_local = None

    def continued_local(query, seat):
        if "continue_ui" not in query:
            return None
        if query["continue_ui"] is not True or previous_ui is None or previous_ui[0] != seat:
            raise ValueError("continue_ui:true requires the same seat's immediately preceding explicit UI move.")
        return previous_ui[1]

    while True:
        ply = ctx["move_count"]
        failure["ply"] = ply
        observation = _observe(logic, public, result, ctx, seed)
        failure["excerpt"] = _excerpt({"turn": observation["turn"], "outcome": observation["outcome"],
                                       "player_ids": [p["id"] for p in ctx["players"]],
                                       "recent": list(recent), "moves": _excerpt(observation["moves"], 700),
                                       "view": _excerpt(observation["view"], 850), "state": result["state"]}, 3000)
        if result["turn"] is not None and (not result["turn"] or observation["moves"] == []):
            if fixture is not None and target is None and observation["moves"] == []:
                raise ValueError(f"Fixture seat {fixture['seat']} has an empty legal move list before any play. "
                                 "Check that the state actor, phase, resources and cached choices agree "
                                 "with that seat. The host sets the external turn only.")
            raise ValueError("Ongoing position has no active player or an empty legal move list.")
        if target:
            failure["before"] = _excerpt(target[0]["state"], 1000)
        done, request = step(observation)
        if first and not done and isinstance(request, dict) and request.keys() == {"opening_draws"}:
            if request["opening_draws"] is not True or checkpoint is not None or budget < 1:
                raise ValueError("Opening evidence requires opening_draws:true and a fresh match.")
            budget -= 1
            opening = _opening_draws(logic, ctx, seed, result)
            done, request = step(opening)
        first = False
        while not done and isinstance(request, dict) and "view_for" in request:
            if request.keys() - {"view_for", "events", "unavailable_tap", "visible", "labels", "continue_ui",
                                 "same_view_with"}:
                raise ValueError("Unsupported view query field.")
            viewer = request["view_for"]
            if viewer is not None and (type(viewer) is not int or not 0 <= viewer < len(ctx["players"])):
                raise ValueError("Use a synthetic seat index or null for the spectator.")
            if "events" in request:
                _check_path(request["events"])
            if "labels" in request:
                labels = request["labels"]
                if (not isinstance(labels, dict) or not 1 <= len(labels) <= 16
                        or any(not 1 <= len(k) <= 80 or not isinstance(v, str) for k, v in labels.items())
                        or len(json.dumps(labels, ensure_ascii=False).encode()) > 1200):
                    raise ValueError("Specify 1–16 label IDs with expected text, up to 1200 bytes total.")
            ids = request.get("visible", [])
            if not isinstance(ids, list) or len(ids) > 16 or ("visible" in request and not ids):
                raise ValueError("Specify 1–16 visible piece IDs.")
            checked_ids = ids + ([request["unavailable_tap"]] if "unavailable_tap" in request else [])
            if any(not isinstance(k, str) or not 1 <= len(k) <= 80 for k in checked_ids):
                raise ValueError("Use nonempty UI IDs up to 80 characters.")
            cost = 1 + len(request.get("events", [])) + int("unavailable_tap" in request)
            cost += int("same_view_with" in request)
            if len(inspected) >= 32 or budget < cost:
                raise ValueError("Too many view queries. Check only relevant seats and positions.")
            budget -= cost
            view, record = _inspect_view(logic, public, ui, result, ctx, viewer, seed, request,
                                         continued_local(request, viewer))
            inspected.append(record)
            done, request = step(view)
        if done:
            if explore:
                sample = {"sample": _excerpt(request, 5000), "ply": ply}
                if opening is not None:
                    sample["opening_draws"] = opening
                if inspected:
                    sample["views_checked"] = inspected
                if explicit_paths:
                    sample["explicit_paths"] = explicit_paths
                if capture_seat is not None:
                    from game_platform.game_ui_actions import ui_message
                    message = ui_message(logic, result, ctx, capture_seat, seed, ui.spec.get("strings"),
                                         public_rules_state=public)
                    scene = ui.reduce(message)["scene"]
                    sample["capture"] = {**message, "state": {}, "view": scene}
                elif ui is not None and target and "move" in target[3]:
                    path, controls, _ = _ui_path(ui, logic, public, case, target, failure, target_local)
                    sample.update(ui_path=_excerpt(path, 2000), enabled_before_each_event=_excerpt(controls, 2000))
                return sample, budget
            if request is not True:
                raise ValueError("Mechanic assertion failed. Return boolean true after checking the result.")
            final = "reject" if negative else "move"
            if target is None or final not in target[3]:
                raise ValueError(f"End this case with an explicit yield {{{final}:...}} before returning true.")
            break
        if ply >= MAX_MOVES_PER_MATCH:
            raise ValueError("Too many moves in one match. Shorten setup.")
        # Only a plain forward action can qualify for repeated-prefix credit.
        # Wait until the selected move, acting seat and ply are in the trace.
        plain = (opening_replay is not None and fixture is None and isinstance(request, dict)
                 and request.keys() in ({"move"}, {"bot"}))
        if not plain:
            if budget <= 0:
                raise ValueError("Too many mechanic actions. Shorten setup.")
            budget -= 1
        if isinstance(request, dict) and request.keys() == {"fixture"}:
            if opening is not None:
                raise ValueError("A fixture cannot establish a seeded opening.")
            if (not explore and case["kind"] != "edge") or target is not None or fixture is not None or inspected:
                raise ValueError("Only an edge case or probe may start with one fixture.")
            fixture = request["fixture"]
            result, ctx = _fixture(fixture, ctx, logic, MAX_MOVES_PER_MATCH)
            failure["synthetic"] = True
            continue
        if explore and isinstance(request, dict) and request.keys() == {"rewind"}:
            distance = request["rewind"]
            if type(distance) is not int or not 1 <= distance <= len(history):
                raise ValueError(f"Rewind by 1–8 moves within saved history ({len(history)} available).")
            for _ in range(distance):
                result, ctx, recent = history.pop()
            target = None
            previous_ui = None
            failure.pop("attempted", None)
            continue
        if result["turn"] is None:
            raise ValueError("Test requested another action after the match ended. The host stops here. "
                             "Assert turn=null and the outcome. Test rejection during active play.")
        if not isinstance(request, dict) or request.keys() not in (
                {"move"}, {"move", "events"}, {"move", "events", "continue_ui"},
                {"bot"}, {"reject"}, {"reject", "seat"}):
            raise ValueError("Yield {move:...}, {reject:...} or {bot:'randomMove'|'computerMove'}.")
        if "events" in request:
            _check_path(request["events"])
            budget -= len(request["events"])
            if budget < 0:
                raise ValueError("Explicit UI paths exceed the mechanic action budget.")
        seat = request.get("seat", observation["seat"])
        if type(seat) is not int or not 0 <= seat < case["players"]:
            raise ValueError("Seat must be a zero-based player index.")
        player = ctx["players"][seat]["id"]
        next_seed = (seed + ply + 1) & 0xffffffff
        if "bot" in request:
            if request["bot"] not in ("randomMove", "computerMove"):
                raise ValueError("Use a supported move selector.")
            move = logic.call(request["bot"], result["state"], player, ctx=ctx, seed=next_seed)
        else:
            move = request.get("reject", request.get("move"))
        if case["kind"] == "edge":
            # Bind the same action to every earlier request, regardless of
            # whether this specific action is expected to succeed or fail.
            target_key = hashlib.sha256(json.dumps(
                [prefix, ply, seat, move], sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()).hexdigest()
        record_request(["action", ply, seat, move])
        if plain and not opening_replay.repeats(seed, case["players"], trace):
            if budget <= 0:
                raise ValueError("Too many mechanic actions. Shorten setup.")
            budget -= 1
        failure["attempted"] = _excerpt(move, 500)
        if "reject" in request and fixture and ply == fixture["ply"]:
            raise ValueError("First play a legal setup move so the game generates the choices under test.")
        if (fixture and "reject" not in request and observation["moves"] is not None
                and move not in observation["moves"] and "events" not in request):
            raise ValueError("Use a move offered from the fixture position. For a legal manual choice "
                             "outside the suggestions include events with that move for mandatory UI replay.")
        target = result, ctx, seat, request
        try:
            after = logic.call("applyMove", result["state"], player, move, ctx=ctx, seed=next_seed)
        except InvalidMoveError as exc:
            if "reject" not in request:
                raise ValueError(f"Game rejected a requested move: {str(exc)[:500]}") from exc
            if exc.rejected_call_report is None:
                raise ValueError("Negative example must pass move schema and be rejected by game rules.") from exc
            if explore or case["kind"] == "edge":
                if len(rejected) >= 4:
                    raise ValueError("At most four rejection checks per edge case or probe.")
                rejected.append({"seat": seat, "ply": ply, "move": failure["attempted"]})
                if target_key:
                    rejection_keys.append(target_key)
                continue
            if not negative:
                raise ValueError("Use a negative or edge case to check rejection.")
            done, answer = step(observation)
            if not done or answer is not True:
                raise ValueError("Return true after the expected rejection. No further moves allowed.")
            break
        if "reject" in request:
            if target_key:
                failure["accepted_rejection_key"] = target_key
            raise ValueError("Expected rejection but game accepted the illegal move.")
        target_local = continued_local(request, seat)
        previous_ui = (seat, None) if "events" in request else None
        if ui is not None and "events" in request:
            # Validate even intermediate gestures against their own pre-move
            # position. A final case-level path cannot override this proof.
            path, _, local = _ui_path(ui, logic, public, {"seed": seed}, target, failure, target_local)
            previous_ui = (seat, local)
            explicit_paths.append({"ply": ply, "seat": seat, "move": _excerpt(move, 320),
                                   "events": _excerpt(path, 600)})
            if request.get("continue_ui"):
                explicit_paths[-1]["continued_from_ply"] = ply - 1
        if explore:
            history.append((result, ctx, recent.copy()))
        recent.append(_excerpt(move, 180))
        result = after
        ctx = {**ctx, "move_count": ply + 1}

    evidence = {"requests_hash": trace.hexdigest(),
                "seat": target[2], "ply": ctx["move_count"], "move": failure["attempted"],
                "recent": list(recent), "terminal": result["turn"] is None}
    if opening is not None:
        evidence["opening_draws"] = opening
    if inspected:
        evidence["views_checked"] = inspected
    if rejected:
        evidence["rejected"] = rejected
    if target_key:
        evidence["target_key"] = target_key
        evidence["rejection_keys"] = rejection_keys
    if explicit_paths:
        evidence["explicit_paths"] = explicit_paths
    if fixture:
        evidence["fixture"] = {"reason": fixture["reason"], "seat": fixture["seat"], "ply": fixture["ply"],
                               "setup_excerpt": _excerpt(fixture["state"], 1000),
                               "result_excerpt": _excerpt(result["state"], 1000),
                               "setup_array_sums": _array_totals(fixture["state"]),
                               "result_array_sums": _array_totals(result["state"])}
    if not negative:
        evidence["outcome"] = result.get("outcome")
        evidence["next_seat"] = observation["seat"]
        if evidence["terminal"]:
            evidence["settlement_checks"] = _settlement_checks(logic, target, result, seed)
    if ui is not None and not negative:
        actions, controls, _ = _ui_path(ui, logic, public, case, target, failure, target_local)
        evidence.update(ui_events=len(actions), path=_excerpt(actions, 300))
        if len(actions) > 1 or "events" in target[3] or "events" in case:
            evidence["enabled_before_each_event"] = _excerpt(controls, 1600)
    return evidence, budget


def _run(draft, mechanics, cases, ui, explore=False, checkpoint=None, capture_seat=None, diagnostic_start=None):
    from game_platform.declarative_ui import DeclarativeLogic
    from game_platform.game_contract import ContractLogic

    logic = ContractLogic(draft["server_code"], draft["unit_tests"])
    renderer = DeclarativeLogic(draft["declarative_ui"], draft_diagnostics=True) if ui else None
    coverage = [dict(positive=0, negative=0, edge=0, ui=0) for _ in mechanics]
    evidence = []
    budget = 200 if explore else MAX_STEPS
    opening_replay = None if explore else _OpeningReplay()
    if explore:
        cases = [{**cases[0], "seed": (cases[0]["seed"] + offset) % 2**32} for offset in range(explore)]
    for index, case in enumerate(cases, 1):
        if diagnostic_start is not None and index < diagnostic_start:
            continue
        context = {"case": index, "mechanic": case["mechanic"], "seed": case["seed"], "kind": case["kind"]}
        failure = dict(context)
        try:
            if case["players"] not in draft["allowed_player_counts"]:
                raise ValueError("Unsupported case player count.")
            record, budget = _run_case(case, logic, draft.get("all_state_public", False), renderer, budget, failure,
                                       explore=explore, checkpoint=checkpoint, capture_seat=capture_seat,
                                       opening_replay=opening_replay)
            if explore:
                if record["sample"] == "null" and index < len(cases) and budget > 0:
                    continue
                return {**record, "seed": case["seed"]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:1500], **failure, "coverage": coverage, "evidence": evidence}
        count = coverage[case["mechanic"] - 1]
        count[case["kind"]] += 1
        count["ui"] += int(bool(record.get("ui_events")))
        evidence.append({**context, **record})
    if diagnostic_start is not None:
        return {"ok": False, "diagnostic_complete": True}
    return {"ok": True, "coverage": coverage, "evidence": evidence,
            "steps": MAX_STEPS - budget + opening_replay.repeated, "repeated_steps": opening_replay.repeated}


def _main():
    sys.path.insert(0, str(Path(__file__).absolute().parent.parent))
    from game_platform.game_builder_worker import restrict

    restrict(cpu_seconds=50)
    try:
        data = json.loads(sys.stdin.buffer.read(MAX_BYTES))
        validate_cases(data["mechanics"], data["cases"], explore=data.get("explore", False))
        print(json.dumps(_run(**data), allow_nan=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:1500]}))


if __name__ == "__main__":
    _main()
