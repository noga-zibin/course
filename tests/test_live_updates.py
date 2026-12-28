"""Socket scope, commit ordering and worker-initiated changes."""
import datetime as dt
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from game_platform.scaling_service import ScalablePlatform
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def ticket(api, player=None, match=None):
    response = api.request("POST", "/v2/live-ticket", as_user=player, json={"match_id": match})
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    return response.json()["token"]


def test_timed_file_store_delivers_board_updates(tmp_path):
    from game_platform.json_file_store import JsonFileStore
    from game_platform.observability import Monitor, TimedStore

    store = JsonFileStore(tmp_path / "data.json")
    try:
        api = Api(store=TimedStore(store, Monitor()))
        host, opponent = api.new_user("Host"), api.new_user("Opponent")
        match = api.new_match(owner=host, game_id=api.new_game(owner=host, allowed_player_counts=(2,)))
        with api.client.websocket_connect("/v2/live") as socket:
            socket.send_text(ticket(api, match=match))
            assert socket.receive_text() == "ready"
            api.ok("POST", f"/matches/{match}/join", as_user=opponent)
            assert socket.receive_text() == "board"
    finally:
        store.close()


def test_public_board_ticket_cannot_be_reused_or_receive_private_events(api: Api):
    host, opponent = api.new_user("Host"), api.new_user("Opponent")
    match = api.new_match(owner=host, game_id=api.new_game(owner=host, allowed_player_counts=(2,)))
    assert api.request("POST", "/v2/live-ticket", json={"user_id": host}).status_code == 401
    assert api.request("POST", "/v2/live-ticket", as_user=host, password="incorrect",
                       json={"match_id": match}).status_code == 401
    token = ticket(api, match=match)
    with api.client.websocket_connect("/v2/live") as socket:
        socket.send_text(token)
        assert socket.receive_text() == "ready"
        api.ok("POST", f"/matches/{match}/join", as_user=opponent)
        assert socket.receive_text() == "board"
        api.ok("POST", f"/matches/{match}/reactions", as_user=host, json={"emote": "laugh"})
        assert socket.receive_text() == "board"
    with api.client.websocket_connect("/v2/live") as socket:
        socket.send_text(token)
        with pytest.raises(WebSocketDisconnect) as exc:
            socket.receive_text()
        assert exc.value.code == 1008


def test_authenticated_board_ticket_does_not_assign_a_recruiter(api: Api):
    host, spectator = api.new_user("Host"), api.new_user("Spectator")
    match = api.new_match(owner=host, game_id=api.new_game(owner=host, allowed_player_counts=(2,)))

    assert ticket(api, spectator, match)
    assert api.platform.get_user(spectator).invited_by_user_id is None

    api.ok("GET", f"/matches/{match}", as_user=spectator)
    assert api.platform.get_user(spectator).invited_by_user_id == host


def test_committed_chat_and_presence_only_wake_the_intended_account():
    store = query_store()
    api = Api(store=store)
    me, friend, other = [api.new_user(name) for name in ("Me", "Friend", "Other")]
    room = api.ok("POST", "/messenger/rooms", as_user=friend, json={"members": [me]})
    with api.client.websocket_connect("/v2/live") as socket:
        socket.send_text(ticket(api, me))
        assert socket.receive_text() == "ready"
        api.ok("POST", "/messenger/presence", as_user=me, json={"players": [friend]})
        api.ok("POST", "/messenger/presence", as_user=other, json={"players": []})
        api.ok("POST", "/messenger/presence", as_user=friend, json={"players": []})
        assert socket.receive_text() == "presence"
        with pytest.raises(ValueError):
            with store.atomic():
                from game_platform.live_updates import changed
                changed(store, ("user", me), "matches")
                raise ValueError("roll back")
        api.ok("POST", "/messenger/rooms/" + room["id"], as_user=friend,
               json={"kind": "text", "nonce": str(uuid.uuid4()), "text": "Private message"})
        assert socket.receive_text() == "chat,notifications"
    assert not store.live_updates.watchers


def test_deadline_worker_wakes_board_and_match_list_without_a_client_read():
    now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    store = query_store()
    api = Api(store=store)
    platform = ScalablePlatform(store=store, clock=lambda: now)
    api.platform = api.client.app.state.platform = platform
    try:
        host, opponent = api.new_user("Host"), api.new_user("Opponent")
        game = api.new_game(owner=host, allowed_player_counts=(2,))
        match = api.ok("POST", "/matches", as_user=host, json={"game_id": game, "turn_seconds": 60})["id"]
        api.ok("POST", f"/matches/{match}/join", as_user=opponent)
        with api.client.websocket_connect("/v2/live") as socket:
            socket.send_text(ticket(api, host, match))
            assert socket.receive_text() == "ready"
            now += dt.timedelta(seconds=61)
            platform.run_due_jobs()
            assert {"board", "matches"} <= set(socket.receive_text().split(","))
            assert store.get_match(match).end_reason == "timed_out"
    finally:
        platform.close_workers()
