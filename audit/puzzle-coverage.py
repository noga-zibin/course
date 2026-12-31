"""Manual coverage report for the shared generator using public game packages."""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from game_platform import daily_puzzle, daily_seed, game_builder_preview, match_board_preview
from game_platform.models import Game, GameRules


def report(code: str, today: dt.date, folder: Path) -> bool:
    if not re.fullmatch(r"[a-z0-9-]+", code):
        raise ValueError("Invalid game code")
    with urlopen(f"https://buildplay.fun/games/by-code/{code}", timeout=45) as response:
        data = json.load(response)
    game = Game(
        id=data["id"], version=data["version"], name=data["name"], description=data["description"],
        rules=GameRules(allowed_player_counts=tuple(data["allowed_player_counts"]),
                        allows_leave_mid_match=data["allows_leave_mid_match"],
                        allows_join_mid_match=data["allows_join_mid_match"]),
        all_state_public=data["all_state_public"], code=data["code"], server_code=data["server_code"],
        game_schemas=data["game_schemas"], import_package=data,
        created_at=dt.datetime.fromisoformat(data["created_at"]),
        updated_at=dt.datetime.fromisoformat(data["updated_at"]),
    )
    puzzles = [daily_puzzle.puzzle_for(game, (today - dt.timedelta(days=i)).isoformat()) for i in range(7)]
    boards = {json.dumps(p["view"], sort_keys=True) for p in puzzles if p}
    print(code, game.version, "move budgets from today backwards", [p and p["limit"] for p in puzzles],
          "distinct boards", len(boards), "sources", [p and p["path"].split("/")[-1] for p in puzzles])
    opening = puzzles[0]
    if not opening:
        return False
    command = ["node", "game_builder_preview.cjs", "static/app"]
    with patch.object(game_builder_preview, "preview_command", return_value=command):
        image = match_board_preview.render_board(
            data["declarative_ui"], ("daily-puzzle", opening["path"]),
            lambda: daily_puzzle.board_message(opening), lambda: None,
        )
    if not image:
        return False
    (folder / f"{code}.jpg").write_bytes(image)
    return all(puzzles)


def main():
    today = daily_seed.day_of(dt.datetime.now(dt.timezone.utc))
    folder = Path(sys.argv[2])
    folder.mkdir(exist_ok=True)
    missing = 0
    for code in dict.fromkeys(sys.argv[1].split(",")):
        try:
            if report(code.strip(), today, folder):
                continue
        except Exception as error:
            print("Could not complete coverage for", repr(code), type(error).__name__, str(error)[:180])
        missing += 1
    if missing:
        sys.exit(f"Incomplete puzzle coverage for {missing} games")


if __name__ == "__main__":
    main()
