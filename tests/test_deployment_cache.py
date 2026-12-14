import json
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from game_platform import deployment_cache, i18n


@pytest.mark.parametrize("changed", [False, True])
def test_startup_validates_public_data_before_serving_prepared_responses(tmp_path, monkeypatch, changed):
    path = tmp_path / "prepared.zip"
    with ZipFile(path, "w") as writer:
        writer.writestr("manifest", json.dumps({"fingerprint": "before", "partial": ["es"]}))
        writer.writestr("tables", json.dumps([["tic-tac-toe", 2, {"start": "Play"}]]))
        writer.writestr("catalog", "[]")
        for code in i18n.LOCALE_CODES:
            writer.writestr(code, code.encode())
    monkeypatch.setattr(deployment_cache, "_fingerprint", lambda *_: "after" if changed else "before")
    platform = Mock()
    platform._bundle_tables = {}
    platform._bundle_games_ttl_seconds = 180
    platform._translation.enabled = True
    weekly_players = {"tic-tac-toe": {"2026-12-12": ["player"]}}
    platform._store.list_weekly_players.return_value = weekly_players
    with ZipFile(path) as reader:
        assert deployment_cache.restore(reader, platform, None, "test") is (not changed)
    assert platform._bundle_tables[("tic-tac-toe", 2)] == ({"start": "Play"},)
    writes = platform._store.seed_language_bundle.call_args_list
    assert len(writes) == (0 if changed else len(i18n.LOCALE_CODES))
    for call in writes:
        locale, payload = call.args
        assert payload.body == locale.encode()
        assert call.kwargs["refresh_on_read"] == (locale == "es")
    assert platform._store.seed_game_catalog.call_count == (0 if changed else 1)
    if not changed:
        assert platform._store.seed_game_catalog.call_args.args[0].weekly_players == weekly_players
    assert platform._store.seed_legacy_catalog.call_count == (0 if changed else 1)
