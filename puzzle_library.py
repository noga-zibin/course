"""Dated agent editions, a shared play ledger and a durable refill queue.

A source number identifies one immutable position. 0..2 belong to the
Python generator. Editorial positions start at 3 and never reuse numbers.
"""
import base64
import datetime as dt
import hashlib
import json
import subprocess
import zlib
from typing import Any, Callable

from jsonschema import Draft202012Validator

from game_platform import daily_puzzle, daily_seed, game_walkthrough, puzzle_proof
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


def _verified_cards(record: Row) -> list[Row]:
    return record["cards"] if record.get("proof") == puzzle_proof.REVISION else []


def _slot(card: Row) -> int:
    return (int(card["path"].rsplit("/", 1)[1]) - FIRST) % SIZE


def sitemap_paths(platform: GamePlatform, games: dict[str, Game]) -> set[str]:
    """Follow the public archive without loading boards or running simulations."""
    today = daily_seed.day_of(platform.now()).isoformat()
    paths: set[str] = set()
    store = platform._store
    for book in platform._plain_read(lambda: store.list_analytics("puzzle_books")):
        game_id = book["id"]
        if game_id not in games:
            continue
        cards = _verified_cards(book)
        batch = book["batch"]
        while cards:
            # Each edition pins one version, which may have since been removed.
            version = int(cards[0]["path"].split("/")[3])
            available = True
            if version != games[game_id].version:
                try:
                    platform.get_game_version(game_id, version, include_code=False)
                except NotFoundError:
                    available = False
            if available:
                paths.update(card["path"] for card in cards if card["date"] <= today)
            if batch <= 1:
                break
            batch -= 1
            previous = platform._plain_read(lambda: store.get_analytics(
                "puzzle_positions", f"{game_id}/archive/{batch}"))
            cards = _verified_cards(previous) if previous else []
    return paths


def promotion(platform: GamePlatform, game_id: str, day: str) -> tuple[Row | None, Row | None]:
    """Return an unplayed card or a replay to use only if generation fails."""
    book = platform._plain_read(lambda: _book(platform, game_id))
    cards = _verified_cards(book)
    if not cards:
        return None, None
    # Advance daily even if yesterday's puzzle was never tried. An unplayed
    # entry will recur on the next lap. Archive visits don't consume it.
    elapsed = (dt.date.fromisoformat(day) - dt.date.fromisoformat(book["released"])).days
    for offset in range(len(cards)):
        index = (elapsed + offset) % len(cards)
        if _slot(cards[index]) not in book["used"]:
            return {**cards[index], "reset_at": daily_seed.reset_at(day)}, None
    # The refill is already queued. Keep the archive reachable in games
    # where the automatic win objective cannot yield a position.
    return None, {**cards[elapsed % len(cards)], "reset_at": daily_seed.reset_at(day)}


def archive(platform: GamePlatform, game_id: str, batch: int | None) -> Row:
    if platform.get_game(game_id, include_code=False).deleted:
        raise NotFoundError("Puzzle collection unavailable")

    def read():
        book = _book(platform, game_id)
        number = book["batch"] if batch is None else batch
        if not number or (batch is None and not _verified_cards(book)):
            today = daily_seed.day_of(platform.now())
            return {"batch": 0, "items": [], "previous": None, "dates": [
                (today - dt.timedelta(days=i + 1)).isoformat() for i in range(SIZE)]}
        if number == book["batch"]:
            cards = _verified_cards(book)
        else:
            record = platform._store.get_analytics("puzzle_positions", f"{game_id}/archive/{number}")
            if not record:
                raise NotFoundError("Puzzle collection unavailable")
            cards = _verified_cards(record)
        # An edition can follow a legacy batch with no verified positions.
        # Keep the immutable batch IDs without linking to an empty archive.
        previous = None
        if number > 1:
            older = platform._store.get_analytics("puzzle_positions", f"{game_id}/archive/{number - 1}")
            if older and _verified_cards(older):
                previous = number - 1
        return {"batch": number, "items": cards, "previous": previous}
    return platform._plain_read(read)


def _encode_position(puzzle: Row) -> str:
    return base64.b64encode(zlib.compress(json.dumps(puzzle).encode())).decode()


def _decode_position(record: Row) -> Row:
    return json.loads(zlib.decompress(base64.b64decode(record["content"])))


def position(platform: GamePlatform, game: Game, day: str, source: int) -> Row | None:
    record = platform._plain_read(lambda: platform._store.get_analytics(
        "puzzle_positions", f"{game.id}/{source}"))
    if (not record or record.get("proof") != puzzle_proof.REVISION or game.deleted
            or record["day"] != day or record["version"] != game.version):
        return None
    return _decode_position(record)


def _same_move(expected: Any, actual: Any) -> bool:
    # JSON equality keeps booleans distinct from numbers, even inside objects.
    return Draft202012Validator({"const": expected}).is_valid(actual)


def hint(puzzle: Row, moves: list) -> Row | None:
    """Only reveal the next decision on the verified line, skipping replies."""
    seen = 0
    for step, move in enumerate(puzzle.get("_line", [])):
        index = puzzle["index"] + step
        if str(index) in puzzle["replies"]:
            continue
        if seen == len(moves):
            return {"move": move, "index": index}
        if not _same_move(move, moves[seen]):
            return None
        seen += 1
    return None


def played(platform: GamePlatform, game: Game, puzzle: Row, source: int, move: Any) -> None:
    """Record one actual first move globally. Link crawlers never call this."""
    def pending(book):
        if daily_puzzle.is_generated(source):
            return not _verified_cards(book) and not book["requested"]
        return (source - FIRST) // SIZE + 1 == book["batch"] and (source - FIRST) % SIZE not in book["used"]
    if not pending(platform._plain_read(lambda: _book(platform, game.id))):
        return
    if not puzzle.get("_line") or not _same_move(puzzle["_line"][0], move):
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
        if not daily_puzzle.is_generated(source):
            book["used"].append((source - FIRST) % SIZE)
        if all(_slot(card) in book["used"] for card in _verified_cards(book)):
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


def _verify(game: Game, puzzles: list[Row], played: list | None = None) -> list[Row | None]:
    try:
        return puzzle_proof.verify(game, puzzles, played)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise daily_puzzle.Busy from exc


def solved(game: Game, puzzle: Row, played: list) -> bool:
    """An alternative line must withstand every defense too."""
    if json.dumps(puzzle["_line"], sort_keys=True) == json.dumps(played, sort_keys=True):
        return True
    if not played or not daily_puzzle._slots.acquire(blocking=False):
        raise daily_puzzle.Busy
    try:
        return _verify(game, [puzzle], played)[0] is not None
    finally:
        daily_puzzle._slots.release()


def _write_verified_edition(platform: GamePlatform, game_id: str, book: Row,
                            records: list[tuple[str, Row]]) -> Row:
    """Write positions, archive and current book at one proof revision in the caller's transaction."""
    store = platform._store
    batch, cards = book["batch"], book["cards"]
    revision = puzzle_proof.REVISION
    for identity, row in records:
        store.put_analytics("puzzle_positions", identity, dict(row, proof=revision))
    store.put_analytics("puzzle_positions", f"{game_id}/archive/{batch}", dict(cards=cards, proof=revision))
    store.put_analytics("puzzle_books", game_id, dict(book, proof=revision))
    return {"batch": batch, "count": len(cards)}


def review(platform: GamePlatform, game: Game, batch: int) -> Row:
    """Recheck a legacy edition in place without recycling any shared URL."""
    def read():
        book = _book(platform, game.id)
        if batch != book["batch"] or not batch or book.get("proof") == puzzle_proof.REVISION:
            raise ConflictError("Expected an unreviewed current edition")
        rows = []
        for card in book["cards"]:
            source = card["path"].rsplit("/", 1)[1]
            key = f"{game.id}/{source}"
            row = platform._store.get_analytics("puzzle_positions", key)
            if not row or row["version"] != game.version:
                raise ConflictError("Unexpected position version")
            rows.append((key, row, _decode_position(row)))
        return book, rows

    snapshot, rows = platform._plain_read(read)
    proofs = _verify(game, [p for _, _, p in rows])
    cards, updates = [], []
    for card, (key, row, puzzle), proof in zip(snapshot["cards"], rows, proofs, strict=True):
        if not proof:
            continue
        cards.append(dict(card, limit=proof["limit"]))
        puzzle.update(proof)
        updates.append((key, dict(row, content=_encode_position(puzzle))))

    def commit():
        book = _book(platform, game.id)
        if book != snapshot:
            raise ConflictError("Edition changed during verification")
        book["cards"] = cards
        if cards and all(_slot(card) in book["used"] for card in cards):
            book.update(requested=True, requested_at=platform.now().isoformat())
        elif cards:
            # A generated fallback can request a refill while the legacy
            # edition is hidden. Its restored cards must be played first.
            book["requested"] = False
            book.pop("requested_at", None)
        return _write_verified_edition(platform, game.id, book, updates)

    return _transaction(platform, commit)


def publish(platform: GamePlatform, game: Game, batch: int, entries: list[Row]) -> Row:
    """Prove every submitted position before making the edition visible."""
    if len(entries) != SIZE or not 1 <= batch <= 1_000_000 or game.deleted:
        raise InvalidRequestError("Expected a complete puzzle edition")
    positions = []
    fingerprints: set[str] = set()
    titles: set[str] = set()
    for i, entry in enumerate(entries):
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
            content = {k: p[k] for k in ("seat", "players", "state", "view", "turn", "index",
                                         "seed", "vary", "project", "replies", "bot", "limit")}
            if "goal" in p:
                from game_platform.puzzle_submission import Goal
                content["goal"] = Goal.model_validate(p["goal"]).model_dump()
            raw = json.dumps(dict(content, title=title, _line=line), allow_nan=False).encode()
            if len(raw) > 512_000:
                raise ValueError
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            raise InvalidRequestError(f"Invalid puzzle at index {i}") from error
        positions.append(json.loads(raw))
    proofs = _verify(game, positions)
    for i, (position, proof) in enumerate(zip(positions, proofs, strict=True)):
        if not proof:
            raise InvalidRequestError(f"No forced win at index {i}")
        position.update(proof)
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    return _save_edition(platform, game, batch, positions, digest)


def publish_submission(platform: GamePlatform, game: Game, positions: list[Row]) -> None:
    """Called inside game publication with positions prepared by the import worker."""
    book = _book(platform, game.id)
    digest = hashlib.sha256(json.dumps([game.version, positions], sort_keys=True).encode()).hexdigest()
    if book.get("digest") == digest:
        return
    _save_edition(platform, game, book["batch"] + 1, positions, digest, submitted=True)


def _save_edition(platform: GamePlatform, game: Game, batch: int, positions: list[Row],
                  digest: str, *, submitted: bool = False) -> Row:
    if len(positions) != SIZE or not 1 <= batch <= 1_000_000:
        raise InvalidRequestError("Expected a complete puzzle edition")
    today = daily_seed.day_of(platform.now())
    cards, records = [], []
    fingerprints = {fingerprint(p["view"]) for p in positions}
    total = 0
    for i, puzzle in enumerate(positions):
        source = FIRST + SIZE * (batch - 1) + i
        day = (today - dt.timedelta(days=i + 1)).isoformat()
        card: Row = dict(game_id=game.id, game_name=game.name, title=puzzle["title"], date=day,
                    limit=puzzle["limit"], path=f"/puzzle/{game.id}/{game.version}/{day}/{source}",
                    reset_at=daily_seed.reset_at(today.isoformat()))
        if "goal" in puzzle:
            card["goal"] = {"text": puzzle["goal"]["text"]}
        cards.append(card)
        position = {**card, **puzzle, "version": game.version}
        encoded = _encode_position(position)
        total += len(encoded)
        record = dict(day=position["date"], version=game.version, content=encoded)
        records.append((f"{game.id}/{source}", record))
    if total > 6_000_000:
        raise InvalidRequestError("Puzzle edition too large")

    def commit():
        book = _book(platform, game.id)
        if book["batch"] == batch and book.get("digest") == digest:
            return {"batch": batch, "count": SIZE}
        if book["batch"] + 1 != batch or (not submitted and book["batch"] and not book["requested"]):
            raise ConflictError("Puzzle edition is stale or still in use")
        if not submitted and fingerprints.intersection(book.get("fingerprints", [])):
            raise ConflictError("Previous edition contains one of these boards")
        new_book = dict(batch=batch, released=today.isoformat(), cards=cards, used=[],
                        requested=False, digest=digest, fingerprints=sorted(fingerprints))
        return _write_verified_edition(platform, game.id, new_book, records)

    return _transaction(platform, commit)
