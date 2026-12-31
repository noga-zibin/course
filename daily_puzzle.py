"""Unranked, reproducible endgames. Only synthetic positions enter this cache."""
import datetime as dt
import hashlib
import json
import logging
import random
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, TypeVar

from game_platform import daily_seed, game_builder_worker, game_walkthrough, puzzle_proof
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError
from game_platform.models import Game

# Preserve the old pinned 0..2 simulations. Give additional attempts their
# own URLs, outside the range reserved for published editions.
RETRY = 30_000_003
ATTEMPTS = 36


def is_generated(source: int) -> bool:
    return 0 <= source < 3 or RETRY <= source < RETRY + ATTEMPTS


Puzzle = dict[str, Any]
_cache: OrderedDict[tuple, Puzzle | None] = OrderedDict()
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(2)
_SLOT_WAIT_SECONDS = 2
_pending: dict[tuple, Future] = {}
_waiters = threading.BoundedSemaphore(6)
_T = TypeVar("_T")


class Busy(Exception):
    pass


def shared_result(key: tuple, compute: Callable[[], _T], *, timeout: float) -> _T:
    """Share identical synthetic work, bounding both waiting API threads and their wait."""
    future: Future[_T] = Future()
    with _lock:
        pending = _pending.setdefault(key, future)
    if pending is not future:
        if not _waiters.acquire(blocking=False):
            raise Busy
        try:
            return pending.result(timeout=timeout)
        except TimeoutError as error:
            raise Busy from error
        finally:
            _waiters.release()
    try:
        value = compute()
        future.set_result(value)
        return value
    except BaseException as error:
        future.set_exception(error)
        raise
    finally:
        with _lock:
            del _pending[key]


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
    key = (game.id, game.version, day, hash(game.server_code), source)
    return shared_result(key, lambda: _load(game, day, source, key), timeout=6 + _SLOT_WAIT_SECONDS)


def _load(game: Game, day: str, source: int | None, key: tuple) -> Puzzle | None:
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    if not _slots.acquire(blocking=False):
        # Different cold cards can arrive together. Share the same small
        # waiter budget as duplicate readers, without starting extra workers.
        if not _waiters.acquire(blocking=False):
            raise Busy
        try:
            if not _slots.acquire(timeout=_SLOT_WAIT_SECONDS):
                raise Busy
        finally:
            _waiters.release()
    try:
        # A native engine failure or an over-budget simulation must not
        # interrupt a request worker or another player's match.
        package = dict(id=game.id, version=game.version, name=game.name,
                       allowed_player_counts=game.rules.allowed_player_counts,
                       all_state_public=game.all_state_public, server_code=game.server_code,
                       game_schemas=game.game_schemas, walkthrough=(game.import_package or {}).get("walkthrough"))
        try:
            result = subprocess.run(
                [sys.executable, "-m", "game_platform.daily_puzzle"], env=game_builder_worker.environment(),
                input=json.dumps([package, day, source]).encode(), stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, check=True, timeout=6,
            )
            value = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            logging.getLogger(__name__).warning("Puzzle worker unavailable for %s (%s, exit %s)",
                                               game.id, type(error).__name__, getattr(error, "returncode", None))
            raise Busy from error
        with _lock:
            _cache[key] = value
            if value and source is None:
                _cache[(*key[:-1], int(value["path"].rsplit("/", 1)[1]))] = value
            while len(_cache) > 256:
                _cache.popitem(last=False)
        return value
    finally:
        _slots.release()


@dataclass
class _Package:
    id: str
    version: int
    name: str
    allowed_player_counts: list[int]
    all_state_public: bool
    server_code: str
    game_schemas: dict[str, Any]
    walkthrough: Any


def _worker():
    game_builder_worker.restrict(cpu_seconds=4)
    package, day, source = json.load(sys.stdin)
    game = _Package(**package)
    start = time.process_time()
    attempts = (0, 1, 2, *range(RETRY, RETRY + ATTEMPTS)) if source is None else (source,)
    for attempt in attempts:
        if time.process_time() - start > 1.25:
            break
        try:
            solution = []
            value = _generate(game, day, attempt, solution=solution)
        except (GameLogicError, InvalidMoveError, TypeError, ValueError, KeyError, IndexError):
            continue
        if value:
            value["_line"] = solution
            return value
    return None


def _generate(game: _Package, day: str, source: int, *, solution: list | None = None) -> Puzzle | None:
    digest = hashlib.sha256(f"{game.id}/{game.version}/{day}/{source}".encode()).digest()
    seed = int.from_bytes(digest[:4], 'big')
    count = min(game.allowed_player_counts)
    script = None
    vary = True
    walkthrough = game.walkthrough
    steps = walkthrough.get("steps") if isinstance(walkthrough, dict) else None
    # For long races, let the computer branch off a known late position.
    # A full random walk may not even come close to a finish in 512 moves.
    branch = source == 1 and isinstance(steps, list) and len(steps) >= 64
    if branch or source == 2:
        if not isinstance(walkthrough, dict) or not isinstance(steps, list):
            return None
        seats = walkthrough.get("player_count") or count
        opening_seed = walkthrough.get("seed", 0)
        if (type(opening_seed) is not int
                or type(seats) is not int or seats not in game.allowed_player_counts):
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
    if line and source >= RETRY:
        # Shorter finishes are easier to prove than the start of a long line.
        starts = [i for i, row in enumerate(line) if row["turn"] == line[0]["turn"]]
        if len(starts) >= 2:
            line = line[starts[-2]:]
    if not line or len(line) > 32:
        return None
    actor = line[0]["turn"][0]
    seat = [p["id"] for p in players].index(actor)
    limit = sum(row["turn"][0] == actor for row in line)
    if not 2 <= limit <= 4:
        return None
    first = line[0]
    state, turn = first["state"], first["turn"]
    proof = puzzle_proof.prove(logic, game.game_schemas["move"],
                               dict(state=state, turn=turn, players=players, seat=seat,
                                    seed=seed, vary=vary, index=first["index"], limit=limit),
                               [row["move"] for row in line])
    if not proof:
        return None
    limit, replies = proof["limit"], proof["replies"]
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
    if len(json.dumps(puzzle)) > 256_000:
        return None
    if solution is not None:
        # The private puzzle editor needs the verified line. Public positions
        # include only opponent replies and never expose the solution.
        solution.extend(proof["_line"])
    return puzzle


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


if __name__ == "__main__":
    json.dump(_worker(), sys.stdout)
