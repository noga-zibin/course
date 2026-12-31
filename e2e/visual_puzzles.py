"""Reproducible puzzle inputs for disposable browser CI and the website gallery."""

import hashlib
import json
import threading
from dataclasses import replace

from game_platform import daily_puzzle, daily_seed, game_builder_preview, match_board_preview


def fingerprint(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def install():
    # Identical imports have different UUIDs across projects. Give the real
    # bounded generator a stable identity and date for each rules package.
    # Keep the live fixture's name, URL, version and midnight rollover.
    generate = daily_puzzle.puzzle_for
    simulation = threading.Lock()

    def position(game, day, source=None):
        simulation_day = "2026-01-01"
        if game.name.startswith("Puzzle hints ") and source in (None, 2):
            # The archive journey needs two replies before the winning hint.
            # Source 2 replays a walkthrough. This date selects the position
            # after X1, O2. X5 forces O9, then X7 threatens both 4 and 3.
            # Only seed the simulation. The normal proof, hints and solve
            # checks still run against the imported Tic-tac-toe rules.
            steps = [{"move": {"cell": n - 1}} for n in (1, 2, 5, 9, 7, 4, 3)]
            game = replace(game, import_package={"walkthrough": {"steps": steps}})
            simulation_day = "2026-01-02"
            source = 2
        identity = fingerprint(game.server_code, game.game_schemas, game.rules.allowed_player_counts,
                               game.all_state_public, (game.import_package or {}).get("walkthrough"))
        with simulation:
            puzzle = generate(replace(game, id=identity), simulation_day, source)
        if puzzle is None:
            return None
        selected = puzzle["path"].rsplit("/", 1)[1]
        return dict(puzzle, game_id=game.id, game_name=game.name, date=day,
                    reset_at=daily_seed.reset_at(day),
                    path=f"/puzzle/{game.id}/{game.version}/{day}/{selected}")

    daily_puzzle.puzzle_for = position

    # GitHub runners have the checkout's Playwright installation and web
    # bundle. The production systemd browser depot is absent. Use the same
    # network-blocked renderer as tests/web/check_builder_preview.py.
    root = game_builder_preview.ROOT
    game_builder_preview.preview_command = lambda runtime_seconds: [
        "node", str(root / "game_builder_preview.cjs"), str(root / "static/app"),
    ]
    render = match_board_preview.render_board
    browser = threading.Lock()

    def preview(spec, key, message_for, background_pressure):
        if key[0] != "daily-puzzle":
            return render(spec, key, message_for, background_pressure)
        # Serialize the two browser workers at the single render slot. Reuse
        # the existing bounded cache only for identical art and board data.
        message = message_for()
        with browser:
            return render(spec, (key[0], fingerprint(spec, message)), lambda: message, background_pressure)

    match_board_preview.render_board = preview
