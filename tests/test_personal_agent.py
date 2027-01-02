import time

import pytest

from game_platform import personal_agent as agent
from game_platform.game_builder import BuildAgent
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def test_companion_reads_builder_snapshot_without_remote_requests(tmp_path, monkeypatch):
    store = query_store("shared")
    try:
        api = Api(store=store)
        owner = api.new_user("Player")
        game = api.new_game(owner=owner, allowed_player_counts=(2,))
        store.game_catalog()
        builder = BuildAgent("runner", "", cache_dir=tmp_path, namespace=store.namespace)
        builder.catalog.update(store.builder_games())
        inode = builder.catalog.path.stat().st_ino
        before = store.client.reads, store.client.queries
        catalog = agent.CatalogFile(tmp_path / "catalog-shared")
        catalog.update(store.builder_games())
        companion = agent.Companion(api.platform, owner, catalog, builder.core_repository, {}, {})
        assert catalog.path.stat().st_ino == inode
        item, = companion.call("search_catalog", {"queries": []})["items"]
        assert item["id"] == game
        assert "hidden_aliases" not in item
        assert before == (store.client.reads, store.client.queries)
        calls = []
        def git(*args):
            calls.append(args[0])
            return b"abc" if args[0] == "rev-parse" else b""
        monkeypatch.setattr(builder.core_repository, "git", git)
        for _ in range(2):
            assert companion.call("list_core_directory", {"path": "core"})["commit"] == "abc"
        assert calls == ["rev-parse", "ls-tree", "ls-tree"]
        assert "error" in companion.call("read_core_file", {"path": "core/../config.json"})
    finally:
        store.close()


def test_consent_private_memory_and_single_use_decision(tmp_path, monkeypatch):
    store = query_store("companion")
    api = Api(store=store)
    monkeypatch.setattr(agent.Path, "home", lambda: tmp_path)
    owner, other = api.new_user("Player"), api.new_user("Other")
    store.game_catalog()
    agent.install(api.client.app, "runner")
    path = "/personal-agent"
    calls = []

    def run(runner, instructions, prompt, **options):
        calls.append((prompt, options))
        if options.get("web_search"):
            return "Public results"
        call = options["call_tool"]
        call("remember", {"notes": "Short games"})
        call("action", {"kind": "page", "id": "games"})
        return "Opening games"

    def read():
        for _ in range(100):
            result = api.ok("GET", path, as_user=owner)
            if not result["busy"]:
                return result
            time.sleep(.01)
        raise AssertionError("Turn did not complete")

    monkeypatch.setattr(agent, "run_codex", run)
    try:
        assert api.request("GET", path).status_code == 401
        body = {"message": "Show my games", "consent": False}
        assert api.request("POST", path, json=body, as_user=owner).status_code == 400
        assert api.request("POST", path, json=dict(body, consent=True), as_user=owner).status_code == 403
        assert calls == []
        api.ok("PATCH", "/me/consents", as_user=owner, json={"purpose": "agent", "allow": True})
        before = int(time.time() * 1000)
        sent = api.ok("POST", path, json=dict(body, consent=True), as_user=owner)
        result = read()
        question, reply = result["history"]
        assert question == sent["history"][0]
        assert before <= question["stamp"] <= reply["stamp"] <= int(time.time() * 1000)
        prompt, options = calls[0]
        assert api.passwords_by_user_id[owner] not in prompt
        assert not options.get("web_search")
        assert {tool["name"] for tool in options["tools"]} == {
            "list_core_directory", "read_core_file", "search_core", "search_catalog", "read_reference", "people", "activity", "matches",
            "board", "chats", "scratch", "remember", "action"}
        assert api.ok("GET", path, as_user=other)["history"] == []
        assert store.raw_get(store.ref("personal_agents", owner))["notes"] == "Short games"
        decision = {"token": result["action"]["token"], "accept": True}
        assert api.request("POST", path + "/decision", json=decision, as_user=other).status_code == 409
        assert api.ok("POST", path + "/decision", json=decision, as_user=owner)["id"] == "games"
        assert api.request("POST", path + "/decision", json=decision, as_user=owner).status_code == 409
        api.ok("POST", path, json=dict(body, consent=True, web=True, message="Public question"), as_user=owner)
        assert read()["history"][-1]["text"] == "Public results"
        assert calls[-1][0] == "Public question" and "tools" not in calls[-1][1]
        api.ok("PATCH", "/me/consents", as_user=owner, json={"purpose": "agent", "allow": False})
        count = len(calls)
        for web in (True, False):
            stale = dict(body, consent=True, web=web)
            assert api.request("POST", path, json=stale, as_user=owner).status_code == 403
        assert len(calls) == count
        assert read()["history"][-1]["text"] == "Public results"
    finally:
        store.close()


def test_no_other_players_chats_or_unseen_recipients():
    store = query_store("private")
    try:
        api = Api(store=store)
        owner = api.new_user("Player")
        store.raw_put(store.ref("messenger_rooms", "private"), {"id": "private", "members": {"other": "Other"}})
        companion = agent.Companion(api.platform, owner, None, None, {}, {})
        assert "error" in companion.call("chats", {"room": "private"})
        assert "error" in companion.call("action", {"kind": "send", "id": "private", "text": "Hi"})
        assert "error" in companion.call("action", {"kind": "page", "id": "build"})
        assert "error" in companion.call("scratch", {"file": "../other"})
        assert not companion.action
    finally:
        store.close()


def test_companion_cannot_offer_a_move_in_a_ranked_daily_challenge_or_tournament():
    from types import SimpleNamespace
    context = {"board": {"id": "match", "move_count": 0}, "ranked_daily_challenge": True}
    companion = agent.Companion(SimpleNamespace(_store=None), "owner", None, None, context, {})
    move = {"kind": "move", "id": "match", "text": '{"cell":4}'}
    assert "error" in companion.call("action", move)
    assert companion.action is None
    del context["ranked_daily_challenge"]
    context["tournament"] = True
    assert "error" in companion.call("action", move)
    assert companion.action is None
    del context["tournament"]
    assert companion.call("action", move) == {"offered": True}


def test_private_prompts_responses_and_confirmations_are_not_logged():
    from game_platform.observability import _omit_request_bodies
    for path in ("/personal-agent", "/personal-agent/decision", "/users/me/safety-reports",
                 "/users/me/safety-reports/", "/me/consents", "/me/consents/",
                 "/admin/tournaments/gift-cards", "/messenger/rooms/example",
                 "/tournaments/tic-tac-toe/facebook-visit", "/admin/tournament-promotions/" + "a" * 32):
        assert _omit_request_bodies({"path": path})
        assert _omit_request_bodies({"path": "/api" + path, "root_path": "/api"})


def test_regular_companion_skips_legacy_club_boards_and_reminders():
    from dataclasses import replace
    from types import SimpleNamespace
    from typing import cast

    from game_platform.store import Store

    store = query_store("companion_clubs")
    try:
        api = Api(store=cast(Store, store))
        owner, peer = api.new_user("Owner"), api.new_user("Peer")
        game = api.new_game(owner=owner, allowed_player_counts=(2,))
        regular = api.new_match(owner=owner, game_id=game, joiners=[peer])
        legacy = api.new_match(owner=owner, game_id=game, joiners=[peer])
        board = store.get_match(legacy)
        assert board is not None
        store.put_match(replace(board, club_id="game-night"))
        context = {"board": {"id": legacy}}
        companion = agent.Companion(api.platform, owner, SimpleNamespace(games={}), None, context, {})
        matches = companion.read("matches", {})
        assert isinstance(matches, dict) and [m["id"] for m in matches["items"]] == [regular]
        result = companion.read("board", {"id": regular})
        assert isinstance(result, dict) and result["id"] == regular
        with pytest.raises(ValueError):
            companion.read("board", {"id": legacy})
        with pytest.raises(ValueError):
            companion.propose({"kind": "remind", "id": legacy, "minutes": 5})
        ref = store.ref("personal_agents", owner)
        row = {"owner": owner}
        agent.schedule(row, [{"id": "wake", "match": legacy, "due": 10, "interval": 60}])
        store.raw_put(ref, row)
        with store.atomic():
            agent.deliver_due(api.platform, ref, 10)
        saved = store.raw_get(ref)
        assert saved is not None and not saved["reminders"]
        assert all(n.event != "personal_reminder" for n in api.platform.get_user(owner).notifications)
    finally:
        store.close()


def test_recurring_reminder_catches_up_once_and_stays_private():
    store = query_store("reminders")
    try:
        api = Api(store=store)
        owner, other = api.new_user("Player"), api.new_user("Other")
        game = api.new_game(owner=owner, allowed_player_counts=(2,))
        match = api.new_match(owner=owner, game_id=game, joiners=[other])
        ref = store.ref("personal_agents", owner)
        row = {"owner": owner}
        agent.schedule(row, [{"id": "wake", "match": match, "due": 10, "interval": 60}])
        store.raw_put(ref, row)
        for _ in range(2):
            with store.atomic():
                agent.deliver_due(api.platform, ref, 8000)
        assert store.raw_get(ref)["due"] == 10810
        notes = [n for n in store.get_user(owner).notifications if n.event == "personal_reminder"]
        assert len(notes) == 1 and notes[0].url == "/portal#match=" + match
        assert all(n.event != "personal_reminder" for n in store.get_user(other).notifications)
    finally:
        store.close()


def test_compaction_returns_preferences_and_removes_scratch(monkeypatch):
    from types import SimpleNamespace
    user = SimpleNamespace(recent_game_ids=(), saved_game_ids=())
    platform = SimpleNamespace(_store=None, get_user=lambda _: user)
    row = {"history": [{"role": "user", "text": "Hello"}] * 15}
    companion = agent.Companion(platform, "owner", SimpleNamespace(games={}), None, {}, row)

    def run(*args, **options):
        assert options["schema"]["required"] == ["reply", "notes"]
        call = options["call_tool"]
        assert call("scratch", {"file": "notes.txt", "content": "private"}) == {"written": True}
        assert call("scratch", {"file": "notes.txt"}) == "private"
        assert "error" in call("scratch", {"file": "../notes.txt"})
        return '{"reply":"Hi","notes":"Short games"}'

    monkeypatch.setattr(agent, "run_codex", run)
    assert companion.respond("runner", row) == "Hi"
    assert companion.notes == "Short games"
    assert not companion.scratch.exists()


@pytest.mark.parametrize("decision", ["dismissed", "escalated"])
@pytest.mark.parametrize("rotate", [False, True])
def test_single_reply_report_delivery_and_disposition(monkeypatch, decision, rotate, tmp_path):
    import json
    from types import SimpleNamespace
    from game_platform.agent_safety import review

    store = query_store("agent_reports")
    try:
        api = Api(store=store)
        owner, other = api.new_user("Reporter"), api.new_user("Stranger")
        history = [{"role": "user", "text": "Unrelated question", "stamp": 1},
                   {"role": "assistant", "text": "Unrelated answer", "stamp": 2},
                   {"role": "assistant", "text": "Harmless example", "stamp": 3}]
        ref = store.ref("personal_agents", owner)
        row = {"owner": owner, "history": history}
        store.raw_put(ref, row)
        mailbox = []
        from game_platform.senders import QueuedEmailSender
        from game_platform.outbound_mail import Outbox, QueueError
        # Replace transport entirely. Discard destination and use local storage only.
        broker = Outbox(tmp_path / "synthetic")
        sender = QueuedEmailSender()
        attempts = []
        def enqueue(reason, payload, *, key=None, ttl=None):
            safe = {"to": ["fixture@example.invalid"], "text": payload["text"]}
            result = broker.enqueue(reason, safe, key, ttl)
            attempts.append(result["id"])
            if len(attempts) == 1:
                raise QueueError("Lost acknowledgement")
            return result
        sender.outbox = SimpleNamespace(enqueue=enqueue)
        monkeypatch.setattr(api.client.app.state, "email_sender", sender)
        messages = agent.public_state(row)["history"]
        assert "report_ref" not in messages[0]
        key = messages[2]["report_ref"]
        body = {"kind": "agent", "reference": key, "category": "inappropriate-content"}
        path = "/users/me/safety-reports"
        assert api.request("POST", path, as_user=other, json=body).status_code == 404
        assert api.request("POST", path, as_user=owner, json={**body, "text": "forged"}).status_code == 422
        assert not mailbox
        assert api.request("POST", path, as_user=owner, json=body).status_code == 503
        assert api.request("POST", path, as_user=owner, json=body).status_code == 202
        assert api.request("POST", path, as_user=owner, json=body).status_code == 202
        assert len(attempts) == 2 and attempts[0] == attempts[1]
        # Claim a real broker row, fail before transmission, then simulate
        # acceptance only on redelivery. No external transport is involved.
        now = time.time()
        first = broker.claim(now)
        assert first["id"] == attempts[0]
        assert broker.claim(now) is None
        broker.complete(first, [], {}, "synthetic transient failure", retry=True)
        assert broker.claim(now) is None
        retry = broker.claim(now + 120)
        assert retry["id"] == first["id"] and retry["attempt"] != first["attempt"]
        recipients = json.loads(retry["remaining"])
        assert len(recipients) == 1
        broker.before_data(retry, recipients, {})
        mailbox.append(json.loads(retry["payload"])["text"])
        broker.complete(retry, recipients, {}, "synthetic acceptance")
        assert broker.claim(now + 240) is None
        # Moderator lookup must survive rotation of recent messages.
        if rotate:
            snapshot = store.raw_get(ref)
            snapshot["history"] = []
            store.raw_put(ref, snapshot)
        receipt, = mailbox
        assert key in receipt and "Unrelated" not in receipt and "Harmless" not in receipt
        case = review(store, owner, key)
        assert case["text"] == "Harmless example" and "Unrelated" not in str(case)
        assert "reply_reports" not in agent.public_state(store.raw_get(ref))
        assert review(store, owner, key, decision)["state"] == decision
        if rotate:
            with pytest.raises(LookupError):
                review(store, owner, key)
        else:
            assert "text" not in review(store, owner, key)
        replay = api.request("POST", path, as_user=owner, json=body)
        assert replay.status_code == (404 if rotate else 202)
        assert len(mailbox) == 1 and broker.claim(now + 360) is None
    finally:
        store.close()
