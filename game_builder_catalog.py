"""Read-only, worker-local game metadata for review and authoring."""

import json
import re
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

from game_platform.game_catalog import COMPUTED_CATEGORIES, game_categories

PAGE_SIZE = 12
MAX_QUERIES = 16
MAX_QUERY_LENGTH = 160


def normalized(text):
    return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def categories():
    return [{"id": row.id, "title": row.title, "assignable": row.id not in COMPUTED_CATEGORIES}
            for row in game_categories()]


class CatalogFile:
    """One worker processes builds serially. Only the worker may replace its private file."""

    def __init__(self):
        self.directory = TemporaryDirectory(prefix="buildplay-catalog-")
        self.path = Path(self.directory.name) / "catalog.jsonl"
        self.games = None
        self.entries = []
        self.ordered = []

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
        if entries != self.entries or not self.path.is_file():
            pending = self.path.with_suffix(".tmp")
            pending.unlink(missing_ok=True)
            with pending.open("x", encoding="utf-8") as file:
                file.write(json.dumps({"categories": categories()}, ensure_ascii=False) + "\n")
                for entry in entries:
                    file.write(json.dumps(entry, ensure_ascii=False) + "\n")
            pending.chmod(0o400)
            pending.replace(self.path)
        self.games = games
        self.ordered = ordered
        self.entries = entries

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
        with self.path.open(encoding="utf-8") as file:
            next(file)  # Category manifest, also supplied directly in the prompt.
            for line in file:
                entry = json.loads(line)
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
