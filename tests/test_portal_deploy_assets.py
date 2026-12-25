import functools
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import shutil
import tarfile
from threading import Thread
from urllib.request import urlopen

from fastapi.testclient import TestClient
import pytest

from game_platform import api
from game_platform.deploy.check_portal_source_maps import retain_bundle, verified_bundle
from game_platform.deploy.retain_portal_entry_scripts import RETENTION_SECONDS, retain_entry_scripts
from game_platform.deploy.verify_portal_startup import MATCH_SHELL, ScriptSources, verify_startup


def portal_map_fixture(tmp_path, revision, bundle, source_name):
    app = tmp_path / "app"
    bundle_dir = app / "_expo/static/js/web"
    bundle_dir.mkdir(parents=True)
    private_maps = tmp_path / "private"
    private_maps.mkdir(mode=0o700)
    archive = tmp_path / "web.tar.gz"
    filename = f"index-{bundle}.js"
    script = f"/static/app/_expo/static/js/web/{filename}"
    javascript = b"window.started = true;"
    script_file = bundle_dir / filename
    script_file.write_bytes(javascript)
    (app / "entry.json").write_text(json.dumps({"scripts": [script], "chunks": []}))
    (app / "version.json").write_text(json.dumps({"commit": revision}))
    map_file = private_maps / (filename + ".map")
    map_file.write_text(json.dumps({"version": 3, "mappings": "AAAA", "sources": [source_name], "names": []}))
    (private_maps / "manifest.json").write_text(json.dumps({"commit": revision, "files": [{
        "url": script, "name": map_file.name, "sha256": hashlib.sha256(javascript).hexdigest(),
    }]}))

    def package():
        with tarfile.open(archive, "w:gz") as output:
            output.add(app, arcname="app")

    package()
    return archive, private_maps, script_file, map_file, package


def test_private_portal_maps_match_the_tested_release(tmp_path):
    revision, bundle = "a" * 40, "b" * 32
    archive, private_maps, script_file, map_file, package = portal_map_fixture(
        tmp_path, revision, bundle, "startup.ts",
    )
    assert verified_bundle(archive, private_maps, revision) == bundle
    script_file.write_bytes(b"window.started = false;")
    package()
    with pytest.raises(ValueError, match="differs from the tested artifact"):
        verified_bundle(archive, private_maps, revision)
    shutil.copyfile(map_file, script_file.with_suffix(".js.map"))
    package()
    with pytest.raises(ValueError, match="public artifact contains a source map"):
        verified_bundle(archive, private_maps, revision)


def test_source_map_archive_keeps_the_release_for_a_previous_bundle(tmp_path):
    old_revision, old_bundle = "a" * 40, "b" * 32
    new_revision, new_bundle = "c" * 40, "d" * 32
    old_artifact, old_maps, _, old_map, _ = portal_map_fixture(
        tmp_path / "old", old_revision, old_bundle, "previous.ts",
    )
    new_artifact, new_maps, _, new_map, _ = portal_map_fixture(
        tmp_path / "new", new_revision, new_bundle, "current.ts",
    )
    archive = tmp_path / "archive"
    retain_bundle(old_artifact, old_maps, old_revision, archive)
    retain_bundle(new_artifact, new_maps, new_revision, archive)
    shutil.rmtree(old_maps)
    shutil.rmtree(new_maps)

    old_release = archive / f"{old_bundle}-{old_revision}"
    new_release = archive / f"{new_bundle}-{new_revision}"
    assert verified_bundle(old_artifact, old_release, old_revision) == old_bundle
    assert json.loads((old_release / old_map.name).read_text())["sources"] == ["previous.ts"]
    assert json.loads((new_release / new_map.name).read_text())["sources"] == ["current.ts"]
    assert archive.stat().st_mode & 0o777 == 0o700
    assert old_release.stat().st_mode & 0o777 == 0o700
    assert (old_release / old_map.name).stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="unexpected revision"):
        retain_bundle(old_artifact, new_release, old_revision, archive)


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

    retain_entry_scripts(active, next_app, tmp_path / "archive")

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
    retain_entry_scripts(next_app, same_app, tmp_path / "archive")
    assert (same_app / old_entry).read_text() == "Previous entry"

    newer_app = tmp_path / "newer-web-build"
    newer_entry = f"{bundle}/index-{'e' * 32}.js"
    add(newer_app, newer_entry, "New generation")
    add(newer_app, "entry.json", json.dumps({"scripts": [f"/static/app/{newer_entry}"]}))
    retain_entry_scripts(same_app, newer_app, tmp_path / "archive")
    assert (newer_app / next_entry).read_text() == "Rebuilt current entry"
    assert (newer_app / old_entry).read_text() == "Previous entry"

    latest_app = tmp_path / "latest-web-build"
    latest_entry = f"{bundle}/index-{'f' * 32}.js"
    add(latest_app, latest_entry, "Latest generation")
    add(latest_app, "entry.json", json.dumps({"scripts": [f"/static/app/{latest_entry}"]}))
    retain_entry_scripts(newer_app, latest_app, tmp_path / "archive")
    assert (latest_app / newer_entry).read_text() == "New generation"
    assert (latest_app / next_entry).read_text() == "Rebuilt current entry"
    assert not (latest_app / old_entry).exists()


def test_retention_starts_at_replacement_and_probe_links_do_not_extend_it(tmp_path):
    archive = tmp_path / "archive"
    bundle = "_expo/static/js/web"
    start = 2_000_000_000
    first = f"{bundle}/index-{'a' * 32}.js"
    second = f"{bundle}/index-{'b' * 32}.js"
    picture = f"assets/old.{'c' * 32}.png"

    def release(name, entry):
        app = tmp_path / name
        (app / bundle).mkdir(parents=True)
        (app / entry).write_text(name)
        (app / "entry.json").write_text(json.dumps({"scripts": ["/static/app/" + entry]}))
        return app

    old = release("old", first)
    (old / "assets").mkdir()
    (old / picture).write_bytes(b"old image")
    # A long-running release can have a build time well outside the window.
    os.utime(old / first, (1, 1))
    current = release("current", second)
    retain_entry_scripts(old, current, archive, now=start)
    same = release("same", second)
    retain_entry_scripts(current, same, archive, now=start + RETENTION_SECONDS - 1)
    assert (archive / picture).is_file()
    assert (same / first).is_file()
    latest = release("latest", second)
    retain_entry_scripts(same, latest, archive, now=start + RETENTION_SECONDS)
    assert not (archive / first).exists()
    assert not (archive / picture).exists()
    assert not (latest / first).exists()
    assert json.loads((latest / "previous-entry.json").read_text())["scripts"] == []
    assert (old / first).stat().st_mtime == 1
    assert (archive / second).is_file()
    assert (latest / second).read_text() == "latest"


def test_older_pages_can_load_entry_and_lazy_scripts_after_release_cleanup(tmp_path, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    monkeypatch.setattr(api, "_STATIC_DIR", static)
    archive = tmp_path / "archive"
    active = static / "app"
    bundle = "_expo/static/js/web"
    prefix = f"/static/app/{bundle}/"
    lazy = f"presentation-{'f' * 32}.js"
    picture = f"assets/assets/frames/frame.{'1' * 32}.png"
    entries = [f"index-{letter * 32}.js" for letter in "abcd"]
    for name in entries:
        release = tmp_path / name / "app"
        scripts = release / bundle
        scripts.mkdir(parents=True)
        (scripts / name).write_text(f"load('{name}')")
        (release / "entry.json").write_text(json.dumps({"scripts": [prefix + name]}))
        if active.exists():
            previous = active.resolve()
            retain_entry_scripts(previous, release, archive)
            active.unlink()
            shutil.rmtree(previous)
        else:
            (release / picture).parent.mkdir(parents=True)
            (release / picture).write_bytes(b"old image")
            (release / lazy).write_text("wrong directory")
            (scripts / lazy).write_text("render()")
            (scripts / "debug.js").write_text("unversioned")
            (scripts / f"link-{'e' * 32}.js").symlink_to(scripts / lazy)
            first_inode = (scripts / name).stat().st_ino
        active.symlink_to(release)

    assert not (active / bundle / entries[0]).exists()
    archived = archive / bundle
    assert (archived / entries[0]).stat().st_ino == first_inode
    assert {file.name for file in archived.iterdir()} == {*entries[:-1], lazy}
    (archived / entries[-1]).write_text("should never override the selected release")
    (archived / "debug.js").write_text("not public")
    link = f"link-{'e' * 32}.js"
    (archived / link).symlink_to(archived / lazy)
    with TestClient(api.create_app(portal_asset_archive=archive)) as client:
        for name in entries:
            response = client.get(prefix + name)
            assert response.status_code == 200
            assert "javascript" in response.headers["content-type"]
            assert response.text == f"load('{name}')"
        assert client.get("/static/app/" + picture).content == b"old image"
        assert client.get(prefix + lazy).text == "render()"
        assert client.get(prefix + "debug.js").status_code == 404
        assert client.get(prefix + link).status_code == 404
        assert client.get("/static/app/" + lazy).status_code == 404
        assert client.get(prefix + f"missing-{'0' * 32}.js").status_code == 404


def test_portal_startup_gate_across_asset_cutover(tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    match_shell = tmp_path / MATCH_SHELL.lstrip("/") / "index.html"
    match_shell.parent.mkdir(parents=True)
    shared_url = "/static/startup.js?v=1"
    (static / "startup.js").write_text("window.started = true;")

    def release(revision, scripts):
        app = tmp_path / revision
        for url in scripts:
            bundle = app / url.removeprefix("/static/app/")
            bundle.parent.mkdir(parents=True, exist_ok=True)
            bundle.write_text("window.bundleLoaded = true;")
        (app / "version.json").write_text(json.dumps({"commit": revision}))
        (app / "entry.json").write_text(json.dumps({"scripts": scripts}))
        (app / "previous-entry.json").write_text('{"scripts":[]}')
        return app

    def serve(app, scripts):
        public_app = static / "app"
        public_app.unlink(missing_ok=True)
        public_app.symlink_to(app)
        match_shell.write_text("".join(
            f'<script defer src="{url}"></script>' for url in [shared_url, *scripts]
        ))

    class MatchHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path == MATCH_SHELL:
                self.path += "/index.html"
            elif self.path == "/static/startup.js?v=1" and self.server.html_fallback:
                self.path = MATCH_SHELL + "/index.html"
            super().do_GET()

    prefix = "/static/app/_expo/static/js/web"
    old_url = f"{prefix}/index-{'a' * 32}.js"
    new_url = f"{prefix}/index-{'b' * 32}.js"
    second_url = f"{prefix}/vendor-{'c' * 32}.js"
    old = release("old", [old_url])
    new = release("new", [new_url, second_url])
    retain_entry_scripts(old, new, tmp_path / "archive")

    handler = functools.partial(MatchHandler, directory=tmp_path)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        server.html_fallback = False
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            serve(old, [old_url])
            assert verify_startup(origin, "old") == 2
            cached_page = ScriptSources()
            with urlopen(origin + MATCH_SHELL) as response:
                cached_page.feed(response.read().decode())

            serve(new, [new_url, second_url])
            assert verify_startup(origin, "new") == 4
            for url in cached_page.urls:
                with urlopen(origin + url) as response:
                    assert response.status == 200

            leaked_map = new / (new_url.removeprefix("/static/app/") + ".map")
            leaked_map.write_text('{}')
            with pytest.raises(ValueError, match="source map is publicly served"):
                verify_startup(origin, "new")
            leaked_map.unlink()

            second_script = new / second_url.removeprefix("/static/app/")
            second_script.unlink()
            with pytest.raises(ValueError, match="vendor-.*404"):
                verify_startup(origin, "new")
            second_script.write_text("window.secondBundleLoaded = true;")

            (new / old_url.removeprefix("/static/app/")).unlink()
            with pytest.raises(ValueError, match=f"index-{'a' * 32}.*404"):
                verify_startup(origin, "new")

            server.html_fallback = True
            with pytest.raises(ValueError, match="startup.*200 with text/html"):
                verify_startup(origin, "new")
            server.html_fallback = False

            serve(old, [old_url])
            assert verify_startup(origin, "old") == 2
        finally:
            server.shutdown()
            worker.join()
