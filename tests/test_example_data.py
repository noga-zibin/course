import json
import shutil
from pathlib import Path

from game_platform import example_data
from game_platform.json_file_store import JsonFileStore, read_snapshot
from game_platform.models import Match
from game_platform.store import Snapshot
from game_platform.tests.helpers import Api


def _build() -> Snapshot:
    return example_data.build(
        json.loads(example_data.OPERATIONS_FILE.read_text(encoding="utf-8"))
    )


def test_the_example_data_file_is_up_to_date() -> None:
    # Regenerate with: python -m game_platform.example_data
    assert read_snapshot(example_data.DEFAULT_OUTPUT) == _build()


def test_example_match_alerts_store_explicit_scope() -> None:
    snapshot = read_snapshot(example_data.DEFAULT_OUTPUT)
    scopes = {match.id: bool(match.club_id) for match in snapshot.matches}
    alerts = [entry for user in snapshot.users for entry in user.notifications if entry.match_id]
    assert alerts
    for alert in alerts:
        assert alert.match_id and alert.club_match is scopes[alert.match_id]


def test_generated_multiplayer_invites_are_deterministic_and_resolve_their_match() -> None:
    snapshot = _build()
    assert _build() == snapshot
    multiplayer = {m.id: m for m in snapshot.matches}
    assert {invite.match_id for invite in snapshot.invites} == set(multiplayer)
    assert len(snapshot.invites) == len({invite.token for invite in snapshot.invites})
    for invite in snapshot.invites:
        match = multiplayer[invite.match_id]
        assert invite.token == match.invite_code
        assert len(invite.token) == 4 and invite.token.islower() and invite.token.isalpha()
        assert invite.created_by_user_id == match.owner_user_id
        assert invite.created_at == match.created_at
        assert invite.expires_at is None
    # Read the actual generated file through the platform, so an updated JSON
    # fixture cannot merely claim a code without its durable Invite record.
    from game_platform.store import InMemoryStore
    api = Api(store=InMemoryStore.of_snapshot(read_snapshot(example_data.DEFAULT_OUTPUT)))
    for match in multiplayer.values():
        viewed = api.ok("GET", f"/invites/{match.invite_code}")
        assert viewed["match"]["id"] == match.id
        assert viewed["usable"] is (match.status == "waiting_for_players" and len(match.seats) < 2)


def test_example_data_does_not_include_runtime_experiment_tracking() -> None:
    snapshot = example_data.build(
        [
            {
                "op": "create_user",
                "id": "user1",
                "display_name": "user1",
                "password": "user1",
            }
        ]
    )

    assert snapshot.experiments == ()
    assert snapshot.experiment_assignments == ()
    assert snapshot.experiment_events == ()


def test_the_example_data_covers_many_match_states() -> None:
    snapshot = _build()
    users = {user.id: user.password for user in snapshot.users}
    assert users == {f"user{n}": f"user{n}" for n in range(1, 9)}
    assert [(game.id, game.version) for game in snapshot.game_versions] == [
        ("tictactoe", 1),
    ]

    def seats(match: Match) -> str:
        return " ".join(seat.user_id or "cpu" for seat in match.seats)

    def turn(match: Match) -> list[int] | None:
        return (
            None
            if match.turn_of_player_indices is None
            else sorted(match.turn_of_player_indices)
        )

    overview = [
        (
            match.id,
            match.status,
            match.end_reason,
            turn(match),
            seats(match),
        )
        for match in snapshot.matches
    ]
    assert overview == [
        ("ttt-ongoing", "ongoing", None, [1], "user2 user1"),
        ("ttt-x-won", "over", "finished", None, "user4 user2"),
        ("ttt-draw", "over", "finished", None, "user6 user5"),
        ("ttt-second-ongoing", "ongoing", None, [0], "user7 user3"),
        ("ttt-waiting", "waiting_for_players", None, None, "user4"),
        ("ttt-ready", "ongoing", None, [0], "user6 user8"),
    ]
    assert all(game.is_declarative for game in snapshot.game_versions)
    assert all(game.all_state_public for game in snapshot.game_versions)
    notifications = [entry for user in snapshot.users for entry in user.notifications]
    assert notifications
    assert len({entry.id for entry in notifications}) == len(notifications)



def test_the_server_can_use_the_example_data(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    shutil.copy(example_data.DEFAULT_OUTPUT, path)
    store = JsonFileStore(path)
    api = Api(store=store)
    api.passwords_by_user_id["user1"] = "user1"
    # user1 (O) has the move in ttt-ongoing, and cell 1 is free. The game
    # is server-side now: the move is just the cell, the server computes
    # the new board.
    response = api.request(
        "POST",
        "/matches/ttt-ongoing/moves",
        as_user="user1",
        json={"move": {"cell": 1}},
    )
    store.close()
    assert response.status_code == 201
    assert response.json()["state"]["board"][1] == 1
