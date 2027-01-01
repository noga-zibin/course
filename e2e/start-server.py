"""Starts a throwaway game server for the Playwright UI tests.

The code imports itself as `game_platform`, so this script links the repo under
that name in a temp folder and runs the server with isolated test wallets.
"""
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parent.parent
port = os.environ.get("E2E_PORT", "8123")
directory_fixture = os.environ.get("E2E_DIRECTORY_FIXTURES")
checkpoint_dir = os.environ.get("E2E_BLIND_CHECKPOINT_DIR")
if checkpoint_dir and (os.environ.get("E2E_BLIND_PLAY") != "1"
                       or directory_fixture in ("1", "related")
                       or Path(checkpoint_dir) != Path(os.environ["TMPDIR"])):
    raise RuntimeError("Expected an isolated blind-checkpoint directory")

with tempfile.TemporaryDirectory() as tmp:
    package_alias = Path(tmp) / "game_platform"
    try:
        package_alias.symlink_to(repo, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        shutil.copytree(
            repo,
            package_alias,
            ignore=shutil.ignore_patterns(".git", ".venv", "node_modules", "__pycache__"),
        )
    # Paid-match browser checks use explicit existing wallets. Guest creation
    # and entering a match never grant tokens.
    sys.path.insert(0, tmp)
    import game_platform
    if Path(game_platform.__file__).resolve().parent != package_alias.resolve():
        raise RuntimeError("Browser tests imported a different game_platform checkout")
    from game_platform.json_file_store import JsonFileStore
    from game_platform.models import LinkedAccount, User

    store = JsonFileStore(Path(tmp) / "data.json")
    now = dt.datetime.now(dt.timezone.utc)
    projects = () if os.environ.get("E2E_BLIND_PLAY") == "1" else ("chromium", "mobile")
    for project in projects:
        # Match the two CI retries so each attempt gets an independent wallet.
        for attempt in range(3):
            # A retained verified session can claim a later visit day without
            # contacting an external login provider during browser tests.
            reward_id = f"daily-reward-{project}-{attempt}"
            store.put_user(User(
                id=reward_id, display_name="Daily reward player",
                password="daily-reward-test-wallet", token_balance=10, daily={"best": 14},
                linked_accounts=(LinkedAccount(
                    kind="email", identifier=f"{reward_id}@example.test", linked_at=now,
                ),),
                verified_login_bonus_granted=True, free_tokens_granted=10,
                last_token_grant_day=(now.date() - dt.timedelta(days=1)).isoformat(),
                created_at=now, updated_at=now,
            ))
            for scenario in ("paid", "paid-rematch"):
                for name in ("Alice", "Bob"):
                    store.put_user(User(
                        id=f"{scenario}-{project}-{attempt}-{name.lower()}", display_name=name,
                        password="paid-match-test-wallet", token_balance=10,
                        created_at=now, updated_at=now,
                    ))
    if directory_fixture in ("1", "related"):
        # Public game journeys import their own playable games. Keep the five
        # related links ahead of those imports in the category ranking.
        from game_platform.models import Game, GameRules

        related = directory_fixture == "related"
        for index in reversed(range(5 if related else 72)):
            label = f"Directory example {index:02}"
            if index % 3:
                label += " · " + str(index).zfill(32)
            store.add_game_version(Game(
                id=f"directory-{index:02}", version=1, name=label,
                category="board" if related else None, popularity_score=100 if related else None,
                description="Take turns placing a piece on an empty square. "
                            "Complete a line before the other player to win.",
                code="", import_package={"declarative_ui": {}},
                rules=GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False,
                                allows_join_mid_match=False),
                created_at=now, updated_at=now,
            ), requested_game_code=f"directory-example-{index:02}")
            # Rank six known titles on the public homepage independently of
            # matches created by concurrent journeys on the main test server.
            if not related and index < 6:
                store.put_weekly_players(f"directory-{index:02}", {
                    now.date().isoformat(): [f"reader-{n}" for n in range(6 - index)],
                })
    store.close()
    if catalog_path := os.environ.get("E2E_GAME_CATALOG"):
        import json
        from dataclasses import replace
        from game_platform.e2e.catalog import catalog_game
        from game_platform.json_file_store import read_snapshot, write_snapshot
        from game_platform.store import InMemoryStore

        versions = tuple(
            catalog_game(game)
            for game in json.loads(Path(catalog_path).read_text(encoding="utf-8"))
        )
        data_path = Path(tmp) / "data.json"
        snapshot = read_snapshot(data_path) if data_path.exists() else InMemoryStore().snapshot()
        write_snapshot(data_path, replace(snapshot, game_versions=versions))
    data_path = Path(tmp) / "data.json"
    checkpoint = None
    if checkpoint_dir:
        import json
        from game_platform.e2e import blind_checkpoint

        directory = Path(checkpoint_dir)
        binding = json.loads((directory / "checkpoint-binding.json").read_bytes())
        blind_checkpoint.restore(directory, data_path, binding)
        checkpoint = (directory, binding, blind_checkpoint.save)
    config = Path(tmp) / "config.json"
    config.write_text(
        '{"server": {"host": "127.0.0.1", "port": %s},'
        ' "master_password": "e2e-test-master",'
        ' "data_file": {"path": "%s"}}' % (port, (Path(tmp) / "data.json").as_posix())
    )
    code = subprocess.call(
        [sys.executable, str(repo / "e2e" / "run-server.py"), str(config)],
        cwd=tmp,
    )
    if code == 0 and checkpoint is not None:
        directory, binding, save = checkpoint
        if (directory / "checkpoint-close.json").is_file():
            save(directory, data_path, binding)
    sys.exit(code)
