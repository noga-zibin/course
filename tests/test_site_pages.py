"""HTML reporting stays present across routing, caching and streamed responses."""

from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from game_platform.api import create_app


STORAGE = '/static/shared/device-storage.js?v=1'
MARKER = '/static/site-bug-report.js?v=26'


def test_public_pages_and_not_found_have_one_early_reporter():
    client = TestClient(create_app())
    for path in ("/", "/portal", "/static/privacy.html", "/static/delete-account.html",
                 "/not-a-page"):
        response = client.get(path, headers={"Accept": "text/html"})
        assert response.status_code in (200, 404), path
        assert response.text.count(STORAGE) == response.text.count(MARKER) == 1, path
        assert response.text.index(STORAGE) < response.text.index(MARKER), path
        assert response.text.index(MARKER) < response.text.index("</head>"), path


def test_search_console_verification_serves_exact_public_file():
    client = TestClient(create_app())
    response = client.get("/google0a476c9d4d6a02ef.html", follow_redirects=False)
    assert response.status_code == 200
    assert response.content == b"google-site-verification: google0a476c9d4d6a02ef.html"


def test_html_etags_describe_the_injected_document_and_revalidate():
    client = TestClient(create_app())
    first = client.get("/portal")
    assert first.status_code == 200 and MARKER in first.text
    assert first.headers["etag"].startswith('"site-reporting-')
    cached = client.get("/portal", headers={"If-None-Match": first.headers["etag"]})
    assert cached.status_code == 304 and cached.content == b""
    assert cached.headers["etag"] == first.headers["etag"]
    stale = client.get("/portal", headers={"If-None-Match": '"old-original-file-etag"'})
    assert stale.status_code == 200 and MARKER in stale.text
    head = client.head("/static/app/index.html")
    assert head.status_code == 200 and head.content == b""
    assert head.headers["etag"] == first.headers["etag"]


def test_stream_boundaries_and_compression_do_not_corrupt_html_or_json():
    app = create_app()

    @app.get("/streamed-page")
    def streamed():
        return StreamingResponse(iter([b"<!doctype html><ht", b"ml><hea", b"d>",
                                       b"</head><body>" + b"visible text " * 200,
                                       b"</body></html>"]), media_type="text/html")

    client = TestClient(app)
    response = client.get("/streamed-page", headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"
    assert response.text.count(MARKER) == 1
    assert "</body></html>" in response.text
    assert "visible text " * 200 in response.text
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["status"] == "ok"
    assert MARKER not in health.text


def test_unexpected_server_errors_have_the_icon_too():
    app = create_app()

    @app.get("/crash-test")
    def crash():
        raise RuntimeError("unexpected fixture failure")

    client = TestClient(app, raise_server_exceptions=False)
    failure = client.get("/crash-test", headers={"Accept": "text/html"})
    assert failure.status_code == 500
    assert failure.text.count(MARKER) == 1
    assert "unexpected fixture failure" not in failure.text


def test_player_resources_are_public_localized_and_linked():
    client = TestClient(create_app())
    for path in ("/support", "/terms", "/child-safety", "/game-index"):
        response = client.get(path, headers={"Accept": "text/html"}, follow_redirects=False)
        assert response.status_code == 200
        assert 'href="/privacy?' in response.text and 'href="/delete-account?' in response.text
        assert "ui.public." not in response.text
        if path != "/game-index":
            assert 'mailto:admin@buildplay.fun' in response.text
    safety = client.get("/child-safety?lang=ar")
    assert safety.headers["content-language"] == "ar"
    assert 'dir="rtl"' in safety.text and "سلامة الأطفال" in safety.text


def test_game_directory_keeps_hidden_search_terms_out_of_display_copy():
    from datetime import datetime, timezone
    from game_platform.game_catalog import public_game_text
    from game_platform.models import Game, GameRules

    now = datetime.now(timezone.utc)
    game = Game(id="sample", version=1, name="Current title",
                rules=GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False, allows_join_mid_match=False),
                code="", created_at=now, updated_at=now,
                hidden_alternative_names=("Former Name", "Earlier (X)"),
                description="Former Name and Earlier (X). Former Names stay unchanged.")
    assert public_game_text(game, game.description) == "Current title and Current title. Former Names stay unchanged."
