"""Dated agent editions, a shared play ledger and a durable refill queue.

A source number identifies one immutable position. 0..2 belong to the
Python generator. Editorial positions start at 3 and never reuse numbers.
"""
import base64
import datetime as dt
import hashlib
import json
import zlib
from typing import Any, Callable

from game_platform import daily_seed, game_walkthrough
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError
from game_platform.models import Game
from game_platform.service import GamePlatform, InvalidRequestError, ConflictError, NotFoundError

SIZE = 30
FIRST = 3
Row = dict[str, Any]


def _transaction(platform: GamePlatform, fn: Callable) -> Any:
    if getattr(platform._store, "scalable", False):
        from game_platform.query_store import retry_transaction
        return retry_transaction(platform._store, fn)
    with platform._lock:
        return fn()


def _book(platform: GamePlatform, game_id: str) -> Row:
    return platform._store.get_analytics("puzzle_books", game_id) or {
        "batch": 0, "cards": [], "used": [], "requested": False,
    }


def promotion(platform: GamePlatform, game_id: str, day: str) -> Row | None:
    book = platform._plain_read(lambda: _book(platform, game_id))
    cards = book["cards"]
    if not cards:
        return None
    # Advance daily even if yesterday's puzzle was never tried. An unplayed
    # entry will recur on the next lap. Archive visits don't consume it.
    elapsed = (dt.date.fromisoformat(day) - dt.date.fromisoformat(book["released"])).days
    for offset in range(SIZE):
        index = (elapsed + offset) % SIZE
        if index not in book["used"]:
            return {**cards[index], "reset_at": daily_seed.reset_at(day)}
    return None


def archive(platform: GamePlatform, game_id: str, batch: int | None) -> Row:
    platform.get_game(game_id, include_code=False)

    def read():
        book = _book(platform, game_id)
        number = book["batch"] if batch is None else batch
        if not number:
            today = daily_seed.day_of(platform.now())
            return {"batch": 0, "items": [], "previous": None, "dates": [
                (today - dt.timedelta(days=i + 1)).isoformat() for i in range(SIZE)]}
        if number == book["batch"]:
            cards = book["cards"]
        else:
            record = platform._store.get_analytics("puzzle_positions", f"{game_id}/archive/{number}")
            if not record:
                raise NotFoundError("Puzzle collection unavailable")
            cards = record["cards"]
        return {"batch": number, "items": cards, "previous": number - 1 if number > 1 else None}
    return platform._plain_read(read)


def position(platform: GamePlatform, game: Game, day: str, source: int) -> Row | None:
    record = platform._plain_read(lambda: platform._store.get_analytics(
        "puzzle_positions", f"{game.id}/{source}"))
    if not record or game.deleted or record["day"] != day or record["version"] != game.version:
        return None
    return json.loads(zlib.decompress(base64.b64decode(record["content"])))


def hint(puzzle: Row, moves: list) -> Row | None:
    """Only reveal the next decision on the verified line, skipping replies."""
    seen = 0
    for step, move in enumerate(puzzle.get("_line", [])):
        index = puzzle["index"] + step
        if str(index) in puzzle["replies"]:
            continue
        if seen == len(moves):
            return {"move": move, "index": index}
        if moves[seen] != move:
            return None
        seen += 1
    return None


def played(platform: GamePlatform, game: Game, puzzle: Row, source: int, move: Any) -> None:
    """Record one actual first move globally. Link crawlers never call this."""
    def pending(book):
        if source < FIRST:
            return not book["batch"] and not book["requested"]
        return (source - FIRST) // SIZE + 1 == book["batch"] and (source - FIRST) % SIZE not in book["used"]
    if not pending(platform._plain_read(lambda: _book(platform, game.id))):
        return
    if not puzzle.get("_line") or move != puzzle["_line"][0]:
        try:
            game_logic = GameLogic(game.server_code or "", game_schemas=game.game_schemas or {},
                                   game_id=game.id, game_version=game.version)
            seed = puzzle["seed"]
            if puzzle["vary"]:
                seed = (seed + puzzle["index"] + 1) % 2**32
            game_logic.call("applyMove", puzzle["state"], puzzle["turn"][0], move,
                            ctx={"players": puzzle["players"], "pot": 0, "move_count": puzzle["index"]},
                            seed=seed)
        except (GameLogicError, InvalidMoveError, TypeError, ValueError) as error:
            raise InvalidRequestError("Invalid puzzle move") from error

    def record():
        book = _book(platform, game.id)
        if not pending(book):
            return
        if source >= FIRST:
            book["used"].append((source - FIRST) % SIZE)
        if source < FIRST or len(book["used"]) == SIZE:
            book.update(requested=True, requested_at=platform.now().isoformat())
        platform._store.put_analytics("puzzle_books", game.id, book)
    _transaction(platform, record)


def requests(platform: GamePlatform, cursor: str | None) -> Row:
    def read():
        page = platform._store.page_analytics("puzzle_books", filters=(("requested", "==", True),),
                                              limit=50, cursor=cursor)
        return {"items": [{"id": row["id"], "batch": row["batch"] + 1, "at": row["requested_at"],
                           "exclude": row.get("fingerprints", [])}
                          for row in page.items], "next_cursor": page.next_cursor}
    return platform._plain_read(read)


def fingerprint(view: Any) -> str:
    if isinstance(view, dict):
        view = {key: value for key, value in view.items()
                if not any(word in key.lower() for word in ("history", "last", "log", "seed", "prompt",
                                                              "message", "random", "timestamp", "move_count"))}
    return hashlib.sha256(json.dumps(view, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def publish(platform: GamePlatform, game: Game, batch: int, entries: list[Row]) -> Row:
    """Accept a complete reviewed edition from the trusted offline editor only.

    The editor replays every line in isolated workers before publication. Its
    only model-authored fields are the ordering, selection and plain titles.
    """
    if len(entries) != SIZE or not 1 <= batch <= 1_000_000 or game.deleted:
        raise InvalidRequestError("Expected a complete puzzle edition")
    today = daily_seed.day_of(platform.now())
    cards, records = [], []
    fingerprints: set[str] = set()
    titles: set[str] = set()
    total = 0
    for i, entry in enumerate(entries):
        source = FIRST + SIZE * (batch - 1) + i
        day = (today - dt.timedelta(days=i + 1)).isoformat()
        path = f"/puzzle/{game.id}/{game.version}/{day}/{source}"
        try:
            p, line, title = entry["puzzle"], entry["solution"], entry["title"].strip()
            replies = p["replies"]
            players = game_walkthrough._players(len(p["players"]))
            if (p["game_id"] != game.id or p["version"] != game.version or not title.isprintable()
                    or len(title) > 80 or title.casefold() in titles
                    or players != p["players"] or len(players) not in game.rules.allowed_player_counts
                    or p["turn"][0] != players[p["seat"]]["id"] or not isinstance(line, list)
                    or not 2 <= p["limit"] <= 4 or len(line) > 32 or len(line) - len(replies) != p["limit"]
                    or str(p["index"]) in replies or any(
                        not 0 <= int(k) - p["index"] < len(line) or line[int(k)-p["index"]] != r["move"]
                        for k, r in replies.items())):
                raise ValueError
            key = fingerprint(p["view"])
            if key in fingerprints:
                raise ValueError
            fingerprints.add(key)
            titles.add(title.casefold())
            card = dict(game_id=game.id, game_name=game.name, title=title, date=day, limit=p["limit"],
                        path=path, reset_at=daily_seed.reset_at(today.isoformat()))
            content = {k: p[k] for k in ("version", "seat", "players", "state", "view", "turn", "index",
                                         "seed", "vary", "project", "replies", "bot")}
            raw = json.dumps(dict(content, **card, _line=line), allow_nan=False).encode()
            if len(raw) > 512_000:
                raise ValueError
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            raise InvalidRequestError(f"Invalid puzzle at index {i}") from error
        encoded = base64.b64encode(zlib.compress(raw)).decode()
        total += len(encoded)
        records.append((f"{game.id}/{source}", dict(day=day, version=game.version, content=encoded)))
        cards.append(card)
    if total > 6_000_000:
        raise InvalidRequestError("Puzzle edition too large")
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()

    def commit():
        book = _book(platform, game.id)
        if book["batch"] == batch and book.get("digest") == digest:
            return {"batch": batch, "count": SIZE}
        if book["batch"] + 1 != batch or (book["batch"] and not book["requested"]):
            raise ConflictError("Puzzle edition is stale or still in use")
        if fingerprints.intersection(book.get("fingerprints", [])):
            raise ConflictError("Previous edition contains one of these boards")
        store = platform._store
        for identity, row in records:
            store.put_analytics("puzzle_positions", identity, row)
        store.put_analytics("puzzle_positions", f"{game.id}/archive/{batch}", {"cards": cards})
        store.put_analytics("puzzle_books", game.id, dict(batch=batch, released=today.isoformat(),
                            cards=cards, used=[], requested=False, digest=digest, fingerprints=sorted(fingerprints)))
        return {"batch": batch, "count": SIZE}

    return _transaction(platform, commit)
