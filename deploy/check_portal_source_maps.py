"""Verify a private rebuild's source maps against the public CI artifact.

Set BUILDPLAY_PORTAL_SOURCE_MAPS to a new private directory outside the checkout
when running npm run build:portal. The entry script in manifest.json carries the
portalBundle ID, and metro-symbolicate can resolve offsets for a known script
using its listed map. Offset-only frames can have multiple candidate scripts.
Leave frames from bundles without a matching map unresolved.
"""

import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile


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


if __name__ == "__main__":
    archive, private_maps, commit = sys.argv[1:]
    print(verified_bundle(archive, Path(private_maps), commit))
