"""Unranked, reproducible endgames. Only synthetic positions enter this cache."""
import datetime as dt
import hashlib
import json
import random
import threading
from collections import OrderedDict
from typing import Any

from game_platform import daily_seed, game_walkthrough
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError
from game_platform.models import Game

Puzzle = dict[str, Any]
_cache: OrderedDict[tuple, Puzzle | None] = OrderedDict()
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(2)


class Busy(Exception):
    pass


def weighted_order(counts: dict[str, int], account: str, day: str):
    """Draw without replacement so an unavailable game can be skipped."""
    rng = random.Random(f"{day}/{account}")
    pool = sorted((key, n) for key, n in counts.items() if n > 0)
    while pool:
        pick = rng.randrange(sum(n for _, n in pool))
        for i, (key, n) in enumerate(pool):
            pick -= n
            if pick < 0:
                pool.pop(i)
                yield key
                break


def puzzle_for(game: Game, day: str, source: int | None = None) -> Puzzle | None:
    if game.deleted or not game.published or not game.server_code or not game.game_schemas:
        return None
    for attempt in ((0, 1, 2) if source is None else (source,)):
        key = (game.id, game.version, day, attempt, hash(game.server_code))
        with _lock:
            if key in _cache:
                _cache.move_to_end(key)
                if _cache[key] is not None:
                    return _cache[key]
                continue
        if not _slots.acquire(blocking=False):
            raise Busy
        try:
            try:
                value = _generate(game, day, attempt)
            except (GameLogicError, InvalidMoveError, TypeError, ValueError, KeyError, IndexError):
                value = None
            with _lock:
                _cache[key] = value
                if len(_cache) > 128:
                    _cache.popitem(last=False)
            if value:
                return value
        finally:
            _slots.release()
    return None


def _generate(game: Game, day: str, source: int) -> Puzzle | None:
    digest = hashlib.sha256(f"{game.id}/{game.version}/{day}/{source}".encode()).digest()
    seed = int.from_bytes(digest[:4], 'big')
    count = min(game.rules.allowed_player_counts)
    script = None
    vary = True
    walkthrough = (game.import_package or {}).get("walkthrough")
    # For long races, let the computer branch off a known late position.
    # A full random walk may not even come close to a finish in 512 moves.
    branch = (source == 1 and isinstance(walkthrough, dict)
              and isinstance(walkthrough.get("steps"), list) and len(walkthrough["steps"]) >= 64)
    if branch or source == 2:
        if not isinstance(walkthrough, dict):
            return None
        steps = walkthrough.get("steps")
        seats = walkthrough.get("player_count") or count
        opening_seed = walkthrough.get("seed", 0)
        if (not isinstance(steps, list) or type(opening_seed) is not int
                or type(seats) is not int or seats not in game.rules.allowed_player_counts):
            return None
        script = [step["move"] for step in steps if isinstance(step, dict) and step.get("move") is not None]
        if not script:
            return None
        if branch:
            script = script[:max(0, len(script) - 8 - digest[5] % 16)]
        count = seats
        seed = opening_seed
        vary = bool(walkthrough.get("vary_seed"))

    players = game_walkthrough._players(count)
    ctx = {"players": players, "pot": 0, "move_count": 0}
    logic = GameLogic(game.server_code or "", game_schemas=game.game_schemas or {},
                      game_id=game.id, game_version=game.version)
    # A fixed walkthrough has at most three viable starting turns. Rotate
    # through them on successive days instead of repeatedly drawing the same one.
    offset = dt.date.fromisoformat(day).toordinal() if source == 2 else digest[4]
    line = logic.puzzle_tail(ctx, seed, vary, script, prefer_bot=source == 1, offset=offset)
    if not line or len(line) > 32:
        return None
    actor = line[0]["turn"][0]
    seat = [p["id"] for p in players].index(actor)
    limit = sum(row["turn"][0] == actor for row in line)
    if not 2 <= limit <= 4:
        return None
    first = line[0]
    state, turn = first["state"], first["turn"]
    replies = {}
    # Verify the winning continuation with isolated calls and the game's
    # actual schemas, including any intervening bonus turns and final chase.
    result: dict[str, Any] = {}
    for i, row in enumerate(line):
        index = first["index"] + i
        if turn != row["turn"] or not turn or state != row["state"]:
            return None
        if turn[0] != actor:
            replies[str(index)] = {"actor": turn[0], "move": row["move"]}
        result = logic.call("applyMove", state, turn[0], row["move"],
                            ctx={**ctx, "move_count": index},
                            seed=(seed + index + 1) % 2**32 if vary else seed)
        state, turn = result["state"], result["turn"]
    outcome = result.get("outcome") or {}
    if turn is not None or outcome.get("kind") != "win" or actor not in outcome["winner_ids"]:
        return None

    view = first["state"]
    project = logic.has("viewFor")
    if project:
        view = logic.call("viewFor", view, actor, ctx={**ctx, "move_count": first["index"]}, seed=seed)
    elif not game.all_state_public:
        return None
    puzzle = dict(game_id=game.id, version=game.version, game_name=game.name, date=day,
                  path=f"/puzzle/{game.id}/{game.version}/{day}/{source}",
                  reset_at=daily_seed.reset_at(day), limit=limit, players=players, seat=seat,
                  state=first["state"], turn=first["turn"], index=first["index"], view=view,
                  seed=seed, vary=vary, project=project, replies=replies,
                  bot="computerMove" if logic.has("computerMove") else "randomMove")
    return puzzle if len(json.dumps(puzzle)) <= 256_000 else None


def board_message(puzzle: Puzzle) -> dict[str, Any]:
    players = puzzle["players"]
    turns = [i for i, p in enumerate(players) if p["id"] in puzzle["turn"]]
    return {
        "type": "state_changed", "view": puzzle["view"], "state": puzzle["view"], "status": "ongoing",
        "my_player_index": puzzle["seat"], "acting_for_player_index": puzzle["seat"],
        "turn_of_player_indices": turns, "turn_of_player_index": puzzle["seat"],
        "end_reason": None, "move_count": puzzle["index"], "last_move_player_index": None,
        "token_pot": 0, "replay": None, "local_play_mode": None, "presentation_history": [],
        "players": [{"player_id": p["id"], "player_index": i, "kind": p["kind"],
                     "name": p["display_name"], "active": True} for i, p in enumerate(players)],
    }
