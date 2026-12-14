"""Copy a legacy carousel manifest's ordering into the current Firestore game records."""

import argparse
import json
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from game_platform.config import load_config
from game_platform.firestore_logging import LoggedFirestoreClient
from game_platform.game_catalog import COMPUTED_CATEGORIES, GameCatalog, game_categories
from game_platform.query_store import QueryStore


def plan_placements(games, manifest):
    categories = [row.id for row in game_categories() if row.id not in COMPUTED_CATEGORIES]
    playable = {game.id: game for game in games if game.published}
    manifest_ids = {row["id"]: row["games"] for row in manifest}
    assigned = defaultdict(list)
    for game in sorted(playable.values(), key=lambda game: (game.created_at, game.id), reverse=True):
        if game.category in categories:
            assigned[game.category].append(game.id)

    remaining = {game.id for game in playable.values() if game.category not in categories}
    rows = {}
    for category in categories:
        ids = [game_id for game_id in manifest_ids.get(category, ()) if game_id in remaining]
        remaining.difference_update(ids)
        rows[category] = assigned[category] + ids
    rows["miscellaneous"].extend(sorted(
        remaining, key=lambda game_id: (playable[game_id].name.casefold(), game_id)))

    placements = {}
    for category, ids in rows.items():
        for index, game_id in enumerate(ids):
            placements[game_id] = {
                "category": category,
                "popularity_score": 100 * (1 - index / max(1, len(ids) - 1)),
                "home_category_while_new": playable[game_id].category is not None,
            }
    for game in games:
        if game.id not in placements:
            placements[game.id] = {
                "category": game.category if game.category in categories else "miscellaneous",
                "popularity_score": 0,
                "home_category_while_new": True,
            }

    simulated = GameCatalog.build(replace(game, **placements[game.id]) for game in games)
    if any(simulated.rows[category] != tuple(ids) for category, ids in rows.items()):
        raise RuntimeError("The backfilled scores do not reproduce the legacy carousel order")
    return placements


def read_games(store):
    games, snapshots = [], {}
    after = None
    while True:
        page = store._run_query("games", [("deleted", "==", False)], limit=100,
                                after=after, transaction=None)
        for snapshot in page:
            raw = snapshot.to_dict()
            if raw.get("tombstone"):
                continue
            game = store._decode_game_metadata("games", raw["json"])
            if game.is_declarative:
                games.append(replace(game, import_package={"declarative_ui": {}}))
                snapshots[game.id] = (snapshot.reference, snapshot.update_time,
                                      raw.get("carousel_placement"))
        if len(page) < 100:
            return games, snapshots
        after = page[-1].id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--legacy-manifest", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config).firestore
    if not config.enabled:
        raise SystemExit("Firestore must be enabled in the configuration")
    manifest = json.loads(args.legacy_manifest.read_text(encoding="utf-8"))
    if not any(row.get("games") for row in manifest):
        raise SystemExit("Supply the legacy manifest with the existing game order")
    client = LoggedFirestoreClient(project=config.project_id or None, database=config.database)
    store = QueryStore(client, namespace=config.namespace)
    try:
        games, snapshots = read_games(store)
        if any(game.popularity_score is not None for game in games):
            raise SystemExit("Canonical scores already exist. Stop before replacing live placements.")
        placements = plan_placements(games, manifest)
        pending = [game_id for game_id, placement in placements.items()
                   if snapshots[game_id][2] != placement]
        print(json.dumps({"games": len(placements), "published": sum(game.published for game in games),
                          "updates": len(pending), "apply": args.apply}), flush=True)
        if not args.apply:
            return
        for start in range(0, len(pending), 100):
            batch = client.batch()
            for game_id in pending[start:start + 100]:
                ref, updated_at, _ = snapshots[game_id]
                batch.update(ref, {"carousel_placement": placements[game_id]},
                             option=client.write_option(last_update_time=updated_at))
            batch.commit()
        current, saved = read_games(store)
        if {game.id for game in current} != placements.keys() or any(
            saved[game_id][2] != placement for game_id, placement in placements.items()
        ):
            raise RuntimeError("Catalog changed during the backfill. Run the migration again.")
        print(f"Verified placement in Firestore for all {len(placements)} games.", flush=True)
    finally:
        store.close()
        client.close()


if __name__ == "__main__":
    main()
