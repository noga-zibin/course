"""Verify a private rebuild's source maps against the public CI artifact.

Set BUILDPLAY_PORTAL_SOURCE_MAPS to a new private directory outside the checkout
when running npm run build:portal. The entry script in manifest.json carries the
portalBundle ID, and metro-symbolicate can resolve offsets for a known script
using its listed map. Offset-only frames can have multiple candidate scripts.
Leave frames from bundles without a matching map unresolved.

Deployments rebuild against the exact tested artifact and retain the verified
maps under the root-only release-state directory. Look up the reported bundle
ID in directory names of the form <bundle>-<revision>. If matching releases
have different candidate scripts or yield different locations, leave the
offset unresolved.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import time


PRIVATE_ARCHIVE = Path("/opt/game-platform/release-state/portal-source-maps")
ARCHIVED_RELEASE = re.compile(r"[a-f0-9]{32}-[a-f0-9]{40}")
RETENTION_SECONDS = 7 * 24 * 60 * 60


def verified_bundle(artifact, maps, revision):
    manifest = json.loads((maps / "manifest.json").read_text())
    if manifest["commit"] != revision:
        raise ValueError("Source maps are from an unexpected revision")
    with tarfile.open(artifact, "r:gz") as web:
        for member in web:
            if member.name.lower().endswith(".map"):
                raise ValueError("The public artifact contains a source map")
            if not (member.isfile() or member.isdir()):
                raise ValueError("The public artifact contains a link or special file")
        version = json.load(web.extractfile("app/version.json"))
        entry = json.load(web.extractfile("app/entry.json"))
        if version["commit"] != revision:
            raise ValueError("The web artifact belongs to another revision")
        scripts = entry["scripts"] + entry["chunks"]
        if [file["url"] for file in manifest["files"]] != scripts:
            raise ValueError("The rebuilt script names differ from the tested artifact")
        for file in manifest["files"]:
            relative = file["url"].removeprefix("/static/app/")
            if not re.fullmatch(r"_expo/static/js/web/[\w.-]+\.js", relative):
                raise ValueError("Unexpected Portal script path")
            source = web.extractfile("app/" + relative).read()
            if re.search(rb"(?m)^[\t ]*//[#@][\t ]*sourceMappingURL=", source):
                raise ValueError("A public Portal script references a source map")
            if hashlib.sha256(source).hexdigest() != file["sha256"]:
                raise ValueError("The rebuilt script differs from the tested artifact")
            name = Path(relative).name + ".map"
            source_map = json.loads((maps / name).read_text())
            if file["name"] != name or source_map["version"] != 3 or not (
                source_map.get("mappings") or source_map.get("sections")
            ):
                raise ValueError("Missing or invalid Portal source map")
    match = re.fullmatch(r"/static/app/_expo/static/js/web/index-([a-f0-9]{32})\.js", entry["scripts"][0])
    if not match:
        raise ValueError("The entry script lacks a valid Portal bundle ID")
    return match[1]


def retain_bundle(artifact, maps, revision, archive, *, now=None):
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Invalid Portal revision")
    bundle = verified_bundle(artifact, maps, revision)
    archive.mkdir(mode=0o700, parents=True, exist_ok=True)
    if archive.is_symlink() or archive.stat().st_mode & 0o077:
        raise ValueError("Portal source-map archive must be private")

    destination = archive / f"{bundle}-{revision}"
    if destination.exists():
        verified_bundle(artifact, destination, revision)
    else:
        with tempfile.TemporaryDirectory(dir=archive) as staging:
            pending = Path(staging) / "release"
            pending.mkdir(mode=0o700)
            manifest = json.loads((maps / "manifest.json").read_text())
            for name in ("manifest.json", *(file["name"] for file in manifest["files"])):
                copy = pending / name
                shutil.copyfile(maps / name, copy)
                copy.chmod(0o600)
            verified_bundle(artifact, pending, revision)
            pending.rename(destination)

    now = time.time() if now is None else now
    # Touch the release entry on redeploy and keep at least three releases
    # even when the Portal has gone longer than a week between deployments.
    os.utime(destination, (now, now))
    releases = sorted(
        (item for item in archive.iterdir()
         if ARCHIVED_RELEASE.fullmatch(item.name) and not item.is_symlink() and item.is_dir()),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    for old in releases[3:]:
        if old != destination and old.stat().st_mtime <= now - RETENTION_SECONDS:
            shutil.rmtree(old)
    return bundle


if __name__ == "__main__":
    artifact, private_maps, commit = sys.argv[1:4]
    if sys.argv[4:] == ["--retain"]:
        bundle = retain_bundle(artifact, Path(private_maps), commit, PRIVATE_ARCHIVE)
        print(f"Retained private source maps for Portal bundle {bundle}.")
    elif not sys.argv[4:]:
        print(verified_bundle(artifact, Path(private_maps), commit))
    else:
        raise SystemExit("Unexpected Portal source-map arguments")
