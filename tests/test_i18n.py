"""Languages: catalogs, negotiation, localized errors, the /i18n API and user locale."""

import ast
import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from game_platform import i18n
from game_platform.api import create_app
from game_platform.store import InMemoryStore
from game_platform.tests.helpers import Api

PLACEHOLDER = re.compile(r"\{(\w+)\}")
PACKAGE_DIR = Path(__file__).parent.parent


def _catalog(code: str) -> dict[str, str]:
    return json.loads((i18n.LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))


def _get(api: Api, path: str, **headers: str):
    return api.client.get(path, headers={k.replace("_", "-"): v for k, v in headers.items()})


# Catalogs


def test_every_supported_language_has_a_catalog_and_nothing_else_does() -> None:
    files = {path.stem for path in i18n.LOCALES_DIR.glob("*.json")}
    assert files == set(i18n.LOCALE_CODES)


@pytest.mark.parametrize("code", i18n.LOCALE_CODES)
def test_a_catalog_has_exactly_the_english_keys_and_placeholders(code: str) -> None:
    english, catalog = _catalog("en"), _catalog(code)
    assert set(catalog) == set(english), (
        f"missing: {sorted(set(english) - set(catalog))}, "
        f"extra: {sorted(set(catalog) - set(english))}"
    )
    for key, text in catalog.items():
        assert text.strip(), f"{code}:{key} is empty"
        assert set(PLACEHOLDER.findall(text)) == set(
            PLACEHOLDER.findall(english[key])
        ), f"{code}:{key} has different placeholders than English"


def test_only_arabic_is_right_to_left() -> None:
    assert {l.code for l in i18n.LOCALES if l.direction == "rtl"} == {"ar"}


def _error_messages_in_the_code() -> list[tuple[str, int, str]]:
    """Every literal message of an error that reaches API clients, with placeholders
    for f-string values."""
    client_errors = {
        "UnauthorizedError",
        "AccountDeletionInProgressError",
        "ForbiddenError",
        "NotFoundError",
        "InvalidRequestError",
        "ConflictError",
    }

    def text_of(node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            return "".join(
                part.value if isinstance(part, ast.Constant) else "0"
                for part in node.values
            )
        return None

    found = []
    for name in ("service.py", "api.py", "account_deletion.py"):
        tree = ast.parse((PACKAGE_DIR / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
                continue
            call = node.exc
            func = getattr(call.func, "id", getattr(call.func, "attr", ""))
            message = None
            if func in client_errors and call.args:
                message = text_of(call.args[0])
            elif func == "HTTPException":
                message = next(
                    (text_of(kw.value) for kw in call.keywords if kw.arg == "detail"),
                    None,
                )
            if message is not None:
                found.append((name, node.lineno, message))
    return found


def test_every_error_message_in_the_code_has_a_catalog_entry() -> None:
    """Add the English error contract and publish translations through Firestore."""
    messages = _error_messages_in_the_code()
    assert len(messages) > 30  # the scan found the errors
    untranslated = [
        f"{name}:{line} {message!r}"
        for name, line, message in messages
        if i18n.localize_error(message, "es")[1] == i18n.UNKNOWN_ERROR_CODE
    ]
    assert untranslated == []


# Negotiation


@pytest.mark.parametrize(
    ("tag", "code"),
    [
        ("es", "es"),
        ("ES", "es"),
        ("es-MX", "es"),
        ("pt_BR", "pt"),
        ("zh-Hant-TW", "zh"),
        ("ar-EG", "ar"),
        ("ja", None),
        ("", None),
        (None, None),
    ],
)
def test_language_tags_map_to_supported_languages(tag: str | None, code: str | None) -> None:
    assert i18n.normalize_locale(tag) == code


def test_accept_language_is_ordered_by_quality() -> None:
    assert i18n.parse_accept_language("fr;q=0.5, de, en;q=0.8, *;q=0.1, xx;q=0") == [
        "de",
        "en",
        "fr",
    ]
    assert i18n.parse_accept_language(None) == []
    assert i18n.parse_accept_language("de;q=oops") == []


def test_the_response_language_prefers_explicit_then_saved_then_accept_language() -> None:
    def pick(**kwargs: str) -> str:
        return i18n.negotiate(**kwargs)

    assert pick(explicit="fr", saved="de", accept_language="es") == "fr"
    assert pick(explicit="xx", saved="de", accept_language="es") == "de"
    assert pick(saved="", accept_language="ja, pt-BR;q=0.7") == "pt"
    assert pick(accept_language="ja") == "en"
    assert pick() == "en"


# Translating


def test_translate_fills_placeholders_and_falls_back_to_english() -> None:
    assert i18n.translate("ui.match.player_n", "de", number=3) == "Spieler 3"
    assert i18n.translate("ui.match.player_n", "en", number=3) == "Player 3"
    assert i18n.translate("no.such.key", "fr") == "no.such.key"
    assert i18n.translate("ui.match.won", "es") == "{name} ganó"


def test_errors_are_translated_by_matching_their_english_text() -> None:
    assert i18n.localize_error("game not found", "es") == (
        "juego no encontrado",
        "game_not_found",
        {},
    )
    text, code, params = i18n.localize_error("expected 5 moves but the match has 2", "de")
    assert (text, code, params) == (
        "5 Züge erwartet, aber die Partie hat 2",
        "expected_moves",
        {"expected": "5", "actual": "2"},
    )
    # English is never rewritten, and unknown messages keep their text.
    assert i18n.localize_error("game not found", "en")[0] == "game not found"
    assert i18n.localize_error("something new", "fr") == (
        "something new",
        i18n.UNKNOWN_ERROR_CODE,
        {},
    )


# The /i18n API


def test_the_supported_languages_are_listed(api: Api) -> None:
    body = api.ok("GET", "/i18n/locales")
    assert body["default"] == "en"
    assert [locale["code"] for locale in body["locales"]] == list(i18n.LOCALE_CODES)
    arabic = next(locale for locale in body["locales"] if locale["code"] == "ar")
    assert arabic == {
        "code": "ar",
        "name": "العربية",
        "english_name": "Arabic",
        "direction": "rtl",
    }


def test_a_catalog_has_every_text_in_one_language(api: Api) -> None:
    body = api.ok("GET", "/i18n/es")
    assert (body["locale"], body["direction"]) == ("es", "ltr")
    assert body["messages"]["ui.action.save"] == "Guardar"
    assert set(body["messages"]) == set(_catalog("en"))
    assert api.ok("GET", "/i18n/ar")["direction"] == "rtl"


def test_a_catalog_can_be_limited_to_a_prefix(api: Api) -> None:
    messages = api.ok("GET", "/i18n/fr", params={"prefix": "ui.action."})["messages"]
    assert messages and all(key.startswith("ui.action.") for key in messages)
    assert messages["ui.action.save"] == "Enregistrer"


def test_a_regional_tag_gets_its_language_catalog(api: Api) -> None:
    assert api.ok("GET", "/i18n/pt-BR")["locale"] == "pt"


def test_an_unsupported_language_is_a_404_in_the_callers_language(api: Api) -> None:
    response = _get(api, "/i18n/xx", accept_language="es")
    assert response.status_code == 404
    assert response.json() == {
        "detail": "idioma no admitido: xx",
        "code": "locale_not_supported",
        "params": {"locale": "xx"},
    }


def test_a_catalog_is_cacheable_with_an_etag(api: Api) -> None:
    first = api.client.get("/i18n/de")
    etag = first.headers["etag"]
    assert etag == f'"{first.json()["version"]}"'
    assert first.headers["cache-control"] == "no-cache"
    again = api.client.get("/i18n/de", headers={"If-None-Match": etag})
    assert (again.status_code, again.content) == (304, b"")
    # Another language, or another selection, is another version.
    assert api.client.get("/i18n/es").headers["etag"] != etag
    assert api.client.get("/i18n/de?prefix=ui.").headers["etag"] != etag


# Localized API responses


def test_errors_are_unchanged_for_english_and_gain_a_code(api: Api) -> None:
    response = api.client.get("/matches/nope")
    assert response.status_code == 404
    assert response.json() == {"detail": "match not found", "code": "match_not_found"}
    assert response.headers["content-language"] == "en"


def test_errors_follow_accept_language(api: Api) -> None:
    response = _get(api, "/matches/nope", accept_language="es-MX,es;q=0.9,en;q=0.5")
    assert response.json() == {"detail": "partida no encontrada", "code": "match_not_found"}
    assert response.headers["content-language"] == "es"
    assert "Accept-Language" in response.headers["vary"]


def test_compression_and_cors_preserve_language_and_user_cache_variation(api: Api) -> None:
    response = _get(api, "/matches/nope", accept_language="fr",
                    accept_encoding="gzip", origin="https://example.com")
    assert response.status_code == 404
    assert response.headers["content-language"] == "fr"
    vary = {token.strip().lower() for token in response.headers["vary"].split(",")}
    assert {"origin", "accept-encoding", "accept-language", "x-user-id"} <= vary


def test_the_lang_parameter_beats_accept_language(api: Api) -> None:
    response = api.client.get(
        "/matches/nope", params={"lang": "fr"}, headers={"Accept-Language": "es"}
    )
    assert response.json()["detail"] == "partie introuvable"


def test_a_users_saved_language_applies_to_their_requests(api: Api) -> None:
    user = api.ok("POST", "/users", json={"display_name": "hans", "locale": "de"})
    headers = {"X-User-Id": user["id"], "X-User-Password": user["password"]}
    saved = api.client.get("/matches/nope", headers=headers | {"Accept-Language": "fr"})
    assert saved.json()["detail"] == "Partie nicht gefunden"
    chosen = api.client.get(
        "/matches/nope", params={"lang": "zh"}, headers=headers | {"Accept-Language": "fr"}
    )
    assert chosen.json()["detail"] == "找不到该对局"


class _LoopWatchingStore(InMemoryStore):
    """Fails any user read made on the event loop's thread, and counts the reads."""

    reads = 0

    def get_user(self, user_id):
        self.reads += 1
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return super().get_user(user_id)
        raise AssertionError("the database was read on the event loop")


def test_the_saved_language_is_read_off_the_event_loop_and_remembered() -> None:
    store = _LoopWatchingStore()
    api = Api(store=store)
    user = api.ok("POST", "/users", json={"display_name": "hans", "locale": "de"})
    headers = {"X-User-Id": user["id"], "X-User-Password": user["password"]}
    store.reads = 0
    for _ in range(3):
        response = api.client.get("/matches/nope", headers=headers)
        assert response.json()["detail"] == "Partie nicht gefunden"
    assert store.reads == 3  # Authentication supplies the locale without another read.
    for password in ("", "wrong"):
        response = api.client.get("/matches/nope", headers={
            "Accept-Language": "fr", "X-User-Id": user["id"], "X-User-Password": password,
        })
        assert response.headers["content-language"] == "fr"


def test_changing_the_saved_language_applies_at_once() -> None:
    api = Api(store=_LoopWatchingStore())
    user = api.ok("POST", "/users", json={"display_name": "hans", "locale": "de"})
    headers = {"X-User-Id": user["id"], "X-User-Password": user["password"]}
    assert api.client.get("/matches/nope", headers=headers).json()["detail"] == "Partie nicht gefunden"
    assert api.client.patch(f"/users/{user['id']}", json={"locale": "fr"}, headers=headers).status_code == 200
    assert api.client.get("/matches/nope", headers=headers).json()["detail"] == "partie introuvable"


def test_errors_carry_the_values_they_mention(api: Api) -> None:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    game_id = api.new_game(owner=alice)
    match_id = api.new_match(owner=alice, game_id=game_id, joiners=[bob], start=True)
    response = api.client.post(
        f"/matches/{match_id}/moves",
        headers={
            "X-User-Id": alice,
            "X-User-Password": api.passwords_by_user_id[alice],
            "Accept-Language": "fr",
        },
        json={"move": {"state": 1, "turn_indices": [1]}, "expected_move_count": 7},
    )
    assert response.status_code == 409
    assert response.json() == {
        "detail": "7 coups attendus mais la partie en compte 0",
        "code": "expected_moves",
        "params": {"expected": "7", "actual": "0"},
    }


@pytest.mark.parametrize("locale", i18n.LOCALE_CODES)
def test_private_match_privacy_and_revision_errors_have_localized_stable_codes(
    api: Api, locale: str,
) -> None:
    from game_platform.tests.test_single_player_cloud import snapshot, sync

    owner, other = api.new_user("Owner"), api.new_user("Other")
    game = api.new_game(owner=owner)
    value = snapshot(owner, game)
    assert sync(api, owner, value).status_code == 200

    def headers(user: str) -> dict[str, str]:
        return {"X-User-Id": user, "X-User-Password": api.passwords_by_user_id[user],
                "Accept-Language": locale}

    responses = [
        (api.client.post(f"/matches/{value['id']}/join", headers=headers(other)),
         403, "single_player_join_forbidden"),
        (api.client.post(f"/matches/{value['id']}/invites", headers=headers(other), json={}),
         403, "match_not_player"),
        (api.client.post("/matches/single-player-sync", headers=headers(owner),
                         json={"match": snapshot(owner, game, turns=1), "expected_revision": 0}),
         409, "single_player_revision_changed"),
    ]
    for response, status, code in responses:
        assert response.status_code == status, response.text
        assert response.headers["content-language"] == locale
        assert response.json() == {"detail": i18n.translate(f"error.{code}", locale), "code": code}


def test_missing_credentials_are_reported_in_the_callers_language(api: Api) -> None:
    response = _get(api, "/matches", accept_language="zh")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
    assert "X-User-Id" in response.json()["detail"]
    assert "缺少" in response.json()["detail"]


def test_unknown_routes_are_localized_too(api: Api) -> None:
    response = _get(api, "/no/such/route", accept_language="es")
    assert (response.status_code, response.json()) == (
        404,
        {"detail": "No encontrado", "code": "route_not_found"},
    )


def test_admin_api_error_is_localized_without_password_challenge() -> None:
    client = TestClient(create_app())
    response = client.get("/admin/feedback", headers={"Accept-Language": "fr", "Accept": "application/json"})
    assert response.status_code == 401
    assert response.json()["detail"] == i18n.translate("error.loopback_required", "fr")
    assert response.json()["code"] == "loopback_required"
    assert "www-authenticate" not in response.headers


# A user's language


def test_a_user_is_created_with_a_language(api: Api) -> None:
    user = api.ok("POST", "/users", json={"display_name": "ana", "locale": "pt-BR"})
    assert user["locale"] == "pt"
    assert api.ok("GET", f"/users/{user['id']}")["locale"] == ""
    assert api.ok("POST", "/users", json={"display_name": "bob"})["locale"] == ""


def test_a_user_changes_and_clears_their_language(api: Api) -> None:
    ana = api.new_user("ana")
    assert api.ok("PATCH", f"/users/{ana}", as_user=ana, json={"locale": "es"})["locale"] == "es"
    # Changing only the name keeps the language, and the reverse.
    renamed = api.ok("PATCH", f"/users/{ana}", as_user=ana, json={"display_name": "Ana"})
    assert (renamed["display_name"], renamed["locale"]) == ("Ana", "es")
    both = api.ok(
        "PATCH", f"/users/{ana}", as_user=ana, json={"display_name": "A", "locale": "ar"}
    )
    assert (both["display_name"], both["locale"]) == ("A", "ar")
    assert api.ok("PATCH", f"/users/{ana}", as_user=ana, json={"locale": ""})["locale"] == ""


def test_an_unsupported_language_or_an_empty_update_is_rejected(api: Api) -> None:
    ana = api.new_user("ana")
    unsupported = api.request("PATCH", f"/users/{ana}", as_user=ana, json={"locale": "ja"})
    assert unsupported.status_code == 422
    assert api.request("POST", "/users", json={"display_name": "x", "locale": "ja"}).status_code == 422
    assert api.request("PATCH", f"/users/{ana}", as_user=ana, json={}).status_code == 422
    assert api.request("PATCH", f"/users/{ana}", as_user=ana, json={"locale": None}).status_code == 422


def test_users_cannot_change_each_others_language(api: Api) -> None:
    ana, bob = api.new_user("ana"), api.new_user("bob")
    response = api.request("PATCH", f"/users/{ana}", as_user=bob, json={"locale": "es"})
    assert response.status_code == 403


def test_the_statistics_count_users_by_language(api: Api) -> None:
    api.ok("POST", "/users", json={"display_name": "a", "locale": "es"})
    api.ok("POST", "/users", json={"display_name": "b", "locale": "es"})
    api.ok("POST", "/users", json={"display_name": "c"})
    assert api.ok("GET", "/admin/stats")["users"]["by_locale"] == {"es": 2, "unset": 1}


# The web pages (static/i18n.js)

STATIC_DIR = PACKAGE_DIR / "static"


def test_every_key_the_web_pages_use_is_in_the_catalog() -> None:
    """data-i18n attributes in the HTML and I18n.t("key") calls in the scripts."""
    english = _catalog("en")
    used: dict[str, set[str]] = {}
    for page in sorted(STATIC_DIR.glob("*.html")):
        for key in re.findall(r'data-i18n(?:-[a-z-]+)?="([^"]+)"', page.read_text(encoding="utf-8")):
            used.setdefault(key, set()).add(page.name)
    for script in sorted(STATIC_DIR.glob("*.js")):
        source = script.read_text(encoding="utf-8")
        # I18n.t("key", ...), I18n.plural("key", ...) (its forms are key_one / key_many) and
        # the local alias t("ui.key", ...)
        keys = re.findall(r'I18n\.t\(\s*"([^"]+)"', source)
        keys += re.findall(r'(?<![\w.$])t\(\s*"((?:ui|error|status|seat|end_reason|notify)\.[^"]+)"', source)
        for base in re.findall(r'I18n\.plural\(\s*"([^"]+)"', source):
            keys += [base + "_one", base + "_many"]
        for key in keys:
            used.setdefault(key, set()).add(script.name)
    # Ensure both scanners ran, regardless of how many pages ship.
    assert "privacy.html" in used["ui.privacy.calls"]
    assert "site-bug-report.js" in used["ui.site_bug.button"]
    missing = {key: sorted(files) for key, files in used.items() if key not in english}
    assert missing == {}


def test_a_pages_built_in_english_matches_the_english_catalog() -> None:
    """The HTML is written in English so a page works before (and without) its catalog;
    English readers see exactly the catalog's texts either way."""
    english = _catalog("en")
    mismatches = []
    for page in sorted(STATIC_DIR.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        for key, shown in re.findall(r'data-i18n="([^"]+)"[^>]*>([^<]*)<', text):
            shown = re.sub(r"\s+", " ", shown).strip()
            if english.get(key) != shown:
                mismatches.append(f"{page.name}: {key} is {shown!r}, catalog says {english.get(key)!r}")
    assert mismatches == []


def test_pages_with_translated_text_load_the_language_script() -> None:
    for page in sorted(STATIC_DIR.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        if "data-i18n" in text:
            assert "/static/i18n.js" in text, f"{page.name} has data-i18n but no i18n.js"


# The branded error page (api.py) speaks the viewer's language

BROWSER = {"Accept": "text/html,application/xhtml+xml"}


def test_the_error_page_is_written_in_the_viewers_language(api: Api) -> None:
    english = api.client.get("/nowhere", headers=BROWSER)
    assert english.status_code == 404
    assert 'lang="en"' in english.text and "We couldn&#x27;t find that page" in english.text

    spanish = api.client.get("/nowhere", headers={**BROWSER, "Accept-Language": "es-MX,es;q=0.9"})
    assert 'lang="es"' in spanish.text and 'dir="ltr"' in spanish.text
    assert "No encontramos esa página" in spanish.text and "Volver a los juegos" in spanish.text
    assert spanish.headers["Content-Language"] == "es"

    arabic = api.client.get("/nowhere?lang=ar", headers=BROWSER)
    assert 'lang="ar"' in arabic.text and 'dir="rtl"' in arabic.text
    assert "لم نعثر على هذه الصفحة" in arabic.text


def test_every_error_page_text_exists_in_every_language() -> None:
    from game_platform.api import _error_page_content

    for code in i18n.LOCALE_CODES:
        for status in (404, 403, 503, 500):
            page = _error_page_content(status, code)
            assert str(status) in page
            assert "ui.error_page" not in page, f"{code} {status}: a key is missing"


def test_every_translation_has_a_consumer():
    from game_platform.tools.translation_usage import COPY, unused

    unused_keys, unused_copy = unused(_catalog("en"), json.loads(COPY.read_text()))
    assert sorted(unused_keys) == [], "Remove obsolete platform messages from Firestore and the English contract"
    assert sorted(unused_copy) == [], "Remove unused Portal copy and refresh the pinned dictionary"
