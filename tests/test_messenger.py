"""Messenger delivery, incremental reads, contact discovery and blocking."""
import json
from dataclasses import replace
from types import SimpleNamespace
import uuid

import pytest

from game_platform import messenger_calls, messenger_feed
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api
from game_platform.messenger_feed import PAGE, ref as feed_ref


@pytest.fixture
def turn_secret(tmp_path, monkeypatch):
    path = tmp_path / "turn-secret"
    path.write_bytes(b"test-call-relay")
    monkeypatch.setattr(messenger_calls, "TURN_SECRET_PATH", path)


def test_chat_call_block_and_unblock(turn_secret, monkeypatch):
    api = Api(store=query_store("messenger"))
    alice, bob = [api.new_user(name) for name in ("Alice", "Bob")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    path = "/messenger/rooms/" + room["id"]
    text = {"kind": "text", "text": "Ready to play?", "nonce": str(uuid.uuid4())}
    api.ok("POST", path, as_user=alice, json=text)
    api.ok("POST", path, as_user=alice, json=text)
    first = api.ok("GET", path, as_user=bob)
    assert [m["text"] for m in first["items"]] == [text["text"]]
    delta = path + "?after=" + str(first["latest"])
    assert not api.ok("GET", delta, as_user=bob)["items"]
    block = "/messenger/blocks/" + alice
    api.ok("PUT", block, as_user=bob)
    assert api.ok("GET", path, as_user=bob)["communication"]["blocked_by_you"] == [alice]
    assert "blocked_by_you" not in api.ok("GET", path, as_user=alice)["communication"]
    blocked = {**text, "nonce": str(uuid.uuid4())}
    assert api.request("POST", path, as_user=alice, json=blocked).status_code == 403
    assert not api.ok("GET", delta, as_user=bob)["items"]
    api.ok("PUT", block + "?blocked=false", as_user=bob)
    assert "blocked_by_you" not in api.ok("GET", path, as_user=bob)["communication"]
    call_id = str(uuid.uuid4())
    api.ok("POST", path, as_user=alice, json={"kind": "video", "nonce": call_id})
    call = f"{path}/calls/{call_id}"
    relay_usernames = set()
    for uid in (alice, bob):
        servers = api.ok("POST", call + "/join", as_user=uid)["iceServers"]
        relay = next(server for server in servers if server.get("credential"))
        expiry, nonce = relay["username"].split(":")
        assert expiry.isdecimal()
        assert uuid.UUID(hex=nonce).version == 4
        assert nonce not in (alice, bob)
        relay_usernames.add(relay["username"])
    assert len(relay_usernames) == 2
    assert len(api.ok("GET", call, as_user=alice)["peers"]) == 2
    monkeypatch.setattr(messenger_calls, "MAX_TOTAL_SIGNAL_BYTES", 4)
    signal = {"peer": bob, "kind": "candidate", "data": "éé"}
    api.ok("POST", call, as_user=alice, json=signal)
    assert api.request("POST", call, as_user=alice, json=signal).status_code == 429
    api.ok("GET", call + "?after=1", as_user=bob)
    api.ok("POST", call, as_user=alice, json=signal)
    api.ok("DELETE", call, as_user=bob)
    assert api.ok("GET", call, as_user=alice)["peers"] == [alice]
    assert [i["kind"] for i in api.ok("GET", delta, as_user=bob)["items"]] == ["video"]


def test_group_chat_notification_and_history_survive_account_merge(monkeypatch):
    # Consecutive writes in one millisecond advance each thread's sync cursor.
    monkeypatch.setattr(messenger_feed, "time", SimpleNamespace(time_ns=lambda: 2_000_000_000_000_000_000))
    api = Api(store=query_store("merged_room"))
    former, survivor, first, second, outsider = [
        api.new_user(name) for name in ("Former", "Survivor", "First", "Second", "Outsider")
    ]
    room = api.ok("POST", "/messenger/rooms", as_user=former, json={"members": [first, second]})
    path = "/messenger/rooms/" + room["id"]

    def send(user, text):
        nonce = str(uuid.uuid4())
        api.ok("POST", path, as_user=user, json={"text": text, "nonce": nonce})
        return nonce

    oldest = send(former, "Before the merge")
    for index in range(PAGE):
        notified = send(first, f"Message {index}")
    merged = api.ok("POST", f"/users/{former}/merge", as_user=former, json={
        "into_user_id": survivor, "into_password": api.passwords_by_user_id[survivor],
    })
    assert merged["id"] == survivor
    notice = api.ok("GET", "/users/me/notifications", as_user=survivor)["items"][0]
    assert notice["url"] == f"/portal#chat={room['id']}&sender={first}&message={notified}"
    assert set(api.ok("GET", path + "/info", as_user=survivor)["members"]) == {survivor, first, second}
    assert api.request("GET", path + "/info", as_user=outsider).status_code == 404
    assert api.request("GET", path, as_user=outsider).status_code == 404

    api.ok("POST", "/messenger/acknowledge", as_user=survivor, json={
        "state": "read", "messages": [{"room": room["id"], "sender": first, "id": notified}],
    })
    marked = api.ok("POST", f"/users/me/notifications/{notice['id']}/read", as_user=survivor)
    assert marked["id"] == notice["id"] and marked["read_at"]
    assert api.ok("GET", path, as_user=first)["items"][-1]["status"] == "read"
    before = api.ok("GET", path, as_user=survivor)
    assert [item["id"] for item in before["items"]] == [notified]
    replied = send(survivor, "Reply after merge")
    returned = send(second, "Back to the survivor")
    live = api.ok("GET", f"{path}?after={before['latest']}", as_user=survivor)
    assert [item["id"] for item in live["items"]] == [replied, returned]
    assert before["latest"] < live["items"][0]["stamp"] < live["items"][1]["stamp"]
    fresh_notice = api.ok("GET", "/users/me/notifications", as_user=survivor)["items"][0]
    assert fresh_notice["url"] == f"/portal#chat={room['id']}&sender={second}&message={returned}"
    assert api.ok("GET", path, as_user=first)["items"][-2]["sender"] == survivor
    recent = api.ok("GET", path, as_user=survivor)
    archived = api.ok("GET", f"{path}?before={recent['older']}", as_user=survivor)
    assert [item["id"] for item in archived["items"]] == [notified]
    oldest_page = api.ok("GET", f"{path}?before={archived['older']}", as_user=survivor)
    assert oldest_page["items"][0]["id"] == oldest
    api.ok("PUT", f"/messenger/blocks/{survivor}", as_user=second)
    assert api.request("POST", path, as_user=outsider, json={
        "text": "Outside the room", "nonce": str(uuid.uuid4()),
    }).status_code == 404
    hidden = send(survivor, "A blocked group recipient cannot receive this")
    assert all(item["id"] != hidden for item in api.ok("GET", path, as_user=second)["items"])


def test_existing_thread_advances_past_a_newly_inherited_archive(monkeypatch):
    monkeypatch.setattr(messenger_feed, "time", SimpleNamespace(time_ns=lambda: 2_000_000_000_000_000_000))
    store = query_store("second_thread_merge")
    current = "thread/survivor/room"
    archive = "thread/former/room"
    with store.atomic():
        messenger_feed.append(store, current, {"id": "current"})
        messenger_feed.append(store, archive, {"id": "archived-first"})
        messenger_feed.append(store, archive, {"id": "archived-last"})
    prior = messenger_feed.read_with_history(store, current, [archive], None, None)
    with store.atomic():
        messenger_feed.append(store, current, {"id": "after-merge"}, preceding_streams=(archive,))
    result = messenger_feed.read_with_history(store, current, [archive], prior["latest"], None)
    message, = result["items"]
    assert message["id"] == "after-merge"
    assert message["stamp"] > prior["latest"]


def test_tournament_prize_thread_follows_a_verified_account_merge(monkeypatch):
    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from pydantic import SecretStr

    from game_platform import tournament
    from game_platform.models import LinkedAccount
    from game_platform.scaling_service import ScalablePlatform

    store = query_store("merged_prize")
    store.raw_put(store.collection("meta").document("account_lookups"), {"ready": True})
    api = Api()
    platform = ScalablePlatform(store=store, clock=api.platform._clock, computer_move_delay_seconds=0)
    api.platform = platform
    app = api.client.app
    assert isinstance(app, FastAPI)
    app.state.platform = platform
    monkeypatch.setenv("BUILDPLAY_TOURNAMENT_PRIZE_KEY", Fernet.generate_key().decode())

    def linked_user(name):
        user = platform.create_user(display_name=name, linked_accounts=(
            LinkedAccount(kind="email", identifier=name + "@example.test", linked_at=platform.now()),
        ))
        api.passwords_by_user_id[user.id] = user.password
        return user

    winner = linked_user("Winner")
    survivor = linked_user("Survivor")
    outsider = api.new_user("Outsider")
    claim = "SYNTHETIC-PRIZE CODE"
    tournament.load_cards(store, [SecretStr(claim)])
    edition = uuid.uuid4().hex
    with store.atomic():
        inventory = tournament.inventory_ref(store, 20)
        card, = store.raw_get(inventory)["available"]
        store.raw_put(inventory, {"available": []})
        row = {"id": edition, "winner": winner.id, "card": card, "status": "review"}
        tournament.award(platform, row)
        store.raw_put(store.ref("tournaments", edition), row)

    room = tournament.prize_room_id(edition)
    path = f"/messenger/rooms/{room}"
    assert api.request("GET", path, as_user=winner.id).status_code == 200
    inbox = api.ok("GET", "/messenger/inbox", as_user=winner.id)
    assert inbox["items"][0]["text"] == "Your tournament prize is ready."
    merged = api.ok("POST", f"/users/{winner.id}/merge", as_user=winner.id, json={
        "into_user_id": survivor.id, "into_password": survivor.password,
    })
    assert merged["id"] == survivor.id
    (former_login,) = winner.linked_accounts
    linked = store.find_linked_account(former_login.kind, former_login.identifier)
    assert linked is not None and linked.id == survivor.id

    notice = api.ok("GET", "/users/me/notifications", as_user=survivor.id)["items"][0]
    assert notice["url"] == f"/portal#chat={room}"
    assert notice["body"] == "Your tournament prize is ready."
    response = api.request("GET", path, as_user=survivor.id)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["items"][0]["text"] == (
        f"You won a $20 Amazon.com Gift Card. Claim code: {claim}\n"
        "Redeem on Amazon: https://www.amazon.com/g/SYNTHETICPRIZECODE?t=SvL"
    )
    assert set(response.json()["room"]["members"]) == {survivor.id, tournament.PRIZE_SENDER}
    assert api.request("GET", path, as_user=outsider).status_code == 404
    merged_inbox = api.request("GET", "/messenger/inbox", as_user=survivor.id).text
    assert claim not in merged_inbox and "SYNTHETICPRIZECODE" not in merged_inbox


def test_latest_group_match_follows_the_viewers_thread_across_pages():
    store = query_store("group_match")
    api = Api(store=store)
    host, player, spectator, outsider = [api.new_user(name) for name in ("Host", "Player", "Spectator", "Outsider")]
    room = api.ok("POST", "/messenger/rooms", as_user=host, json={"members": [player, spectator]})
    path = f"/messenger/rooms/{room['id']}"
    lookup = path + "/latest-match"
    game = api.new_game(owner=host, allowed_player_counts=(2,))
    first = api.new_match(owner=host, game_id=game, joiners=(player,))
    api.ok("POST", path, as_user=host, json={"kind": "match", "text": first, "nonce": str(uuid.uuid4())})
    for _ in range(PAGE):
        api.ok("POST", path, as_user=host, json={"text": "Chat", "nonce": str(uuid.uuid4())})

    assert api.ok("GET", lookup, as_user=spectator) == {"match_id": first, "before": None}
    assert api.request("GET", lookup, as_user=outsider).status_code == 404

    # Existing pages predate the pointer but still carry the match card.
    stream = f"thread/{spectator}/{room['id']}"
    for ref in (feed_ref(store, stream), feed_ref(store, stream, 0)):
        row = store.raw_get(ref)
        store.raw_put(ref, {key: value for key, value in row.items() if key != "latest_match"})
    older = api.ok("GET", lookup, as_user=spectator)
    assert older == {"match_id": None, "before": 1}
    assert api.ok("GET", lookup + "?before=1", as_user=spectator) == {"match_id": first, "before": None}

    api.ok("PUT", f"/messenger/blocks/{host}", as_user=spectator)
    second = api.new_match(owner=host, game_id=game, joiners=(player,))
    api.ok("POST", path, as_user=host, json={"kind": "match", "text": second, "nonce": str(uuid.uuid4())})
    assert api.ok("GET", lookup, as_user=player) == {"match_id": second, "before": None}
    assert api.ok("GET", lookup, as_user=spectator) == older
    direct = api.ok("POST", "/messenger/rooms", as_user=host, json={"members": [player]})
    assert api.ok("GET", f"/messenger/rooms/{direct['id']}/latest-match", as_user=player) == {
        "match_id": None, "before": None,
    }


def test_declined_direct_call_stops_ringing_and_ends_callers_session(turn_secret):
    api = Api(store=query_store("declined_call"))
    alice, bob = [api.new_user(name) for name in ("Alice", "Bob")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    path = "/messenger/rooms/" + room["id"]
    nonce = str(uuid.uuid4())
    api.ok("POST", path, as_user=alice, json={"kind": "video", "nonce": nonce})
    call = f"{path}/calls/{nonce}"
    api.ok("POST", call + "/join", as_user=alice)
    assert api.ok("GET", call + "/invitation", as_user=bob)["ringing"]
    api.ok("POST", call + "/decline", as_user=bob)
    assert not api.ok("GET", call + "/invitation", as_user=bob)["ringing"]
    assert api.request("GET", call, as_user=alice).status_code == 410
    assert api.request("POST", call + "/join", as_user=bob).status_code == 410
    assert api.ok("GET", "/users/me/attention", as_user=bob)["calls"] == 0


def test_chat_badge_sums_rooms_including_muted_messages_until_read():
    api = Api(store=query_store("chat_badge"))
    reader, alice, bob = [api.new_user(name) for name in ("Reader", "Alice", "Bob")]
    messages = []
    for sender in (alice, bob):
        room = api.ok("POST", "/messenger/rooms", as_user=sender, json={"members": [reader]})["id"]
        path = "/messenger/rooms/" + room
        if sender == bob:
            api.ok("PUT", path + "/mute?muted=true", as_user=reader)
        for _ in range(2):
            msg = {"room": room, "sender": sender, "id": str(uuid.uuid4())}
            messages.append(msg)
            api.ok("POST", path, as_user=sender, json={"nonce": msg["id"], "text": "Hello"})

    def count(user):
        return api.ok("GET", "/users/me/attention", as_user=user)["chats"]

    assert count(alice) == count(bob) == 0
    for state, batch, expected in (("delivered", messages, 4), ("read", messages[:1], 3), ("read", messages, 0)):
        api.ok("POST", "/messenger/acknowledge", as_user=reader, json={"state": state, "messages": batch})
        assert count(reader) == expected


def test_clear_all_removes_only_notified_badges_in_the_snapshot_without_read_receipts():
    api = Api(store=query_store("clear_badges"))
    alice, bob, carol = [api.new_user(name) for name in ("Alice", "Bob", "Carol")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob, carol]})["id"]
    path = "/messenger/rooms/" + room
    inbox = "/users/me/notifications"

    def send(kind):
        nonce = str(uuid.uuid4())
        api.ok("POST", path, as_user=alice, json={"nonce": nonce, "kind": kind, "text": "Hello"})
        if kind == "audio":
            api.ok("DELETE", path + "/calls/" + nonce, as_user=alice)
        return nonce

    def counts(user):
        result = api.ok("GET", "/users/me/attention", as_user=user)
        return result["chats"], result["calls"]

    first = send("text")
    send("text")
    send("audio")
    notifications = api.ok("GET", inbox, as_user=bob)
    assert notifications["unread_count"] == 2
    clear = f"{inbox}/{notifications['items'][0]['id']}/clear"
    send("text")
    send("audio")
    api.ok("PUT", path + "/mute?muted=true", as_user=bob)
    send("text")
    assert counts(bob) == (4, 2)
    for _ in range(2):
        api.ok("POST", clear, as_user=bob)
        assert counts(bob) == (2, 1)
        assert counts(carol) == (4, 2)
    assert api.ok("GET", "/messenger/inbox?summary_after=-1", as_user=bob)["summaries"]["rooms"][room]["unread"] == 2
    assert not api.ok("GET", path, as_user=alice)["items"][0].get("status")
    api.ok("POST", "/messenger/acknowledge", as_user=bob, json={
        "state": "read", "messages": [{"room": room, "sender": alice, "id": first}],
    })
    assert api.ok("GET", path, as_user=alice)["items"][0]["status"] == "read"
    assert counts(bob) == (2, 1)
    latest = api.ok("GET", inbox, as_user=bob)["items"]
    assert len(latest) == 2 and latest[0]["event"] == "audio"
    api.ok("POST", f"{inbox}/{latest[0]['id']}/read", as_user=bob)
    assert counts(bob) == (2, 0)
    api.ok("POST", f"{inbox}/{latest[1]['id']}/clear", as_user=bob)
    assert counts(bob) == (1, 0)  # The muted message never had an alert.


def test_missed_calls_are_private_and_clear_when_reviewed(monkeypatch, turn_secret):
    api = Api(store=query_store("missed_calls"))
    alice, bob, carol = [api.new_user(name) for name in ("Alice", "Bob", "Carol")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob, carol]})["id"]
    path = "/messenger/rooms/" + room

    def attention(user):
        return api.ok("GET", "/users/me/attention", as_user=user)

    def invite(kind):
        nonce = str(uuid.uuid4())
        api.ok("POST", path, as_user=alice, json={"kind": kind, "nonce": nonce})
        return {"room": room, "id": nonce}

    missed = invite("audio")
    history = {"calls": [missed], "mark_seen": True}
    assert attention(bob)["calls"] == attention(bob)["chats"] == 0
    api.ok("POST", "/messenger/call-history", as_user=bob, json=history)
    api.ok("DELETE", path + "/calls/" + missed["id"], as_user=alice)
    assert attention(alice)["calls"] == 0
    assert attention(bob)["calls"] == attention(carol)["calls"] == 1

    video = invite("video")
    api.ok("POST", path + "/calls/" + video["id"] + "/join", as_user=carol)
    clock = messenger_calls.time
    monkeypatch.setattr(messenger_calls, "time", SimpleNamespace(
        time=lambda: clock.time() + 181, monotonic=clock.monotonic, time_ns=clock.time_ns,
    ))
    assert attention(bob)["calls"] == 2
    assert attention(carol)["calls"] == 1
    for _ in range(2):
        api.ok("POST", "/messenger/call-history", as_user=bob, json=history)
        assert attention(bob)["calls"] == 1
    api.ok("POST", "/messenger/call-history", as_user=bob, json={**history, "calls": [video]})
    assert attention(bob)["calls"] == 0
    assert attention(carol)["calls"] == 1


def test_call_history_records_participant_outcomes_and_completed_duration(monkeypatch, turn_secret):
    store = query_store("call_history")
    api = Api(store=store)
    alice, bob, carol, outsider = [api.new_user(name) for name in ("Alice", "Bob", "Carol", "Outsider")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob, carol]})
    path = "/messenger/rooms/" + room["id"]
    nonce = str(uuid.uuid4())
    api.ok("POST", path, as_user=alice, json={"kind": "audio", "nonce": nonce})
    call = f"{path}/calls/{nonce}"

    def history(user, call_id=nonce):
        response = api.ok("POST", "/messenger/call-history", as_user=user,
                          json={"calls": [{"room": room["id"], "id": call_id}]})
        return response["calls"][0]

    api.ok("POST", call + "/join", as_user=alice)
    assert history(alice) == history(bob) == {"outcome": "ringing"}
    api.ok("POST", call + "/decline", as_user=carol)
    assert history(carol) == {"outcome": "unanswered", "duration_ms": 0}
    assert history(alice) == {"outcome": "ringing"}

    wall_clock = messenger_calls.time
    now = wall_clock.time_ns()
    monkeypatch.setattr(messenger_calls, "time", SimpleNamespace(
        time=wall_clock.time, monotonic=wall_clock.monotonic, time_ns=lambda: now,
    ))
    api.ok("POST", call + "/join", as_user=bob)
    assert history(alice) == history(bob) == {"outcome": "answered", "duration_ms": None, "connected": True}
    now += 12_345_000_000
    api.ok("DELETE", call, as_user=alice)
    api.ok("DELETE", call, as_user=alice)
    assert history(alice) == history(bob) == {"outcome": "answered", "duration_ms": 12345, "connected": False}
    assert history(carol) == {"outcome": "unanswered", "duration_ms": 0}
    assert history(outsider) == {"outcome": "unknown"}

    legacy = str(uuid.uuid4())
    legacy_ref = store.ref("messenger_receipts", json.dumps([room["id"], legacy]))
    store.raw_put(legacy_ref, {"sender": alice, "owner": alice, "expires": 1, "ended": True})
    assert history(alice, legacy) == {"outcome": "unknown"}


def test_timestamp_page_boundaries():
    from game_platform.messenger_feed import append, read
    store = query_store("timeline")
    for i in range(PAGE * 2 + 3):
        append(store, "inbox/player", {"id": i})
    latest = read(store, "inbox/player")
    assert len(latest["items"]) == 3
    middle = read(store, "inbox/player", before=latest["older"])
    cursor = middle["items"][-1]["stamp"]
    assert read(store, "inbox/player", after=cursor)["items"] == latest["items"]
    assert read(store, "inbox/player", after=latest["latest"])["items"] == []


def test_legacy_phone_display_name_is_hidden_in_room_and_saved_chat_history():
    from game_platform.messenger_feed import append
    from game_platform.models import UserNotification
    from game_platform.schemas import UserNotificationOut

    store = query_store("old_room")
    api = Api(store=store)
    sender, reader = [api.new_user(name) for name in ("Sam", "Reader")]
    room = api.ok("POST", "/messenger/rooms", as_user=reader, json={"members": [sender]})
    phone = "+12125550123"
    room["members"][sender] = phone
    store.raw_put(store.ref("messenger_rooms", room["id"]), room)
    event = {"id": str(uuid.uuid4()), "room": room, "sender": sender, "kind": "text", "text": "Hi"}
    append(store, f"inbox/{reader}", event)
    append(store, f"thread/{reader}/{room['id']}", event)
    path = "/messenger/rooms/" + room["id"]
    for url in (path + "/info", path, "/messenger/inbox"):
        assert phone not in json.dumps(api.ok("GET", url, as_user=reader))
    notice = UserNotification(id="old", event="text", url="/portal#chat=" + room["id"],
                              title=phone + " · Group", body="Hi", created_at=api.platform.now())
    assert UserNotificationOut.of(notice).title == "Player · Group"


def test_contact_import_returns_only_matched_verified_identifiers():
    api = Api(store=query_store("contacts"))
    me = api.new_user("Guest")
    friend, _ = api.platform.login_with_linked_account(kind="phone", identifier="+12125550123", display_name="Friend")
    api.platform.login_with_linked_account(kind="email", identifier="friend@example.test",
                                          display_name="Friend", as_user_id=friend.id)
    body = {"identifiers": ["+12125550123", "FRIEND@example.test", "unregistered@example.test"]}
    rows = api.ok("POST", "/messenger/contacts", as_user=me, json=body)
    assert {r["identifier"] for r in rows} == {"+12125550123", "friend@example.test"}
    assert {r["id"] for r in rows} == {friend.id}


@pytest.mark.parametrize("kind,identifier", [
    ("phone", "+12125550123"), ("google", "sam@example.test"), ("email", "sam@example.test"),
])
@pytest.mark.parametrize("random_first", [True, False])
def test_one_sided_contact_match_allows_messages_without_exposing_login(kind, identifier, random_first):
    api = Api(store=query_store("contact_chat"))
    owner, peer = [api.new_user(name) for name in ("Owner", "Sam")]
    api.platform.login_with_linked_account(
        kind=kind, identifier="sam-subject" if kind == "google" else identifier,
        email=identifier if kind == "google" else "", display_name="Sam", as_user_id=peer,
    )
    room = api.ok("POST", "/messenger/rooms", as_user=owner, json={"members": [peer]})
    path = "/messenger/rooms/" + room["id"]

    def record_random_match():
        for player, other in ((owner, peer), (peer, owner)):
            user = api.platform.get_user(player)
            api.platform._store.put_user(replace(user, previous_opponent_ids=frozenset({other})))

    if random_first:
        record_random_match()
        # A transient lookup alone does not establish a saved connection.
        api.ok("POST", "/messenger/contacts", as_user=owner, json={"identifiers": [identifier]})
        assert not api.ok("GET", path, as_user=owner)["communication"]["allowed"]
    contact = {"name": "Saved nickname", "identifiers": [identifier]}
    api.ok("PUT", "/messenger/contacts", as_user=owner, json={"contacts": [contact]})
    hits = api.ok("POST", "/messenger/contacts/refresh", as_user=owner)["matches"]
    assert [hit["id"] for hit in hits] == [peer]
    if not random_first:
        record_random_match()
    assert identifier not in json.dumps(api.ok("GET", "/users/" + peer, as_user=owner))
    for sender, recipient in ((owner, peer), (peer, owner)):
        text = {"kind": "text", "text": "Hello", "nonce": str(uuid.uuid4())}
        api.ok("POST", path, as_user=sender, json=text)
        page = api.ok("GET", path, as_user=recipient)
        assert page["communication"] == {"allowed": True, "peers": {}}
        assert any(item["id"] == text["nonce"] for item in page["items"])
        assert identifier not in json.dumps(page)
    api.ok("PUT", "/messenger/blocks/" + owner, as_user=peer)
    blocked = {"kind": "text", "text": "Hello", "nonce": str(uuid.uuid4())}
    assert api.request("POST", path, as_user=owner, json=blocked).status_code == 403
    api.ok("PUT", "/messenger/blocks/" + owner + "?blocked=false", as_user=peer)
    assert api.ok("GET", path, as_user=peer)["communication"]["allowed"]
    if random_first:
        api.ok("DELETE", "/messenger/contacts", as_user=owner)
    else:
        api.platform.unlink_login(caller_id=peer, kind=kind,
                                  identifier="sam-subject" if kind == "google" else identifier)
    assert not api.ok("GET", path, as_user=owner)["communication"]["allowed"]
    assert api.request("POST", path, as_user=peer, json=blocked).status_code == 403


def test_old_saved_match_refreshes_in_pages_without_unlocking_unrelated_group_members(turn_secret):
    from game_platform.messenger import contact_receipt

    store = query_store("old_contacts")
    api = Api(store=store)
    owner, peer, other = [api.new_user(name) for name in ("Owner", "Sam", "Other")]
    email = "sam@example.test"
    api.platform.login_with_linked_account(kind="email", identifier=email, display_name="Sam", as_user_id=peer)
    store.put_user(replace(api.platform.get_user(owner), previous_opponent_ids=frozenset({peer, other})))
    for index in range(26):
        store.raw_put(store.collection("address_book").document(f"{index:064x}"), {
            "owner": owner, "name": "Private", "identifiers": [email if index == 25 else f"{index}@example.test"],
        })
    store.raw_put(contact_receipt(store, owner, peer), {"owner": owner})
    direct = api.ok("POST", "/messenger/rooms", as_user=peer, json={"members": [owner]})
    path = "/messenger/rooms/" + direct["id"]
    assert not api.ok("GET", path, as_user=peer)["communication"]["allowed"]
    assert api.ok("GET", path + "?after=0&status_after=0", as_user=peer)["communication"]["allowed"]
    assert not api.ok("GET", "/users/me/notifications", as_user=owner)["items"]
    nonce = str(uuid.uuid4())
    api.ok("POST", path, as_user=peer, json={"kind": "audio", "nonce": nonce})
    call = path + "/calls/" + nonce
    for player in (peer, owner):
        api.ok("POST", call + "/join", as_user=player)
    group = api.ok("POST", "/messenger/rooms", as_user=owner, json={"members": [peer, other]})
    page = api.ok("GET", "/messenger/rooms/" + group["id"], as_user=owner)
    assert page["communication"] == {"allowed": False, "peers": {other: False}}


def test_saved_contacts_are_private_and_notify_once_when_a_contact_joins():
    api = Api(store=query_store("saved_contacts"))
    owner, other = [api.new_user(name) for name in ("Owner", "Other")]
    contact = {"name": "Private nickname", "identifiers": ["later@example.test"]}
    for _ in range(2):
        api.ok("PUT", "/messenger/contacts", as_user=owner, json={"contacts": [contact]})
    refresh = "/messenger/contacts/refresh"
    assert api.ok("POST", refresh, as_user=owner) == {"contacts": [contact], "matches": [], "next": None}
    assert api.ok("POST", refresh, as_user=other)["contacts"] == []
    player_id = api.new_user("Player")
    friend, _ = api.platform.login_with_linked_account(kind="email", identifier=contact["identifiers"][0],
                                                      display_name="Player", as_user_id=player_id)
    for _ in range(2):
        assert api.ok("POST", refresh, as_user=owner)["matches"][0]["id"] == friend.id
    items = api.ok("GET", "/users/me/notifications", as_user=owner)["items"]
    notices = [n for n in items if n["event"] == "contact_on_buildplay"]
    assert [n["body"] for n in notices] == ["Player"]
    assert all(n["event"] != "contact_on_buildplay" for n in api.ok("GET", "/users/me/notifications", as_user=friend.id)["items"])
    assert api.ok("DELETE", "/messenger/contacts", as_user=owner) == {"more": False}
    assert api.ok("POST", refresh, as_user=owner) == {"contacts": [], "matches": [], "next": None}
    assert not api.platform._store._query("contact_notices", [("owner", "==", owner)])


def test_clear_imported_contacts_is_bounded_repeatable_and_account_scoped():
    api = Api(store=query_store("clear_book"))
    owner, other = [api.new_user(name) for name in ("Owner", "Other")]
    path = "/messenger/contacts"
    contacts = [{"name": str(i), "identifiers": [f"user{i}@example.test"]} for i in range(101)]
    for offset in range(0, len(contacts), 25):
        api.ok("PUT", path, as_user=owner, json={"contacts": contacts[offset:offset+25]})
    api.ok("PUT", path, as_user=other, json={"contacts": contacts[:1]})
    assert api.ok("DELETE", path, as_user=owner) == {"more": True}
    assert api.ok("DELETE", path, as_user=owner) == {"more": False}
    assert api.ok("DELETE", path, as_user=owner) == {"more": False}
    assert api.ok("POST", path + "/refresh", as_user=owner)["contacts"] == []
    assert api.ok("POST", path + "/refresh", as_user=other)["contacts"] == contacts[:1]


def test_group_picker_combines_selected_people_and_user_codes():
    api = Api(store=query_store("recipient_groups"))
    owner, selected, typed = [api.new_user(name) for name in ("Host", "Selected", "Typed")]
    code = api.platform.get_user(typed).user_code
    room = api.ok("POST", "/messenger/rooms", as_user=owner,
                  json={"members": [selected], "member_codes": [code.upper(), code]})
    assert set(room["members"]) == {owner, selected, typed}
    assert api.platform.get_user(owner).friend_ids == {typed}
    for kind in ("audio", "video"):
        api.ok("POST", "/messenger/rooms/" + room["id"], as_user=owner,
               json={"nonce": str(uuid.uuid4()), "kind": kind})
    for uid in (typed, selected):
        inbox = api.ok("GET", "/messenger/inbox", as_user=uid)
        assert {row["kind"] for row in inbox["items"]} == {"audio", "video"}


def test_renaming_a_group_updates_member_previews_without_a_new_message():
    api = Api(store=query_store("rename_group"))
    alice, bob, carol, outsider = [api.new_user(name) for name in ("Alice", "Bob", "Carol", "Other")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob, carol]})
    path = "/messenger/rooms/" + room["id"]
    api.ok("POST", path, as_user=alice, json={"nonce": str(uuid.uuid4()), "text": "Hello"})
    api.ok("PUT", path + "/mute?muted=true", as_user=bob)
    before = api.ok("GET", "/messenger/inbox?summary_after=-1", as_user=bob)
    title = {"title": "  Game night  "}

    assert api.request("PATCH", path + "/info", as_user=outsider, json=title).status_code == 404
    assert api.request("PATCH", path + "/info", as_user=bob, json={"title": "  "}).status_code == 400
    updated = api.ok("PATCH", path + "/info", as_user=bob, json=title)
    assert updated["title"] == "Game night" and updated["muted"] and updated["unread"] == 1
    assert api.ok("GET", path + "/info", as_user=carol)["title"] == "Game night"
    assert api.request("PATCH", path + "/info", as_user=carol,
                       json={"title": "Stale draft", "expected_title": ""}).status_code == 409
    delta = api.ok("GET", f"/messenger/inbox?after={before['latest']}&summary_after={before['summaries']['cursor']}",
                   as_user=bob)
    assert delta["items"] == []
    assert delta["summaries"]["rooms"][room["id"]] == updated
    assert api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob, carol]})["title"] == "Game night"

    direct = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    direct_path = f"/messenger/rooms/{direct['id']}/info"
    assert api.request("PATCH", direct_path, as_user=bob, json=title).status_code == 400


def test_group_receipts_follow_first_recipient_and_only_sync_changes():
    api = Api(store=query_store("group_receipts"))
    sender, first, second, outsider = [api.new_user(n) for n in ("Sender", "First", "Second", "Other")]
    room = api.ok("POST", "/messenger/rooms", as_user=sender, json={"members": [first, second], "title": "Friday"})
    path = "/messenger/rooms/" + room["id"]
    nonce = str(uuid.uuid4())
    api.ok("POST", path, as_user=sender, json={"nonce": nonce, "text": "See you soon"})
    message = {"room": room["id"], "sender": sender, "id": nonce}
    cursor = api.ok("GET", path, as_user=sender)["latest"]
    delta = path + f"?after={cursor}&status_after=0"
    def ack(user, state):
        api.ok("POST", "/messenger/acknowledge", as_user=user, json={"messages": [message], "state": state})
    ack(sender, "read")
    ack(outsider, "read")
    assert api.ok("GET", delta, as_user=sender)["receipts"]["items"] == []
    ack(first, "delivered")
    notice = api.ok("GET", "/users/me/notifications", as_user=second)["items"][0]
    assert notice["body"] == "See you soon" and "Friday" in notice["title"]
    dismiss = f"/users/me/notifications/{notice['id']}/dismiss"
    assert api.request("POST", dismiss, as_user=outsider).status_code == 404
    assert api.ok("POST", dismiss, as_user=second) == [notice["id"]]
    assert api.ok("GET", "/users/me/notifications", as_user=second)["items"] == []
    assert api.ok("GET", path, as_user=sender)["items"][0]["status"] == "delivered"
    api.ok("POST", f"/users/me/notifications/{notice['id']}/read", as_user=second)
    ack(first, "delivered")
    changes = api.ok("GET", delta, as_user=sender)
    assert changes["items"] == []
    assert [r["status"] for r in changes["receipts"]["items"]] == ["delivered", "read"]
    assert api.ok("GET", path, as_user=sender)["items"][0]["status"] == "read"


def test_chat_invite_connects_accounts_and_notifies_sender_once():
    api = Api(store=query_store("chat_recruitment"))
    inviter = api.new_user("Host")
    code = api.platform.get_user(inviter).user_code
    path = "/friends/" + code
    guest = api.ok("POST", "/users", json={"display_name": "New", "invite_user_code": code})
    api.passwords_by_user_id[guest["id"]] = guest["password"]
    invited = api.platform.get_user(guest["id"])
    assert (invited.invited_by_user_id, invited.invite_source, invited.invited_via_match_id) == (inviter, 2, None)
    existing, _ = api.platform.login_with_linked_account(
        kind="email", identifier="existing@example.test", display_name="Existing")
    again, _ = api.platform.login_with_linked_account(
        kind="email", identifier="existing@example.test", display_name="Existing", invite_user_code=code)
    assert existing.id == again.id and again.invited_by_user_id is None
    assert inviter in invited.friend_ids and inviter in again.friend_ids
    for _ in range(2):
        assert api.ok("POST", path, as_user=guest["id"])["id"] == inviter
    assert {guest["id"], again.id} <= api.platform.get_user(inviter).friend_ids
    notices = api.ok("GET", "/users/me/notifications", as_user=inviter)["items"]
    assert sorted((notice["event"], notice["url"]) for notice in notices) == sorted([
        ("chat_invite_accepted", f"/portal#friend={guest['id']}"),
        ("chat_invite_accepted", f"/portal#friend={again.id}"),
    ])
    people = api.ok("GET", "/messenger/people", as_user=inviter)
    assert {person["id"] for person in people if person["is_friend"]} == {guest["id"], again.id}


def test_opening_own_chat_invite_is_a_no_op():
    api = Api(store=query_store("own_chat_invite"))
    host = api.new_user("Host")
    path = "/friends/" + api.platform.get_user(host).user_code
    assert api.ok("POST", path, as_user=host) == {"id": host, "self_invite": True}
    for method in ("GET", "PUT"):
        response = api.request(method, path, as_user=host)
        assert response.status_code == 400 and response.json()["code"] == "choose_another_player_code"
    assert not api.platform.get_user(host).friend_ids
    assert not api.ok("GET", "/users/me/notifications", as_user=host)["items"]


def test_chat_invite_accepts_a_signed_in_player_but_preserves_blocks():
    api = Api(store=query_store("chat_link_blocks"))
    host, viewer, blocked = [api.new_user(name) for name in ("Host", "Viewer", "Blocked")]
    path = "/friends/" + api.platform.get_user(host).user_code
    api.ok("GET", path, as_user=viewer)
    assert not api.platform.get_user(host).friend_ids
    assert not api.platform.get_user(viewer).friend_ids
    assert api.ok("POST", path, as_user=viewer)["id"] == host
    assert viewer in api.platform.get_user(host).friend_ids
    assert host in api.platform.get_user(viewer).friend_ids
    api.ok("PUT", f"/messenger/blocks/{blocked}", as_user=host)
    assert api.request("POST", path, as_user=blocked).status_code == 403
    assert blocked not in api.platform.get_user(host).friend_ids
    assert not api.platform.get_user(blocked).friend_ids


def test_presence_expires_without_a_foreground_heartbeat():
    store = query_store("presence")
    api = Api(store=store)
    me, friend = [api.new_user(n) for n in ("Me", "Friend")]
    def online(viewer, players):
        return api.ok("POST", "/messenger/presence", as_user=viewer, json={"players": players})["online"]
    assert online(me, [friend]) == [me]
    online(friend, [])
    assert friend in online(me, [friend])
    store.raw_put(store.ref("messenger_discovery", "presence/" + friend), {"owner": friend, "seen": 0})
    assert friend not in online(me, [friend])


def test_profile_activity_is_live_public_to_players_and_hidden_in_both_block_directions():
    api = Api(store=query_store("player_activity"))
    player, opponent, viewer = [api.new_user(name) for name in ("Player", "Opponent", "Viewer")]
    game = api.new_game(owner=player, allowed_player_counts=(2,))
    match = api.new_match(owner=player, game_id=game, joiners=(opponent,))
    profile_path = f"/users/{player}?activity=true"

    def heartbeat(user, match_id=None, players=()):
        return api.ok("POST", "/messenger/presence", as_user=user,
                      json={"players": list(players), "match_id": match_id})["online"]

    def profile(user):
        return api.ok("GET", profile_path, as_user=user)

    assert profile(viewer)["online"] is False
    heartbeat(viewer, match)
    assert api.ok("GET", f"/users/{viewer}?activity=true", as_user=player)["current_match"] is None
    heartbeat(player, match)
    assert profile(viewer)["current_match"] == {"id": match, "game_name": "Amber"}
    assert profile(None)["current_match"] is None
    assert api.ok("GET", f"/matches/{match}", as_user=viewer)["id"] == match
    assert "no-store" in api.request("GET", profile_path, as_user=viewer).headers["cache-control"]

    for blocker, other in [(viewer, player), (player, viewer)]:
        path = f"/messenger/blocks/{other}"
        api.ok("PUT", path, as_user=blocker)
        assert player not in heartbeat(viewer, players=(player,))
        assert viewer not in heartbeat(player, match, (viewer,))
        assert profile(viewer)["online"] is None
        assert profile(viewer)["current_match"] is None
        api.ok("PUT", path + "?blocked=false", as_user=blocker)

    heartbeat(player)
    assert profile(viewer)["online"] is True
    assert profile(viewer)["current_match"] is None
    heartbeat(player, match)
    api.ok("POST", f"/matches/{match}/leave", as_user=opponent)
    assert profile(viewer)["current_match"] is None


def test_second_distinct_guest_offers_reversible_guest_blocking():
    api = Api(store=query_store("guest_blocks"))
    owner, first, second, future, verified = [
        api.new_user(name) for name in ("Owner", "First", "Second", "Future", "Verified")
    ]
    api.platform.login_with_linked_account(
        as_user_id=verified, kind="email", identifier="verified-guest-block@example.test", display_name="Verified",
    )

    def block(player):
        return api.ok("PUT", f"/messenger/blocks/{player}", as_user=owner)["offer_guest_block"]

    assert not block(first)
    assert not block(first)
    assert not block(verified)
    assert block(second)
    assert not block(second)
    signed_in, _ = api.platform.login_with_linked_account(
        kind="email", identifier="another-guest-block@example.test", display_name="Another verified",
    )
    api.passwords_by_user_id[signed_in.id] = signed_in.password
    settings = "/messenger/guest-block"
    assert api.ok("GET", settings, as_user=owner) == {"enabled": False, "offered": True}
    code = api.platform.get_user(owner).user_code
    invite = f"/friends/{code}"
    room = api.ok("POST", "/messenger/rooms", as_user=future, json={"members": [owner]})
    api.ok("POST", "/messenger/presence", as_user=owner, json={"players": []})
    api.ok("PUT", settings, as_user=owner, json={"enabled": True})
    assert api.ok("GET", settings, as_user=owner) == {"enabled": True, "offered": True}
    assert api.request("POST", invite, as_user=future).status_code == 403
    assert api.request("POST", "/messenger/rooms", as_user=future, json={"members": [owner]}).status_code == 403
    assert api.request("POST", "/messenger/rooms/" + room["id"], as_user=future,
                       json={"nonce": str(uuid.uuid4()), "text": "Hello"}).status_code == 403
    assert api.ok("POST", "/messenger/presence", as_user=future,
                  json={"players": [owner]})["online"] == [future]
    assert api.ok("GET", f"/users/{owner}?activity=true", as_user=future)["online"] is None
    assert api.ok("POST", invite, as_user=signed_in.id)["id"] == owner

    api.ok("PUT", settings, as_user=owner, json={"enabled": False})
    assert api.ok("POST", invite, as_user=future)["id"] == owner
    assert api.request("POST", invite, as_user=first).status_code == 403


def test_open_contact_chat_retries_room_creation_after_contention(monkeypatch):
    from google.api_core.exceptions import Aborted
    from game_platform.tests.fake_firestore import Transaction

    store = query_store("room_contention")
    api = Api(store=store)
    me, friend = [api.new_user(name) for name in ("Me", "Friend")]
    collection = store.collection("messenger_rooms").path
    commit = Transaction._commit
    attempts = 0

    def commit_with_contention(transaction):
        nonlocal attempts
        if any(path.startswith(collection + "/") for path in transaction._staged):
            attempts += 1
            if attempts == 1:
                raise Aborted("concurrent room creation")
        return commit(transaction)

    monkeypatch.setattr(Transaction, "_commit", commit_with_contention)
    room = api.ok("POST", "/messenger/rooms", as_user=me, json={"members": [friend]})
    reopened = api.ok("POST", "/messenger/rooms", as_user=friend, json={"members": [me]})
    assert attempts == 2
    assert reopened == room
    assert set(room["members"]) == {me, friend}


def test_presence_retries_a_firestore_abort_and_persists_one_heartbeat(monkeypatch):
    from google.api_core.exceptions import Aborted
    from game_platform.tests.fake_firestore import Transaction

    store = query_store("presence_contention")
    api = Api(store=store)
    me = api.new_user("Me")
    presence_path = store.ref("messenger_discovery", "presence/" + me).path
    commit = Transaction._commit
    attempts = 0

    def commit_with_contention(transaction):
        nonlocal attempts
        if presence_path in transaction._staged:
            attempts += 1
            if attempts == 1:
                raise Aborted("concurrent heartbeat")
        return commit(transaction)

    monkeypatch.setattr(Transaction, "_commit", commit_with_contention)
    writes = store.client.writes
    response = api.ok("POST", "/messenger/presence", as_user=me, json={"players": []})
    assert response == {"online": [me]}
    assert attempts == 2
    assert store.client.writes == writes + 1


def test_chat_read_receipt_retries_firestore_abort_and_unreads_change_once(monkeypatch):
    import json
    from google.api_core.exceptions import Aborted
    from game_platform.tests.fake_firestore import Transaction

    store = query_store("receipt_contention")
    api = Api(store=store)
    sender, reader = [api.new_user(name) for name in ("Writer", "Reader")]
    room = api.ok("POST", "/messenger/rooms", as_user=sender, json={"members": [reader]})["id"]
    thread = f"/messenger/rooms/{room}"
    nonce = str(uuid.uuid4())
    api.ok("POST", thread, as_user=sender, json={"kind": "text", "text": "Hello", "nonce": nonce})
    receipt = store.ref("messenger_receipts", json.dumps([room, sender, nonce]))
    commit = Transaction._commit
    attempts = 0

    def commit_with_contention(transaction):
        nonlocal attempts
        if receipt.path in transaction._staged:
            attempts += 1
            if attempts == 1:
                raise Aborted("another transaction updated a chat receipt")
        return commit(transaction)

    monkeypatch.setattr(Transaction, "_commit", commit_with_contention)
    try:
        body = {"state": "read", "messages": [{"room": room, "sender": sender, "id": nonce}]}
        assert api.ok("POST", "/messenger/acknowledge", as_user=reader, json=body) == {"ok": True}
        assert attempts == 2
        assert store.raw_get(receipt)["read_by"] == [reader]
        saved = api.ok("GET", thread, as_user=sender)
        assert [x["status"] for x in saved["receipts"]["items"]] == ["read"]
        inbox = api.ok("GET", "/messenger/inbox?summary_after=-1", as_user=reader)
        assert inbox["summaries"]["rooms"][room]["unread"] == 0
    finally:
        api.client.close()
        store.close()


def test_chat_push_preview_and_browser_display_receipt():
    from game_platform.tests.test_push import FakeNotifier, _subscribe_ok
    notifier = FakeNotifier()
    api = Api(store=query_store("chat_push"), push_notifier=notifier)
    sender, recipient = [api.new_user(n) for n in ("Writer", "Reader")]
    _subscribe_ok(api, recipient, "https://push.example.com/chat-reader")
    room = api.ok("POST", "/messenger/rooms", as_user=sender, json={"members": [recipient]})
    path = "/messenger/rooms/" + room["id"]
    for kind in ("text", "audio", "video"):
        nonce = str(uuid.uuid4())
        api.ok("POST", path, as_user=sender, json={"kind": kind, "nonce": nonce, "text": "Hello from chat"})
        push = notifier.messages[-1]
        assert push.subscription.user_id == recipient and push.title == "Writer"
        assert push.body == "Hello from chat" if kind == "text" else "Incoming " + kind + " call" in push.body
        receipt = {"room": room["id"], "sender": sender, "id": nonce, "recipient": recipient}
        api.ok("POST", "/messenger/push-delivered", json={**receipt, "proof": "x" * 43})
        assert "status" not in api.ok("GET", path, as_user=sender)["items"][-1]
        api.ok("POST", "/messenger/push-delivered", json={**receipt, "proof": push.delivery_proof})
        assert api.ok("GET", path, as_user=sender)["items"][-1]["status"] == "delivered"
    assert len({msg.tag for msg in notifier.messages}) == 3


def test_list_previews_keep_private_unread_counts_and_mute_calls():
    from game_platform.tests.test_push import FakeNotifier, _subscribe_ok
    notifier = FakeNotifier()
    api = Api(store=query_store("list_previews"), push_notifier=notifier)
    sender, first, second, other = [api.new_user(n) for n in ("S", "A", "B", "Outside")]
    room = api.ok("POST", "/messenger/rooms", as_user=sender, json={"members": [first, second]})["id"]
    path = "/messenger/rooms/" + room
    for uid in (first, second):
        _subscribe_ok(api, uid, "https://push.example.com/" + uid)
    def snapshot(uid):
        return api.ok("GET", "/messenger/inbox?summary_after=-1", as_user=uid)
    def send(kind):
        msg = {"id": str(uuid.uuid4()), "room": room, "sender": sender}
        payload = {"nonce": msg["id"], "kind": kind, "text": "Hello"}
        for _ in range(2):
            api.ok("POST", path, as_user=sender, json=payload)
        return msg
    def read(uid, msg):
        api.ok("POST", "/messenger/acknowledge", as_user=uid, json={"state": "read", "messages": [msg]})
    def summary(uid):
        return snapshot(uid)["summaries"]["rooms"][room]
    api.ok("PATCH", f"/users/{second}", as_user=second, json={"message_previews_enabled": False})
    assert api.ok("GET", f"/users/{second}", as_user=first).get("message_previews_enabled") is None
    first_message = send("text")
    pushes = {msg.subscription.user_id: msg for msg in notifier.messages}
    assert pushes[first].body == "Hello"
    assert (pushes[second].title, pushes[second].body) == ("BuildPlay", "New message")
    assert pushes[second].url == pushes[first].url
    assert api.request("PUT", path + "/mute?muted=true", as_user=other).status_code == 404
    api.ok("PUT", path + "/mute?muted=true", as_user=first)
    second_message = send("video")
    saved = snapshot(sender)
    assert len(notifier.messages) == 3 and notifier.messages[-1].subscription.user_id == second
    assert notifier.messages[-1].title == "BuildPlay"
    assert notifier.messages[-1].body == "Incoming video call"
    # Incoming calls still appear in the thread but use the separate Calls badge.
    assert summary(first)["muted"] and summary(first)["unread"] == summary(second)["unread"] == 1
    assert summary(sender)["unread"] == 0
    read(second, second_message)
    read(second, second_message)
    assert summary(second)["unread"] == 1 and summary(first)["unread"] == 1
    # The sender receives new checks without downloading a message or moving the room.
    query = f"?after={saved['latest']}&summary_after={saved['summaries']['cursor']}"
    delta = api.ok("GET", "/messenger/inbox" + query, as_user=sender)
    assert delta["items"] == []
    assert delta["summaries"]["rooms"][room]["status"] == "read"
    read(first, second_message)
    read(first, first_message)
    assert summary(first)["unread"] == 0
    api.ok("PUT", path + "/mute?muted=false", as_user=first)
    send("audio")
    assert len(notifier.messages) == 5
    assert [i["kind"] for i in api.ok("GET", path, as_user=first)["items"]] == ["text", "video", "audio"]


def test_attachment_delivery_retry_and_recipient_access(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDPLAY_CHAT_MEDIA_DIR", str(tmp_path))
    api = Api(store=query_store("chat_files"))
    alice, bob, other = [api.new_user(n) for n in ("Alice", "Bob", "Other")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    path = "/messenger/rooms/" + room["id"]
    nonce = str(uuid.uuid4())
    upload = path + "/attachments/" + nonce + "?filename=clip.mp4"
    headers = {"X-User-Id": alice, "X-User-Password": api.passwords_by_user_id[alice], "Content-Type": "video/mp4"}
    for _ in range(2):
        assert api.client.put(upload, headers=headers, content=b"sample video").status_code == 200
    assert api.client.put(upload, headers=headers, content=b"different video").status_code == 409
    assert api.client.app.state.analytics.query("chat", "all")["series"][0]["total"] == 1
    messages = api.ok("GET", path, as_user=bob)["items"]
    assert [(m["kind"], m["text"]) for m in messages] == [("movie", "clip.mp4")]
    download = path + "/attachments/" + alice + "/" + nonce
    assert api.request("GET", download, as_user=other).status_code == 404
    assert api.request("GET", download, as_user=bob).content == b"sample video"
    assert not list(tmp_path.iterdir())
    response = api.client.get(download, headers={"X-User-Id": bob, "X-User-Password": api.passwords_by_user_id[bob],
                                                "Range": "bytes=2-5"})
    assert response.status_code == 206 and response.content == b"mple"
    assert response.headers["content-range"] == "bytes 2-5/12"
    for filename, upload_mime, download_mime in [
        ("notes.pdf", "application/octet-stream", "application/pdf"),
        ("document.html", "text/html", "application/octet-stream"),
    ]:
        nonce = str(uuid.uuid4())
        upload = f"{path}/attachments/{nonce}?filename={filename}"
        assert api.client.put(upload, headers={**headers, "Content-Type": upload_mime}, content=b"file").status_code == 200
        download = api.request("GET", f"{path}/attachments/{alice}/{nonce}", as_user=bob)
        assert download.headers["Content-Type"] == download_mime
        assert download.content == b"file"


def test_call_game_seats_connected_players_and_host_can_move_immediately(turn_secret):
    from game_platform.scaling_service import ScalablePlatform

    store = query_store("call_game")
    api = Api(store=store)
    api.platform = ScalablePlatform(store=store, clock=api.platform._clock, computer_move_delay_seconds=0)
    api.client.app.state.platform = api.platform
    host, peer, absent = [api.new_user(name) for name in ("Host", "Peer", "Absent")]
    game_id = api.new_game(owner=host, allowed_player_counts=(2, 3))
    room = api.ok("POST", "/messenger/rooms", as_user=host, json={"members": [peer, absent]})
    path = "/messenger/rooms/" + room["id"]
    call_id = str(uuid.uuid4())
    api.ok("POST", path, as_user=host, json={"kind": "video", "nonce": call_id})
    call = f"{path}/calls/{call_id}"
    for uid in (peer, host):
        api.ok("POST", call + "/join", as_user=uid)
    request = {"game_id": game_id, "nonce": str(uuid.uuid4())}
    assert api.request("POST", call + "/matches", as_user=absent, json=request).status_code == 410
    started = api.ok("POST", call + "/matches", as_user=host, json=request)
    assert started["status"] == "ongoing"
    assert [p["user_id"] for p in started["players"]] == [host, peer]
    assert started["turn_of_player_indices"] == [0]
    assert api.move(started["id"], as_user=host, next_turn=1).status_code == 201
    retry = api.ok("POST", call + "/matches", as_user=host, json=request)
    assert retry["id"] == started["id"] and retry["move_count"] == 1
    waiting = api.ok("POST", call + "/matches", as_user=host,
                     json={**request, "nonce": str(uuid.uuid4()), "target_player_count": 3})
    assert waiting["status"] == "waiting_for_players"
    assert [p["user_id"] for p in waiting["players"]] == [host, peer]


def test_safety_reports_require_participation_and_send_only_references(monkeypatch):
    api = Api(store=query_store("reports"))
    sent = []
    monkeypatch.setattr(api.client.app.state, "email_sender",
                        SimpleNamespace(send_message=lambda *args: sent.append(args)))
    alice, bob, other = [api.new_user(name) for name in ("Alice", "Bob", "Other")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    body = {"kind": "chat", "reference": room["id"], "player": bob, "category": "harassment"}
    path = "/users/me/safety-reports"
    assert api.request("POST", path, as_user=other, json=body).status_code == 404
    assert api.request("POST", path, as_user=alice, json={**body, "player": other}).status_code == 400
    assert api.request("POST", path, as_user=alice, json={**body, "message": "private"}).status_code == 422
    assert not sent
    for _ in range(5):
        assert api.request("POST", path, as_user=alice, json=body).status_code == 202
    assert api.request("POST", path, as_user=alice, json=body).status_code == 429
    assert len(sent) == 5 and sent[0][0] == "admin@buildplay.fun"
    assert room["id"] in sent[0][2] and "private" not in sent[0][2]


def test_other_player_sees_current_store_look_in_existing_chats_and_people():
    api = Api(store=query_store("chat_appearance"))
    viewer = api.new_user("Viewer")
    peer = api.new_user("Peer", tokens=1000)
    code = api.platform.ensure_user_code(api.platform.get_user(peer)).user_code
    api.ok("PUT", f"/friends/{code}", as_user=viewer)
    room = api.ok("POST", "/messenger/rooms", as_user=viewer, json={"members": [peer]})
    api.ok("POST", "/users/me/store/look", as_user=peer, json={
        "cosmetic_ids": ["avatar-animal-ant", "frame-tide", "name-aqua", "effect-aurora", "background-woodland"],
        "buy_missing": True,
    })
    expected = {
        "picture_url": "/static/avatars/shop/ant.png", "frame": "frame-tide",
        "name_color": "#4fd1c5", "name_effect": "effect-aurora", "background": "/static/backgrounds/woodland.png",
    }
    assert peer in api.ok("GET", f"/messenger/rooms/{room['id']}/info", as_user=viewer)["members"]
    for path in (f"/users?ids={peer}", "/messenger/people"):
        row, = api.ok("GET", path, as_user=viewer)
        assert row["id"] == peer
        assert expected.items() <= row.items()
        assert row.get("token_balance") is None and row.get("original_picture_url") is None
        assert "owned_cosmetic_ids" not in row
    api.ok("DELETE", "/users/me/equipped/frame-tide", as_user=peer)
    assert api.ok("GET", f"/users?ids={peer}", as_user=viewer)[0]["frame"] == ""
    assert api.ok("GET", "/messenger/people", as_user=viewer)[0]["frame"] == ""


@pytest.mark.parametrize("capacity", [2, 3])
def test_random_chat_requires_both_players_even_before_lobby_fills(capacity, turn_secret):
    from game_platform.scaling_service import ScalablePlatform

    store = query_store("random_chat")
    api = Api(store=store)
    api.platform = ScalablePlatform(store=store, clock=api.platform._clock, computer_move_delay_seconds=0)
    api.client.app.state.platform = api.platform
    alice, bob, carol = [api.new_user(name) for name in ("Alice", "Bob", "Carol")]
    game = api.new_game(owner=alice, allowed_player_counts=(2, 3))
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    path = "/messenger/rooms/" + room["id"]
    match = api.ok("POST", "/matches/random-opponent", as_user=alice,
                   json={"game_id": game, "target_player_count": capacity})
    api.ok("POST", f"/matches/{match['id']}/moves", as_user=alice,
           json={"move": {"turn_indices": [1]}, "expected_move_count": 0})
    joined = api.ok("POST", "/matches/random-opponent", as_user=bob,
                    json={"game_id": game, "target_player_count": capacity})
    assert joined["id"] == match["id"] and joined["random_opponent"]
    assert api.ok("GET", path, as_user=alice)["communication"] == {"allowed": False, "peers": {bob: False}}
    api.ok("POST", "/matches/" + match["id"] + "/reactions", as_user=alice, json={"emote": "🐼"})

    def send(target, kind="text"):
        return api.request("POST", target, as_user=alice,
                           json={"nonce": str(uuid.uuid4()), "kind": kind, "text": "Hello"})

    def consent(player, peer, allowed):
        return api.request("PUT", path + "/consent", as_user=player, json={"peer": peer, "allowed": allowed})

    for kind in ("text", "audio", "video"):
        assert send(path, kind).status_code == 403
    upload = path + "/attachments/" + str(uuid.uuid4()) + "?filename=hello.txt"
    assert api.request("PUT", upload, as_user=alice, json="content").status_code == 403
    assert consent(alice, carol, True).status_code == 403
    assert consent(alice, bob, True).json() == {"allowed": False, "peers": {bob: True}}
    assert send(path).status_code == 403
    for player, peer in [(alice, bob), (bob, alice)]:
        api.ok("PUT", "/friends/" + api.platform.get_user(peer).user_code, as_user=player)
    assert send(path).status_code == 403
    group = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob, carol]})
    group_path = "/messenger/rooms/" + group["id"]
    assert send(group_path).status_code == 403
    assert api.request("PATCH", group_path + "/info", as_user=alice, json={"title": "Hello"}).status_code == 403
    assert consent(bob, alice, True).json()["allowed"]
    assert api.ok("GET", path + "?after=0&status_after=0", as_user=alice)["communication"]["allowed"]
    assert send(group_path).is_success and send(path).is_success
    nonce = str(uuid.uuid4())
    api.ok("POST", path, as_user=alice, json={"nonce": nonce, "kind": "video"})
    call = path + "/calls/" + nonce
    api.ok("POST", call + "/join", as_user=alice)
    assert not consent(alice, bob, False).json()["allowed"]
    assert api.request("POST", call + "/join", as_user=bob).status_code == 403
    assert send(path).status_code == 403
    assert consent(alice, bob, True).json()["allowed"]
    api.ok("PUT", "/messenger/blocks/" + alice, as_user=bob)
    api.ok("PUT", "/messenger/blocks/" + alice + "?blocked=false", as_user=bob)
    assert send(path).status_code == 403
