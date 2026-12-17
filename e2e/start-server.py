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
    from game_platform.models import Game, GameRules, LinkedAccount, User

    store = JsonFileStore(Path(tmp) / "data.json")
    now = dt.datetime.now(dt.timezone.utc)
    for project in ("chromium", "mobile"):
        # Match the two CI retries so each attempt gets an independent wallet.
        for attempt in range(3):
            # A retained verified session can claim a later visit day without
            # contacting an external login provider during browser tests.
            reward_id = f"daily-reward-{project}-{attempt}"
            store.put_user(User(
                id=reward_id, display_name="Daily reward player",
                password="daily-reward-test-wallet", token_balance=10,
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
    store.close()
    if catalog_path := os.environ.get("E2E_GAME_CATALOG"):
        import json
        from dataclasses import replace
        from game_platform.json_file_store import read_snapshot, write_snapshot

        versions = tuple(
            Game(
                id=game["id"], version=game["version"], name=game["name"],
                description=game["description"], code=game["code"],
                server_code=game.get("server_code"), game_schemas=game.get("game_schemas"),
                all_state_public=game["all_state_public"],
                pass_and_play_handoff=game.get("pass_and_play_handoff"),
                alternative_names=tuple(game.get("alternative_names", ())),
                hidden_alternative_names=tuple(game.get("hidden_alternative_names", ())),
                rules=GameRules(
                    allowed_player_counts=tuple(game["allowed_player_counts"]),
                    allows_leave_mid_match=game["allows_leave_mid_match"],
                    allows_join_mid_match=game["allows_join_mid_match"],
                ),
                import_package={
                    "declarative_ui": game.get("declarative_ui"),
                    "rules_text": game["game_logic_rules"], "ui_text": game["game_ui_rules"],
                    "tutorial": {"html": game["tutorial_html"], "text": game["tutorial_text"]},
                    "translations": game["translations"],
                },
                created_at=dt.datetime.fromisoformat(game["created_at"]),
                updated_at=dt.datetime.fromisoformat(game["updated_at"]),
            )
            for game in json.loads(Path(catalog_path).read_text(encoding="utf-8"))
        )
        data_path = Path(tmp) / "data.json"
        snapshot = read_snapshot(data_path)
        write_snapshot(data_path, replace(snapshot, game_versions=versions))
    config = Path(tmp) / "config.json"
    config.write_text(
        '{"server": {"host": "127.0.0.1", "port": %s},'
        ' "master_password": "e2e-test-master",'
        ' "admin_google_emails": ["admin@loopback.example.test"],'
        ' "data_file": {"path": "%s"}}' % (port, (Path(tmp) / "data.json").as_posix())
    )
    sys.exit(
        subprocess.call(
            [sys.executable, str(repo / "e2e" / "run-server.py"), str(config)],
            cwd=tmp,
        )
    )
