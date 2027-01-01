"""Public catalog shared by the Portal's curated and recently played rows."""

import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import cached_property, lru_cache
from pathlib import Path
from unicodedata import normalize
from urllib.parse import quote

from pydantic import JsonValue

from game_platform import engagement
from game_platform.models import Game

NEW_GAMES_CATEGORY = "new"
NEW_GAMES_WINDOW = timedelta(days=7)
NEW_GAMES_LIMIT = 5
# Ranked from recent play (see category_ids), so it has no manifest entries.
POPULAR_CATEGORY = "popular"
COMPUTED_CATEGORIES = (NEW_GAMES_CATEGORY, POPULAR_CATEGORY)


def public_tournament_path(game: Game) -> str | None:
    """Permanent tournament link for a published catalog entry, independent of the current edition."""
    if (game.game_code and game.rules.supports_match_kind("multiplayer")
            and any(count >= 2 for count in game.rules.allowed_player_counts)):
        return "/tournament/" + quote(game.game_code, safe="")
    return None


def public_community_paths(game: Game) -> dict[int, str]:
    """Use the short link for the default table and one URL per other player count."""
    if not game.game_code:
        return {}
    base = "/community/" + quote(game.game_code, safe="")
    counts = game.rules.community_player_counts
    return {count: base if count == counts[0] else f"{base}/{count}" for count in counts}


@lru_cache(maxsize=1024)
def _hidden_titles(name: str, aliases: tuple[str, ...]):
    titles = set()
    for alias in aliases:
        title = re.sub(r"(?i)\s*\(declarative\)$", "", alias).strip()
        series = title.partition(": ")[0]
        titles.update(text for text in (alias, title, series if len(series) >= 4 else "")
                      if text and text.casefold() not in name.casefold())
    if not titles:
        return None, titles
    alternatives = "|".join(map(re.escape, sorted(titles, key=lambda text: (-len(text), text))))
    return re.compile(r"(?<!\w)(?:" + alternatives + r")(?!\w)", re.IGNORECASE), titles


def public_game_text(game: Game, text: str) -> str:
    aliases = getattr(game, "hidden_alternative_names", ())
    if not aliases:
        return text
    pattern, titles = _hidden_titles(game.name, aliases)

    def replace_title(match: re.Match[str]) -> str:
        title = match.group()
        if len(title) <= 4 and title.islower() and title not in titles and title != text:
            return title
        return game.name

    return pattern.sub(replace_title, text) if pattern else text


def public_game_aliases(game: Game) -> list[str]:
    hidden = {normalize("NFC", alias).casefold() for alias in game.hidden_alternative_names}
    return [alias for alias in game.alternative_names
            if normalize("NFC", alias).casefold() not in hidden and public_game_text(game, alias) == alias]


def public_game_strings(game: Game, table: dict[str, JsonValue], *, source_keys: bool = False) -> dict[str, JsonValue]:
    # Lesson translations use the displayed source copy as lookup keys.
    # Declarative string IDs must stay stable for the reducer.
    return {
        public_game_text(game, key) if source_keys else key:
            public_game_text(game, text) if isinstance(text, str) else text
        for key, text in table.items()
    }


def public_game_translation(game: Game, row: dict[str, JsonValue]) -> dict[str, JsonValue]:
    result = dict(row)
    for key in ("display_name", "short_description", "game_logic_rules", "game_ui_rules"):
        text = row.get(key)
        if isinstance(text, str):
            result[key] = public_game_text(game, text)
    for key in ("client_strings", "tutorial_strings"):
        table = row.get(key)
        if isinstance(table, dict):
            result[key] = public_game_strings(game, table, source_keys=key == "tutorial_strings")
    return result


def public_game_lesson(game: Game, lesson: dict[str, JsonValue]) -> dict[str, JsonValue]:
    result = dict(lesson)
    steps = lesson.get("steps")
    if isinstance(steps, list):
        # Leave views, answers and event payloads in the reducer's vocabulary.
        result["steps"] = [
            {key: public_game_text(game, value)
             if key in ("text", "hint", "success") and isinstance(value, str) else value
             for key, value in step.items()} if isinstance(step, dict) else step
            for step in steps
        ]
    ui = lesson.get("declarative_ui")
    if isinstance(ui, dict) and isinstance(strings := ui.get("strings"), dict):
        result["declarative_ui"] = {**ui, "strings": public_game_strings(game, strings)}
    translations = lesson.get("translations")
    if isinstance(translations, dict):
        result["translations"] = {
            locale: public_game_strings(game, table, source_keys=True) if isinstance(table, dict) else table
            for locale, table in translations.items()
        }
    return result


def _search_title(value: str) -> str:
    return " ".join(re.findall(r"\w+", normalize("NFC", value.casefold())))


@dataclass(frozen=True)
class GameCategory:
    id: str
    title: str


@lru_cache(maxsize=1)
def game_categories() -> tuple[GameCategory, ...]:
    manifest = Path(__file__).with_name("game_carousels.json")
    return tuple(
        GameCategory(row["id"], row["title"])
        for row in json.loads(manifest.read_text(encoding="utf-8"))
    )


@dataclass(frozen=True)
class GameCatalog:
    games: dict[str, Game]
    rows: dict[str, tuple[str, ...]]
    # Each game's recent players by day, as of this snapshot (see engagement.py).
    weekly_players: dict[str, dict] = field(default_factory=dict, compare=False, repr=False)
    response_revision: object = field(default_factory=object, init=False, compare=False, repr=False)

    def without_game(self, game_id: str) -> "GameCatalog":
        """Remove a hidden/deleted game from every row without a storage read."""
        if game_id not in self.games:
            return self
        return GameCatalog(
            {key: game for key, game in self.games.items() if key != game_id},
            {key: tuple(item for item in ids if item != game_id)
             for key, ids in self.rows.items()},
            self.weekly_players,
        )

    @cached_property
    def games_by_code(self) -> dict[str, Game]:
        return {game.game_code: game for game in self.games.values() if game.game_code}

    @cached_property
    def _ids_by_creation(self) -> tuple[str, ...]:
        return tuple(sorted(
            self.games,
            key=lambda game_id: (self.games[game_id].created_at, game_id),
            reverse=True,
        ))

    @cached_property
    def _search_titles(self) -> tuple[tuple[Game, tuple[str, ...], tuple[str, ...]], ...]:
        return tuple(
            (game, tuple(map(_search_title, (game.name, *game.alternative_names))),
             tuple(map(_search_title, game.hidden_alternative_names)))
            for game in self.games.values()
        )

    def suggest(self, query: str, limit: int = 6) -> list[Game]:
        phrase = _search_title(query)
        words = phrase.split()
        if not words:
            return []

        def rank(title: str, *, hidden: bool) -> int:
            if title == phrase:
                return 0
            if title.startswith(phrase):
                return 1
            if all(any(part.startswith(word) for part in title.split()) for word in words):
                return 2
            if hidden and phrase in title:
                return 3
            return 4

        matches = []
        for game, public, hidden in self._search_titles:
            score = min(min(rank(title, hidden=False) for title in public),
                        min((rank(title, hidden=True) for title in hidden), default=4))
            if score < 4:
                matches.append((score, game.name.casefold(), game.id, game))
        return [game for _, _, _, game in sorted(matches)[:limit]]

    def popular_ids(self, *, now: datetime) -> tuple[str, ...]:
        ranked = engagement.popular_ranking(self.weekly_players, now.astimezone(timezone.utc).date())
        return tuple(game_id for game_id in ranked if game_id in self.games)

    def category_ids(self, category: str, *, now: datetime) -> tuple[str, ...]:
        if category == POPULAR_CATEGORY:
            return self.popular_ids(now=now)[:engagement.POPULAR_LIMIT]
        cutoff = now - NEW_GAMES_WINDOW
        newest = []
        for game_id in self._ids_by_creation:
            created_at = self.games[game_id].created_at
            if created_at <= cutoff:
                break
            if created_at <= now:
                newest.append(game_id)
                if len(newest) == NEW_GAMES_LIMIT:
                    break
        if category == NEW_GAMES_CATEGORY:
            return tuple(newest)
        new_ids = set(newest)
        return tuple(game_id for game_id in self.rows[category]
                     if game_id not in new_ids or self._show_in_home_category(game_id))

    def _show_in_home_category(self, game_id: str) -> bool:
        game = self.games[game_id]
        if game.home_category_while_new is None:
            return game.category is not None
        return game.home_category_while_new

    @classmethod
    def build(cls, games):
        playable = {
            game.id: replace(
                game, code="", server_code=None,
                import_package={
                    "declarative_ui": {},
                    "cover_digest": game.cover_digest,
                },
            )
            for game in games
            if game.is_declarative and game.published and not game.deleted
        }
        rows = {row.id: [] for row in game_categories()}
        for game in sorted(playable.values(), key=lambda game: game.id):
            category = game.category or "miscellaneous"
            rows.get(category, rows["miscellaneous"]).append(game)
        return cls(playable, {
            category: tuple(game.id for game in sorted(
                games, key=lambda game: (-(game.popularity_score or 0), game.name.casefold())))
            for category, games in rows.items()
        })
