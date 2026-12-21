"""Prepare the next release's public language responses while production serves."""

import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

from game_platform.firestore_logging import LoggedFirestoreClient
from pydantic import TypeAdapter

from game_platform import i18n
from game_platform.api import _encode_game_bundle, preload_legacy_catalog
from game_platform.config import load_config
from game_platform.game_catalog import GameCatalog
from game_platform.models import Game
from game_platform.public_payload import PublicPayload
from game_platform.query_store import QueryStore
from game_platform.service import GamePlatform

logger = logging.getLogger(__name__)
_catalog_games = TypeAdapter(list[Game])


def _fingerprint(client, namespace):
    # Compare document versions, including removals, without fetching bodies.
    # Legacy namespaces can still read individual translation rows.
    digest = hashlib.sha256()
    meta = client.collection(f"{namespace}_meta").document("translations").get()
    kinds = ["games", "translation_bundles", "app_content"]
    if not (meta.to_dict() or {}).get("bundled"):
        kinds.append("translations")
    for kind in kinds:
        digest.update(kind.encode())
        for row in client.collection(f"{namespace}_{kind}").select([]).order_by("__name__").stream():
            digest.update(json.dumps([row.id, row.update_time.timestamp_pb().ToJsonString()]).encode())
    return digest.hexdigest()


def prepare(config_path, revision):
    config = load_config(config_path)
    if not config.firestore.enabled:
        return
    db = config.firestore
    client = LoggedFirestoreClient(project=db.project_id or None, database=db.database)
    # Historical versions are scanned once for diagnostics during preparation.
    store = QueryStore(client, namespace=db.namespace, read_cache_bytes=64 * 1024 * 1024)
    path = config_path.with_suffix(".startup.zip")
    try:
        fingerprint = _fingerprint(client, db.namespace)
        from game_platform.app_content import Content
        Content(client, db.namespace).load()
        # Construction runs the normal schema diagnostic. No writer, HTTP server,
        # notification delivery, translation provider or game worker is started.
        platform = GamePlatform(store=store)
        with tempfile.TemporaryDirectory(dir=path.parent) as staging:
            pending = Path(staging) / "cache.zip"
            with ZipFile(pending, "w") as archive:
                # Keep the public text and cover from the same header scan.
                # Restoring the deployment must not require another database read.
                platform.game_catalog()
                games = list(store.builder_games().values())
                archive.writestr("catalog", _catalog_games.dump_json(games))
                partial = []
                render = platform.startup_bundle_renderer()
                for code in i18n.LOCALE_CODES:
                    bundle = render(code)
                    archive.writestr(code, _encode_game_bundle(bundle, code).body)
                    if bundle.status in ("partial", "unavailable"):
                        partial.append(code)
                archive.writestr("tables", json.dumps([
                    [game, version, table] for (game, version), (table,) in platform._bundle_tables.items()
                ]))
                archive.writestr("manifest", json.dumps({
                    "revision": revision, "database": [db.project_id, db.database, db.namespace],
                    "fingerprint": fingerprint, "partial": partial, "prepared": time.time(),
                }))
            pending.chmod(0o600)
            os.replace(pending, path)
    finally:
        store.close()
        client.close()


def open_prepared(config_path, db):
    if config_path is None:
        return None
    path = config_path.with_suffix(".startup.zip")
    if not path.exists():
        return None
    archive = None
    try:
        archive = ZipFile(path)
        manifest = json.loads(archive.read("manifest"))
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True,
        ).strip()
        if (manifest["revision"] == revision and 0 <= time.time() - manifest["prepared"] < 600
                and manifest["database"] == [db.project_id, db.database, db.namespace]):
            return archive
    except Exception:
        logger.exception("Could not open deployment cache")
    if archive is not None:
        archive.close()
    return None


def still_current(archive, client, namespace):
    return _fingerprint(client, namespace) == json.loads(archive.read("manifest"))["fingerprint"]


def restore(archive, platform, client, namespace):
    manifest = json.loads(archive.read("manifest"))
    tables = json.loads(archive.read("tables"))
    # Source string tables belong to immutable versions. Catalog membership,
    # visibility and translations can change right up to the old writer's exit.
    platform._bundle_tables.update({(game, version): (table,) for game, version, table in tables})
    if _fingerprint(client, namespace) != manifest["fingerprint"]:
        logger.info("Public data changed during deployment; rebuilding language responses")
        return False
    payloads = {code: PublicPayload.build(archive.read(code)) for code in i18n.LOCALE_CODES}
    games = _catalog_games.validate_json(archive.read("catalog"))
    catalog = GameCatalog.build(games)
    # Recent play changes independently of the prepared catalog and translations.
    catalog.weekly_players.update(platform._store.list_weekly_players())
    from game_platform.agent_reference import project_games
    platform._store.seed_game_catalog(catalog, builder_games=project_games(games, catalog))
    preload_legacy_catalog(platform, catalog)
    for code, payload in payloads.items():
        platform._store.seed_language_bundle(
            code, payload, refresh_on_read=platform._translation.enabled and code in manifest["partial"],
        )
    logger.info("Restored prepared catalog with %d games and %d language bundles", len(games), len(payloads))
    return True


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), sys.argv[2])
