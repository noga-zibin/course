"""Offline diagnostics for historical catalog packages."""
from __future__ import annotations

import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_contract import ContractLogic
from game_platform.game_traces import RESOLUTIONS, step4_required_pairs
from game_platform.game_ui_actions import offered_events, scene_event, ui_message
from game_platform.public_game_state import verify_public_view


def _direct_ui_move(ui, message, frame, *, end_turn_only=False):
    """Try a direct choice shown by the renderer when exploring another playthrough."""
    for event in offered_events(frame["scene"]):
        if end_turn_only and not event["id"].startswith(("end", "pass")):
            continue
        response = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                             frame.get("local_state"))
        move = response.get("make_move")
        if move is not None and (not end_turn_only or isinstance(move, dict) and move.get("type") == "end"):
            return response
    return None


def play_trace(body, *, seed, mode, human_seat=None, num_players=None, find_event=scene_event,
               stop_after_human_move=False, move_function="computerMove", alternate_ui_moves=False):
    """Record a game through offered UI events and authoritative rules.

    A computer-play seat check can stop as soon as that seat makes a move.
    Pass-and-play and multiplayer evidence always plays to completion.
    """
    count = num_players if num_players is not None else min(body.allowed_player_counts)
    players = [{"id": f"authoring-seat-{i}", "kind": "human" if mode != "against_computers" or i == human_seat else "computer",
                "display_name": f"Seat {i + 1}", "picture_url": "", "max_loss": 0}
               for i in range(count)]
    ctx = {"players": players, "pot": 0, "move_count": 0}
    logic = ContractLogic(body.server_code, body.unit_tests, game_schemas=body.game_schemas())
    ui = DeclarativeLogic(body.declarative_ui)
    result = logic.call("newMatch", ctx=ctx, seed=seed)
    states, moves, observations = [result["state"]], [], []
    public_rules_state = body.all_state_public
    if public_rules_state:
        verify_public_view(body.server_code)
    local = [None] * count
    for index in range(1000):
        if result["turn"] is None or (
                stop_after_human_move and human_seat is not None and moves
                and moves[-1]["player_index"] == human_seat):
            return {"players": players, "pot": 0, "match_seed": seed,
                    "states": states, "moves": moves}, observations
        ctx["move_count"] = index
        seat = next(i for i, p in enumerate(players) if p["id"] == result["turn"][0])
        message = ui_message(logic, result, ctx, seat, seed + index, body.declarative_ui["strings"],
                             public_rules_state=public_rules_state)
        frame = ui.reduce(message, local[seat])
        move = logic.call(move_function, result["state"], players[seat]["id"], ctx=ctx, seed=seed + index)
        emitted = None
        if alternate_ui_moves and human_seat is not None and seat != human_seat:
            emitted = _direct_ui_move(ui, message, frame, end_turn_only=True)
        if emitted is None:
            try:
                emitted = find_event(ui, message, frame, move)
            except ValueError:
                if alternate_ui_moves:
                    emitted = _direct_ui_move(ui, message, frame)
                if emitted is None:
                    raise
        move = emitted["make_move"]
        local[seat] = emitted.get("local_state")
        observations.append({"state": result["state"], "view": message["view"], "move": move,
                             "move_number": index, "player_index": seat})
        result = logic.call("applyMove", result["state"], players[seat]["id"], emitted["make_move"], ctx=ctx, seed=(seed + index) % 2**32)
        moves.append({"player_index": seat, "move": move})
        states.append(result["state"])
    raise ValueError("match did not end within 1000 moves")


def publication_configurations(body):
    """Cover each declared roster and every human seat required for computer play."""
    counts = sorted(body.allowed_player_counts)
    configurations = (
        [("pass_and_play", count, None) for count in counts]
        + [("against_computers", count, seat)
           for count, seat in step4_required_pairs(body)]
        + [("multiplayer", count, None) for count in counts]
    )
    while len(configurations) < len(RESOLUTIONS):
        configurations.append(("multiplayer", counts[0], None))
    return configurations


def save_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class ExistingPublication(RuntimeError):
    def __init__(self, game_id):
        self.existing_game_id = game_id
        super().__init__("The submission secret already identifies a published game")


def request(base, path, data=None, *, method=None):
    raw = None if data is None else json.dumps(data, ensure_ascii=False).encode()
    for attempt in range(5):
        req = urllib.request.Request(base + path, data=raw, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=210) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            if exc.code == 409 and path == "/games/declarative":
                try:
                    response = json.loads(detail)
                    message = response.get("detail") if isinstance(response, dict) else None
                except ValueError:
                    message = None
                existing = re.fullmatch(
                    r"(?:This secret already belongs to a game|game already exists); "
                    r"use PATCH /games/([A-Za-z0-9_-]{1,100})", message,
                ) if isinstance(message, str) else None
                if existing:
                    raise ExistingPublication(existing.group(1)) from None
            # A concurrent catalog/translation write may reject the transaction
            # before commit. PATCH retries retain the same target and payload;
            # creation retries retain the same unique submission secret.
            publication = path == "/games/declarative" or method == "PATCH"
            read_only = (method or ("POST" if data is not None else "GET")) == "GET"
            retryable = (exc.code == 429 or (exc.code == 409 and publication)
                         or (read_only and exc.code in (502, 503, 504)))
            if retryable and attempt < 4:
                retry_after = exc.headers.get("Retry-After", "")
                wait = int(retry_after) if retry_after.isdigit() else 5
                time.sleep(min(60, max(wait, 5 * 2**attempt)))
                continue
            private_keys = {"secret", "game_addition_request_id_and_secret"}
            parts = urllib.parse.urlsplit(path)
            query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
            private_values = [value for key, value in query if key in private_keys]
            private_values += [data[key] for key in private_keys if data and data.get(key)]
            safe_path = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode([
                (key, "[private secret]" if key in private_keys else value) for key, value in query
            ])))
            for value in private_values:
                detail = detail.replace(value, "[private secret]")
            raise RuntimeError(f"{safe_path}: HTTP {exc.code}: {detail[:5000]}") from None
