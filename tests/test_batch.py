"""GET /batch — one call that runs several GETs and returns each status and body.

The portal's refresh fires a burst of GETs at once (user, games, matches, open
matches); batching them into a single call cuts the request count. A failing
sub-request reports its own status and never fails the whole batch."""

import asyncio
import json

import pytest
from starlette.requests import Request

from game_platform.api import _dispatch_batch_item
from game_platform.refresh_versions import BatchVersions

from game_platform.tests.helpers import Api


def _batch(api: Api, items, as_user=None):
    return api.request(
        "GET", "/batch", as_user=as_user, params={"requests": json.dumps(items)}
    )


def test_batch_runs_several_gets_and_returns_them_in_order(api: Api) -> None:
    alice = api.new_user("Alice")
    api.new_game(owner=alice)
    response = _batch(
        api,
        [
            {"method": "GET", "path": "/games"},
            {"method": "GET", "path": f"/users/{alice}"},
            f"/games/popular?limit=1",
        ],
        as_user=alice,
    )
    assert response.status_code == 200
    results = response.json()
    assert [result["status"] for result in results] == [200, 200, 200]
    assert len(results[0]["body"]) == 1
    assert results[1]["body"]["display_name"] == "Alice"
    assert results[2]["body"] == []


def test_batch_keeps_a_failing_sub_request_from_failing_the_batch(api: Api) -> None:
    alice = api.new_user("Alice")
    response = _batch(
        api,
        [
            {"method": "GET", "path": "/games"},
            {"method": "GET", "path": "/games/no-such-game"},
            {"method": "GET", "path": f"/users/{alice}"},
        ],
        as_user=alice,
    )
    assert response.status_code == 200
    results = response.json()
    assert [result["status"] for result in results] == [200, 404, 200]
    assert "detail" in results[1]["body"]


def test_batch_rejects_non_get_and_nested_batch_per_item(api: Api) -> None:
    alice = api.new_user("Alice")
    response = _batch(
        api,
        [
            {"method": "POST", "path": "/games"},
            {"method": "GET", "path": "/batch?requests=[]"},
            {"method": "GET", "path": "/games"},
        ],
        as_user=alice,
    )
    assert response.status_code == 200
    results = response.json()
    assert [result["status"] for result in results] == [400, 400, 200]


def test_batch_rejects_invalid_json_and_too_many_requests(api: Api) -> None:
    alice = api.new_user("Alice")
    response = api.request(
        "GET", "/batch", as_user=alice, params={"requests": "not-json"}
    )
    assert response.status_code == 400
    response = _batch(
        api, [{"method": "GET", "path": "/games"}] * 51, as_user=alice
    )
    assert response.status_code == 400
    response = _batch(api, [], as_user=alice)
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"", None),
        (b"null", None),
        (b"true", True),
        (b"23", 23),
        (b"1.25", 1.25),
        (b'"hello"', "hello"),
        (b'{"integer":9007199254740993,"zero":-0.0,"boundary":2.2250738585072014e-308}',
         {"integer": 9007199254740993, "zero": -0.0, "boundary": 2.2250738585072014e-308}),
        (b'[1,false,{"items":[null,"caf\\u00e9"]}]', [1, False, {"items": [None, "café"]}]),
        ('{"labels":["⚄","日本語"],"count":2}'.encode(), {"labels": ["⚄", "日本語"], "count": 2}),
        (b'\xef\xbb\xbf{"count":2}', {"count": 2}),
        ('{"count":2}'.encode("utf-16"), {"count": 2}),
        (b"<html>hello</html>", "<html>hello</html>"),
        (b'null,"status":201', 'null,"status":201'),
        (b'{"incomplete":', '{"incomplete":'),
    ],
)
def test_batch_preserves_json_values_text_fallback_and_status(raw, expected):
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 202, "headers": []})
        middle = len(raw) // 2
        await send({"type": "http.response.body", "body": raw[:middle], "more_body": True})
        await send({"type": "http.response.body", "body": raw[middle:]})

    request = Request({
        "type": "http", "http_version": "1.1", "method": "GET", "scheme": "http",
        "path": "/batch", "query_string": b"", "headers": [],
        "server": ("localhost", 80), "app": app,
    })
    result = asyncio.run(_dispatch_batch_item(
        request, "/matches/fixture", [4096], BatchVersions(request, 1), 0,
    ))

    assert result.status == 202
    assert result.body == expected
    # Equality alone misses nested int/float differences and signed zero.
    assert json.dumps(result.body) == json.dumps(expected)
