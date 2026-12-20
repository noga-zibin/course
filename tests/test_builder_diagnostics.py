"""Isolation, authoring and rendering boundaries. Never start systemd or an agent in CI."""
import json
from pathlib import Path

import pytest

from game_platform import game_builder_diagnostics as lab, game_builder_sandbox as sandbox
from game_platform.build_policy import REVISION_FIELDS
from game_platform.game_builder_codex import ToolImage, content_items
from game_platform.game_builder_team import digest


def test_isolated_launch_uses_fixed_resources_and_never_receives_player_paths(monkeypatch):
    commands = [sandbox.command(), sandbox.command()]
    first, second = commands
    assert first != second
    assert {"/usr/bin/bwrap", "--unshare-all", "--disable-userns", "--assert-userns-disabled",
            "--new-session", "--clearenv", "--die-with-parent", "--property=MemoryMax=256M",
            "--property=RuntimeMaxSec=12", "--property=TasksMax=16", "--property=MemorySwapMax=0",
            "--property=CPUQuota=50%", "--property=NoNewPrivileges=yes",
            "--property=AppArmorProfile=buildplay-bwrap"} <= set(first)
    assert [first[i+1] for i, arg in enumerate(first) if arg == "--bind"] == ["/work"]
    assert not any(arg in first for arg in ("/proc", "/sys", "/home", "/run", "/opt", "/etc"))
    assert all(first[i+1].startswith(("/usr/", "/etc/fonts")) for i, arg in enumerate(first) if arg == "--ro-bind")
    monkeypatch.setattr(sandbox, "exchange", lambda *args: (_ for _ in ()).throw(FileNotFoundError()))
    assert "error" in sandbox.run("python", "pass", {}, {})
    with pytest.raises(ValueError):
        sandbox.run("sh", "pass", {}, {})


def test_pipes_bound_output_and_handle_early_termination(monkeypatch):
    import sys
    monkeypatch.setattr(sandbox, "command", lambda: [sys.executable, "-I", "-c",
        "import sys; sys.stdin.buffer.read(); print('x'*100000)"])
    with pytest.raises(ValueError, match="output limit"):
        sandbox.exchange(b"input", 1024)
    monkeypatch.setattr(sandbox, "command", lambda: [sys.executable, "-I", "-c", "raise SystemExit(1)"])
    assert "error" in sandbox.run("python", "dummy", {}, {})


def test_private_draft_snapshot_and_selected_text_only(monkeypatch):
    bench = lab.Diagnostics()
    draft = {"server_code": "synthetic"}
    files = {"selected": "a", "other": "b"}

    def exchange(payload, limit):
        assert json.loads(payload) == ["node", "probe", draft, {"selected": "a"}]
        assert limit == 65536
        return 0, b'{"approved":true,"imageUrl":"https://invalid.example"}'

    def scratch(name, value=None):
        if value is None:
            return files[name]
        files[name] = value
        return {"filename": name}

    monkeypatch.setattr(sandbox, "exchange", exchange)
    args = {"runtime": "node", "source": "probe", "files": ["selected"]}
    result = bench.execute("run_draft_code", args, draft, scratch)
    assert list(result) == ["output"]
    assert [item["type"] for item in content_items(result)] == ["inputText"]
    assert bench.execute("run_draft_code", dict(args, save_as="new"), draft, scratch) == {"filename": "new"}
    assert files["new"] == result["output"] and draft == {"server_code": "synthetic"}
    with pytest.raises(ValueError):
        content_items(ToolImage({}, "https://invalid.example/image"))
    for _ in range(40):
        bench.charge("run_draft_code")
    with pytest.raises(ValueError):
        bench.charge("run_draft_code")


def test_preview_apply_undo_bound_to_exact_package_and_revision_fields():
    bench = lab.Diagnostics()
    original = {"name": "Existing", "declarative_ui": {"strings": {"a/b": "select that that"}}}
    path = "/declarative_ui/strings/a~1b"
    inspection = bench.inspect(original, {"path": path, "find": "that"})
    assert inspection["match"] == 7
    args = dict(operation="preview", path=path, revision=inspection["revision"], find="select", replace="choose")

    def patch(a, data=original, saved=None):
        return bench.patch(data, saved or {}, a, REVISION_FIELDS, json.dumps)

    assert patch(args)[1] is None
    with pytest.raises(ValueError, match="one occurrence"):
        patch(dict(args, find="that"))
    with pytest.raises(ValueError, match="cannot be edited"):
        patch(dict(args, path="/name", find="Existing"))
    result, update = patch(dict(args, operation="apply"))
    assert update == {"declarative_ui": {"strings": {"a/b": "choose that that"}}}
    changed = {**original, **update}
    assert result["revision"] == digest(changed)
    assert digest(original) == inspection["revision"]
    with pytest.raises(ValueError, match="Stale revision"):
        patch(args, changed, update)
    undo = dict(operation="undo", revision=result["revision"])
    assert patch(undo, changed, update)[1] == {}
    with pytest.raises(ValueError, match="No matching"):
        patch(undo, changed, update)


def test_synthetic_diagnostic_screenshot_uses_requested_position_and_safe_renderer(monkeypatch):
    draft = json.loads((Path(__file__).parents[1] / "games/declarative/tictactoe.json").read_text())
    bench = lab.Diagnostics()
    args = {"players": 2, "seed": 1, "script": "const next=yield {move:{cell:4}}; return next.ply;"}
    assert bench.simulate(draft, args)["sample"] == "1"
    assert bench.simulate(draft, dict(args, seeds=3, script="return null;"))["seed"] == 3

    def preview(spec, cover, snapshots, *, viewport):
        frame = snapshots["position"]
        assert viewport == (640, 320)
        assert frame["my_player_index"] == 1 and frame["move_count"] == 1
        assert frame["state"] == {} and "pieces" in frame["view"]
        return [{"size": viewport}], [{}, {"url": "data:image/jpeg;base64,AA=="}]

    monkeypatch.setattr(lab, "review_input", preview)
    args.update(screenshot=True, seat=1, width=640, height=320)
    result = bench.simulate(draft, args)
    assert isinstance(result, ToolImage)
    assert content_items(result)[1]["type"] == "inputImage"
    for bad in ({"width": 90000}, {"seat": 2}, {"seeds": 3}):
        with pytest.raises(ValueError):
            bench.simulate(draft, {**args, **bad})
