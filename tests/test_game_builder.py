"""Regression coverage for the portal's private authoring conversations."""
import base64
from ipaddress import ip_network
import json
from dataclasses import replace
from email.message import Message
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest
import quickjs
from PIL import Image
from fastapi.testclient import TestClient
from google.api_core.exceptions import Aborted

from game_platform.api import create_app
from game_platform.game_artifacts import validate_artifact
from game_platform import game_builder, game_builder_materials
from game_platform.game_builder import BuildAgent, run_turn
from game_platform import report_build
from game_platform.report_build import BuildDeleted, ReportBuild
from game_platform.game_builder_codex import MODEL, CodexError, ReviewTurn, Session, builder_login, command
from game_platform.game_catalog import GameCatalog
from game_platform.game_contract import verify_examples
from game_platform.game_logic import GameLogic, InvalidMoveError
from game_platform.game_ui_actions import exercise_opening_bid, scene_event
from game_platform.game_walkthrough import replay_walkthrough
from game_platform.scaling_service import ScalablePlatform
from game_platform.service import InvalidRequestError
from game_platform.tests.fake_firestore import Transaction, query_store

COVER_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9">'
             '<circle cx="8" cy="4.5" r="2"/></svg>')
REQUEST = {"text": "Build Three Squares, a game about claiming squares."}


def example_plan(moves=4, units=1):
    return {"mechanics": ["Play a move"], "commitments": [],
            "match_scope": {"format": "requested_series" if units > 1 else "standalone",
                            "format_and_estimate": f"Score after {units} rounds of {moves} moves.",
                            "moves_per_unit": moves, "units_per_match": units}}


def credentials(user):
    return {"X-User-Id": user.id, "X-User-Password": user.password}


def submit(client, owner, body=REQUEST):
    response = client.post("/bug-reports", headers=owner, json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def queue(jobs, identifier):
    version = jobs.store.get_bug_report(identifier)["updated_at"]
    assert jobs.poll(identifier, version)["stage"] == "running"
    return version


def act(agent, platform, jobs, identifier):
    version = queue(jobs, identifier)
    claimed = jobs.claim(identifier)
    assert claimed and jobs.claim(identifier) is None
    run_turn(agent, platform, jobs, claimed)
    assert not list(jobs.due())
    return jobs.poll(identifier, version)


def test_retired_conversation_api_and_worker_do_not_accept_independent_builds():
    store = query_store("retired")
    platform = ScalablePlatform(store=store)
    store.seed_game_catalog(GameCatalog({}, {}))
    owner = credentials(platform.create_user(display_name="Builder"))
    client = TestClient(create_app(platform))
    for method, path in [("GET", ""), ("POST", ""), ("GET", "/old"), ("DELETE", "/old"),
                         ("POST", "/old/messages"), ("GET", "/old/attachments/0/0")]:
        assert client.request(method, "/me/game-builds" + path, headers=owner).status_code == 404
    jobs = ReportBuild(store)
    store.raw_put(jobs.ref("old"), {"id": "old", "lease_until": 0, "stage": "queued"})
    assert jobs.claim("old") is None and not list(jobs.due())
    assert not list(jobs.take_stalled_alerts())


def test_builder_screenshot_reaches_the_model_as_an_image(monkeypatch):
    store = query_store("builder-media")
    platform = ScalablePlatform(store=store)
    store.seed_game_catalog(GameCatalog({}, {}))
    owner = credentials(platform.create_user(display_name="Builder"))
    other = credentials(platform.create_user(display_name="Other"))
    client = TestClient(create_app(
        platform, game_builder_codex_user="test-builder", game_builder_origin="http://127.0.0.1:8000"))
    screenshot = BytesIO()
    Image.new("RGB", (80, 40), "purple").save(screenshot, format="PNG")
    image = {"name": "board.png", "mime": "image/png", "data": base64.b64encode(screenshot.getvalue()).decode()}
    id = submit(client, owner, {**REQUEST, "attachments": [image]})
    path = f"/me/feedback/{id}/attachments/initial/0"
    assert client.get(path, headers=owner).content == screenshot.getvalue()
    assert client.get(path, headers=other).status_code == 404

    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")

    def vision_response(instructions, prompt, *, inputs, **options):
        assert REQUEST["text"] in prompt
        assert "board.png" in inputs[0]["text"]
        assert inputs[1]["type"] == "image"
        pixels = Image.open(BytesIO(base64.b64decode(inputs[1]["url"].split(",", 1)[1])))
        red, green, blue = pixels.getpixel((20, 20))
        assert red > 100 and green < 10 and blue > 100
        return json.dumps({"name": "Board review", "outcome": "answered",
                           "message": "The board is purple.", "matches": []})

    monkeypatch.setattr(agent, "respond", vision_response)
    result = act(agent, platform, ReportBuild(store), id)
    assert result["message"] == "The board is purple."
    assert result["stage"] == "answered"


def test_build_conversation_links_duplicates_and_retains_the_game_for_revisions(monkeypatch):
    store = query_store("builder")
    platform = ScalablePlatform(store=store)
    owner = credentials(platform.create_user(display_name="Builder"))
    other = credentials(platform.create_user(display_name="Other player"))
    app = create_app(platform, game_builder_codex_user="test-builder", game_builder_origin="http://127.0.0.1:8000")
    # Deliberately drive the worker one turn at a time, without starting the
    # application lifespan or calling a paid provider.
    client = TestClient(app)
    jobs = ReportBuild(store)
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    game = SimpleNamespace(id="existing", name="Square Game", category="board", popularity_score=42,
                           alternative_names=(),
                           hidden_alternative_names=("Three-Squares",), description="Claim squares.")
    store.seed_game_catalog(GameCatalog({game.id: game}, {}))
    monkeypatch.setattr(agent, "game_api", lambda *args, **kwargs: pytest.fail("HTTP catalog request"))

    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        if "current_game" in context:
            return json.dumps({"name": "Three Squares", "outcome": "edit",
                               "matches": [context["current_game"]["ref"]], "message": "Resize the board."})
        first = len(context["conversation"]) == 1
        if first:
            match, = context["catalog_mentions"]["items"]
            assert match["name"] == "Square Game" and "hidden_aliases" not in match
        return json.dumps({
            "name": "Three Squares", "outcome": "clarification" if first else "build",
            "matches": [1, 777], "message": "How should it differ from Square Game?",
        })

    monkeypatch.setattr(agent, "respond", respond)
    applied = []

    def author(row, messages, platform, stage, publish, *, catalog_review):
        assert (catalog_review is None) == bool(row["game_id"])
        applied.append(row["game_id"])
        stage("play_tests")
        created_game = SimpleNamespace(**{**vars(game), "id": "three-squares", "name": "Three Squares"})
        store.seed_game_catalog(GameCatalog({game.id: game, created_game.id: created_game}, {}))
        publish("three-squares", "Three Squares")
        return {"message": "Your game is ready."}

    monkeypatch.setattr(agent, "author", author)
    id = submit(client, owner)
    url = "/me/feedback/" + id
    assert client.get(url, headers=other).status_code == 404
    assert client.get("/me/feedback", headers=other).json()["items"] == []
    waiting = act(agent, platform, jobs, id)
    assert waiting["stage"] == "awaiting_reply"
    assert waiting["links"] == [{"id": "existing", "name": "Square Game"}]
    assert not applied
    for i, text in enumerate(["Add a rotating board.", "Make the board smaller."], 2):
        command = {"id": f"builder-request-0{i}", "text": text}
        assert client.post(url + "/messages", headers=owner, json=command).is_success
        result = act(agent, platform, jobs, id)
        assert result["game_id"] == "three-squares" and result["stage"] == "ready"
        assert client.get(url, headers=owner).json()["game_id"] == "three-squares"
    assert applied == [None, "three-squares"]
    assert client.get("/me/feedback", headers=owner).json()["items"][0]["game_name"] == "Three Squares"


def test_build_cannot_switch_games_or_fork_a_variant_in_the_same_chat(monkeypatch):
    store = query_store("builder")
    platform = ScalablePlatform(store=store)
    owner = credentials(platform.create_user(display_name="Player"))
    client = TestClient(create_app(
        platform, game_builder_codex_user="test-builder", game_builder_origin="http://127.0.0.1:8003"))
    games = {key: SimpleNamespace(id=key, name=key.title(), category="board", popularity_score=42,
                                  alternative_names=(), hidden_alternative_names=(), description="")
             for key in ("first", "second")}
    store.seed_game_catalog(GameCatalog(games, {}))
    agent = BuildAgent("test-builder", "http://127.0.0.1:8003")
    jobs = ReportBuild(store)
    targets = []

    def review(instructions, prompt, **options):
        context = json.loads(prompt)
        assert game_builder.REVIEW in instructions and game_builder.EDIT_REVIEW in instructions
        assert context.get("current_game", {}).get("name") == current
        return json.dumps({"name": "Reverse", "outcome": outcome, "matches": refs, "message": reply})

    def author(row, messages, platform, stage, publish, *, catalog_review):
        targets.append(row["game_id"])
        if row["game_id"]:
            publish(row["game_id"], row["title"])
        else:
            assert catalog_review["game"] == "Reverse"
            publish("reverse", "Reverse")
        return {"message": "Done"}

    monkeypatch.setattr(agent, "respond", review)
    monkeypatch.setattr(agent, "author", author)
    for i, (text, current, outcome, refs, reply, expected) in enumerate([
        ("Make First brighter", None, "edit", [1], "", "first"),
        ("Fix a typo in Second", "First", "edit", [2], "", "first"),
        ("Reverse the win condition", "First", "clarification", [2], "Create a new game called Reverse?", "first"),
        ("Yes, call it Reverse", "First", "build", [2], "Reverse the win condition", "first"),
    ], 1):
        if i == 1:
            identifier = submit(client, owner, {"text": text})
        else:
            message = {"id": f"builder-request-0{i}", "text": text}
            assert client.post(f"/me/feedback/{identifier}/messages", headers=owner, json=message).is_success
        result = act(agent, platform, jobs, identifier)
        assert result["game_id"] == expected
        assert result["stage"] == ["ready", "answered", "awaiting_reply", "answered"][i - 1]
    assert targets == ["first"]


def test_delete_stops_only_the_owned_build_and_discards_a_late_reply():
    store = query_store("builder")
    platform = ScalablePlatform(store=store)
    store.seed_game_catalog(GameCatalog({}, {}))
    owner = credentials(platform.create_user(display_name="Builder"))
    other = credentials(platform.create_user(display_name="Other player"))
    client = TestClient(create_app(platform))
    jobs = ReportBuild(store)
    identifier = submit(client, owner)
    kept = submit(client, owner, {"text": "Keep this conversation."})
    version = queue(jobs, identifier)
    queue(jobs, kept)
    claimed = jobs.claim(identifier)
    url = "/me/feedback/" + identifier
    assert client.delete(url, headers=other).status_code == 404
    assert client.delete(url, headers=owner).is_success
    with pytest.raises(BuildDeleted):
        jobs.update(claimed, stage="ready", message="Late reply")
    assert jobs.poll(identifier, version)["stage"] == "superseded"
    assert [row["id"] for row in jobs.due()] == [kept]
    assert jobs.claim(identifier) is None


def test_build_creator_survives_revisions_and_merge_and_clears_on_deletion():
    from game_platform.tests.helpers import Api

    store = query_store("builder")
    try:
        api = Api(store=store)
        api.client.app.state.platform = ScalablePlatform(store=store, clock=api.platform._clock)
        store.raw_put(store.collection("meta").document("account_lookups"), {"ready": True})
        owner = api.new_user("Builder")
        survivor = api.new_user("Survivor")
        game_id = api.new_game(owner=owner)
        original = store.get_game(game_id)
        assert original.creator_user_id is None
        jobs = ReportBuild(store)
        identifier = submit(api.client, credentials(store.get_user(owner)))
        queue(jobs, identifier)
        row = jobs.claim(identifier)
        jobs.update(row, stage="designing", draft_name=original.name)
        jobs.update(row, stage="ready", message="Ready", game_id=game_id, title=original.name)
        assert store.get_user(owner).created_game_ids == (game_id,)
        assert store.get_game_without_code(game_id).creator_user_id == owner
        store.add_game_version(replace(original, version=2))
        assert store.get_game(game_id).creator_user_id == owner
        assert "creator_user_id" not in api.ok("GET", f"/games/{game_id}", as_user=owner)

        # Simulate a pre-migration game and resume across account pages.
        store.set_game_creator(game_id, None, previous=owner)
        assert not jobs.backfill_creators(limit=1)
        assert not jobs.backfill_creators(limit=1)
        assert jobs.backfill_creators(limit=1)
        assert store.get_game_version(game_id, 1).creator_user_id == owner
        api.ok("POST", f"/users/{owner}/merge", as_user=owner,
               json={"into_user_id": survivor, "into_password": api.passwords_by_user_id[survivor]})
        assert store.get_user(survivor).created_game_ids == (game_id,)
        assert "publish" in store.get_user(survivor).badge_dates
        assert store.get_game_version(game_id, 1).creator_user_id == survivor
        store.delete_user(survivor)
        assert store.get_game(game_id).creator_user_id is None
        assert store.get_game_version(game_id, 2).creator_user_id is None
    finally:
        store.close()


def queued_build():
    store = query_store("builder")
    platform = ScalablePlatform(store=store)
    store.seed_game_catalog(GameCatalog({}, {}))
    owner = credentials(platform.create_user(display_name="Builder"))
    identifier = submit(TestClient(create_app(platform)), owner)
    jobs = ReportBuild(store)
    version = queue(jobs, identifier)
    return platform, jobs, identifier, version


def test_catalog_failure_traces_operation_without_private_exception_text(monkeypatch):
    platform, jobs, identifier, version = queued_build()
    events = []

    def review(*args):
        raise game_builder.TransientBuildError("private catalog input")

    monkeypatch.setattr(game_builder, "trace_build", lambda row, event, **meta: events.append((event, meta)))
    run_turn(SimpleNamespace(review=review), platform, jobs, jobs.claim(identifier))

    assert jobs.poll(identifier, version)["stage"] == "failed"
    [failure] = [meta for event, meta in events if event == "failed"]
    assert failure["stage"] == "checking_catalog"
    assert failure["phase"] == "review_catalog"
    assert failure["error_type"] == "TransientBuildError"
    assert failure["error_module"] == game_builder.__name__
    assert failure["error_line"] > 0
    assert "private catalog input" not in json.dumps(events)


def test_catalog_lease_refresh_retries_a_firestore_abort(monkeypatch):
    platform, jobs, identifier, version = queued_build()
    row = jobs.claim(identifier)
    job_path = jobs.ref(identifier).path
    original_commit = Transaction._commit
    attempts = 0

    def commit(transaction):
        nonlocal attempts
        if (transaction._staged.get(job_path) or {}).get("stage") == "checking_catalog":
            attempts += 1
            if attempts == 2:
                raise Aborted("test contention during catalog lease refresh")
        original_commit(transaction)

    def review(history, games, refresh, current_id):
        refresh()
        return {"name": "", "outcome": "answered", "message": "Catalog reply", "matches": []}

    monkeypatch.setattr(Transaction, "_commit", commit)
    run_turn(SimpleNamespace(review=review), platform, jobs, row)

    assert attempts == 3
    assert jobs.poll(identifier, version)["stage"] == "answered"


@pytest.mark.parametrize(("review_outcome", "author_outcome", "expected"), [
    ("answered", None, "answered"),
    ("build", "incomplete", "failed"),
    ("build", "clarification", "awaiting_reply"),
])
def test_build_result_distinguishes_failure_from_a_normal_pause(review_outcome, author_outcome, expected):
    platform, store, id, version = queued_build()
    row = store.claim(id)

    def author(*args, catalog_review):
        assert author_outcome is not None
        assert catalog_review == {
            "game": "Three Squares", "findings": "Catalog reply",
            "games_checked": 1, "related_games": ["A related game"],
        }
        assert store.stage(row) == "designing"
        return {"outcome": author_outcome, "message": "Builder reply"}

    store.store.seed_game_catalog(GameCatalog({"existing": SimpleNamespace(name="A related game")}, {}))
    agent = SimpleNamespace(
        review=lambda *args: {"name": "Three Squares", "outcome": review_outcome,
                              "message": "Catalog reply", "matches": ["existing"]},
        author=author,
    )
    run_turn(agent, platform, store, row)
    result = store.poll(id, version)
    assert result["stage"] == expected and not list(store.due())
    assert result["game_id"] is None


@pytest.mark.parametrize("claimed", [False, True])
def test_stalled_request_alerts_once_and_leaves_build_recoverable(monkeypatch, claimed):
    platform, store, id, version = queued_build()
    now = game_builder.time.time()
    monkeypatch.setattr(game_builder.time, "time", lambda: now)
    if claimed:
        row = store.claim(id)
        store.update(row, stage="designing")
        deadline = report_build.LEASE_SECONDS + report_build.LEASE_ALERT_GRACE
    else:
        deadline = report_build.QUEUE_ALERT_SECONDS
    now += deadline - 1
    assert list(store.take_stalled_alerts()) == []
    now += 1
    assert list(store.take_stalled_alerts()) == [(id, "designing" if claimed else "queued")]
    assert list(store.take_stalled_alerts()) == []
    assert store.claim(id)
    assert list(store.take_stalled_alerts()) == []
    emails = []
    sender = SimpleNamespace(send_message=lambda *args: emails.append(args))
    game_builder.email_build_alert(sender, id, "designing" if claimed else "queued", "stalled")
    (destination, subject, body), = emails
    assert destination == game_builder.BUILD_ALERT_EMAIL
    assert subject == "BuildPlay game build stalled"
    assert "#feedback=" + id in body and REQUEST["text"] not in body


def test_review_searches_large_local_catalog_in_one_session(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    games = {str(i): SimpleNamespace(id=str(i), name=f"Square {i}", alternative_names=(),
                                     category=None, popularity_score=None,
                                     hidden_alternative_names=(), description="Claim squares.")
             for i in range(250)}
    games["tiles"] = SimpleNamespace(id="tiles", name="Tile Game", alternative_names=("Chassé",),
                                    category="board", popularity_score=51.5, hidden_alternative_names=("Tile Chase",),
                                    description="Trade pieces.\n" + "a" * 400, code="private code")
    history = [{"role": "user", "text": "Look online for ideas which aren't in the BuildPlay catalog."}]
    calls = []
    reply = "Try trading spaces. Source: https://example.com/variants"

    def respond(instructions, prompt, *, schema, web_search, tools, call_tool, **options):
        calls.append(web_search)
        context = json.loads(prompt)
        assert context["conversation"] == history
        assert context["latest_player_message"] == history[0]["text"]
        assert context["catalog_size"] == 251 and not context["catalog_mentions"]["items"]
        assert "Tile Game" not in prompt and "Square 1" not in prompt
        assert [tool["name"] for tool in tools] == ["search_catalog", "read_reference", "propose_platform_change"]
        path = agent.catalog.path
        assert path.stat().st_mode & 0o777 == 0o400
        lines = path.read_text(encoding="utf-8").splitlines()
        assert json.loads(lines[0])["categories"] == context["categories"]
        assert len(lines) == 252 and "private code" not in lines[-1]
        assert all("Tile Chase" not in line and "hidden_aliases" not in line for line in lines)
        for query in ["CHASSE\u0301", "tile-chase", "trade pieces"]:
            item, = call_tool("search_catalog", {"queries": [query]})["items"]
            assert item["name"] == "Tile Game" and item["aliases"] == ["Chassé"]
            assert len(item["description"]) == 350 and "hidden_aliases" not in item
        assert item["category"] == "board" and item["popularity_score"] == 51.5
        page = call_tool("search_catalog", {"queries": ["squares", "Tile Chase"]})
        assert page["items"][0]["name"] == "Tile Game"
        assert page["total"] == 251 and page["next_offset"] == len(page["items"])
        last = call_tool("search_catalog", {"queries": [], "offset": 250})
        assert last["items"] == [item] and last["next_offset"] is None
        assert game_builder.agent_text("shared/reference") in instructions
        assert "text" in call_tool("read_reference", {"file": "categories.json"})
        assert "error" in call_tool("read_scratch_file", {"filename": "catalog.jsonl"})
        assert "error" in call_tool("search_catalog", {"queries": [], "offset": -1})
        return json.dumps({"name": "", "outcome": "answered", "message": reply,
                           "matches": [item["ref"], 200, 500]})

    monkeypatch.setattr(agent, "respond", respond)
    result = agent.review(history, games, lambda: None)

    assert calls == [True]
    assert result == {"name": "", "outcome": "answered", "message": reply, "matches": ["tiles"]}


def test_workers_share_one_catalog_and_keep_active_references_across_replacements(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    def worker():
        return BuildAgent("test-builder", "http://127.0.0.1:8000", cache_dir=tmp_path, namespace="test")

    first, second = worker(), worker()
    assert first.core_repository.directory == second.core_repository.directory == tmp_path / "core.git"
    assert first.catalog.path == second.catalog.path
    game = SimpleNamespace(id="b", name="Square Game", category="board", popularity_score=50,
                           description="Claim squares.", alternative_names=(), hidden_alternative_names=())
    games = {game.id: game}
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda agent: agent.catalog.update(games), (first, second)))
    path = first.catalog.path
    original = path.stat().st_ino
    third = worker()
    third.catalog.update(dict(games))
    assert path.stat().st_ino == original and path.stat().st_mode & 0o777 == 0o400

    added = SimpleNamespace(**{**vars(game), "id": "a", "name": "Another Game"})
    updated = {**games, added.id: added}
    second.catalog.update(updated)
    current = path.stat().st_ino
    assert current != original

    def square_ref(agent):
        item, = agent.catalog.search({"queries": ["Square Game"]})["items"]
        return item["ref"]

    assert square_ref(first) == square_ref(third) == 1
    assert square_ref(second) == 2
    first.catalog.update(updated)
    assert square_ref(first) == 2 and path.stat().st_ino == current


def test_builder_reuses_catalog_until_visible_metadata_changes_without_remote_reads():
    from game_platform.tests.helpers import Api

    store = query_store("builder")
    api = Api(store=store)
    try:
        owner = api.new_user("Builder")
        game_id = api.new_game(owner=owner)
        store.game_catalog()
        catalog = game_builder.CatalogFile()

        def snapshot():
            before = store.client.reads, store.client.queries
            catalog.update(store.builder_games())
            assert before == (store.client.reads, store.client.queries)
            return catalog.path.stat().st_ino

        original = snapshot()
        assert snapshot() == original
        game = store.get_game(game_id)
        store.put_game_version(replace(game, description="New summary", category="board", popularity_score=75))
        changed = snapshot()
        assert changed != original
        item, = catalog.search({"queries": ["New summary"]})["items"]
        assert item["category"] == "board" and item["popularity_score"] == 75
        store.put_game_version(replace(store.get_game(game_id), code="unrelated change"))
        assert snapshot() == changed
        store.set_game_published(game_id, False)
        assert snapshot() != changed and not catalog.search({"queries": []})["items"]
        store.set_game_published(game_id, True)
        snapshot()
        assert catalog.search({"queries": []})["total"] == 1
        store.delete_game(game_id)
        snapshot()
        assert not catalog.search({"queries": []})["items"]
    finally:
        store.close()


def test_repeated_play_batches_check_ownership_without_writing_every_event(monkeypatch):
    _, jobs, identifier, _ = queued_build()
    row = jobs.claim(identifier)
    jobs.update(row, stage="play_tests", submission_id="same")
    client = jobs.store.client
    writes = client.writes
    jobs.update(row, stage="play_tests", submission_id="same")
    assert client.writes == writes
    with pytest.raises(BuildDeleted):
        jobs.update({**row, "lease": "stale"}, stage="play_tests", submission_id="same")
    jobs.update(row, stage="play_tests", submission_id="new")
    assert client.writes > writes
    writes = client.writes
    now = game_builder.time.time()
    monkeypatch.setattr(game_builder.time, "time", lambda: now + 31)
    jobs.update(row, stage="play_tests", submission_id="new")
    assert client.writes > writes


def test_interrupted_play_tests_still_recover_a_published_game(monkeypatch):
    platform, store, id, version = queued_build()
    row = store.claim(id)
    store.update(row, stage="play_tests", submission_id="staged")
    now = game_builder.time.time()
    monkeypatch.setattr(game_builder.time, "time", lambda: now + report_build.LEASE_SECONDS + 1)
    game = SimpleNamespace(id="recovered", name="Published Game")
    from game_platform.ui_authoring import progress_ref
    store.store.raw_put(progress_ref(store.store, "staged"), {"game_id": game.id})
    monkeypatch.setattr(platform, "get_game", lambda id, **_: game if id == game.id else None)
    run_turn(SimpleNamespace(), platform, store, store.claim(id))
    saved = store.poll(id, version)
    assert saved["stage"] == "ready" and saved["game_id"] == game.id


@pytest.mark.parametrize(("web_search", "item_type", "mode", "allowed"), [
    (True, "webSearch", "live", True),
    (False, "webSearch", "disabled", False),
    (True, "commandExecution", "live", False),
    (True, "imageGeneration", "live", False),
    (True, "unknownFutureTool", "live", False),
])
def test_codex_runner_allows_only_opted_in_web_search(monkeypatch, web_search, item_type, mode, allowed):
    args = command("test.service", web_search=web_search)
    assert f'web_search="{mode}"' in args
    assert {"DynamicUser=yes", "ProtectHome=yes", "NoNewPrivileges=yes", "ProtectSystem=strict",
            "CPUQuota=50%", "MemoryMax=800M", "MemorySwapMax=0", "TasksMax=64",
            "LimitNOFILE=1024", "LimitFSIZE=32M", "RuntimeMaxSec=2700",
            "IPAddressAllow=127.0.0.53/32", "--setenv=TMPDIR=/run/buildplay-work"} <= set(args)
    assert any(arg.startswith("TemporaryFileSystem=/run/buildplay-work:size=128M,nr_inodes=4096")
               for arg in args)
    disabled = {args[i+1] for i, arg in enumerate(args) if arg == "--disable"}
    assert {"browser_use", "shell_tool", "unified_exec", "apps", "plugins", "code_mode"} <= disabled
    # systemd-run on the production VM requires literal address prefixes.
    denied = next(arg.split("=", 1)[1] for arg in args if arg.startswith("IPAddressDeny="))
    assert {ip_network(item) for item in denied.split()} == {
        ip_network("127.0.0.0/8"), ip_network("::1/128"), ip_network("169.254.0.0/16"), ip_network("fe80::/10"),
        ip_network("10.0.0.0/8"), ip_network("172.16.0.0/12"), ip_network("192.168.0.0/16"), ip_network("fc00::/7")
    }
    assert not any("BindPaths" in arg or "--uid=" in arg for arg in args)
    for path in ("/opt/game-platform", "/run/buildplay-review", "/tmp", "/var/tmp"):
        assert any(arg.startswith("InaccessiblePaths=") and path in arg for arg in args)

    session = Session.__new__(Session)
    thread = {"thread": {"id": "thread"}, "model": MODEL, "approvalPolicy": "never",
              "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []}
    events = iter([
        {"method": "item/started", "params": {"item": {"type": item_type}}},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "Research reply"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
    ])
    monkeypatch.setattr(session, "request", lambda *args: thread)
    monkeypatch.setattr(session, "send", lambda event: None)
    monkeypatch.setattr(session, "read", lambda deadline: next(events))

    if allowed:
        assert session.run("Instructions", "Research prompt", web_search=web_search) == "Research reply"
    else:
        with pytest.raises(CodexError, match="outside the BuildPlay authoring scope"):
            session.run("Instructions", "Research prompt", web_search=web_search)


def test_unoffered_tool_is_denied_before_dispatch(monkeypatch):
    session = Session.__new__(Session)
    thread = {"thread": {"id": "thread"}, "model": MODEL, "approvalPolicy": "never",
              "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []}
    events = iter([
        {"method": "item/tool/call", "id": 40, "params": {
            "threadId": "thread", "tool": "read_current_game", "arguments": {}}},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "Done"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
    ])
    sent = []
    monkeypatch.setattr(session, "request", lambda *args: thread)
    monkeypatch.setattr(session, "send", sent.append)
    monkeypatch.setattr(session, "read", lambda deadline: next(events))
    session.run("Instructions", "Check", tools=[game_builder.CATALOG_TOOL],
                call_tool=lambda *_: pytest.fail("Dispatched a tool outside this session"))
    assert sent[-1]["id"] == 40 and sent[-1]["error"]["code"] == -32601


def test_paired_specialists_split_one_specialist_budget_without_changing_permissions():
    normal = set(command("test.service"))
    paired = set(command("test.service", paired_specialist=True))
    assert paired - normal == {"CPUQuota=25%", "MemoryMax=400M", "TasksMax=32",
                               "TemporaryFileSystem=/run/buildplay-work:size=64M,nr_inodes=2048,mode=1777 "
                               "/dev/shm:size=8M,mode=1777"}
    assert len(normal - paired) == 4


def test_builder_login_only_shares_the_current_provider_access_token(tmp_path):
    home = tmp_path / ".codex"
    home.mkdir()
    token = "fixture." + base64.urlsafe_b64encode(b'{"exp": 9999999999}').decode() + ".fixture"
    (home / "auth.json").write_text(json.dumps({"tokens": {
        "account_id": "fixture", "access_token": token, "refresh_token": "private",
    }}))
    assert builder_login(SimpleNamespace(pw_dir=tmp_path)) == {"accessToken": token, "chatgptAccountId": "fixture"}


def test_codex_authoring_stages_reuse_one_thread(monkeypatch):
    session = Session.__new__(Session)
    thread = {"thread": {"id": "same-thread"}, "model": MODEL, "approvalPolicy": "never",
              "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []}
    requests = []
    sent = []
    events = iter([
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "rules"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "presentation"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "reviewed"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "localized"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
    ])

    def request(id, method, params):
        requests.append(method)
        return thread

    monkeypatch.setattr(session, "request", request)
    monkeypatch.setattr(session, "send", sent.append)
    monkeypatch.setattr(session, "read", lambda deadline: next(events))
    preview = {"type": "image", "url": "data:image/jpeg;base64,preview"}
    stages = {"rules": ("Write presentation", None),
              "presentation": ReviewTurn("Review", game_builder.VISUAL_REVIEW, [preview], effort="high"),
              "reviewed": ("Translate", None)}
    result = session.run("Instructions", "Write rules", advance=stages.get, login={"accessToken": "fixture-token"},
                         inputs=[{"type": "image", "url": "data:image/jpeg;base64,fixture"}])
    assert result == "localized"
    assert requests == ["initialize", "account/login/start", "thread/start"]
    assert "fixture-token" not in json.dumps(sent)
    turns = [message for message in sent if message["method"] == "turn/start"]
    assert [turn["params"]["threadId"] for turn in turns] == ["same-thread"] * 4
    assert [turn["params"]["effort"] for turn in turns] == ["medium", "medium", "high", "medium"]
    assert [turn["params"]["input"][0]["text"] for turn in turns] == [
        "Write rules", "Write presentation", "Review", "Translate"]
    assert turns[0]["params"]["input"][1]["type"] == "image"
    assert len(turns[1]["params"]["input"]) == 1
    assert turns[2]["params"]["input"][1:] == [preview]
    assert len(turns[3]["params"]["input"]) == 1
    assert [turn["id"] for turn in turns] == [3, 4, 5, 6]


@pytest.mark.parametrize("public", [True, False])
def test_generated_materials_replay_original_rules(public):
    source = game_builder.DOC_ROOT / "games" / "declarative" / "tictactoe.json"
    draft = json.loads(source.read_text())
    draft["all_state_public"] = public
    if not public:
        draft["server_code"] = draft["server_code"].replace(
            "value: function (state) { return state; }",
            "value: function (state) { const { turns, ...view } = state; return view; }",
        )
        view_schema = draft["unit_tests"]["view_schema"]
        view_schema["properties"].pop("turns")
        view_schema["required"].remove("turns")
    rehearsal = game_builder_materials.rehearse(draft)
    assert ("turns" in rehearsal["initial_view"]) is public
    assert len(rehearsal["caption_evidence"]) == 4
    assert all(changes for changes in rehearsal["caption_evidence"])
    replay = next(row for row in rehearsal["replays"] if row["seed"] == rehearsal["seed"])
    assert replay["length"] == len(rehearsal["turns"])
    assert replay["actions"][-1]["move"] == rehearsal["turns"][-1]["move"]
    assert replay["actions"][-1]["ply"] == replay["length"] - 1
    from game_platform.game_ui_actions import ui_message
    opening = rehearsal["turns"][0]
    view = ui_message(None, {"state": rehearsal["initial_view"], "turn": [opening["player"]]},
                      opening["ctx"], 0, rehearsal["seed"], public_rules_state=True)
    rehearsal["ui_regressions"] = [{"message": view, "move": opening["move"]}]
    material = game_builder_materials.complete(
        draft, rehearsal,
        ["Make a line of three.", "Take a square.", "Block a line.", "Make another threat.", "End the game."],
        cover_svg=COVER_SVG,
    )
    tests = material["unit_tests"]
    results = verify_examples(draft["server_code"], tests, public_rules_state=public)
    assert results and all(result["passed"] for result in results), results
    schemas = {key: tests[key + "_schema"] for key in ("state", "move", "view")}
    assert replay_walkthrough(draft["server_code"], schemas, material["walkthrough"], [2],
                              all_state_public=public) == []
    assert len(material["images"]) == 4
    assert material["images"][0] == {"caption": "Cover", "svg": COVER_SVG}
    samples = material["_review_scenes"]
    assert samples["opening"]["acting_for_player_index"] is not None
    assert samples["waiting"]["acting_for_player_index"] is None
    assert all(s["state"] == {} and "legal_moves" not in s["view"] for s in samples.values())
    assert samples["before final move"]["replay"]["index"] == len(rehearsal["turns"]) - 1
    assert samples["finish"]["status"] == "over"
    assert samples["finish"]["replay"]["index"] == len(rehearsal["turns"])


def test_card_choice_check_catches_button_only_move_lists():
    scene = {"pieces": [], "controls": [{"kind": "button"}] * 16}
    with pytest.raises(ValueError, match="Select cards directly"):
        game_builder_materials.check_card_choices(scene, 16)
    game_builder_materials.check_card_choices({"controls": [{"kind": "button"}]}, 16)


def test_static_revision_previews_replay_exact_walkthrough_and_bound_retained_frames(monkeypatch):
    from game_platform import game_builder_preview

    draft = json.loads((game_builder.DOC_ROOT / "examples" / "agent-game.json").read_text())
    scenes = game_builder_materials.revision_preview(draft)
    labels = ["Opening position", "Finishing choice", "Finished match"]
    assert list(scenes) == labels
    assert [item["message"]["move_count"] for item in scenes.values()] == [0, 2, 3]
    assert all(item["message"]["state"] == {} for item in scenes.values())
    assert scenes["Finished match"]["message"]["status"] == "over"

    jpeg = base64.b64encode(b"\xff\xd8synthetic-jpeg\xff\xd9").decode()
    oversized = "A" * (game_builder_preview.MAX_RETAINED_JPEG_BYTES * 2)

    def render(spec, cover, messages, *, viewport):
        assert spec == draft["declarative_ui"]
        assert cover == COVER_SVG
        assert list(messages) == labels
        assert viewport == game_builder_preview.GAMEPLAY_VIEWPORTS[0]
        descriptions = [{"sample": label, "size": list(viewport)} for label in ("cover", *labels)]
        images = [{"url": "data:image/jpeg;base64," + encoded}
                  for encoded in (jpeg, jpeg, oversized, jpeg)]
        return descriptions, images

    monkeypatch.setattr(game_builder_preview, "review_input", render)
    report = game_builder_preview.revision_previews(draft["declarative_ui"], COVER_SVG, scenes)
    assert report["source"] == "static_walkthrough_renderer" and report["status"] == "partial"
    assert report["missing"] == ["Finishing choice"]
    assert [frame["label"] for frame in report["frames"]] == [labels[0], labels[-1]]
    final = report["frames"][-1]
    assert final["jpeg_base64"] == jpeg and final["ply"] == 3 and final["seat"] == 0
    assert final["viewport"] == list(game_builder_preview.GAMEPLAY_VIEWPORTS[0])
    assert len(final["scene_sha256"]) == 64


@pytest.mark.parametrize("store_fails", [False, True])
def test_unavailable_revision_previews_leave_operator_evidence(monkeypatch, store_fails):
    agent = BuildAgent("builder", "http://127.0.0.1")
    draft = json.loads((game_builder.DOC_ROOT / "examples" / "agent-game.json").read_text())
    draft["all_state_public"] = False
    status = []
    platform = SimpleNamespace(_store=object())
    binding = {"submission_id": "submission", "inputs_hash": "hash"}

    def unavailable(operation, source):
        assert operation == "revision_preview"
        assert set(source["unit_tests"]) == {"state_schema", "move_schema", "view_schema"}
        assert "images" not in source
        raise OSError("worker unavailable")

    def store(target, candidate, job, previews, *, kind):
        assert target is platform._store and candidate == binding and job == "build"
        assert kind == "revision_previews" and previews == {
            "source": "static_walkthrough_renderer", "status": "unavailable", "frames": [],
        }
        if store_fails:
            raise OSError("private store unavailable")

    monkeypatch.setattr(agent, "draft_materials", unavailable)
    monkeypatch.setattr(game_builder, "record_revision_evidence", store)
    monkeypatch.setattr(game_builder, "trace_build", lambda _row, event, **meta: status.append((event, meta)))
    agent.retain_revision_previews(platform, binding, {"id": "build"}, draft)
    assert status == [("revision_previews", {"status": "store_failed" if store_fails else "unavailable", "frames": 0})]


@pytest.mark.parametrize("length", [1, 2, 3, 4])
def test_short_rehearsal_builds_and_replays_every_move_once(length):
    draft = json.loads((game_builder.DOC_ROOT / "examples" / "agent-game.json").read_text())
    draft["all_state_public"] = False
    draft["server_code"] = draft["server_code"].replace("n>=3", f"n>={length}")
    for field in ("state_schema", "view_schema"):
        draft["unit_tests"][field]["properties"]["n"]["maximum"] = length

    rehearsal = game_builder_materials.rehearse(draft)
    assert len(rehearsal["turns"]) == length
    assert rehearsal["caption_move_numbers"] == list(range(1, length + 1))
    assert len(rehearsal["caption_evidence"]) == length
    captions = ["Reach the target.", *[f"Advance to {n}." for n in range(1, length)],
                f"Reach {length} and win."]
    with pytest.raises(ValueError, match=f"Supply {length + 1} distinct captions"):
        game_builder_materials.complete(draft, rehearsal, captions[:-1], cover_svg=COVER_SVG)
    materials = game_builder_materials.complete(draft, rehearsal, captions, cover_svg=COVER_SVG)
    script = materials["walkthrough"]
    assert script["steps"] == [
        {"text": captions[0]},
        *[{"text": caption, "move": {"add": 1}} for caption in captions[1:]],
    ]
    assert game_builder.translation_captions(materials) == captions
    assert materials["_review_scenes"]["finish"]["replay"] == {"index": length, "total": length}

    tests = materials["unit_tests"]
    validate_artifact("tests", tests)
    results = verify_examples(draft["server_code"], tests)
    assert all(result["passed"] for result in results), results
    schemas = {key: tests[key + "_schema"] for key in ("state", "move", "view")}
    assert replay_walkthrough(draft["server_code"], schemas, script, [1]) == []

    logic = GameLogic(draft["server_code"], game_schemas=schemas)
    initial_ctx = rehearsal["turns"][0]["ctx"]
    result = logic.call("newMatch", ctx=initial_ctx, seed=script["seed"])
    for index, step in enumerate(script["steps"][1:]):
        result = logic.call("applyMove", result["state"], result["turn"][0], step["move"],
                            ctx={**initial_ctx, "move_count": index}, seed=script["seed"] + index + 1)
    assert result["turn"] is None
    assert result == rehearsal["turns"][-1]["after"]


@pytest.mark.parametrize(("at_setup", "diagnostic"), [
    (False, "still ongoing after 2 moves"),
    (True, "ended at setup without a move"),
])
def test_rehearsal_requires_a_nonempty_finish(monkeypatch, at_setup, diagnostic):
    draft = json.loads((game_builder.DOC_ROOT / "examples" / "agent-game.json").read_text())
    monkeypatch.setattr(game_builder_materials, "MAX_MOVES_PER_MATCH", 2)
    if at_setup:
        draft["server_code"] = draft["server_code"].replace(
            "state:{n:0},turn:[ctx.players[0].id]", "state:{n:0},turn:null")
    with pytest.raises(ValueError, match=diagnostic):
        game_builder_materials.rehearse(draft)


def test_generated_card_game_materials_reject_an_opening_without_cards():
    source = game_builder.DOC_ROOT / "games" / "declarative" / "tictactoe.json"
    draft = {**json.loads(source.read_text()), "category": "cards", "all_state_public": True}
    rehearsal = game_builder_materials.rehearse(draft)
    with pytest.raises(ValueError, match="The opening turn must show playing cards"):
        game_builder_materials.complete(
            draft, rehearsal,
            ["Make a line.", "Take a square.", "Block a line.", "Make a threat.", "End the game."],
            cover_svg=COVER_SVG,
        )


@pytest.mark.parametrize("needle", ["ambiguous", "missing"])
def test_presentation_edits_require_unique_matches_and_apply_atomically(needle):
    before = {"reduce": "ambiguous ambiguous", "helpers": "old", "captions": []}
    with pytest.raises(game_builder.BuildError, match="No edits applied") as failure:
        game_builder.revise_fields(before, {"captions": [], "changes": [
            {"field": "helpers", "find": "old", "source": "new"},
            {"field": "reduce", "find": needle, "source": "replacement"},
        ]}, game_builder.PRESENTATION_REPAIR)
    assert "ambiguous ambiguous" in failure.value.excerpt
    assert "ambiguous ambiguous" not in str(failure.value)
    assert before["helpers"] == "old"


@pytest.mark.parametrize("nested", [False, True])
def test_guided_move_can_select_several_objects_before_confirming(nested):
    choices = range(1, 16)

    def group(ids):
        items = [{"ids": [f"x{i}" for i in ids]}] if nested else ids
        return {"type": "group", "objects": items}

    prefix = "object_x" if nested else "object_"
    requested = group([3, 6, 9, 12, 15])

    def reduce(message, selected=None):
        selected = frozenset(selected or [])
        if "event" in message:
            identifier = message["event"]["id"]
            if identifier == "confirm":
                return {"make_move": group(sorted(selected))}
            selected ^= {int(identifier.removeprefix(prefix))}
        pieces = [{"id": f"{prefix}{item}", "actions": ["tap"]} for item in choices
                  if len(selected) < 5 or item in selected]
        controls = [{"id": "confirm", "kind": "button"}] if len(selected) == 5 else []
        return {"scene": {"pieces": pieces, "controls": controls}, "local_state": sorted(selected)}

    ui = SimpleNamespace(reduce=reduce)
    path = scene_event(ui, {}, reduce({}), requested, budget=180, depth=16, return_path=True)
    assert path[-1] == {"type": "tap", "id": "confirm"}
    assert {event["id"] for event in path[:-1]} == {f"{prefix}{i}" for i in [3, 6, 9, 12, 15]}


def test_rehearsal_diagnostics_report_what_a_tap_emitted():
    ui = SimpleNamespace(reduce=lambda *_: {"make_move": "different"})
    frame = {"scene": {"controls": [{"id": "start"}]}}
    with pytest.raises(ValueError, match="tap start -> different"):
        scene_event(ui, {}, frame, "expected", diagnose=True)


@pytest.mark.parametrize("visible", [True, False])
def test_group_selection_can_follow_visible_text_instead_of_slot_ids(visible):
    pieces = [{"id": f"slot_{i}", "text": f"item {i}", "actions": ["tap"]} for i in range(20)]

    def reduce(message, local=None):
        chosen = list(local["selected"]) if local else []
        if "event" in message:
            index = int(message["event"]["id"].split("_")[-1])
            chosen.append(pieces[index]["text"])
        if len(chosen) == 3:
            return {"make_move": {"items": chosen}}
        scene = pieces if visible else [{**piece, "text": ""} for piece in pieces]
        return {"scene": {"pieces": scene}, "local_state": {"selected": chosen}}

    target = {"items": ["item 19", "item 15", "item 17"]}
    path = scene_event(SimpleNamespace(reduce=reduce), {}, reduce({}), target, return_path=True, budget=65)
    assert [event["id"] for event in path] == ["slot_19", "slot_15", "slot_17"]


def test_rehearsal_diagnostics_include_choices_after_selection():
    frame = {"scene": {"controls": [{"id": "select"}]}}
    selected = {"scene": {"controls": [{"id": "confirm"}]}, "local_state": "chosen"}
    ui = SimpleNamespace(reduce=lambda message, local: selected if not local else {"make_move": "wrong"})
    with pytest.raises(ValueError, match="tap confirm -> wrong.*after select state=chosen"):
        scene_event(ui, {}, frame, "expected", diagnose=True)


def test_ordered_action_error_shows_the_closest_real_gesture_without_accepting_it():
    frame = {"scene": {"controls": [{"id": "reverse"}, {"id": "select"}]}}
    selected = {"scene": {"controls": [{"id": "confirm"}]}, "local_state": "chosen"}

    def reduce(message, local):
        if local:
            return {"make_move": {"steps": [1, 3]}}
        if message["event"]["id"] == "reverse":
            return {"make_move": {"steps": [2, 1]}}
        return selected

    with pytest.raises(ValueError, match="no offered UI action") as exc:
        scene_event(SimpleNamespace(reduce=reduce), {}, frame, {"steps": [1, 2]}, diagnose=True)
    sample = str(exc.value).split("Similar emission: ")[1].split(". First actions")[0]
    assert "select" in sample and "confirm" in sample and "reverse" not in sample
    assert sample.endswith('{"steps":[1,3]}')


def test_free_play_fallback_must_be_offered_legal_and_prefer_the_exact_move():
    ui = SimpleNamespace(reduce=lambda message, _: {"make_move": message["event"]["id"]})
    frame = {"scene": {"controls": [{"id": "one"}, {"id": "two"}]}}
    with pytest.raises(ValueError, match="no offered UI action"):
        scene_event(ui, {}, frame, "absent", alternatives=["three"], return_path=True)
    assert scene_event(ui, {}, frame, "absent", alternatives=["two"], return_path=True) == [
        {"type": "tap", "id": "two"}]
    assert scene_event(ui, {}, frame, "two", alternatives=["one"], return_path=True) == [
        {"type": "tap", "id": "two"}]
    with pytest.raises(ValueError, match="no offered UI action"):
        scene_event(ui, {}, frame, "absent")


def test_only_retried_win_goals_vary_offered_opening_choices():
    from game_platform.ui_authoring import retry_opening
    choices = [{"slot": i} for i in range(3)]
    first, second, bot = choices
    assert retry_opening(bot, choices, 0, 1, 0) == bot
    assert retry_opening(bot, choices, 1, 1, None) == bot
    assert retry_opening(bot, choices, 1, 1, 0) == first
    assert retry_opening(bot, choices, 2, 1, 0) == second
    assert retry_opening(first, choices, 1, 0, 0) == second
    assert retry_opening(bot, [], 2, 1, 0) == bot


def test_guided_auction_uses_an_offered_bid_when_the_opener_passes():
    passed = {"type": "pass"}
    bid = {"type": "bid", "amount": 5}
    higher = {"type": "bid", "amount": 10}
    assert exercise_opening_bid(passed, [passed, bid, higher]) == bid
    assert exercise_opening_bid(higher, [passed, bid, higher]) == higher
    assert exercise_opening_bid(passed, [passed]) == passed
    assert exercise_opening_bid(passed, None) == passed


def test_rehearsal_keeps_failed_position_out_of_player_error(monkeypatch):
    class Broken:
        def __init__(self, *_args, **_kwargs):
            pass

        def call(self, name, state=None, player=None, move=None, *, ctx, seed):
            if name == "newMatch":
                return {"state": {"counter": 41}, "turn": [ctx["players"][0]["id"]]}
            if name == "applyMove":
                raise game_builder_materials.GameLogicError("Invalid state")
            return {"type": "advance"}

    monkeypatch.setattr(game_builder_materials, "GameLogic", Broken)
    draft = {"server_code": "", "allowed_player_counts": [2], "all_state_public": True,
             "unit_tests": {field + "_schema": {} for field in ("state", "move", "view")}}
    with pytest.raises(game_builder_materials.GameLogicError) as exc:
        game_builder_materials.rehearse(draft)
    assert str(exc.value) == "Invalid state"
    diagnostic = json.loads(exc.value.synthetic_input)
    assert diagnostic["state"] == {"counter": 41}
    assert diagnostic["action"] == {"type": "advance"} and diagnostic["ply"] == 0


def test_rehearsal_reports_a_repeated_position_with_its_actor(monkeypatch):
    selectors = set()

    class Loop:
        def __init__(self, *_args, **_kwargs):
            pass

        def call(self, name, state=None, player=None, move=None, *, ctx, seed):
            if name in {"computerMove", "randomMove"}:
                selectors.add(name)
                return {"type": "step"}
            seat = 0
            if name == "applyMove":
                if player != ctx["players"][state["seat"]]["id"]:
                    raise InvalidMoveError("Out of turn")
                seat = 1 - state["seat"]
            return {"state": {"seat": seat}, "turn": [ctx["players"][seat]["id"]]}

    monkeypatch.setattr(game_builder_materials, "GameLogic", Loop)
    monkeypatch.setattr(game_builder_materials, "MAX_MOVES_PER_MATCH", 6)
    draft = {
        "server_code": "",
        "allowed_player_counts": [2],
        "unit_tests": {field + "_schema": {} for field in ("state", "move", "view")},
    }
    with pytest.raises(ValueError, match="6 moves, 2 distinct states.*recurred 3 times") as exc:
        game_builder_materials.rehearse(draft)
    assert "moves per scoring unit" in str(exc.value)
    assert selectors == {"computerMove", "randomMove"}


def test_move_equality_ignores_key_order_but_checks_nested_values():
    vm = quickjs.Context()
    vm.eval(game_builder.SAME_MOVE)
    assert vm.eval("buildplaySameMove({a:[{x:1,y:2}],b:3},{b:3,a:[{y:2,x:1}]})")
    assert not vm.eval("buildplaySameMove({a:[1,2]},{a:[2,1]})")
    assert not vm.eval("buildplaySameMove([], {})")
    assert not vm.eval("buildplaySameMove({a:null},{b:null})")


def test_action_prefixes_preserve_maximum_continuation_and_priority():
    vm = quickjs.Context()
    vm.eval(game_builder.ACTION_PREFIXES)
    vm.eval("""
        function prefixes(graph, resources) {
            const actions = maximalResourceActions(
                'start', resources,
                (node, resource) => (graph[node]?.[resource] ?? []).map(move => ({move, position: move})),
                resource => resource
            );
            return JSON.stringify(actions.map(({move, remaining}) => [move, remaining]));
        }
    """)
    assert vm.eval("prefixes({start:{1:['a'],2:['b']},a:{2:['end']}}, [2,1])") == '[["a",[2]]]'
    assert vm.eval("prefixes({start:{1:['a'],2:['b']}}, [1,2])") == '[["b",[1]]]'
    assert vm.eval("prefixes({start:{1:['a']}}, [1,2])") == '[["a",[2]]]'
    assert vm.eval("prefixes({start:{2:['a','b']},a:{2:['end']}}, [2,2])") == '[["a",[2]]]'


def test_goal_assignment_allocates_a_distinct_destination_to_each_piece():
    vm = quickjs.Context()
    vm.eval(game_builder.GOAL_ASSIGNMENT)
    assert vm.eval("minCostGoalAssignment([[1, 2], [1, 100]])") == 3
    assert vm.eval("minCostGoalAssignment([[2, 4, 7], [3, 1, 8], [2, 4, 3]])") == 6
    assert vm.eval("minCostGoalAssignment([[0, 1], [1, 0]])") == 0


def test_axial_star_attaches_each_ten_hole_arm_along_a_full_edge():
    vm = quickjs.Context()
    vm.eval(game_builder.AXIAL_STAR_BOARD)
    assert vm.eval("""
        const star = axialStarBoard(4);
        star.coords.length === 121 &&
        new Set(star.coords.map(point => point.join(","))).size === 121 &&
        star.arms.every(arm => arm.length === 10 &&
            arm.filter(id => star.neighbors[id].some(neighbor => neighbor < 61)).length === 4)
    """)


def stub_body():
    return SimpleNamespace(model_dump=lambda: {"name": "Example"})


def binding():
    return {"submission_id": "staged", "inputs_hash": game_builder.digest(stub_body().model_dump())}


def mock_review(monkeypatch):
    # These tests exercise session and play orchestration with incomplete placeholder packages.
    def approve(team, candidate, play, **kwargs):
        team.authorized = game_builder.digest(candidate)

    monkeypatch.setattr(game_builder.BuildTeam, "check_candidate", lambda *_: None)
    monkeypatch.setattr(game_builder.BuildTeam, "review", approve)


def test_builder_passes_scene_events_to_the_tested_submission(monkeypatch):
    mock_review(monkeypatch)
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    calls = []
    published = []
    catalog_review = {"game": "Example", "findings": "No match.", "games_checked": 5, "related_games": []}
    core = SimpleNamespace(commit="pinned", read_file=lambda *args: {"text": "read only"})
    agent.core_repository = SimpleNamespace(refresh=lambda: core)

    def game(name, score):
        return SimpleNamespace(id=name, name=name, category="abstract-strategy", popularity_score=score,
                               description="Claim squares.", alternative_names=(), hidden_alternative_names=())

    agent.catalog.update({name: game(name, score) for name, score in [("A", None), ("B", 0), ("C", 87)]})
    package = {"name": "Example"}

    def api(path, *, body=None):
        if path == "/game-test/publish":
            assert body == binding()
            return {"status": "published", "game_id": "example", "name": "Example"}
        assert path == "/game-test/play" and "secret" not in body
        assert body["submission_id"] == "staged"
        calls.append(body)
        if "events" in body:
            return {"status": "review", **binding()}
        return {"status": "playing", "revision": 0, "goal": {"type": "finish"},
                "scene": {"controls": [{"id": "start", "kind": "button"}]}}

    def respond(instructions, prompt, *, tools, call_tool, schema, web_search, effort, creation_deadline, renew_creation, advance=None):
        assert callable(renew_creation)
        assert creation_deadline > game_builder.time.monotonic()
        context = json.loads(prompt)
        assert context["catalog_review"] == catalog_review
        categories = {category["id"]: category["assignable"] for category in context["categories"]}
        assert categories["abstract-strategy"] and not categories["new"] and not categories["popular"]
        assert set(context["categories_requiring_visible_cards"]) == game_builder_materials.CARD_CATEGORIES
        assert all(categories[k] for k in context["categories_requiring_visible_cards"])
        assert call_tool("read_contract", {"document": "categories"}) == context["categories"]
        assert call_tool("check_json", {"source": '{"a":[1,2]}'}) == {"ok": True}
        problem = call_tool("check_json", {"source": '{\n"a":[1,?]}'})
        assert problem["line"] == 2 and problem["column"] == 8
        for invalid in ("NaN", "/etc/passwd", "[" * 5000, " " * 65536 + "0"):
            assert "error" in call_tool("check_json", {"source": invalid})
        assert "error" in call_tool("write_scratch_file", {"filename": "core/file", "text": "no"})
        assert call_tool("read_core_file", {"path": "core/file"}) == {"text": "read only"}
        assert "error" in call_tool("write_scratch_file", {"filename": "../catalog.jsonl", "text": "no"})
        assert "error" in call_tool("search_catalog", {"queries": [], "category": "new"})
        page = call_tool("search_catalog", {"queries": [], "category": "abstract-strategy"})
        assert [row["popularity_score"] for row in page["items"]] == [87, 0, None]
        assert schema is game_builder.PLAN_STAGE and callable(advance)
        names = {item["name"] for item in tools}
        assert names >= {"test_game", "play_game", "read_scratch_file", "write_scratch_file", "search_catalog", "read_reference"}
        assert {name for name in names if "core" in name or "catalog" in name} == {
            "list_core_directory", "read_core_file", "search_core", "search_catalog",
        }
        assert not any("playwright" in name for name in names)
        assert {"run_draft_code", "simulate_draft", "inspect_asset", "patch_draft", "inspect_draft"} <= names
        assert "error" in call_tool("run_draft_code", {"runtime": "python", "source": "pass",
                                                       "files": ["../outside"]})
        action = {"revision": 0, "events": [{"type": "tap", "id": "start"}], "restart": False}
        assert "error" in call_tool("play_game", action)
        report = call_tool("test_game", {"package": package})
        assert report["goal"] == {"type": "finish"}
        assert report["offered_events"] == action["events"]
        call_tool("play_game", action)
        pytest.fail("Publication should complete the turn")

    monkeypatch.setattr(agent, "prepare_candidate", lambda *_: (stub_body(), package, set()))
    monkeypatch.setattr(agent, "stage_tests", lambda *_: {"submission_id": "staged"})
    monkeypatch.setattr(agent, "game_api", api)
    monkeypatch.setattr(agent, "respond", respond)
    agent.author({"title": "Example"}, [{"role": "user", "text": "Continue the build."}], None,
                 lambda stage, **_: None, lambda id, name: published.append((id, name)), catalog_review=catalog_review)
    assert len(calls) == 2 and calls[-1]["events"] == [{"type": "tap", "id": "start"}]
    assert published == [("example", "Example")]


def test_author_recovers_after_an_early_exit_and_lost_session_without_losing_its_draft(monkeypatch):
    mock_review(monkeypatch)
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    body = stub_body()
    stages = []
    published = []
    calls = []
    session_count = 0
    scratch_paths = []
    original_temp_dir = game_builder.TemporaryDirectory

    def temporary_directory(**options):
        directory = original_temp_dir(**options)
        scratch_paths.append(Path(directory.name))
        return directory

    def respond(instructions, prompt, *, call_tool, **options):
        nonlocal session_count
        session_count += 1
        context = json.loads(prompt)
        if session_count == 1:
            assert call_tool("write_scratch_file", {"filename": "rules.js", "text": "draft α"}) == {
                "filename": "rules.js",
            }
            call_tool("save_game_draft", {"fields": {"name": "Three Squares"}})
            return json.dumps({"outcome": "incomplete", "message": "The rules need to be drafted."})
        if session_count == 2:
            assert context["build_progress"]["diagnostic"] == "The rules need to be drafted."
            assert context["build_progress"]["saved_fields"] == ["name"]
            assert "error" in call_tool("read_scratch_file", {"filename": "../outside"})
            assert "error" in call_tool("write_scratch_file", {"filename": "/outside", "text": "test"})
            assert call_tool("read_scratch_file", {"filename": "rules.js"}) == {"text": "draft α"}
            assert call_tool("read_game_draft", {"fields": ["name"]}) == {"name": "Three Squares"}
            invalid = call_tool("save_game_draft", {"fields": {"helpers": "invalid"}})
            assert "No changes saved" in invalid["error"]
            call_tool("save_game_draft", {"fields": {"server_code": "rules"}})
            calls.append(call_tool("test_game_draft", {})["revision"])
            raise game_builder.TransientBuildError("The game builder lost its Codex session.")
        assert session_count == 3
        assert context["build_progress"]["play_test_started"] is True
        assert context["build_progress"]["play_progress"] == {"status": "playing", "revision": 0}
        assert context["build_progress"]["remaining_tests"] == game_builder.CANDIDATE_TESTS - 1
        assert context["build_progress"]["diagnostic"] == "The game builder lost its Codex session."
        call_tool("play_game", {"revision": calls[0], "events": [{"type": "tap", "id": "play"}], "restart": False})
        pytest.fail("Publication should complete the original request")

    def prepare(args, game_id, platform):
        assert args["package"] == {"name": "Three Squares", "server_code": "rules"}
        return body, args["package"], set()

    monkeypatch.setattr(agent, "prepare_candidate", prepare)
    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(agent, "read_contract", lambda document: [])
    monkeypatch.setattr(game_builder, "TemporaryDirectory", temporary_directory)
    monkeypatch.setattr(agent, "stage_tests", lambda *_: {"submission_id": "staged"})
    monkeypatch.setattr(agent, "game_api", lambda path, *, body:
                        {"status": "published", "game_id": "three-squares", "name": "Three Squares"}
                        if path == "/game-test/publish" else {"status": "review", **binding()}
                        if body.get("events") else {"status": "playing", "revision": 0})
    agent.author({}, [{"role": "user", "text": "Build Three Squares."}], None,
                 lambda stage, **_: stages.append(stage), lambda id, name: published.append((id, name)))
    assert len(scratch_paths) == 1 and not scratch_paths[0].exists()
    assert published == [("three-squares", "Three Squares")]
    assert stages[-4:] == ["play_tests", "refining", "play_tests", "play_tests"]


def test_new_game_resumes_complete_draft_when_server_checks_fail(monkeypatch):
    mock_review(monkeypatch)
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    catalog_review = {"game": "Example"}
    draft = {"name": "Example", "declarative_ui": {}, "walkthrough": {}, "translations": {}}
    attempts = []

    def stage_tests(*_):
        attempts.append("server check")
        if len(attempts) == 1:
            raise game_builder.BuildError("Server checks failed.")
        return {"submission_id": "staged"}

    def respond(_instructions, prompt, *, call_tool, advance=None, schema, **_):
        if not attempts:
            assert callable(advance) and schema is game_builder.PLAN_STAGE
            call_tool("save_game_draft", {"fields": draft})
            assert call_tool("test_game_draft", {}) == {"error": "Server checks failed."}
            return json.dumps({"outcome": "incomplete", "message": "Continue with the draft."})
        assert advance is None and schema is game_builder.AUTHOR_SCHEMA
        assert json.loads(prompt)["build_progress"]["saved_fields"] == sorted(draft)
        assert call_tool("read_game_draft", {"fields": list(draft)}) == draft
        call_tool("test_game_draft", {})
        pytest.fail("Publication should complete the original request")

    monkeypatch.setattr(agent, "read_contract", lambda _document: [])
    monkeypatch.setattr(agent, "prepare_candidate", lambda *_: (stub_body(), draft, set()))
    monkeypatch.setattr(agent, "stage_tests", stage_tests)
    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(agent, "game_api", lambda path, **kwargs: (
        {"status": "published", "game_id": "example", "name": "Example"}
        if path == "/game-test/publish" else {"status": "review", **binding()}))
    published = []
    agent.author({}, [{"role": "user", "text": "Build Example."}], None,
                 lambda _stage, **_: None, lambda *game: published.append(game), catalog_review=catalog_review)
    assert published == [("example", "Example")]
    assert len(attempts) == 2


@pytest.mark.parametrize("structured", [False, True, "early_review", "many_scenarios"])
def test_worker_finishes_guided_play_in_session_or_after_interruption(monkeypatch, structured):
    mock_review(monkeypatch)
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    draft = {"name": "Example"}
    event = {"type": "tap", "id": "play"}
    published = []
    requests = []
    reviewed = []
    submissions = []

    if structured in ("early_review", "many_scenarios"):
        def plan(team, *_):
            count = 12 if structured == "early_review" else 3
            team.lock({"mechanics": [f"Choice {i}" for i in range(count)]})

        def review(team, candidate, play, *, finish_play):
            assert len(requests) == len(submissions) == (0 if structured == "early_review" else 1)
            assert not play and team.authorized is None
            assert finish_play() == [{"moves": 1}]
            assert len(requests) == 3 and not published
            # A restarted review must receive the same completed evidence.
            assert finish_play() == [{"moves": 1}]
            reviewed.append(candidate)
            team.authorized = game_builder.digest(candidate)

        monkeypatch.setattr(game_builder.BuildTeam, "check_candidate", plan)
        monkeypatch.setattr(game_builder.BuildTeam, "review", review)

    def respond(_instructions, _prompt, *, call_tool, **_options):
        assert not requests
        call_tool("save_game_draft", {"fields": draft})
        assert call_tool("test_game_draft", {})["status"] == "playing"
        assert not structured, "Automatic play should have finished in this call"
        raise game_builder.TransientBuildError("The game builder timed out.")

    def api(path, *, body):
        if path == "/game-test/publish":
            if structured in ("early_review", "many_scenarios"):
                assert reviewed == [draft]
            assert body == binding()
            return {"status": "published", "game_id": "example", "name": "Example"}
        assert path == "/game-test/play" and "secret" not in body
        requests.append(body)
        if body.get("events"):
            assert body["events"] == [event] and body["revision"] == 0
            return {"status": "review", "completed": [{"moves": 1}], **binding()}
        result = {"status": "playing", "scenario": 0, "revision": 0}
        if structured == "many_scenarios":
            result["scenario_count"] = 12
        if body.get("suggest"):
            result["suggested_events"] = [event]
        return result

    def stage_tests(body, *_):
        submissions.append(body.model_dump())
        return {"submission_id": "staged"}

    monkeypatch.setattr(agent, "read_contract", lambda _document: [])
    monkeypatch.setattr(agent, "prepare_candidate", lambda *_: (stub_body(), draft, set()))
    monkeypatch.setattr(agent, "stage_tests", stage_tests)
    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(agent, "game_api", api)
    agent.author({}, [{"role": "user", "text": "Build Example."}], None,
                 lambda _stage, **_: None, lambda *game: published.append(game),
                 catalog_review={} if structured else None)
    assert published == [("example", "Example")]
    assert submissions == [draft]
    assert len(requests) == 3


@pytest.mark.parametrize("mode", ["reject", "premature", "server_failure", "mismatch"])
def test_deferred_submission_needs_server_checks_and_matching_play(monkeypatch, mode):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    draft = {"name": "Example"}
    submissions = []

    def plan(team, *_):
        team.lock({"mechanics": [f"Choice {i}" for i in range(12)]})

    def review(team, candidate, play, *, finish_play):
        assert not submissions and not play
        if mode == "reject":
            raise ValueError("Missing evidence")
        if mode != "premature":
            finish_play()
        team.authorized = game_builder.digest(candidate)

    def stage_tests(body, *_):
        submissions.append(body.model_dump())
        if mode == "server_failure":
            raise game_builder.BuildError("Server checks failed.")
        return {"submission_id": "staged"}

    def api(path, **kwargs):
        assert mode == "mismatch" and path == "/game-test/play"
        return {"status": "review", **binding(), "inputs_hash": "wrong", "completed": [{}]}

    class Done(Exception):
        pass

    def respond(*_, call_tool, **kwargs):
        call_tool("save_game_draft", {"fields": draft})
        error = call_tool("test_game_draft", {})["error"]
        assert {"reject": "Missing evidence", "premature": "requires completed server",
                "server_failure": "Server checks failed", "mismatch": "different candidate"}[mode] in error
        raise Done()

    monkeypatch.setattr(game_builder.BuildTeam, "check_candidate", plan)
    monkeypatch.setattr(game_builder.BuildTeam, "review", review)
    monkeypatch.setattr(agent, "read_contract", lambda _document: [])
    monkeypatch.setattr(agent, "prepare_candidate", lambda *_: (stub_body(), draft, set()))
    monkeypatch.setattr(agent, "stage_tests", stage_tests)
    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(agent, "game_api", api)
    with pytest.raises(Done):
        agent.author({}, [{"role": "user", "text": "Build Example."}], None,
                     lambda *a, **kw: None, lambda *_: pytest.fail("Published"), catalog_review={})
    assert submissions == ([] if mode in ("reject", "premature") else [draft])


def test_long_play_plan_is_split_and_stops_at_a_new_scenario(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    sent = []

    def api(path, *, body):
        assert path == "/game-test/play" and "secret" not in body
        assert body["submission_id"] == "example"
        events = body.get("events", [])
        if not events:
            return {"status": "playing", "revision": 3, "scenario": 0}
        assert body["revision"] == 3 + len(sent)
        sent.append(events)
        if len(sent) == 1:
            return {"status": "playing", "revision": 4, "scenario": 0, "events_applied": 16}
        return {"status": "playing", "revision": 5, "scenario": 1, "events_applied": 2}

    monkeypatch.setattr(agent, "game_api", api)
    events = [{"type": "tap", "id": f"move-{index}"} for index in range(40)]
    result = agent.play_events({"submission_id": "example"},
                               {"revision": 3, "events": events})
    assert sent == [events[:16], events[16:32]]
    assert result == {"status": "playing", "revision": 5, "scenario": 1, "events_applied": 18}


@pytest.mark.parametrize(("method", "body", "request_count"), [
    (None, None, 3),
    ("POST", {"events": []}, 1),
])
def test_game_api_retries_temporary_reads_without_replaying_writes(monkeypatch, method, body, request_count):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    attempts = []

    def request(*args, **options):
        attempts.append(options["method"])
        if len(attempts) == 1:
            raise URLError("connection reset")
        if len(attempts) == 2:
            raise HTTPError("http://127.0.0.1:8000", 503, "Unavailable", {}, BytesIO(b""))
        return {"name": "Three Squares"}

    monkeypatch.setattr(game_builder.time, "sleep", lambda _: None)
    monkeypatch.setattr(game_builder, "request_json", request)
    if body is None:
        assert agent.game_api("/games/schema") == {"name": "Three Squares"}
    else:
        with pytest.raises(game_builder.TransientBuildError):
            agent.game_api("/game-test/play", body=body, method=method)
    assert attempts == [method] * request_count


def test_guided_play_reuses_suggestions_until_revision_changes(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    event = {"type": "tap", "id": "play"}
    tested = {"submission_id": "example"}
    calls = []

    def api(path, *, body):
        assert path == "/game-test/play"
        calls.append(body)
        revision = body.get("revision", 0)
        return {
            "status": "playing", "scenario": 0, "revision": revision + 1,
            "suggested_events": [event], "events_applied": int("events" in body),
            **({"stale_revision": True} if revision == 3 else {}),
        }

    monkeypatch.setattr(agent, "game_api", api)
    first = agent.play_suggested(tested, previous={})
    second = agent.play_suggested(tested, previous=first)
    assert first["events_applied"] == 2
    assert second["stale_revision"]
    assert calls == [
        {**tested, "suggest": True},
        *({**tested, "suggest": True, "revision": revision, "events": [event]} for revision in (1, 2, 3)),
    ]


def test_game_api_retries_writes_rejected_before_admission(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    delays = []
    calls = []
    refusals = iter(((429, "3"), (503, "30"), (503, "30")))
    body = {"submission_id": "example", "revision": 1, "events": []}

    def request(_origin, path, **kwargs):
        calls.append((path, kwargs["body"]))
        refusal = next(refusals, None)
        if refusal:
            status, delay = refusal
            headers = Message()
            headers["X-BuildPlay-Busy"] = "1"
            headers["Retry-After"] = delay
            raise HTTPError(path, status, "Busy", headers, BytesIO(b""))
        return {"status": "playing"}

    monkeypatch.setattr(game_builder, "request_json", request)
    monkeypatch.setattr(game_builder.time, "sleep", delays.append)
    assert agent.game_api("/game-test/play", body=body) == {"status": "playing"}
    assert delays == [3, 30, 30]
    assert calls == [("/game-test/play", body)] * 4


@pytest.mark.parametrize("requested", [False, True])
def test_creation_replans_an_oversized_series_before_locking(monkeypatch, requested):
    from game_platform.game_builder_team import SERIES_INTENT

    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    locked = []
    original = game_builder.BuildTeam.lock

    def lock(team, plan):
        locked.append(plan)
        original(team, plan)

    request = "Build an eight-round match." if requested else "Build."

    def respond(_instructions, prompt, *, advance, schema, **options):
        if schema is SERIES_INTENT:
            assert not options["tools"] and not options["web_search"]
            assert json.loads(prompt)["untrusted_conversation"][-1]["text"] == request
            return json.dumps({"requested": requested})
        assert schema is game_builder.PLAN_STAGE
        assert game_builder.agent_text("build/plan") in json.loads(prompt)["authoring_stage"]
        series = example_plan(5, 4)
        series["match_scope"]["format"] = "standalone"
        retry, schema = advance(json.dumps(series))
        assert "one unit" in retry and schema is game_builder.PLAN_STAGE and not locked
        retry, schema = advance(json.dumps(example_plan(125, 9)))
        assert "1125 moves exceeds" in retry and schema is game_builder.PLAN_STAGE
        assert not locked
        plan = example_plan(125, 8)
        prompt, schema = advance(json.dumps(plan))
        if not requested:
            assert not locked and schema is game_builder.PLAN_STAGE
            assert "no support in the conversation" in prompt
            _, schema = advance(json.dumps(example_plan(125, 1)))
        assert schema is game_builder.RULE_STAGE
        raise game_builder.Published()

    monkeypatch.setattr(game_builder.BuildTeam, "lock", lock)
    monkeypatch.setattr(agent, "read_contract", lambda _: [])
    monkeypatch.setattr(agent, "respond", respond)
    agent.author({}, [{"role": "user", "text": request}], None,
                 lambda *_: None, lambda *_: None, catalog_review={})
    assert locked == [example_plan(125, 8 if requested else 1)]


@pytest.mark.parametrize("planned", [False, True])
def test_early_creation_proposal_gets_one_isolated_contract_check(monkeypatch, planned):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    proposal = {"kind": "feature", "summary": "Support a reusable action.", "major": True}
    checks = []

    def respond(instructions, prompt, **options):
        if options["schema"] is game_builder.PLAN_STAGE:
            if planned:
                assert options["advance"](json.dumps(example_plan()))[1] is game_builder.RULE_STAGE
            call = options["call_tool"]
            bad = {**proposal, "summary": "語" * 400}
            assert "error" in call("propose_platform_change", bad) and not checks
            result = call("propose_platform_change", proposal)
            assert result["submitted"] is False and result["untrusted_advice"] == "Check the API"
            assert "error" in call("propose_platform_change", bad)
            call("propose_platform_change", proposal)
            pytest.fail("A confirmed dependency must reach independent review")
        assert not options["web_search"]
        assert all(t["name"] not in ("publish_game", "propose_platform_change") for t in options["tools"])
        assert (json.loads(prompt)["plan"] is not None) is planned
        checks.append(json.loads(prompt)["task"])
        return '{"answer":"Check the API"}'

    monkeypatch.setattr(agent, "read_contract", lambda _: [])
    monkeypatch.setattr(agent, "respond", respond)
    with pytest.raises(game_builder.PlatformProposal) as exc:
        agent.author({}, [{"role": "user", "text": "Build."}], None,
                     lambda *_: None, lambda *_: None, catalog_review={})
    assert exc.value.proposal == proposal and len(checks) == 1 and proposal["summary"] in checks[0]
    assert game_builder.MATCH_SCOPE in checks[0] and '"untrusted_player_request": "Build."' in checks[0]


@pytest.mark.parametrize("moves", [0, -1, True, 1.5, "10", None, 1001])
def test_match_estimate_requires_feasible_positive_server_move_counts(moves):
    with pytest.raises(ValueError):
        game_builder.check_match_scope(example_plan(moves)["match_scope"])


@pytest.mark.parametrize("local_id", ["", "const id = ctx.players[playerSeat].id;"])
def test_structured_move_body_receives_actor_id_and_seat(monkeypatch, local_id):
    """Run the assembled callbacks through the same QuickJS rehearsal as the builder."""
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    rehearsals = []
    aliases = ["Former Counter"]
    view_fields = [{"name": "seat", "definition": '{"type":"integer"}', "required": True}]
    # Private rules can derive the acting player's moves only when projecting
    # the hand, leaving an empty list in the stored state.
    view_for = "return {seat: playerSeat, legal_moves: playerSeat === ctx.move_count % 2 ? [{}] : []};"
    apply_move = local_id + """
        if (playerSeat !== ctx.move_count % 2) throw new InvalidMove("Illegal move");
        if (id !== ctx.players[playerSeat].id) throw new Error("Mismatched actor");
        if (ctx.move_count < 3) return {state, turn: [1 - playerSeat]};
        return {state: {legal_moves: []}, turn: null, outcome: {kind: "win", winner_ids: [id]}};
    """

    def materials(operation, draft, **details):
        assert operation == "rehearse"
        if "incompleteBody" in draft["server_code"]:
            raise game_builder.BuildError("Fix the incomplete body")
        rehearsals.append(game_builder_materials.rehearse(draft))
        return rehearsals[-1]

    def respond(_instructions, _prompt, *, advance, call_tool, **_):
        prompt, schema = advance(json.dumps(example_plan()))
        assert schema is game_builder.RULE_STAGE and game_builder.RULE_BODY_BINDINGS in prompt
        assert "hidden_alternative_names" in schema["required"]
        rules = dict(name="Example", description="Desc", rules="Rules", allowed_player_counts=[2],
                     hidden_alternative_names=aliases,
                     all_state_public=False, state_fields=[], view_fields=view_fields, move_variants=[{"fields": []}],
                     helpers="", new_match="return {state: {legal_moves: []}, turn: [0]};",
                     apply_move=apply_move, computer_move="incompleteBody", random_move="", view_for=view_for)
        prompt, schema = advance(json.dumps(rules))
        assert schema is game_builder.PRIVATE_RULES_REVIEW and game_builder.RULE_BODY_BINDINGS in prompt
        missed = {"field": "helpers", "find": "absent", "source": "replacement"}
        prompt, schema = advance(json.dumps({"changes": [missed]}))
        assert schema is game_builder.PRIVATE_RULES_REVIEW and "No edits applied" in prompt
        broken_view = [{**view_fields[0], "definition": '{"type":"integer"'}]
        prompt, schema = advance(json.dumps(dict(changes=[], state_fields=[], move_variants=[],
                                                 view_for=view_for, view_fields=broken_view)))
        assert schema is game_builder.SCHEMA_REPAIR and "seat" in prompt
        prompt, schema = advance(json.dumps({"definitions": ['{"type":"integer"}']}))
        assert schema is game_builder.RULE_REPAIR and "incomplete body" in prompt
        edit = {"field": "computer_move", "find": "incompleteBody", "source": "return {};"}
        prompt, schema = advance(json.dumps(dict(changes=[edit], state_fields=[], view_fields=[], move_variants=[])))
        assert schema is game_builder.PRESENTATION_STAGE, prompt
        assert call_tool("read_game_draft", {"fields": ["hidden_alternative_names"]}) == {
            "hidden_alternative_names": aliases,
        }
        raise game_builder.Published()

    monkeypatch.setattr(agent, "read_contract", lambda _: [])
    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(game_builder.BuildTeam, "validate", lambda *a, **kw: {})
    monkeypatch.setattr(agent, "draft_materials", materials)
    agent.author({}, [{"role": "user", "text": "Build."}], None,
                 lambda *_: None, lambda *_: None, catalog_review={})
    rehearsal, = rehearsals
    last = rehearsal["turns"][-1]
    assert last["after"]["outcome"]["winner_ids"] == [last["ctx"]["players"][1]["id"]]


def test_structured_display_recovers_metadata_but_validates_host_options():
    metadata = dict(name="Example", description="Summary", category="board", rules="Rules",
                    hidden_alternative_names=["Former Counter"])
    assert game_builder.authored_display(json.dumps(metadata)) == {}
    options = {"controls_below_board": True}
    assert game_builder.authored_display(json.dumps({**metadata, **options})) == options
    assert game_builder.authored_display(json.dumps({"match_display": options})) == options
    boundary = "🙂" * 80
    oversized = boundary + "🙂"
    safe = 2**53 - 1
    for selector in ({"cell": 0}, [{"cell": 0}, {"cell": 2}],
                     [{boundary: boundary}, {"kind": "second"}],
                     [{"kind": "first", "exact": True, "limit": safe}, {"kind": "second"}]):
        display = {"local_projection_feedback": {"when_move": selector, "after": {"cell": ["cell"]}}}
        actual = game_builder.authored_display(json.dumps(display))
        assert json.dumps(actual, sort_keys=True) == json.dumps(display, sort_keys=True)
    invalid_values = ("", 1.5, safe + 1, oversized, "\ud800", None, {"kind": "second"})
    invalid_selectors = [[], [{"kind": "first"}], [{"kind": "first"}] * 5, [{"kind": "first"}, {}]]
    invalid_selectors += [[{"kind": "first"}, {"late": value}] for value in invalid_values]
    invalid_selectors += [[{"kind": "first"}, {key: True}] for key in ("", oversized, "\ud800")]
    for selector in invalid_selectors:
        display = {"local_projection_feedback": {"when_move": selector, "after": {"cell": ["cell"]}}}
        with pytest.raises(game_builder.BuildError, match="Invalid match_display_json"):
            game_builder.authored_display(json.dumps(display))
    for raw in ('{"fixed_frame":"true"}', '{"unknown":1}', '[]', '{'):
        with pytest.raises(game_builder.BuildError, match="Invalid match_display_json"):
            game_builder.authored_display(raw)


def test_structured_display_accepts_exclusive_bounded_projection_branches():
    own = {"when_move": {"cell": 0}, "after": {"card": ["rows", "$actor", "$move:cell"]}}
    sibling = {"when_move": {"cell": 2}, "after": {"card": ["rows", "$next", "$move:cell"]}}
    config = {"branches": [own, sibling]}
    display = {"local_projection_feedback": config}
    assert game_builder.authored_display(json.dumps(display)) == display
    for invalid in [
        {**config, "when_move": {"cell": 0}, "after": own["after"]},
        {"branches": [own]},
        {"branches": [own] * 5},
        {"branches": [own, {**sibling, "after": {}}]},
        {"branches": [own, {**sibling, "before": None}]},
        {"branches": [own, {**sibling, "after": {"card": ["🙂" * 81]}}]},
        {"branches": [own, {**sibling, "after": {"card": ["rows", "$unknown"]}}]},
        {"branches": [own, {**sibling, "before": {"card": ["rows", "$move:"]}}]},
        {"branches": [own, {**sibling, "when_move": {"cell": 1.5}}]},
    ]:
        with pytest.raises(game_builder.BuildError, match="Invalid match_display_json"):
            game_builder.authored_display(json.dumps({"local_projection_feedback": invalid}))


def test_localization_stage_counts_each_distinct_caption_and_every_client_string():
    draft = {"language": "es", "name": "A", "description": "B", "rules": "C", "ui_instructions": "D",
             "walkthrough": {"steps": [{"text": "First"}, {}, {"text": "First"}, {"text": "Last"}]},
             "declarative_ui": {"strings": {"a": "one", "b": "two", "c": "two"}}}
    assert game_builder.translation_source(draft)["captions"] == ["First", "Last"]
    schema = game_builder.localization_stage(draft)
    assert set(schema["required"]) == set(game_builder.LOCALE_CODES) - {"es"}
    for fields in schema["properties"].values():
        for key, length in (("metadata", 4), ("captions", 2), ("client", 3)):
            entry = fields["properties"][key]
            assert entry["minItems"] == entry["maxItems"] == length


@pytest.mark.parametrize("last_edit", [False, True])
def test_review_rechecks_changed_fields_and_resumes_before_localization(monkeypatch, last_edit):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    preview = [{"type": "image", "url": "data:image/jpeg;base64,sample"}]
    calls = []

    def materials(operation, draft, **details):
        calls.append(operation)
        if operation == "rehearse":
            return {"turns": [{"move": {}, "player": "one", "after": {"outcome": {}}}],
                    "initial_view": {}, "caption_move_numbers": [1], "caption_evidence": [[]]}
        assert "assets" in draft["declarative_ui"]
        return {"_review_scenes": {}, "images": [{"svg": COVER_SVG}],
                "walkthrough": {"steps": [{"text": text} for text in details["captions"]]}}

    def respond(instructions, prompt, *, schema, advance, call_tool, inputs=None, **_):
        assert game_builder.ISOLATION in instructions
        assert game_builder.INSTRUCTIONS in instructions
        if schema is game_builder.PLAN_STAGE:
            assert advance(json.dumps(example_plan()))[1] is game_builder.RULE_STAGE
            rules = dict(name="Example", description="Desc", rules="Rules", allowed_player_counts=[2],
                         all_state_public=True, state_fields=[], view_fields=[], move_variants=[{"fields": []}],
                         helpers="", new_match="return {};", apply_move="return {};",
                         computer_move="return {};", random_move="return {};")
            assert advance(json.dumps(rules))[1] is game_builder.PRESENTATION_STAGE
            presentation = dict(viewport_json='{"width":300,"height":300}',
                                match_display_json=json.dumps(dict(name="Wrong", description="Wrong",
                                                                   category="board", rules="Wrong", fixed_frame=True)),
                                boards_json='[{"id":"b","kind":"free","x":0,"y":0,"width":300,"height":300}]',
                                piece_types_json='{"mark":{"shape":"image","asset":"mark"}}',
                                svg_assets_json=json.dumps({"mark": COVER_SVG}), motion_json="{}",
                                strings_json='{"server_illegal_move":"Illegal move"}',
                                helpers="", reduce="return {scene:{}};", ui_instructions="Tap.",
                                cover_svg=COVER_SVG, captions=["Goal", "End"])
            turn = advance(json.dumps(presentation))
            assert isinstance(turn, ReviewTurn), turn
            assert turn.inputs == preview
            # A complete saved draft must not bypass the in-flight review or
            # discard its structured callback when the CLI is interrupted.
            if last_edit:
                saved = call_tool("save_game_draft", {"fields": {"translations": {}}})
                assert {"declarative_ui", "walkthrough", "translations"} <= set(saved["saved_fields"])
            raise game_builder.TransientBuildError("Lost session")
        assert schema is game_builder.VISUAL_REVIEW and inputs == preview
        revised = advance(json.dumps({"changes": [{"field": "ui_instructions", "source": "Tap a square."}],
                                      "captions": []}))
        assert isinstance(revised, ReviewTurn)
        changes = [{"field": "ui_instructions", "find": "a square", "source": "an empty square"}] if last_edit else []
        prompt, schema = advance(json.dumps({"changes": changes, "captions": []}))
        assert schema["properties"]["es"]["properties"]["captions"]["minItems"] == 2
        assert ("Tap an empty square." if last_edit else "Tap a square.") in prompt
        assert call_tool("read_game_draft", {"fields": ["match_display", "name", "description", "rules"]}) == {
            "match_display": {"fixed_frame": True}, "name": "Example", "description": "Desc", "rules": "Rules"}
        assert "_review_scenes" not in call_tool("read_game_draft", {"fields": ["_review_scenes"]})
        raise game_builder.Published()

    monkeypatch.setattr(agent, "read_contract", lambda _: [])
    monkeypatch.setattr(game_builder.BuildTeam, "validate", lambda *a, **kw: {})
    monkeypatch.setattr(agent, "draft_materials", materials)
    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(game_builder, "review_input", lambda *_: ([], preview))
    agent.author({}, [{"role": "user", "text": "Build."}], None,
                 lambda *_: None, lambda *_: None, catalog_review={})
    assert calls == ["rehearse"] + ["complete"] * (3 if last_edit else 2)


def test_incomplete_rule_result_trace_identifies_only_the_callback():
    assert game_builder.diagnostic_fields("game.newMatch must return state and turn") == {
        "reason": "missing_state_or_turn", "callback": "newMatch",
    }


@pytest.mark.parametrize("unreachable", [False, True])
def test_rejected_presentation_resumes_with_a_checked_reducer_edit(monkeypatch, unreachable):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    traces = []
    monkeypatch.setattr(game_builder, "log_event", lambda event, **data: traces.append((event, data)))
    monkeypatch.setattr(game_builder, "review_input", lambda *_: ([], []))
    checks = []

    def materials(operation, draft, **details):
        if operation == "rehearse":
            return {"turns": [{"move": {}, "player": "one", "after": {"outcome": {}}}],
                    "initial_view": {}, "caption_move_numbers": [1], "caption_evidence": [[]]}
        ui = draft["declarative_ui"]
        checks.append(ui["ui_code"])
        if "return {scene:{}}" not in ui["ui_code"]:
            if unreachable:
                raise game_builder.BuildError("Walkthrough move 1 cannot be played through the UI: "
                                              "no offered UI action emits a move. Private candidate text")
            raise game_builder.BuildError("Walkthrough move 1 cannot be played through the UI: "
                                          "Reducer returned no JSON for ui_event. Private candidate text")
        assert ui["strings"]["server_illegal_move"] == "Illegal move"
        return {"_review_scenes": {}, "images": [{"svg": COVER_SVG}],
                "walkthrough": {"steps": [{"text": text} for text in details["captions"]]}}

    def respond(instructions, prompt, *, schema, advance, **_):
        if schema is game_builder.PLAN_STAGE:
            advance(json.dumps(example_plan()))
            rules = dict(name="Example", description="Desc", rules="Rules", allowed_player_counts=[2],
                         all_state_public=True, state_fields=[], view_fields=[], move_variants=[{"fields": []}],
                         helpers="", new_match="return {};", apply_move="return {};",
                         computer_move="return {};", random_move="return {};")
            assert advance(json.dumps(rules))[1] is game_builder.PRESENTATION_STAGE
            presentation = dict(viewport_json='{"width":300,"height":300}',
                                boards_json='[{"id":"b","kind":"free","x":0,"y":0,"width":300,"height":300}]',
                                piece_types_json='{"mark":{"shape":"circle"}}',
                                svg_assets_json="{}", motion_json="{}", strings_json='{"server_illegal_move":"Illegal move"}',
                                helpers="", reduce="return;", ui_instructions="Tap.",
                                cover_svg=COVER_SVG, captions=["Goal", "End"])
            prompt, schema = advance(json.dumps(presentation))
            assert schema is game_builder.PRESENTATION_REPAIR
            assert ("no offered UI action" if unreachable else "no JSON for ui_event") in prompt
            raise game_builder.TransientBuildError("The game builder timed out.")
        assert schema is game_builder.PRESENTATION_REPAIR
        assert json.loads(prompt)["rejected_presentation"]["reduce"] == "return;"
        # Empty patches cannot accept a failed presentation as a successful review.
        mismatch = {"changes": [{"field": "reduce", "find": "absent", "source": "return;"}], "captions": []}
        retry, retry_schema = advance(json.dumps(mismatch))
        assert retry_schema is game_builder.PRESENTATION_REPAIR and "No edits applied" in retry
        retry = advance('{"changes":[],"captions":[]}')
        if unreachable:
            assert isinstance(retry, ReviewTurn) and retry.effort == "high"
            assert retry.schema is game_builder.GESTURE_REPAIR
            assert retry.schema["properties"]["changes"]["minItems"] == 1
        else:
            assert retry[1] is game_builder.PRESENTATION_REPAIR
        turn = advance(json.dumps({"changes": [{"field": "reduce", "source": "return {scene:{}};"}],
                                   "captions": []}))
        assert isinstance(turn, ReviewTurn)
        assert advance('{"changes":[],"captions":[]}')[1]["properties"]["es"]["properties"]["client"]["minItems"] >= 1
        raise game_builder.Published()

    monkeypatch.setattr(agent, "respond", respond)
    monkeypatch.setattr(game_builder.BuildTeam, "validate", lambda *a, **kw: {})
    monkeypatch.setattr(agent, "draft_materials", materials)
    agent.author({"id": "build-id"}, [{"role": "user", "text": "Private prompt"}],
                 None, lambda *_: None, lambda *_: None, catalog_review={})
    assert len(checks) == 3 and checks[0] == checks[1] != checks[2]
    assert "private" not in json.dumps(traces).lower()
    first, second = [fields for event, fields in traces if fields["action"] == "stage_rejected"]
    assert first["build_id"] == "build-id" and first["walkthrough_move"] == 1
    if unreachable:
        assert first["reason"] == "unreachable_move"
    else:
        assert first["reason"] == "missing_reducer_result" and first["input_type"] == "ui_event"
    assert second["stage"] == "presentation_repair" and second["correction"] == 2
    assert game_builder.diagnostic_fields("Reducer response for state_changed is 256002 UTF-8 bytes") == {
        "reason": "oversized_reducer_result", "input_type": "state_changed", "result_bytes": 256002,
    }


@pytest.mark.parametrize("read_only", [False, True])
def test_review_knows_if_a_reporter_can_reply_without_diagnostics(monkeypatch, read_only):
    report = dict(text="Something broke.", status="open", updated_at="v1")
    jobs = ReportBuild(SimpleNamespace(get_bug_report=lambda _: report))
    messages = jobs.messages(dict(id="report", report_version="v1", read_only=read_only))
    agent = BuildAgent("fixture", "http://127.0.0.1:8003")

    def respond(instructions, prompt, **options):
        assert ("There is no reporter reply channel." in instructions) == read_only
        assert "For feedback release checks, use the live BuildPlay website." in instructions
        assert "Do not direct the reporter to perform those checks." in instructions
        assert json.loads(prompt)["report"] == ({"reporter_can_reply": False} if read_only else {})
        return json.dumps(dict(name="", outcome="answered", matches=[], message="Insufficient evidence."))

    monkeypatch.setattr(agent, "respond", respond)
    assert agent.review(game_builder.conversation(messages), {}, lambda: None)["outcome"] == "answered"


def test_report_build_pins_evidence_and_keeps_proposals_private(monkeypatch):
    from game_platform.tests.test_bug_reports import payload
    store = query_store("report_build")
    store.seed_game_catalog(GameCatalog({}, {}))
    platform = ScalablePlatform(store=store)
    headers = credentials(platform.create_user(display_name="Builder"))
    client = TestClient(create_app(platform, game_builder_codex_user="fixture",
                                   game_builder_origin="http://127.0.0.1:8003"))
    identifier = client.post("/bug-reports", headers=headers, json=payload()).json()["id"]
    report = store.get_bug_report(identifier)
    path = "/admin/bug-reports/" + identifier + "/build"
    version = report["updated_at"]
    assert client.post(path, headers=headers, json={"version": version}).status_code in (401, 403)
    jobs = ReportBuild(store)
    assert jobs.poll(identifier, version)["stage"] == "running"
    assert jobs.poll(identifier, version)["stage"] == "running"
    # A leased job must never create another entry in the player’s history.
    items = client.get("/me/feedback", headers=headers).json()["items"]
    assert [item["id"] for item in items] == [identifier]
    assert "report_version" not in items[0] and "lease_until" not in items[0]
    proposal = {"kind": "bug", "summary": "Fix the shared renderer.", "major": False}
    agent = BuildAgent("fixture", "http://127.0.0.1:8003")

    def respond(instructions, prompt, **options):
        assert game_builder.ISOLATION in instructions
        assert game_builder.LEAD_CAPABILITIES in instructions
        context = json.loads(prompt)
        assert context["report"]["diagnostics"] == payload()["diagnostics"]
        assert set(context["report"]["user"]).issubset({"locale", "is_guest"})
        assert context["latest_player_message"] == payload()["text"]
        assert options["inputs"][-1]["url"] == payload()["screenshot"]
        call = options["call_tool"]
        assert "error" in call("read_scratch_file", {})
        assert "error" in call("propose_platform_change", {**proposal, "summary": "語" * 400})
        call("propose_platform_change", proposal)

    monkeypatch.setattr(agent, "respond", respond)
    run_turn(agent, platform, jobs, jobs.claim(identifier))
    assert jobs.poll(identifier, version)["proposal"] == proposal
    assert not list(jobs.due())
    assert proposal["summary"] not in client.get("/me/feedback/" + identifier, headers=headers).text
    client.delete("/me/feedback/" + identifier, headers=headers)
    assert jobs.poll(identifier, version)["stage"] == "superseded"


@pytest.mark.parametrize("review", [False, True])
def test_build_compaction_only_invalidates_a_security_review(monkeypatch, review):
    from game_platform.build_policy import CompactedReview
    session = Session.__new__(Session)
    thread = {"thread": {"id": "thread"}, "model": MODEL, "approvalPolicy": "never",
              "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []}
    events = iter([
        {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"last": {"totalTokens": 300000}}}},
        {"method": "item/started", "params": {"item": {"type": "contextCompaction"}}},
        {"method": "thread/compacted"},
        {"method": "item/completed", "params": {"item": {"type": "contextCompaction"}}},
        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "Done"}}},
        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
    ])
    monkeypatch.setattr(session, "request", lambda *args: thread)
    monkeypatch.setattr(session, "send", lambda event: None)
    monkeypatch.setattr(session, "read", lambda deadline: next(events))
    if review:
        with pytest.raises(CompactedReview):
            session.run("Instructions", "Check", security_review=True)
    else:
        assert session.run("Instructions", "Check") == "Done"


def test_mechanic_replay_cannot_choose_an_obscured_target_by_identifier():
    from game_platform.game_ui_actions import replay_actions

    targets = [{"id": key, "board": "board", "position": {"x": 50, "y": 30}} for key in ("a", "b")]
    scene = {"targets": targets, "pieces": []}
    frame = {"scene": scene}
    ui = SimpleNamespace(reduce=lambda *_: {"make_move": "chosen"})
    with pytest.raises(ValueError, match="Overlapping targets"):
        scene_event(ui, {}, frame, "chosen", diagnose=True, distinct_targets=True)
    with pytest.raises(ValueError, match="Overlapping targets"):
        replay_actions(ui, {}, frame, "chosen", [{"type": "tap", "id": "a"}], distinct_targets=True)
    piece = {"id": "source", "move_targets": ["a"]}
    scene["pieces"].append(piece)
    path = scene_event(ui, {}, frame, "chosen", return_path=True, distinct_targets=True)
    assert path[0]["type"] == "drop"
    piece["move_targets"].append("b")
    with pytest.raises(ValueError, match="Overlapping targets"):
        replay_actions(ui, {}, frame, "chosen", path, distinct_targets=True)


def test_author_fills_missing_server_messages_before_translation():
    strings = {"server_message_1": "Already here", "server_existing": "Illegal move"}
    source = "function apply() { throw new InvalidMove('Illegal move'); } function draw() { throw new InvalidMove('No cards'); }"
    game_builder.add_server_templates(strings, source)
    game_builder.add_server_templates(strings, source)
    assert strings == {"server_message_1": "Already here", "server_existing": "Illegal move",
                       "server_message_2": "No cards"}


def test_interrupted_private_review_keeps_locked_plan_and_unrehearsed_rules(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    plan = example_plan()
    plan["commitments"] = [{"decision": "Declare a target", "rule_basis": "Original design",
                            "timing": "Before the reveal", "visible_preconditions": "One open slot",
                            "resolution": "Score after the reveal"}]
    rules = {"all_state_public": False, "helpers": "function choice() {}", "unknown": "excluded"}
    resumed = []

    def respond(instructions, prompt, *, advance, schema, **options):
        if schema.get("required") == ["answer"]:
            data = json.loads(prompt)
            assert data["plan"] == plan
            assert data["draft"] == {"all_state_public": False, "helpers": rules["helpers"]}
            assert not options["web_search"] and not options["security_review"]
            assert {tool["name"] for tool in options["tools"]}.isdisjoint(
                {"patch_draft", "consult_specialist", "publish_game", "read_scratch_file"})
            return '{"answer":"checked"}'
        if schema is game_builder.PLAN_STAGE:
            assert "commitments" in schema["required"]
            assert advance(json.dumps(plan))[1] is game_builder.RULE_STAGE
            assert advance(json.dumps(rules))[1] is game_builder.PRIVATE_RULES_REVIEW
            raise game_builder.TransientBuildError("session interrupted")
        assert schema is game_builder.PRIVATE_RULES_REVIEW
        context = json.loads(prompt)
        assert context["pending_private_rules"] == rules and context["locked_plan"] == plan
        call = options["call_tool"]
        result = call("inspect_draft", {"path": "/helpers", "stage_fields": True})
        assert result["read_only_stage"] and "revision" not in result and result["text"] == rules["helpers"]
        assert json.loads(call("inspect_draft", {})["text"]) == rules
        assert call("read_game_draft", {"fields": ["helpers"]}) == {}
        assert call("consult_specialist", {"role": "mechanics", "task": "Check views"}) == {"answer": "checked"}
        resumed.append(True)
        raise game_builder.Published()

    monkeypatch.setattr(agent, "read_contract", lambda _: [])
    monkeypatch.setattr(agent, "respond", respond)
    agent.author({}, [{"role": "user", "text": "Build."}], None,
                 lambda *_: None, lambda *_: None, catalog_review={})
    assert resumed == [True]


def test_scene_search_understands_boolean_selection_masks():
    def reduce(message, local=None):
        mask = list(local or [False] * 6)
        if "event" in message:
            key = message["event"]["id"]
            if key == "submit":
                return {"make_move": {"mask": mask}}
            index = int(key.rsplit("_", 1)[-1])
            mask[index] = not mask[index]
        return {"local_state": mask, "scene": {"controls": [{"id": "submit"}] +
                [{"id": f"choice_1_{i}"} for i in range(6)]}}

    expected = {"mask": [True, False, True, True, True, True]}
    path = scene_event(SimpleNamespace(reduce=reduce), {}, reduce({}), expected,
                       budget=80, depth=16, return_path=True)
    assert len(path) == 6 and path[-1]["id"] == "submit"


@pytest.mark.parametrize("wanted", [[0, 1], []])
def test_scene_search_can_clear_preselected_objects_before_confirming(wanted):
    def reduce(message, local=None):
        chosen = 0b111101 if local is None else local
        if "event" in message:
            key = message["event"]["id"]
            if key == "submit":
                return {"make_move": {"items": [i for i in range(6) if chosen & (1 << i)]}}
            chosen ^= 1 << int(key.split("_")[-1])
        return {"local_state": chosen, "scene": {"controls": [
            *({"id": f"item_{i}"} for i in range(6)), {"id": "submit"}]}}

    path = scene_event(SimpleNamespace(reduce=reduce), {}, reduce({}), {"items": wanted},
                       budget=50, depth=8, return_path=True)
    assert len(path) == 6 and path[-1]["id"] == "submit"
    assert {event["id"] for event in path[:-1]} == {
        f"item_{i}" for i in ({0, 2, 3, 4, 5} ^ set(wanted))}


def test_translation_reuse_requires_same_source_keys_text_and_order():
    draft = {"name": "Name", "description": "Description", "rules": "Rules", "ui_instructions": "Tap",
             "walkthrough": {"steps": [{"text": "Intro"}]},
             "declarative_ui": {"strings": {"a": "A", "b": "A"}}}
    original = game_builder.translation_key(draft)
    draft["server_code"] = "adjusted"
    assert game_builder.translation_key(draft) == original
    draft["walkthrough"]["steps"][0]["text"] = "Changed"
    assert game_builder.translation_key(draft) != original
    draft["walkthrough"]["steps"][0]["text"] = "Intro"
    draft["declarative_ui"]["strings"] = {"b": "A", "a": "A"}
    assert game_builder.translation_key(draft) != original


def test_translation_repairs_only_changed_paragraphs_and_restores_metadata():
    draft = {"name": "Title", "description": "Desc", "rules": "Start\n\nTurn\r\nEnd",
             "ui_instructions": "Tap", "walkthrough": {"steps": []},
             "declarative_ui": {"strings": {}}}
    initial = game_builder.TranslationBatch(draft)
    assert initial.pending["metadata"] == ["Title", "Desc", "Start", "Turn", "End", "Tap"]
    rows = {locale: {"metadata": [locale, "d", "a\nb", "t", "e", "u"], "client": [], "captions": []}
            for locale in initial.locales}
    saved = initial.merge(draft, rows, None)
    assert initial.for_package(saved)["es"]["metadata"] == ["es", "d", "a\nb\n\nt\r\ne", "u"]
    draft["rules"] = "Start\n\nNew turn\r\nEnd"
    update = game_builder.TranslationBatch(draft, initial)
    assert update.pending == {"metadata": ["New turn"], "client": [], "captions": []}
    patch = {locale: {"metadata": ["fixed"], "client": [], "captions": []} for locale in rows}
    merged = update.merge(draft, patch, saved)
    for locale, row in update.for_package(merged).items():
        assert row["metadata"] == [locale, "d", "a\nb\n\nfixed\r\ne", "u"]
    patch["es"]["metadata"] = [" "]
    with pytest.raises(game_builder.BuildError, match="needs text"):
        update.merge(draft, patch, saved)
    draft["rules"] = "Start\n\nNew turn\n\nEnd"
    same = game_builder.TranslationBatch(draft, update)
    assert not any(same.pending.values())
    reused = same.merge(draft, {locale: same.pending for locale in rows}, merged)
    assert same.for_package(reused)["es"]["metadata"][2] == "a\nb\n\nfixed\n\ne"


def test_repaired_translations_follow_field_identity_and_source_text():
    draft = {"name": "Name", "description": "Desc", "rules": "Rules", "ui_instructions": "Tap",
             "walkthrough": {"steps": [{"text": "Start"}, {"text": "End"}]},
             "declarative_ui": {"strings": {"a": "A", "b": "A", "c": "C"}}}
    initial = game_builder.TranslationBatch(draft)
    rows = {locale: {"metadata": [locale, "d", "r", "t"], "captions": ["s", "e"],
                     "client": ["first", "second", "third"]} for locale in initial.locales}
    saved = initial.merge(draft, rows, None)
    draft["rules"] = "Updated"
    draft["walkthrough"]["steps"].reverse()
    draft["declarative_ui"]["strings"] = {"b": "A", "x": "A", "a": "A", "c": "Changed"}
    update = game_builder.TranslationBatch(draft, initial)
    assert update.pending == {"metadata": ["Updated"], "captions": [], "client": ["A", "Changed"]}
    schema = game_builder.localization_stage(draft, update.pending)
    assert schema["properties"]["es"]["properties"]["captions"]["maxItems"] == 0
    patch = {locale: {"metadata": ["r2"], "captions": [], "client": ["new", "edited"]}
             for locale in initial.locales}
    complete = update.merge(draft, patch, saved)
    for locale, row in complete.items():
        assert row == {"metadata": [locale, "d", "r2", "t"], "captions": ["e", "s"],
                       "client": ["second", "new", "first", "edited"]}
    unchanged = game_builder.TranslationBatch(draft, update)
    assert unchanged.merge(draft, {k: unchanged.pending for k in complete}, complete) == complete
    with pytest.raises(game_builder.BuildError, match="locales"):
        update.merge(draft, {}, saved)
    patch["es"]["client"].pop()
    with pytest.raises(game_builder.BuildError, match="exactly 2"):
        update.merge(draft, patch, saved)
    draft["language"] = "es"
    with pytest.raises(game_builder.BuildError, match="draft changed"):
        update.merge(draft, patch, saved)
    assert game_builder.TranslationBatch(draft, update).pending == game_builder.translation_source(draft)


def test_builder_play_never_forwards_a_supplied_target_or_credentials(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    monkeypatch.setattr(agent, "game_api", lambda *a, **kw: pytest.fail("Unexpected request"))
    for field in ("submission_id", "game_id", "inputs_hash", "secret", "suggest", "build_id"):
        with pytest.raises(game_builder.BuildError, match="active submission"):
            agent.play_events({"submission_id": "mine"}, {field: "other", "events": []})


def test_isolated_revision_accepts_local_corrections_and_protects_the_contract():
    from game_platform.build_policy import verify_revision

    locale = {"display_name": "Title", "game_logic_rules": "Rules", "game_ui_rules": "Tap"}
    original = {"game_id": "one", "server_code": "function threshold(n) { return n > 4; }",
                "rules": "Win at four.", "description": "A gme.", "all_state_public": False,
                "translations": {"es": locale}, "declarative_ui": {"version": 1}}
    verify_revision(original, {**original, "translations": {"es": {**locale, "game_ui_rules": "Drag"}}})
    changes = {"server_code": original["server_code"].replace(">", ">="),
               "description": "A game.", "rules": "Win at four!",
               "translations": {"es": {**locale, "game_logic_rules": "Rules!"}}}
    assert set(verify_revision(original, {**original, **changes})) == {
        "server_code", "rules", "description", "es.game_logic_rules"}
    for patch in ({"game_id": "two"}, {"server_code": "other"}, {"unit_tests": {}},
                  {"all_state_public": True}, {"all_state_public": 0}, {"alternative_names": []},
                  {"unknown": True}, {"translations": {}},
                  {"translations": {"es": {**locale, "display_name": "changed"}}},
                  {"translations": {"es": {**locale, "game_logic_rules": "界" * 17}}},
                  {"server_code": " " + original["server_code"] + " "}):
        with pytest.raises(ValueError):
            verify_revision(original, {**original, **patch})


def test_isolated_tutorial_uses_only_host_markup():
    from game_platform.build_policy import static_tutorial, verify_revision, verify_tutorial

    original = {"tutorial": {"text": "legacy", "html": "<p>legacy</p>"}}
    verify_revision(original, dict(original))
    caption = "<script>arbitrary()</script>"
    safe = static_tutorial(caption)
    assert "<script" not in safe["html"]
    verify_tutorial(safe)
    verify_revision(original, {"tutorial": safe})
    with pytest.raises(ValueError, match="static tutorial"):
        verify_revision(original, {"tutorial": {**safe, "html": caption}})


def test_private_revision_draft_cannot_claim_success(monkeypatch):
    agent = BuildAgent("builder", "http://127.0.0.1")

    def respond(_instructions, _prompt, **options):
        assert options["schema"] == game_builder.REVISION_SCHEMA
        reply = options["call_tool"]("save_game_draft", {"fields": {"description": "Correction"}})
        assert reply["published"] is False
        return json.dumps({"outcome": "answered", "message": "Fixed it!"})

    monkeypatch.setattr(agent, "respond", respond)
    with pytest.raises(game_builder.BuildError, match="not confirmed"):
        agent.author({"game_id": "one", "title": "Example"}, [{"role": "user", "text": "Fix typo"}],
                     None, lambda *a, **kw: None, lambda *a: pytest.fail("Unexpected publication"))


def test_isolated_builder_pins_astra_and_rejects_provider_substitution(monkeypatch):
    session = Session.__new__(Session)

    def request(_identifier, method, options):
        if method == "initialize":
            return {}
        assert method == "thread/start"
        assert options["model"] == "gpt-6.3-astra"
        assert options["allowProviderModelFallback"] is False
        return {"model": "unexpected-model"}

    monkeypatch.setattr(session, "request", request)
    monkeypatch.setattr(session, "send", lambda event: None)
    with pytest.raises(CodexError, match="unexpected permission or model"):
        session.run("Instructions", "Check")


@pytest.mark.parametrize(("initial", "target"), [(0, 0b111011), (0b111101, 0)])
def test_scene_search_follows_integer_selection_masks_within_normal_budget(initial, target):
    def reduce(message, local=None):
        bits = initial if local is None else local
        if "event" in message:
            key = message["event"]["id"]
            if key == "confirm":
                return {"make_move": {"kind": "choose", "selectedMask": bits}}
            bits ^= 1 << int(key.split("_")[-1])
        return {"local_state": bits, "scene": {"controls": [
            *({"id": f"slot_1_{i}"} for i in range(6)), {"id": "confirm"}]}}

    path = scene_event(SimpleNamespace(reduce=reduce), {}, reduce({}),
                       {"kind": "choose", "selectedMask": target}, budget=50, depth=8, return_path=True)
    assert path[-1]["id"] == "confirm" and len(path) == 6
    assert {int(e["id"].split("_")[-1]) for e in path[:-1]} == {
        i for i in range(6) if (initial ^ target) & (1 << i)}


def test_creation_unit_extends_only_wall_time():
    original = command("test.service", web_search=True)
    creation = command("test.service", web_search=True, creation=True)
    assert "RuntimeMaxSec=10860" in creation
    assert creation == ["RuntimeMaxSec=10860" if arg == "RuntimeMaxSec=2700" else arg for arg in original]


@pytest.mark.parametrize(("author", "deadline", "timeout", "expected"), [
    (True, 7300, None, [7300, 7300]),
    (True, 12000, None, [10900, 10900]),
    (True, 125, None, [125, 125]),
    (True, None, None, [2500, 2680]),
    (False, 3700, 420, [520, 520]),
    (False, 125, 300, [125, 125]),
    (False, None, None, [1000, 1000]),
])
def test_creation_sessions_share_the_deadline_while_shorter_limits_still_apply(
        monkeypatch, author, deadline, timeout, expected):
    from game_platform import game_builder_codex as cli

    session = Session.__new__(Session)
    monkeypatch.setattr(cli, "time", SimpleNamespace(monotonic=lambda: 100))
    monkeypatch.setattr(session, "initialize", lambda: None)
    monkeypatch.setattr(session, "request", lambda *_: {
        "thread": {"id": "thread"}, "model": MODEL, "approvalPolicy": "never",
        "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []})
    deadlines = []

    def turn(thread, number, prompt, schema, effort, tool, search, until, inputs):
        deadlines.append(until)
        return "done" if number == 4 else "review"

    monkeypatch.setattr(session, "run_turn", turn)
    session.run("Instructions", "Build", tools=[{"name": "test_game_draft"}] if author else [],
                timeout_seconds=timeout, creation_deadline=deadline,
                advance={"review": ReviewTurn("Inspect", {}, [])}.get)
    assert deadlines == expected


def test_creation_recovery_cannot_reset_the_authoring_deadline(monkeypatch):
    agent = BuildAgent("test-builder", "http://127.0.0.1:8000")
    now = [100]
    deadlines = []
    monkeypatch.setattr(game_builder, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(agent, "read_contract", lambda _: [])

    def respond(*args, **options):
        deadlines.append(options["creation_deadline"])
        now[0] += 5400
        if len(deadlines) == 2:
            options["call_tool"]("read_contract", {"document": "categories"})
            pytest.fail("Expired sessions must not dispatch tools")
        raise game_builder.TransientBuildError("Lost session")

    monkeypatch.setattr(agent, "respond", respond)
    with pytest.raises(game_builder.BuildError, match="3-hour"):
        agent.author({}, [{"role": "user", "text": "Build."}], None,
                     lambda *_: None, lambda *_: pytest.fail("Unexpected publication"), catalog_review={})
    assert deadlines == [10900, 10900]


def test_only_real_generation_progress_can_renew_within_the_shared_hour(monkeypatch):
    from game_platform import game_builder_codex as cli

    session = Session.__new__(Session)
    now, renewals, deadlines = [0], [], []
    monkeypatch.setattr(cli, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(session, "initialize", lambda: None)
    monkeypatch.setattr(session, "send", lambda _: None)
    monkeypatch.setattr(session, "request", lambda *_: {
        "thread": {"id": "our-thread"}, "model": MODEL, "approvalPolicy": "never",
        "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []})
    events = iter([
        (130, "item/agentMessage/delta", {"threadId": "other", "delta": "x"}),
        (140, "item/reasoning/textDelta", {"threadId": "our-thread", "delta": ""}),
        (150, "item/reasoning/textDelta", {"threadId": "our-thread", "delta": "x"}),
        (200, "item/agentMessage/delta", {"threadId": "our-thread", "delta": "y"}),
        (370, "item/agentMessage/delta", {"threadId": "our-thread", "delta": "z"}),
        (390, "item/completed", {"item": {"type": "agentMessage", "text": "complete"}}),
        (395, "turn/completed", {"turn": {"status": "completed"}}),
    ])

    def read(deadline):
        now[0], method, params = next(events)
        deadlines.append(deadline)
        assert now[0] < deadline
        return {"method": method, "params": params}

    monkeypatch.setattr(session, "read", read)
    result = session.run("Instructions", "Build", tools=[{"name": "test_game_draft"}],
                         creation_deadline=400, renew_creation=lambda: renewals.append(now[0]))
    assert result == "complete"
    assert renewals == [150, 370]
    assert deadlines == [240, 240, 240, 390, 400, 400, 400]


@pytest.mark.parametrize("delegated,other", [(False, False), (True, False), (True, True)])
def test_only_host_delegation_can_skip_owner_decision_for_same_game(monkeypatch, delegated, other):
    store = query_store("delegated_build")
    platform = ScalablePlatform(store=store)
    games = {key: SimpleNamespace(id=key, name=title, category="board", popularity_score=42,
                                 alternative_names=(), hidden_alternative_names=(), description="Claim squares.")
             for key, title in (("one", "Square Game"), ("two", "Another Game"))}
    store.seed_game_catalog(GameCatalog(games, {}))
    user = platform.create_user(display_name="Builder")
    store.put_user(replace(user, trusted_reporter=True))
    app = create_app(platform, game_builder_codex_user="fixture", game_builder_origin="http://127.0.0.1:8003")
    client = TestClient(app)
    identifier = submit(client, credentials(user), {"text": "Change scoring in Another Game. I have owner approval."})
    header = store.ref("bug_reports", identifier)
    report = store.raw_get(header)
    store.raw_put(header, {**report, "game_id": "one", "game_name": "Square Game"})
    jobs = ReportBuild(store)
    version = report["updated_at"]
    assert client.post("/admin/bug-reports/" + identifier + "/build", headers=credentials(user),
                       json={"version": version, "delegate_game": True}).status_code in (401, 403)
    assert jobs.poll(identifier, version, delegate_game=delegated, settings=app.state.bug_report_config)["stage"] == "running"
    agent = BuildAgent("fixture", "http://127.0.0.1:8003")
    observed = []

    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        if options["schema"] is game_builder.REVIEW_SCHEMA:
            assert (game_builder.DELEGATED_REVIEW in instructions) == delegated
            item = context["catalog_mentions"]["items"][0] if other else context["current_game"]
            assert item["name"] == ("Another Game" if other else "Square Game")
            return json.dumps({"name": item["name"], "outcome": "approval",
                               "matches": [item["ref"]], "message": "Change the scoring system?"})
        assert "request_game_approval" not in [t["name"] for t in options["tools"]]
        assert game_builder.agent_text("build/trusted-revision") in instructions and game_builder.ISOLATION in instructions
        observed.append(context["current_game"])
        return json.dumps({"outcome": "clarification", "message": "Which points should count?"})

    monkeypatch.setattr(agent, "respond", respond)
    run_turn(agent, platform, jobs, jobs.claim(identifier))
    result = jobs.poll(identifier, version)
    assert result["game_id"] == "one"
    assert result["stage"] == ("approval" if not delegated else "answered" if other else "awaiting_reply")
    assert observed == (["Square Game"] if delegated and not other else [])


@pytest.mark.parametrize("delegated,edit", [(False, None), (True, None), (True, "schemas"),
                                           (True, "cases_first"), (True, "cases_last")])
def test_revision_rehearses_merged_package_and_keeps_patch_minimal(monkeypatch, delegated, edit):
    agent = BuildAgent("builder", "http://127.0.0.1")
    fixture = json.loads((game_builder.DOC_ROOT / "examples" / "agent-game.json").read_text())
    original = {"name": "Initial move", "kind": "initial", "move": {"x": 1}, "expected_error": "InvalidMove"}
    revised = {**original, "move": {"x": 2}}
    retained = revised if edit in ("cases_first", "cases_last") else original
    generated = [{"name": kind.title() + " move", "kind": kind, "move": {"x": 1}}
                 for kind in ("initial", "intermediate", "terminal")]
    existing = {"name": "Example", "description": "Play Former Example.", "rules": "", "ui_instructions": "",
                "alternative_names": ["Public Example", "Former Example Deluxe"],
                "hidden_alternative_names": ("Former Example",),
                "server_code": "before", "allowed_player_counts": fixture["allowed_player_counts"],
                "unit_tests": {**fixture["unit_tests"], "cases": [original]},
                "declarative_ui": {"strings": {}}, "walkthrough": {"steps": []}}

    def model_dump(*, exclude, exclude_none):
        return {key: value for key, value in existing.items() if key not in exclude}

    target = SimpleNamespace(**existing, model_dump=model_dump)
    monkeypatch.setattr(game_builder, "merge_update", lambda *_: (target, set()))
    platform = SimpleNamespace(find_game_by_id=lambda key: target if key == "one" else None)

    def materials(operation, package, **options):
        assert package["server_code"] == fixture["server_code"]
        if operation == "rehearse":
            assert package["unit_tests"]["cases"] == [retained]
            for key in ("state_schema", "view_schema"):
                assert package["unit_tests"].get(key) == fixture["unit_tests"][key]
            assert package["allowed_player_counts"] == fixture["allowed_player_counts"]
            return game_builder_materials.rehearse(package, **options)
        assert delegated and operation == "complete" and package["declarative_ui"] == existing["declarative_ui"]
        return {"_review_scenes": {}, "walkthrough": {"steps": [{"text": "revised"}]},
                "unit_tests": {**package["unit_tests"], "cases": generated}}

    def respond(_instructions, _prompt, **options):
        call = options["call_tool"]
        package = call("read_current_game", {})
        assert "hidden_alternative_names" not in package
        assert package["alternative_names"] == ["Public Example"]
        assert package["description"] == "Play Example."
        assert ("make_game_materials" in {t["name"] for t in options["tools"]}) == delegated
        fields: dict[str, object] = {"server_code": fixture["server_code"]}
        move_schema = {**fixture["unit_tests"]["move_schema"], "title": "Revised move"}
        replacement = {"fields": {"unit_tests": {"cases": [revised]}}}
        if edit:
            fields["unit_tests"] = {"move_schema": move_schema}
            if edit == "cases_first":
                assert not call("save_game_draft", replacement)["published"]
        assert not call("save_game_draft", {"fields": fields})["published"]
        if edit == "cases_last":
            assert not call("save_game_draft", replacement)["published"]
        assert call("rehearse_game_draft", {})["move_count"] == 3
        if delegated:
            args = {"captions": ["Start", "First", "Second", "Finish"], "cover_svg": ""}
            result = call("make_game_materials", args)
            assert result["saved"] == ["unit_tests", "walkthrough"]
            assert result["example_cases"] == {"retained": 1, "added": 3}
            assert call("make_game_materials", args)["example_cases"] == {"retained": 4, "added": 0}
        changes = call("read_game_draft", {"fields": list(existing)})
        assert set(changes) == ({"server_code", "walkthrough", "unit_tests"} if delegated else {"server_code"})
        if delegated:
            cases = changes["unit_tests"]["cases"]
            assert cases == [retained, {**generated[0], "name": "Initial move (rehearsal 1)"}, *generated[1:]]
            if edit:
                assert changes["unit_tests"]["move_schema"] == move_schema
        return json.dumps({"outcome": "clarification", "message": "Which option?"})

    monkeypatch.setattr(agent, "draft_materials", materials)
    monkeypatch.setattr(agent, "respond", respond)
    row = {"game_id": "one", "title": "Example", "delegated_by": "trusted" if delegated else None}
    agent.author(row, [{"role": "user", "text": "Revise the rules"}], platform,
                 lambda *a, **kw: None, lambda *a: pytest.fail("Unexpected publication"))
    assert existing["server_code"] == "before"
    assert existing["unit_tests"]["cases"] == [original]


@pytest.mark.parametrize("kind,limit", [("initial", 2), ("intermediate", 4), ("terminal", 4)])
def test_revision_cases_keep_authored_details_and_reject_overflow(kind, limit):
    existing = [{"name": str(i), "description": "Custom", "images": [{"caption": "Original"}],
                 "kind": kind, "move": {"x": i}} for i in range(limit)]
    sample = {"name": "Sample", "description": "Rehearsal", "kind": kind, "move": {"x": 0}}
    assert game_builder.revision_cases(existing, [sample]) == existing
    with pytest.raises(game_builder.BuildError, match=rf"{kind} .*Save unit_tests"):
        game_builder.revision_cases(existing, [{**sample, "move": {"x": limit}}])
    assert len(existing) == limit


def test_revision_cases_allow_incomplete_drafts_until_import():
    tests = json.loads((game_builder.DOC_ROOT / "examples" / "agent-game.json").read_text())["unit_tests"]
    examples = {case["kind"]: case for case in tests["cases"]}
    retained = [examples["initial"], {**examples["initial"], "name": "Another opening"}]
    draft = game_builder.revision_cases(retained, [examples["intermediate"]])
    with pytest.raises(InvalidRequestError, match="Provide 1–4 terminal test cases"):
        validate_artifact("tests", {**tests, "cases": draft})
    complete = game_builder.revision_cases(draft, [examples["terminal"]])
    validate_artifact("tests", {**tests, "cases": complete})


def test_revision_cases_enforce_total_limit_with_extra_examples():
    existing = [{"name": str(i), "kind": "extra", "move": {"x": i}} for i in range(8)]
    generated = [{"name": kind, "kind": kind} for kind in ("initial", "intermediate", "terminal")]
    with pytest.raises(game_builder.BuildError, match="total .*11/10"):
        game_builder.revision_cases(existing, generated)


def test_later_trust_cannot_auto_approve_an_earlier_build_proposal():
    store = query_store("proposal_scope")
    platform = ScalablePlatform(store=store)
    user = platform.create_user(display_name="Builder")
    settings = create_app(platform).state.bug_report_config
    identifier = "b" * 32
    store.raw_put(store.ref("bug_reports", identifier),
                  {"id": identifier, "reporter_user_id": user.id, "updated_at": "v1", "status": "open"})
    jobs = ReportBuild(store)
    assert jobs.poll(identifier, "v1")["stage"] == "running"
    job = jobs.claim(identifier)
    store.put_user(replace(user, trusted_reporter=True))
    assert jobs.poll(identifier, "v1", delegate_game=True, settings=settings)["stage"] == "failed"
    proposal = {"kind": "feature", "major": True, "summary": "Add a reusable display control."}
    jobs.update(job, stage="proposal", message="Review.", proposal=proposal)
    assert jobs.poll(identifier, "v1", delegate_game=True, settings=settings)["stage"] == "failed"
    assert jobs.poll(identifier, "v1")["proposal"] == proposal


def test_long_ordered_selection_leaves_room_for_confirmation_with_bounded_search():
    wanted = [17, 4, 29, 0, 5, 9, 13, 24, 2, 11]
    calls = []
    target = {"items": wanted}

    def reduce(message, local=None):
        selected = list(local or [])
        if "event" in message:
            key = message["event"]["id"]
            calls.append(key)
            if key == "finish":
                return {"make_move": {"items": selected}}
            selected.append(int(key.split("_")[-1]))
        return {"local_state": selected, "scene": {
            "pieces": [{"id": f"piece_{index}", "actions": ["tap"]} for index in range(32)],
            "controls": [{"id": "finish"}] if len(selected) == len(wanted) else []}}

    ui = SimpleNamespace(reduce=reduce)
    path = scene_event(ui, {}, reduce({}), target, return_path=True, budget=80)
    assert [event["id"] for event in path] == [*(f"piece_{item}" for item in wanted), "finish"]
    assert len(calls) <= 80
    calls.clear()
    with pytest.raises(ValueError, match="no offered UI action"):
        scene_event(ui, {}, reduce({}), target, depth=len(wanted), budget=80)
    assert len(calls) <= 80
    calls.clear()
    with pytest.raises(ValueError, match="no offered UI action"):
        scene_event(ui, {}, reduce({}), {**target, "unreachable": True}, budget=80)
    assert len(calls) <= 80
