import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from game_platform.api import create_app
from game_platform.agent_import import GameUpdate
from game_platform.schemas import (
    InviteCreate,
    MatchCreate,
    MoveCreate,
    UserCreate,
    UserUpdate,
)
from game_platform.tests.helpers import Api, login_google_admin

DEBUG_PATHS = (
    "/console",
    "/portal",
    "/static/welcome.html",
    "/static/common.css",
    "/static/common.js",
    "/static/console.js",
    "/static/app/entry.json",
    "/portal-worker.js",
)


@pytest.mark.parametrize("path", DEBUG_PATHS)
def test_debug_pages_are_served(api: Api, path: str) -> None:
    if path == "/console":
        api.client.app.state.admin_google_emails = frozenset({"admin-fixture@example.test"})
        denied = api.client.get(path, follow_redirects=False)
        assert denied.status_code == 303
        assert denied.headers["location"].startswith("/auth/admin-login?next=")
        login_google_admin(api.client)
        response = api.client.get(path, follow_redirects=False)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
    else:
        assert api.request("GET", path).status_code == 200


def test_root_serves_the_shared_player_application(api: Api) -> None:
    response = api.client.get("/", follow_redirects=False)
    assert response.status_code == 200
    assert 'id="root"' in response.text
    assert "/static/app/_expo/static/js/web/" in response.text
    assert response.content == api.client.get("/portal").content


def test_debug_tools_can_be_disabled() -> None:
    client = TestClient(create_app(debug_tools=False))
    statuses = {
        path: client.get(path).status_code for path in DEBUG_PATHS
    }
    assert set(statuses.values()) == {404}


def test_debug_endpoints_are_not_in_the_api_schema(api: Api) -> None:
    paths = api.ok("GET", "/openapi.json")["paths"]
    assert all(not path.startswith(("/admin/", "/v2/admin")) for path in paths)
    assert sorted(path for path in paths if not path.startswith("/v2/") and path != "/storage/capabilities") == [
        "/auth/app-sessions",
        "/auth/app-sessions/{token}/complete",
        "/auth/app-sessions/{token}/exchange",
        "/auth/config",
        "/auth/daily-login",
        "/auth/email/magic/consume",
        "/auth/email/magic/start",
        "/auth/email/start",
        "/auth/email/verify",
        "/auth/google",
        "/auth/google/redirect/exchange",
        "/auth/me",
        "/auth/oauth/{provider}/callback",
        "/auth/oauth/{provider}/link",
        "/auth/oauth/{provider}/link/complete",
        "/auth/oauth/{provider}/start",
        "/auth/phone/region",
        "/auth/phone/start",
        "/auth/phone/verify",
        "/batch",
        "/bug-reports",
        "/c/{campaign_code}",
        "/client-errors",
        "/daily-seed/leaderboard",
        "/daily-seed/start",
        "/daily-seed/today",
        "/feedback",
        "/friends/{user_code}",
        "/game-proposals",
        "/game-proposals/{proposal_id}",
        "/game-test/browser-audit/edits/{game_id}",
        "/game-test/javascript",
        "/game-test/moves",
        "/game-test/open-session",
        "/game-test/play",
        "/game-test/server-check",
        "/game-test/sessions",
        "/game-test/sessions/{session_id}/abandon",
        "/game-test/sessions/{session_id}/close",
        "/game-test/sessions/{session_id}/moves",
        "/game-test/status",
        "/game-test/submission",
        "/game-test/submissions",
        "/game-test/verify-match",
        "/games",
        "/games/declarative",
        "/games/declarative/client",
        "/games/declarative/examples",
        "/games/declarative/examples/{kind}",
        "/games/declarative/schema",
        "/games/declarative/validate",
        "/games/ratings",
        "/games/schema",
        "/games/versions",
        "/games/{game_id}",
        "/games/{game_id}/leaderboard",
        "/games/{game_id}/match-display",
        "/games/{game_id}/unpublish",
        "/games/{game_id}/versions/{version}",
        "/games/{game_id}/versions/{version}/cover",
        "/games/{game_id}/versions/{version}/strings",
        "/games/{game_id}/vote",
        "/health",
        "/i18n/bundle/{locale}",
        "/i18n/games/{locale}",
        "/i18n/locales",
        "/i18n/{locale}",
        "/invites/{token}",
        "/invites/{token}/accept",
        "/invites/{token}/revoke",
        "/join-codes/redeem",
        "/leaderboard",
        "/leaderboards/weekly",
        "/legacy/games",
        "/legacy/games/{game_id}",
        "/matches",
        "/matches/bulk-remove",
        "/matches/random-opponent",
        "/matches/random-opponent/bracket",
        "/matches/single-player-sync",
        "/matches/{match_id}",
        "/matches/{match_id}/decline-rematch",
        "/matches/{match_id}/game",
        "/matches/{match_id}/history",
        "/matches/{match_id}/invite-opponent",
        "/matches/{match_id}/invites",
        "/matches/{match_id}/join",
        "/matches/{match_id}/join-code",
        "/matches/{match_id}/join-code/revoke",
        "/matches/{match_id}/leave",
        "/matches/{match_id}/maybeLeave",
        "/matches/{match_id}/moves",
        "/matches/{match_id}/playerLeft",
        "/matches/{match_id}/players/{user_id}",
        "/matches/{match_id}/previous-opponents",
        "/matches/{match_id}/reactions",
        "/matches/{match_id}/rematch",
        "/matches/{match_id}/share",
        "/matches/{match_id}/start",
        "/me/avatar",
        "/me/daily-panel",
        "/me/feedback",
        "/me/feedback-approvals",
        "/me/feedback-approvals/{identifier}",
        "/me/feedback-approvals/{identifier}/events",
        "/me/feedback/{identifier}",
        "/me/feedback/{identifier}/events",
        "/me/feedback/{identifier}/messages",
        "/me/game-builds",
        "/me/game-builds/{id}",
        "/me/game-builds/{id}/messages",
        "/me/pass/claim",
        "/me/record",
        "/messenger/acknowledge",
        "/messenger/blocks/{user_id}",
        "/messenger/call-history",
        "/messenger/contacts",
        "/messenger/contacts/refresh",
        "/messenger/inbox",
        "/messenger/match-changes",
        "/messenger/people",
        "/messenger/presence",
        "/messenger/push-delivered",
        "/messenger/rooms",
        "/messenger/rooms/{room_id}",
        "/messenger/rooms/{room_id}/attachments/{nonce}",
        "/messenger/rooms/{room_id}/attachments/{sender}/{nonce}",
        "/messenger/rooms/{room_id}/calls/{call_id}",
        "/messenger/rooms/{room_id}/calls/{call_id}/decline",
        "/messenger/rooms/{room_id}/calls/{call_id}/invitation",
        "/messenger/rooms/{room_id}/calls/{call_id}/join",
        "/messenger/rooms/{room_id}/calls/{call_id}/matches",
        "/messenger/rooms/{room_id}/info",
        "/messenger/rooms/{room_id}/mute",
        "/push/config",
        "/push/native-subscriptions",
        "/push/subscriptions",
        "/push/subscriptions/{subscription_id}",
        "/push/test",
        "/store/catalog",
        "/store/cosmetics",
        "/store/purchase",
        "/users",
        "/users/me/attention",
        "/users/me/cosmetics/{cosmetic_id}",
        "/users/me/daily",
        "/users/me/daily/freeze",
        "/users/me/daily/revive",
        "/users/me/deletion-request",
        "/users/me/equipped/{cosmetic_id}",
        "/users/me/invites",
        "/users/me/notifications",
        "/users/me/notifications/{notification_id}/dismiss",
        "/users/me/notifications/{notification_id}/read",
        "/users/me/notifications/{through_id}/clear",
        "/users/me/recent-games",
        "/users/me/recent-games/{game_id}",
        "/users/me/recruitment",
        "/users/me/referrals",
        "/users/me/saved-games",
        "/users/me/saved-games/{game_id}",
        "/users/me/store",
        "/users/me/store/collections",
        "/users/me/store/collections/{collection_id}/claim",
        "/users/me/store/look",
        "/users/{user_id}",
        "/users/{user_id}/merge",
        "/validation/invariants",
    ]
    assert set(paths["/users/me/deletion-request"]) == {"post", "delete"}


@pytest.mark.parametrize(
    "model",
    [
        UserCreate,
        UserUpdate,
        GameUpdate,
        MatchCreate,
        MoveCreate,
        InviteCreate,
    ],
)
def test_request_examples_shown_in_the_console_are_valid(
    api: Api, model: type[BaseModel]
) -> None:
    document = api.ok("GET", "/openapi.json")
    schema = (document["paths"]["/games/{game_id}"]["patch"]["requestBody"]
              ["content"]["application/json"]["schema"] if model is GameUpdate
              else document["components"]["schemas"][model.__name__])
    (example,) = schema["examples"]
    model.model_validate(example)


def test_the_all_data_endpoint_is_gone(api: Api) -> None:
    assert api.request("GET", "/debug/all-data").status_code == 404


def test_unconfigured_admin_access_is_disabled() -> None:
    client = TestClient(create_app())
    assert client.get("/console", follow_redirects=False).status_code == 404
    assert client.get("/admin/stats").status_code == 503


def test_google_protects_html_while_machine_master_still_protects_api() -> None:
    client = TestClient(create_app(master_password="s3cret", admin_google_emails=["admin@example.test"]))

    def status(path: str, auth: tuple[str, str] | None = None) -> int:
        if auth is None:
            return client.get(path, follow_redirects=False).status_code
        return client.get(path, auth=auth, follow_redirects=False).status_code

    assert {
        "stats, no password": status("/stats"),
        "stats, right password": status("/stats", ("admin", "s3cret")),
        "console, no password": status("/console"),
        "API, no password": status("/games"),
    } == {
        "stats, no password": 303,
        "stats, right password": 303,
        "console, no password": 303,
        "API, no password": 200,
    }
    # Non-browser API automation retains its explicit Basic challenge.
    response = client.get("/admin/stats")
    assert (response.json(), response.headers["www-authenticate"]) == (
        {
            "detail": "An admin API credential is required.",
            "code": "admin_api_credential_required",
        },
        'Basic realm="Game platform debug tools"',
    )


def test_browsers_revalidate_pages_and_scripts(api: Api) -> None:
    def cache_control(path: str) -> str | None:
        return api.request("GET", path).headers.get("cache-control")

    assert {
        path: cache_control(path) for path in ("/portal", "/portal-worker.js", "/games")
    } == {"/portal": "no-cache", "/portal-worker.js": "no-cache", "/games": None}


def test_retired_pages_are_gone_even_when_browser_admin_is_enabled(api: Api) -> None:
    client = api.client
    login_google_admin(client)
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/browse",
                 "/static/browse.html", "/static/browse.js",
                 "/static/bug-reports.html", "/static/bug-reports.js"):
        assert client.get(path, follow_redirects=False).status_code == 404, path
    # Bug submissions share this URL with the former HTML page.
    response = client.get("/bug-reports", follow_redirects=False)
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
    assert set(client.get("/openapi.json").json()["paths"]["/bug-reports"]) == {"post"}
    assert client.get("/admin/bug-reports").status_code == 200
