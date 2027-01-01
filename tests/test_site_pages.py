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


def test_sitemap_tracks_public_games_and_canonical_links(api):
    from xml.etree import ElementTree

    base = "https://play.example.org"
    api.client.app.state.public_base_url = base + "/"
    owner = api.new_user("Player")
    game = api.new_game(owner=owner, allowed_player_counts=(2, 3, 4))
    path = "/game/amber"
    tournament = "/tournament/amber"
    community = "/community/amber"
    api.create_game({"name": "Solo", "code": "fixture", "allowed_player_counts": [1]}, owner)
    api.create_game({"name": "Local", "code": "fixture", "allowed_player_counts": [2],
                     "supported_match_kinds": ["pass_and_play"]}, owner)
    robots = api.client.get("/robots.txt")
    assert robots.headers["content-type"].startswith("text/plain")
    assert "Allow: /" in robots.text and f"Sitemap: {base}/sitemap.xml" in robots.text

    def urls():
        response = api.client.get("/sitemap.xml", headers={"Accept": "text/html"})
        assert response.headers["content-type"].startswith("application/xml")
        root = ElementTree.fromstring(response.content)
        return [node.text or "" for node in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]

    assert sorted(urls()) == sorted(base + page for page in (
        "/", "/game-index", "/clubs", "/terms", "/privacy", "/child-safety", "/support", "/delete-account",
        path, tournament, "/game/solo", "/game/local",
        community, community + "/3", community + "/4", "/community/solo"))
    clubs = api.client.get("/clubs?utm_source=example")
    assert f'<link rel="canonical" href="{base}/clubs">' in clubs.text
    assert "x-robots-tag" not in clubs.headers
    assert api.client.get("/clubs/example").headers["x-robots-tag"] == "noindex"
    for alias, canonical in [("", ""), ("/2", ""), ("/3", "/3")]:
        table = api.client.get(community + alias + "?utm_source=example")
        assert table.status_code == 200 and "x-robots-tag" not in table.headers
        assert f'<link rel="canonical" href="{base}{community}{canonical}">' in table.text
        assert f'<meta property="og:url" content="{base}{community}{canonical}">' in table.text
    assert api.platform._store.list_all_matches() == []
    event = api.client.get(tournament + "?tier=regular&utm_source=example")
    assert event.status_code == 200 and "x-robots-tag" not in event.headers
    assert f'<link rel="canonical" href="{base}{tournament}">' in event.text
    assert f'<meta property="og:url" content="{base}{tournament}">' in event.text
    assert "<title>Amber Tournament on BuildPlay</title>" in event.text
    assert f'href="{base}{path}"' in api.client.get("/game-index").text
    redirect = api.client.get(f"/game/{game}?campaign=visit", follow_redirects=False)
    assert redirect.status_code == 308 and redirect.headers["location"] == path + "?campaign=visit"
    for url in ["/robots.txt", "/sitemap.xml", *(link.removeprefix(base) for link in urls())]:
        assert api.client.head(url).status_code == 200
    for url in ["/portal", "/user/abcd", "/invite/example", "/match/abcd", f"/games/{game}"]:
        assert api.client.get(url).headers["x-robots-tag"] == "noindex"
    assert api.client.get("/game/does-not-exist").status_code == 404
    api.platform.unpublish_game(game_id=game)
    assert all(not link.startswith(base + community) for link in urls())
    assert {base + path, base + tournament}.isdisjoint(urls())
    for url in [path, "/game/" + game]:
        assert api.client.get(url).status_code == 404


def test_large_sitemap_links_to_non_overlapping_parts(api, monkeypatch):
    from xml.etree import ElementTree
    from game_platform import public_pages

    def locations(path):
        root = ElementTree.fromstring(api.client.get(path).content)
        return [node.text for node in root.findall(".//{*}loc")]

    api.new_game(owner=api.new_user("Player"))
    expected = locations("/sitemap.xml")
    monkeypatch.setattr(public_pages, "_SITEMAP_LIMIT", 5)
    parts = locations("/sitemap.xml")
    assert len(parts) == (len(expected) + 4) // 5
    assert [url for part in parts for url in locations(part)] == expected
    assert api.client.get("/sitemap-0.xml").status_code == 404
    assert api.client.get(f"/sitemap-{len(parts) + 1}.xml").status_code == 404


def test_game_page_includes_safe_visible_content_and_translated_alternates(api):
    import json
    import re
    from dataclasses import replace
    from unittest.mock import patch

    game_id = api.new_game(owner=api.new_user("Player"), allowed_player_counts=(2, 4))
    original = api.platform.get_game(game_id)
    game = replace(original, description='Former Name & </script><script>alert(1)</script>',
                   hidden_alternative_names=("Former Name",), import_package={
                       "declarative_ui": {}, "rules_text": "Capture the <flag> in Former Name.",
                       "translations": {"es": {"display_name": "Ejemplo", "short_description": "Dos equipos.",
                                               "game_logic_rules": "Captura la bandera."},
                                        "fr": {"display_name": "Exemple", "short_description": "Deux équipes.",
                                               "game_logic_rules": "  "}},
                       "private": "must-never-be-output",
                   })
    with patch.object(api.platform, "list_games", return_value=[game]):
        sitemap = api.client.get("/sitemap.xml").text
    assert sitemap.count("?lang=") == 1
    assert "<loc>https://buildplay.fun/game/amber?lang=es</loc>" in sitemap
    with patch.object(api.platform, "get_game", return_value=game):
        page = api.client.get("/game/amber?utm_source=example")
        spanish = api.client.get("/game/amber?lang=es-MX")
    assert page.status_code == 200 and "x-robots-tag" not in page.headers
    assert page.text.count("<title>") == 1 and "<title>Play Amber Online | BuildPlay</title>" in page.text
    assert '<link rel="canonical" href="https://buildplay.fun/game/amber">' in page.text
    assert '<h1>Amber</h1>' in page.text and 'id="root"' in page.text
    assert "Players · 2, 4" in page.text and "Capture the &lt;flag&gt; in Amber." in page.text
    for private in ["Former Name", "must-never-be-output", "<script>alert(1)", "utm_source"]:
        assert private not in page.text
    data = re.search(r'<script type="application/ld\+json">(.*?)</script>', page.text)
    assert data and json.loads(data.group(1))["description"].startswith("Amber & </script>")
    assert 'hreflang="es" href="https://buildplay.fun/game/amber?lang=es"' in page.text
    assert '<link rel="canonical" href="https://buildplay.fun/game/amber?lang=es">' in spanish.text
    assert spanish.headers["content-language"] == "es" and "<h1>Ejemplo</h1>" in spanish.text
    assert "Captura la bandera." in spanish.text
