"""Firestore storage selection: enabling Firestore requires an explicit
project and namespace (there is no other Firestore mode), and the data-file
server must not grow the isolated scaling demo's routes."""

import json
from unittest.mock import call, patch
import pytest

from fastapi.testclient import TestClient

from game_platform import main
from game_platform.game_catalog import GameCatalog
from game_platform.json_file_store import JsonFileStore


def test_enabled_firestore_config_requires_project_and_namespace(tmp_path):
    config = tmp_path / "production.json"
    config.write_text(json.dumps({"firestore": {"enabled": True}}))
    with (
        patch("sys.argv", ["game_platform.main", "--config", str(config)]),
        pytest.raises(ValueError, match="namespace"),
    ):
        main.main()


def test_data_file_server_has_no_demo_routes(tmp_path):
    config = tmp_path / "local.json"
    config.write_text(
        json.dumps({"data_file": {"path": str(tmp_path / "data.json")}})
    )
    apps = []
    with (
        patch("sys.argv", ["game_platform.main", "--config", str(config)]),
        patch.object(
            main.uvicorn, "run", side_effect=lambda app, **kwargs: apps.append(app)
        ),
    ):
        main.main()

    with TestClient(apps[0]) as client:
        assert client.get("/storage/capabilities").json()["pagination"] is False
        root = client.get("/", follow_redirects=False)
        assert root.status_code == 200
        assert 'id="root"' in root.text
        assert "/static/app/_expo/static/js/web/" in root.text
        for path in ("/demo", "/demo/accounts", "/demo/budget", "/admin/demo-fixtures"):
            assert client.get(path).status_code == 404


@pytest.mark.parametrize(("allow_production", "ram_first"), [(False, False), (True, False), (True, True)])
def test_firestore_in_default_database_needs_deliberate_opt_in(
    tmp_path, monkeypatch, allow_production, ram_first
):
    monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    config = tmp_path / "query.json"
    if ram_first:
        config.with_name("ram-write-back.enabled").touch()
    config.write_text(
        json.dumps(
            {
                "firestore": {
                    "enabled": True,
                    "project_id": "production-project",
                    "namespace": "production_v1",
                    "allow_default_database_query": allow_production,
                }
            }
        )
    )
    store = JsonFileStore(tmp_path / "isolated.json")
    startup = []

    def warm_catalog():
        startup.append('warm')
        return GameCatalog({}, {})

    with (
        patch("sys.argv", ["game_platform.main", "--config", str(config)]),
        patch("game_platform.firestore_logging.LoggedFirestoreClient") as client,
        patch("game_platform.query_store.QueryStore", return_value=store) as query,
        patch("game_platform.write_back_firestore.WriteBackFirestore") as write_back,
        patch.object(main.GamePlatform, "game_catalog", side_effect=warm_catalog),
        patch.object(main, "preload_language_bundles", side_effect=lambda platform: startup.append("languages")),
        patch.object(main.uvicorn, "run", side_effect=lambda *args, **kwargs: startup.append('serve')),
    ):
        if allow_production:
            document = client.return_value.collection.return_value.document.return_value
            document.get.return_value.to_dict.return_value = None
            main.main()
            assert client.call_args.kwargs["database"] == "(default)"
            assert startup == ['warm', 'languages', 'serve']
            write_back.assert_called_once_with(client.return_value, durable=True, background_indexes=False)
            assert query.call_args_list == [
                call(write_back.return_value, namespace="production_v1"),
                call(client.return_value, namespace="production_v1"),
            ]
            write_back.return_value.close.assert_called_once_with()
        else:
            with pytest.raises(ValueError, match="opt-in"):
                main.main()
            query.assert_not_called()
            client.assert_not_called()
