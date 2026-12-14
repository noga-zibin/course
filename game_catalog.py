"""Public catalog shared by the Portal's curated and recently played rows."""

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import cached_property, lru_cache
from pathlib import Path

from game_platform import engagement
from game_platform.models import Game

NEW_GAMES_CATEGORY = "new"
NEW_GAMES_WINDOW = timedelta(days=7)
NEW_GAMES_LIMIT = 5
# Ranked from recent play (see category_ids), so it has no manifest entries.
POPULAR_CATEGORY = "popular"
COMPUTED_CATEGORIES = (NEW_GAMES_CATEGORY, POPULAR_CATEGORY)


@dataclass(frozen=True)
class GameCategory:
    id: str
    title: str
    game_ids: tuple[str, ...]


@lru_cache(maxsize=1)
def game_categories() -> tuple[GameCategory, ...]:
    manifest = Path(__file__).with_name("game_carousels.json")
    return tuple(
        GameCategory(row["id"], row["title"], tuple(row["games"]))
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
    def _ids_by_creation(self) -> tuple[str, ...]:
        return tuple(sorted(
            self.games,
            key=lambda game_id: (self.games[game_id].created_at, game_id),
            reverse=True,
        ))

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
                     if game_id not in new_ids or self.games[game_id].category == category)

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
        categories = game_categories()
        assigned = {row.id: [] for row in categories if row.id not in COMPUTED_CATEGORIES}
        remaining = set(playable)
        for game in sorted(playable.values(), key=lambda game: (game.created_at, game.id), reverse=True):
            if game.category in assigned:
                assigned[game.category].append(game.id)
                remaining.remove(game.id)
        rows = {}
        for row in categories:
            ids = tuple(game_id for game_id in row.game_ids if game_id in remaining)
            rows[row.id] = (*assigned.get(row.id, ()), *ids)
            remaining.difference_update(ids)
        unassigned = sorted(
            (playable[game_id] for game_id in remaining),
            key=lambda game: (game.name.casefold(), game.id),
        )
        rows["miscellaneous"] += tuple(game.id for game in unassigned)
        return cls(playable, rows)
