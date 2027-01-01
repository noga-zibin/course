"""The isolated playtest must leave CPU time for public preview requests."""
import importlib.util
from pathlib import Path
import sys
from unittest.mock import Mock


def test_blind_play_limits_the_entire_browser_unit(tmp_path, monkeypatch):
    script = Path(__file__).parents[1] / "audit/run-blind-play-vm.py"
    spec = importlib.util.spec_from_file_location("blind_play_vm", script)
    assert spec is not None and spec.loader is not None
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)

    (tmp_path / "static").mkdir()
    (tmp_path / "current/game_platform/node_modules").mkdir(parents=True)
    (tmp_path / "browsers").mkdir()
    setup = tmp_path / "setup.json"
    setup.write_text('{"catalog":"catalog.json"}')
    (tmp_path / "catalog.json").write_text("{}")
    monkeypatch.setattr(sys, "argv", [str(script), str(setup), str(tmp_path / "output"),
                                     "--portal-app", str(tmp_path / "static")])
    for name in ("ROOT", "PYTHON", "DEPOT"):
        monkeypatch.setattr(launcher, name, tmp_path)
    monkeypatch.setattr(launcher, "RUNTIME_FILES", ())
    for name in ("os", "pwd", "subprocess"):
        monkeypatch.setattr(launcher, name, Mock())
    launcher.os.getuid.return_value = 1000
    launcher.pwd.getpwuid.return_value.pw_name = "operator"
    launcher.subprocess.run.return_value.returncode = 0

    assert launcher.main() == 0
    command, = launcher.subprocess.run.call_args.args
    options = command[command.index("/usr/bin/systemd-run") + 1:command.index("/usr/bin/node")]
    assert "--slice=buildplay-audits.slice" in options
    assert [arg for arg in options if arg.startswith("--property=CPUQuota=")] == ["--property=CPUQuota=25%"]
