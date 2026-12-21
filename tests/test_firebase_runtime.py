import json
from unittest.mock import Mock

from cryptography.fernet import Fernet
import pytest

from game_platform.config import load_server
from game_platform.firebase_runtime import Runtime, relative


@pytest.fixture
def bootstrap():
    return {"runtime_key": Fernet.generate_key().decode(),
            "firestore": {"project_id": "example", "database": "(default)", "namespace": "testing"}}


def test_connection_resolves_private_settings_and_contacts(tmp_path, bootstrap, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(bootstrap))
    path.chmod(0o600)
    config = {"master_password": "private-fixture", "data_file": {"path": "data.json"},
              "firestore": {**bootstrap["firestore"], "enabled": True, "allow_default_database_query": True}}
    runtime = Runtime(bootstrap, Mock())
    monkeypatch.setattr("game_platform.firebase_runtime.connect", lambda p: runtime)
    runtime.read = Mock(return_value=("rev", {"config": config, "contacts": ["A@example.test"]}))
    settings, source, contacts = load_server(path)
    assert source is runtime and contacts == {"a@example.test"}
    assert settings.master_password == "private-fixture"
    assert settings.data_file.path == tmp_path / "data.json"
    config["firestore"]["namespace"] = "other"
    with pytest.raises(RuntimeError) as error:
        load_server(path)
    assert "private-fixture" not in str(error.value)


def test_runtime_rejects_swapped_or_corrupt_records(bootstrap):
    runtime = Runtime(bootstrap, Mock())
    record = runtime._seal("settings", b"secret")
    assert b"secret" not in record["encrypted"]
    assert runtime._open("settings", record) == b"secret"
    with pytest.raises(ValueError):
        runtime._open("jobs", record)
    bootstrap["firestore"]["namespace"] = "other"
    with pytest.raises(ValueError):
        Runtime(bootstrap, Mock())._open("settings", record)


def test_reference_is_complete_before_switch(tmp_path, bootstrap):
    runtime = Runtime(bootstrap, Mock())
    root = tmp_path / "current"
    files = {"AGENTS.md": "Guide", "prompts/build.txt": "Build"}
    runtime.read = Mock(return_value=("a" * 32, {"files": files, "media": {}}))
    runtime.hydrate(root)
    assert (root / "prompts/build.txt").read_text() == "Build"
    runtime.read.return_value = ("b" * 32, {"files": {**files, "../x": "bad"}, "media": {}})
    with pytest.raises(ValueError):
        runtime.hydrate(root)
    assert root.resolve().name == "a" * 32
    for name in ["/abs", "./f", "a/../f", "a//b", ""]:
        with pytest.raises(ValueError):
            relative(name)
