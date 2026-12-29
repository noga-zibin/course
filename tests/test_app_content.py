"""Live content is public data, never a source of privileges or arbitrary file paths."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from game_platform import api as http, app_content, avatars, i18n
from game_platform.tests.helpers import Api


def test_settings_change_without_rebuilding_app_or_exposing_other_documents(monkeypatch):
    api = Api()
    monkeypatch.setattr(app_content, "portal", app_content.portal)
    content = app_content.Content(Mock(), "sample")
    content.apply(SimpleNamespace(id="portal", update_time=1, to_dict=lambda: {
        "menu": ["matches", "games"], "hidden": ["calls"], "showProposal": False,
        "playModes": {"tournament": False, "randomOpponent": False},
        "gamePlayModes": {"tic-tac-toe": {"tournament": True, "communityMatch": False}},
        "categories": [
            {"id": "together", "title": "Together", "titles": {"es": "Juntos"}, "sources": ["board", "cards"]},
            {"id": "popular", "title": "Popular Games", "visible": False},
        ],
    }))
    settings = api.ok("GET", "/storage/capabilities")["portal"]
    assert settings["menu"] == ["matches", "games"] and settings["hidden"] == ["calls"]
    assert not settings["showProposal"]
    assert settings["playModes"] == {"tournament": False, "randomOpponent": False}
    assert settings["gamePlayModes"] == {"tic-tac-toe": {"tournament": True, "communityMatch": False}}
    assert api.ok("GET", "/v2/games/carousels") == [
        {"id": "together", "title": "Together", "titles": {"es": "Juntos"}, "custom": True, "has_games": False}]
    assert api.ok("GET", "/v2/games/carousels/together")["items"] == []
    assert api.client.get("/me/feedback-approvals").status_code == 401
    for bad in [{"menu": ["https://outside.invalid"]}, {"hidden": ["store", "store"]},
                {"carouselPageSize": 10000}, {"private": "not public"}, {"categories": []},
                {"playModes": {"invalid": False}}, {"playModes": {"tournament": "false"}},
                {"gamePlayModes": {"not/a/code": {"communityMatch": False}}}]:
        with pytest.raises(ValueError):
            content.apply(SimpleNamespace(id="portal", update_time=2, to_dict=lambda: bad))
        assert api.ok("GET", "/storage/capabilities")["portal"] == settings


def test_catalog_edits_reach_existing_clients_and_keep_error_identity(monkeypatch):
    api = Api()
    monkeypatch.setattr(i18n, "_live", {})
    old = api.client.get("/i18n/en")
    content = app_content.Content(Mock(), "sample")
    try:
        content.apply(SimpleNamespace(id="locale-en", update_time=1, to_dict=lambda: {
            "messages": {"ui.action.save": "Keep", "error.game_not_found": "Could not find the game"},
            "copy": {"Chats": "Messages"},
        }), Mock())
        updated = api.client.get("/i18n/en", headers={"If-None-Match": old.headers["etag"]})
        assert updated.status_code == 200
        assert updated.json()["messages"]["ui.action.save"] == "Keep"
        assert api.ok("GET", "/i18n/bundle/en")["catalog"]["interface_copy"] == {"Chats": "Messages"}
        assert i18n.localize_error("game not found", "en") == ("Could not find the game", "game_not_found", {})
        with pytest.raises(ValueError):
            i18n.set_catalog("en", {"ui.match.won": "Lost parameter"}, {"Chats": "Bad"})
        assert i18n.interface_copy("en")["Chats"] == "Messages"
    finally:
        http._catalog_payload.cache_clear()


def test_firestore_avatar_add_replace_disable_and_preserve_owned_picture(monkeypatch):
    api = Api()
    owner = api.new_user("Owner", tokens=150)
    monkeypatch.setattr(avatars, "current", avatars.current)
    assets = Path(__file__).parents[1] / "static"
    blobs = Mock()
    versions = {}
    def picture(size):
        raw = (assets / f"portal-icon-{size}.png").read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        versions[digest + "-0"] = {"png": raw}
        return {"size": len(raw), "sha256": digest}
    blobs.document.side_effect = lambda key: SimpleNamespace(get=lambda: SimpleNamespace(to_dict=lambda: versions[key]))
    asset = picture(192)
    initial = [{key: row[key] for key in ("id", "kind", "file")} for row in avatars._CATALOG]
    for item in json.loads((assets / "avatars/shop/catalog.json").read_text()):
        initial.append({**{key: item[key] for key in ("id", "name", "price", "rarity")},
                        "kind": "shop", "file": "shop/" + item["file"]})
    rows = [{**row, **asset} for row in initial]
    rows.extend([dict(asset, id="test-free", kind="user", file="users/test-free.png"),
                 dict(asset, id="avatar-test", kind="shop", file="shop/test.png",
                      name="Sample", price=70, rarity="Rare")])
    avatars.configure(rows, blobs)
    path = "/static/avatars/shop/test.png"
    assert api.client.get("/static/avatars/shop/missing.png").status_code == 404
    assert api.client.head(path).headers["content-length"] == str(asset["size"])
    blobs.document.assert_not_called()
    first = api.client.get(path)
    assert first.content == (assets / "portal-icon-192.png").read_bytes()
    assert api.client.get(path, headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    assert api.ok("POST", "/me/avatar", as_user=owner, json={"picture_url": "/static/avatars/users/test-free.png"})
    assert api.request("PATCH", f"/users/{owner}", as_user=owner,
                       json={"picture_url": avatars.STORE_AVATARS[0]}).status_code == 409
    assert api.request("PATCH", f"/users/{owner}", as_user=owner, json={"picture_url": path}).status_code == 400
    api.ok("POST", "/users/me/cosmetics/avatar-test", as_user=owner)
    api.ok("PUT", "/users/me/equipped/avatar-test", as_user=owner)
    assert api.ok("GET", "/users/me/store", as_user=owner)["token_balance"] == 80
    rows[-1].update(picture(512), enabled=False)
    avatars.configure(rows, blobs)
    assert api.ok("GET", f"/users/{owner}")["picture_url"] == path
    assert api.client.get(path, headers={"If-None-Match": first.headers["etag"]}).content == (
        assets / "portal-icon-512.png").read_bytes()
    assert all(row["id"] != "avatar-test" for row in api.ok("GET", "/store/cosmetics"))
    other = api.new_user("Other", tokens=100)
    assert api.request("POST", "/users/me/cosmetics/avatar-test", as_user=other).status_code == 409
    with pytest.raises(ValueError):
        avatars.configure(rows[:-1], blobs)


def test_native_hides_rewarded_tournaments_even_with_game_overrides(monkeypatch):
    api = Api()
    monkeypatch.setattr(app_content, "portal", app_content.Portal(
        playModes={"tournament": True},
        gamePlayModes={"tic-tac-toe": {"tournament": True, "communityMatch": False}},
    ))
    for headers in ({"X-Portal-Platform": "ios"}, {"X-Portal-Platform": "android"},
                    {"User-Agent": "okhttp/4"}, {"User-Agent": "BuildPlay CFNetwork/1"}):
        native = api.client.get("/storage/capabilities", headers=headers).json()["portal"]
        assert native["playModes"]["tournament"] is False
        assert native["gamePlayModes"]["tic-tac-toe"] == {"communityMatch": False}
    web = api.client.get("/storage/capabilities", headers={"X-Portal-Platform": "web"}).json()["portal"]
    assert web["playModes"]["tournament"] is True and web["gamePlayModes"]["tic-tac-toe"]["tournament"]
