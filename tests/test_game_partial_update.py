"""The single game update endpoint authenticates and validates each actual change."""

import copy

import pytest

from game_platform import agent_import, game_checks, game_traces
from game_platform.service import InvalidRequestError
from game_platform.tests.test_agent_import import payload


@pytest.fixture
def imported_game(api, monkeypatch):
    """Seed a complete valid package while keeping validation selection observable."""
    owner = api.new_user("Author")
    raw = payload()
    body = agent_import.GameImport.model_validate(raw)
    with monkeypatch.context() as seed:
        seed.setattr(game_checks, "run_checks", lambda *args, **kwargs: {})
        package = agent_import.prepare(body)
    game = api.platform.import_agent_game(
        name=body.name, description=body.description,
        rules=body.game_rules(), code=body.client_code,
        server_code=body.server_code, game_schemas=body.game_schemas(),
        import_package=package,
    )
    # Exercise exactly the same preparation as the subprocess, with visible spies.
    monkeypatch.setattr(agent_import, "verify_submission", lambda body, *args, **kwargs:
                        agent_import.prepare(body, *args, **kwargs))
    # The HTTP validator already checks the candidate's server logic. The service's
    # independent publication gate has its own regression coverage.
    monkeypatch.setattr(api.platform, "_gate_server_code", lambda *args, **kwargs: None)
    checks = []
    monkeypatch.setattr(game_checks, "CHECKS", tuple(
        (name, lambda *args, _name=name, **kwargs:
         (checks.append(_name) or {"passed": True, "details": []}))
        for name, _check in game_checks.CHECKS
    ))
    return owner, game, raw, checks


def patch_game(api, game, **fields):
    return api.local.patch(f"/games/{game.id}", json=fields)


def fail_test_page(*args, **kwargs):
    raise AssertionError("This change must not require the test game page")


@pytest.mark.parametrize("field", ["alternative_names", "hidden_alternative_names"])
def test_alternative_name_patch_rejects_invalid_arrays(api, imported_game, field):
    _owner, game, _raw, _checks = imported_game
    for value in (None, ["  "], ["???!!!"], ["Cristal", "cristal"]):
        response = patch_game(api, game, **{field: value})
        assert response.status_code == 422, response.text


@pytest.mark.parametrize("field", [
    "name", "description", "rules", "ui_instructions", "tutorial", "images", "cover", "translations",
    "alternative_names", "hidden_alternative_names",
])
def test_metadata_changes_skip_test_page_and_logic_checks(api, imported_game, monkeypatch, field):
    _owner, game, raw, checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    if field in {"name", "description", "rules", "ui_instructions"}:
        value = "Updated " + raw[field]
    elif field in {"alternative_names", "hidden_alternative_names"}:
        value = ["First to Three"]
    else:
        value = copy.deepcopy(raw["images" if field == "cover" else field])
        if field == "tutorial":
            value["text"] = "A clearer tutorial description."
        elif field in {"images", "cover"}:
            cover_before = api.client.get(f"/games/{game.id}").json()["cover_url"]
            value[0]["svg"] = value[0]["svg"].replace("<svg ", '<svg aria-label="Updated cover" ', 1)
            if field == "cover":
                value = value[0]
        else:
            value["es"]["display_name"] = "Nombre actualizado"
    result = patch_game(api, game, **{field: value})
    assert result.status_code == 200, result.text
    assert result.json()["version"] == game.version
    assert checks == []
    stored = api.platform.find_game_by_id(game.id)
    assert stored.server_code == game.server_code
    assert stored.game_schemas == game.game_schemas
    assert stored.code == game.code
    assert stored.import_package["unit_tests"] == game.import_package["unit_tests"]
    current = api.client.get(f"/games/{game.id}/versions/{game.version}").json()
    assert current == result.json()
    if field in {"images", "cover"}:
        images = [value, *raw["images"][1:]] if field == "cover" else value
        assert current["cover_url"] != cover_before
        assert api.client.get(current["cover_url"]).text == images[0]["svg"]
        assert stored.import_package["images"] == images
    elif field == "hidden_alternative_names":
        assert field not in result.json()
        assert stored.hidden_alternative_names == tuple(value)
        assert result.json()["alternative_names"] == []
        assert patch_game(api, game, **{field: value}).json()["version"] == game.version
        assert field not in patch_game(api, game, **{field: []}).json()
    elif field == "rules":
        assert result.json()["game_logic_rules"] == value
    elif field == "ui_instructions":
        assert result.json()["game_ui_rules"] == value
    elif field == "name":
        assert result.json()["name"] == value
        assert result.json()["translations"]["en"]["display_name"] == value


@pytest.mark.parametrize("field", ["server_code", "unit_tests", "allowed_player_counts"])
def test_logic_changes_use_saved_contract_without_test_page(api, imported_game, monkeypatch, field):
    _owner, game, raw, checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    if field == "server_code":
        value = raw[field] + "\n// Updated implementation"
    elif field == "unit_tests":
        value = copy.deepcopy(raw[field])
        value["cases"][0]["name"] = "Renamed initial example"
    else:
        value = [1, 2]
    result = patch_game(api, game, **{field: value})
    assert result.status_code == 200, result.text
    assert "approved_examples" in checks
    assert "random_walks" in checks
    stored = api.platform.find_game_by_id(game.id)
    assert stored.game_schemas == game.game_schemas
    if field != "unit_tests":
        assert stored.import_package["unit_tests"] == game.import_package["unit_tests"]
    if field != "server_code":
        assert stored.server_code == game.server_code


def test_tests_only_change_cannot_publish_when_logic_check_fails(api, imported_game, monkeypatch):
    _owner, game, raw, _checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    tests = copy.deepcopy(raw["unit_tests"])
    tests["cases"][0]["name"] = "A new test case title"
    monkeypatch.setattr(game_checks, "CHECKS", (("random_walks", lambda *args, **kwargs:
                        {"passed": False, "details": "Candidate failed the walk"}),))
    result = patch_game(api, game, unit_tests=tests)
    assert result.status_code in {400, 422}, result.text
    assert "random_walks" in result.text
    assert api.platform.find_game_by_id(game.id).version == 1


def test_presentation_change_requires_merged_payload_test_page(api, imported_game, monkeypatch):
    _owner, game, raw, checks = imported_game
    spec = copy.deepcopy(raw["declarative_ui"])
    spec["piece_types"]["token"]["color"] = "#abcdef"
    seen = []

    def reject(platform, body, **kwargs):
        seen.append(body)
        raise InvalidRequestError("The updated presentation has not passed /game-test")

    monkeypatch.setattr(game_traces, "assert_complete", reject)
    result = patch_game(api, game, declarative_ui=spec)
    assert result.status_code in {400, 422}, result.text
    assert "/game-test" in result.text
    assert len(seen) == 1
    assert seen[0].declarative_ui == spec
    assert seen[0].server_code == game.server_code
    assert seen[0].unit_tests == raw["unit_tests"]
    assert seen[0].game_id == game.id
    assert checks == []
    assert api.platform.find_game_by_id(game.id).version == 1


def test_successful_presentation_change_skips_random_walks(api, imported_game, monkeypatch):
    _owner, game, raw, checks = imported_game
    spec = copy.deepcopy(raw["declarative_ui"])
    spec["piece_types"]["token"]["color"] = "#abcdef"
    seen = []
    monkeypatch.setattr(game_traces, "assert_complete", lambda platform, body, **kwargs: seen.append(body))
    result = patch_game(api, game, declarative_ui=spec)
    assert result.status_code == 200, result.text
    assert len(seen) == 1
    assert result.json()["declarative_ui"] == spec
    assert "random_walks" not in checks
    assert "approved_examples" not in checks
    assert api.client.get(f"/games/{game.id}/versions/1").json()["declarative_ui"] == raw["declarative_ui"]


def test_unchanged_fields_do_not_repeat_validation(api, imported_game, monkeypatch):
    _owner, game, raw, checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    result = patch_game(api, game, server_code=raw["server_code"],
                        unit_tests=raw["unit_tests"], declarative_ui=raw["declarative_ui"],
                        name=raw["name"])
    assert result.status_code == 200, result.text
    assert result.json()["version"] == 1
    assert checks == []


@pytest.mark.parametrize("field", ["name", "server_code", "unit_tests", "images", "declarative_ui"])
def test_explicit_null_is_rejected_without_new_version(api, imported_game, field):
    _owner, game, _raw, checks = imported_game
    result = patch_game(api, game, **{field: None})
    assert result.status_code == 422, result.text
    assert api.platform.find_game_by_id(game.id).version == 1
    assert checks == []


@pytest.mark.parametrize("field,value", [
    ("images", [{"caption": "Cover", "svg": '<svg><script>run()</script></svg>'}] * 4),
    ("cover", {"caption": "Cover", "svg": '<svg><script>run()</script></svg>'}),
    ("unit_tests", {"state_schema": {"$ref": "https://example.com/schema"}}),
    ("tutorial", {"text": "Broken", "html": "<h1>Missing device meta tag</h1>"}),
])
def test_invalid_changed_artifact_is_rejected_before_checks(api, imported_game, field, value):
    _owner, game, _raw, checks = imported_game
    result = patch_game(api, game, **{field: value})
    assert result.status_code in {400, 422}, result.text
    assert api.platform.find_game_by_id(game.id).version == 1
    assert checks == []


def test_account_owner_cannot_bypass_loopback_requirement(api, imported_game):
    owner, game, _raw, checks = imported_game
    headers = {"X-User-Id": owner, "X-User-Password": api.passwords_by_user_id[owner]}
    missing = api.client.patch(f"/games/{game.id}", headers=headers, json={"name": "Unauthorized"})
    wrong = api.client.patch(f"/games/{game.id}", headers=headers, json={
        "name": "Unauthorized", "game_addition_request_id_and_secret": "a-different-secret-012345",
    })
    assert missing.status_code == 401, missing.text
    assert wrong.status_code == 401, wrong.text
    assert api.platform.find_game_by_id(game.id).version == 1
    assert checks == []


def test_local_updates_need_no_game_credentials(api, imported_game, monkeypatch):
    owner, game, _raw, checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    first = patch_game(api, game, name="Updated locally")
    assert first.status_code == 200, first.text
    stored = api.platform.find_game_by_id(game.id)
    assert not hasattr(stored, "owner_user_id")
    assert "game_addition_request_id_and_secret" not in stored.import_package
    second = patch_game(api, game, description="Updated again")
    assert second.status_code == 200, second.text
    assert second.json()["version"] == game.version
    assert checks == []


@pytest.mark.parametrize("path", ["/games", "/games/declarative"])
def test_creation_routes_cannot_update_existing_games(api, imported_game, path):
    _owner, game, raw, _checks = imported_game
    raw["name"] = "Attempted POST update"
    response = api.local.post(path, json={**raw, "game_id": game.id})
    assert response.status_code in {409, 422}, response.text
    assert "PATCH" in response.text
    assert api.platform.find_game_by_id(game.id).version == 1
    assert len(api.client.get("/games").json()) == 1


def test_change_after_validation_started_cannot_be_overwritten(api, imported_game, monkeypatch):
    owner, game, _raw, _checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    api.platform.set_translations(translations=[("es", game.name, "Nombre anterior")])
    translations_before = api.platform._store.list_translations()

    def validate_and_change_saved_game(body, **kwargs):
        package = agent_import.prepare(body, **kwargs)
        api.platform.update_game( game_id=game.id,
                                 name="Concurrent accepted name")
        return package

    monkeypatch.setattr(agent_import, "verify_submission", validate_and_change_saved_game)
    result = patch_game(api, game, description="A candidate based on the stale version")
    assert result.status_code == 409, result.text
    stored = api.platform.find_game_by_id(game.id)
    assert stored.version == game.version
    assert stored.name == "Concurrent accepted name"
    assert stored.description == game.description
    assert api.platform._store.list_translations() == translations_before


def test_mixed_logic_and_presentation_change_runs_both_gates(api, imported_game, monkeypatch):
    _owner, game, raw, checks = imported_game
    spec = copy.deepcopy(raw["declarative_ui"])
    spec["piece_types"]["token"]["color"] = "#abcdef"
    seen = []
    monkeypatch.setattr(game_traces, "assert_complete", lambda platform, body, **kwargs: seen.append(body))
    result = patch_game(api, game, declarative_ui=spec,
                        server_code=raw["server_code"] + "\n// Logic updated too")
    assert result.status_code == 200, result.text
    assert len(seen) == 1
    assert "approved_examples" in checks and "random_walks" in checks
    assert "localization" in checks


def test_persisted_size_limit_includes_the_duplicated_game_schemas(monkeypatch):
    raw = payload()
    raw.pop("client_code")
    raw["declarative_ui"]["ui_code"] += "\n//" + "u" * 180000
    raw["server_code"] += "\n//" + "s" * (199000 - len(raw["server_code"]) - 3)
    raw["unit_tests"]["state_schema"]["description"] = "s" * 195000
    body = agent_import.GameImport.model_validate(raw)
    monkeypatch.setattr(game_checks, "run_checks", lambda *args, **kwargs: {})
    with pytest.raises(InvalidRequestError, match="Stored game package exceeds"):
        agent_import.prepare(body)


@pytest.mark.parametrize("name", ["A renamed game", "Count for {player}"])
def test_name_only_change_replaces_stale_foreign_names_without_translations(
        api, imported_game, monkeypatch, name):
    _owner, game, raw, checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    result = patch_game(api, game, name=name)
    assert result.status_code == 200, result.text
    assert result.json()["name"] == name
    assert all(item["display_name"] == name for item in result.json()["translations"].values())
    assert result.json()["translations"]["es"]["short_description"] == raw["translations"]["es"]["short_description"]
    current = api.client.get(f"/games/{game.id}/versions/{game.version}").json()
    assert current["translations"]["es"]["display_name"] == name
    assert checks == []


def test_invalid_translation_batch_cannot_save_a_game_version(api, imported_game, monkeypatch):
    _owner, game, raw, checks = imported_game
    monkeypatch.setattr(game_traces, "assert_complete", fail_test_page)
    api.platform.set_translations(translations=[("es", game.name, "Nombre anterior")])
    translations_before = api.platform._store.list_translations()
    # Authored translations are validated in their own package, without any
    # authority to write the administrator's global translation memory.
    translations = copy.deepcopy(raw["translations"])
    key = next(iter(translations["es"]["client_strings"]))
    del translations["es"]["client_strings"][key]
    result = patch_game(api, game, translations=translations)
    assert result.status_code in {400, 422}, result.text
    assert "incomplete" in result.text
    stored = api.platform.find_game_by_id(game.id)
    assert stored.version == 1 and stored.name == game.name
    assert api.platform._store.list_translations() == translations_before
    assert checks == []


def test_openapi_exposes_optional_update_fields_and_resolvable_references(api):
    document = api.client.app.openapi()
    patch = document["paths"]["/games/{game_id}"]["patch"]
    schema = patch["requestBody"]["content"]["application/json"]["schema"]
    assert not schema.get("required")
    assert "game_addition_request_id_and_secret" not in schema["properties"]
    assert "security" not in patch
    assert "loopback" in patch["summary"]
    assert {
        "name", "description", "allowed_player_counts", "allows_leave_mid_match",
        "allows_join_mid_match", "client_code", "declarative_ui", "server_code",
        "language", "rules", "ui_instructions", "tutorial", "images", "cover", "unit_tests", "translations",
    } <= set(schema["properties"])

    def check_references(value):
        if isinstance(value, dict):
            if "$ref" in value:
                pointer = value["$ref"]
                assert pointer.startswith("#/"), pointer
                resolved = document
                for key in pointer[2:].split("/"):
                    resolved = resolved[key.replace("~1", "/").replace("~0", "~")]
            for item in value.values():
                check_references(item)
        elif isinstance(value, list):
            for item in value:
                check_references(item)

    check_references(document)


def test_puzzle_edition_publishes_with_the_rules_and_keeps_solutions_private(api, imported_game):
    from game_platform.i18n import LOCALE_CODES

    _, game, raw, _ = imported_game
    # Give the shared fixture distinct seeded opening views and an intermediate goal.
    code = raw["server_code"] + """
    game.viewFor = (state, id, ctx) => ({n: state.n, layout: ctx.random()});
    game.puzzleGoal = (state, id, data) => state.n >= data.target;
    """
    contract = copy.deepcopy(raw["unit_tests"])
    contract["view_schema"]["properties"]["layout"] = {"type": "number"}
    changes = dict(server_code=code, unit_tests=contract)
    step = {"add": 1}
    goal = {"text": {lang: f"Reach two ({lang})" for lang in LOCALE_CODES}, "data": {"target": 2}}
    entries = [dict(title=str(i), player_count=1, seed=i, limit=2, setup=[],
                    solution=[step, step], goal=goal) for i in range(1, 31)]
    assert patch_game(api, game, **changes).status_code == 422
    for broken in (entries[:-1], [dict(entries[0], goal={"text": {"en": "Reach two"}}), *entries[1:]],
                   [dict(entries[0], setup=[step]), *entries[1:]]):
        assert patch_game(api, game, **changes, puzzles=broken).status_code == 422
    assert api.platform.get_game(game.id).version == game.version
    published = patch_game(api, game, **changes, puzzles=entries)
    assert published.status_code == 200, published.text
    assert "puzzles" not in published.json()
    params = {"game_id": game.id}
    cards = api.ok("GET", "/daily-puzzles/archive", params=params)["items"]
    assert len(cards) == 30
    card = api.ok("GET", "/daily-puzzles/today", params=params)
    assert card == cards[0] and card["goal"] == {"text": goal["text"]}
    assert goal["text"]["es"] in api.client.get(card["path"] + "?lang=es").text
    path = card["path"].replace("/puzzle/", "/daily-puzzles/")
    position = api.ok("GET", path)
    assert position["goal"] == goal and "_line" not in position
    assert position["version"] == published.json()["version"]
    assert api.ok("POST", path + "/hint", json={"moves": [step]}) == {"index": 1, "move": step}
    assert api.ok("POST", path + "/solve", json={"moves": [step, step]})
    assert not api.ok("POST", path + "/solve", json={"moves": [step]})
