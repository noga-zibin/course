"""Permanent, URL-safe identifiers for published games."""

import re
from collections.abc import Callable
from unicodedata import normalize

from game_platform.models import Game

GAME_CODE_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
MAX_GAME_CODE_LENGTH = 64


class InvalidGameCode(ValueError):
    pass


class GameCodeTaken(ValueError):
    pass


def choose_game_code(
    game: Game, owner_of: Callable[[str], str | None], *, requested: str | None = None,
) -> str:
    """Allocate a readable code while keeping every previous reservation."""
    if requested is not None:
        code = requested
        if len(code) > MAX_GAME_CODE_LENGTH or not re.fullmatch(GAME_CODE_PATTERN, code):
            raise InvalidGameCode("game_code must contain lowercase letters, numbers and single hyphens")
        if owner_of(code) not in (None, game.id):
            raise GameCodeTaken(f"The game code '{code}' is already taken.")
        return code

    translations = (game.import_package or {}).get("translations")
    english = translations.get("en") if isinstance(translations, dict) else None
    title = english.get("display_name") if isinstance(english, dict) else None
    text = normalize("NFKD", title if isinstance(title, str) and title.strip() else game.name)
    ascii_title = text.encode("ascii", "ignore").decode().lower()
    stem = re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-") or "game"
    suffix = 1
    while True:
        ending = "" if suffix == 1 else f"-{suffix}"
        code = stem[:MAX_GAME_CODE_LENGTH - len(ending)].rstrip("-") + ending
        if owner_of(code) in (None, game.id):
            return code
        suffix += 1
