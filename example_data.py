"""Builds the example data file from example_data/operations.json.

Every operation goes through [GamePlatform], so the result only contains states the
platform allows. Ids, passwords and timestamps come from the operations and a fixed
clock, so the output is the same on every run.

    python -m game_platform.example_data [OUTPUT]   # default: data.example.json
"""

import argparse
import datetime as dt
import itertools
import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

from game_platform.json_file_store import write_snapshot
from game_platform.agent_import import GameImport
from game_platform.service import GamePlatform
from game_platform.store import InMemoryStore, Snapshot

PACKAGE_DIR: Final = Path(__file__).parent
OPERATIONS_FILE: Final = PACKAGE_DIR / "example_data" / "operations.json"
GAMES_DIR: Final = PACKAGE_DIR / "games"
DEFAULT_OUTPUT: Final = PACKAGE_DIR / "data.example.json"
START_TIME: Final = dt.datetime(2026, 1, 1, 9, 0, tzinfo=dt.timezone.utc)


class _Clock:
    """Advances one minute per reading."""

    def __init__(self) -> None:
        self._now = START_TIME

    def __call__(self) -> dt.datetime:
        self._now += dt.timedelta(minutes=1)
        return self._now


class _Queue:
    """Hands out the values the next operation asks for (ids, passwords)."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._values: list[str] = []

    def push(self, value: str) -> None:
        self._values.append(value)

    def __call__(self) -> str:
        if not self._values:
            raise ValueError(f"an operation needed a {self._name} it didn't provide")
        return self._values.pop(0)


def build(operations: Iterable[Mapping[str, Any]]) -> Snapshot:
    store = InMemoryStore()
    ids = _Queue("id")
    passwords = _Queue("password")
    # New multiplayer lobbies reserve short invite capabilities automatically.
    # Example data is public and deterministic; live services keep random codes.
    invite_codes = ("".join(letters) for letters in itertools.product("abcdefghijklmnopqrstuvwxyz", repeat=4))
    user_codes = ("".join(letters) for letters in itertools.product("abcdefghijklmnopqrstuvwxyz", repeat=4))
    invite_allocations = (f"invite-allocation-{n}" for n in itertools.count(1))
    notification_ids = (f"notification{n}" for n in itertools.count(1))
    platform = GamePlatform(
        store=store,
        clock=_Clock(),
        new_id=ids,
        new_notification_id=lambda: next(notification_ids),
        new_seed=lambda: 0x5EED,
        new_password=passwords,
        new_user_code=lambda: next(user_codes),
        new_invite_token=lambda: next(invite_codes),
        new_invite_allocation_id=lambda: next(invite_allocations),
    )
    for number, operation in enumerate(operations, start=1):
        try:
            _apply(platform, operation, ids=ids, passwords=passwords)
        except Exception as error:
            raise ValueError(
                f"operation {number} {dict(operation)} failed: {error}"
            ) from error
    snapshot = store.snapshot()
    return replace(
        snapshot,
        experiments=(),
        experiment_assignments=(),
        experiment_events=(),
    )


def _apply(
    platform: GamePlatform,
    operation: Mapping[str, Any],
    *,
    ids: _Queue,
    passwords: _Queue,
) -> None:
    kind = operation["op"]
    if kind == "create_user":
        ids.push(operation["id"])
        passwords.push(operation["password"])
        platform.create_user(display_name=operation["display_name"], picture_url="/static/avatars/users/puppy/puppy-natural-classic-open.png")
    elif kind == "create_game":
        ids.push(operation["id"])
        body = GameImport.model_validate_json(
            (GAMES_DIR / operation["package_file"]).read_text(encoding="utf-8")
        )
        platform.create_game(
            name=body.name, description=body.description,
            alternative_names=tuple(body.alternative_names),
            hidden_alternative_names=tuple(body.hidden_alternative_names),
            all_state_public=body.all_state_public,
            pass_and_play_handoff=body.pass_and_play_handoff,
            rules=body.game_rules(), code=body.client_code,
            server_code=body.server_code, game_schemas=body.game_schemas(),
            import_package={"declarative_ui": body.declarative_ui,
                            "tutorial": body.tutorial, "walkthrough": body.walkthrough.model_dump(),
                            "images": body.images,
                            "unit_tests": body.unit_tests,
                            "rules_text": body.rules, "ui_text": body.ui_instructions,
                            "translations": {locale: value.model_dump() for locale, value in body.translations.items()}},
            _check_strings=False,
        )
    elif kind == "update_game":
        platform.update_game(
            game_id=operation["game"],
            description=operation["description"],
        )
    elif kind == "create_match":
        ids.push(operation["id"])
        platform.create_match(
            caller_id=operation["as"],
            game_id=operation["game"],
        )
    elif kind == "join":
        platform.join_match(caller_id=operation["as"], match_id=operation["match"])
    elif kind == "start":
        platform.start_match(
            caller_id=operation["as"],
            match_id=operation["match"],
        )
    elif kind == "move":
        # The game's server code computes the new state.
        platform.make_move(
            caller_id=operation["as"],
            match_id=operation["match"],
            expected_move_count=None,
            move=operation["move"],
        )
    elif kind == "leave":
        platform.leave_match(caller_id=operation["as"], match_id=operation["match"])
    elif kind == "delete_match":
        platform.delete_match(caller_id=operation["as"], match_id=operation["match"])
    else:
        raise ValueError(f"unknown operation {kind!r}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Builds the example data file from example_data/operations.json."
    )
    parser.add_argument(
        "output", nargs="?", type=Path, default=DEFAULT_OUTPUT, help="%(default)s"
    )
    args = parser.parse_args()
    operations = json.loads(OPERATIONS_FILE.read_text(encoding="utf-8"))
    output: Path = args.output
    write_snapshot(output, build(operations))
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
