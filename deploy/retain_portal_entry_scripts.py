"""Keep immutable Expo assets available to older Portal pages."""

import json
import os
from pathlib import Path
import re
import sys
import time

ENTRY_PREFIX = "/static/app/"
ASSET_ARCHIVE = Path("/opt/game-platform/portal-assets")
HASHED_SCRIPT = re.compile(r"_expo/static/js/web/[a-zA-Z0-9_.-]+-[a-f0-9]{16,64}\.js")
HASHED_IMAGE = re.compile(r"assets/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\.[a-f0-9]{32}\.png")
RETENTION_SECONDS = 7 * 24 * 60 * 60
# Probe only the two most recent versions during deployment.
MAX_PREVIOUS_GENERATIONS = 2


def is_archivable_asset(relative: str) -> bool:
    return bool(HASHED_SCRIPT.fullmatch(relative) or HASHED_IMAGE.fullmatch(relative))


def archive_assets(app: Path, archive: Path, inherited: set[str], now: float) -> None:
    """Keep a week of outgoing assets. Hard links share mtimes with the original build."""
    archive.mkdir(parents=True, exist_ok=True)
    index = archive / "last-active.json"
    last_active = json.loads(index.read_text()) if index.exists() else {}

    # Walk from the app root without following directory symlinks.
    for source in app.rglob("*"):
        relative = source.relative_to(app).as_posix()
        if not is_archivable_asset(relative) or source.is_symlink() or not source.is_file():
            continue
        # Deployment probes carry old entry scripts into new directories.
        # These copies must not renew a retired script's lifetime.
        if ENTRY_PREFIX + relative in inherited:
            continue
        last_active[relative] = now
        target = archive / relative
        if target.parent.resolve() != target.parent.absolute():
            raise ValueError("Unexpected symlink in the Portal archive")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(source, target, follow_symlinks=False)
        except FileExistsError:
            if target.is_symlink() or not target.is_file():
                raise

    retained = {}
    for target in archive.rglob("*"):
        relative = target.relative_to(archive).as_posix()
        if not is_archivable_asset(relative) or target.is_symlink() or not target.is_file():
            continue
        # Pre-index archives have only their build timestamps.
        retired = last_active.get(relative, target.stat().st_mtime)
        if retired <= now - RETENTION_SECONDS:
            target.unlink()
        else:
            retained[relative] = retired
    pending = archive / ".last-active.tmp"
    pending.write_text(json.dumps(retained))
    pending.replace(index)


def hashed_scripts(scripts: list[str]) -> list[str]:
    return [
        url for url in scripts
        if url.startswith(ENTRY_PREFIX) and HASHED_SCRIPT.fullmatch(url.removeprefix(ENTRY_PREFIX))
    ]


def retain_entry_scripts(active_app: Path, next_app: Path, archive: Path, *, now: float | None = None) -> None:
    current = set(hashed_scripts(json.loads((next_app / "entry.json").read_text())["scripts"]))
    previous = []
    active_manifest = active_app / "entry.json"
    if active_manifest.is_file():
        previous.append(json.loads(active_manifest.read_text())["scripts"])
    inherited = set()
    history_manifest = active_app / "previous-entry.json"
    if history_manifest.is_file():
        history = json.loads(history_manifest.read_text())
        inherited.update(history["scripts"])
        previous.extend(history.get("generations", [history["scripts"]]))
    archive_assets(active_app, archive, inherited, time.time() if now is None else now)

    retained = []
    seen = current.copy()
    for generation in previous:
        scripts = []
        for url in hashed_scripts(generation):
            if url in seen:
                continue
            relative = url.removeprefix(ENTRY_PREFIX)
            # The archive determines eligibility. Probe the exact file served
            # by the outgoing release, including after a same-name rebuild.
            source = active_app / relative
            if source.is_symlink() or not source.is_file() or not (archive / relative).is_file():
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
    retain_entry_scripts(active, Path(sys.argv[2]), ASSET_ARCHIVE)
