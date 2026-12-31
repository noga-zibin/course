"""Runs a game's server-side logic ("server_code") in QuickJS.

In the v2 Game API (docs/server-side-game-api.md) a game is two parts: the
client code (an HTML page the server never executes) and the server code:
plain JavaScript, with no DOM, network or timers, that defines a global
[game] object with the functions newMatch, applyMove, computerMove,
randomMove, viewFor and, when the game allows it, playerJoined and
playerLeft. This module is the only place Python talks to that JavaScript.

Design notes:

- One fresh QuickJS context per call. A context evaluates a small prelude
  and then the game's server code from cached bytecode. The context is
  discarded after the result. Arguments and results cross the boundary as
  JSON, and no game global or closure can retain private data for a later
  caller. The offline verifier alone keeps a context to detect forbidden
  stateful code.
- Determinism is a contract, not a hope: given the same arguments, the
  same seed and the same frozen time, a function must return the same
  result. Game code gets randomness only from ctx.random() (Math.random is
  replaced by the same seeded generator) and the time only from the frozen
  Date. The platform derives each call's seed from the match's seed and
  the move number, so a match can be replayed exactly.
- Errors are split the way the API splits them: a game throwing
  [InvalidMove] means the *move* was illegal (the caller answers 400),
  surfaced here as [InvalidMoveError]; anything else — another exception,
  a timeout, a memory error, an invalid result — is a bug in the game,
  surfaced as [GameLogicError] (the caller answers 500 and records it).
  Because QuickJS exceptions reach Python as one generic error type, the
  prelude's call helper catches errors in JavaScript and returns an
  envelope that says which kind it was.
"""

import datetime as dt
import hashlib
import json
import threading
import time
from typing import Any, Mapping

import quickjs
from jsonschema.exceptions import SchemaError

from game_platform.game_input_metrics import record_invalid_game_input
from game_platform.game_schemas import compile_game_schemas, validation_message
from game_platform.quickjs_bytecode import eval_cached
# The per-call limits from the spec: a game function that needs more than
# this is buggy, however interesting its reasons.
TIME_LIMIT_SECONDS = 0.1
MEMORY_LIMIT_BYTES = 64 * 1024 * 1024
STACK_LIMIT_BYTES = 256 * 1024

# Every function the platform may call on a game's server code.
GAME_FUNCTIONS = (
    "newMatch",
    "applyMove",
    "computerMove",
    "randomMove",
    "viewFor",
    "puzzleGoal",
    "playerJoined",
    "playerLeft",
)

_VIEW_INSPECTOR = """
const __inspectViewFor = (() => {
  const describe = Object.getOwnPropertyDescriptor;
  const source = Function.prototype.call.bind(Function.prototype.toString);
  return () => {
    const callback = describe(game, "viewFor");
    if (!callback) return "viewFor" in game ? false : null;
    return typeof callback.value === "function" ? source(callback.value) : false;
  };
})();
"""


_PRELUDE = r"""
class InvalidMove extends Error {
  constructor(message) {
    super(message);
    this.name = "InvalidMove";
  }
}

// Online matches use a 256-bit ChaCha20 key (RFC 8439). Numeric seeds
// retain Mulberry32 for published unit-test vectors and legacy fixtures.
// Each invocation gets a distinct derived key; no stream state crosses calls.
let __rngState = 0;
let __secureState = null;
let __secureBlock = [];
let __secureIndex = 16;
let __usedRandom = false;
function __seedRandom(seed) {
  __usedRandom = false;
  __secureState = null;
  if (typeof seed === "string") {
    const bytes = [];
    for (let i = 0; i < 64; i += 2) bytes.push(parseInt(seed.slice(i, i + 2), 16));
    __secureState = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574];
    for (let i = 0; i < 32; i += 4)
      __secureState.push((bytes[i] | bytes[i+1]<<8 | bytes[i+2]<<16 | bytes[i+3]<<24) >>> 0);
    __secureState.push(0, 0, 0, 0); // counter, followed by a zero nonce
    __secureIndex = 16;
  } else __rngState = seed >>> 0;
}
function __chachaBlock() {
  const x = __secureState.slice();
  const rotate = (v, n) => (v << n) | (v >>> (32 - n));
  const quarter = (a, b, c, d) => {
    x[a] = (x[a] + x[b]) | 0; x[d] = rotate(x[d] ^ x[a], 16);
    x[c] = (x[c] + x[d]) | 0; x[b] = rotate(x[b] ^ x[c], 12);
    x[a] = (x[a] + x[b]) | 0; x[d] = rotate(x[d] ^ x[a], 8);
    x[c] = (x[c] + x[d]) | 0; x[b] = rotate(x[b] ^ x[c], 7);
  };
  for (let i = 0; i < 10; i++) {
    quarter(0,4,8,12); quarter(1,5,9,13); quarter(2,6,10,14); quarter(3,7,11,15);
    quarter(0,5,10,15); quarter(1,6,11,12); quarter(2,7,8,13); quarter(3,4,9,14);
  }
  __secureBlock = x.map((v, i) => (v + __secureState[i]) >>> 0);
  __secureState[12] = (__secureState[12] + 1) >>> 0;
  if (__secureState[12] === 0) throw new Error("random stream exhausted");
  __secureIndex = 0;
}
let __lookahead = false;
let __lookaheadUsedRandom = false;
function __random() {
  if (__lookahead) {
    __lookaheadUsedRandom = true;
    throw new Error("Lookahead reached a random draw");
  }
  __usedRandom = true;
  if (__secureState) {
    if (__secureIndex === 16) __chachaBlock();
    return __secureBlock[__secureIndex++] / 4294967296;
  }
  __rngState = (__rngState + 0x6D2B79F5) | 0;
  let t = __rngState;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t = (t + Math.imul(t ^ (t >>> 7), t | 61)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}
Math.random = __random;

// A frozen clock: a no-argument Date is the move's time (set by __invoke
// on every call) and Date.now() agrees with it, so a replay sees exactly
// the same time as the original call.
const __RealDate = Date;
let __frozenMillis = 0;
class __FrozenDate extends __RealDate {
  constructor(...args) {
    if (args.length === 0) {
      super(__frozenMillis);
    } else {
      super(...args);
    }
  }
  static now() {
    return __frozenMillis;
  }
  static parse(text) {
    return __RealDate.parse(text);
  }
  static UTC(...args) {
    return __RealDate.UTC(...args);
  }
}
Date = __FrozenDate;

// Monte-Carlo win estimate, exposed to game code as
// ctx.estimateWinChance(state, playerId, turn?): plays the game out from
// the given state with randomMove (or computerMove when the game defines
// no randomMove), up to __ESTIMATE_WALKS times, and returns the fraction
// of walks the player wins — a walk is won when the player's final payout
// is the largest (a tie for largest counts as an equal share of a win).
// [turn], when given, is who may move first; without it, the first mover
// is discovered by trying each player until one can move. The walk and
// move caps keep the estimate bounded (about a second for typical
// games), and because every random draw comes from the call's seeded
// generator the estimate is deterministic for a given call. A walk that
// errors or does not finish within the move cap counts as played but
// not won.
const __ESTIMATE_WALKS = 100;
const __ESTIMATE_MAX_MOVES = 200;
// Long games with large schemas otherwise perform 20,000 simulated moves
// and can exceed playerLeft's time limit. Count work, never elapsed time,
// so the same inputs still produce the same quote on every machine.
const __ESTIMATE_MOVE_BUDGET = 2000;
function __schemaTypeMatches(type, value) {
  switch (type) {
    case "null": return value === null;
    case "object": return value !== null && typeof value === "object" && !Array.isArray(value);
    case "array": return Array.isArray(value);
    case "string": return typeof value === "string";
    case "boolean": return typeof value === "boolean";
    case "integer": return typeof value === "number" && Number.isInteger(value);
    case "number": return typeof value === "number" && Number.isFinite(value);
    default: return false;
  }
}
function __schemaDeepEqual(left, right) {
  if (left === right) return true;
  if (left === null || right === null || typeof left !== typeof right) return false;
  if (Array.isArray(left) || Array.isArray(right)) {
    return Array.isArray(left) && Array.isArray(right) &&
      left.length === right.length && left.every((item, index) =>
        __schemaDeepEqual(item, right[index]));
  }
  if (typeof left !== "object") return false;
  const leftKeys = Object.keys(left).sort();
  const rightKeys = Object.keys(right).sort();
  return leftKeys.length === rightKeys.length &&
    leftKeys.every((key, index) => key === rightKeys[index] &&
      __schemaDeepEqual(left[key], right[key]));
}
function __resolveSchemaRef(ref, root) {
  if (typeof ref !== "string" || !ref.startsWith("#/")) return null;
  let value = root;
  for (const part of ref.slice(2).split("/")) {
    const key = part.replace(/~1/g, "/").replace(/~0/g, "~");
    if (value === null || typeof value !== "object" || !(key in value)) return null;
    value = value[key];
  }
  return value;
}
function __schemaIsValid(schema, value, root, depth) {
  if (depth > 128) return false;
  if (schema === true) return true;
  if (schema === false || schema === null || typeof schema !== "object") return false;
  if ("$ref" in schema) {
    const target = __resolveSchemaRef(schema.$ref, root);
    if (target === null || !__schemaIsValid(target, value, root, depth + 1)) return false;
  }
  if ("type" in schema) {
    const types = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!types.some(type => __schemaTypeMatches(type, value))) return false;
  }
  if ("const" in schema && !__schemaDeepEqual(value, schema.const)) return false;
  if (Array.isArray(schema.enum) &&
      !schema.enum.some(item => __schemaDeepEqual(value, item))) return false;
  if (Array.isArray(schema.allOf) &&
      !schema.allOf.every(item => __schemaIsValid(item, value, root, depth + 1))) return false;
  if (Array.isArray(schema.anyOf) &&
      !schema.anyOf.some(item => __schemaIsValid(item, value, root, depth + 1))) return false;
  if (Array.isArray(schema.oneOf) &&
      schema.oneOf.filter(item => __schemaIsValid(item, value, root, depth + 1)).length !== 1) return false;
  if ("not" in schema && __schemaIsValid(schema.not, value, root, depth + 1)) return false;
  if ("if" in schema) {
    const branch = __schemaIsValid(schema.if, value, root, depth + 1)
      ? schema.then : schema.else;
    if (branch !== undefined && !__schemaIsValid(branch, value, root, depth + 1)) return false;
  }
  if (typeof value === "number") {
    if ("minimum" in schema && value < schema.minimum) return false;
    if ("maximum" in schema && value > schema.maximum) return false;
    if ("exclusiveMinimum" in schema && value <= schema.exclusiveMinimum) return false;
    if ("exclusiveMaximum" in schema && value >= schema.exclusiveMaximum) return false;
    if ("multipleOf" in schema &&
        Math.abs(value / schema.multipleOf - Math.round(value / schema.multipleOf)) > 1e-10) return false;
  }
  if (typeof value === "string") {
    if ("minLength" in schema && Array.from(value).length < schema.minLength) return false;
    if ("maxLength" in schema && Array.from(value).length > schema.maxLength) return false;
    if ("pattern" in schema && !(new RegExp(schema.pattern)).test(value)) return false;
  }
  if (Array.isArray(value)) {
    if ("minItems" in schema && value.length < schema.minItems) return false;
    if ("maxItems" in schema && value.length > schema.maxItems) return false;
    if (schema.uniqueItems &&
        value.some((item, index) => value.slice(index + 1).some(other =>
          __schemaDeepEqual(item, other)))) return false;
    const prefix = Array.isArray(schema.prefixItems) ? schema.prefixItems : [];
    for (let index = 0; index < prefix.length && index < value.length; index++) {
      if (!__schemaIsValid(prefix[index], value[index], root, depth + 1)) return false;
    }
    if (schema.items !== undefined) {
      for (let index = prefix.length; index < value.length; index++) {
        if (!__schemaIsValid(schema.items, value[index], root, depth + 1)) return false;
      }
    }
    if (schema.contains !== undefined) {
      const matches = value.filter(item =>
        __schemaIsValid(schema.contains, item, root, depth + 1)).length;
      if (matches < (schema.minContains === undefined ? 1 : schema.minContains)) return false;
      if (schema.maxContains !== undefined && matches > schema.maxContains) return false;
    }
  }
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    const keys = Object.keys(value);
    if ("minProperties" in schema && keys.length < schema.minProperties) return false;
    if ("maxProperties" in schema && keys.length > schema.maxProperties) return false;
    if (Array.isArray(schema.required) &&
        !schema.required.every(key => Object.prototype.hasOwnProperty.call(value, key))) return false;
    if (schema.propertyNames !== undefined &&
        !keys.every(key => __schemaIsValid(schema.propertyNames, key, root, depth + 1))) return false;
    for (const [key, child] of Object.entries(value)) {
      let declared = false;
      if (schema.properties && Object.prototype.hasOwnProperty.call(schema.properties, key)) {
        declared = true;
        if (!__schemaIsValid(schema.properties[key], child, root, depth + 1)) return false;
      }
      for (const [pattern, propertySchema] of Object.entries(schema.patternProperties || {})) {
        if ((new RegExp(pattern)).test(key)) {
          declared = true;
          if (!__schemaIsValid(propertySchema, child, root, depth + 1)) return false;
        }
      }
      if (!declared && schema.additionalProperties !== undefined &&
          !__schemaIsValid(schema.additionalProperties, child, root, depth + 1)) return false;
    }
    for (const [key, required] of Object.entries(schema.dependentRequired || {})) {
      if (Object.prototype.hasOwnProperty.call(value, key) &&
          !required.every(dependency => Object.prototype.hasOwnProperty.call(value, dependency))) return false;
    }
    for (const [key, dependent] of Object.entries(schema.dependentSchemas || {})) {
      if (Object.prototype.hasOwnProperty.call(value, key) &&
          !__schemaIsValid(dependent, value, root, depth + 1)) return false;
    }
  }
  return true;
}
function __gameSchemaIsValid(name, value) {
  return __schemaIsValid(__gameSchemas[name], value, __gameSchemas[name], 0);
}
function __estimateWalk(ctx, moveFor, state, firstTurn, budget) {
  // One walk: the final payouts object, or null when the walk fails or
  // the game does not end within the move cap.
  let current = JSON.parse(JSON.stringify(state === undefined ? null : state));
  let turn = firstTurn ? firstTurn.slice() : null;
  for (let step = 0; step < __ESTIMATE_MAX_MOVES; step++) {
    if (turn === null) {
      // First step, and the caller did not say whose turn it is: try
      // each player until one can actually move.
      let moved = false;
      for (const candidate of ctx.players) {
        if (budget.remaining-- <= 0) return null;
        try {
          __assertEstimateSchema("state", current);
          const move = moveFor.call(game, current, candidate.id, ctx);
          __assertEstimateSchema("move", move);
          const result = game.applyMove(current, candidate.id, move, ctx);
          __assertEstimateSchema("state", result.state);
          current = result.state;
          if (result.turn === null) return result.payouts || null;
          turn = result.turn;
          moved = true;
          break;
        } catch (e) {
          if (e && e.gameSchemaFailure) throw e;
        }
      }
      if (!moved) return null;
      continue;
    }
    if (turn.length === 0) return null;
    if (budget.remaining-- <= 0) return null;
    const mover = turn[Math.floor(__random() * turn.length)];
    let result;
    try {
      __assertEstimateSchema("state", current);
      const move = moveFor.call(game, current, mover, ctx);
      __assertEstimateSchema("move", move);
      result = game.applyMove(current, mover, move, ctx);
      __assertEstimateSchema("state", result.state);
    } catch (e) {
      if (e && e.gameSchemaFailure) throw e;
      return null;
    }
    current = result.state;
    if (result.turn === null) return result.payouts || null;
    turn = result.turn;
  }
  return null;
}
function __assertEstimateSchema(schemaName, value) {
  if (value === undefined || !__gameSchemaIsValid(schemaName, value)) {
    const error = new Error("invalid " + schemaName + " in estimateWinChance");
    error.gameSchemaFailure = true;
    throw error;
  }
}
function __estimateWinChance(ctx, state, playerId, firstTurn) {
  const moveFor = typeof game.randomMove === "function" ? game.randomMove
    : typeof game.computerMove === "function" ? game.computerMove : null;
  if (moveFor === null || typeof game.applyMove !== "function") return 0;
  let score = 0;
  let played = 0;
  const budget = {remaining: __ESTIMATE_MOVE_BUDGET};
  for (let walk = 0; walk < __ESTIMATE_WALKS && budget.remaining > 0; walk++) {
    played++;
    const payouts = __estimateWalk(ctx, moveFor, state, firstTurn, budget);
    if (payouts === null) continue;
    const mine = payouts[playerId] || 0;
    let best = 0;
    let tied = 0;
    for (const id of Object.keys(payouts)) {
      if (payouts[id] > best) { best = payouts[id]; tied = 1; }
      else if (payouts[id] === best) { tied++; }
    }
    if (mine > 0 && mine === best) score += 1 / tied;
  }
  return played ? score / played : 0;
}

// Conservative lookahead for public, two-seat games with small move lists.
// Never simulate through a random draw or replace a move on an unknown result.
function __hardComputerMove(state, id, ctx, preferred) {
  const options = state?.legal_moves;
  if (ctx.players.length !== 2 || !Array.isArray(options) || options.length < 2 ||
      options.length > 6 || typeof game.applyMove !== "function") return preferred;
  const opponent = ctx.players.find(player => player.id !== id).id;
  const tryMove = (position, actor, move, count) => {
    const branch = JSON.parse(JSON.stringify({position, move, players: ctx.players}));
    __lookahead = true;
    __lookaheadUsedRandom = false;
    try {
      const result = game.applyMove(branch.position, actor, branch.move, {
        ...ctx, players: branch.players, move_count: count,
      });
      return __lookaheadUsedRandom ? null : result;
    } catch {
      return null;
    } finally {
      __lookahead = false;
    }
  };
  const onlyWinner = (result, player) => result?.turn === null && result.outcome?.kind === "win" &&
    Array.isArray(result.outcome.winner_ids) && result.outcome.winner_ids.includes(player) &&
    !result.outcome.winner_ids.includes(player === id ? opponent : id);
  const assess = (move) => {
    const next = tryMove(state, id, move, ctx.move_count);
    if (!next) return null;
    if (onlyWinner(next, id)) return 1;
    if (onlyWinner(next, opponent) || next.outcome?.kind === "loss") return -1;
    if (next.turn === null) return next.outcome?.kind === "draw" ? 0 : null;
    const replies = next.state?.legal_moves;
    if (next.turn?.length !== 1 || next.turn[0] !== opponent || !Array.isArray(replies) ||
        !replies.length || replies.length > 3) return null;
    let unknown = false;
    for (const reply of replies) {
      const result = tryMove(next.state, opponent, reply, ctx.move_count + 1);
      if (onlyWinner(result, opponent)) return -1;
      if (!result) unknown = true;
    }
    return unknown ? null : 0;
  };
  const baseline = assess(preferred);
  if (baseline === 1) return preferred;
  let safe;
  for (const option of options) {
    const score = assess(option);
    if (score === 1) return option;
    if (score === 0 && safe === undefined) safe = option;
  }
  return baseline === -1 && safe !== undefined ? safe : preferred;
}

// Calls one game function and reports the outcome as a JSON envelope:
//   {"ok": true, "result": <the function's JSON result>}
//   {"ok": false, "kind": "invalid_move", "message": ...}
//   {"ok": false, "kind": "error", "message": ..., "stack": ...}
// inputJson contains the function arguments (without ctx) and ctx.
function __invoke(name, inputJson, seed, frozenMillis) {
  __seedRandom(seed);
  __frozenMillis = frozenMillis;
  try {
    const input = JSON.parse(inputJson);
    const ctx = input.ctx;
    const isComputerTurn = name === "computerMove" &&
      ctx.players.some(player => player.id === input.args[1] && player.kind === "computer");
    const selector = isComputerTurn && ctx.computer_difficulty === "easy" &&
      typeof game !== "undefined" && game !== null && game.usesComputerDifficulty !== true && typeof game.randomMove === "function" ? "randomMove" : name;
    const fn = (typeof game !== "undefined" && game !== null) ? game[selector] : undefined;
    if (typeof fn !== "function") {
      return JSON.stringify({ok: false, kind: "error",
        message: "game." + name + " is not defined", stack: ""});
    }
    ctx.random = __random;
    ctx.estimateWinChance = function (state, playerId, turn) {
      return __estimateWinChance(ctx, state, playerId, turn);
    };
    const args = input.args;
    args.push(ctx);
    let result = fn.apply(game, args);
    // Hints run the same Hard strategy for the acting human seat.
    if (name === "computerMove" && ctx.computer_difficulty === "hard" && ctx.public_rules_state === true &&
        game.usesComputerDifficulty !== true) {
      result = __hardComputerMove(args[0], args[1], ctx, result);
    }
    const text = JSON.stringify(result === undefined ? null : result);
    if (text === undefined) {
      return JSON.stringify({ok: false, kind: "error",
        message: "game." + name + " returned a value that is not JSON", stack: ""});
    }
    return JSON.stringify({ok: true, used_random: __usedRandom, result: JSON.parse(text)});
  } catch (e) {
    if (e instanceof InvalidMove) {
      return JSON.stringify({ok: false, kind: "invalid_move",
        message: String(e.message || e)});
    }
    return JSON.stringify({ok: false, kind: "error",
      message: String((e && e.message) || e),
      stack: String((e && e.stack) || "")});
  }
}
"""


class GameLogicError(Exception):
    """A bug in a game's server code: an unexpected exception, a timeout or
    memory error, a result that isn't JSON, or a structurally invalid
    result. The platform answers 500, records the error on the game
    version, and leaves the match unchanged."""

    # Attached while holding the runner's lock, before another call can
    # overwrite its metrics. Invalid platform inputs have no game evidence.
    bug_report: dict[str, Any] | None = None


class GameLogicTimeout(GameLogicError):
    """A game function ran past the per-call time limit."""


class InvalidMoveError(Exception):
    """The game rejected a move by throwing InvalidMove. The platform
    answers 400 with [message]."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
        # A human's illegal move is expected. The service can promote this
        # evidence to a bug when the rejected move came from the game's bot.
        self.rejected_call_report: dict[str, Any] | None = None


def _is_timeout(error: Exception) -> bool:
    text = str(error).lower()
    return "interrupted" in text or "time limit" in text or "timeout" in text


class GameLogic:
    """One game's server code, runnable. Create one per game version and
    reuse its schema validators. Each call gets a fresh QuickJS context:
    a game's globals and closures must never carry one player's private
    state into another player's view or a different match.

    The platform shares one instance across threads (request threads,
    the computer-move timer, the game tester), but a QuickJS context may
    only be entered from one thread at a time: concurrent evaluation
    corrupts the interpreter and the process dies with a fatal error.
    Every entry into the context is therefore serialized on a lock."""

    def __init__(
        self,
        server_code: str,
        *,
        game_schemas: Mapping[str, Any],
        game_id: str = "unsaved",
        game_version: int = 0,
        time_limit_seconds: float = TIME_LIMIT_SECONDS,
        memory_limit_bytes: int = MEMORY_LIMIT_BYTES,
        isolate_calls: bool = True,
    ) -> None:
        self._server_code = server_code
        # Only offline publication checks disable isolation, to catch code
        # that relies on mutable globals. Runtime callers always use True.
        self._isolate_calls = isolate_calls
        self._game_id = game_id
        self._game_version = game_version
        self._time_limit_seconds = time_limit_seconds
        self._memory_limit_bytes = memory_limit_bytes
        self._context: quickjs.Context | None = None
        self._invoke: quickjs.Object | None = None
        self._available_functions: dict[str, bool] = {}
        self._lock = threading.RLock()
        # Capture measurements before dropping failed contexts. The game
        # tester also reads these fields for its failure reports.
        self.last_call_duration_seconds: float = 0.0
        self.last_call_memory_used_bytes: int = 0
        self.last_call_memory_delta_bytes: int = 0
        self.last_call_time_limit_seconds: float = time_limit_seconds
        self.last_call_memory_limit_bytes: int = memory_limit_bytes
        self.last_call_result: Any = None
        self.last_call_used_random = False
        self._last_call_boundary: tuple[str, str, int | str, int] | None = None
        self._call_phase = "load"
        self._call_metrics_recorded = False
        try:
            self._game_schemas = dict(game_schemas)
            self._schema_validators = compile_game_schemas(game_schemas)
        except (SchemaError, TypeError, ValueError) as error:
            failure = GameLogicError(f"invalid game_schemas: {error}")
            failure.bug_report = self._bug_evidence(
                "<load>", "{\"args\":[],\"ctx\":{}}", 0, 0, failure,
                kind="invalid_schema",
            )
            raise failure from error
        self._unrestricted_schemas = {
            name: validator.schema is True or validator.schema == {}
            for name, validator in self._schema_validators.items()
        }

    def _new_context(self, *, inspect_view: bool = False) -> quickjs.Context:
        # Initializing the script always has the standard budget, even
        # when the eventual playerLeft call requested a longer one.
        self.last_call_time_limit_seconds = self._time_limit_seconds
        context = quickjs.Context()
        context.set_time_limit(self._time_limit_seconds)
        context.set_memory_limit(self._memory_limit_bytes)
        context.set_max_stack_size(STACK_LIMIT_BYTES)
        try:
            schemas_json = json.dumps(self._game_schemas, separators=(",", ":"))
            context.eval(
                "__gameSchemas = JSON.parse(" + json.dumps(schemas_json) + ")"
            )
            eval_cached(context, _PRELUDE)
            invoke = eval_cached(
                context,
                "(function(){ const run = __invoke; return function(name, input, seed, now) {"
                " return run(name, input, seed, now); }; })()"
            )
            if inspect_view:
                eval_cached(context, _VIEW_INSPECTOR)
            eval_cached(context, self._server_code)
            defined = context.eval(
                "typeof game === 'object' && game !== null"
            )
            available = {
                function: bool(context.eval(f"typeof game.{function} === 'function'"))
                for function in GAME_FUNCTIONS
            } if defined and not inspect_view else {}
        except quickjs.JSException as error:
            # The new context is still local when initialization fails.
            # Preserve its available snapshot before it is discarded.
            self.last_call_memory_used_bytes = self._context_memory(context)
            raise GameLogicError(
                f"the game's server code does not evaluate: {error}"
            ) from error
        self.last_call_memory_used_bytes = self._context_memory(context)
        if not defined:
            raise GameLogicError(
                "the game's server code does not define a global `game` object"
            )
        self._available_functions = available
        self._invoke = invoke
        return context

    def load(self) -> None:
        """Load the server script under the usual limits, without starting a match."""
        with self._lock:
            if self._context is None:
                started = time.monotonic()
                self._reset_call_metrics(None)
                try:
                    self._context = self._new_context()
                except GameLogicError as error:
                    self.last_call_duration_seconds = max(0, time.monotonic() - started)
                    error.bug_report = self._bug_evidence(
                        "<load>", "{\"args\":[],\"ctx\":{}}", 0, 0, error,
                    )
                    self._drop_context()
                    raise

    def view_for_source(self) -> str | bool | None:
        """Inspect the callback without invoking it. False denotes an unsupported declaration."""
        with self._lock:
            context = self._new_context(inspect_view=True)
            try:
                return context.eval("__inspectViewFor()")
            except quickjs.JSException as error:
                raise GameLogicError("game.viewFor could not be inspected") from error
            finally:
                self._drop_context()

    def _drop_context(self) -> None:
        self._context = None
        self._invoke = None
        self._available_functions = {}

    def _memory_used_bytes(self) -> int:
        """Bytes the QuickJS context currently holds, or 0 if unavailable."""
        if self._context is None:
            return 0
        return self._context_memory(self._context)

    @staticmethod
    def _context_memory(context: quickjs.Context) -> int:
        try:
            return int(context.memory().get("memory_used_size", 0))
        except Exception:
            return 0

    def _record_call_metrics(self, started: float, memory_before: int) -> None:
        """Stores how long the last QuickJS call took and how much memory
        it left the context holding. Called on both success and failure
        (before the context is dropped on error), so a failure report can
        say exactly what the call cost."""
        self.last_call_duration_seconds = max(0.0, time.monotonic() - started)
        used = self._memory_used_bytes()
        self.last_call_memory_used_bytes = used
        self.last_call_memory_delta_bytes = max(0, used - memory_before)
        self._call_metrics_recorded = True

    def _reset_call_metrics(self, time_limit_seconds: float | None) -> None:
        self.last_call_duration_seconds = 0.0
        self.last_call_memory_used_bytes = 0
        self.last_call_memory_delta_bytes = 0
        self.last_call_time_limit_seconds = (
            self._time_limit_seconds if time_limit_seconds is None else time_limit_seconds
        )
        self.last_call_memory_limit_bytes = self._memory_limit_bytes
        self.last_call_result = None
        self.last_call_used_random = False
        self._last_call_boundary = None
        self._call_phase = "load"
        self._call_metrics_recorded = False

    def _bug_evidence(
        self, function: str, input_json: str, seed: int | str,
        frozen_millis: int, error: Exception, *, kind: str | None = None,
    ) -> dict[str, Any]:
        """A reproducible, detached snapshot; the service persists it privately.

        QuickJS reports memory retained at the observation, not high-water
        usage or the size of an allocation rejected by its hard cap. Keep
        that distinction explicit rather than inventing an exceeded peak.
        """
        detail = str(error)
        caused_by = str(error.__cause__ or "")
        lower = (detail + " " + caused_by).lower()
        if kind is None:
            if isinstance(error, GameLogicTimeout) or (
                isinstance(error.__cause__, quickjs.JSException) and _is_timeout(error.__cause__)
            ):
                kind = "timeout"
            elif any(token in lower for token in ("out of memory", "memory limit", "cannot allocate")):
                kind = "memory_limit"
            elif self._call_phase == "validation":
                kind = "invalid_result"
            elif "is not defined" in lower:
                kind = "missing_function"
            elif self._call_phase == "load":
                kind = "initialization"
            else:
                kind = "exception"
        boundary = json.loads(input_json)
        schemas = getattr(self, "_game_schemas", None)
        # Invalid schema construction can include non-JSON values. Keep the
        # diagnostic serializable without losing valid schemas' structure.
        try:
            schemas_json = json.dumps(schemas, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            schemas_json = json.dumps({"invalid_schema_repr": repr(schemas)})
        schemas = json.loads(schemas_json)
        evidence = {
            "game_id": self._game_id,
            "game_version": self._game_version,
            "function": function,
            "kind": kind,
            "phase": self._call_phase,
            "isolate_calls": self._isolate_calls,
            "message": detail,
            "cause": caused_by or None,
            "arguments": boundary["args"],
            "ctx": boundary["ctx"],
            "input_json": input_json,
            # Firestore integers are signed 64-bit; match seeds are 256-bit.
            "seed": str(seed),
            "seed_type": "string" if isinstance(seed, str) else "integer",
            "effective_seed": self._effective_seed(seed),
            "frozen_time_millis": frozen_millis,
            "server_code_sha256": hashlib.sha256(self._server_code.encode()).hexdigest(),
            "game_schemas_sha256": hashlib.sha256(schemas_json.encode()).hexdigest(),
            "game_schemas": schemas,
            "result": self.last_call_result,
            "duration_seconds": self.last_call_duration_seconds,
            "memory_used_bytes": self.last_call_memory_used_bytes,
            "memory_delta_bytes": self.last_call_memory_delta_bytes,
            "time_limit_seconds": self.last_call_time_limit_seconds,
            "memory_limit_bytes": self.last_call_memory_limit_bytes,
            "memory_measurement": "context snapshot after call; peak usage and rejected allocation size unavailable",
        }
        # Detach result and schemas from mutable caller/test objects too.
        return json.loads(json.dumps(evidence, allow_nan=False))

    @staticmethod
    def _effective_seed(seed: int | str) -> int | str:
        return seed if isinstance(seed, str) else (
            format(seed, "064x") if seed > 0xFFFFFFFF else int(seed) & 0xFFFFFFFF
        )

    def _attach_output_bug(self, error: GameLogicError) -> None:
        """Used by extra contract validators immediately after a call."""
        if self._last_call_boundary is not None:
            self._call_phase = "validation"
            error.bug_report = self._bug_evidence(
                *self._last_call_boundary, error, kind="invalid_result",
            )
        self._drop_context()

    def has(self, function: str) -> bool:
        """Whether the game defines [function] (some functions are optional)."""
        with self._lock:
            try:
                return self._has(function)
            finally:
                if self._isolate_calls:
                    self._drop_context()

    def _has(self, function: str) -> bool:
        if function in self._available_functions:
            return self._available_functions[function]
        if self._context is None:
            self.load()
            if function in self._available_functions:
                return self._available_functions[function]
        try:
            result = bool(
                self._context.eval(f"typeof game.{function} === 'function'")
            )
            self._available_functions[function] = result
            return result
        except quickjs.JSException as cause:
            error = GameLogicError(f"game.{function} could not be inspected: {cause}")
            error.__cause__ = cause
            error.bug_report = self._bug_evidence(
                function, "{\"args\":[],\"ctx\":{}}", 0, 0, error,
            )
            self._drop_context()
            raise error from cause

    def puzzle_search(self, script: str, payload: dict[str, Any]) -> list[dict[str, Any]] | None:
        """Run the platform's bounded proof search in a disposable puzzle worker."""
        with self._lock:
            try:
                context = self._new_context()
                context.set_time_limit(0.8 if payload["p"].get("goal") else 0.28)
                raw = context.eval(script)(json.dumps(payload, allow_nan=False))
                if not isinstance(raw, str) or len(raw) > 512_000:
                    return None
                return json.loads(raw)
            except quickjs.JSException:
                return None
            finally:
                self._drop_context()

    def puzzle_tail(self, ctx: dict[str, Any], seed: int, vary: bool,
                    script: list[Any] | None, *, prefer_bot: bool, offset: int) -> list[dict[str, Any]]:
        """Probe one synthetic game in one disposable, time-limited VM.

        The probe never receives account or match data. Keep only a short
        tail, which the caller must independently replay with call().
        """
        with self._lock:
            try:
                context = self._new_context()
                context.set_time_limit(0.45)
                walk = context.eval("""(function(input) {
                    const {ctx, seed, vary, script, preferBot, offset} = JSON.parse(input);
                    let chance = false;
                    function call(name, args, value) {
                        const out = JSON.parse(__invoke(name, JSON.stringify({args, ctx}), value, 0));
                        if (!out.ok) throw new Error("probe failed");
                        if (name === "newMatch" || name === "applyMove") chance ||= out.used_random;
                        return out.result;
                    }
                    const bot = typeof game.computerMove === "function";
                    // Vary the opening even for deterministic bots. Occasional
                    // random moves later also break cycles in long races.
                    const random = typeof game.randomMove === "function";
                    function choose(i) {
                        if (!random) return "computerMove";
                        const opening = script ? script.length + 1 : 2 + seed % 7;
                        if (!preferBot || !bot || i < opening || (i + offset) % 11 === 0)
                            return "randomMove";
                        return "computerMove";
                    }
                    // Reject immediate wins where the rules expose legal moves.
                    // Otherwise probe the bot and a bounded sample of choices.
                    function immediate(row, actor) {
                        ctx.move_count = row.index;
                        const args = [row.state, actor];
                        const options = row.state?.legal_moves;
                        const choices = Array.isArray(options) ? options.slice(0, 32) : [];
                        if (!choices.length || options.length > choices.length) {
                            if (bot) choices.push(call("computerMove", args, seed));
                            if (typeof game.randomMove === "function") {
                                for (let i = 0; i < 12; i++)
                                    choices.push(call("randomMove", args, (seed + i) >>> 0));
                            }
                        }
                        const seen = new Set();
                        for (const choice of choices) {
                            const key = JSON.stringify(choice);
                            if (choice == null || seen.has(key)) continue;
                            seen.add(key);
                            const attempt = __invoke("applyMove", JSON.stringify({args: [...args, choice], ctx}),
                                vary ? (seed + row.index + 1) >>> 0 : seed, 0);
                            const {ok, result} = JSON.parse(attempt);
                            if (!ok) continue;
                            if (result.turn === null && result.outcome?.winner_ids?.includes(actor)) return true;
                        }
                        return false;
                    }
                    let current = call("newMatch", [], seed);
                    const tail = [];
                    const steps = script ? script.length + (preferBot ? 64 : 0) : 512;
                    for (let i = 0; i < steps; i++) {
                        // Long deterministic random walks often cycle. Switch
                        // to the bot sooner, but let deals and rolls play out.
                        if (!script && !preferBot && !chance && i >= 128) return "[]";
                        ctx.move_count = i;
                        const actor = current.turn[0];
                        const move = script && i < script.length ? script[i] :
                            call(choose(i), [current.state, actor], (seed + 10000 + i + (script ? offset * 512 : 0)) >>> 0);
                        tail.push({state: current.state, turn: current.turn, move, index: i});
                        if (tail.length > 32) tail.shift();
                        current = call("applyMove", [current.state, actor, move],
                            vary ? (seed + i + 1) >>> 0 : seed);
                        if (current.turn === null) {
                            if (current.outcome?.kind !== "win") return "[]";
                            const winner = current.outcome.winner_ids[0];
                            const starts = tail.filter(t => t.turn[0] === winner);
                            if (starts.length < 2) return "[]";
                            const choices = starts.slice(-4, -1);
                            for (let j = 0; j < choices.length; j++) {
                                const first = choices[(offset + j) % choices.length];
                                if (!immediate(first, winner))
                                    return JSON.stringify(tail.slice(tail.indexOf(first)));
                            }
                            return "[]";
                        }
                    }
                    return "[]";
                })""")
                raw = walk(json.dumps(dict(ctx=ctx, seed=seed, vary=vary, script=script,
                                           preferBot=prefer_bot, offset=offset)))
                if not isinstance(raw, str) or len(raw) > 1_000_000:
                    return []
                return json.loads(raw)
            except quickjs.JSException as error:
                raise GameLogicError("puzzle simulation unavailable") from error
            finally:
                self._drop_context()

    def call(
        self,
        function: str,
        *args: Any,
        ctx: dict[str, Any] | None = None,
        seed: int | str = 0,
        now: dt.datetime | None = None,
        time_limit_seconds: float | None = None,
    ) -> Any:
        """Calls game.<function>(*args, ctx) and returns its JSON result.

        Serialized on this instance's lock (see the class docstring), with
        no JavaScript heap surviving from another call.
        """
        with self._lock:
            if self._isolate_calls:
                self._drop_context()
            if function not in GAME_FUNCTIONS:
                raise GameLogicError(f"unknown game function: {function!r}")
            input_json = json.dumps(
                {"args": list(args), "ctx": ctx or {}},
                separators=(",", ":"), allow_nan=False,
            )
            frozen_millis = int(now.timestamp() * 1000) if now is not None else 0
            self._reset_call_metrics(time_limit_seconds)
            self._last_call_boundary = (function, input_json, seed, frozen_millis)
            started = time.monotonic()
            try:
                return self._call(
                    function,
                    *args,
                    ctx=ctx,
                    seed=seed,
                    now=now,
                    time_limit_seconds=time_limit_seconds,
                    input_json=input_json,
                    frozen_millis=frozen_millis,
                )
            except GameLogicError as error:
                if self._call_phase != "input_validation":
                    if not self._call_metrics_recorded:
                        self.last_call_duration_seconds = max(0, time.monotonic() - started)
                        if self._context is not None:
                            self.last_call_memory_used_bytes = self._memory_used_bytes()
                    error.bug_report = self._bug_evidence(
                        function, input_json, seed, frozen_millis, error,
                    )
                    self._drop_context()
                raise
            except InvalidMoveError as error:
                if self._call_phase == "call":
                    error.rejected_call_report = self._bug_evidence(
                        function, input_json, seed, frozen_millis, error,
                        kind="invalid_move",
                    )
                raise
            finally:
                # Errors and InvalidMove can retain inputs in game globals too.
                if self._isolate_calls:
                    self._drop_context()

    def _call(
        self,
        function: str,
        *args: Any,
        ctx: dict[str, Any] | None = None,
        seed: int | str = 0,
        now: dt.datetime | None = None,
        time_limit_seconds: float | None = None,
        input_json: str,
        frozen_millis: int,
    ) -> Any:
        """Calls game.<function>(*args, ctx) and returns its JSON result.

        [args] and [ctx] must be JSON values (ctx.random is provided by the
        platform and must not be in [ctx]). [seed] drives ctx.random and
        Math.random for this call; [now] is the time the frozen Date shows.
        [time_limit_seconds] overrides the per-call time limit for this
        call only (playerLeft gets a longer budget: it may price its
        payout with ctx.estimateWinChance, whose walks take about a
        second); the context's usual limit is restored afterwards.
        Raises [InvalidMoveError] if the game throws InvalidMove, and
        [GameLogicError] for any bug-level failure.
        """
        if function not in GAME_FUNCTIONS:
            raise GameLogicError(f"unknown game function: {function!r}")
        if self._context is None:
            self._context = self._new_context()
        if not self._has(function):
            raise GameLogicError(f"game.{function} is not defined")
        self._call_phase = "input_validation"
        self._validate_inputs(function, args, ctx or {})
        self._call_phase = "call"
        if self._context is None:
            self._context = self._new_context()
        override = (
            time_limit_seconds
            if time_limit_seconds is not None
            and time_limit_seconds != self._time_limit_seconds
            else None
        )
        if override is not None:
            self._context.set_time_limit(override)
        self.last_call_time_limit_seconds = (
            override if override is not None else self._time_limit_seconds
        )
        self.last_call_memory_limit_bytes = self._memory_limit_bytes
        self.last_call_result = None
        started = time.monotonic()
        memory_before = self._memory_used_bytes()
        try:
            if self._invoke is None:
                raise GameLogicError("the game's QuickJS context is unavailable")
            envelope_text = self._invoke(
                function,
                input_json,
                self._effective_seed(seed),
                float(frozen_millis),
            )
        except quickjs.JSException as error:
            # Nothing came back: the call was interrupted (timeout/memory)
            # or the prelude itself failed. The context may be in a bad
            # state, so it is rebuilt before the next call.
            self._record_call_metrics(started, memory_before)
            self._drop_context()
            if _is_timeout(error):
                raise GameLogicTimeout(
                    f"game.{function} ran past the "
                    f"{override or self._time_limit_seconds}s time limit"
                ) from error
            raise GameLogicError(f"game.{function} failed: {error}") from error
        finally:
            if override is not None and self._context is not None:
                self._context.set_time_limit(self._time_limit_seconds)
        self._record_call_metrics(started, memory_before)
        try:
            envelope = json.loads(envelope_text)
        except (TypeError, ValueError) as error:
            raise GameLogicError(f"game.{function} returned an invalid JSON envelope") from error
        if not isinstance(envelope, dict):
            raise GameLogicError(f"game.{function} returned an invalid JSON envelope")
        if envelope.get("ok"):
            self._call_phase = "validation"
            self.last_call_used_random = bool(envelope.get("used_random"))
            result = envelope.get("result")
            self.last_call_result = result
            if function == "playerLeft" and isinstance(result, dict) and "payout" in result:
                # Old published versions used a scalar payout and expected a bot
                # takeover. Settle them without changing their pinned source.
                if "payouts" in result:
                    raise GameLogicError("game.playerLeft cannot return both payout and payouts")
                self._validate_result("legacyPlayerLeft", result, ctx or {})
                result = self._legacy_leave_result(result, args[1], ctx or {})
            self._validate_result(function, result, ctx or {})
            self._validate_schema_result(function, result)
            if function == "playerLeft" and isinstance(result, dict) and result.get("turn") is not None:
                if args[1] in result["turn"]:
                    raise GameLogicError("game.playerLeft returned a turn for the departing player")
                remaining = [p for p in (ctx or {}).get("players", [])
                             if p.get("kind") == "human" and p.get("active", True)
                             and p.get("id") != args[1]]
                if len(remaining) < 2:
                    raise GameLogicError("game.playerLeft must end the match when fewer than two humans remain")
            return result
        if envelope.get("kind") == "invalid_move":
            message = str(envelope.get("message", "invalid move"))
            if function in ("applyMove", "playerLeft"):
                raise InvalidMoveError(message)
            raise GameLogicError(f"game.{function} unexpectedly raised InvalidMove: {message}")
        # A game bug: the context may hold half-mutated globals, so it is
        # rebuilt before the next call.
        self._drop_context()
        message = str(envelope.get("message", "unknown error"))
        stack = str(envelope.get("stack", ""))
        detail = f"game.{function} failed: {message}"
        if stack:
            detail += f"\n{stack}"
        raise GameLogicError(detail)

    @staticmethod
    def _legacy_leave_result(result: dict[str, Any], player_id: str, ctx: dict[str, Any]) -> dict[str, Any]:
        """Compatibility for every old game version, including in-flight matches."""
        pot = ctx.get("pot", 0)
        payout = result.get("payout") or 0
        humans = [p["id"] for p in ctx.get("players", [])
                  if p.get("kind") == "human" and p.get("active", True)]
        others = [pid for pid in humans if pid != player_id]
        payouts = {player_id: payout if others else pot}
        if others:
            share, extra = divmod(pot - payout, len(others))
            payouts.update({pid: share + (i < extra) for i, pid in enumerate(others)})
        return {"state": result.get("state"), "turn": None, "payouts": payouts}

    def _validate_inputs(
        self, function: str, args: tuple[Any, ...], ctx: dict[str, Any]
    ) -> None:
        expected_args = 0 if function == "newMatch" else 3 if function in ("applyMove", "puzzleGoal") else 2
        if len(args) != expected_args:
            raise GameLogicError(
                f"game.{function} expected {expected_args} arguments, got {len(args)}"
            )
        if (
            not isinstance(ctx, dict)
            or not isinstance(ctx.get("players"), list)
            or not isinstance(ctx.get("pot"), int)
            or isinstance(ctx.get("pot"), bool)
            or ctx["pot"] < 0
            or not isinstance(ctx.get("move_count"), int)
            or isinstance(ctx.get("move_count"), bool)
            or ctx["move_count"] < 0
        ):
            raise GameLogicError("invalid platform ctx")
        players = ctx["players"]
        player_ids: set[str] = set()
        for player in players:
            if (
                not isinstance(player, dict)
                or not isinstance(player.get("id"), str)
                or not player["id"]
                or player.get("kind") not in ("human", "computer")
            ):
                raise GameLogicError("invalid player in platform ctx")
            player_ids.add(player["id"])

        if function == "newMatch":
            return
        state = args[0]
        self._validate_game_value(
            function=function, input_name="state", schema_name="state", value=state
        )
        player_id = args[1]
        if function == "viewFor":
            if player_id is not None and not isinstance(player_id, str):
                raise GameLogicError("game.viewFor playerId must be a string or null")
        elif not isinstance(player_id, str) or not player_id:
            raise GameLogicError(f"game.{function} playerId must be a non-empty string")
        elif player_id not in player_ids:
            raise GameLogicError(f"game.{function} playerId is not in ctx.players")
        if function == "applyMove":
            self._validate_game_value(
                function=function,
                input_name="move",
                schema_name="move",
                value=args[2],
                is_player_input=True,
            )

    def _validate_game_value(
        self,
        *,
        function: str,
        input_name: str,
        schema_name: str,
        value: Any,
        is_player_input: bool = False,
    ) -> None:
        message = self._schema_message(schema_name, value)
        if message is None:
            return
        record_invalid_game_input(
            game_id=self._game_id,
            game_version=self._game_version,
            function=function,
            input_name=input_name,
            message=message,
        )
        if is_player_input:
            raise InvalidMoveError(f"invalid move: {message}")
        raise GameLogicError(
            f"game.{function} received invalid {input_name}: {message}"
        )

    def _schema_message(self, schema_name: str, value: Any) -> str | None:
        if self._unrestricted_schemas[schema_name]:
            return None
        return validation_message(self._schema_validators[schema_name], value)

    def _validate_schema_result(self, function: str, result: Any) -> None:
        if function in ("computerMove", "randomMove"):
            schema_name, value = "move", result
        elif function == "viewFor":
            schema_name, value = "view", result
        elif function in ("newMatch", "applyMove", "playerJoined", "playerLeft"):
            if not isinstance(result, dict) or "state" not in result:
                return
            schema_name, value = "state", result["state"]
        else:
            return
        message = self._schema_message(schema_name, value)
        if message is not None:
            raise GameLogicError(
                f"game.{function} returned invalid {schema_name}: {message}"
            )

    @staticmethod
    def _validate_result(
        function: str, result: Any, ctx: dict[str, Any]
    ) -> None:
        """The structural checks every result must pass, from the spec: a
        turn is null or a non-empty set of current players, payouts go only
        to humans and — when the match ends — add up to the pot, and a
        leaver's payout is within the pot. Violations are game bugs."""
        if function == "puzzleGoal":
            if type(result) is not bool:
                raise GameLogicError("game.puzzleGoal must return a boolean")
            return
        if not isinstance(result, dict):
            if function in ("computerMove", "randomMove", "viewFor"):
                return
            raise GameLogicError(
                f"game.{function} must return an object, got {result!r}"
            )
        if function in ("computerMove", "randomMove", "viewFor"):
            return

        players = ctx.get("players") or []
        player_ids = {player.get("id") for player in players}
        active_ids = {p.get("id") for p in players if p.get("active", True)}
        human_ids = {
            player.get("id") for player in players
            if player.get("kind") == "human" and player.get("active", True)
        }
        pot = ctx.get("pot")
        if function in ("newMatch", "applyMove", "playerJoined", "playerLeft"):
            if "state" not in result or "turn" not in result:
                raise GameLogicError(f"game.{function} must return state and turn")
            if "payout" in result:
                raise GameLogicError(f"game.{function} must use payouts, not payout")
        if "turn" in result and result["turn"] is not None:
            turn = result["turn"]
            if not isinstance(turn, list) or not turn:
                raise GameLogicError(
                    f"game.{function} returned an empty or non-list turn"
                )
            if any(not isinstance(pid, str) for pid in turn) or len(set(turn)) != len(turn):
                raise GameLogicError(f"game.{function} returned invalid or duplicate turn ids")
            unknown = [player_id for player_id in turn if player_id not in active_ids]
            if player_ids and unknown:
                raise GameLogicError(
                    f"game.{function} returned a turn naming non-players: {unknown}"
                )
        if "outcome" in result:
            outcome = result["outcome"]
            kind = outcome.get("kind") if isinstance(outcome, dict) else None
            if "turn" not in result or result["turn"] is not None:
                raise GameLogicError(f"game.{function} can report an outcome only when the match ends")
            if kind == "win":
                winners = outcome.get("winner_ids")
                valid = (outcome.keys() == {"kind", "winner_ids"} and isinstance(winners, list)
                         and bool(winners) and all(isinstance(pid, str) and pid in player_ids for pid in winners)
                         and len(set(winners)) == len(winners))
            else:
                valid = kind in ("draw", "loss", "finished") and outcome.keys() == {"kind"}
            if not valid:
                raise GameLogicError(f"game.{function} returned an invalid outcome")
        if "ranked_ids" in result:
            ranked = result["ranked_ids"]
            outcome = result.get("outcome")
            winners = outcome.get("winner_ids", []) if isinstance(outcome, dict) else []
            if not (outcome is not None and isinstance(ranked, list) and ranked
                    and all(isinstance(pid, str) and pid in player_ids for pid in ranked)
                    and len(ranked) == len(set(ranked)) == len(player_ids)
                    and set(ranked[:len(winners)]) == set(winners)):
                raise GameLogicError(f"game.{function} returned an invalid finish order")
        payouts = result.get("payouts")
        if (function in ("newMatch", "applyMove", "playerJoined", "playerLeft") and result.get("turn") is None
                and pot and payouts is None):
            raise GameLogicError(f"game.{function} ended without payouts for the pot")
        if payouts is not None:
            if not isinstance(payouts, dict):
                raise GameLogicError(
                    f"game.{function} returned non-object payouts"
                )
            for player_id, amount in payouts.items():
                if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
                    raise GameLogicError(
                        f"game.{function} paid a non-integer or negative "
                        f"amount to {player_id!r}"
                    )
                if player_ids and player_id not in human_ids:
                    raise GameLogicError(
                        f"game.{function} paid tokens to non-human {player_id!r}"
                    )
            if result.get("turn") is None and pot is not None:
                if sum(payouts.values()) != pot:
                    raise GameLogicError(
                        f"game.{function} payouts add up to "
                        f"{sum(payouts.values())}, not the pot of {pot}"
                    )
            elif pot is not None and sum(payouts.values()) > pot:
                raise GameLogicError(f"game.{function} payouts exceed the pot")
        payout = result.get("payout")
        if payout is not None:
            if not isinstance(payout, int) or isinstance(payout, bool) or payout < 0:
                raise GameLogicError(
                    f"game.{function} returned an invalid payout {payout!r}"
                )
            if pot is not None and payout > pot:
                raise GameLogicError(
                    f"game.{function} paid a leaver {payout}, more than "
                    f"the pot of {pot}"
                )
