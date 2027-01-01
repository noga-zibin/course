"""What a browser sees when it opens an API address (the branded pages in api.py)."""

from game_platform.tests.helpers import Api

BROWSER = {"Accept": "text/html,application/xhtml+xml"}


def _get(api: Api, path: str, **kwargs):
    return api.client.get(path, headers=BROWSER, follow_redirects=False, **kwargs)


def test_a_json_route_opened_in_a_browser_goes_to_the_portal(api: Api) -> None:
    user = api.new_user("alice")
    response = _get(api, f"/users/{user}")
    assert response.status_code == 303 and response.headers["location"] == "/portal"


def test_an_error_opened_in_a_browser_is_a_page(api: Api) -> None:
    response = _get(api, "/games/nope/versions/1")
    assert response.status_code == 404 and "text/html" in response.headers["content-type"]


def test_the_health_check_shows_its_json_in_a_browser(api: Api) -> None:
    response = _get(api, "/health")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["status"] == "ok"


def test_browser_navigation_cannot_open_admin_data_or_api_docs(api: Api) -> None:
    assert _get(api, "/admin/game-input-metrics").status_code == 401
    assert _get(api, "/openapi.json").status_code == 404


def test_raw_in_the_address_keeps_the_json_for_any_route(api: Api) -> None:
    user = api.new_user("alice")
    response = _get(api, f"/users/{user}", params={"raw": "1"})
    assert response.status_code == 200 and response.json()["id"] == user
    missing = _get(api, "/games/nope/versions/1", params={"raw": "1"})
    assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")


def test_fetch_destination_distinguishes_navigation_from_an_api_read(api: Api) -> None:
    user = api.new_user("alice")
    path = f"/users/{user}"
    for destination, status in (("document", 303), ("empty", 200)):
        response = api.client.get(path, headers={"Accept": "*/*", "Sec-Fetch-Dest": destination},
                                  follow_redirects=False)
        assert response.status_code == status
        if destination == "document":
            assert response.headers["location"] == "/portal"
        else:
            assert response.json()["id"] == user
