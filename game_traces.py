"""Server-recorded traces for the /game-test flow.

The submission stores the exact candidate under a unique submission ID. The server
check and declarative scenario progress are durable per submission. The older
whole-match and incremental traces remain available for diagnostics and existing
integrations.
"""

import datetime as dt
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from contextlib import nullcontext
from typing import Literal

from game_platform.pointer_scenarios import PointerScenario

TRACE_KIND = "game_test_traces"
CHUNK_CHARS = 180_000
MAX_MOVES_PER_MATCH = 1000
NON_TESTED_FIELDS = frozenset({
    "game_id", "game_code", "alternative_names", "hidden_alternative_names", "category",
    "popularity_score", "pass_and_play_handoff", "match_display",
})

# The five declarative play-test profiles.
RESOLUTIONS = (
    {"label": "iPhone 16 Pro Max (phone)", "width": 430, "height": 932},
    {"label": "Samsung Galaxy S25 Ultra (phone)", "width": 412, "height": 915},
    {"label": "iPad Air 11-inch (tablet)", "width": 820, "height": 1180},
    {"label": "Samsung Galaxy Tab S10 (tablet)", "width": 800, "height": 1280},
    {"label": "MacBook Air 13-inch (laptop)", "width": 1440, "height": 900},
)
RESOLUTION_LABELS = frozenset(r["label"] for r in RESOLUTIONS)
ORIENTATIONS = ("vertical", "horizontal")
MODE_PASS_AND_PLAY = "pass_and_play"
MODE_AGAINST_COMPUTERS = "against_computers"
MODE_MULTIPLAYER = "multiplayer"
MODES = (MODE_PASS_AND_PLAY, MODE_AGAINST_COMPUTERS, MODE_MULTIPLAYER)
VERIFIED_MODES = (MODE_PASS_AND_PLAY, MODE_AGAINST_COMPUTERS, MODE_MULTIPLAYER)
# Step 4 evidence bar: every (player count, human seat) pair of
# step4_required_pairs(), each with at least one recorded move (a match
# can legitimately be shorter than any fixed move count — "Count to
# three" takes exactly 3 moves).
STEP4_MIN_MOVES_PER_CONFIG = 1

SERVER_CHECK_TIMEOUT_SECONDS = 90
DEFERRED_EDIT_PROJECTION_FORMAT = "buildplay.deferred-edit.v1"


# ---------------------------------------------------------------------------
# Hashing and canonical form
# ---------------------------------------------------------------------------


def canonical_json(value) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def deferred_edit_projection_hash(readback, binding) -> str:
    """Hash the redacted readback and its binding before adding the projection digest."""
    envelope = {"readback": readback, "binding": binding}
    return hashlib.sha256(canonical_json(envelope).encode("utf-8")).hexdigest()


def _projection_datetime(value):
    if not isinstance(value, str):
        raise ValueError("The staged projection has no base update time")
    parsed = dt.datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("The staged projection base update time needs a time zone")
    return parsed


def verify_deferred_edit_readback(package, *, submission_id, inputs_hash, game_id,
                                  base_version=None, base_updated_at=None):
    """Verify an authorized loopback readback using a stage receipt and optional base pins."""
    readback = dict(package)
    body = readback.get("body")
    if (not isinstance(body, dict) or body.get("game_id") != game_id
            or readback.get("submission_id") != submission_id):
        raise ValueError("The staged readback does not match the trusted submission")
    if "projection" not in readback:
        if base_version is not None or base_updated_at is not None:
            raise ValueError("The server did not attest the deferred edit base")
        if _submission_hash(body, deferred=True) != inputs_hash:
            raise ValueError("The legacy readback does not match the full stored submission")
        return body

    projection = readback.pop("projection")
    if not isinstance(projection, dict):
        raise ValueError("The server did not attest the deferred edit projection")
    binding = dict(projection)
    digest = binding.pop("sha256", None)
    version = binding.get("base_version")
    if ("hidden_alternative_names" in body
            or binding.get("format") != DEFERRED_EDIT_PROJECTION_FORMAT
            or binding.get("inputs_hash") != inputs_hash
            or binding.get("game_id") != game_id
            or type(version) is not int or version < 1
            or (base_version is not None and version != base_version)
            or digest != deferred_edit_projection_hash(readback, binding)):
        raise ValueError("The staged projection does not match the trusted submission")
    actual_updated_at = _projection_datetime(binding.get("base_updated_at"))
    if base_updated_at is not None and actual_updated_at != _projection_datetime(base_updated_at):
        raise ValueError("The staged projection does not match the trusted base update time")
    return body


def inputs_hash(body_dict) -> str:
    # game_id is a submission-time targeting hint (which existing game a
    # partial update applies to), never part of the game's
    # identity: it is excluded, so a payload hashes the same with and
    # without it — including payloads stored before the field existed.
    # Catalog metadata has no effect on gameplay evidence.
    if isinstance(body_dict, dict):
        body_dict = {k: v for k, v in body_dict.items() if k not in NON_TESTED_FIELDS}
    return hashlib.sha256(canonical_json(body_dict).encode("utf-8")).hexdigest()


def _submission_hash(body_dict, *, deferred):
    # Manual test evidence tolerates catalog-only edits. A Build review is
    # tied to the exact stored package, including its target and metadata.
    if deferred:
        return hashlib.sha256(canonical_json(body_dict).encode("utf-8")).hexdigest()
    return inputs_hash(body_dict)


def move_md5(state, view, move) -> str:
    return hashlib.md5(
        canonical_json([state, view, move]).encode("utf-8"), usedforsecurity=False
    ).hexdigest()


# ---------------------------------------------------------------------------
# Store access (QueryStore only; traces live in Firestore)
# ---------------------------------------------------------------------------


def traces_supported(store) -> bool:
    return all(
        hasattr(store, name)
        for name in ("raw_get", "raw_put", "_query", "atomic", "ref")
    )


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _query_all(store, filters):
    rows = []
    after = None
    while True:
        docs = store._query(TRACE_KIND, filters, limit=100, after=after)
        rows.extend(doc.to_dict() for doc in docs)
        if len(docs) < 100:
            return rows
        after = docs[-1].id


def candidate_ref(store, game_id, digest_of_inputs):
    return store.ref(TRACE_KIND, "candidate:" + canonical_json([game_id, digest_of_inputs]))


def submission_by_id(store, submission_id):
    if not re.fullmatch(r"[0-9a-f]{32}", submission_id):
        return None
    row = store.raw_get(store.ref(TRACE_KIND, submission_id))
    if row and row.get("kind") == "submission" and "secret_hash" not in row:
        return {**row, "id": submission_id}
    return None


def _require_current_edit_base(store, submission, game_id, *, public=False):
    """Read the current game header in the caller's transaction, including pending writes."""
    from game_platform.service import ConflictError

    revision = submission.get("target_revision")
    if (submission.get("defer_publication") is not True or "secret_hash" in submission
            or not isinstance(game_id, str) or not game_id or game_id != submission.get("game_id")
            or not isinstance(revision, list) or len(revision) != 2
            or type(revision[0]) is not int or revision[0] < 1 or not isinstance(revision[1], str)):
        raise ConflictError("A deferred edit with a recorded base revision is required")
    read = getattr(store, "get_game_without_code", store.get_game)
    game = read(game_id)
    if (game is None or game.deleted or (public and not game.published)
            or [game.version, _iso(game.updated_at)] != revision):
        raise ConflictError("The game no longer matches the deferred edit base")


def record_submission(store, *, game_name, body_dict, browser_version=None, runtime_schemas=None,
                      public_rules_state=False, ui_required=False, defer_publication=False, target_revision=None,
                      build_id=None, pointer_scenarios=None):
    """Step 1: store the exact import payload under test, chunked like a
    game body, and return the submission row."""
    submission_id = secrets.token_hex(16)
    ref = store.ref(TRACE_KIND, submission_id)
    text = canonical_json(body_dict)
    parts = [text[i : i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)]
    row = {
        "kind": "submission",
        "submission_id": submission_id,
        "game_name": game_name,
        "game_id": body_dict.get("game_id"),
        "inputs_hash": _submission_hash(body_dict, deferred=defer_publication),
        "chunks": len(parts),
        "created_at": _now(),
        "created_ns": time.time_ns(),
    }
    if public_rules_state:
        row["public_rules_state"] = True
    if ui_required:
        row["ui_required"] = True
    if pointer_scenarios:
        row["pointer_scenarios_required"] = True
    if defer_publication:
        row["defer_publication"] = True
        row["target_revision"] = target_revision
        if build_id:
            row["build_id"] = build_id
    with store.atomic():
        # Validation ran outside this transaction. Detect any intervening edit
        # before saving the candidate or scheduling its browser audit.
        if defer_publication and target_revision is not None:
            _require_current_edit_base(store, row, body_dict.get("game_id"))
        for i, part in enumerate(parts):
            store.raw_put(
                ref.collection("chunks").document(f"{i:06}"), {"text": part}
            )
        store.raw_put(ref, row)
        # Only manual submissions may provide evidence to POST/PATCH /games.
        # A missing digest points to the latest draft for mismatch diagnostics.
        if not defer_publication:
            store.raw_put(candidate_ref(store, row["game_id"], None), {"submission_id": submission_id})
            store.raw_put(candidate_ref(store, row["game_id"], row["inputs_hash"]),
                          {"submission_id": submission_id})
        if browser_version is not None:
            from game_platform.game_browser_audit import enqueue
            enqueue(store, row, body=body_dict, version=browser_version, runtime_schemas=runtime_schemas,
                    pointer_scenarios=pointer_scenarios)
    return {"id": submission_id, **row}


def load_submission_body(store, row):
    ref = store.ref(TRACE_KIND, row["id"])
    parts = []
    for i in range(row["chunks"]):
        chunk = store.raw_get(ref.collection("chunks").document(f"{i:06}"))
        if chunk is None:
            raise ValueError("submission body chunk is missing")
        parts.append(chunk["text"])
    body = json.loads("".join(parts))
    # A pending browser audit may still refer to a pre-migration body.
    body.pop("game_addition_request_id_and_secret", None)
    if ("secret_hash" not in row
            and _submission_hash(body, deferred=row.get("defer_publication")) != row["inputs_hash"]):
        raise ValueError("submission body does not match its recorded inputs")
    return body


def matching_submission(store, game_id, expected_hash):
    pointer = store.raw_get(candidate_ref(store, game_id, expected_hash))
    if pointer:
        row = submission_by_id(store, pointer["submission_id"])
        if row and row["game_id"] == game_id and (expected_hash is None or row["inputs_hash"] == expected_hash):
            return row
    return None


def _merged_edit_mismatch(store, submitted, expected):
    summary = "the merged PATCH payload differs from the recorded test"
    try:
        tested = load_submission_body(store, submitted)
    except ValueError:
        return summary
    fields = sorted(
        key for key in expected.keys() - NON_TESTED_FIELDS
        if key not in tested or canonical_json(tested[key]) != canonical_json(expected[key])
    )
    if "declarative_ui" in fields and "client_code" in fields:
        fields.remove("client_code")  # The compatibility HTML is generated from the presentation.
    return summary + (f" (different fields: {', '.join(fields)})" if fields else "")


def record_row(store, row):
    row = {"created_at": _now(), "created_ns": time.time_ns(), **row}
    store.raw_put(store.ref(TRACE_KIND, secrets.token_hex(16)), row)
    return row


def rows_for_submission(store, submission_id, *, kind=None):
    filters = [("submission_id", "==", submission_id)]
    if kind is not None:
        filters.append(("kind", "==", kind))
    return _query_all(store, tuple(filters))


# ---------------------------------------------------------------------------
# Step 2: the server-side checks, run in a killable subprocess
# ---------------------------------------------------------------------------


def run_server_checks(body, *, regressions=None):
    """The four server-side platform checks (localization is a client-text
    lint and runs at import). Returns the report dict recorded in step 2's
    trace row. Game bugs surface as failed checks, not exceptions."""
    from game_platform import game_checks
    from game_platform.game_testing import format_report, test_server_code

    from game_platform.game_logic import GameLogicError
    from game_platform.public_game_state import verify_public_view

    if body.all_state_public:
        try:
            verify_public_view(body.server_code)
        except GameLogicError as exc:
            return {"passed": False, "error": str(exc), "checks": {}}
        if body.unit_tests["view_schema"] != body.unit_tests["state_schema"]:
            return {"passed": False, "error": "Public rules state uses the same schema for state and view", "checks": {}}
    spec = {"tests": body.unit_tests, "public_rules_state": body.all_state_public}
    rules = body.game_rules()
    started = time.monotonic()
    checks = {
        "approved_examples": game_checks.examples(
            body.client_code, body.server_code, spec, rules
        ),
        "settlement_probes": game_checks.settlement_probes(
            body.client_code, body.server_code, spec, rules
        ),
        "move_agreement": game_checks.move_agreement(
            body.client_code, body.server_code, spec, rules
        ),
    }
    report = test_server_code(
        body.server_code,
        game_schemas={
            "state": body.unit_tests["state_schema"],
            "move": body.unit_tests["move_schema"],
            "view": body.unit_tests["view_schema"],
        },
        rules=rules,
        contract=body.unit_tests,
        public_rules_state=body.all_state_public,
        budget_seconds=24,
        first_walk_budget_seconds=game_checks.FIRST_WALK_BUDGET_SECONDS,
        build_regressions=regressions,
        max_walks=1000,
    )
    checks["random_walks"] = {
        "passed": report.passed,
        "details": format_report(report),
    }
    return {
        "passed": all(result["passed"] for result in checks.values()),
        "checks": checks,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "walks_completed": report.walks_completed,
        "moves_made": report.moves_made,
        "states_visited": report.states_visited,
        "terminal_states": report.terminal_states,
        **({"regressions": regressions} if regressions is not None else {}),
    }


def run_server_checks_subprocess(body, *, regressions=None):
    """run_server_checks in a subprocess, so a hanging game cannot hang the
    request (mirrors agent_import.verify_submission)."""
    from game_platform.game_builder_worker import environment
    command = [sys.executable, "-m", "game_platform.game_traces"]
    timeout = SERVER_CHECK_TIMEOUT_SECONDS
    if regressions is not None:
        command.append("--build-check")
        # Allow the first walk to run under the half-core authoring quota.
        # Keep the subprocess CPU limit at SERVER_CHECK_TIMEOUT_SECONDS.
        from game_platform.game_checks import FIRST_WALK_BUDGET_SECONDS
        timeout += FIRST_WALK_BUDGET_SECONDS
    try:
        result = subprocess.run(
            command, **({"env": environment()} if regressions is not None else {}),
            input=json.dumps({"body": body.model_dump(), "regressions": regressions}),
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "passed": False,
            "error": f"server checks exceeded the {timeout} second limit",
        }
    if result.returncode:
        return {"passed": False, "error": "server checks could not run"}
    response = json.loads(result.stdout)
    if "error" in response:
        return {"passed": False, "error": response["error"]}
    return response["report"]


# ---------------------------------------------------------------------------
# Steps 3 and 5: replay a finished match against the step-1 server code
# ---------------------------------------------------------------------------


def _logic_for(body):
    from game_platform.game_contract import ContractLogic

    return ContractLogic(
        body.server_code,
        body.unit_tests,
        game_schemas=body.game_schemas(),
        game_id="game-test-verify",
    )


def _ctx_players(players):
    return [
        {
            key: player[key]
            for key in ("id", "kind", "display_name", "picture_url", "max_loss")
        }
        for player in players
    ]


def apply_step(logic, *, players, pot, match_seed, index, state, entry):
    """Apply one recorded move with the submission's server code, in the
    page's own ctx/seed scheme. Returns (result, None) or
    (None, failure-detail-dict). Shared by the whole-match replay and by
    the per-move session validation, so the two can never drift apart."""
    mover = players[entry["player_index"]]["id"]
    ctx = {
        "players": [dict(p) for p in _ctx_players(players)],
        "pot": pot,
        "move_count": index,
    }
    seed = (match_seed + index) % 2**32
    try:
        result = logic.call(
            "applyMove", state, mover, entry["move"], ctx=ctx, seed=seed
        )
    except Exception as exc:
        return None, {
            "move_index": index,
            "error": f"applyMove rejected or failed at move {index}: {exc}",
        }
    return result, None


def check_step_result(result, *, index, strict_single_turn):
    """The turn-shape rules for one applied move: with
    [strict_single_turn] (the single-player modes: pass-and-play and
    against the computer), the next turn must name exactly one player, or
    be null ending the match — a multi-player turn cannot be played on
    the single shared screen. Returns a failure dict or None."""
    turn = result.get("turn")
    if strict_single_turn and turn is not None and len(turn) != 1:
        return {
            "move_index": index,
            "error": f"the next turn after move {index} names {len(turn)} players; "
            "a single-player match must have exactly one player in the "
            "next turn, or no next turn when the match ends",
        }
    return None


def replay_match(body, *, players, pot, match_seed, states, moves, strict_single_turn=False, require_terminal=True):
    """Re-apply every recorded move with the submission's server code, in
    the page's own ctx/seed scheme, and compare each resulting state.
    Returns (True, None) or (False, failure-detail-dict).

    With [require_terminal] false (an against-the-computer session
    stopped at the move cap), the last move may leave a next turn."""
    logic = _logic_for(body)
    for i, entry in enumerate(moves):
        result, failure = apply_step(
            logic,
            players=players,
            pot=pot,
            match_seed=match_seed,
            index=i,
            state=states[i],
            entry=entry,
        )
        if failure is not None:
            return False, failure
        if canonical_json(result.get("state")) != canonical_json(states[i + 1]):
            return False, {
                "move_index": i,
                "error": f"the state after move {i} does not match the recorded match",
                "expected": states[i + 1],
                "actual": result.get("state"),
            }
        failure = check_step_result(
            result, index=i, strict_single_turn=strict_single_turn
        )
        if failure is not None:
            return False, failure
        turn = result.get("turn")
        if i < len(moves) - 1 and turn is None:
            return False, {
                "move_index": i,
                "error": f"the match ended at move {i}, before all recorded moves were played",
            }
        if require_terminal and i == len(moves) - 1 and turn is not None:
            return False, {
                "move_index": i,
                "error": "the match is not over: the final state still has a next turn",
            }
    return True, None


# ---------------------------------------------------------------------------
# Steps 3–5: incremental play sessions, one verified move at a time
# ---------------------------------------------------------------------------


class StepFailure(Exception):
    """One move failed server-side validation; carries the failure dict
    the endpoints return as the 422 detail."""

    def __init__(self, failure):
        super().__init__(failure.get("error", "step failed"))
        self.failure = failure


def _write_chunks(store, doc_ref, text):
    """Store [text] under [doc_ref]'s chunks subcollection, the layout
    submission bodies use; returns the chunk count."""
    parts = [
        text[i : i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)
    ] or [""]
    for i, part in enumerate(parts):
        store.raw_put(
            doc_ref.collection("chunks").document(f"{i:06}"), {"text": part}
        )
    return len(parts)


def _read_chunks(store, doc_ref, count):
    parts = []
    for i in range(count):
        chunk = store.raw_get(doc_ref.collection("chunks").document(f"{i:06}"))
        if chunk is None:
            raise ValueError("a stored chunk is missing")
        parts.append(chunk["text"])
    return "".join(parts)


def record_revision_evidence(store, binding, build_id, evidence, *,
                             kind: Literal["revision_evidence", "revision_previews"] = "revision_evidence"):
    """Keep approved synthetic evidence private and tied to the reviewed submission."""
    submission_id = binding["submission_id"]
    with store.atomic():
        row = submission_by_id(store, submission_id)
        if (not row or not row.get("game_id") or not row.get("defer_publication")
                or row.get("build_id") != build_id or row["inputs_hash"] != binding["inputs_hash"]):
            raise ValueError("The revision evidence belongs to a different submission")
        ref = store.ref(TRACE_KIND, kind.replace("_", "-") + ":" + submission_id)
        chunks = _write_chunks(store, ref, canonical_json(evidence))
        store.raw_put(ref, {"kind": kind, "game_id": row["game_id"],
                            "submission_id": submission_id, "inputs_hash": row["inputs_hash"],
                            "chunks": chunks, "created_at": _now()})


def _session_ref(store, session_id):
    return store.ref(TRACE_KIND, session_id)


def get_session(store, session_id):
    row = store.raw_get(_session_ref(store, session_id))
    if row is None or row.get("kind") != "session":
        return None
    return row


def create_session(store, *, submission_id, session_id, mode, config, players, pot, match_seed, initial_state, initial_turn):
    """Open a play session for a match about to be played: store its
    header and initial state. Any other open session for the submission
    is abandoned — the page plays one match at a time, and a fresh start
    supersedes the match it replaces (a reload instead resumes the open
    session, see open_session)."""
    # A cached miss is not authority to create a globally keyed session.
    # Check existence and write the initial evidence in the same transaction.
    with store.atomic():
        ref = _session_ref(store, session_id)
        if store.raw_get(ref) is not None:
            raise ValueError("a session with this id already exists")
        for other in _query_all(
            store,
            (
                ("kind", "==", "session"),
                ("submission_id", "==", submission_id),
                ("status", "==", "open"),
            ),
        ):
            if other["session_id"] == session_id:
                continue
            stale = dict(other)
            stale["status"] = "abandoned"
            store.raw_put(_session_ref(store, other["session_id"]), stale)
        row = {
            "kind": "session",
            "session_id": session_id,
            "submission_id": submission_id,
            "mode": mode,
            "num_players": config["num_players"],
            "resolution": config["resolution"],
            "orientation": config["orientation"],
            "human_player_index": config.get("human_player_index"),
            "players": players,
            "pot": pot,
            "match_seed": match_seed,
            "initial_turn": initial_turn,
            "move_count": 0,
            "status": "open",
            "created_at": _now(),
            "created_ns": time.time_ns(),
            "updated_ns": time.time_ns(),
        }
        row["initial_chunks"] = _write_chunks(
            store, ref, canonical_json(initial_state)
        )
        store.raw_put(ref, row)
    return row


def _entry_ref(store, session_id, index):
    return _session_ref(store, session_id).collection("entries").document(
        f"{index:06}"
    )


def _entry(store, session_id, index):
    return store.raw_get(_entry_ref(store, session_id, index))


def _state_before(store, row):
    """The session's current (last recorded) state."""
    if row["move_count"] == 0:
        return json.loads(
            _read_chunks(
                store, _session_ref(store, row["session_id"]), row["initial_chunks"]
            )
        )
    entry = _entry(store, row["session_id"], row["move_count"] - 1)
    return json.loads(
        _read_chunks(
            store, _entry_ref(store, row["session_id"], row["move_count"] - 1),
            entry["chunks"],
        )
    )


def record_verified_row(store, *, submission_id, session_id, mode, num_players, resolution, orientation, moves):
    record_row(
        store,
        {
            "kind": "match_verified",
            "submission_id": submission_id,
            "session_id": session_id,
            "mode": mode,
            "num_players": num_players,
            "resolution": resolution,
            "orientation": orientation,
            "moves": moves,
        },
    )


def append_session_move(store, row, *, body, player_index, move, view, state_after, turn_after):
    """Verify and record one move of an open session. The move is
    re-applied to the session's last recorded state with the submission's
    server code; only when the result matches the claimed next state is
    anything stored. Returns (session row, finished). Raises StepFailure
    with the replay-style failure dict when the move does not check out —
    the session is left exactly as it was, so play can resume from the
    last recorded move."""
    index = row["move_count"]
    if index >= MAX_MOVES_PER_MATCH:
        raise StepFailure(
            {"move_index": index, "error": "too many moves in one match"}
        )
    state_before = _state_before(store, row)
    result, failure = apply_step(
        _logic_for(body),
        players=row["players"],
        pot=row["pot"],
        match_seed=row["match_seed"],
        index=index,
        state=state_before,
        entry={"player_index": player_index, "move": move},
    )
    if failure is not None:
        raise StepFailure(failure)
    if canonical_json(result.get("state")) != canonical_json(state_after):
        raise StepFailure(
            {
                "move_index": index,
                "error": f"the state after move {index} does not match the recorded match",
                "expected": state_after,
                "actual": result.get("state"),
            }
        )
    failure = check_step_result(
        result,
        index=index,
        strict_single_turn=row["mode"]
        in (MODE_PASS_AND_PLAY, MODE_AGAINST_COMPUTERS),
    )
    if failure is not None:
        raise StepFailure(failure)
    turn = result.get("turn")
    if canonical_json(turn) != canonical_json(turn_after):
        raise StepFailure(
            {
                "move_index": index,
                "error": f"the turn after move {index} reported by the page "
                "does not match the server code's result",
            }
        )
    record_row(
        store,
        {
            "kind": "move",
            "submission_id": row["submission_id"],
            "session_id": row["session_id"],
            "mode": row["mode"],
            "num_players": row["num_players"],
            "resolution": row["resolution"],
            "orientation": row["orientation"],
            "human_player_index": row["human_player_index"],
            "player_index": player_index,
            "move_number": index,
            "md5": move_md5(state_before, view, move),
        },
    )
    finished = turn is None
    updated = dict(row)
    updated["move_count"] = index + 1
    updated["updated_ns"] = time.time_ns()
    if finished:
        updated["status"] = "finished"
    entry_ref = _entry_ref(store, row["session_id"], index)
    with store.atomic():
        chunks = _write_chunks(store, entry_ref, canonical_json(state_after))
        store.raw_put(
            entry_ref,
            {
                "player_index": player_index,
                "move": move,
                "turn_after": turn,
                "chunks": chunks,
            },
        )
        store.raw_put(_session_ref(store, row["session_id"]), updated)
    if finished:
        record_verified_row(
            store,
            submission_id=row["submission_id"],
            session_id=row["session_id"],
            mode=row["mode"],
            num_players=row["num_players"],
            resolution=row["resolution"],
            orientation=row["orientation"],
            moves=index + 1,
        )
    return updated, finished


def last_entry_matches(store, row, *, player_index, move, state_after):
    """True when the session's last recorded move is exactly this one —
    a retried append of a move that already landed (its response was
    lost on the wire) succeeds without recording it twice."""
    if row["move_count"] == 0:
        return False
    entry = _entry(store, row["session_id"], row["move_count"] - 1)
    if entry is None or entry["player_index"] != player_index:
        return False
    if canonical_json(entry["move"]) != canonical_json(move):
        return False
    recorded = json.loads(
        _read_chunks(
            store,
            _entry_ref(store, row["session_id"], row["move_count"] - 1),
            entry["chunks"],
        )
    )
    return canonical_json(recorded) == canonical_json(state_after)


def close_session(store, row):
    """Finish a step-4 session that stopped at the move cap without a
    terminal move: its moves were each verified as they were appended,
    so closing only writes the verified row."""
    if row["mode"] != MODE_AGAINST_COMPUTERS:
        raise ValueError("only an against-the-computer session can be closed early")
    if row["move_count"] < 1:
        raise ValueError("the session has no recorded moves to verify")
    updated = dict(row)
    updated["status"] = "finished"
    updated["updated_ns"] = time.time_ns()
    store.raw_put(_session_ref(store, row["session_id"]), updated)
    record_verified_row(
        store,
        submission_id=row["submission_id"],
        session_id=row["session_id"],
        mode=row["mode"],
        num_players=row["num_players"],
        resolution=row["resolution"],
        orientation=row["orientation"],
        moves=row["move_count"],
    )
    return updated


def abandon_session(store, row):
    updated = dict(row)
    updated["status"] = "abandoned"
    updated["updated_ns"] = time.time_ns()
    store.raw_put(_session_ref(store, row["session_id"]), updated)
    return updated


def open_session(store, submission_id):
    """The submission's one open session (latest, if several somehow
    remain), or None."""
    rows = _query_all(
        store,
        (
            ("kind", "==", "session"),
            ("submission_id", "==", submission_id),
            ("status", "==", "open"),
        ),
    )
    if not rows:
        return None
    rows.sort(key=lambda r: (r.get("created_ns", 0), r["session_id"]))
    return rows[-1]


def session_payload(store, row):
    """Everything the page needs to resume an open session: its header,
    every recorded state (initial first), every move and every turn."""
    ref = _session_ref(store, row["session_id"])
    states = [json.loads(_read_chunks(store, ref, row["initial_chunks"]))]
    moves = []
    turns = [row.get("initial_turn")]
    for i in range(row["move_count"]):
        entry_ref = _entry_ref(store, row["session_id"], i)
        entry = store.raw_get(entry_ref)
        moves.append({"player_index": entry["player_index"], "move": entry["move"]})
        turns.append(entry["turn_after"])
        states.append(json.loads(_read_chunks(store, entry_ref, entry["chunks"])))
    return {
        "session_id": row["session_id"],
        "mode": row["mode"],
        "config": {
            "num_players": row["num_players"],
            "resolution": row["resolution"],
            "orientation": row["orientation"],
            "human_player_index": row["human_player_index"],
        },
        "players": row["players"],
        "pot": row["pot"],
        "match_seed": row["match_seed"],
        "move_count": row["move_count"],
        "states": states,
        "moves": moves,
        "turns": turns,
    }


# ---------------------------------------------------------------------------
# Evaluating a run: what is done, what is missing
# ---------------------------------------------------------------------------


def mode_player_counts(body, mode):
    """Playable counts for one authoring mode, with legacy evidence plans intact."""
    kinds = getattr(body, "supported_match_kinds", None)
    if kinds is None:
        return sorted(body.allowed_player_counts)
    kind = "computer" if mode == MODE_AGAINST_COMPUTERS else mode
    if kind not in kinds:
        return []
    return sorted(count for count in body.allowed_player_counts
                  if mode == MODE_PASS_AND_PLAY or count >= 2)


def counts_missing(rows, body, mode):
    """Allowed player counts no verified match in [rows] has covered yet.
    Steps 3 and 5 each owe one full match per allowed player count —
    counts are not cosmetic (hands, turn rotation and per-player state
    all change with the count), so this axis is never shared or cut."""
    counts = {row["num_players"] for row in rows}
    return [
        f"a match with {count} players"
        for count in mode_player_counts(body, mode)
        if count not in counts
    ]


def display_missing(rows):
    """(missing strings, missing resolution labels, missing orientations)
    for the screen sizes and orientations no row in [rows] has covered.

    Screen coverage is judged ONCE across the whole flow — over the
    union of the step 3 and 5 verified matches and the step 4 move rows
    — not once per step: replay verification is size-blind (a transition
    verifies identically at every size), so each size only needs one
    recorded match somewhere in the run for a human to have seen the
    layout there. The gaps are charged to step 5, the last match step,
    whose list adds the matches covering whatever is still missing."""
    resolutions = {row["resolution"] for row in rows}
    missing_resolutions = [
        resolution["label"]
        for resolution in RESOLUTIONS
        if resolution["label"] not in resolutions
    ]
    orientations = {row["orientation"] for row in rows}
    missing_orientations = [o for o in ORIENTATIONS if o not in orientations]
    missing = [f"a match at {label}" for label in missing_resolutions]
    missing += [f"a match in {o} orientation" for o in missing_orientations]
    return missing, missing_resolutions, missing_orientations


def step4_required_pairs(body):
    """The (player count, human seat) pairs step 4 must record: the
    smallest player count played from its first and last seat, plus the
    largest count from its last seat when the game allows more than one
    count. The seat is the axis that matters (a roster that mis-seats
    the human stalls the match); computer moves are computed on the
    server, so screen size and orientation add nothing here — they
    still count toward the flow's shared screen coverage."""
    counts = mode_player_counts(body, MODE_AGAINST_COMPUTERS)
    if not counts:
        return []
    pairs = {(counts[0], 0), (counts[0], counts[0] - 1)}
    if len(counts) > 1:
        pairs.add((counts[-1], counts[-1] - 1))
    return sorted(pairs)


def evaluate(store, body, *, submission_id=None):
    """Return the checks for the selected submission and supplied package."""
    latest = (submission_by_id(store, submission_id) if submission_id is not None
              else matching_submission(store, body.game_id, None))
    steps = {"step1": {"done": False}, "step2": {"done": False}}
    if latest is None or latest["game_id"] != body.game_id:
        return steps, [
            "no test run was recorded for this game — start at step 1 of the "
            "/game-test flow"
        ]
    steps["step1"] = {
        "done": True,
        "submission_id": latest["id"],
        "game_name": latest.get("game_name"),
        "created_at": _iso(latest.get("created_at")),
    }
    if latest.get("inputs_hash") != _submission_hash(body.model_dump(), deferred=latest.get("defer_publication")):
        return steps, [
            "the submitted payload does not match the selected tested inputs — "
            "the code changed after step 1; restart the test flow at step 1"
        ]
    submission_id = latest["id"]
    checks = rows_for_submission(store, submission_id, kind="server_check")
    if latest.get("defer_publication"):
        # Rechecking a Build candidate can reveal a new regression. Do not
        # release it on the strength of an earlier successful walk.
        passed = max(checks, key=lambda row: row["created_ns"], default={}).get("passed", False)
    else:
        passed = any(row.get("passed") for row in checks)
    steps["step2"] = {"done": passed}
    ui_test = store.raw_get(store.ref(TRACE_KIND, "ui:" + submission_id))
    if ui_test is not None:
        complete = bool(ui_test and ui_test["complete"] and steps["step2"]["done"])
        gaps = []
        if not steps["step2"]["done"]:
            gaps.append("step 2 (server code tests) has not passed for the tested inputs")
        if not complete:
            gaps.append("finish the declarative scenarios at POST /game-test/play")
        return {**steps, "ui": {"done": complete}, "complete": complete}, gaps
    verified = rows_for_submission(store, submission_id, kind="match_verified")
    moves = rows_for_submission(store, submission_id, kind="move")
    gaps = []
    if not steps["step2"]["done"]:
        gaps.append("step 2 (server code tests) has not passed for the tested inputs")
    for step, label, mode in (
        ("step3", "step 3", MODE_PASS_AND_PLAY),
        ("step5", "step 5", MODE_MULTIPLAYER),
    ):
        rows = [row for row in verified if row["mode"] == mode]
        missing = counts_missing(rows, body, mode)
        entry = {
            "done": not missing,
            "verified": len(rows),
            "required": len(mode_player_counts(body, mode)),
            "missing": missing,
        }
        if step == "step5":
            # Screen sizes and orientations are covered once across the
            # whole flow (see display_missing); the gaps land here
            # because step 5 is the last match step.
            union = verified + [
                row for row in moves if row["mode"] == MODE_AGAINST_COMPUTERS
            ]
            d_missing, d_resolutions, d_orientations = display_missing(union)
            entry["missing"] = missing + d_missing
            entry["missing_resolutions"] = d_resolutions
            entry["missing_orientations"] = d_orientations
            entry["done"] = not entry["missing"]
            missing = entry["missing"]
        steps[step] = entry
        if missing:
            gaps.append(
                f"{label} ({mode.replace('_', ' ')}) is incomplete: missing "
                + "; ".join(missing)
            )
    pair_moves = {}
    for row in moves:
        if row["mode"] != MODE_AGAINST_COMPUTERS:
            continue
        pair = (row["num_players"], row.get("human_player_index"))
        pair_moves[pair] = pair_moves.get(pair, 0) + 1
    required_pairs = step4_required_pairs(body)
    played_pairs = [
        pair
        for pair in required_pairs
        if pair_moves.get(pair, 0) >= STEP4_MIN_MOVES_PER_CONFIG
    ]
    missing_pairs = [pair for pair in required_pairs if pair not in played_pairs]
    steps["step4"] = {
        "done": not missing_pairs,
        "configs": len(played_pairs),
        "required_configs": len(required_pairs),
        "missing": [
            f"a match with {count} players played as seat {seat}"
            for count, seat in missing_pairs
        ],
    }
    if missing_pairs:
        gaps.append(
            "step 4 (against the computer) is incomplete: missing "
            + "; ".join(steps["step4"]["missing"])
        )
    if latest.get("ui_required"):
        gaps = [gap for gap in gaps if gap.startswith("step 2 ")]
        gaps.append("finish the declarative scenarios at POST /game-test/play")
        steps["ui"] = {"done": False}
    steps["complete"] = not gaps
    return steps, gaps


def assert_complete(platform, body, *, submission_id=None):
    """The POST /games gate: raises InvalidRequestError listing what the
    test flow still owes. Stores without Firestore traces (local dev) skip
    the gate — production always runs the query store."""
    from game_platform.service import InvalidRequestError

    store = getattr(platform, "_store", None)
    if store is None or not traces_supported(store):
        return
    expected = body.model_dump()
    row = (submission_by_id(store, submission_id) if submission_id is not None
           else matching_submission(store, body.game_id, inputs_hash(expected)))
    if row and row.get("defer_publication"):
        raise InvalidRequestError("This submission requires explicit publication after Build review.")
    if row is None and body.game_id and (alternate := matching_submission(store, body.game_id, None)):
        raise InvalidRequestError(
            "Game testing is incomplete: " + _merged_edit_mismatch(store, alternate, expected)
            + ". Include the tested values in PATCH or run the full test flow "
              "for the exact payload after merging with the current game."
        )
    _, gaps = evaluate(store, body, submission_id=row["id"] if row else "")
    if gaps:
        raise InvalidRequestError(
            "Game testing is incomplete: "
            + "; ".join(gaps)
            + ". Run the full test flow at /game-test, then resubmit the identical payload."
        )


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


# ---------------------------------------------------------------------------
# HTTP authoring and trace endpoints
# ---------------------------------------------------------------------------


def make_router(platform_dependency, require_local):
    from fastapi import APIRouter, Depends, HTTPException, Request, Response
    from pydantic import BaseModel, Field
    from starlette.concurrency import run_in_threadpool

    from game_platform.agent_import import GameImport, GameSubmission
    from game_platform import game_builder_javascript
    from game_platform.game_testing import MAX_PATH_BYTES, MAX_REGRESSIONS, ReplayPath
    from game_platform.request_limits import acquire_game_validation

    router = APIRouter(dependencies=[Depends(require_local)])

    def validation_slot(request: Request):
        with acquire_game_validation(request):
            yield

    class JavaScriptIn(BaseModel):
        source: str = Field(max_length=game_builder_javascript.MAX_SOURCE_BYTES)
        profile: Literal["scratch", "server", "ui"] = "scratch"

    class ConfigIn(BaseModel):
        num_players: int = Field(ge=1, le=10)
        resolution: str
        orientation: str
        human_player_index: int | None = None

    class SubmissionIn(BaseModel, extra="forbid"):
        game_name: str = Field(min_length=1, max_length=200)
        body: dict
        defer_publication: bool = Field(default=False, strict=True)
        build_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
        pointer_scenarios: list[PointerScenario] = Field(default_factory=list, max_length=2)

    class PublishIn(BaseModel, extra="forbid"):
        submission_id: str = Field(pattern=r"^[0-9a-f]{32}$")
        inputs_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    class ServerCheckIn(BaseModel):
        submission_id: str
        regressions: list[ReplayPath] | None = Field(default=None, max_length=MAX_REGRESSIONS)
        pointer_status: bool = Field(default=False, strict=True)

    class MoveIn(BaseModel):
        submission_id: str
        session_id: str = Field(min_length=1, max_length=100)
        mode: str
        config: ConfigIn
        player_index: int = Field(ge=0, le=9)
        move_number: int = Field(ge=0)
        state: object
        view: object
        move: object

    class PlayerIn(BaseModel):
        id: str
        kind: str = "human"
        display_name: str = ""
        picture_url: str = ""
        max_loss: int = 0

    class MoveEntryIn(BaseModel):
        player_index: int = Field(ge=0, le=9)
        move: object

    class VerifyMatchIn(BaseModel):
        submission_id: str
        session_id: str = Field(min_length=1, max_length=100)
        mode: str
        config: ConfigIn
        players: list[PlayerIn] = Field(min_length=1, max_length=10)
        pot: int = 0
        match_seed: int
        states: list
        moves: list[MoveEntryIn]

    def store_of(platform):
        store = getattr(platform, "_store", None)
        if store is None or not traces_supported(store):
            raise HTTPException(
                501, "game test traces require the Firestore query store"
            )
        return store

    def check_config(config, body, mode):
        if config.resolution not in RESOLUTION_LABELS:
            raise HTTPException(422, f"unknown resolution {config.resolution!r}")
        if config.orientation not in ORIENTATIONS:
            raise HTTPException(422, f"unknown orientation {config.orientation!r}")
        if config.num_players not in body.allowed_player_counts:
            raise HTTPException(
                422,
                f"the game does not allow {config.num_players} players",
            )
        if config.num_players not in mode_player_counts(body, mode):
            raise HTTPException(422, "the player count is not supported in this play mode")

    def evaluate_javascript(request, payload):
        with acquire_game_validation(request):
            return game_builder_javascript.evaluate(payload.source, payload.profile)

    @router.post("/game-test/javascript", openapi_extra={"requestBody": {
        "required": True, "content": {"application/json": {"schema": JavaScriptIn.model_json_schema()}},
    }})
    async def test_javascript(request: Request):
        # Bound the body before parsing it, including requests using chunked transfer.
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > game_builder_javascript.MAX_BODY_BYTES:
                raise HTTPException(413, "JavaScript test request is too large")
            raw.extend(chunk)
        try:
            payload = JavaScriptIn.model_validate_json(raw)
            source_bytes = len(payload.source.encode("utf-8"))
        except ValueError:
            raise HTTPException(422, "invalid JavaScript test request") from None
        if source_bytes > game_builder_javascript.MAX_SOURCE_BYTES:
            raise HTTPException(413, "JavaScript source exceeds 64 KiB")
        return await run_in_threadpool(evaluate_javascript, request, payload)

    def require_submission(store, submission_id):
        row = submission_by_id(store, submission_id)
        if row is None:
            raise HTTPException(
                404, "no step 1 submission with that id"
            )
        return row

    def stored_body(store, row):
        try:
            body = load_submission_body(store, row)
            body.setdefault("alternative_names", [])
            return GameImport.model_validate(body)
        except Exception:
            raise HTTPException(422, "the stored step 1 inputs are invalid; upload corrected inputs") from None

    @router.post("/game-test/submissions", status_code=201, dependencies=[Depends(validation_slot)])
    def submit_inputs(request: Request, payload: SubmissionIn, platform=Depends(platform_dependency)):
        """Stage a candidate. Deferred two-player multiplayer edits may include up to two ordered pointer scenarios.

        Each step uses an exact English board button label and a point normalized to its viewport-clipped bounds.
        The runner starts a fresh match per scenario and device; use earlier legal moves to set up later steps.
        A select step requires an unselected control to become selected without a move; a move step requires the
        supplied move and the resulting move count rendered by both clients. A blocked point fails, with no fallback.
        Poll POST /game-test/server-check with submission_id and pointer_status: true for the two browser results.
        The same submission must pass before deferred publication; existing server, play and review checks still apply.
        """
        store = store_of(platform)
        try:
            model = GameImport if payload.body.get("game_id") else GameSubmission
            body = model.model_validate(payload.body)
        except Exception:
            raise HTTPException(422, "the submission payload is invalid; check the game artifact contract") from None
        # The inputs are stored server-side from here on, so they must pass
        # the same verification as a final submission (translations,
        # artifacts and all the code checks) before anything is recorded.
        from game_platform.agent_import import game_edit_target, verify_submission

        target = game_edit_target(platform, body.game_id) if body.game_id else None
        if payload.build_id and (not payload.defer_publication or payload.game_name != body.name):
            raise HTTPException(422, "Build requires deferred review of the named candidate")
        scenarios = [scenario.model_dump() for scenario in payload.pointer_scenarios]
        if scenarios:
            if not payload.defer_publication or not target or 2 not in mode_player_counts(body, MODE_MULTIPLAYER):
                raise HTTPException(422, "Pointer scenarios require a deferred edit supporting two-player multiplayer")
            if len(canonical_json(scenarios).encode()) > 8192:
                raise HTTPException(422, "Pointer scenarios exceed 8192 bytes")
            if not request.app.state.pointer_audit_enabled:
                raise HTTPException(503, "The browser audit is unavailable")
        verified = (verify_submission(body, capture_regressions=True)
                    if payload.defer_publication else verify_submission(body))
        row = record_submission(
            store,
            game_name=payload.game_name,
            body_dict=body.model_dump(),
            public_rules_state=verified.get("public_rules_state", False),
            ui_required=not body.game_id or payload.defer_publication,
            defer_publication=payload.defer_publication,
            build_id=payload.build_id,
            target_revision=[target.version, _iso(target.updated_at)] if target else None,
            browser_version=target.version + 1 if scenarios and target is not None else None,
            pointer_scenarios=scenarios,
        )
        return {
            "submission_id": row["id"],
            "inputs_hash": row["inputs_hash"],
            "created_at": _iso(row["created_at"]),
        }

    @router.get("/game-test/submission")
    def get_submission(submission_id: str, response: Response, require_current_public_base: bool = False,
                       platform=Depends(platform_dependency)):
        """Read a redacted submission using direct loopback.

        A deferred edit with a recorded target includes an optional projection object.
        Compare its inputs_hash with the stage receipt and check its format, game_id
        and base_version. base_updated_at identifies the stored target revision.
        Verify projection.sha256 over the UTF-8 JSON object with keys readback
        (the response except projection) and binding (projection except sha256).
        Canonical JSON sorts keys, uses compact separators and preserves Unicode.
        Pin the base version and update time from the previously verified baseline
        when that revision must match the stage. The candidate's output version
        can remain unchanged after publication and does not establish its base.
        Trust the response only on the authorized loopback connection. Server
        checks and publication still use the full stored submission.

        By default the projection describes the historical base. Set
        require_current_public_base=true to require that revision to be
        published at read time. Check for X-BuildPlay-Current-Public-Base:
        verified on success. Older servers may ignore the query parameter.
        """
        store = store_of(platform)
        with store.atomic() if require_current_public_base else nullcontext():
            row = require_submission(store, submission_id)
            body = load_submission_body(store, row)
            if require_current_public_base:
                _require_current_edit_base(store, row, body.get("game_id"), public=True)
        if require_current_public_base:
            response.headers["X-BuildPlay-Current-Public-Base"] = "verified"
            response.headers["Cache-Control"] = "no-store"
        body.pop("hidden_alternative_names", None)
        readback = {
            "submission_id": row["id"],
            "game_name": row["game_name"],
            "created_at": _iso(row["created_at"]),
            "body": body,
        }
        target = row.get("target_revision")
        if row.get("defer_publication") and target and "secret_hash" not in row:
            version, updated_at = target
            binding = {
                "format": DEFERRED_EDIT_PROJECTION_FORMAT,
                "inputs_hash": row["inputs_hash"],
                "game_id": row["game_id"],
                "base_version": version,
                "base_updated_at": updated_at,
            }
            readback = {
                **readback,
                "projection": {**binding, "sha256": deferred_edit_projection_hash(readback, binding)},
            }
        return readback

    @router.post("/game-test/server-check", dependencies=[Depends(validation_slot)])
    def server_check(request: Request, payload: ServerCheckIn, platform=Depends(platform_dependency)):
        """Run server checks, or read the pointer audit with pointer_status: true.

        Build regression paths share a separate CPU allowance of 24 seconds per
        path, capped at 60 CPU seconds and twice the CPU allowance in elapsed
        time. Replays do not replace fresh walks or extend the request limit.
        """
        store = store_of(platform)
        row = require_submission(store, payload.submission_id)
        if payload.pointer_status:
            from game_platform.game_browser_audit import evidence

            if payload.regressions is not None or not row.get("pointer_scenarios_required"):
                raise HTTPException(422, "Pointer status requires a submission with pointer scenarios and no regressions")
            return evidence(store, row, game_id=row["game_id"])
        body = stored_body(store, row)
        if payload.regressions is None:
            report = run_server_checks_subprocess(body)
        else:
            paths = [path.model_dump() for path in payload.regressions]
            if any(len(json.dumps(path["moves"])) > MAX_PATH_BYTES for path in paths):
                raise HTTPException(422, "Regression path too large")
            report = run_server_checks_subprocess(body, regressions=paths)
        record = {
            "kind": "server_check",
            "submission_id": payload.submission_id,
            "passed": bool(report.get("passed")),
            "duration_ms": report.get("duration_ms"),
            "walks_completed": report.get("walks_completed"),
            "moves_made": report.get("moves_made"),
            "states_visited": report.get("states_visited"),
            "terminal_states": report.get("terminal_states"),
            "checks": _compact_checks(report.get("checks")),
            "error": report.get("error"),
        }
        record_row(store, record)
        return report

    from game_platform.ui_authoring import PlayIn

    async def wait_for_authoring(request: Request):
        if request.headers.getlist("X-BuildPlay-Wait-For-Authoring") == ["1"]:
            await request.app.state.game_validation_rate.wait_for_authoring()

    @router.post("/game-test/play", dependencies=[Depends(wait_for_authoring), Depends(validation_slot)])
    def play_candidate(request: Request, payload: PlayIn, platform=Depends(platform_dependency)):
        """Local callers can send X-BuildPlay-Wait-For-Authoring: 1 to wait up to one second
        for an active author before the usual single admission check.
        """
        return play_or_publish(platform, payload)

    @router.post("/game-test/publish", dependencies=[Depends(validation_slot)])
    def publish_candidate(request: Request, payload: PublishIn, platform=Depends(platform_dependency)):
        return play_or_publish(platform, payload, settings=request.app.state.bug_report_config)

    def play_or_publish(platform, payload, *, settings=None):
        from game_platform import ui_authoring
        from game_platform.agent_import import (
            GameUpdate, game_edit_target, merge_update, publish_game_update,
            publish_new_game, verify_submission,
        )
        from game_platform.game_logic import GameLogicError, InvalidMoveError
        from game_platform.schemas import GameOut
        from game_platform.service import ConflictError, InvalidRequestError

        store = store_of(platform)
        submission = require_submission(store, payload.submission_id)
        deferred = submission.get("defer_publication", False)
        publishing = isinstance(payload, PublishIn)
        ref = ui_authoring.progress_ref(store, submission["id"])
        body = stored_body(store, submission)
        if publishing:
            if not deferred or payload.inputs_hash != submission["inputs_hash"]:
                raise HTTPException(409, "Publication requires the exact deferred submission")
            with store.atomic():
                row = store.raw_get(ref)
                if not row or not row.get("complete"):
                    raise HTTPException(409, "Finish the declarative scenarios before publication")
                if row.get("game_id"):
                    # A retry may see the new target revision after a successful edit.
                    return {"status": "published", "game_id": row["game_id"],
                            "version": row["version"], "name": body.name}
                if submission.get("pointer_scenarios_required"):
                    from game_platform.game_browser_audit import evidence

                    if evidence(store, submission, game_id=submission["game_id"])["state"] != "passed":
                        raise HTTPException(409, "Requested pointer scenarios must pass on this submission before publication")
        target = None
        if body.game_id:
            target = game_edit_target(platform, body.game_id)
        try:
            target_revision = [target.version, _iso(target.updated_at)] if target else None
            if publishing:
                if target_revision != submission["target_revision"]:
                    raise ConflictError("The game changed after submission; submit the new candidate")
                progress = {}
                response = {}
            else:
                progress, response = ui_authoring.play(
                    store, submission, body, payload, target_revision=target_revision,
                )
                if response["status"] != "complete":
                    if payload.suggest and response["status"] == "playing":
                        failure = {} if deferred else None
                        if deferred and target is not None and target.published and not response.get("stale_revision"):
                            events = ui_authoring.suggest_deferred_events(
                                store, submission, body, progress, target_revision=target_revision, diagnostic=failure,
                            )
                        else:
                            events = ui_authoring.suggest_events(body, progress, diagnostic=failure)
                        response["suggested_events"] = events
                        if failure:
                            response["suggestion_failure"] = failure
                    return response
                if deferred:
                    return {**response, "status": "review", "submission_id": submission["id"],
                            "inputs_hash": submission["inputs_hash"]}

            # Finish expensive checks outside the transaction. Commit the game
            # and its play result together so a lost reply cannot create a second game.
            if target is not None:
                candidate = GameUpdate.model_validate(body.model_dump(exclude_none=True))
                merged, changed = merge_update(target, candidate,
                                               preserve_translations=bool(submission.get("build_id")))
                if publishing and _submission_hash(merged.model_dump(), deferred=True) != submission["inputs_hash"]:
                    raise ConflictError("The merged edit differs from the reviewed candidate")
                if not publishing and changed and target_revision != progress.get("target_revision"):
                    raise ConflictError("The game changed during testing; submit the new candidate")
                verified = verify_submission(merged, changed_fields=changed,
                                             capture_regressions=publishing) if changed else None
            else:
                candidate = GameSubmission.model_validate(body.model_dump())
                verified = verify_submission(candidate, capture_regressions=publishing)
                store.ensure_game_codes()
            with store.atomic():
                row = store.raw_get(ref)
                if not row or not row.get("complete"):
                    raise ConflictError("The completed play result is no longer available")
                if row.get("game_id"):
                    return {**response, "status": "published", "game_id": row["game_id"],
                            "version": row["version"], "name": body.name}
                if publishing:
                    # Even an unchanged edit commits a publication receipt.
                    if target is not None:
                        _require_current_edit_base(store, submission, body.game_id)
                    steps, _ = evaluate(store, body, submission_id=submission["id"])
                    if not steps.get("ui", {}).get("done"):
                        raise ConflictError("Publication requires successful server and play checks")
                if submission.get("build_id"):
                    from game_platform.report_build import ReportBuild
                    jobs = ReportBuild(store)
                    job = jobs.publication_job(submission["build_id"], submission, settings=settings)
                    if target:
                        from game_platform.build_policy import verify_revision
                        original, _ = merge_update(target, GameUpdate())
                        if job.get("original_hash") != _submission_hash(original.model_dump(), deferred=True):
                            raise ConflictError("The original game differs from the version examined by the reviewer")
                        verify_revision(original.model_dump(), merged.model_dump(),
                                        delegated=bool(job.get("delegated_by")))
                if target is None:
                    game = publish_new_game(platform, candidate, verified)
                elif changed:
                    game = publish_game_update(platform, target, merged, changed, verified)
                else:
                    game = GameOut.of(target)
                if submission.get("build_id"):
                    jobs.update(job, stage="ready", game_id=game.id, title=game.name, draft_name=None,
                                published_game_version=game.version if target is None or changed else None)
                store.raw_put(ref, {**row, "game_id": game.id, "version": game.version})
            return {**response, "status": "published", "game_id": game.id, "version": game.version, "name": game.name}
        except ConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (InvalidRequestError, GameLogicError, InvalidMoveError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/game-test/moves", status_code=201)
    def record_move(request: Request, payload: MoveIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        if payload.mode not in MODES:
            raise HTTPException(422, f"unknown play mode {payload.mode!r}")
        row = require_submission(store, payload.submission_id)
        check_config(payload.config, stored_body(store, row), payload.mode)
        digest = move_md5(payload.state, payload.view, payload.move)
        record_row(
            store,
            {
                "kind": "move",
                "submission_id": payload.submission_id,
                "session_id": payload.session_id,
                "mode": payload.mode,
                "num_players": payload.config.num_players,
                "resolution": payload.config.resolution,
                "orientation": payload.config.orientation,
                "human_player_index": payload.config.human_player_index,
                "player_index": payload.player_index,
                "move_number": payload.move_number,
                "md5": digest,
            },
        )
        return {"md5": digest}

    @router.post("/game-test/verify-match", dependencies=[Depends(validation_slot)])
    def verify_match(request: Request, payload: VerifyMatchIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        if payload.mode not in VERIFIED_MODES:
            raise HTTPException(
                422,
                "match verification is for pass-and-play, against-the-computer "
                "and multiplayer matches",
            )
        if not payload.moves or len(payload.states) != len(payload.moves) + 1:
            raise HTTPException(
                422, "states must hold the initial state plus one per move"
            )
        if len(payload.moves) > MAX_MOVES_PER_MATCH:
            raise HTTPException(422, "too many moves in one match")
        row = require_submission(store, payload.submission_id)
        body = stored_body(store, row)
        check_config(payload.config, body, payload.mode)
        if payload.config.num_players != len(payload.players):
            raise HTTPException(
                422, "the player roster does not match the configuration"
            )
        for entry in payload.moves:
            if entry.player_index >= len(payload.players):
                raise HTTPException(422, "a move names a player outside the roster")
        ok, failure = replay_match(
            body,
            players=[player.model_dump() for player in payload.players],
            pot=payload.pot,
            match_seed=payload.match_seed,
            states=payload.states,
            moves=[entry.model_dump() for entry in payload.moves],
            strict_single_turn=payload.mode
            in (MODE_PASS_AND_PLAY, MODE_AGAINST_COMPUTERS),
            require_terminal=payload.mode != MODE_AGAINST_COMPUTERS,
        )
        if not ok:
            raise HTTPException(422, failure)
        record_verified_row(
            store,
            submission_id=payload.submission_id,
            session_id=payload.session_id,
            mode=payload.mode,
            num_players=payload.config.num_players,
            resolution=payload.config.resolution,
            orientation=payload.config.orientation,
            moves=len(payload.moves),
        )
        return {"verified": True, "moves_verified": len(payload.moves)}

    class SessionIn(BaseModel):
        submission_id: str
        session_id: str = Field(min_length=1, max_length=100)
        mode: str
        config: ConfigIn
        players: list[PlayerIn] = Field(min_length=1, max_length=10)
        pot: int = 0
        match_seed: int
        initial_state: object
        initial_turn: list[str] | None = None

    class SessionMoveIn(BaseModel):
        submission_id: str
        player_index: int = Field(ge=0, le=9)
        move: object
        view: object = None
        state_after: object
        turn_after: list[str] | None = None

    class SessionRefIn(BaseModel):
        submission_id: str

    def check_turn(turn, players, field):
        if turn is None:
            return
        ids = {player.id for player in players}
        if not isinstance(turn, list) or any(t not in ids for t in turn):
            raise HTTPException(
                422, f"{field} must be null or a list of roster player ids"
            )

    def owned_session(store, submission_id, session_id):
        row = get_session(store, session_id)
        if (
            row is None
            or row["submission_id"] != submission_id
        ):
            raise HTTPException(404, "no session with that id for this submission")
        return row

    @router.post("/game-test/sessions", status_code=201)
    def start_session(request: Request, payload: SessionIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        if payload.mode not in MODES:
            raise HTTPException(422, f"unknown play mode {payload.mode!r}")
        row = require_submission(store, payload.submission_id)
        body = stored_body(store, row)
        check_config(payload.config, body, payload.mode)
        if payload.config.num_players != len(payload.players):
            raise HTTPException(
                422, "the player roster does not match the configuration"
            )
        check_turn(payload.initial_turn, payload.players, "initial_turn")
        try:
            session = create_session(
                store,
                submission_id=payload.submission_id,
                session_id=payload.session_id,
                mode=payload.mode,
                config=payload.config.model_dump(),
                players=[player.model_dump() for player in payload.players],
                pot=payload.pot,
                match_seed=payload.match_seed,
                initial_state=payload.initial_state,
                initial_turn=payload.initial_turn,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        return {"session_id": session["session_id"], "move_count": 0, "status": "open"}

    @router.post("/game-test/sessions/{session_id}/moves", status_code=201, dependencies=[Depends(validation_slot)])
    def append_move(request: Request, session_id: str, payload: SessionMoveIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        row = owned_session(store, payload.submission_id, session_id)
        if payload.player_index >= len(row["players"]):
            raise HTTPException(422, "the move names a player outside the roster")
        if row["status"] == "finished":
            return {
                "move_count": row["move_count"],
                "finished": True,
                "duplicate": True,
            }
        if row["status"] != "open":
            raise HTTPException(409, "the session is not open")
        if last_entry_matches(
            store,
            row,
            player_index=payload.player_index,
            move=payload.move,
            state_after=payload.state_after,
        ):
            return {
                "move_count": row["move_count"],
                "finished": False,
                "duplicate": True,
            }
        sub = require_submission(store, payload.submission_id)
        body = stored_body(store, sub)
        try:
            updated, finished = append_session_move(
                store,
                row,
                body=body,
                player_index=payload.player_index,
                move=payload.move,
                view=payload.view,
                state_after=payload.state_after,
                turn_after=payload.turn_after,
            )
        except StepFailure as exc:
            raise HTTPException(422, exc.failure)
        return {"move_count": updated["move_count"], "finished": finished}

    @router.post("/game-test/sessions/{session_id}/close")
    def close(request: Request, session_id: str, payload: SessionRefIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        row = owned_session(store, payload.submission_id, session_id)
        if row["status"] == "finished":
            return {"finished": True, "moves_verified": row["move_count"]}
        if row["status"] != "open":
            raise HTTPException(409, "the session is not open")
        try:
            updated = close_session(store, row)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return {"finished": True, "moves_verified": updated["move_count"]}

    @router.post("/game-test/sessions/{session_id}/abandon")
    def abandon(request: Request, session_id: str, payload: SessionRefIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        row = owned_session(store, payload.submission_id, session_id)
        if row["status"] == "open":
            abandon_session(store, row)
        return {"abandoned": True}

    @router.get("/game-test/open-session")
    def get_open_session(submission_id: str, platform=Depends(platform_dependency)):
        store = store_of(platform)
        row = require_submission(store, submission_id)
        session = open_session(store, row["id"])
        return {
            "submission_id": row["id"],
            "session": session_payload(store, session) if session else None,
        }

    @router.get("/game-test/status")
    def status(submission_id: str, platform=Depends(platform_dependency)):
        store = store_of(platform)
        row = require_submission(store, submission_id)
        body = stored_body(store, row)
        steps, gaps = evaluate(store, body, submission_id=row["id"])
        return {
            "submission": {
                "id": row["id"],
                "game_name": row.get("game_name"),
                "created_at": _iso(row.get("created_at")),
            },
            "steps": steps,
            "gaps": gaps,
            "complete": not gaps,
        }

    return router


def _compact_checks(checks):
    if not checks:
        return None
    compact = {}
    for name, result in checks.items():
        details = result.get("details")
        text = details if isinstance(details, str) else canonical_json(details)
        compact[name] = {
            "passed": bool(result.get("passed")),
            "details": text[:4000],
        }
    return compact


if __name__ == "__main__":
    try:
        if hasattr(os, "nice"):
            # The disposable validator competes with live requests on this VM.
            os.nice(10)
        from game_platform.agent_import import GameImport
        if "--build-check" in sys.argv[1:]:
            from game_platform.game_builder_worker import restrict
            restrict(cpu_seconds=SERVER_CHECK_TIMEOUT_SECONDS)
        request = json.loads(sys.stdin.read())

        report = run_server_checks(GameImport.model_validate(request["body"]),
                                   regressions=request.get("regressions"))
        print(json.dumps({"report": report}, default=str))
    except Exception:
        # Like agent_import's runner: never echo submitted code or internals.
        print(
            json.dumps(
                {
                    "error": "the server code or schemas could not be checked; "
                    "run the page's local checks for details"
                }
            )
        )
