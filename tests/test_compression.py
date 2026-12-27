"""Response compression and static-file caching.

Responses are gzipped on their way out (clients that ask for it get far
fewer bytes for the big payloads: game lists, match lists, the portal
script), and fingerprinted Portal scripts and static files referenced with a
?v= version may be cached immutably.
Unversioned pages and scripts keep revalidating on every load.
"""

from game_platform.tests.helpers import Api

GZIP = {"Accept-Encoding": "gzip"}
IDENTITY = {"Accept-Encoding": "identity"}


def portal_script(api: Api) -> str:
    # Expo hashes its output; test the actual current build rather than a
    # deleted handwritten entrypoint or a hardcoded hash from another release.
    return api.client.get("/static/app/entry.json").json()["scripts"][0]


def test_json_responses_are_gzipped_when_the_client_asks(api: Api) -> None:
    owner = api.new_user("owner")
    api.new_game(owner=owner)

    plain = api.client.get("/games", headers=IDENTITY)
    zipped = api.client.get("/games", headers=GZIP)
    assert "content-encoding" not in plain.headers
    assert zipped.headers["content-encoding"] == "gzip"
    # The decoded body is the same payload either way.
    assert zipped.json() == plain.json()


def test_no_compression_without_a_gzip_offer(api: Api) -> None:
    response = api.client.get(portal_script(api), headers=IDENTITY)
    assert response.status_code == 200
    assert "content-encoding" not in response.headers


def test_the_portal_script_is_gzipped(api: Api) -> None:
    response = api.client.get(portal_script(api), headers=GZIP)
    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    assert len(response.content) > 10_000  # decoded back to the full script


def test_versioned_static_files_are_cached_immutably(api: Api) -> None:
    response = api.client.get("/static/app/compat.js?v=12345")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_fingerprinted_portal_scripts_are_cached_immutably(api: Api) -> None:
    manifest = api.client.get("/static/app/entry.json").json()
    for url in manifest["scripts"] + manifest["chunks"]:
        response = api.client.get(url)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
        unchanged = api.client.get(url, headers={"If-None-Match": response.headers["etag"]})
        assert unchanged.status_code == 304
        assert unchanged.headers["cache-control"] == response.headers["cache-control"]


def test_missing_fingerprinted_script_can_be_retried(api: Api) -> None:
    response = api.client.get("/static/app/_expo/static/js/web/missing-0123456789abcdef.js")
    assert response.status_code == 404
    assert "immutable" not in response.headers.get("cache-control", "")


def test_unversioned_static_files_still_revalidate(api: Api) -> None:
    response = api.client.get("/static/app/compat.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_the_portal_page_still_revalidates(api: Api) -> None:
    response = api.client.get("/portal")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_the_portal_page_returns_304_when_unchanged(api: Api) -> None:
    first = api.client.get("/static/portal.html")
    assert first.status_code == 200
    etag = first.headers.get("etag")
    assert etag, "portal.html should carry an ETag"
    again = api.client.get("/static/portal.html", headers={"If-None-Match": etag})
    assert (again.status_code, again.content) == (304, b"")
    assert again.headers["etag"] == etag
    # A changed ETag still gets the full page.
    changed = api.client.get(
        "/static/portal.html", headers={"If-None-Match": '"does-not-match"'}
    )
    assert changed.status_code == 200
    assert changed.content == first.content
