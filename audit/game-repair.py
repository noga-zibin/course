"""Apply reviewed game diffs to exact public versions and prepare release traces."""
import argparse
import copy
import json
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen

from game_platform.agent_import import GameImport
from game_platform.declarative_ui import client_document
from game_platform.game_traces import RESOLUTIONS, canonical_json
from game_platform.tools.publish_declarative_games import offered_events, publication_configurations, play_trace, scene_event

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
    if source := repair.get("ui_source"):
        if spec["ui_code"] != (REPAIRS.parent / "declarative" / source).read_text(encoding="utf-8"):
            raise ValueError("The repair patch and authored reducer differ")
    fields = {"declarative_ui": spec}
    if patched_server != server_source:
        fields["server_code"] = patched_server
    if patched_schemas != schemas:
        fields["game_schemas"] = patched_schemas
    if strings := repair.get("strings"):
        (dictionary,) = re.findall(r"^const DICT = new Set\((\[[^\n]+\])\);$", game["server_code"], re.MULTILINE)
        marker = "__RULES_DICTIONARY__"
        if spec["ui_code"].count(marker) != 1:
            raise ValueError("Expected one rules dictionary placeholder")
        spec["ui_code"] = spec["ui_code"].replace(marker, json.dumps(json.loads(dictionary)))
        translations = copy.deepcopy(game["translations"])
        for locale, translation in translations.items():
            translation["client_strings"]["claim_rejected"] = strings[locale]
        spec["strings"]["claim_rejected"] = strings[game.get("language", "en")]
        fields["translations"] = translations
    return fields


def prepare(repair, out, archive):
    url = f'https://buildplay.fun/games/{repair["id"]}/versions/{repair["version"]}'
    with urlopen(url, timeout=90) as response:
        game = json.load(response)
    fields = update_fields(game, repair, archive)
    game.update(fields)
    game.pop("client_code", None)
    game["code"] = client_document(game["declarative_ui"])
    game["version"] += 1
    (out / "game-catalog.json").write_text(json.dumps([game], ensure_ascii=False), encoding="utf-8")


def tap_sequence(ui, message, frame, move, ids):
    for ident in ids:
        event = {"type": "tap", "id": ident}
        if event not in offered_events(frame["scene"]):
            raise ValueError(f"The game did not offer {ident!r} for {move!r}")
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    if canonical_json(frame.get("make_move")) != canonical_json(move):
        raise ValueError(f"The game did not emit {move!r} after {ids!r}")
    return frame


def azul_event(ui, message, frame, move):
    skip_recap = {"type": "tap", "id": "recap_skip"}
    if skip_recap in offered_events(frame["scene"]):
        frame = ui.reduce({"type": "ui_event", "event": skip_recap, "state_changed": message},
                          frame.get("local_state"))
    view = message["view"]
    color = move["color"]
    if move["from"] == "center":
        source = f'ct_{view["center"].index(color)}'
    else:
        index = move["index"]
        source = f't_{index}_{view["factories"][index].index(color)}'
    target = "fl_pad" if move["line"] == 5 else f'pl_{move["line"]}_0'
    return tap_sequence(ui, message, frame, move, [source, target])


def splendor_event(ui, message, frame, move):
    def card(selection):
        return f'c_{selection["tier"]}_{selection["slot"]}'

    if "take3" in move:
        ids = [f"gem_{color}" for color in move["take3"]] + ["take"]
    elif "take2" in move:
        ids = [f'gem_{move["take2"]}'] * 2 + ["take"]
    elif "reserve" in move:
        selection = move["reserve"]
        ids = ["mode_reserve", f'deck_{selection["tier"]}' if selection["slot"] == 4 else card(selection)]
    elif "buy" in move:
        selection = move["buy"]
        ids = [f'r_{selection["index"]}' if selection["from"] == "reserved" else card(selection)]
    elif "discard" in move:
        ids = [f'mytok_{move["discard"]}']
    elif "noble" in move:
        ids = [f'n_{move["noble"]}']
    else:
        ids = ["pass"]
    return tap_sequence(ui, message, frame, move, ids)


def metro_event(ui, message, frame, move):
    if "place" in move:
        ids = [f't-cell-{move["place"]}', "build"]
    else:
        ids = ["stockpile" if move.get("draw") else "pass"]
    return tap_sequence(ui, message, frame, move, ids)


def zendo_event(ui, message, frame, move):
    if move["action"] == "guess":
        rule = move["rule"]
        ids = ["mode-guess", *(["rules-next"] * (rule // 4)), f"guess-{rule}", "confirm_guess"]
    elif move["action"] == "build":
        ids = []
        for piece in move["pieces"]:
            ids.extend([f"color-{piece // 9}", f"pal-{piece}"])
        ids.append("confirm_build")
    else:
        return scene_event(ui, message, frame, move)
    return tap_sequence(ui, message, frame, move, ids)


def wheel_event(ui, message, frame, move):
    if move["action"] != "solve":
        return scene_event(ui, message, frame, move)
    keys = ["key-space" if char == " " else f"key-{char}" for char in move["answer"]]
    return tap_sequence(ui, message, frame, move, ["spell_start", *keys, "solve_confirm"])


def scattergories_event(ui, message, frame, move):
    for index, answer in enumerate(move["answers"]):
        field = f"ans{index}"
        event = {"type": "change", "id": field, "value": answer}
        if event not in offered_events(frame["scene"], {field: answer}):
            raise ValueError(f"Missing editable field {field}")
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return tap_sequence(ui, message, frame, move, ["submit_answers", "confirm_submit"])


def record_traces(out):
    (game,) = json.loads((out / "game-catalog.json").read_text())
    body = GameImport.model_construct(
        server_code=game["server_code"], declarative_ui=game["declarative_ui"],
        allowed_player_counts=game["allowed_player_counts"], all_state_public=game.get("public_rules_state", False),
        unit_tests={name + "_schema": schema for name, schema in game["game_schemas"].items()},
    )
    find_event = {
        "Azul": azul_event, "Splendor": splendor_event, "Metro": metro_event,
        "Wheel of Fortune": wheel_event, "Zendo": zendo_event, "Scattergories": scattergories_event,
    }.get(game["name"], scene_event)
    sessions = []
    for i, (mode, count, seat) in enumerate(publication_configurations(body)):
        trace, observations = play_trace(body, seed=903 + i, mode=mode,
                                         human_seat=seat, num_players=count, find_event=find_event)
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
    else:
        if args.archive is None:
            parser.error("preparing a repair requires --archive")
        archive = args.archive.resolve()
        prepare(load_repair(archive, args.patch), args.out, archive)


if __name__ == "__main__":
    main()
