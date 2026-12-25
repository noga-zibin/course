"""Public URL entry points and verified native domain associations."""

import re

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
    monkeypatch.setattr(match_board_preview, "board_image", lambda *_: jpeg)
    image = api.client.get(image_path)
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content == jpeg
    head = api.client.head(image_path)
    assert head.status_code == 200
    assert head.content == b""
    assert int(head.headers["content-length"]) == len(jpeg)
    assert store.get_invite(token) == invite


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
        "/", "/portal", "/portal/", "/static/portal.html", "/match/*", "/game/*", "/user/*",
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
