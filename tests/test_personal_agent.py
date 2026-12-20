import time

from game_platform import personal_agent as agent
from game_platform.game_builder import BuildAgent
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def test_companion_reads_builder_snapshot_without_remote_requests(tmp_path, monkeypatch):
    store = query_store("shared")
    try:
        api = Api(store=store)
        owner = api.new_user("Player")
        game = api.new_game(owner=owner)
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
        assert calls == []
        api.ok("POST", path, json=dict(body, consent=True), as_user=owner)
        result = read()
        prompt, options = calls[0]
        assert api.passwords_by_user_id[owner] not in prompt
        assert not options.get("web_search")
        assert {tool["name"] for tool in options["tools"]} == {
            "list_core_directory", "read_core_file", "search_catalog", "people", "activity", "matches",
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


def test_private_prompts_responses_and_confirmations_are_not_logged():
    from game_platform.observability import _omit_request_bodies
    for path in ("/personal-agent", "/personal-agent/decision"):
        assert _omit_request_bodies({"path": path})
        assert _omit_request_bodies({"path": "/api" + path, "root_path": "/api"})
