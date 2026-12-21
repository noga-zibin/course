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


def test_interpolation_is_single_pass_and_does_not_evaluate_input(monkeypatch):
    from game_platform import agent_content
    monkeypatch.setattr(agent_content, "_files", {"prompts/example.txt": "[[message]] [[count]]"})
    assert agent_content.prompt("example", message="[[count]] {value.attr}", count=2) == "[[count]] {value.attr} 2"
    with pytest.raises(ValueError):
        agent_content.prompt("example", count=1)


def test_settings_update_is_conditional_and_preserves_other_values():
    from game_platform.runtime_admin import change
    from io import BytesIO
    runtime = Mock()
    original = {"config": {"master_password": "fixture", "server": {"port": 123}}, "contacts": []}
    runtime.read.return_value = ("latest", original)
    incoming = BytesIO(b'{"config":{"server":{"port":999}}}')
    with pytest.raises(ValueError):
        change(runtime, "settings", "stale", stream=incoming)
    runtime.publish.assert_not_called()
    change(runtime, "settings", "latest", stream=incoming)
    runtime.publish.assert_called_once_with("settings", {
        "config": {"master_password": "fixture", "server": {"port": 999}}, "contacts": []}, "latest")
    assert original["config"]["server"]["port"] == 123


def test_job_plan_separates_system_and_user_files(tmp_path):
    from game_platform.runtime_vm import plan
    from game_platform.deploy.install_user import write_files
    entry = {"mode": 0o600, "text": "private", "initial": True}
    name = ".config/systemd/user/buildplay-job.service"
    assert not plan({name: entry}, user=True)
    with pytest.raises(ValueError):
        plan({name: entry}, initial=True)
    for invalid in ["etc/systemd/system/../../shadow", "etc/shadow", "/etc/passwd"]:
        with pytest.raises(ValueError):
            plan({invalid: entry}, initial=True)
    files = plan({name: entry}, initial=True, user=True)
    write_files(tmp_path, files)
    assert (tmp_path / name).read_text() == "private"
    assert (tmp_path / name).stat().st_mode & 0o777 == 0o600
    (tmp_path / name).unlink()
    (tmp_path / name).symlink_to(tmp_path / "other")
    with pytest.raises(ValueError):
        write_files(tmp_path, files)
