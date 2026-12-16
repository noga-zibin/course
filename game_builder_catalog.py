"""A private, searchable JSON Lines snapshot for one builder review."""

import json
import re
import unicodedata
from pathlib import Path

PAGE_SIZE = 12
MAX_QUERIES = 16
MAX_QUERY_LENGTH = 160


def normalized(text):
    return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


class ReviewCatalog:
    def __init__(self, directory, games, message):
        self.path = Path(directory) / "catalog.jsonl"
        self.games = dict(enumerate(games, 1))
        self.shown = {}
        # Include direct mentions up front so obvious matches need no tool round trip.
        text = f" {normalized(message)} "
        mentions = []
        with self.path.open("x", encoding="utf-8") as file:
            for ref, game in self.games.items():
                entry = {"ref": ref, "name": game.name, "aliases": game.alternative_names,
                         "hidden_aliases": game.hidden_alternative_names, "description": game.description[:350]}
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")
                names = (game.name, *game.alternative_names, *game.hidden_alternative_names)
                if any(f" {normalized(name)} " in text for name in names):
                    mentions.append(entry)
        self.mentions = self.page(mentions, 0)

    def page(self, matches, offset):
        items = []
        for entry in matches[offset:offset + PAGE_SIZE]:
            ref = entry["ref"]
            self.shown[ref] = self.games[ref]
            # Hidden names are searchable but should never be suggested as display names.
            items.append({key: value for key, value in entry.items() if key != "hidden_aliases"})
        end = offset + len(items)
        return {"items": items, "total": len(matches), "next_offset": end if end < len(matches) else None}

    def search(self, name, args):
        if name != "search_catalog" or not isinstance(args, dict):
            return {"error": "Use search_catalog."}
        queries, offset = args.get("queries"), args.get("offset", 0)
        if (not isinstance(queries, list) or len(queries) > MAX_QUERIES
                or any(not isinstance(q, str) or len(q) > MAX_QUERY_LENGTH or not normalized(q) for q in queries)
                or type(offset) is not int or offset < 0):
            return {"error": "Supply short search phrases and a nonnegative offset, or [] to browse."}

        terms = {normalized(query) for query in queries}
        exact, partial, descriptions = [], [], []
        with self.path.open(encoding="utf-8") as file:
            for line in file:
                entry = json.loads(line)
                names = [normalized(value) for value in (entry["name"], *entry["aliases"], *entry["hidden_aliases"])]
                if not terms or any(value in terms for value in names):
                    exact.append(entry)
                elif any(term in value for term in terms for value in names):
                    partial.append(entry)
                else:
                    description = normalized(entry["description"])
                    if any(term in description for term in terms):
                        descriptions.append(entry)
        return self.page(exact + partial + descriptions, offset)
