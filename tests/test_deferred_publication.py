"""The isolated Build host explicitly releases a tested package after review."""

from copy import deepcopy
from dataclasses import replace
import json

import pytest

from game_platform import game_traces as traces
from game_platform.tests.test_game_test_api import BODY, api


def submit(api, body=BODY, *, deferred=True):
    result = api.ok("POST", "/game-test/submissions", json={
        "game_name": body["name"], "body": body, "defer_publication": deferred,
    })
    return {key: result[key] for key in ("submission_id", "inputs_hash")}


def complete(api, candidate):
    common = {"submission_id": candidate["submission_id"]}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    result = api.ok("POST", "/game-test/play", json=common)
    for _ in traces.RESOLUTIONS:
        assert result["status"] == "playing"
        result = api.ok("POST", "/game-test/play", json={
            **common, "revision": result["revision"], "events": [{"type": "tap", "id": "add"}] * 3,
        })
    assert result["status"] == "review"
    assert all(result[k] == value for k, value in candidate.items())
    assert len(result["completed"]) == len(traces.RESOLUTIONS)
    assert api.ok("POST", "/game-test/play", json=common)["status"] == "review"


def test_deferred_play_needs_explicit_release_and_does_not_replace_manual_evidence(api):
    publish = "/game-test/publish"
    manual = submit(api, deferred=False)
    candidate = submit(api)
    assert candidate["submission_id"] != manual["submission_id"]
    assert api.client.post(publish, json=candidate).status_code == 401
    assert api.request("POST", publish, json=manual).status_code == 409
    assert api.request("POST", publish, json=candidate).status_code == 409
    complete(api, candidate)
    assert api.request("POST", "/games", json=BODY).status_code == 422
    store = api.client.app.state.platform._store
    assert traces.matching_submission(store, None, None)["id"] == manual["submission_id"]

    changed = submit(api, {**BODY, "alternative_names": ["A different alias"]})
    assert changed["inputs_hash"] != candidate["inputs_hash"]
    assert api.request("POST", publish, json={
        **candidate, "inputs_hash": changed["inputs_hash"],
    }).status_code == 409
    assert api.request("POST", publish, json=changed).status_code == 409
    check = {"kind": "server_check", "submission_id": candidate["submission_id"]}
    traces.record_row(store, {**check, "passed": False})
    assert api.request("POST", publish, json=candidate).status_code == 409
    traces.record_row(store, {**check, "passed": True})
    released = api.ok("POST", publish, json=candidate)
    assert released["status"] == "published"
    assert api.ok("POST", publish, json=candidate) == released
    assert api.ok("GET", "/games/" + released["game_id"])["name"] == BODY["name"]


def test_deferred_replay_retains_accepted_attempts_with_the_published_version(api):
    from game_platform.ui_authoring import progress_ref

    candidate = submit(api)
    common = {"submission_id": candidate["submission_id"]}
    play = "/game-test/play"
    store = api.client.app.state.platform._store
    ref = progress_ref(store, candidate["submission_id"])
    replay = ref.collection("replay")
    add = {"type": "tap", "id": "add"}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    report = api.ok("POST", play, json={**common, "suggest": True})
    assert report["suggested_events"]
    assert len(json.loads(store.raw_get(replay.document("00000000"))["text"])) == 1
    start = {**common, "revision": report["revision"]}
    rejected = {**start, "events": [add, {"type": "tap", "id": "unknown"}]}
    assert api.request("POST", play, json=rejected).status_code == 422
    assert store.raw_get(replay.document("00000001")) is None
    report = api.ok("POST", play, json={**start, "events": [add]})
    stale = api.ok("POST", play, json={**start, "events": [add]})
    assert stale["stale_revision"]
    assert store.raw_get(replay.document("00000002")) is None

    report = api.ok("POST", play, json={**common, "revision": report["revision"], "restart": True})
    # The legacy one-seat fixture includes a computer scenario whose goal is
    # one accepted human move. The other scenarios require a terminal match.
    for goal, moves in (("win", 3), ("human_move", 1), ("finish", 3), ("finish", 3), ("finish", 3)):
        assert report["goal"]["type"] == goal
        report = api.ok("POST", play, json={**common, "revision": report["revision"], "events": [add] * 4})
        assert report["events_applied"] == moves
    assert report["status"] == "review"
    entries = []
    for revision in range(report["revision"] + 1):
        batch = store.raw_get(replay.document(f"{revision:08d}"))
        assert not batch["truncated"]
        entries.extend(json.loads(batch["text"]))
    first_scenario = [row for row in entries if row["scenario"] == 0]
    initial = [row for row in first_scenario if row["attempt"] == 0]
    assert [row["kind"] for row in initial] == ["start", "event", "move"]
    finished = [row for row in first_scenario if row["attempt"] == 1]
    assert [row["kind"] for row in finished] == ["start", "event", "move", "event", "move",
                                                 "event", "move", "completed"]
    assert finished[0]["seed"] != initial[0]["seed"]
    assert finished[0]["players"][0]["id"] == "authoring-seat-0"
    assert [row["move"] for row in finished if row["kind"] == "move"] == [{"add": 1}] * 3
    assert finished[-1]["terminal"] is True and finished[-1]["outcome"] == report["completed"][0]["outcome"]
    computer = [row for row in entries if row["scenario"] == 1]
    assert [row["kind"] for row in computer] == ["start", "event", "move", "completed"]
    assert computer[2]["move"] == {"add": 1}
    assert computer[-1]["moves"] == 1 and computer[-1]["terminal"] is False
    assert store.raw_get(ref).get("game_id") is None
    released = api.ok("POST", "/game-test/publish", json=candidate)
    saved = store.raw_get(ref)
    assert saved["game_id"] == released["game_id"] and saved["version"] == released["version"]
    assert saved["replay"]["format"] == 1 and not saved["replay"]["truncated"]


def test_replay_records_automatic_computer_moves_before_the_first_human_event():
    from game_platform.agent_import import GameImport
    from game_platform.ui_authoring import Play, ReplayBatch

    code = BODY["server_code"].replace(
        "}:{state:{n},turn:[ctx.players[0].id]}", "}:{state:{n},turn:[ctx.players[n%2].id]}",
    )
    body = GameImport.model_validate({**BODY, "allowed_player_counts": [2],
                                      "supported_match_kinds": ["computer"], "server_code": code})
    replay = ReplayBatch(4096)
    runner = Play(body, {"index": 1, "attempt": 0, "completed": []}, replay)
    runner.start()
    assert runner.events([{"type": "tap", "id": "add"}]) == 1
    rows = [json.loads(line) for line in replay.entries]
    assert rows[0]["players"][0]["kind"] == "computer"
    assert rows[1] == {"kind": "move", "scenario": 1, "attempt": 0, "seat": 0, "ply": 0,
                       "seed": rows[0]["seed"], "move": {"add": 1}, "source": "computer"}
    assert rows[2]["kind"] == "event" and rows[2]["seat"] == 1
    assert rows[3]["source"] == "ui" and rows[3]["ply"] == 1
    assert rows[4]["kind"] == "completed" and rows[4]["terminal"] is False


def test_deferred_partial_edit_preserves_artifacts_and_rejects_a_stale_target(api):
    publish = "/game-test/publish"
    search_only_name = "Synthetic hidden search name"
    original = submit(api, {**BODY, "hidden_alternative_names": [search_only_name]})
    complete(api, original)
    game = api.ok("POST", publish, json=original)
    stage = "/game-test/edits/" + game["game_id"]
    edit = {field: deepcopy(BODY[field]) for field in ("declarative_ui", "translations")}
    edit["description"] = BODY["description"] + "!"
    for locale in edit["translations"].values():
        locale["short_description"] += "!"
    edit["declarative_ui"]["piece_types"]["token"]["color"] = "#abcdef"
    assert api.client.post(stage, json=edit).status_code == 401
    assert api.request("POST", stage, json={**edit, "game_id": "other"}).status_code == 422

    def stage_candidate():
        response = api.request("POST", stage, json=edit)
        assert response.status_code == 201, response.text
        return {key: response.json()[key] for key in ("submission_id", "inputs_hash")}

    candidate = stage_candidate()
    readback = api.ok("GET", "/game-test/submission", params={"submission_id": candidate["submission_id"]})
    path = "/games/" + game["game_id"]
    current = api.ok("GET", path)
    assert current["version"] == game["version"]
    expected = {**candidate, "game_id": game["game_id"], "base_version": game["version"],
                "base_updated_at": current["updated_at"]}
    staged = traces.verify_deferred_edit_readback(readback, **expected)
    assert traces.verify_deferred_edit_readback(readback, **candidate, game_id=game["game_id"]) == staged
    assert set(readback) == {"submission_id", "game_name", "created_at", "body", "projection"}
    assert "hidden_alternative_names" not in staged
    assert search_only_name not in json.dumps(readback)
    with pytest.raises(ValueError, match="did not attest"):
        traces.verify_deferred_edit_readback({**readback, "projection": None}, **expected)
    with pytest.raises(ValueError, match="does not match"):
        traces.verify_deferred_edit_readback(
            {**readback, "body": {**staged, "description": "Different bytes"}}, **expected,
        )
    with pytest.raises(ValueError, match="does not match"):
        traces.verify_deferred_edit_readback(readback, **{**expected, "base_version": game["version"] + 1})
    with pytest.raises(ValueError, match="does not match"):
        traces.verify_deferred_edit_readback(readback, **{**expected, "inputs_hash": "0" * 64})
    with pytest.raises(ValueError, match="trusted base update time"):
        traces.verify_deferred_edit_readback(readback, **{**expected, "base_updated_at": "2000-01-01T00:00:00Z"})
    for key in ("unit_tests", "images"):
        assert staged[key] == BODY[key]
    assert staged["translations"] == edit["translations"]
    complete(api, candidate)
    assert api.request("POST", publish, json={
        **candidate, "inputs_hash": readback["projection"]["sha256"],
    }).status_code == 409
    assert api.request("PATCH", path, json=edit).status_code == 422
    assert api.ok("GET", path)["version"] == game["version"]
    api.ok("PATCH", path, json={"popularity_score": 35})
    assert api.request("POST", publish, json=candidate).status_code == 409
    candidate = stage_candidate()
    complete(api, candidate)
    released = api.ok("POST", publish, json=candidate)
    assert released["game_id"] == game["game_id"]
    assert api.ok("POST", publish, json=candidate) == released
    assert api.ok("GET", path)["declarative_ui"] == edit["declarative_ui"]
    platform = api.client.app.state.platform
    after = platform.find_game_by_id(game["game_id"])
    assert after.popularity_score == 35
    assert after.hidden_alternative_names == (search_only_name,)
    assert after.import_package["unit_tests"] == staged["unit_tests"]
    assert after.import_package["images"] == staged["images"]
    assert {key: after.import_package["translations"][key] for key in edit["translations"]} == edit["translations"]


def test_legacy_full_readback_needs_exact_digest_and_cannot_prove_base_revision():
    body = {"game_id": "fixture", "description": "Legacy", "hidden_alternative_names": ["Fixture alias"]}
    response = {"submission_id": "legacy-fixture", "body": body}
    expected = {"submission_id": response["submission_id"], "game_id": body["game_id"],
                "inputs_hash": traces._submission_hash(body, deferred=True)}
    assert traces.verify_deferred_edit_readback(response, **expected) == body
    with pytest.raises(ValueError, match="full stored submission"):
        traces.verify_deferred_edit_readback(
            {**response, "body": {"game_id": body["game_id"], "description": body["description"]}}, **expected,
        )
    with pytest.raises(ValueError, match="did not attest the deferred edit base"):
        traces.verify_deferred_edit_readback(response, **expected, base_version=1)
    with pytest.raises(ValueError, match="did not attest the deferred edit base"):
        traces.verify_deferred_edit_readback(response, **expected, base_updated_at="2000-01-01T00:00:00Z")


def test_stalled_guided_play_describes_failure_without_advancing(api, monkeypatch):
    from game_platform import ui_authoring

    def missing_path(*args, **kw):
        raise ValueError("no offered UI action for this move")

    common = {"submission_id": submit(api)["submission_id"]}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    before = api.ok("POST", "/game-test/play", json=common)
    monkeypatch.setattr(ui_authoring, "scene_event", missing_path)
    preview = api.ok("POST", "/game-test/play", json={**common, "suggest": True})
    assert preview["suggested_events"] == []
    failure = preview["suggestion_failure"]
    assert failure["area"] == "presentation" and failure["ply"] == 0
    assert failure["problem"] == "no offered UI action for this move"
    assert failure["replay"]["message"]["view"] == before["view"]
    assert "move" in failure["replay"]
    assert api.ok("POST", "/game-test/play", json=common) == before


def test_build_release_must_own_the_live_job_and_consumes_its_authorization(api):
    from game_platform.report_build import ReportBuild

    store = api.client.app.state.platform._store
    identifier = "a" * 32
    header = store.ref("bug_reports", identifier)
    report = {"id": identifier, "status": "open", "updated_at": "v1",
              "reporter_user_id": "synthetic", "draft_name": BODY["name"]}
    store.raw_put(header, report)
    jobs = ReportBuild(store)
    jobs.poll(identifier, "v1")
    row = jobs.claim(identifier)
    submitted = api.ok("POST", "/game-test/submissions", json={
        "build_id": identifier, "game_name": BODY["name"], "body": BODY, "defer_publication": True,
    })
    binding = {k: submitted[k] for k in ("submission_id", "inputs_hash")}
    complete(api, binding)
    path = "/game-test/publish"
    assert api.request("POST", path, json=binding).status_code == 422
    jobs.update(row, stage="play_tests", submission_id=binding["submission_id"],
                reviewed_hash=binding["inputs_hash"])
    job = store.raw_get(jobs.ref(identifier))
    for override in ({"lease": "lost"}, {"lease_until": 0}, {"read_only": True},
                     {"reviewed_hash": "x"}, {"submission_id": "other"}, {"game_id": "other"}):
        store.raw_put(jobs.ref(identifier), {**job, **override})
        assert api.request("POST", path, json=binding).status_code == 422
    store.raw_put(jobs.ref(identifier), job)
    for override in ({"game_id": "other"}, {"updated_at": "v2"}, {"tombstone": True},
                     {"draft_name": "other"}, {"automatic": True}):
        store.raw_put(header, {**report, **override})
        assert api.request("POST", path, json=binding).status_code == 422
    store.raw_put(header, report)
    result = api.ok("POST", path, json=binding)
    assert store.raw_get(header)["game_id"] == result["game_id"]
    assert jobs.stage(row) == "ready"
    assert api.ok("POST", path, json=binding) == result


@pytest.mark.parametrize("delegated", [False, True])
def test_isolated_small_server_edit_binds_both_versions_and_keeps_tests(api, delegated):
    from game_platform.agent_import import GameUpdate, merge_update
    from game_platform.game_builder import BuildAgent
    from game_platform.game_builder_team import digest
    from game_platform.report_build import ReportBuild

    original = submit(api)
    complete(api, original)
    path = "/game-test/publish"
    identifier = api.ok("POST", path, json=original)["game_id"]
    platform = api.client.app.state.platform
    store = platform._store
    source, _ = merge_update(platform.find_game_by_id(identifier), GameUpdate())
    report_id = "e" * 32
    user = platform.create_user(display_name="Synthetic builder")
    settings = api.client.app.state.bug_report_config
    store.raw_put(store.ref("bug_reports", report_id),
                  {"id": report_id, "status": "open", "updated_at": "v2",
                   "reporter_user_id": user.id, "game_id": identifier})
    jobs = ReportBuild(store)
    if delegated:
        assert jobs.poll(report_id, "v2", delegate_game=True, settings=settings)["stage"] == "failed"
        assert jobs.claim(report_id) is None
        store.put_user(replace(user, trusted_reporter=True))
    jobs.poll(report_id, "v2", delegate_game=delegated, settings=settings)
    row = jobs.claim(report_id)
    revised = source.server_code + "\n// clarified"
    if delegated:
        revised += "a" * 2050
    agent = BuildAgent("builder", "http://127.0.0.1")
    caption = "Choose <one> option."
    tutorial, normalized, _ = agent.prepare_candidate(
        {"package": {"tutorial": {"text": caption}}}, identifier, platform, delegated=delegated)
    assert tutorial.tutorial == normalized["tutorial"]
    assert "&lt;one&gt;" in tutorial.tutorial["html"] and "<one>" not in tutorial.tutorial["html"]
    patch = {"server_code": revised, "description": source.description + "!"}
    if delegated:
        from game_platform.build_policy import BuildError
        with pytest.raises(BuildError, match="local correction"):
            agent.prepare_candidate({"package": patch}, identifier, platform)
    body, _, changed = agent.prepare_candidate({"package": patch}, identifier, platform, delegated=delegated)
    assert changed == set(patch) and body.unit_tests == source.unit_tests
    assert body.translations == source.translations
    submission = api.ok("POST", "/game-test/submissions", json={
        "build_id": report_id, "game_name": body.name, "body": body.model_dump(exclude_none=True),
        "defer_publication": True})
    binding = {key: submission[key] for key in ("submission_id", "inputs_hash")}
    complete(api, binding)
    authorization = dict(stage="play_tests", submission_id=binding["submission_id"],
                         reviewed_hash=binding["inputs_hash"])
    jobs.update(row, **authorization, original_hash="wrong")
    assert api.request("POST", path, json=binding).status_code == 409
    jobs.update(row, **authorization, original_hash=digest(source.model_dump()))
    if delegated:
        store.put_user(replace(user, trusted_reporter=False))
        assert api.request("POST", path, json=binding).status_code == 422
        assert platform.find_game_by_id(identifier).server_code == source.server_code
        store.put_user(replace(user, trusted_reporter=True))
    assert api.ok("POST", path, json=binding)["game_id"] == identifier
    after, _ = merge_update(platform.find_game_by_id(identifier), GameUpdate())
    assert after.server_code == revised and after.description == patch["description"]
    assert after.translations == source.translations
