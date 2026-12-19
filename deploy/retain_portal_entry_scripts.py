"""Keep immutable Expo assets available to older Portal pages."""

import json
import os
from pathlib import Path
import re
import sys

ENTRY_PREFIX = "/static/app/"
ASSET_ARCHIVE = Path("/opt/game-platform/portal-assets")
HASHED_SCRIPT = re.compile(r"_expo/static/js/web/[a-zA-Z0-9_.-]+-[a-f0-9]{16,64}\.js")
HASHED_IMAGE = re.compile(r"assets/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\.[a-f0-9]{32}\.png")
# Keep the release-local manifest and deployment probes bounded. Older scripts
# remain available from the shared archive even after a release is removed.
MAX_PREVIOUS_GENERATIONS = 2


def is_archivable_asset(relative: str) -> bool:
    return bool(HASHED_SCRIPT.fullmatch(relative) or HASHED_IMAGE.fullmatch(relative))


def archive_assets(app: Path, archive: Path) -> None:
    """Pin the outgoing release's entry points, lazy chunks and images once per hash."""
    # Walk from the app root without following directory symlinks.
    for source in app.rglob("*"):
        relative = source.relative_to(app).as_posix()
        if not is_archivable_asset(relative) or source.is_symlink() or not source.is_file():
            continue
        target = archive / relative
        if target.parent.resolve() != target.parent.absolute():
            raise ValueError("Unexpected symlink in the Portal archive")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(source, target, follow_symlinks=False)
        except FileExistsError:
            if target.is_symlink() or not target.is_file():
                raise


def hashed_scripts(scripts: list[str]) -> list[str]:
    return [
        url for url in scripts
        if url.startswith(ENTRY_PREFIX) and HASHED_SCRIPT.fullmatch(url.removeprefix(ENTRY_PREFIX))
    ]


def retain_entry_scripts(active_app: Path, next_app: Path) -> None:
    current = set(hashed_scripts(json.loads((next_app / "entry.json").read_text())["scripts"]))
    previous = []
    active_manifest = active_app / "entry.json"
    if active_manifest.is_file():
        previous.append(json.loads(active_manifest.read_text())["scripts"])
    history_manifest = active_app / "previous-entry.json"
    if history_manifest.is_file():
        history = json.loads(history_manifest.read_text())
        previous.extend(history.get("generations", [history["scripts"]]))

    retained = []
    seen = current.copy()
    for generation in previous:
        scripts = []
        for url in hashed_scripts(generation):
            if url in seen:
                continue
            relative = url.removeprefix(ENTRY_PREFIX)
            source = active_app / relative
            if source.is_symlink() or not source.is_file():
                continue
            target = next_app / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(source, target, follow_symlinks=False)
            except FileExistsError:
                pass
            scripts.append(url)
            seen.add(url)
        if not scripts:
            continue
        retained.append(scripts)
        if len(retained) == MAX_PREVIOUS_GENERATIONS:
            break
    (next_app / "previous-entry.json").write_text(json.dumps({
        "scripts": [url for generation in retained for url in generation],
        "generations": retained,
    }))


if __name__ == "__main__":
    # The tested-release workflow uses umask 077. The web worker needs to
    # traverse the public archive and read the recent entry manifest.
    os.umask(0o022)
    active = Path(sys.argv[1]).resolve()
    archive_assets(active, ASSET_ARCHIVE)
    retain_entry_scripts(active, Path(sys.argv[2]))
