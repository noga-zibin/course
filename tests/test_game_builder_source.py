import subprocess

import pytest

from game_platform import game_builder_source as core


def test_core_repository_refresh_pins_each_author_to_tracked_source(tmp_path, monkeypatch):
    upstream = tmp_path / "upstream"
    upstream.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(upstream), *args], check=True, capture_output=True)

    def commit(text):
        (upstream / "rules.js").write_text(text, encoding="utf-8")
        git("add", "rules.js", "alias")
        git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", text)

    git("init", "-b", "main")
    (upstream / "secret.txt").write_text("untracked", encoding="utf-8")
    (upstream / "alias").symlink_to("secret.txt")
    commit("original")
    monkeypatch.setattr(core, "CORE_REMOTE", upstream.as_uri())
    repository = core.CoreRepository(tmp_path / "core.git")
    original = repository.refresh()
    other = core.CoreRepository(repository.directory)
    assert other.refresh().commit == original.commit

    commit("updated")
    updated = other.refresh()

    assert updated.commit != original.commit
    assert original.read_file("core/rules.js", 1, 1)["text"] == "original"
    assert updated.read_file("core/rules.js", 1, 1)["text"] == "updated"
    assert {entry["name"] for entry in updated.list_directory("core", 0)["entries"]} == {"alias", "rules.js"}
    assert original.search("ORIGINAL")["matches"] == [
        {"path": "core/rules.js", "line": 1, "snippet": "original"}]
    assert not original.search("updated")["matches"]
    assert not original.search("secret")["matches"]
    assert not original.search("alias", filenames=True)["matches"]
    assert original.search("rules", filenames=True)["matches"] == [{"path": "core/rules.js"}]
    assert not original.search("--help")["matches"]
    for path in ("core/alias", "core/secret.txt", "core/../secret.txt", "core/.git/config"):
        with pytest.raises(core.CoreSourceError):
            updated.read_file(path, 1, 1)


def test_oversize_blob_rejected_before_loading(monkeypatch):
    snapshot = core.CoreSnapshot(None, "fixture")
    monkeypatch.setattr(snapshot, "_entries", lambda _: [("file", "100644", "blob", "id", 4 * 1024**2 + 1)])
    with pytest.raises(core.CoreSourceError, match="4 MiB"):
        snapshot.read_file("core/file", 1, 1)
