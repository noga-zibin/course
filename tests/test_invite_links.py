"""Public URL entry points and verified native domain associations."""

import base64
import re
from unittest.mock import patch

from fastapi import FastAPI

from game_platform import match_board_preview
from game_platform.tests.helpers import Api


def test_short_invite_opens_shared_application_without_a_redirect(api: Api):
    response = api.request("GET", "/match/wxyz")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'id="root"' in response.text
    assert '<meta property="og:title" content="Match link on BuildPlay">' in response.text
    assert response.history == []
    for invalid in ("WXYZ", "abc-de", "1234"):
        assert api.request("GET", f"/match/{invalid}").status_code == 404
    assert api.client.get("/match/wxyz/preview.jpg").status_code == 404


def test_community_link_uses_game_code_and_keeps_the_player_count(api: Api):
    with patch.object(api.platform, "_new_id", return_value="alice"):
        owner = api.new_user("Community player")
    with patch.object(api.platform, "_new_id", return_value="community-fixture-b"):
        game = api.create_game({
            "name": "Community Example", "code": "<div>Example</div>", "allowed_player_counts": [2, 3],
        }, owner)["id"]
    path = "/community/community-example"
    response = api.client.get(path)
    assert response.status_code == 200
    assert response.history == []
    assert '<meta property="og:title" content="Community Example Community Match on BuildPlay">' in response.text
    assert "shared 2-player game" in response.text
    assert api.client.head(path + "/3").status_code == 200
    assert api.client.get(path + "/4").status_code == 404
    game_path = "/game/community-example"
    assert api.client.get(game_path).status_code == 200
    assert api.ok("GET", "/games/by-code/community-example")["id"] == game
    assert f'href="https://buildplay.fun{game_path}"' in api.client.get("/game-index").text
    assert api.platform._store.list_all_matches() == []

    join = "/matches/community/community-example"
    duo = api.ok("POST", join, as_user=owner)
    trio = api.ok("POST", join, as_user=owner, params={"player_count": "3"})
    assert duo["game_id"] == trio["game_id"] == game
    assert duo["target_player_count"] == 2 and trio["target_player_count"] == 3
    assert duo["id"] != trio["id"]
    assert api.ok("POST", join, as_user=owner)["id"] == duo["id"]

    api.platform.update_game(game_id=game, name="Renamed Community Game")
    assert api.ok("GET", f"/games/{game}")["game_code"] == "community-example"
    assert api.ok("GET", "/games/by-code/community-example")["name"] == "Renamed Community Game"
    assert api.client.get("/games/by-code/renamed-community-game").status_code == 404
    assert api.client.get("/community/renamed-community-game").status_code == 404
    assert api.ok("POST", join, as_user=owner)["id"] == duo["id"]
    assert duo["community_player_index"] == duo["turn_of_player_indices"][0]
    ended = api.ok("POST", f"/matches/{duo['id']}/moves", as_user=owner, json={
        "expected_move_count": 0, "move": {"turn_indices": None},
    })
    assert ended["status"] == "over"
    next_duo = api.ok("POST", join, as_user=owner)
    assert next_duo["id"] != duo["id"]
    assert next_duo["community_player_index"] == duo["community_player_index"]
    assert api.ok("POST", join, as_user=owner, params={"player_count": "3"})["id"] == trio["id"]

    with patch.object(api.platform, "_new_id", return_value="community-fixture-a"):
        api.create_game({
            "name": "Another Community Example", "code": "<div>Example</div>", "allowed_player_counts": [2],
        }, owner)
    other_game = api.ok("POST", "/matches/community/another-community-example", as_user=owner)
    assert other_game["community_player_index"] != duo["community_player_index"]


def test_chat_link_includes_public_preview_in_the_portal_html(api: Api):
    guest = api.ok("POST", "/users", json={"display_name": 'Yoav "Y" & <Friends>'})
    base_url = "https://play.example.com"
    api.client.app.state.public_base_url = base_url + "/"
    path = f"/user/{guest['user_code']}"
    response = api.client.get(path + "?lang=en", headers={"User-Agent": "WhatsApp/2.26.1"})
    assert response.status_code == 200
    assert response.history == []
    assert response.headers["cache-control"] == "no-store"
    head = response.text.split("</head>", 1)[0]
    assert ('<meta property="og:title" '
            'content="Yoav &quot;Y&quot; &amp; &lt;Friends&gt; invites you to chat on BuildPlay">') in head
    assert f'<meta property="og:url" content="{base_url}{path}">' in head
    assert f'<meta property="og:image" content="{base_url}/static/portal-icon-512.png">' in head
    assert 'id="root"' in response.text


def test_match_link_previews_joining_and_watching_without_recording_invite_views(api: Api, monkeypatch):
    owner = api.new_user("Yoav Zibin")
    game_id = api.new_game(owner=owner, allowed_player_counts=(2,))
    match = api.ok("POST", "/matches", as_user=owner, json={"game_id": game_id})
    token = match["invite_code"]
    path = f"/match/{token}"
    store = api.platform._store
    invite = store.get_invite(token)
    response = api.client.get(path, headers={"User-Agent": "WhatsApp/2.26.1"})
    assert response.status_code == 200
    assert ('<meta property="og:title" '
            'content="Yoav Zibin invites you to play Amber on BuildPlay">') in response.text
    assert '<meta property="og:description" content="Open BuildPlay to join this match.">' in response.text
    assert "/static/portal-icon-512.png" in response.text
    assert api.client.get(path + "/preview.jpg").status_code == 404
    assert store.get_invite(token) == invite

    other = api.new_user("Another player")
    api.ok("POST", f"/matches/{match['id']}/join", as_user=other)
    response = api.client.get(path)
    assert response.status_code == 200
    assert '<meta property="og:title" content="Watch Amber on BuildPlay">' in response.text
    image_tag = re.search(r'og:image" content="http://testserver([^"]+)', response.text)
    assert image_tag is not None
    image_path = image_tag[1]
    assert image_path.startswith(path + "/preview.jpg?v=")
    assert '<meta property="og:image:type" content="image/jpeg">' in response.text
    assert '<meta property="og:image:width" content="1200">' in response.text
    assert '<meta property="og:image:height" content="630">' in response.text
    assert 'id="root"' in response.text
    jpeg = b"\xff\xd8preview\xff\xd9"
    app = api.client.app
    assert isinstance(app, FastAPI)
    rate = app.state.game_validation_rate
    with patch.object(match_board_preview, "render_scenes", return_value=[
        {"jpeg": base64.b64encode(jpeg).decode("ascii")},
    ]) as render:
        with patch.object(rate, "cpu_pressure", return_value=True):
            for method in ("GET", "HEAD"):
                fallback = api.client.request(method, image_path, follow_redirects=False)
                assert fallback.status_code == 307
                assert fallback.headers["location"] == "/static/portal-icon-512.png"
                assert fallback.headers["cache-control"] == "no-store"
            assert api.client.get(image_path).headers["content-type"] == "image/png"
            render.assert_not_called()
        image = api.client.get(image_path)
        with patch.object(rate, "cpu_pressure", return_value=True):
            assert api.client.get(image_path).content == jpeg
        render.assert_called_once()
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content == jpeg
    head = api.client.head(image_path)
    assert head.status_code == 200
    assert head.content == b""
    assert int(head.headers["content-length"]) == len(jpeg)
    assert store.get_invite(token) == invite

    def renderer_unavailable(*_):
        raise match_board_preview.BoardPreviewUnavailable

    monkeypatch.setattr(match_board_preview, "board_image", renderer_unavailable)
    for method in ("GET", "HEAD"):
        fallback = api.client.request(method, image_path, follow_redirects=False)
        assert fallback.status_code == 307
        assert fallback.headers["location"] == "/static/portal-icon-512.png"
        assert fallback.headers["cache-control"] == "no-store"
    assert api.client.get(image_path).headers["content-type"] == "image/png"


def test_game_link_opens_the_portal_without_a_redirect(api: Api):
    response = api.request("GET", "/game/bundled-tictactoe")
    assert response.status_code == 200
    assert 'id="root"' in response.text
    assert response.history == []


def test_stable_match_link_opens_the_portal_without_a_redirect(api: Api):
    response = api.request("GET", "/match/abcdef")
    assert response.status_code == 200
    assert 'id="root"' in response.text
    assert response.history == []


def test_legacy_invitation_paths_keep_the_original_url(api: Api):
    for prefix in ("/i/", "/invite/"):
        response = api.request("GET", prefix + "legacy-token")
        assert response.status_code == 200
        assert 'id="root"' in response.text
        assert response.history == []
        assert api.request("GET", prefix + "invalid.token").status_code == 404


def test_invite_management_and_qr_pages_are_removed(api: Api):
    assert api.request("GET", "/invites").status_code == 404
    assert api.request("GET", "/invites/wxyz/qr.svg").status_code == 404


def test_domain_associations_are_public_json_with_current_signed_apps(api: Api):
    headers = {"Accept": "text/html"}
    apple = api.request("GET", "/.well-known/apple-app-site-association", headers=headers)
    android = api.request("GET", "/.well-known/assetlinks.json", headers=headers)
    for response in (apple, android):
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert response.history == []
    details = apple.json()["applinks"]["details"]
    assert len(details) == 1
    assert details[0]["appIDs"] == ["3B24UCE5E7.fun.buildplay.sample"]
    exclusion, *routes = details[0]["components"]
    assert exclusion == {"#": "app-login=*", "exclude": True}
    assert {route["/"] for route in routes} == {
        "/", "/portal", "/portal/", "/static/portal.html", "/match/*", "/puzzle/*", "/game/*", "/user/*",
        "/i/*", "/invite/*", "/static/welcome.html", "/static/app/", "/static/app/index.html",
        "/static/privacy.html", "/static/delete-account.html",
        *(name + suffix for name in ("/privacy", "/support", "/delete-account", "/game-index",
                                     "/terms", "/child-safety") for suffix in ("", "/")),
    }
    assert {entry["target"]["package_name"] for entry in android.json()} == {"fun.buildplay", "fun.buildplay.debug"}
    for entry in android.json():
        assert entry["relation"] == ["delegate_permission/common.handle_all_urls"]
        assert all(re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", value)
                   for value in entry["target"]["sha256_cert_fingerprints"])
