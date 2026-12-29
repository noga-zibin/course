"""Disposable Portal server backed by a real Firestore emulator and a manual clock."""

import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch
import uuid


def main():
    emulator = os.environ.get("FIRESTORE_EMULATOR_HOST", "")
    if not re.fullmatch(r"(127\.0\.0\.1|localhost):[0-9]+", emulator):
        raise RuntimeError("Tournament browser tests require a loopback Firestore emulator")

    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="buildplay-tournament-e2e-") as directory:
        (Path(directory) / "game_platform").symlink_to(repo, target_is_directory=True)
        sys.path.insert(0, directory)
        serve()


def serve():
    from dataclasses import replace

    from fastapi import HTTPException
    from google.cloud import firestore
    from google.cloud.firestore_v1.base_query import FieldFilter
    from pydantic import BaseModel
    import uvicorn

    from game_platform import game_builder_responses, tournament
    from game_platform.api import create_app
    from game_platform.config import AuthConfig, EmailAuthConfig
    from game_platform.models import Game, GameRules, LinkedAccount
    from game_platform.push import LogPushNotifier
    from game_platform.query_store import QueryStore
    from game_platform.scaling_service import ScalablePlatform

    class RecordedPush(LogPushNotifier):
        def __init__(self):
            self.messages = []

        def enqueue(self, messages):
            self.messages.extend(messages)

    class TimeChange(BaseModel):
        now: dt.datetime

    class TestInbox:
        def __init__(self):
            self.codes: dict[str, str] = {}

        def send_login_code(self, destination: str, code: str) -> None:
            self.codes[destination] = code

    now: dt.datetime = dt.datetime(2026, 12, 15, 15, 30, tzinfo=dt.UTC)
    store = QueryStore.initialize(firestore.Client(project="demo-game-platform"),
                                  namespace="tournament_e2e_" + uuid.uuid4().hex)
    push = RecordedPush()
    platform = ScalablePlatform(store=store, clock=lambda: now, push_notifier=push)
    platform._wake_after = lambda delay=0.1: None
    platform._ensure_bundled_game(4)
    bundled = store.get_game("bundled-tictactoe")
    assert bundled is not None and bundled.import_package is not None
    # Portal reserves the bundled ID for its offline copy, which has no public code.
    game_id = "tournament-tictactoe"
    game = replace(
        bundled, id=game_id, version=1,
        import_package={**bundled.import_package, "id": game_id, "version": 1},
    )
    if package_file := os.environ.get("TOURNAMENT_REVIEW_PACKAGE"):
        package = json.loads(Path(package_file).read_text())
        if not (package["published"] and package["public_rules_state"] and package["declarative_ui"]
                and 2 in package["allowed_player_counts"] and package["server_code"]):
            raise ValueError("Review game must be a published public-state two-player game")
        game = Game(
            id=package["id"], version=1, name=package["name"], description=package["description"],
            code="", server_code=package["server_code"], game_schemas=package["game_schemas"],
            rules=GameRules(allowed_player_counts=tuple(package["allowed_player_counts"]),
                            allows_leave_mid_match=False, allows_join_mid_match=False),
            all_state_public=True, import_package={**package, "version": 1},
            created_at=now, updated_at=now,
        )
    game = store.add_game_version(game, assign_code=True)
    assert game.game_code is not None
    accounts = []
    review = os.environ.get("TOURNAMENT_REVIEW", "")
    first = 11 if review == "disc" else 1
    identities = ((f"Codex Test Reviewer {i}", f"codex{i}@example.test") for i in range(first, first+10)) if review else (
        (name, f"{name.lower()}@example.test") for name in ("Ava", "Ben", "Cam", "Dee", "Eli")
    )
    for name, email in identities:
        player = platform.create_user(display_name=name, linked_accounts=(
            LinkedAccount(kind="email", identifier=email, linked_at=now),
        ))
        store.put_user(replace(player, token_balance=1000, notifications_enabled=True,
                               verified_login_bonus_granted=True))
        platform.subscribe_push(caller_id=player.id, endpoint=f"https://push.example.test/{player.id}",
                                p256dh="a" * 87, auth="b" * 22, expiration_time=None)
        accounts.append({"id": player.id, "display_name": name, **(
            {"email": email} if review else {"password": player.password}
        )})

    inbox = TestInbox()
    app = create_app(platform, game_builder_api_key="disposable-tournament-test",
                     auth_config=AuthConfig(email=EmailAuthConfig(provider="resend")),
                     email_sender=inbox)

    @app.get("/__tournament/email/{recipient}")
    def email_code(recipient: str):
        return {"code": inbox.codes.pop(recipient)}

    @app.get("/__tournament/ledger")
    def ledger():
        store.flush_token_movements()
        return [{"id": entry.id, "user_id": entry.user_id, "amount": entry.amount,
                 "reason": entry.reason, "source": entry.source}
                for entry in store.list_token_movements()]

    @app.get("/__tournament/fixture")
    def fixture():
        return {"accounts": accounts, "code": game.game_code, "game_id": game.id, "now": now}

    @app.post("/__tournament/clock")
    def clock(body: TimeChange):
        nonlocal now
        if body.now.tzinfo is None or body.now < now:
            raise HTTPException(422, "Use a timezone-aware time at or after the current time")
        now = body.now
        for _ in range(40):
            due = list(store.collection("jobs").where(filter=FieldFilter("due_at", "<=", now)).limit(1).stream())
            if not due:
                platform.run_outbox(limit=100)
                return {"now": now}
            platform.run_due_jobs()
        raise RuntimeError("Tournament test did not drain its due jobs")

    @app.get("/__tournament/push")
    def notifications():
        return [{"recipient": message.subscription.user_id, "tag": message.tag,
                 "body": message.body} for message in push.messages]

    # These browser scenarios cover the saved legacy brackets and gift-card review.
    create_edition = tournament.new_edition

    def legacy_edition(*args, **kwargs):
        row = create_edition(*args, **kwargs)
        row.pop("medium_bots")
        row.pop("single_winner")
        return row

    with (
        patch.object(tournament, "new_edition", legacy_edition),
        patch.object(game_builder_responses, "run_responses", return_value='{"findings":[]}'),
    ):
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("TOURNAMENT_E2E_PORT", "8138")))


if __name__ == "__main__":
    main()
