"""The phone region comes from the connection and is never cacheable."""
from fastapi.testclient import TestClient

from game_platform.api import create_app


class CountryDatabase:
    def __init__(self):
        self.addresses = []

    def get(self, address):
        self.addresses.append(str(address))
        return {"country": {"iso_code": "GB"}}


def test_phone_region_ignores_language_and_caller_headers():
    database = CountryDatabase()
    app = create_app(phone_country_database=database)
    with TestClient(app, client=("8.8.8.8", 12345)) as client:
        response = client.get("/auth/phone/region", headers={
            "Accept-Language": "en-US",
            "X-Forwarded-For": "1.1.1.1",
        })
    assert response.json() == {"country": "GB"}
    assert response.headers["Cache-Control"] == "private, no-store"
    assert database.addresses == ["8.8.8.8"]


def test_phone_region_returns_no_guess_for_private_connections():
    database = CountryDatabase()
    app = create_app(phone_country_database=database)
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get("/auth/phone/region", headers={"Accept-Language": "en-US"})
    assert response.json() == {"country": None}
    assert database.addresses == []
