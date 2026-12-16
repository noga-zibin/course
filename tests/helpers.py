"""Test helpers: a thin client over the HTTP API that reads like the product terminology."""

import datetime as dt
import hashlib
from unittest.mock import patch
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import httpx
from fastapi.testclient import TestClient

from game_platform.oauth import ProviderProfile
from game_platform.api import create_app
from game_platform.config import AuthConfig, BugReportConfig, PushConfig
from game_platform.models import GameRules, Match, Seat
from game_platform.push import PushNotifier
from game_platform.senders import CodeSender
from game_platform.service import GamePlatform
from game_platform.store import Store
from game_platform.game_logic import GameLogic

TEST_GAME_SCHEMAS = {"state": True, "move": True, "view": True}
TEST_GAME_SECRET = "fixture-game-secret-0123456789"


def login_google_admin(client: TestClient) -> str:
    """A verified provider fixture through the real admin session endpoint.

    Use only when a test needs to inspect protected HTML. API/data tests retain
    their normal Basic contract and should not add this extra fixture account.
    HTTPS is required by the production Secure cookie shape.
    """
    from game_platform.config import GoogleAuthConfig

    client.base_url = client.base_url.copy_with(scheme="https")
    previous = client.app.state.auth_config
    client.app.state.auth_config = previous.model_copy(update={"google": GoogleAuthConfig(client_id="fixture-admin-client")})
    try:
        client.app.state.admin_google_emails = frozenset((*client.app.state.admin_google_emails, "admin-fixture@example.test"))
        with patch("game_platform.admin_auth.verify_google_admin_token", return_value=ProviderProfile(
            "fixture-admin-subject", "Admin fixture", "admin-fixture@example.test", "")):
            response = client.post("/auth/admin-session", json={"id_token": "fixture-admin-token"})
        assert response.status_code == 200
        return response.json()["user"]["id"]
    finally:
        client.app.state.auth_config = previous


TEST_DECLARATIVE_UI = {
    "format": "buildplay-ui", "version": 1,
    "viewport": {"width": 300, "height": 300},
    "boards": [{"id": "main", "kind": "grid", "x": 0, "y": 0,
                "width": 300, "height": 300, "rows": 1, "columns": 1}],
    "piece_types": {"token": {"shape": "circle"}}, "strings": {},
    "ui_code": "const gameUI = {reduce() {return {scene: {}};}};",
}

# A pass-through game for platform-mechanics tests: the mover names the
# resulting state and the next turn (by seat index), and the game applies
# them verbatim. It exercises the same server path as every real game —
# there is no client-computed match mode — while keeping the old tests'
# focus on seats, turns, tokens and timing rather than on game rules.
ECHO_SERVER_CODE = """
const game = {
  newMatch(ctx) { return { state: { pot: 0 }, turn: [ctx.players[0].id] }; },
  applyMove(state, playerId, move, ctx) {
    const m = move && typeof move === "object" && !Array.isArray(move) ? move : {};
    let turn = null;
    if (m.turn_indices != null) {
      const bad = !Array.isArray(m.turn_indices)
        || m.turn_indices.length === 0
        || m.turn_indices.some((i) => !Number.isInteger(i) || i < 0 || i >= ctx.players.length)
        || new Set(m.turn_indices).size !== m.turn_indices.length;
      if (bad) throw new InvalidMove();
      turn = m.turn_indices.map((i) => ctx.players[i].id);
    }
    const result = {
      state: "state" in m ? m.state : state,
      turn,
    };
    if (m.payouts) result.payouts = m.payouts;
    else if (turn === null && ctx.pot) {
      // Ending the game with a pot in play: split it evenly over the
      // active humans, as the platform contract requires payouts.
      const humans = ctx.players.filter((p) => p.kind === "human" && p.active !== false);
      const split = {};
      const share = Math.floor(ctx.pot / humans.length);
      let rest = ctx.pot - share * humans.length;
      for (const p of humans) split[p.id] = share + (rest-- > 0 ? 1 : 0);
      result.payouts = split;
    }
    return result;
  },
  computerMove(state, playerId, ctx) {
    // A move for seat 0 — except deep into a match, where the computer
    // ends it: the server-code verifier plays whole matches with
    // computerMove as the move generator, and a match that never ends
    // makes its random walks run out of test budget.
    if (ctx.move_count >= 25) return { state: state, turn_indices: null };
    return { state: state, turn_indices: [0] };
  },
  viewFor(state, playerId, ctx) { return state; },
};
"""


class UnrestrictedGameLogic(GameLogic):
    """Test game mechanics with explicit schemas that accept all JSON values."""

    def __init__(self, server_code: str, **kwargs: Any) -> None:
        kwargs.setdefault("game_schemas", TEST_GAME_SCHEMAS)
        super().__init__(server_code, **kwargs)


def run_unrestricted_server_code(*args: Any, **kwargs: Any) -> Any:
    """Run mechanics-focused test games with explicit allow-any-JSON schemas."""
    from game_platform.game_testing import test_server_code

    kwargs.setdefault("game_schemas", TEST_GAME_SCHEMAS)
    return test_server_code(*args, **kwargs)


class FakeClock:
    """Starts at 2026-01-01 UTC and advances one minute per reading."""

    def __init__(self) -> None:
        self._now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)

    def __call__(self) -> dt.datetime:
        self._now += dt.timedelta(minutes=1)
        return self._now


def legacy_computer_match(platform: GamePlatform, match: Match, count: int) -> Match:
    """Seed pre-retirement bot seats for persisted-match worker/history coverage.

    Online creation only accepts humans. Tests that exercise existing computer
    matches must install their historical seats through storage instead.
    """
    humans = tuple(seat for seat in match.seats if seat.kind == "human")
    computers = tuple(
        Seat(player_index=len(humans) + index, kind="computer", user_id=None)
        for index in range(count)
    )
    seeded = replace(match, seats=(*humans, *computers))
    platform._store.put_match(seeded)
    return seeded


class Api:
    def __init__(
        self,
        *,
        store: Store | None = None,
        auth_config: AuthConfig | None = None,
        bug_report_config: BugReportConfig | None = None,
        sms_sender: CodeSender | None = None,
        email_sender: CodeSender | None = None,
        push_notifier: PushNotifier | None = None,
        push_config: PushConfig | None = None,
        max_push_subscriptions_per_user: int = 10,
        computer_move_delay_seconds: float = 0,
        require_game_strings: bool = False,
        master_password: str | None = "explicit-test-master-password",
    ) -> None:
        platform = GamePlatform(
            require_game_strings=require_game_strings,
            store=store,
            clock=FakeClock(),
            push_notifier=push_notifier,
            max_push_subscriptions_per_user=max_push_subscriptions_per_user,
            computer_move_delay_seconds=computer_move_delay_seconds,
        )
        self.client = TestClient(
            create_app(
                platform,
                auth_config=auth_config,
                bug_report_config=bug_report_config,
                sms_sender=sms_sender,
                email_sender=email_sender,
                push_config=push_config,
                master_password=master_password,
            )
        )
        self.platform = platform
        self._names_by_user_id: dict[str, str] = {}
        self.passwords_by_user_id: dict[str, str] = {}
        # Test-only fixture administrators; production games have no user owner.
        self._game_fixture_admins: dict[str, str] = {}

    def request(
        self,
        method: str,
        path: str,
        *,
        as_user: str | None = None,
        password: str | None = None,
        json: Any = None,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """[as_user] is sent with its password from [new_user], unless [password] is
        given."""
        headers = dict(headers or {})
        if as_user is not None:
            headers["X-User-Id"] = as_user
            password = password or self.passwords_by_user_id.get(as_user)
        if password is not None:
            headers["X-User-Password"] = password
        if (
            isinstance(json, dict)
            and not path.startswith("/games")  # submissions derive schemas from their test contract
            and json.get("server_code")
            and "game_schemas" not in json
        ):
            json = {**json, "game_schemas": TEST_GAME_SCHEMAS}
        # Mechanics tests explicitly use the fixture's administrator credential
        # for backoffice calls and game fixture administrators. Security
        # tests use client directly to control every credential themselves.
        master = self.client.app.state.master_password
        use_master = path.startswith(("/admin/", "/v2/admin/")) or (
            method == "GET" and path in ("/admin", "/browse", "/stats", "/feedback")
        )
        parts = path.split("/")
        if len(parts) >= 3 and parts[1] == "games" and method in ("PATCH", "DELETE", "POST"):
            game = self.platform._store.get_game(parts[2])
            use_master = (
                game is not None
                and as_user is not None
                and self._game_fixture_admins.get(game.id) == as_user
            )
            if method == "PATCH" and use_master and isinstance(json, dict):
                json = {"game_addition_request_id_and_secret": master or TEST_GAME_SECRET, **json}
        master_password = self.client.app.state.master_password
        auth = ("test-admin", master_password) if use_master and master_password else None
        response = self.client.request(
            method, path, headers=headers, json=json, params=params, auth=auth
        )
        if (
            method == "POST"
            and path in ("/games", "/games/declarative")
            and response.status_code == 201
            and as_user is not None
        ):
            self._game_fixture_admins[response.json()["id"]] = as_user
        return response

    def ok(
        self,
        method: str,
        path: str,
        *,
        as_user: str | None = None,
        json: Any = None,
        params: Mapping[str, str] | None = None,
    ) -> Any:
        """Like [request], but fails the test unless the request succeeds."""
        response = self.request(method, path, as_user=as_user, json=json, params=params)
        assert response.is_success, (response.status_code, response.text)
        return None if response.status_code == 204 else response.json()

    def new_user(self, name: str, *, tokens: int = 0) -> str:
        """Create a guest, optionally with an explicitly funded test wallet."""
        user = self.ok("POST", "/users", json={"display_name": name})
        self._names_by_user_id[user["id"]] = name
        self.passwords_by_user_id[user["id"]] = user["password"]
        if tokens:
            store = self.client.app.state.platform._store
            stored = store.get_user(user["id"])
            assert stored is not None
            store.put_user(replace(stored, token_balance=tokens))
        return user["id"]

    def create_game(self, body: dict, owner: str) -> dict:
        """Creates a published game via the service and returns its GameOut dict.
        POST /games is the agent-import API (not the old CRUD creation path), so tests
        that just need a game use this. A game without schemas gets the
        permissive test schemas, as the old HTTP helper injected."""
        from game_platform.schemas import GameOut

        code = body.get("client_code") or body["code"]
        server_code = body.get("server_code", ECHO_SERVER_CODE)
        game_schemas = body.get("game_schemas")
        if server_code is not None and game_schemas is None:
            game_schemas = TEST_GAME_SCHEMAS
        game = self.platform.create_game(
            name=body["name"],
            description=body.get("description", ""),
            rules=GameRules(
                allowed_player_counts=tuple(sorted(body["allowed_player_counts"])),
                allows_leave_mid_match=body.get("allows_leave_mid_match", False),
                allows_join_mid_match=body.get("allows_join_mid_match", False),
            ),
            code=code,
            server_code=server_code,
            game_schemas=game_schemas,
            import_package={"declarative_ui": body.get("declarative_ui", TEST_DECLARATIVE_UI),
                            "game_addition_request_secret_hash": hashlib.sha256(TEST_GAME_SECRET.encode()).hexdigest()},
        )
        self._game_fixture_admins[game.id] = owner
        return GameOut.of(game).model_dump(mode="json")

    def new_game(
        self,
        *,
        owner: str,
        allowed_player_counts: Sequence[int] = (2, 3, 4),
        allows_leave_mid_match: bool = False,
        allows_join_mid_match: bool = False,
    ) -> str:
        game = self.platform.create_game(
            name="Poker",
            description="",
            rules=GameRules(
                allowed_player_counts=tuple(allowed_player_counts),
                allows_leave_mid_match=allows_leave_mid_match,
                allows_join_mid_match=allows_join_mid_match,
            ),
            code="<div>poker</div>",
            server_code=ECHO_SERVER_CODE,
            game_schemas=TEST_GAME_SCHEMAS,
            import_package={"declarative_ui": TEST_DECLARATIVE_UI,
                            "game_addition_request_secret_hash": hashlib.sha256(TEST_GAME_SECRET.encode()).hexdigest()},
        )
        self._game_fixture_admins[game.id] = owner
        return game.id

    def new_match(
        self,
        *,
        owner: str,
        game_id: str,
        num_computer_opponents: int = 0,
        joiners: Sequence[str] = (),
        start: bool = False,
    ) -> str:
        match = self.ok(
            "POST",
            "/matches",
            as_user=owner,
            json={"game_id": game_id},
        )
        match_id = match["id"]
        if num_computer_opponents:
            legacy_computer_match(
                self.platform, self.platform._store.get_match(match_id), num_computer_opponents
            )
        for joiner in joiners:
            self.ok("POST", f"/matches/{match_id}/join", as_user=joiner)
        if start:
            self.ok("POST", f"/matches/{match_id}/start", as_user=owner)
        return match_id

    def move(
        self,
        match_id: str,
        *,
        as_user: str,
        next_turn: int | list[int] | None,
        state: Any = None,
    ) -> httpx.Response:
        """A move in the pass-through game (see ECHO_SERVER_CODE): the mover
        names the resulting state and the next turn, as the old
        client-computed helpers did."""
        move: dict[str, Any] = {
            "turn_indices": None
            if next_turn is None
            else [next_turn]
            if isinstance(next_turn, int)
            else next_turn,
        }
        if state is not None:
            move["state"] = state
        return self.request(
            "POST",
            f"/matches/{match_id}/moves",
            as_user=as_user,
            json={"move": move},
        )

    def name(self, user_id: str | None) -> str | None:
        return None if user_id is None else self._names_by_user_id[user_id]

    def summary(self, match: Mapping[str, Any]) -> dict[str, Any]:
        """The interesting parts of a match response, with user ids replaced by names."""
        return {
            "status": match["status"],
            "players": [
                self.name(player["user_id"]) or player["kind"]
                for player in match["players"]
            ],
            "turn": match["turn_of_player_indices"],
            "state": match["state"],
        }

    def match_summary(self, match_id: str, *, as_user: str | None = None) -> dict[str, Any]:
        return self.summary(self.ok("GET", f"/matches/{match_id}", as_user=as_user))


def error(response: httpx.Response) -> tuple[int, Any]:
    return response.status_code, response.json()["detail"]


def validation_errors(response: httpx.Response) -> list[str]:
    """FastAPI's 422 details as "field.path: message" lines."""
    assert response.status_code == 422, (response.status_code, response.text)
    lines = []
    for detail in response.json()["detail"]:
        # The first element of [loc] is where the input came from, e.g. "body".
        path = ".".join(str(part) for part in detail["loc"][1:])
        lines.append(f"{path}: {detail['msg']}" if path else detail["msg"])
    return lines
