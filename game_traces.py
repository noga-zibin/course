"""Server-recorded traces for the /game-test flow.

The submission stores the exact candidate under its credential hash. The server
check and declarative scenario progress are durable per submission. The older
whole-match and incremental traces remain available for diagnostics and existing
integrations.
"""

import datetime as dt
import hashlib
import json
import re
import secrets as secrets_module
import subprocess
import sys
import time
from contextlib import contextmanager
from typing import Literal

TRACE_KIND = "game_test_traces"
CHUNK_CHARS = 180_000
MAX_MOVES_PER_MATCH = 1000
NON_TESTED_FIELDS = frozenset({
    "game_id", "alternative_names", "hidden_alternative_names", "category",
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


# ---------------------------------------------------------------------------
# Hashing and canonical form
# ---------------------------------------------------------------------------


def canonical_json(value) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def secret_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def inputs_hash(body_dict) -> str:
    # game_id is a submission-time targeting hint (which existing game a
    # master-password update applies to), never part of the game's
    # identity: it is excluded, so a payload hashes the same with and
    # without it — including payloads stored before the field existed.
    # Catalog metadata has no effect on gameplay evidence.
    if isinstance(body_dict, dict):
        body_dict = {k: v for k, v in body_dict.items() if k not in NON_TESTED_FIELDS}
    return hashlib.sha256(canonical_json(body_dict).encode("utf-8")).hexdigest()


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


def candidate_ref(store, digest, game_id, digest_of_inputs):
    return store.ref(TRACE_KIND, "candidate:" + canonical_json([digest, game_id, digest_of_inputs]))


def submission_by_id(store, digest, submission_id):
    if not re.fullmatch(r"[0-9a-f]{32}", submission_id):
        return None
    row = store.raw_get(store.ref(TRACE_KIND, submission_id))
    if row and row.get("kind") == "submission" and secrets_module.compare_digest(row["secret_hash"], digest):
        return {**row, "id": submission_id}
    return None


def record_submission(store, *, secret, game_name, body_dict, browser_version=None, runtime_schemas=None,
                      public_rules_state=False, ui_required=False):
    """Step 1: store the exact import payload under test, chunked like a
    game body, and return the submission row."""
    submission_id = secrets_module.token_hex(16)
    ref = store.ref(TRACE_KIND, submission_id)
    stored_body = dict(body_dict)
    credential_redacted = "game_addition_request_id_and_secret" in stored_body
    if credential_redacted:
        if stored_body.pop("game_addition_request_id_and_secret") != secret:
            raise ValueError("submission credential does not match its payload")
    text = canonical_json(stored_body)
    parts = [text[i : i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)]
    row = {
        "kind": "submission",
        "submission_id": submission_id,
        "secret_hash": secret_hash(secret),
        "game_name": game_name,
        "game_id": body_dict.get("game_id"),
        "inputs_hash": inputs_hash(body_dict),
        "chunks": len(parts),
        "created_at": _now(),
        "created_ns": time.time_ns(),
    }
    if public_rules_state:
        row["public_rules_state"] = True
    if credential_redacted:
        row["credential_redacted"] = True
    if ui_required:
        row["ui_required"] = True
    with store.atomic():
        for i, part in enumerate(parts):
            store.raw_put(
                ref.collection("chunks").document(f"{i:06}"), {"text": part}
            )
        store.raw_put(ref, row)
        store.raw_put(candidate_ref(store, row["secret_hash"], row["game_id"], row["inputs_hash"]),
                      {"submission_id": submission_id})
        if browser_version is not None:
            from game_platform.game_browser_audit import enqueue
            enqueue(store, row, body=stored_body, version=browser_version, runtime_schemas=runtime_schemas)
    return {"id": submission_id, **row}


def load_submission_body(store, row, *, secret=None, include_credential=True):
    ref = store.ref(TRACE_KIND, row["id"])
    parts = []
    for i in range(row["chunks"]):
        chunk = store.raw_get(ref.collection("chunks").document(f"{i:06}"))
        if chunk is None:
            raise ValueError("submission body chunk is missing")
        parts.append(chunk["text"])
    body = json.loads("".join(parts))
    if not include_credential:
        body.pop("game_addition_request_id_and_secret", None)
        return body
    if row.get("credential_redacted"):
        if secret is None or not secrets_module.compare_digest(secret_hash(secret), row["secret_hash"]):
            raise ValueError("the matching submission credential is required")
        # Authorizing credentials are not game content. Reconstruct the exact
        # tested payload only for a caller that already supplied its secret.
        body["game_addition_request_id_and_secret"] = secret
        if inputs_hash(body) != row["inputs_hash"]:
            raise ValueError("submission body does not match its recorded inputs")
    return body


def submissions_with_ids(store, digest):
    """All step-1 rows for a secret hash, oldest first, each with its id."""
    found = []
    after = None
    while True:
        docs = store._query(
            TRACE_KIND,
            (("secret_hash", "==", digest), ("kind", "==", "submission")),
            limit=100,
            after=after,
        )
        for doc in docs:
            row = doc.to_dict()
            # The document id is the store's hashed ref key; the row's own
            # submission_id field is the identity every other row points at.
            row["id"] = row["submission_id"]
            found.append(row)
        if len(docs) < 100:
            break
        after = docs[-1].id
    found.sort(key=lambda r: (r.get("created_ns", 0), r["id"]))
    return found


def latest_submission(store, digest):
    rows = submissions_with_ids(store, digest)
    return rows[-1] if rows else None


def matching_submission(store, digest, game_id, expected_hash):
    match, _ = _find_candidate_submissions(store, digest, game_id, expected_hash)
    return match


def _find_candidate_submissions(store, digest, game_id, expected_hash):
    """Find the exact test and, on a miss, the newest test in the same scope."""
    pointer = store.raw_get(candidate_ref(store, digest, game_id, expected_hash))
    if pointer:
        row = submission_by_id(store, digest, pointer["submission_id"])
        if row and row.get("game_id") == game_id and row["inputs_hash"] == expected_hash:
            return row, None
    # Backward compatibility for recorded inputs predating the candidate index.
    latest = None
    for row in reversed(submissions_with_ids(store, digest)):
        exact = row["inputs_hash"] == expected_hash
        if not exact and (latest is not None or game_id is None or row.get("game_id") != game_id):
            continue
        target = row.get("game_id")
        if "game_id" not in row:
            target = load_submission_body(store, row, include_credential=False).get("game_id")
        if target == game_id or target is None:
            if exact:
                return row, None
            latest = row
    return None, latest


def _merged_edit_mismatch(store, submitted, expected):
    summary = "the merged PATCH payload differs from the recorded test"
    try:
        tested = load_submission_body(store, submitted, include_credential=False)
    except ValueError:
        return summary
    fields = sorted(
        key for key in expected.keys() - NON_TESTED_FIELDS - {"game_addition_request_id_and_secret"}
        if key not in tested or canonical_json(tested[key]) != canonical_json(expected[key])
    )
    if "declarative_ui" in fields and "client_code" in fields:
        fields.remove("client_code")  # The compatibility HTML is generated from the presentation.
    return summary + (f" (different fields: {', '.join(fields)})" if fields else "")


def record_row(store, row):
    row = {"created_at": _now(), "created_ns": time.time_ns(), **row}
    store.raw_put(store.ref(TRACE_KIND, secrets_module.token_hex(16)), row)
    return row


def rows_for_submission(store, submission_id, *, kind=None):
    filters = [("submission_id", "==", submission_id)]
    if kind is not None:
        filters.append(("kind", "==", kind))
    return _query_all(store, tuple(filters))


# ---------------------------------------------------------------------------
# Step 2: the server-side checks, run in a killable subprocess
# ---------------------------------------------------------------------------


def run_server_checks(body):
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
    }


def run_server_checks_subprocess(body):
    """run_server_checks in a subprocess, so a hanging game cannot hang the
    request (mirrors agent_import.verify_submission)."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "game_platform.game_traces"],
            input=json.dumps({"body": body.model_dump()}),
            text=True,
            capture_output=True,
            timeout=SERVER_CHECK_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "passed": False,
            "error": f"server checks exceeded the {SERVER_CHECK_TIMEOUT_SECONDS} second limit",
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


def _session_ref(store, session_id):
    return store.ref(TRACE_KIND, session_id)


def get_session(store, session_id):
    row = store.raw_get(_session_ref(store, session_id))
    if row is None or row.get("kind") != "session":
        return None
    return row


def create_session(store, *, secret, submission_id, session_id, mode, config, players, pot, match_seed, initial_state, initial_turn):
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
            "secret_hash": secret_hash(secret),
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


def record_verified_row(store, *, secret, submission_id, session_id, mode, num_players, resolution, orientation, moves):
    record_row(
        store,
        {
            "kind": "match_verified",
            "secret_hash": secret_hash(secret),
            "submission_id": submission_id,
            "session_id": session_id,
            "mode": mode,
            "num_players": num_players,
            "resolution": resolution,
            "orientation": orientation,
            "moves": moves,
        },
    )


def append_session_move(store, row, *, secret, body, player_index, move, view, state_after, turn_after):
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
            "secret_hash": secret_hash(secret),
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
            secret=secret,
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


def close_session(store, row, *, secret):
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
        secret=secret,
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


def counts_missing(rows, body):
    """Allowed player counts no verified match in [rows] has covered yet.
    Steps 3 and 5 each owe one full match per allowed player count —
    counts are not cosmetic (hands, turn rotation and per-player state
    all change with the count), so this axis is never shared or cut."""
    counts = {row["num_players"] for row in rows}
    return [
        f"a match with {count} players"
        for count in body.allowed_player_counts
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
    counts = sorted(body.allowed_player_counts)
    pairs = {(counts[0], 0), (counts[0], counts[0] - 1)}
    if len(counts) > 1:
        pairs.add((counts[-1], counts[-1] - 1))
    return sorted(pairs)


def evaluate(store, secret, body, *, submission_id=None):
    """Return the checks for the selected submission and supplied package."""
    digest = secret_hash(secret)
    latest = (submission_by_id(store, digest, submission_id) if submission_id is not None
              else latest_submission(store, digest))
    steps = {"step1": {"done": False}, "step2": {"done": False}}
    if latest is None:
        return steps, [
            "no test run was recorded for this secret — start at step 1 of the "
            "/game-test flow"
        ]
    steps["step1"] = {
        "done": True,
        "submission_id": latest["id"],
        "game_name": latest.get("game_name"),
        "created_at": _iso(latest.get("created_at")),
    }
    if latest.get("inputs_hash") != inputs_hash(body.model_dump()):
        return steps, [
            "the submitted payload does not match the selected tested inputs — "
            "the code changed after step 1; restart the test flow at step 1"
        ]
    submission_id = latest["id"]
    checks = rows_for_submission(store, submission_id, kind="server_check")
    steps["step2"] = {"done": any(row.get("passed") for row in checks)}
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
        missing = counts_missing(rows, body)
        entry = {
            "done": not missing,
            "verified": len(rows),
            "required": len(body.allowed_player_counts),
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
    credential = body.game_addition_request_id_and_secret
    alternate = None
    if submission_id is None:
        expected = body.model_dump()
        row, alternate = _find_candidate_submissions(store, secret_hash(credential), body.game_id,
                                                     inputs_hash(expected))
        submission_id = row["id"] if row else ""
    if alternate is not None:
        raise InvalidRequestError(
            "Game testing is incomplete: " + _merged_edit_mismatch(store, alternate, expected)
            + ". Include the tested values in PATCH or run the full test flow "
              "for the exact payload after merging with the current game."
        )
    _, gaps = evaluate(store, credential, body, submission_id=submission_id)
    if gaps:
        raise InvalidRequestError(
            "Game testing is incomplete: "
            + "; ".join(gaps)
            + ". Run the full test flow at /game-test with this game's "
            "game_addition_request_id_and_secret, then resubmit the identical payload."
        )


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


# ---------------------------------------------------------------------------
# HTTP authoring and trace endpoints
# ---------------------------------------------------------------------------


def make_router(platform_dependency):
    from fastapi import APIRouter, Depends, Header, HTTPException, Request
    from pydantic import BaseModel, Field
    from starlette.concurrency import run_in_threadpool

    from game_platform.agent_import import GameImport, GameSubmission
    from game_platform import game_builder_javascript

    router = APIRouter()

    @contextmanager
    def acquire_validation_slot(request: Request):
        # Share the import budget: test-page checks spawn the same expensive
        # validators and must not provide an unbounded bypass around POST /games.
        slots = request.app.state.import_slots
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "game validation is busy; try again later",
                                headers={"Retry-After": "15"})
        try:
            yield
        finally:
            slots.release()

    def validation_slot(request: Request):
        with acquire_validation_slot(request):
            yield

    class JavaScriptIn(BaseModel):
        secret: str = Field(min_length=1, max_length=200)
        source: str = Field(max_length=game_builder_javascript.MAX_SOURCE_BYTES)
        profile: Literal["scratch", "server", "ui"] = "scratch"

    class ConfigIn(BaseModel):
        num_players: int = Field(ge=1, le=10)
        resolution: str
        orientation: str
        human_player_index: int | None = None

    class SubmissionIn(BaseModel):
        secret: str
        game_name: str = Field(min_length=1, max_length=200)
        body: dict

    class ServerCheckIn(BaseModel):
        secret: str
        submission_id: str

    class MoveIn(BaseModel):
        secret: str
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
        secret: str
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

    def check_secret(secret, request):
        # Master credentials authorize PATCH without creation's random-secret
        # minimum. The same credential must work throughout its recorded test
        # flow, including every session operation and readback.
        password = request.app.state.master_password
        is_master = bool(password) and secrets_module.compare_digest(
            secret.encode(), password.encode())
        if not 1 <= len(secret) <= 200 or (len(secret) < 16 and not is_master):
            raise HTTPException(
                422, "the secret must be 16 to 200 characters, or the configured master password"
            )

    def check_config(config, body):
        if config.resolution not in RESOLUTION_LABELS:
            raise HTTPException(422, f"unknown resolution {config.resolution!r}")
        if config.orientation not in ORIENTATIONS:
            raise HTTPException(422, f"unknown orientation {config.orientation!r}")
        if config.num_players not in body.allowed_player_counts:
            raise HTTPException(
                422,
                f"the game does not allow {config.num_players} players",
            )

    def evaluate_javascript(request, payload):
        with acquire_validation_slot(request):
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
        check_secret(payload.secret, request)
        return await run_in_threadpool(evaluate_javascript, request, payload)

    def owned_submission(store, secret, submission_id):
        row = submission_by_id(store, secret_hash(secret), submission_id)
        if row is None:
            raise HTTPException(
                404, "no step 1 submission with that id for this secret"
            )
        return row

    def stored_body(store, row, secret):
        try:
            body = load_submission_body(store, row, secret=secret)
            body.setdefault("alternative_names", [])
            return GameImport.model_validate(body)
        except Exception:
            raise HTTPException(422, "the stored step 1 inputs are invalid; upload corrected inputs") from None

    @router.post("/game-test/submissions", status_code=201, dependencies=[Depends(validation_slot)])
    def submit_inputs(request: Request, payload: SubmissionIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(payload.secret, request)
        try:
            model = GameImport if payload.body.get("game_id") else GameSubmission
            body = model.model_validate(payload.body)
        except Exception:
            raise HTTPException(422, "the submission payload is invalid; check the game artifact contract") from None
        if body.game_addition_request_id_and_secret != payload.secret:
            raise HTTPException(
                422,
                "the secret must equal the payload's game_addition_request_id_and_secret",
            )
        # The inputs are stored server-side from here on, so they must pass
        # the same verification as a final submission (translations,
        # artifacts and all the code checks) before anything is recorded.
        from game_platform.agent_import import game_edit_target, is_master, verify_submission

        if body.game_id:
            game_edit_target(request, platform, body.game_id, payload.secret)
        verified = verify_submission(body)
        row = record_submission(
            store,
            secret=payload.secret,
            game_name=payload.game_name,
            body_dict=body.model_dump(),
            public_rules_state=verified.get("public_rules_state", False),
            ui_required=not body.game_id and not is_master(request, payload.secret),
        )
        return {
            "submission_id": row["id"],
            "inputs_hash": row["inputs_hash"],
            "created_at": _iso(row["created_at"]),
        }

    @router.get("/game-test/submission")
    def get_submission(request: Request, secret: str, submission_id: str | None = None,
                 platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(secret, request)
        row = (owned_submission(store, secret, submission_id) if submission_id is not None
               else latest_submission(store, secret_hash(secret)))
        if row is None:
            raise HTTPException(
                404,
                "no inputs stored for this secret — store them first with "
                "POST /game-test/submissions",
            )
        return {
            "submission_id": row["id"],
            "game_name": row["game_name"],
            "created_at": _iso(row["created_at"]),
            "body": load_submission_body(store, row, secret=secret),
        }

    @router.post("/game-test/server-check", dependencies=[Depends(validation_slot)])
    def server_check(request: Request, payload: ServerCheckIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(payload.secret, request)
        row = owned_submission(store, payload.secret, payload.submission_id)
        body = stored_body(store, row, payload.secret)
        report = run_server_checks_subprocess(body)
        record = {
            "kind": "server_check",
            "secret_hash": secret_hash(payload.secret),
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

    @router.post("/game-test/play", dependencies=[Depends(validation_slot)])
    def play_candidate(request: Request, payload: PlayIn, platform=Depends(platform_dependency)):
        from game_platform import ui_authoring
        from game_platform.agent_import import (
            GameUpdate, game_edit_target, is_master, merge_update, publish_game_update,
            publish_new_game, verify_submission,
        )
        from game_platform.game_logic import GameLogicError, InvalidMoveError
        from game_platform.schemas import GameOut
        from game_platform.service import ConflictError, InvalidRequestError

        store = store_of(platform)
        check_secret(payload.secret, request)
        submission = owned_submission(store, payload.secret, payload.submission_id)
        body = stored_body(store, submission, payload.secret)
        target = None
        if body.game_id:
            target = game_edit_target(request, platform, body.game_id, payload.secret)
        elif is_master(request, payload.secret):
            raise HTTPException(422, "Use a new game secret to publish a game")
        try:
            target_revision = [target.version, _iso(target.updated_at)] if target else None
            progress, response = ui_authoring.play(
                store, submission, body, payload, target_revision=target_revision,
            )
            if response["status"] != "complete":
                if payload.suggest and response["status"] == "playing":
                    response["suggested_events"] = ui_authoring.suggest_events(body, progress)
                return response

            # Import after the trace transaction commits. A retry after a lost
            # response can recover the already-published content.
            candidate = GameUpdate.model_validate(body.model_dump(exclude_none=True))
            if target is not None:
                merged, changed = merge_update(target, candidate)
                if changed and target_revision != progress.get("target_revision"):
                    raise ConflictError("The game changed during testing; submit the new candidate")
                if changed:
                    verified = verify_submission(merged, changed_fields=changed)
                    game = publish_game_update(platform, target, merged, changed, verified)
                else:
                    game = GameOut.of(target)
            else:
                existing = platform.find_game_by_addition_request_id(payload.secret)
                if existing is not None:
                    _, changed = merge_update(existing, candidate)
                    if changed or not existing.published:
                        raise ConflictError("This secret already identifies a different published game")
                    game = GameOut.of(existing)
                else:
                    game = publish_new_game(platform, GameSubmission.model_validate(body.model_dump()))
            ref = ui_authoring.progress_ref(store, submission["id"])
            with store.atomic():
                row = store.raw_get(ref)
                store.raw_put(ref, {**row, "game_id": game.id, "version": game.version})
            return {**response, "status": "published", "game_id": game.id, "version": game.version, "name": game.name}
        except ConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (InvalidRequestError, GameLogicError, InvalidMoveError, ValueError) as exc:
            raise HTTPException(422, str(exc).replace(payload.secret, "[private credential]")) from exc

    @router.post("/game-test/moves", status_code=201)
    def record_move(request: Request, payload: MoveIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(payload.secret, request)
        if payload.mode not in MODES:
            raise HTTPException(422, f"unknown play mode {payload.mode!r}")
        row = owned_submission(store, payload.secret, payload.submission_id)
        check_config(payload.config, stored_body(store, row, payload.secret))
        digest = move_md5(payload.state, payload.view, payload.move)
        record_row(
            store,
            {
                "kind": "move",
                "secret_hash": secret_hash(payload.secret),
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
        check_secret(payload.secret, request)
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
        row = owned_submission(store, payload.secret, payload.submission_id)
        body = stored_body(store, row, payload.secret)
        check_config(payload.config, body)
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
            secret=payload.secret,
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
        secret: str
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
        secret: str
        submission_id: str
        player_index: int = Field(ge=0, le=9)
        move: object
        view: object = None
        state_after: object
        turn_after: list[str] | None = None

    class SessionRefIn(BaseModel):
        secret: str
        submission_id: str

    def check_turn(turn, players, field):
        if turn is None:
            return
        ids = {player.id for player in players}
        if not isinstance(turn, list) or any(t not in ids for t in turn):
            raise HTTPException(
                422, f"{field} must be null or a list of roster player ids"
            )

    def owned_session(store, secret, submission_id, session_id):
        row = get_session(store, session_id)
        if (
            row is None
            or row["submission_id"] != submission_id
            or row["secret_hash"] != secret_hash(secret)
        ):
            raise HTTPException(404, "no session with that id for this submission")
        return row

    @router.post("/game-test/sessions", status_code=201)
    def start_session(request: Request, payload: SessionIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(payload.secret, request)
        if payload.mode not in MODES:
            raise HTTPException(422, f"unknown play mode {payload.mode!r}")
        row = owned_submission(store, payload.secret, payload.submission_id)
        body = stored_body(store, row, payload.secret)
        check_config(payload.config, body)
        if payload.config.num_players != len(payload.players):
            raise HTTPException(
                422, "the player roster does not match the configuration"
            )
        check_turn(payload.initial_turn, payload.players, "initial_turn")
        try:
            session = create_session(
                store,
                secret=payload.secret,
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

    @router.post("/game-test/sessions/{session_id}/moves", status_code=201)
    def append_move(request: Request, session_id: str, payload: SessionMoveIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(payload.secret, request)
        row = owned_session(store, payload.secret, payload.submission_id, session_id)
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
        sub = owned_submission(store, payload.secret, payload.submission_id)
        body = stored_body(store, sub, payload.secret)
        try:
            updated, finished = append_session_move(
                store,
                row,
                secret=payload.secret,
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
        check_secret(payload.secret, request)
        row = owned_session(store, payload.secret, payload.submission_id, session_id)
        if row["status"] == "finished":
            return {"finished": True, "moves_verified": row["move_count"]}
        if row["status"] != "open":
            raise HTTPException(409, "the session is not open")
        try:
            updated = close_session(store, row, secret=payload.secret)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return {"finished": True, "moves_verified": updated["move_count"]}

    @router.post("/game-test/sessions/{session_id}/abandon")
    def abandon(request: Request, session_id: str, payload: SessionRefIn, platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(payload.secret, request)
        row = owned_session(store, payload.secret, payload.submission_id, session_id)
        if row["status"] == "open":
            abandon_session(store, row)
        return {"abandoned": True}

    @router.get("/game-test/open-session")
    def get_open_session(request: Request, secret: str, submission_id: str | None = None,
                 platform=Depends(platform_dependency)):
        store = store_of(platform)
        check_secret(secret, request)
        row = (owned_submission(store, secret, submission_id) if submission_id is not None
               else latest_submission(store, secret_hash(secret)))
        if row is None:
            raise HTTPException(
                404, "no inputs stored for this secret — store them first"
            )
        session = open_session(store, row["id"])
        return {
            "submission_id": row["id"],
            "session": session_payload(store, session) if session else None,
        }

    @router.get("/game-test/status")
    def status(request: Request, secret: str | None = None, submission_id: str | None = None,
               x_game_secret: str | None = Header(None), platform=Depends(platform_dependency)):
        store = store_of(platform)
        secret = x_game_secret or secret or ""
        check_secret(secret, request)
        row = (owned_submission(store, secret, submission_id) if submission_id is not None
               else latest_submission(store, secret_hash(secret)))
        if row is None:
            return {"submission": None, "steps": {"step1": {"done": False}},
                    "gaps": ["no test run was recorded for this secret"],
                    "complete": False}
        body = stored_body(store, row, secret)
        steps, gaps = evaluate(store, secret, body, submission_id=row["id"])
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
        request = json.loads(sys.stdin.read())
        from game_platform.agent_import import GameImport

        report = run_server_checks(GameImport.model_validate(request["body"]))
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
