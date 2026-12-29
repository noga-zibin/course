"""Snapshot public, version-pinned game packages for the disposable browser audit."""
import json
import argparse
import tarfile
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen

ORIGIN = "https://buildplay.fun"


def get(path):
    with urlopen(ORIGIN + path, timeout=90) as response:
        return json.load(response)


def ref(game):
    return f'{game["id"]}@{game["version"]}'


def saved_games(archive, selection):
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.getmember("game-catalog.json")
        if not member.isfile():
            raise ValueError("Expected a regular catalog file")
        with tar.extractfile(member) as source:
            games = json.load(source)
    if selection:
        ids = {value.strip() for value in selection.split(",")}
        games = [game for game in games if game["id"] in ids]
        if {game["id"] for game in games} != ids:
            raise ValueError("A requested game is missing from the saved snapshot")
    if not games or len({game["id"] for game in games}) != len(games):
        raise ValueError("Expected a nonempty snapshot with unique game IDs")
    return games


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--game', default='')
    parser.add_argument('--snapshot', type=Path)
    args = parser.parse_args()
    if args.snapshot:
        games = saved_games(args.snapshot, args.game)
        args.output.write_text(json.dumps(games, separators=(",", ":")), encoding="utf-8")
        print(f"Reused {len(games)} games from the saved catalog")
        return
    selection = [value.strip() for value in args.game.split(",") if value.strip()]
    if args.game and not selection:
        parser.error("Expected at least one game ID")
    catalog = sorted([get('/games/' + quote(key, safe='')) for key in selection] if selection else get("/games"), key=ref)
    refs = [ref(game) for game in catalog]
    if not refs or len(set(refs)) != len(refs):
        raise ValueError("Expected a nonempty catalog with unique versions")
    games = []
    for offset in range(0, len(refs), 12):
        batch = refs[offset:offset + 12]
        packages = get("/games/versions?" + urlencode({"refs": ",".join(batch)}))
        if [ref(game) for game in packages] != batch:
            raise ValueError(f"Incomplete catalog batch: {batch}")
        for game in packages:
            game.pop("client_code", None)  # /games/versions duplicates code here.
            games.append(game)
    args.output.write_text(json.dumps(games, separators=(",", ":")), encoding="utf-8")
    print(f"Snapshotted {len(games)} published games")


if __name__ == "__main__":
    main()
