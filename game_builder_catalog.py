"""Shared, read-only game metadata for review and authoring."""

import fcntl
import json
import mmap
import re
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

from game_platform.game_catalog import COMPUTED_CATEGORIES, game_categories

PAGE_SIZE = 12
MAX_QUERIES = 16
MAX_QUERY_LENGTH = 160
CARD_CATEGORIES = frozenset({"cards", "trick-taking", "trick-taking-duels", "card-shedding", "rummy-matching"})


def normalized(text):
    return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def categories():
    return [{"id": row.id, "title": row.title, "assignable": row.id not in COMPUTED_CATEGORIES}
            for row in game_categories()]


class CatalogFile:
    """Each serial worker holds a read-only mapping of the shared file it reviewed."""

    def __init__(self, directory=None, *, current_games=None):
        if directory is None:
            self._temporary = TemporaryDirectory(prefix="buildplay-catalog-")
            directory = Path(self._temporary.name)
        self.path = directory / "catalog.jsonl"
        self.current_games = current_games
        self.games = None
        self.entries = []
        self.ordered = []
        self._reader = None

    def _open_snapshot(self, entries):
        payload = "".join(json.dumps(row, ensure_ascii=False) + "\n"
                          for row in ({"categories": categories()}, *entries)).encode("utf-8")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            # A different worker or the previous deployment may already have
            # written this exact export. Compare once per changed snapshot.
            if not self.path.is_file() or self.path.read_bytes() != payload:
                pending = self.path.with_suffix(".tmp")
                pending.unlink(missing_ok=True)
                with pending.open("xb") as file:
                    file.write(payload)
                pending.chmod(0o400)
                pending.replace(self.path)
            # Pin this inode so a later replacement cannot renumber references
            # underneath an active review, even between two tool calls.
            with self.path.open("rb") as file:
                return mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)

    def update(self, games):
        # The store replaces the mapping on game edits. Unrelated writes and
        # periodic Portal refreshes leave it alone.
        if games is self.games and self.path.is_file():
            return
        ordered = sorted(games.values(), key=lambda game: game.id)
        entries = [
            {"ref": ref, "name": game.name, "aliases": game.alternative_names,
             "hidden_aliases": game.hidden_alternative_names, "description": game.description[:350],
             "category": game.category or "miscellaneous", "popularity_score": game.popularity_score}
            for ref, game in enumerate(ordered, 1)
        ]
        if entries != self.entries or self._reader is None or not self.path.is_file():
            snapshot = self._open_snapshot(entries)
            if self._reader is not None:
                self._reader.close()
            self._reader = snapshot
        self.games = games
        self.ordered = ordered
        self.entries = entries

    def reference(self, args):
        from game_platform.agent_reference import lookup
        return lookup(self, self.current_games() if self.current_games else self.games, args)

    def mentions(self, message):
        # Include direct mentions up front so obvious matches need no tool round trip.
        text = f" {normalized(message)} "
        matches = []
        for entry in self.entries:
            names = (entry["name"], *entry["aliases"], *entry["hidden_aliases"])
            if any(f" {normalized(name)} " in text for name in names):
                matches.append(entry)
        return self.page(matches, 0)

    @staticmethod
    def page(matches, offset):
        # Hidden names are searchable but should never be suggested as display names.
        items = [{key: value for key, value in entry.items() if key != "hidden_aliases"}
                 for entry in matches[offset:offset + PAGE_SIZE]]
        end = offset + len(items)
        return {"items": items, "total": len(matches), "next_offset": end if end < len(matches) else None}

    def search(self, args):
        if not isinstance(args, dict):
            return {"error": "Use search_catalog."}
        queries, offset, category = args.get("queries"), args.get("offset", 0), args.get("category")
        if (not isinstance(queries, list) or len(queries) > MAX_QUERIES
                or any(not isinstance(q, str) or len(q) > MAX_QUERY_LENGTH or not normalized(q) for q in queries)
                or type(offset) is not int or offset < 0):
            return {"error": "Supply short search phrases and a nonnegative offset, or [] to browse."}
        if category is not None and category not in [row["id"] for row in categories() if row["assignable"]]:
            return {"error": "Choose an assignable category ID."}

        terms = {normalized(query) for query in queries}
        exact, partial, descriptions = [], [], []
        current = self.current_games() if self.current_games else self.games
        # Parallel specialists must never move one another's mmap cursor.
        offset_bytes = self._reader.find(b"\n") + 1
        while offset_bytes < len(self._reader):
            end = self._reader.find(b"\n", offset_bytes)
            if end < 0:
                break
            entry = json.loads(self._reader[offset_bytes:end])
            offset_bytes = end + 1
            if self.ordered[entry["ref"] - 1].id not in current:
                continue
            if category and entry["category"] != category:
                continue
            names = [normalized(value) for value in (entry["name"], *entry["aliases"], *entry["hidden_aliases"])]
            if not terms or any(value in terms for value in names):
                exact.append(entry)
            elif any(term in value for term in terms for value in names):
                partial.append(entry)
            else:
                description = normalized(entry["description"])
                if any(term in description for term in terms):
                    descriptions.append(entry)
        if category and not terms:
            exact.sort(key=lambda row: (row["popularity_score"] is None, -(row["popularity_score"] or 0)))
        return self.page(exact + partial + descriptions, offset)
