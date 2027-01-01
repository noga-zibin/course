"""The isolated Build host explicitly releases a tested package after review."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import signal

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
    assert (initial[0]["seed"], finished[0]["seed"]) == (903, 1912)
    assert "seed_ordinal" not in finished[0]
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


def test_sole_action_restart_scout_needs_exact_failure_and_replays_native_events(api, monkeypatch):
    from game_platform import ui_authoring as ui
    from game_platform.agent_import import GameImport, GameSubmission, prepare, publish_new_game

    platform = api.client.app.state.platform
    store = platform._store
    base = GameSubmission.model_validate(BODY)
    game = publish_new_game(platform, base, package=prepare(base, changed_fields=set()))
    target = [game.version, traces._iso(game.updated_at)]
    package = deepcopy(BODY)
    package["declarative_ui"]["ui_code"] = package["declarative_ui"]["ui_code"].replace("{add:1}", "{add:true}")
    package["server_code"] = package["server_code"].replace("move.add!==1", "move.add!==true")
    package["unit_tests"]["move_schema"]["properties"]["add"] = {"type": "boolean"}
    body = GameImport.model_validate({**package, "game_id": game.id, "allowed_player_counts": [2]})
    submission = {"id": "sole-action-fixture", "target_revision": target, "defer_publication": True,
                  "inputs_hash": "fixture-input"}
    traces.record_row(store, {"kind": "server_check", "submission_id": submission["id"], "passed": True})

    def advance(**values):
        return ui.play(store, submission, body, ui.PlayIn(submission_id=submission["id"], **values),
                       target_revision=target)[1]

    # Control the synthetic terminal outcome by authoring seed while using the
    # real engine's move acceptance, renderer, event reducer and replay writes.
    move_result = ui.Play.move_result
    branch_on_second_ply = False

    def fixture_result(runner, seat, move):
        if branch_on_second_ply and runner.progress["ctx"]["move_count"] == 1:
            move = {"add": True}
        result = move_result(runner, seat, move)
        if result["turn"] is None:
            state = runner.progress
            winner = 0 if state["seed"] >= ui.authoring_seed(0, 2) else 1
            result["outcome"]["winner_ids"] = [state["ctx"]["players"][winner]["id"]]
        return result

    monkeypatch.setattr(ui.Play, "move_result", fixture_result)
    scouts = []
    concurrent = []
    duplicate_restart = False

    def scout(body, index, attempt, *, restart_seed=False):
        assert restart_seed
        scouts.append((index, attempt))
        if duplicate_restart:
            concurrent.append(advance(revision=1, restart=True))
        return ui._sole_action_restart_offset(body, index, attempt)

    monkeypatch.setattr(ui, "_policy_worker", scout)
    tap = {"type": "tap", "id": "add"}
    assert advance()["revision"] == 0
    wrong = advance(revision=0, events=[tap] * 3)
    assert wrong["status"] == "restart_required"
    assert wrong["outcome"]["winner_ids"] == ["authoring-seat-1"]

    assert advance(revision=0, restart=True)["stale_revision"]
    assert scouts == []
    branch_on_second_ply = True
    assert ui._sole_action_restart_offset(body, 0, 1) is None
    branch_on_second_ply = False
    restarted = advance(revision=1, restart=True)
    assert scouts == [(0, 1)]
    assert restarted["move_count"] == 0 and restarted["completed"] == []
    assert restarted["restart_seed_selection"] == {
        "reason": "sole_legal_action_assigned_win", "offset": 1,
        "failed_revision": 1, "scenario": 0, "failed_attempt": 0, "seed_ordinal": 2,
    }
    ref = ui.progress_ref(store, submission["id"])
    replay_ref = ref.collection("replay")
    start = json.loads(store.raw_get(replay_ref.document("00000002"))["text"])
    assert len(start) == 1 and start[0]["kind"] == "start"
    assert (start[0]["seed"], start[0]["seed_ordinal"], start[0]["attempt"]) == (ui.authoring_seed(0, 2), 2, 1)
    assert start[0]["restart_seed_selection"] == restarted["restart_seed_selection"]
    assert store.raw_get(ref.collection("restart_seed").document("1"))["status"] == "selected"

    # A following ordinary native restart skips the seed already consumed.
    unselected = advance(revision=2, restart=True)
    assert "restart_seed_selection" not in unselected
    subsequent = json.loads(store.raw_get(replay_ref.document("00000003"))["text"])
    assert (subsequent[0]["seed"], subsequent[0]["seed_ordinal"], subsequent[0]["attempt"]) == (
        ui.authoring_seed(0, 3), 3, 2,
    )
    completed = advance(revision=3, events=[tap] * 3)
    assert completed["scenario"] == 1
    assert completed["completed"][0]["outcome"]["winner_ids"] == ["authoring-seat-0"]
    assert "restart_seed_selection" not in completed
    replay = json.loads(store.raw_get(replay_ref.document("00000004"))["text"])
    assert [row["kind"] for row in replay] == ["event", "move"] * 3 + ["completed", "start"]
    assert replay[-2]["terminal"] is True
    assert replay[-1]["seed"] == ui.authoring_seed(1, 0)
    assert "seed_ordinal" not in replay[-1]

    # Simulate a concurrent request while the sole claimed worker is outside
    # the transaction. Its stock restart wins, so the worker result is stale.
    submission["id"] = "concurrent-restart-fixture"
    traces.record_row(store, {"kind": "server_check", "submission_id": submission["id"], "passed": True})
    assert advance()["revision"] == 0
    assert advance(revision=0, events=[tap] * 3)["status"] == "restart_required"
    duplicate_restart = True
    stale = advance(revision=1, restart=True)
    assert scouts == [(0, 1), (0, 1)]
    assert len(concurrent) == 1 and concurrent[0]["revision"] == 2 and stale["stale_revision"]
    assert "restart_seed_selection" not in concurrent[0] and "restart_seed_selection" not in stale
    ref = ui.progress_ref(store, submission["id"])
    claim = store.raw_get(ref.collection("restart_seed").document("1"))
    assert claim["status"] == "stock" and claim["seed_ordinal"] == 1
    start = json.loads(store.raw_get(ref.collection("replay").document("00000002"))["text"])
    assert len(start) == 1 and start[0]["seed"] == ui.authoring_seed(0, 1)


def test_deferred_edit_rechecks_revision_before_writing_submission_chunks(api, monkeypatch):
    from game_platform.agent_import import GameSubmission, prepare, publish_new_game
    from game_platform.service import ConflictError
    from game_platform.tests.fake_firestore import query_store

    platform = api.client.app.state.platform
    store = platform._store
    body = GameSubmission.model_validate(BODY)
    game = publish_new_game(platform, body, package=prepare(body, changed_fields=set()))
    target = store.get_game(game.id)
    assert target is not None
    peer = query_store(store.namespace, store.client)
    atomic = store.atomic

    def concurrent_edit():
        # Another writer commits after validation, just as recording starts.
        peer.put_game_version(replace(target, updated_at=target.updated_at + timedelta(seconds=1)))
        return atomic()

    monkeypatch.setattr(store, "atomic", concurrent_edit)
    monkeypatch.setattr(store, "raw_put", lambda ref, data: pytest.fail(f"Unexpected write to {ref.path}"))
    with pytest.raises(ConflictError, match="no longer matches"):
        traces.record_submission(
            store, game_name=body.name, body_dict={**BODY, "game_id": game.id},
            defer_publication=True, target_revision=[target.version, traces._iso(target.updated_at)],
        )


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

    path = "/games/" + game["game_id"]
    current = api.ok("GET", path)
    assert current["version"] == game["version"]
    base = {"base_version": current["version"], "base_updated_at": current["updated_at"]}
    for invalid in (
        {"base_version": base["base_version"]},
        {"base_updated_at": base["base_updated_at"]},
        {**base, "base_version": "bad-version"},
        {**base, "base_version": 0},
        {**base, "base_updated_at": "bad-timestamp"},
        {**base, "base_updated_at": "2000-01-01T00:00:00"},
    ):
        assert api.request("POST", stage, json=edit, params=invalid).status_code == 422
    for stale in (
        {**base, "base_version": base["base_version"] + 1},
        {**base, "base_updated_at": "2000-01-01T00:00:00Z"},
    ):
        assert api.request("POST", stage, json=edit, params=stale).status_code == 409

    def stage_candidate(params=None):
        response = api.request("POST", stage, json=edit, params=params)
        assert response.status_code == 201, response.text
        return {key: response.json()[key] for key in ("submission_id", "inputs_hash")}

    submission = "/game-test/submission"

    def require_current(receipt):
        return api.request("GET", submission, params={
            "submission_id": receipt["submission_id"], "require_current_public_base": "true",
        })

    assert require_current(original).status_code == 409
    candidate = stage_candidate()
    params = {"submission_id": candidate["submission_id"]}
    historical = api.request("GET", submission, params=params)
    assert historical.status_code == 200
    assert "X-BuildPlay-Current-Public-Base" not in historical.headers
    readback = historical.json()
    verified = require_current(candidate)
    assert verified.status_code == 200 and verified.json() == readback
    assert verified.headers["X-BuildPlay-Current-Public-Base"] == "verified"
    assert "no-store" in {value.strip() for value in verified.headers["Cache-Control"].split(",")}
    store = api.client.app.state.platform._store
    store.set_game_published(game["game_id"], False)
    assert require_current(candidate).status_code == 409
    assert api.ok("GET", submission, params=params) == readback
    store.set_game_published(game["game_id"], True)
    expected = {**candidate, "game_id": game["game_id"], **base}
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
    assert require_current(candidate).status_code == 409
    assert api.ok("GET", submission, params=params) == readback
    assert api.request("POST", publish, json=candidate).status_code == 409
    assert api.request("POST", stage, json=edit, params=base).status_code == 409
    updated = api.ok("GET", path)
    updated_base = {"base_version": updated["version"], "base_updated_at": updated["updated_at"]}
    candidate = stage_candidate(updated_base)
    readback = api.ok("GET", "/game-test/submission", params={"submission_id": candidate["submission_id"]})
    traces.verify_deferred_edit_readback(readback, **candidate, game_id=game["game_id"], **updated_base)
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


def test_deferred_planner_busy_reports_only_a_category_without_advancing(api, monkeypatch):
    from threading import BoundedSemaphore
    from game_platform import game_builder_javascript

    body = deepcopy(BODY)
    body["declarative_ui"]["ui_code"] += "\nfunction planUiEvents(){return null;}"
    common = {"submission_id": submit(api, body)["submission_id"]}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    before = api.ok("POST", "/game-test/play", json=common)
    monkeypatch.setattr(game_builder_javascript, "_planner_slots", BoundedSemaphore(0))
    preview = api.ok("POST", "/game-test/play", json={**common, "suggest": True})
    assert preview["suggested_events"] == []
    failure = preview["suggestion_failure"]
    assert failure["problem"] == "planUiEvents failed or exceeded its execution limits"
    assert failure["planner_failure"] == "busy"
    assert "replay" not in failure
    assert api.ok("POST", "/game-test/play", json=common) == before


@pytest.mark.parametrize("prefix,code,kind", [
    (0, -signal.SIGSEGV, "SIGSEGV"),
    (0, 2, "exit_2"),
    (2, -signal.SIGTERM, "SIGTERM"),
    (2, 137, "exit_other"),
])
def test_guided_planner_exit_details_are_file_only(api, monkeypatch, prefix, code, kind):
    import subprocess
    import sys

    from game_platform import game_builder_javascript, observability, ui_authoring as ui

    body = deepcopy(BODY)
    body["declarative_ui"]["ui_code"] += "\nfunction planUiEvents(){return null;}"
    common = {"submission_id": submit(api, body)["submission_id"]}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    play = "/game-test/play"
    before = api.ok("POST", play, json=common)
    calls = 0
    logs = []

    def worker(*args):
        nonlocal calls
        assert args[-1] == "--plan"
        calls += 1
        if calls <= prefix:
            return "null"
        raise subprocess.CalledProcessError(code, ["private command"], output=b"private out", stderr=b"private err")

    def capture(event, **fields):
        assert sys.exc_info()[0] is None
        logs.append((event, observability.REQUEST_ID.get(), fields))

    monkeypatch.setattr(game_builder_javascript, "_run_worker", worker)
    monkeypatch.setattr(ui, "log_event", capture)
    preview = api.ok("POST", play, json={**common, "suggest": True})
    assert calls == prefix + 1
    event = "guided_play_partial_preview" if prefix else "guided_play_planner_exit"
    assert logs == [(event, None, {
        "file_only": True, "phase": "presentation", "reason": "worker_exit",
        "event_count": prefix, "exit_kind": kind,
    })]
    if not prefix:
        failure = preview.pop("suggestion_failure")
        assert set(failure) == {"area", "actor", "ply", "seed", "problem", "planner_failure", "view"}
        assert failure["problem"] == "planUiEvents failed or exceeded its execution limits"
        assert failure["planner_failure"] == "worker_exit"
    assert preview == {**before, "suggested_events": [{"type": "tap", "id": "add"}] * prefix}
    assert api.ok("POST", play, json=common) == before


@pytest.mark.parametrize("deferred,phase,reason", [
    (True, "presentation", "worker_os"),
    (True, "replay", "failed"),
    (False, "presentation", "worker_os"),
])
def test_partial_preview_keeps_playable_events_and_logs_only_private_counts(api, monkeypatch, deferred, phase, reason):
    import sys

    from game_platform import observability, ui_authoring as ui
    from game_platform.declarative_ui import PlannerError

    common = {"submission_id": submit(api, deferred=deferred)["submission_id"]}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    play = "/game-test/play"
    before = api.ok("POST", play, json=common)
    logs = []
    calls = 0
    scene_event = ui.scene_event

    def stop_after_two(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 3:
            if phase == "presentation":
                raise PlannerError(OSError("private worker input"))
            return [{"type": "tap", "id": "private-unoffered-target"}]
        return scene_event(*args, **kwargs)

    def capture(event, **fields):
        assert sys.exc_info()[0] is None
        logs.append((event, observability.REQUEST_ID.get(), fields))

    monkeypatch.setattr(ui, "log_event", capture)
    # A normal preview that reaches the scenario boundary is also short.
    assert len(api.ok("POST", play, json={**common, "suggest": True})["suggested_events"]) == 3
    assert not logs
    monkeypatch.setattr(ui, "scene_event", stop_after_two)
    preview = api.ok("POST", play, json={**common, "suggest": True})
    assert calls == 3
    assert preview == {**before, "suggested_events": [{"type": "tap", "id": "add"}] * 2}
    assert api.ok("POST", play, json=common) == before
    expected = {"file_only": True, "phase": phase, "reason": reason, "event_count": 2}
    assert logs == ([("guided_play_partial_preview", None, expected)] if deferred else [])
    applied = api.ok("POST", play, json={
        **common, "revision": before["revision"], "events": preview["suggested_events"],
    })
    assert applied["events_applied"] == 2


def test_initial_win_policy_replays_actual_deferred_ui_events(api, monkeypatch):
    from game_platform import ui_authoring as ui
    from game_platform.agent_import import GameSubmission, prepare, publish_new_game

    package = json.loads((Path(__file__).resolve().parents[1] /
                          "games" / "declarative" / "tictactoe.json").read_text())
    # Vary only the fixture's move selectors. The real rules and scene handle
    # each tap; the mixed selector wins for the assigned actor in either case.
    package["server_code"] += """
function fixtureChoice(state, order) {
  const cell = order.find(index => state.board[index] === -1);
  return cell === undefined ? legal(state)[0] : {cell};
}
game.computerMove = state => fixtureChoice(state, [0, 1, 2]);
game.randomMove = state => fixtureChoice(state, state.turn === 0 ? [3, 4, 8] : [3, 4, 5]);
"""
    package.update(category="abstract-strategy", popularity_score=50)
    body = GameSubmission.model_validate(package)
    platform = api.client.app.state.platform
    game = publish_new_game(platform, body, package=prepare(body, changed_fields=set()))
    candidate = api.ok("POST", f"/game-test/edits/{game.id}",
                       json={"alternative_names": ["Opening policy fixture"]})
    common = {"submission_id": candidate["submission_id"]}
    assert api.ok("POST", "/game-test/server-check", json=common)["passed"]
    play = "/game-test/play"
    store = platform._store
    ref = ui.progress_ref(store, common["submission_id"])
    claims = ref.collection("opening_policy")
    replay = ref.collection("replay")

    monkeypatch.delenv(ui.OPENING_POLICY_OPT_IN, raising=False)
    before = api.ok("POST", play, json={**common, "suggest": True})
    assert before["goal"] == {"type": "win", "player_index": 0}
    assert before["suggested_events"][:2] == [
        {"type": "tap", "id": "cell_0"}, {"type": "tap", "id": "cell_1"},
    ]
    assert store.raw_get(claims.document("0")) is None

    monkeypatch.setenv(ui.OPENING_POLICY_OPT_IN, "1")
    store.set_game_published(game.id, False)
    assert api.ok("POST", play, json={**common, "suggest": True}) == before
    assert store.raw_get(claims.document("0")) is None
    store.set_game_published(game.id, True)
    preview = api.ok("POST", play, json={**common, "suggest": True})
    events = [{"type": "tap", "id": f"cell_{cell}"} for cell in (0, 3, 1, 4, 2)]
    assert preview["suggested_events"] == events
    assert {key: value for key, value in preview.items() if key != "suggested_events"} == {
        key: value for key, value in before.items() if key != "suggested_events"
    }
    claim = store.raw_get(claims.document("0"))
    assert claim["status"] == "hit" and claim["selector"] == 0
    assert claim["binding"]["inputs_hash"] == candidate["inputs_hash"]
    assert claim["binding"]["seed"] == 903
    assert [row["kind"] for row in json.loads(store.raw_get(replay.document("00000000"))["text"])] == ["start"]
    assert store.raw_get(replay.document("00000001")) is None
    assert api.ok("POST", play, json={**common, "suggest": True}) == preview
    assert store.raw_get(claims.document("0")) == claim

    # A native exit cannot invalidate the policy or trigger a second preview.
    import subprocess
    from game_platform.declarative_ui import PlannerError

    attempts = []
    diagnostics = []

    def abort(*args, **kwargs):
        attempts.append(True)
        cause = subprocess.CalledProcessError(-signal.SIGABRT, ["private"], output=b"\t\t\t")
        raise PlannerError(cause) from cause

    with monkeypatch.context() as crashed:
        crashed.setattr(ui, "scene_event", abort)
        crashed.setattr(ui, "log_event", lambda event, **fields: diagnostics.append((event, fields)))
        stopped = api.ok("POST", play, json={**common, "suggest": True})
    assert attempts == [True]
    assert diagnostics == [("guided_play_planner_exit", {
        "file_only": True, "phase": "presentation", "reason": "worker_exit",
        "event_count": 0, "exit_kind": "SIGABRT", "worker_phase": "invocation",
    })]
    assert stopped["suggested_events"] == []
    assert stopped["suggestion_failure"]["planner_failure"] == "worker_exit"
    assert "worker_phase" not in json.dumps(stopped)
    assert api.ok("POST", play, json={**common, "suggest": True}) == preview
    assert store.raw_get(claims.document("0")) == claim

    with monkeypatch.context() as flag_off:
        flag_off.delenv(ui.OPENING_POLICY_OPT_IN)
        assert api.ok("POST", play, json={**common, "suggest": True}) == before
    stale = api.ok("POST", play, json={
        **common, "suggest": True, "revision": 1, "events": events[:1],
    })
    assert stale == {**before, "stale_revision": True}
    target = store.get_game(game.id)
    assert target is not None
    store.put_game_version(replace(target, updated_at=target.updated_at + timedelta(seconds=1)))
    assert api.ok("POST", play, json={**common, "suggest": True}) == before
    store.put_game_version(target)
    assert api.ok("POST", play, json={**common, "suggest": True}) == preview

    submit_events = {**common, "revision": 0, "suggest": True}
    assert api.request("POST", play, json={
        **submit_events, "events": [{"type": "tap", "id": "unknown"}],
    }).status_code == 422
    assert store.raw_get(replay.document("00000001")) is None
    advanced = api.ok("POST", play, json={**common, "revision": 0, "events": events[:1]})
    assert advanced["revision"] == advanced["move_count"] == 1
    request_preview = {**common, "suggest": True}
    assert api.ok("POST", play, json=request_preview)["suggested_events"] == events[1:]
    with monkeypatch.context() as flag_off:
        flag_off.delenv(ui.OPENING_POLICY_OPT_IN)
        stock_advanced = api.ok("POST", play, json=request_preview)
    assert stock_advanced["suggested_events"][0] == {"type": "tap", "id": "cell_1"}

    play_current = ui.play

    def drift_during_play(*args, **kwargs):
        progress, response = play_current(*args, **kwargs)
        assert progress["ctx"]["move_count"] == 1 and progress["initial_win_policy"] == 0
        store.put_game_version(replace(target, updated_at=target.updated_at + timedelta(seconds=1)))
        return progress, response

    with monkeypatch.context() as drift:
        drift.setattr(ui, "play", drift_during_play)
        assert api.ok("POST", play, json=request_preview) == stock_advanced
    store.put_game_version(target)
    assert api.ok("POST", play, json=request_preview)["suggested_events"] == events[1:]
    assert store.raw_get(replay.document("00000002")) is None

    second = api.ok("POST", play, json={**submit_events, "revision": 1, "events": events[1:]})
    assert second["events_applied"] == 4
    assert second["goal"] == {"type": "win", "player_index": 1}
    assert second["scenario"] == 1 and second["revision"] == 2 and second["move_count"] == 0
    assert second["completed"] == [
        {"scenario": 0, "moves": 5, "outcome": {"kind": "win", "winner_ids": ["authoring-seat-0"]}},
    ]
    assert store.raw_get(claims.document("1"))["binding"]["seed"] == 904
    second_events = [{"type": "tap", "id": f"cell_{cell}"} for cell in (3, 0, 4, 1, 8, 2)]
    assert second["suggested_events"] == second_events
    batch = [
        row for revision in (1, 2)
        for row in json.loads(store.raw_get(replay.document(f"{revision:08d}"))["text"])
    ]
    assert [row["event"] for row in batch if row["kind"] == "event"] == events
    moves = [row for row in batch if row["kind"] == "move"]
    assert [(row["seat"], row["seed"], row["source"]) for row in moves] == [
        (ply % 2, 903 + ply, "ui") for ply in range(5)
    ]
    completed, opening = batch[-2:]
    assert completed["terminal"] is True and completed["outcome"] == second["completed"][0]["outcome"]
    assert opening["kind"] == "start" and opening["seed"] == 904

    with monkeypatch.context() as flag_off:
        flag_off.delenv(ui.OPENING_POLICY_OPT_IN)
        stock_second = api.ok("POST", play, json={**common, "suggest": True})
    real_scene_event = ui.scene_event
    rejected = []

    def unrepresentable(ui, message, frame, move, **kwargs):
        if message["move_count"] == 0 and move == {"cell": 3}:
            rejected.append(move)
            raise ValueError("no offered UI action for the selected move")
        return real_scene_event(ui, message, frame, move, **kwargs)

    with monkeypatch.context() as inaccessible:
        inaccessible.setattr(ui, "scene_event", unrepresentable)
        assert api.ok("POST", play, json={**common, "suggest": True}) == stock_second
        assert api.ok("POST", play, json={**common, "suggest": True}) == stock_second
    assert rejected == [{"cell": 3}]
    assert store.raw_get(replay.document("00000003")) is None
    after = api.ok("POST", play, json={**common, "revision": 2, "events": second_events})
    assert after["events_applied"] == 6
    assert after["completed"][1] == {
        "scenario": 1, "moves": 6, "outcome": {"kind": "win", "winner_ids": ["authoring-seat-1"]},
    }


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
