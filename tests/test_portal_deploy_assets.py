import json

from game_platform.deploy.retain_portal_entry_scripts import retain_entry_scripts


def test_portal_deploy_keeps_two_previous_hashed_entry_scripts(tmp_path):
    active = tmp_path / "active"
    next_app = tmp_path / "next"
    bundle = "_expo/static/js/web"
    old_entry = f"{bundle}/index-{'a' * 32}.js"
    older_entry = f"{bundle}/index-{'b' * 32}.js"
    shared_entry = f"{bundle}/vendor-{'c' * 32}.js"
    next_entry = f"{bundle}/index-{'d' * 32}.js"

    def add(app, relative, content):
        path = app / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    add(active, old_entry, "Previous entry")
    add(active, older_entry, "Entry retained from an older deployment")
    add(active, shared_entry, "Shared entry")
    add(next_app, next_entry, "Current entry")
    add(next_app, shared_entry, "Shared entry")
    current_before = (next_app / shared_entry).stat().st_ino
    active_manifest = {"scripts": [f"/static/app/{old_entry}", f"/static/app/{shared_entry}", "/static/app/index.js"]}
    next_manifest = {"scripts": [f"/static/app/{next_entry}", f"/static/app/{shared_entry}"]}
    add(active, "index.js", "Non-versioned file")
    add(active, "entry.json", json.dumps(active_manifest))
    add(next_app, "entry.json", json.dumps(next_manifest))

    retain_entry_scripts(active, next_app)

    assert (next_app / old_entry).read_text() == "Previous entry"
    assert not (next_app / older_entry).exists()
    assert not (next_app / "index.js").exists()
    assert (next_app / shared_entry).stat().st_ino == current_before
    assert json.loads((next_app / "entry.json").read_text()) == next_manifest

    # An already-deployed release records only its immediately preceding scripts.
    add(next_app, "previous-entry.json", json.dumps({"scripts": [f"/static/app/{old_entry}"]}))
    same_app = tmp_path / "unchanged-web-build"
    add(same_app, next_entry, "Rebuilt current entry")
    add(same_app, shared_entry, "Shared entry")
    add(same_app, "entry.json", json.dumps(next_manifest))
    retain_entry_scripts(next_app, same_app)
    assert (same_app / old_entry).read_text() == "Previous entry"

    newer_app = tmp_path / "newer-web-build"
    newer_entry = f"{bundle}/index-{'e' * 32}.js"
    add(newer_app, newer_entry, "New generation")
    add(newer_app, "entry.json", json.dumps({"scripts": [f"/static/app/{newer_entry}"]}))
    retain_entry_scripts(same_app, newer_app)
    assert (newer_app / next_entry).read_text() == "Rebuilt current entry"
    assert (newer_app / old_entry).read_text() == "Previous entry"

    latest_app = tmp_path / "latest-web-build"
    latest_entry = f"{bundle}/index-{'f' * 32}.js"
    add(latest_app, latest_entry, "Latest generation")
    add(latest_app, "entry.json", json.dumps({"scripts": [f"/static/app/{latest_entry}"]}))
    retain_entry_scripts(newer_app, latest_app)
    assert (latest_app / newer_entry).read_text() == "New generation"
    assert (latest_app / next_entry).read_text() == "Rebuilt current entry"
    assert not (latest_app / old_entry).exists()
