"""The data model carries server code.

A game has two parts — [server_code], the JavaScript the server runs in
QuickJS (docs/server-side-game-api.md) — alongside its client code, also
called [client_code]. Matches carry the seed their randomness derives
from and room for a pending leave preview; moves carry the game-defined
move and the mover's player id. Data written before these fields existed
must still load.
"""

import json
from pathlib import Path

from game_platform.json_file_store import JsonFileStore
from game_platform.tests.helpers import Api

def _server_code(moves_to_end: int) -> str:
    """A small valid v2 game (Phase 5: only passing server code can be
    published, so the model's test games must pass the random walks)."""
    return (
        "const game = {\n"
        "  newMatch(ctx) { return {state: 0, turn: [ctx.players[0].id]}; },\n"
        "  applyMove(state, playerId, move, ctx) {\n"
        "    if (typeof move !== 'object' || move === null || move.add !== 1)\n"
        "      throw new InvalidMove('send {add: 1}');\n"
        "    const count = state + 1;\n"
        f"    const over = count >= {moves_to_end};\n"
        "    const ids = ctx.players.map(p => p.id);\n"
        "    const result = {state: count, turn: over ? null\n"
        "      : [ids[(ids.indexOf(playerId) + 1) % ids.length]]};\n"
        "    if (over) {\n"
        "      const humans = ctx.players.filter(p => p.kind === 'human');\n"
        "      const share = Math.floor(ctx.pot / humans.length);\n"
        "      result.payouts = {};\n"
        "      humans.forEach((p, i) => {\n"
        "        result.payouts[p.id] = share + (i < ctx.pot - share * humans.length ? 1 : 0);\n"
        "      });\n"
        "    }\n"
        "    return result;\n"
        "  },\n"
        "  computerMove(state, playerId, ctx) { return {add: 1}; },\n"
        "  randomMove(state, playerId, ctx) { return {add: 1}; },\n"
        "  viewFor(state, playerId, ctx) { return state; },\n"
        "};"
    )


SERVER_CODE = _server_code(2)
SERVER_CODE_V2 = _server_code(3)
CLIENT_CODE = "<div>client</div>"


def _create_game(api: Api, owner: str, **changes):
    body = {
        "name": "V2 game",
        "allowed_player_counts": [2],
        "client_code": CLIENT_CODE,
        "server_code": SERVER_CODE,
    }
    body.update(changes)
    return api.create_game(body, owner)


def test_create_game_with_client_and_server_code(api: Api):
    owner = api.new_user("owner")
    game = _create_game(api, owner)
    assert game["code"] == CLIENT_CODE
    assert game["client_code"] == CLIENT_CODE
    assert game["server_code"] == SERVER_CODE
    assert api.ok("GET", f"/games/{game['id']}") == game


def test_complete_package_replaces_server_code_and_metadata_patch_preserves_it(api: Api):
    owner = api.new_user("owner")
    game = _create_game(api, owner, client_code=None, code=CLIENT_CODE)
    partial = api.request(
        "PATCH", f"/games/{game['id']}", as_user=owner,
        json={"server_code": SERVER_CODE_V2},
    )
    # The service fixture has no unit-test contract to validate this change.
    assert partial.status_code == 422
    original = api.platform._store.get_game(game['id'])
    changed = api.platform.import_agent_game(
         existing_game_id=original.id, name=original.name,
        description=original.description, rules=original.rules,
        code=original.code, server_code=SERVER_CODE_V2,
        game_schemas=original.game_schemas, import_package=original.import_package,
    )
    assert changed.version == 2 and changed.server_code == SERVER_CODE_V2
    redescribed = api.ok(
        "PATCH", f"/games/{game['id']}", as_user=owner,
        json={"description": "A new description"},
    )
    assert redescribed["version"] == changed.version
    assert redescribed["server_code"] == SERVER_CODE_V2
    assert api.request(
        "PATCH", f"/games/{game['id']}", as_user=owner,
        json={"client_code": "<div>new</div>"},
    ).status_code == 422


def test_match_max_loss_and_player_ids(api: Api):
    owner = api.new_user("owner", tokens=10)
    game = _create_game(api, owner)
    # The stake is taken when the match is created (Phase 4), so it must
    # fit the owner's pre-funded 10-token wallet.
    match = api.ok(
        "POST", "/matches", as_user=owner,
        json={"game_id": game["id"], "max_loss": 10},
    )
    assert match["bet_per_player"] == 10
    assert match["max_loss"] == 10
    # The match's seed keys every random draw in the match, so it is a
    # server secret and never appears in a response.
    assert "seed" not in match
    assert match["players"][0]["id"] == owner
    assert match["pending_leave_player_id"] is None
    assert match["pending_leave_payout"] is None

    solo_id = api.new_match(owner=owner, game_id=game["id"], num_computer_opponents=1)
    solo = api.ok("GET", f"/matches/{solo_id}", as_user=owner)
    assert [p["id"] for p in solo["players"]] == [owner, "computer-1"]
    assert "seed" not in solo


def test_json_store_round_trips_the_new_fields(tmp_path: Path):
    store = JsonFileStore(tmp_path / "data.json")
    import datetime as dt

    from game_platform.models import Game, GameRules, Match, Seat

    now = dt.datetime(2026, 10, 26, tzinfo=dt.timezone.utc)
    game = Game(
        id="g1", version=1,  name="Stored", description="",
        rules=GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False,
                        allows_join_mid_match=False),
        code=CLIENT_CODE, server_code=SERVER_CODE, created_at=now, updated_at=now,
    )
    store.add_game_version(game)
    match = Match(
        id="m1", game_id="g1", owner_user_id="u1", game_version=1,
        status="waiting_for_players",
        seats=(Seat(player_index=0, kind="human", user_id="u1"),
               Seat(player_index=1, kind="computer", user_id=None)),
        state=None, turn_of_player_indices=None, end_reason=None, moves=(),
        hidden_for_user_ids=frozenset(), created_at=now, updated_at=now,
        seed=12345, pending_leave={"player_id": "u1", "payout": 40,
                                   "state": {"secret": True}},
    )
    store.put_match(match)
    store.flush()

    reopened = JsonFileStore(tmp_path / "data.json")
    assert reopened.get_game("g1").server_code == SERVER_CODE
    loaded = reopened.get_match("m1")
    assert loaded.seed == 12345
    assert loaded.pending_leave == {
        "player_id": "u1", "payout": 40, "state": {"secret": True},
    }
    assert loaded.player_id_of(loaded.seats[1]) == "computer-1"
    assert loaded.seat_of_player_id("u1") == loaded.seats[0]
    # The file on disk really carries the fields (not just defaults).
    on_disk = json.loads((tmp_path / "data.json").read_text())
    assert "server_code" in json.dumps(on_disk)


def test_old_json_data_without_the_new_fields_still_loads(tmp_path: Path):
    # A data file in the shape written before Phase 2: no server_code, no
    # seed, no pending_leave, moves without move/player_id.
    import datetime as dt

    from game_platform.models import Game, GameRules, Match, Seat
    from game_platform.store import Snapshot
    from game_platform.json_file_store import write_snapshot

    now = dt.datetime(2026, 10, 20, tzinfo=dt.timezone.utc)
    game = Game(
        id="g1", version=1,  name="Old", description="",
        rules=GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False,
                        allows_join_mid_match=False),
        code="<p>old</p>", created_at=now, updated_at=now,
    )
    path = tmp_path / "data.json"
    write_snapshot(path, Snapshot(
        users=(), game_versions=(game,), deleted_game_ids=(), matches=(),
    ))
    contents = json.loads(path.read_text())
    # Strip the new keys to simulate a pre-Phase-2 file.
    def strip(obj):
        if isinstance(obj, dict):
            return {k: strip(v) for k, v in obj.items()
                    if k not in ("server_code", "seed", "pending_leave",
                                 "move", "player_id")}
        if isinstance(obj, list):
            return [strip(v) for v in obj]
        return obj
    path.write_text(json.dumps(strip(contents)))

    store = JsonFileStore(path)
    loaded = store.get_game("g1")
    assert loaded is not None
    assert loaded.server_code is None
