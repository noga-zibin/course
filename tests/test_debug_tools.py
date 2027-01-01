from game_platform.tests.helpers import TEST_MASTER, local_client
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
from game_platform.tests.helpers import Api

DEBUG_PATHS = (
    "/clubs",
    "/clubs/game-night",
    "/portal",
    "/static/welcome.html",
    "/static/app/entry.json",
    "/portal-worker.js",
)


@pytest.mark.parametrize("path", DEBUG_PATHS)
def test_debug_pages_are_served(api: Api, path: str) -> None:
    assert api.request("GET", path).status_code == 200


def test_root_includes_public_homepage_before_the_player_starts(api: Api) -> None:
    response = api.client.get("/", follow_redirects=False)
    assert response.status_code == 200
    assert 'id="root"' in response.text
    assert "/static/app/_expo/static/js/web/" in response.text
    assert "<title>BuildPlay – Play Board and Card Games Online with Friends</title>" in response.text
    assert '<link rel="canonical" href="https://buildplay.fun/">' in response.text
    assert '"@type": "WebSite"' in response.text
    assert "<h1>BuildPlay</h1>" in response.text
    assert ("BuildPlay is an online multiplayer gaming platform that allows users to play "
            "board games, card games and other games with friends through a browser or "
            "mobile application.") in response.text
    assert "How we use your data" in response.text
    assert "Importing Google Contacts is optional" in response.text
    for path in ("/portal", "/game-index", "/privacy", "/terms"):
        assert f'href="{path}"' in response.text
    assert 'id="buildplay-home"' not in api.client.get("/portal").text
    arabic = api.client.get("/?lang=ar")
    assert 'lang="ar" dir="rtl"' in arabic.text
    assert "كيف نستخدم بياناتك" in arabic.text


def test_homepage_keeps_explicit_language_on_public_information_links(api: Api) -> None:
    headers = {"Accept-Language": "en"}
    home = api.client.get("/?lang=ar-EG&campaign=welcome", headers=headers)
    for path in ("/game-index", "/terms", "/support"):
        link = f"{path}?lang=ar"
        assert f'href="{link}"' in home.text
        page = api.client.get(link, headers=headers)
        assert page.status_code == 200
        assert page.headers["Content-Language"] == "ar"
        assert 'lang="ar" dir="rtl"' in page.text


def test_debug_tools_can_be_disabled() -> None:
    client = TestClient(create_app(debug_tools=False))
    statuses = {
        path: client.get(path).status_code for path in DEBUG_PATHS
    }
    assert set(statuses.values()) == {404}


def test_debug_endpoints_are_not_in_the_api_schema(api: Api) -> None:
    paths = api.client.app.openapi()["paths"]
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
        "/auth/link/browser",
        "/auth/link/resolve",
        "/auth/me",
        "/auth/oauth/{provider}/callback",
        "/auth/oauth/{provider}/link",
        "/auth/oauth/{provider}/link/complete",
        "/auth/oauth/{provider}/start",
        "/auth/phone/region",
        "/auth/phone/start",
        "/auth/phone/verify",
        "/auth/unlink",
        "/batch",
        "/bug-reports",
        "/c/{campaign_code}",
        "/client-errors",
        "/daily-puzzles/archive",
        "/daily-puzzles/today",
        "/daily-puzzles/{game_id}/{version}/{day}/{source}",
        "/daily-puzzles/{game_id}/{version}/{day}/{source}/hint",
        "/daily-puzzles/{game_id}/{version}/{day}/{source}/play",
        "/daily-puzzles/{game_id}/{version}/{day}/{source}/solve",
        "/daily-seed/leaderboard",
        "/daily-seed/start",
        "/daily-seed/today",
        "/feedback",
        "/friends/{user_code}",
        "/game-proposals",
        "/game-proposals/{proposal_id}",
        "/game-test/browser-audit/edits/{game_id}",
        "/game-test/edits/{game_id}",
        "/game-test/javascript",
        "/game-test/moves",
        "/game-test/open-session",
        "/game-test/play",
        "/game-test/publish",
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
        "/games/by-code/{game_code}",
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
        "/leaderboard",
        "/legacy/games",
        "/legacy/games/{game_id}",
        "/matches",
        "/matches/bulk-remove",
        "/matches/community",
        "/matches/community/{game_code}",
        "/matches/random-opponent",
        "/matches/random-opponent/bracket",
        "/matches/remove-category",
        "/matches/single-player-sync",
        "/matches/{match_id}",
        "/matches/{match_id}/decline-rematch",
        "/matches/{match_id}/game",
        "/matches/{match_id}/hint",
        "/matches/{match_id}/history",
        "/matches/{match_id}/invite-opponent",
        "/matches/{match_id}/invites",
        "/matches/{match_id}/join",
        "/matches/{match_id}/leave",
        "/matches/{match_id}/maybeLeave",
        "/matches/{match_id}/moves",
        "/matches/{match_id}/playerLeft",
        "/matches/{match_id}/players/{user_id}",
        "/matches/{match_id}/previous-opponents",
        "/matches/{match_id}/reactions",
        "/matches/{match_id}/ready",
        "/matches/{match_id}/rematch",
        "/matches/{match_id}/share",
        "/matches/{match_id}/start",
        "/me/achievements/showcase",
        "/me/avatar",
        "/me/consents",
        "/me/daily-panel",
        "/me/feedback",
        "/me/feedback-approvals",
        "/me/feedback-approvals/{identifier}",
        "/me/feedback-approvals/{identifier}/events",
        "/me/feedback/{identifier}",
        "/me/feedback/{identifier}/events",
        "/me/feedback/{identifier}/messages",
        "/me/pass/claim",
        "/me/record",
        "/messenger/acknowledge",
        "/messenger/blocks/{user_id}",
        "/messenger/call-history",
        "/messenger/contacts",
        "/messenger/contacts/refresh",
        "/messenger/guest-block",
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
        "/messenger/rooms/{room_id}/consent",
        "/messenger/rooms/{room_id}/info",
        "/messenger/rooms/{room_id}/latest-match",
        "/messenger/rooms/{room_id}/mute",
        "/push/config",
        "/push/native-subscriptions",
        "/push/subscriptions",
        "/push/subscriptions/{subscription_id}",
        "/push/test",
        "/store/catalog",
        "/store/cosmetics",
        "/store/purchase",
        "/tournaments/{game_code}",
        "/tournaments/{game_code}/enter",
        "/tournaments/{game_code}/facebook-visit",
        "/tournaments/{game_code}/history",
        "/tournaments/{game_code}/leave",
        "/tournaments/{game_code}/ready",
        "/users",
        "/users/me/analytics",
        "/users/me/analytics/page/{page}",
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
def test_request_schema_examples_are_valid(
    api: Api, model: type[BaseModel]
) -> None:
    document = api.client.app.openapi()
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
    assert client.get("/admin/stats").status_code == 401


def test_browsers_revalidate_pages_and_scripts(api: Api) -> None:
    def cache_control(path: str) -> str | None:
        return api.request("GET", path).headers.get("cache-control")

    assert {
        path: cache_control(path) for path in ("/portal", "/portal-worker.js", "/games")
    } == {"/portal": "no-cache", "/portal-worker.js": "no-cache", "/games": None}


def test_retired_pages_are_gone(api: Api) -> None:
    client = api.client
    for path in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc", "/browse",
                 "/static/browse.html", "/static/browse.js",
                 "/static/bug-reports.html", "/static/bug-reports.js"):
        assert client.get(path, follow_redirects=False).status_code == 404, path
    # Bug submissions share this URL with the former HTML page.
    response = client.get("/bug-reports", follow_redirects=False)
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
    assert set(client.app.openapi()["paths"]["/bug-reports"]) == {"post"}
    assert client.get("/admin/bug-reports").status_code == 401
