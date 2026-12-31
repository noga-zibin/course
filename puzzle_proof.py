"""Prove a forced finish under a puzzle's pinned rules, state and random tape.

Only a complete enumeration can establish a win at an opponent node. The
synthetic game's recorded moves are search ordering hints, never a move list.
"""
import itertools
import json
import subprocess
import sys
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from game_platform import game_builder_worker
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError

Row = dict[str, Any]
MAX_CHOICES = 4096
REVISION = 1


def _domain(schema: Any, depth: int = 0) -> list[Any]:
    """A finite superset of all schema-valid JSON moves, or fail closed."""
    if depth > 12 or not isinstance(schema, dict):
        raise ValueError
    if "const" in schema:
        return [schema["const"]]
    if "enum" in schema:
        values = schema["enum"]
    elif "oneOf" in schema or "anyOf" in schema:
        values = []
        for option in schema["oneOf"] if "oneOf" in schema else schema["anyOf"]:
            values.extend(_domain(option, depth + 1))
            if len(values) > MAX_CHOICES:
                raise ValueError
    elif schema.get("type") == "integer":
        low, high = schema.get("minimum"), schema.get("maximum")
        if type(low) is not int or type(high) is not int or high - low >= MAX_CHOICES:
            raise ValueError
        values = list(range(low, high + 1))
    elif schema.get("type") == "boolean":
        values = [True, False]
    elif schema.get("type") == "object" and schema.get("additionalProperties") is False:
        if schema.get("patternProperties") or len(schema.get("properties", {})) > 32:
            raise ValueError
        values = [{}]
        for name, child in schema.get("properties", {}).items():
            choices = _domain(child, depth + 1)
            optional = name not in schema.get("required", [])
            if len(values) * (len(choices) + optional) > MAX_CHOICES:
                raise ValueError
            values = (values if optional else []) + [
                {**row, name: v} for row in values for v in choices]
    elif schema.get("type") == "array" and not schema.get("prefixItems"):
        low, high = schema.get("minItems", 0), schema.get("maxItems")
        if type(high) is not int or high > 32:
            raise ValueError
        choices = _domain(schema.get("items"), depth + 1)
        values = []
        for length in range(low, high + 1):
            if len(values) + len(choices) ** length > MAX_CHOICES:
                raise ValueError
            values.extend(map(list, itertools.product(choices, repeat=length)))
    else:
        raise ValueError
    if len(values) > MAX_CHOICES:
        raise ValueError
    return values


@lru_cache(maxsize=8)
def _moves(encoded: str):
    schema = json.loads(encoded)
    try:
        domain = _domain(schema)
    except ValueError:
        return None
    validator = Draft202012Validator(schema)
    return [m for m in domain if validator.is_valid(m)]


# A successful node returns a principal variation against the most delaying
# defense. Other defenses can (and often do) require different continuations.
# Never prune a defending move on the basis of a bot or a UI legal_moves list.
_SEARCH = r"""(input => {
    const {p, options, preferred, played} = JSON.parse(input);
    const me = p.players[p.seat].id;
    const ctx = {players:p.players, pot:0};
    function reached(next, step) {
        if (!p.goal) return next.turn === null && next.outcome?.kind === "win" &&
            __schemaDeepEqual(next.outcome.winner_ids,[me]);
        ctx.move_count = p.index + step;
        const out = JSON.parse(__invoke("puzzleGoal",
            JSON.stringify({args:[next.state,me,p.goal.data],ctx}),p.seed,0));
        if (!out.ok || typeof out.result !== "boolean") throw Error("invalid puzzle goal");
        return out.result;
    }
    let probes = 0;
    // Reuse the same transitions across depth iterations. Key by the exact
    // path, since otherwise an identical board might have different rolls.
    const root = new Map();
    function search(state, turn, step, left, following, cache) {
        if (step >= 32 || !Array.isArray(turn) || turn.length !== 1) return null;
        const actor = turn[0], mine = actor === me;
        if (mine && !left) return null;
        if (!p.players.some(player => player.id === actor)) throw Error("unknown actor");
        const fixed = following && played;
        const target = fixed ? played[step] : preferred[step];
        if (fixed && step >= played.length) return null;
        const choices = options;
        const first = choices.findIndex(m => __schemaDeepEqual(m,target));
        let worst = null, submitted = null;
        for (let k = -1; k < choices.length; k++) {
            if (k === first || (k < 0 && first < 0)) continue;
            const chosen = k < 0;
            if (fixed && mine && !chosen) break;
            const key = chosen ? first : k, move = choices[key];
            let edge = cache.get(key);
            if (edge === undefined) {
                if (++probes > 30000) throw Error("search budget");
                ctx.move_count = p.index + step;
                const seed = p.vary ? (p.seed + ctx.move_count + 1) >>> 0 : p.seed;
                const out = JSON.parse(__invoke("applyMove",JSON.stringify({args:[state,actor,move],ctx}),seed,0));
                if (!out.ok && out.kind !== "invalid_move") throw Error("indeterminate move");
                if (out.ok && (!out.result || out.result.state === undefined ||
                    !__gameSchemaIsValid("state",out.result.state))) throw Error("invalid position");
                edge = out.ok ? {next:out.result, done:reached(out.result,step+1), children:new Map()} : null;
                cache.set(key,edge);
            }
            if (!edge) continue;
            const next = edge.next;
            let tail = null;
            if (edge.done) {
                // Portal needs a spare decision for a goal reached on a reply.
                // Rank that above an equally long solver line, but below another
                // actual decision, which counts toward the two-decision minimum.
                if (!(fixed && chosen && step+1 !== played.length))
                    tail = {cost:p.goal && !mine ? 0.5 : 0,line:[]};
            } else if (next.turn !== null && !(p.goal && mine && left === 1)) {
                tail = search(next.state,next.turn,step+1,left-Number(mine),following && chosen,edge.children);
            }
            if (tail === null) {
                if (!mine) return null;
                continue;
            }
            const line = [{actor, move}, ...tail.line], cost = tail.cost + Number(mine);
            if (mine) return {line,cost};
            if (chosen) submitted = {line,cost};
            if (!worst || cost > worst.cost || (cost === worst.cost && line.length > worst.line.length))
                worst = {line,cost};
        }
        // Verify every defense but replay the exact submitted path.
        return fixed ? submitted : worst;
    }
    for (let n = played ? p.limit : 1; n <= p.limit; n++) {
        const result = search(p.state,p.turn,0,n,true,root);
        if (result) return JSON.stringify(result.line);
    }
    return "null";
})"""


def prove(logic: GameLogic, schema: Any, puzzle: Row, preferred: list, played: list | None = None) -> Row | None:
    """Return only a fully explored forced win. Replay the display line in fresh VMs."""
    options = _moves(json.dumps(schema))
    me = puzzle["players"][puzzle["seat"]]["id"]
    goal = puzzle.get("goal")

    def reached(state, index):
        return logic.call("puzzleGoal", state, me, puzzle["goal"]["data"],
                          ctx=dict(players=puzzle["players"], pot=0, move_count=index), seed=puzzle["seed"])

    if goal and reached(puzzle["state"], puzzle["index"]):
        return None
    if options is None:
        # An unbounded schema cannot prove even one defending turn. A solo
        # finish or an uninterrupted string of bonus moves is still provable
        # by replaying each move as the solver and checking the actor below.
        moves = preferred if played is None else played
        rows = [{"actor": me, "move": move} for move in moves]
    else:
        rows = logic.puzzle_search(_SEARCH, dict(p=puzzle, options=options, preferred=preferred, played=played))
    if not rows or len(rows) > 32:
        return None
    state, turn = puzzle["state"], puzzle["turn"]
    result: Row = {}
    line, replies = [], {}
    for offset, row in enumerate(rows):
        actor, move = row["actor"], row["move"]
        if turn != [actor]:
            return None
        index = puzzle["index"] + offset
        if actor != me:
            replies[str(index)] = {"actor": actor, "move": move}
        line.append(move)
        seed = (puzzle["seed"] + index + 1) % 2**32 if puzzle["vary"] else puzzle["seed"]
        result = logic.call("applyMove", state, actor, move,
                            ctx=dict(players=puzzle["players"], pot=0, move_count=index), seed=seed)
        state, turn = result["state"], result["turn"]
        if goal:
            last = offset + 1 == len(rows)
            if reached(state, index + 1) != last or (not last and len(line) - len(replies) >= puzzle["limit"]):
                return None
    outcome = result.get("outcome") or {}
    limit = len(line) - len(replies)
    # The two-decision minimum selects puzzles. A player can find a faster
    # finish than the published witness, especially for open-ended moves.
    minimum = 2 if played is None else 1
    if not goal and (turn is not None or outcome.get("kind") != "win" or outcome.get("winner_ids") != [me]):
        return None
    if not minimum <= limit <= puzzle["limit"] <= 4:
        return None
    if goal and played is None and rows[-1]["actor"] != me:
        # Keep the spare decision required by the most delaying defense.
        limit += 1
    return dict(limit=limit, replies=replies, _line=line)


def verify(game, puzzles: list[Row], played: list | None = None) -> list[Row | None]:
    """Recheck imported positions and alternate solutions outside the API process."""
    result = subprocess.run(
        [sys.executable, "-m", "game_platform.puzzle_proof"], env=game_builder_worker.environment(),
        input=json.dumps([game.server_code, game.game_schemas, puzzles, played], allow_nan=False).encode(),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=25 if len(puzzles) > 1 else 5)
    return json.loads(result.stdout)


def _worker():
    game_builder_worker.restrict(cpu_seconds=16)
    code, schemas, puzzles, played = json.load(sys.stdin)
    logic = GameLogic(code, game_schemas=schemas)
    results = []
    for puzzle in puzzles:
        try:
            result = prove(logic, schemas["move"], puzzle, puzzle["_line"], played)
        except (GameLogicError, InvalidMoveError, ValueError, KeyError, IndexError, TypeError):
            result = None
        results.append(result)
    return results


if __name__ == "__main__":
    json.dump(_worker(), sys.stdout)
