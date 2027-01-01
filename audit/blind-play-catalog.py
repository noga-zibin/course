"""Write a private, single-game catalog from a pinned release or staged edit."""
import argparse
from dataclasses import replace
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

PUBLIC = "https://buildplay.fun"
AUTHORING = "http://127.0.0.1:8003"
MAX_BYTES = 2_000_000
MAX_COVER_BYTES = 120_000


class PinnedOrigin(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read(origin, path, *, limit=MAX_BYTES):
    handlers = [PinnedOrigin()]
    if origin == AUTHORING:
        handlers.append(ProxyHandler({}))
    with build_opener(*handlers).open(origin + path, timeout=30) as response:
        # Older authoring servers can silently ignore the strict query.
        if origin == AUTHORING and response.headers.get_all("X-BuildPlay-Current-Public-Base") != ["verified"]:
            raise ValueError("The authoring server did not verify the current public base")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Response exceeds the playtest package limit")
    return data


def public_game(game_id, version):
    path = f"/games/{game_id}/versions/{version}"
    game = json.loads(read(PUBLIC, path))
    if (game["id"], game["version"]) != (game_id, version) or not game["published"] or game["deleted"]:
        raise ValueError("The pinned release is not public")
    if game.get("cover_url"):
        svg = read(PUBLIC, path + "/cover", limit=MAX_COVER_BYTES).decode("utf-8")
        game["images"] = [{"caption": "Game cover", "svg": svg}]
    return game


def saved_game(path, game_id, version):
    with path.open("rb") as stream:
        original = stream.read(MAX_BYTES + 1)
    if len(original) > MAX_BYTES:
        raise ValueError("Saved snapshot exceeds the playtest package limit")
    game = json.loads(original)
    if isinstance(game, list) and len(game) == 1:
        game = game[0]
    if not isinstance(game, dict) or (game.get("id"), game.get("version")) != (game_id, version):
        raise ValueError("Saved snapshot does not match the pinned game")
    return {**game, "snapshot_source_sha256": hashlib.sha256(original).hexdigest()}


def capture_bytes(path, limit):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError("Expected a bounded capture file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
        if not os.path.samestat(info, os.fstat(stream.fileno())) or len(data) != info.st_size:
            raise ValueError("Capture file changed")
    return data


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate capture field")
    return obj


def captured_game(directory, pin, game_id, version):
    """Project already reviewed public bytes. This does not establish current publication."""
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError("Expected a capture directory")
    body = capture_bytes(directory / "body.json", MAX_BYTES)
    if hashlib.sha256(body).hexdigest() != pin:
        raise ValueError("Capture digest differs")
    game = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    if (not isinstance(game, dict) or game.get("id") != game_id or type(game.get("version")) is not int
            or game["version"] != version or version < 1 or game.get("published") is not True
            or game.get("deleted") is not False or game.get("renderer_type") != "declarative"):
        raise ValueError("Expected a single public release")
    if game.keys() & {"images", "snapshot_source_sha256", "staged_inputs_hash",
                      "submission_id", "inputs_hash", "projection"}:
        raise ValueError("Expected an unmodified public body")
    code = game.get("code")
    if not isinstance(code, str) or not code.strip() or code != game.get("client_code"):
        raise ValueError("Public client aliases differ")
    updated = game.get("updated_at")
    if (not isinstance(updated, str)
            or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:[0-5]\d)", updated)
            or datetime.fromisoformat(updated).utcoffset() is None):
        raise ValueError("Expected a public update time with offset")
    cover = capture_bytes(directory / "cover.svg", MAX_COVER_BYTES)
    cover_hash = hashlib.sha256(cover).hexdigest()
    if game.get("cover_url") != f"/games/{game_id}/versions/{version}/cover?v={cover_hash}":
        raise ValueError("Capture cover differs")
    game["snapshot_source_sha256"] = pin
    game["images"] = [{"caption": "Game cover", "svg": cover.decode("utf-8")}]
    return game, dict(game_id=game_id, base_version=version, base_updated_at=updated,
                      public_sha256=pin, cover_sha256=cover_hash)


def read_staged_edit(game_id, submission_id, inputs_hash, *, base_version=None, base_updated_at=None):
    from game_platform.game_traces import verify_deferred_edit_readback

    query = urlencode({"submission_id": submission_id, "require_current_public_base": "true"})
    package = json.loads(read(AUTHORING, "/game-test/submission?" + query))
    stored = verify_deferred_edit_readback(
        package, submission_id=submission_id, inputs_hash=inputs_hash, game_id=game_id,
        base_version=base_version, base_updated_at=base_updated_at,
    )
    return stored, package["created_at"]


def staged_game(game_id, version, submission_id, inputs_hash, *, base_version=None, base_updated_at=None):
    # Task worktrees need not be named game_platform.
    checkout = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "game_platform", checkout / "__init__.py", submodule_search_locations=[str(checkout)])
    package_module = importlib.util.module_from_spec(spec)
    sys.modules["game_platform"] = package_module
    spec.loader.exec_module(package_module)

    from game_platform.agent_import import GameImport, prepare
    from game_platform.e2e.catalog import catalog_game
    from game_platform.schemas import GameOut

    stored, created_at = read_staged_edit(
        game_id, submission_id, inputs_hash, base_version=base_version, base_updated_at=base_updated_at,
    )
    body = GameImport.model_validate(stored)
    # Compute the same canonical localization and display fields from the
    # already validated artifact. The disposable host runs the actual game.
    rendered = prepare(body, changed_fields={"translations", "walkthrough"})
    package_game = {
        "id": game_id, "version": version, "name": body.name, "description": body.description,
        "code": body.client_code, "server_code": body.server_code, "game_schemas": body.game_schemas(),
        "category": body.category, "popularity_score": body.popularity_score,
        "match_display": body.match_display.to_storage() if body.match_display else None,
        "all_state_public": body.all_state_public, "public_rules_state": body.all_state_public,
        "pass_and_play_handoff": body.pass_and_play_handoff,
        "alternative_names": body.alternative_names, "hidden_alternative_names": body.hidden_alternative_names,
        "allowed_player_counts": body.allowed_player_counts, "supported_match_kinds": body.supported_match_kinds,
        "allows_leave_mid_match": body.allows_leave_mid_match, "allows_join_mid_match": body.allows_join_mid_match,
        "walkthrough": body.walkthrough.model_dump() if body.walkthrough else None,
        "declarative_ui": body.declarative_ui, "game_logic_rules": body.rules, "game_ui_rules": body.ui_instructions,
        "tutorial_html": body.tutorial["html"], "tutorial_text": body.tutorial["text"],
        "translations": rendered["translations"], "images": body.images,
        "created_at": created_at, "updated_at": created_at,
    }
    output = GameOut.of(replace(catalog_game(package_game), import_package={
        **rendered, "public_rules_state": body.all_state_public,
    })).model_dump(mode="json")
    output["images"] = body.images
    output["staged_inputs_hash"] = inputs_hash
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game_id")
    parser.add_argument("version", type=int, help="Game version to emit in the catalog")
    parser.add_argument("output", type=Path)
    parser.add_argument("--submission-id", help=(
        "Read a staged edit with --inputs-hash. Even without base pins, the single loopback GET must "
        "confirm the base is currently public with exactly one X-BuildPlay-Current-Public-Base header "
        "set to 'verified'. No retry on older servers."
    ))
    parser.add_argument("--inputs-hash")
    parser.add_argument("--base-version", type=int, help="Verify the stage against this pinned base version")
    parser.add_argument("--base-updated-at", help="Verify the stage against this pinned base update time (ISO 8601)")
    parser.add_argument("--snapshot", type=Path,
                        help="An exact private baseline saved before a metadata revision")
    parser.add_argument("--capture", type=Path, action="append", metavar="DIR", help=(
        "Offline only. Use reviewed public DIR/body.json and its digest-bound DIR/cover.svg "
        "with --capture-sha256. Write a new private catalog and print JSON expectations. "
        "This does not check freshness or replace independent review."
    ))
    parser.add_argument("--capture-sha256", action="append", metavar="SHA256",
                        help="Lowercase SHA-256 of the exact raw UTF-8 body.json, required with --capture")
    args = parser.parse_args()
    capture = None
    if args.capture is not None or args.capture_sha256 is not None:
        directories, digests = args.capture or [], args.capture_sha256 or []
        if (len(directories) != 1 or len(digests) != 1
                or not re.fullmatch(r"[a-f0-9]{64}", digests[0])
                or any(value is not None for value in (args.snapshot, args.submission_id, args.inputs_hash,
                                                       args.base_version, args.base_updated_at))):
            parser.error("Use --capture and --capture-sha256 once together, without snapshot or stage options")
        capture = (directories[0], digests[0])
    if (not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", args.game_id) or args.version < 1 or
            bool(args.submission_id) != bool(args.inputs_hash) or (args.snapshot and args.submission_id) or
            args.submission_id and (not re.fullmatch(r"[a-f0-9]{32}", args.submission_id) or
                                    not re.fullmatch(r"[a-f0-9]{64}", args.inputs_hash))):
        parser.error("Provide a valid pinned game and, for a staged package, both submission ID and inputs hash")
    if ((args.base_version is not None and args.base_version < 1)
            or ((args.base_version is not None or args.base_updated_at is not None) and not args.submission_id)):
        parser.error("Base revision pins require a staged package and a positive base version if given")
    expectations = None
    try:
        if capture is not None:
            game, expectations = captured_game(*capture, args.game_id, args.version)
        elif args.snapshot:
            game = saved_game(args.snapshot, args.game_id, args.version)
        elif args.submission_id:
            game = staged_game(
                args.game_id, args.version, args.submission_id, args.inputs_hash,
                base_version=args.base_version, base_updated_at=args.base_updated_at,
            )
        else:
            game = public_game(args.game_id, args.version)
        if game.get("renderer_type") != "declarative":
            raise ValueError("Expected a declarative Portal game")
        game.pop("client_code", None)  # The public shape duplicates code.
        # Re-encoding also rejects nonfinite values, including overflow such as 1e999.
        payload = json.dumps([game], ensure_ascii=False, separators=(",", ":"),
                             allow_nan=expectations is None).encode("utf-8")
        if len(payload) > MAX_BYTES:
            raise ValueError("The playtest catalog is larger than supported")
        with os.fdopen(os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            out.write(payload)
        if expectations is not None:
            expectations["catalog_sha256"] = hashlib.sha256(payload).hexdigest()
            print(json.dumps(expectations, sort_keys=True, ensure_ascii=False, indent=2))
    except (HTTPError, OSError, ValueError, KeyError, RecursionError) as reason:
        # Never include an untrusted package, credentials, or candidate
        # identifiers in logs, even when the prepare gate rejects it.
        parser.exit(1, f"Could not prepare pinned playtest catalog ({type(reason).__name__}).\n")


if __name__ == "__main__":
    main()
