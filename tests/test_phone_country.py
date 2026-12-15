"""Older clients can still fall back to the phone country picker."""

from fastapi.testclient import TestClient

from game_platform.api import create_app


def test_legacy_phone_region_returns_no_suggestion():
    with TestClient(create_app(), client=("8.8.8.8", 12345)) as client:
        response = client.get("/auth/phone/region", headers={
            "Accept-Language": "en-US",
            "X-Forwarded-For": "1.1.1.1",
        })
    assert response.status_code == 200
    assert response.json() == {"country": None}
    assert response.headers["Cache-Control"] == "private, no-store"
