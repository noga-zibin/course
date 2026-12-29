"""Apply reviewed game diffs to exact public versions and prepare release traces."""
import argparse
import base64
import copy
import gzip
import io
import os
import re
import json
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen

from game_platform.agent_import import GameImport
from game_platform.declarative_ui import client_document
from game_platform.game_traces import RESOLUTIONS
from game_platform.tools.game_ui_driver import play_trace, publication_configurations


def load_repair(archive, patch_name):
    return next(row for row in json.loads((archive / "chaos-audit.json").read_text())
                if row["patch"] == patch_name)


def update_fields(game, repair, archive):
    spec = copy.deepcopy(game["declarative_ui"])
    schemas = game["game_schemas"]
    with tempfile.TemporaryDirectory() as working_dir:
        directory = Path(working_dir)
        ui = directory / "ui.js"
        server = directory / "server.js"
        boards = directory / "boards.json"
        boards.write_text(json.dumps(spec["boards"], ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        viewport = directory / "viewport.json"
        viewport.write_text(json.dumps(spec["viewport"], sort_keys=True, indent=2) + "\n", encoding="utf-8")
        schema_file = directory / "game-schemas.json"
        ui.write_text(spec["ui_code"].rstrip("\n") + "\n", encoding="utf-8")
        server_source = game["server_code"].rstrip("\n") + "\n"
        server.write_text(server_source, encoding="utf-8")
        schema_file.write_text(json.dumps(schemas, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                               encoding="utf-8")
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(archive / repair["patch"])],
                       cwd=working_dir, check=True, stdout=subprocess.DEVNULL)
        spec["ui_code"] = ui.read_text(encoding="utf-8")
        spec["boards"] = json.loads(boards.read_text(encoding="utf-8"))
        spec["viewport"] = json.loads(viewport.read_text(encoding="utf-8"))
        patched_server = server.read_text(encoding="utf-8")
        patched_schemas = json.loads(schema_file.read_text(encoding="utf-8"))
    fields = {"declarative_ui": spec}
    if patched_server != server_source:
        fields["server_code"] = patched_server
    if patched_schemas != schemas:
        fields["game_schemas"] = patched_schemas
    return fields


def public_edit(ref, encoded):
    """Accept public edits without putting game-specific content in the repository."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}@[1-9][0-9]*", ref):
        raise ValueError("Expected a game ID@version")
    game_id, version = ref.split("@")
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as source:
        data = source.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("Candidate too large")
    fields = json.loads(data)
    if not isinstance(fields, dict) or not fields.keys() <= {
        "declarative_ui", "server_code", "translations", "game_ui_rules", "tutorial_html", "tutorial_text",
    }:
        raise ValueError("Expected only public presentation, translation or rules fields")
    return {"id": game_id, "version": int(version)}, fields


def prepare(repair, out, archive=None, fields=None):
    url = f'https://buildplay.fun/games/{repair["id"]}/versions/{repair["version"]}'
    with urlopen(url, timeout=90) as response:
        game = json.load(response)
    if game["id"] != repair["id"] or game["version"] != repair["version"]:
        raise ValueError("Unexpected versioned game")
    if fields is None:
        fields = update_fields(game, repair, archive)
    game.update(fields)
    game.pop("client_code", None)
    game["code"] = client_document(game["declarative_ui"])
    game["version"] += 1
    (out / "game-catalog.json").write_text(json.dumps([game], ensure_ascii=False), encoding="utf-8")


def record_traces(out):
    (game,) = json.loads((out / "game-catalog.json").read_text())
    body = GameImport.model_construct(
        server_code=game["server_code"], declarative_ui=game["declarative_ui"],
        allowed_player_counts=game["allowed_player_counts"], all_state_public=game.get("public_rules_state", False),
        unit_tests={name + "_schema": schema for name, schema in game["game_schemas"].items()},
    )
    sessions = []
    for i, (mode, count, seat) in enumerate(publication_configurations(body)):
        trace, observations = play_trace(body, seed=903 + i, mode=mode,
                                         human_seat=seat, num_players=count)
        config = {"num_players": count, "resolution": RESOLUTIONS[i % len(RESOLUTIONS)]["label"],
                  "orientation": "vertical" if i % 2 == 0 else "horizontal", "human_player_index": seat}
        observation = (next(row for row in observations if row["player_index"] == seat)
                       if mode == "against_computers" else None)
        sessions.append({"mode": mode, "config": config, "trace": trace, "observation": observation})
        print(f'{game["name"]}: {mode} with {count} seats, {len(trace["moves"])} moves', flush=True)
    (out / "publication-traces.json").write_text(json.dumps(sessions, separators=(",", ":")), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", help="Patch filename listed in the archive manifest")
    parser.add_argument("--archive", type=Path, help="Directory containing the reviewed patch and manifest")
    parser.add_argument("out", type=Path)
    parser.add_argument("--traces", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.traces:
        record_traces(args.out)
    elif encoded := os.environ.get("PUBLIC_CANDIDATE"):
        repair, fields = public_edit(args.patch, encoded)
        prepare(repair, args.out, fields=fields)
    else:
        if args.archive is None:
            parser.error("preparing a repair requires --archive")
        archive = args.archive.resolve()
        prepare(load_repair(archive, args.patch), args.out, archive)


if __name__ == "__main__":
    main()
