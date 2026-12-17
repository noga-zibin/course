"""HTML reporting stays present across routing, caching and streamed responses."""

from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from game_platform.api import create_app


STORAGE = '/static/shared/device-storage.js?v=1'
MARKER = '/static/site-bug-report.js?v=16'


def test_public_pages_and_not_found_have_one_early_reporter():
    client = TestClient(create_app(master_password="fixture-master", admin_google_emails=["admin@example.test"]))
    for path in ("/", "/portal", "/static/privacy.html", "/static/delete-account.html",
                 "/auth/admin-login", "/not-a-page"):
        response = client.get(path, headers={"Accept": "text/html"})
        assert response.status_code in (200, 404), path
        assert response.text.count(STORAGE) == response.text.count(MARKER) == 1, path
        assert response.text.index(STORAGE) < response.text.index(MARKER), path
        assert response.text.index(MARKER) < response.text.index("</head>"), path
    login = client.get("/auth/admin-login")
    assert 'data-admin="true"' in login.text


def test_search_console_verification_serves_exact_public_file():
    client = TestClient(create_app(master_password="fixture-master", admin_google_emails=["admin@example.test"]))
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


def test_google_signin_and_unexpected_server_errors_have_the_icon_too():
    app = create_app(master_password="fixture-master", admin_google_emails=["admin@example.test"])

    @app.get("/crash-test")
    def crash():
        raise RuntimeError("unexpected fixture failure")

    client = TestClient(app, raise_server_exceptions=False)
    redirect = client.get("/console", headers={"Accept": "text/html"}, follow_redirects=False)
    assert redirect.status_code == 303
    assert "www-authenticate" not in redirect.headers
    signin = client.get(redirect.headers["location"])
    assert signin.text.count(MARKER) == 1
    assert 'data-admin="true"' in signin.text
    failure = client.get("/crash-test", headers={"Accept": "text/html"})
    assert failure.status_code == 500
    assert failure.text.count(MARKER) == 1
    assert "unexpected fixture failure" not in failure.text


def test_google_html_gate_does_not_redirect_private_api_automation():
    client = TestClient(create_app(master_password="fixture-master", admin_google_emails=["admin@example.test"]))
    assert client.get("/console", auth=("admin", "fixture-master"),
                      follow_redirects=False).status_code == 303
    queue = client.get("/game-server-bugs", auth=("admin", "fixture-master"),
                       headers={"Accept": "application/json"})
    assert queue.status_code == 404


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
    from types import SimpleNamespace
    from game_platform.api import _catalog_description

    game = SimpleNamespace(name="Current title", hidden_alternative_names=["Former Name", "Earlier (X)"],
                           description="Former Name and Earlier (X). Former Names stay unchanged.")
    assert _catalog_description(game) == "Current title and Current title. Former Names stay unchanged."
