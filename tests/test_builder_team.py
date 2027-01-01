"""Shared Build isolation, replay and publication invariants."""
import json

import pytest

from game_platform import game_builder_team as team


def host(respond):
    return team.BuildTeam(respond, "isolated", [{"role": "user", "text": "original request"}],
                          lambda *a, **kw: None, lambda: None)


@pytest.mark.parametrize(("delegated", "field", "required"), [
    (False, "declarative_ui", False),
    (True, "description", False),
    (True, "declarative_ui", True),
    (True, "server_code", True),
    (True, "allows_join_mid_match", True),
])
def test_trusted_gameplay_revision_requires_locked_mechanic_coverage(monkeypatch, delegated, field, required):
    mechanics = ["Choose a legal action", "Resolve the match"]
    runs = []
    calls = []

    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        assert context["research"] == ({"mechanics": mechanics} if required else {})
        evidence = ["Verified action", "Verified finish"] if required else ["Verified revision"]
        calls.append(instructions)
        return json.dumps({"approved": True, "repair": "none", "findings": [], "evidence": evidence})

    def verify(draft, checklist, cases, *, ui=False):
        assert checklist == mechanics
        assert cases == [{"script": "accepted"}]
        runs.append(ui)
        return {"ok": True, "evidence": [{"case": 1}]}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    draft = {"declarative_ui": {"ui_code": "current"}}
    build.revision = {"delegated": delegated, "changed_fields": [field],
                      "original_hash": "original", "candidate_hash": team.digest(draft)}
    if required:
        with pytest.raises(ValueError, match="lock_revision_mechanics"):
            build.review(draft, {}, revision=True)
        assert not calls and not runs and build.authorized is None
        build.lock({"mechanics": mechanics})
        build.cases = [{"script": "accepted"}]
    evidence = build.review(draft, {}, revision=True)
    assert build.authorized == team.digest(draft)
    assert len(calls) == 1
    assert runs == ([False, True] if required else [])
    if required:
        assert evidence["mechanics"] == mechanics
        assert evidence["cases"] == build.cases
        for mode in ("server", "presentation"):
            assert evidence[mode] == {"ok": True, "evidence": [{"case": 1}]}
        assert evidence["review"] == ["Verified action", "Verified finish"]
    else:
        assert evidence is None


@pytest.mark.parametrize("overlap", [False, True])
def test_long_translation_splits_exact_locales_without_exposing_tools_or_spending_review_slots(overlap):
    from threading import Barrier

    barrier = Barrier(2, timeout=10)
    source = {"metadata": ["word " * 700], "captions": [], "client": []}
    schema = team.record(**{locale: team.TEXT for locale in ("a", "b", "c")})

    def respond(instructions, prompt, **options):
        assert options["paired_specialist"]
        assert not options["tools"] and not options["web_search"] and not options["security_review"]
        data = json.loads(prompt)
        assert data["text"] == source and data["source_language"] == "en"
        assert data["locales"] == options["schema"]["required"]
        barrier.wait()
        return json.dumps({k: k for k in ("abc" if overlap else data["locales"])})

    build = host(respond)
    assert build.translate({}, "en", "Title", schema) is None
    translated = build.translate(source, "en", "Title", schema)
    assert translated == (None if overlap else {"a": "a", "b": "b", "c": "c"})
    assert build.count == 2 and not build.authorized
    build.count = team.MAX_SPECIALISTS - team.MAX_REVIEWS - 2
    assert build.translate(source, "en", "Title", schema) is None
    build.reviews = 2
    remaining = team.MAX_REVIEWS - build.reviews
    build.count = team.MAX_SPECIALISTS - remaining - 3
    assert build.translate(source, "en", "Title", schema) is None
    build.results[True] = ("current", {"ok": True})
    build.pending_tests = "more evidence"
    assert build.translate(source, "en", "Title", schema) is None
    build.pending_tests = ""
    assert build.translate(source, "en", "Title", schema) == translated
    assert build.count == team.MAX_SPECIALISTS - remaining - 1
    assert build.translate(source, "en", "Title", schema) is None


@pytest.mark.parametrize("mode", ["complete", "new_keys", "translation_error", "test_error", "reserved"])
def test_repair_translation_and_evidence_share_a_budget_and_join_before_review(monkeypatch, mode):
    from threading import Barrier

    barrier = Barrier(2, timeout=10)
    source = {"metadata": ["One changed paragraph"], "client": [], "captions": []}
    schema = team.record(es=team.TEXT)
    done = []

    def respond(instructions, prompt, **options):
        assert options["paired_specialist"] and not options["security_review"]
        barrier.wait()
        if options["schema"] == schema:
            assert json.loads(prompt)["text"] == source
            done.append("translation")
            return '{}' if mode == "translation_error" else '{"es":"translated"}'
        assert options["schema"] is team.SUITE
        if mode == "test_error":
            options["advance"]('{"defect":"wrong rule"}')
        assert options["advance"]('{"cases":[{"script":"added"}],"defect":""}') is None
        done.append("tests")
        return "{}"

    build = host(respond)
    build.lock({"mechanics": ["Check result"]})
    build.cases = [{"script": "original"}]
    build.pending_tests = "Verify the repaired result"
    draft = {"declarative_ui": {"ui_code": "render"}}
    args = (source, "en", "Title", schema)
    monkeypatch.setattr(team.checks, "verify", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(team.checks, "diagnose_repair", lambda *a, **kw: None)
    if mode == "reserved":
        build.count = team.MAX_SPECIALISTS - team.MAX_REVIEWS - 2
        build.prepare_repair(draft, *args, batch_key="key")
        assert not done and build.pending_tests
        return
    if mode == "test_error":
        with pytest.raises(ValueError, match="wrong rule"):
            build.prepare_repair(draft, *args, batch_key="key")
        assert done == ["translation"] and build.pending_tests and build.repair_translation is None
        return
    build.prepare_repair(draft, *args, batch_key="key")
    assert sorted(done) == ["tests", "translation"]
    assert not build.pending_tests and build.authorized is None and build.count == 2
    assert build.cases[-1]["script"] == "added" and build.validate(draft, ui=True)["ok"]
    result = build.translate(*args, batch_key="changed" if mode == "new_keys" else "key")
    assert result == ({"es": "translated"} if mode == "complete" else None)
    assert build.translate(*args, batch_key="key") is None


def test_walkthrough_evidence_cannot_follow_a_category_change(monkeypatch):
    build = host(None)
    monkeypatch.setattr(build, "validate", lambda *a, **kw: {})
    original = {"category": "board", "declarative_ui": {"ui_code": "same"}}
    revised = {**original, "category": "cards"}
    validated = build.visual_key(original)
    args = (None, build.rules_key(original), validated, lambda: ([], []))
    for draft in (original, revised):
        with pytest.raises(ValueError, match="Recreate the walkthrough"):
            build.check_candidate(revised, draft, *args)
    build.check_candidate(original, original, *args)


def test_early_rules_audit_runs_once_without_granting_publication():
    def respond(instructions, prompt, **options):
        assert options["security_review"] and options["schema"] is team.RULES_AUDIT
        assert json.loads(prompt)["rules"] == {"server_code": "before", "all_state_public": False}
        return json.dumps({"defect": "The last legal choice ends without settlement."})

    build = host(respond)
    build.lock({"mechanics": [f"Check action {i}" for i in range(12)]})
    original = {"server_code": "before", "all_state_public": False}
    assert not build.audit_creation_rules({**original, "all_state_public": True})
    assert build.audit_creation_rules(original) == "The last legal choice ends without settlement."
    assert not build.audit_creation_rules({**original, "server_code": "after"})
    assert build.count == 1 and build.reviews == 0 and build.authorized is None
    assert build.prior_findings == [{"area": "rules", "issue": "The last legal choice ends without settlement."}]


def test_specialists_cannot_delegate_or_consume_the_review_reserve():
    calls = []

    def consult(instructions, prompt, **options):
        assert instructions.startswith("isolated")
        assert not options["tools"] and not options.get("call_tool")
        assert options["timeout_seconds"] == 300
        calls.append(options["web_search"])
        return '{"answer":"advice"}'

    build = host(consult)
    optional = team.MAX_SPECIALISTS - team.MAX_REVIEWS - 2
    for role in ["research"] + ["client"] * (optional - 1):
        assert build.consult(role, "task", {}) == {"answer": "advice"}
    with pytest.raises(ValueError, match="reserved"):
        build.consult("server", "more", {})
    with pytest.raises(ValueError, match="Unknown"):
        build.consult("publish", "release", {})
    assert calls == [True] + [False] * (optional - 1)
    build.count = team.MAX_SPECIALISTS
    with pytest.raises(ValueError, match="limit"):
        build.specialist("review", "", {}, team.VERDICT)


def test_mechanics_lock_and_validation_cache_track_exact_relevant_inputs(monkeypatch):
    checks = []

    def verify(draft, mechanics, cases, *, ui=False):
        assert mechanics == ["Required choice"]
        checks.append(ui)
        return {"ok": True}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(None)
    plan = {"mechanics": ["Required choice"]}
    build.lock(plan)
    plan["mechanics"].clear()
    with pytest.raises(ValueError, match="locked"):
        build.lock(plan)
    build.cases = [{}]
    draft = {"server_code": "first", "declarative_ui": {"ui_code": "one"}}
    build.validate(draft)
    build.validate(draft, ui=True)
    draft["declarative_ui"]["ui_code"] = "two"
    build.validate(draft)
    build.validate(draft, ui=True)
    draft["server_code"] = "second"
    build.validate(draft)
    build.validate(draft, ui=True)
    assert checks == [False, True, True, False, True]


@pytest.mark.parametrize("outcome", ["reject", "missing", "premature", "final_reject", "compact", "pass"])
def test_two_step_review_requires_scenarios_and_a_final_uncompacted_verdict(monkeypatch, outcome):
    runs = []
    good = json.dumps({"approved": True, "findings": [], "repair": "none", "evidence": ["Observed"]})
    bad = json.dumps({"approved": False, "findings": ["Wrong rule"], "repair": "rules", "evidence": []})

    def review(instructions, prompt, *, advance, **options):
        assert options["security_review"] and not options["tools"]
        assert options["schema"] == team.PRECHECK and "approved" not in team.PRECHECK["properties"]
        assert json.loads(prompt)["completed_scenarios"] == []
        if outcome == "reject":
            rejection = bad.replace("approved", "request_play")
            assert advance(rejection) is None
            return rejection
        if outcome == "pass":
            unclear = {"request_play": False, "repair": "none", "findings": ["Please run scenarios"]}
            assert advance(json.dumps(unclear))[1] == team.PRECHECK
        message, schema = advance(good.replace("approved", "request_play"))
        assert schema == team.VERDICT and "unique-result" in message and build.authorized is None
        if outcome == "premature":
            return good
        if outcome == "compact" and build.reviews == 1:
            raise team.CompactedReview()
        decision = bad if outcome == "final_reject" else good
        assert advance(decision) is None
        return decision

    def finish():
        assert build.authorized is None
        runs.append(build.reviews)
        return [] if outcome == "missing" else [{"outcome": "unique-result"}]

    build = host(review)
    build.lock({"mechanics": ["Choice"]})
    monkeypatch.setattr(build, "validate", lambda *a, **kw: {"ok": True})
    draft = {"rules": "Candidate"}
    if outcome in ("pass", "compact"):
        build.review(draft, {}, finish_play=finish)
        assert build.authorized == team.digest(draft)
    else:
        with pytest.raises(ValueError, match="Wrong rule|Missing completed|Incomplete evidence"):
            build.review(draft, {}, finish_play=finish)
        assert build.authorized is None
    assert runs == ([] if outcome == "reject" else [1, 2] if outcome == "compact" else [1])


def test_large_replay_evidence_reaches_one_uncompacted_reviewer_intact(monkeypatch):
    rows = [{"case": n, "fixture": {"setup_excerpt": "é" * 1800}} for n in range(1, 56)]
    draft = {"rules": "r" * 215_000}
    calls = []

    def review(instructions, prompt, **options):
        assert options["security_review"]
        assert len(prompt.encode()) > team.SPECIALIST_INPUT_BYTES
        data = json.loads(prompt)
        assert data["candidate"] == draft and data["coverage"]["evidence"] == rows
        assert data["cases"] == build.cases
        calls.append(prompt)
        if len(calls) == 1:
            raise team.CompactedReview()
        return json.dumps({"approved": True, "findings": [], "repair": "none", "evidence": ["Verified"]})

    build = host(review)
    build.lock({"mechanics": ["Choice"]})
    build.cases = [{"script": "test script"} for _ in rows]
    monkeypatch.setattr(build, "validate", lambda *a, **kw: {"ok": True, "evidence": rows})
    build.review(draft, {})
    assert len(calls) == 2 and calls[0] == calls[1]
    assert build.authorized == team.digest(draft)


@pytest.mark.parametrize("role,source,trace", [
    ("tests", 220_000, 100_000),
    ("review", 400_000, 500),
    ("review", 380_000, 180_000),
])
def test_review_allowance_is_bounded_and_only_for_host_evidence(role, source, trace):
    build = host(lambda *a, **kw: pytest.fail("oversized request dispatched"))
    context = {"candidate": {"rules": "a" * source}, "coverage": {"evidence": [{"path": "é" * trace}]}}
    with pytest.raises(ValueError, match="input is too large"):
        build.specialist(role, "isolated", context, team.VERDICT)
    assert build.authorized is None and build.count == 0


def test_independent_review_fails_closed_then_binds_repaired_candidate(monkeypatch):
    calls = []

    def review(instructions, prompt, **options):
        assert options["tools"] == [] and not options.get("call_tool")
        evidence = json.loads(prompt)
        assert evidence["player_messages"][0]["text"] == "original request"
        assert "interaction_plan" not in evidence["research"]
        if calls:
            assert evidence["prior_findings"][0]["issue"] == "missing choice"
        assert evidence["completed_scenarios"] == [{"moves": 4}]
        assert evidence["candidate"]["walkthrough"]["steps"][1] == {"move": 2}
        assert evidence["candidate"]["move_schema"] == {"required": ["cell"]}
        assert "unit_tests" not in evidence["candidate"]
        assert evidence["coverage"]["ok"] and options["inputs"] == ["frame"]
        calls.append(evidence["candidate"]["rules"])
        return json.dumps({"approved": True, "repair": "none", "findings": ["missing choice"] if len(calls) == 1 else [],
                           "evidence": ["move observed"]})

    build = host(review)
    build.lock({"mechanics": ["Required choice"], "interaction_plan": "suggestions"})
    monkeypatch.setattr(build, "validate", lambda *a, **kw: {"ok": True})
    build.frames = ([], ["frame"])
    draft = {"rules": "draft", "walkthrough": {"steps": [{"move": 1, "text": "first"}, {"move": 2}]},
             "unit_tests": {"move_schema": {"required": ["cell"]}, "examples": []}}
    play = {"completed": [{"moves": 4}]}
    with pytest.raises(ValueError, match="missing choice"):
        build.review(draft, play)
    with pytest.raises(ValueError, match="missing choice"):
        build.require_repair(draft)
    with pytest.raises(ValueError, match="rejected.*missing choice"):
        build.review(draft, play)
    assert build.authorized is None
    draft["rules"] = "fixed"
    build.review(draft, play)
    assert build.authorized == team.digest(draft)
    draft["description"] = "changed"
    assert build.authorized != team.digest(draft)
    assert build.reviews == 2
    build.reviews = team.MAX_REVIEWS
    with pytest.raises(ValueError, match="limit"):
        build.review(draft, play)
    assert calls == ["draft", "fixed"]


@pytest.mark.parametrize("ui_error", [False, True])
def test_review_can_require_more_tests_without_replacing_accepted_cases(monkeypatch, ui_error):
    original, extra = {"script": "accepted"}, {"script": "new"}
    runs = []

    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        if options["schema"] is team.SUITE:
            assert context["existing_cases"] == [original]
            assert context["presentation"] == {"ui_code": "render"}
            assert team.agent_text("team/ui-evidence") in instructions
            advance = options["advance"]
            _, schema = advance(json.dumps({"cases": [{"script": "mistake"}], "defect": ""}))
            assert schema is team.FIX_CASE
            assert advance(json.dumps({"replacement": extra, "defect": "",
                                       "missing_evidence": "check control state"})) is None
            return "{}"
        passed = context["cases"] == [original, extra]
        if passed:
            assert context["prior_findings"][-1]["tester_uncertainties"] == ["check control state"]
        return json.dumps({"approved": passed, "repair": "none" if passed else "tests",
                           "findings": [] if passed else ["test the boundary"], "evidence": ["checked"]})

    def verify(draft, mechanics, cases, *, ui=False):
        assert cases[0] == original
        runs.append((ui, len(cases)))
        if ui == ui_error and cases[-1]["script"] == "mistake":
            return {"ok": False, "case": 2}
        return {"ok": True}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    build.cases = [original]
    draft = {"declarative_ui": {"ui_code": "render", "assets": {"large": "image"}}}
    build.review(draft, {})
    assert build.authorized == team.digest(draft)
    assert runs == [(True, 1), (False, 2)] + [(True, 2)] * ui_error + [(False, 2), (True, 2)]
    assert build.reviews == 2 and build.repairs == 1


@pytest.mark.parametrize("extra", [[], [{"script": "boundary"}]])
def test_initial_tester_audits_real_results_and_can_only_append(monkeypatch, extra):
    base = [{"script": "original"}]
    runs = []

    def respond(instructions, prompt, **options):
        advance = options["advance"]
        ask, schema = advance(json.dumps({"cases": base, "defect": ""}))
        assert schema is team.SUITE and "actual evidence" in ask
        budget = team.checks.MAX_CASES - len(base)
        assert ask.startswith(team.agent_text("team/audit-suite", remaining=budget))
        assert advance(json.dumps({"cases": extra, "defect": ""})) is None
        return "{}"

    def verify(draft, mechanics, cases, **options):
        runs.append(cases)
        return {"ok": True, "evidence": ["actual evidence"]}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    assert build.validate({})["ok"]
    assert build.cases == base + extra
    assert runs == ([base, base + extra] if extra else [base])


def test_combined_review_requests_tests_against_the_corrected_rules(monkeypatch):
    def respond(instructions, prompt, **options):
        return json.dumps({"approved": False, "findings": ["incorrect scoring"], "repair": "rules",
                           "evidence": ["observed"], "additional_tests": "assert final points"})

    requests = []
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    build.cases = [{}]
    monkeypatch.setattr(team.checks, "verify", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(build, "_write_tests", lambda draft, additions:
                        requests.append((draft["server_code"], additions)))
    draft = {"server_code": "original", "declarative_ui": {}}
    with pytest.raises(ValueError, match="incorrect scoring"):
        build.review(draft, {})
    assert build.repair_request == ("rules", "incorrect scoring")
    assert not requests and build.authorized is None
    draft["server_code"] = "fixed"
    build.validate(draft)
    assert not requests
    build.validate(draft, ui=True)
    assert requests == [("fixed", "incorrect scoring assert final points")]


@pytest.mark.parametrize("paired", [True, False])
@pytest.mark.parametrize("rejected", [set(), {3}])
def test_retained_ui_regression_blocks_supplemental_work_before_dispatch(monkeypatch, paired, rejected):
    build = host(lambda *a, **kw: pytest.fail("A tester cannot repair a retained case"))
    build.lock({"mechanics": ["Keep the earlier result visible"]})
    cases = [{"script": str(n)} for n in (1, 2, 3)]
    build.cases = list(cases)
    build.invalid_fixtures = rejected
    build.pending_tests = "Also verify the next turn"
    draft = {"declarative_ui": {"ui_code": "changed"}}

    def probe(candidate, mechanics, ordered, first, *, ui):
        assert candidate == draft and ui
        assert first == 1 + len(rejected)
        assert ordered[first-1] == cases[0] and len(ordered) == 3
        return {"ok": False, "case": first, "error": "label missing"}

    monkeypatch.setattr(team.checks, "diagnose_repair", probe)
    with pytest.raises(ValueError, match=r"Retained UI case 1 failed.*read_mechanic_case\(1\).*label missing"):
        if paired:
            build.prepare_repair(draft, {"client": ["new"]}, "en", "Title", team.record(es=team.TEXT),
                                 batch_key="key")
        else:
            build.validate(draft, ui=True)
    assert build.pending_tests and build.count == 0 and build.cases == cases
    assert not build.results and build.authorized is None and build.invalid_fixtures == rejected


def test_supplemental_tester_can_route_missing_projection_back_to_rules(monkeypatch):
    monkeypatch.setattr(team.checks, "diagnose_repair", lambda *a, **kw: None)
    def respond(instructions, prompt, **options):
        assert json.loads(prompt)["review"] == "Verify last result after reset"
        options["advance"](json.dumps({"defect": "The viewer lacks the last result."}))

    build = host(respond)
    build.lock({"mechanics": ["Public history"]})
    build.cases = [{"kind": "positive", "script": "original", "mechanic": 1}]
    build.pending_tests = "Verify last result after reset"
    draft = {"server_code": "original", "declarative_ui": {"ui_code": "updated"}}
    with pytest.raises(ValueError, match="lacks the last result"):
        build.validate(draft, ui=True)
    assert build.repair_request[0] == "rules" and "lacks the last result" in build.repair_request[1]
    assert build.pending_tests == "Verify last result after reset"
    assert build.cases[0]["script"] == "original" and build.authorized is None


def test_preview_warns_about_grid_indices_used_as_screen_coordinates():
    from game_platform.game_builder_preview import grid_warnings

    spec = {"boards": [{"id": "surface", "kind": "grid", "columns": 3, "rows": 3,
                        "width": 300, "height": 300}]}
    def points(scale):
        return [{"board": "surface", "position": {"x": x * scale, "y": x * scale}} for x in range(3)]

    assert len(grid_warnings(spec, points(1), points(1))) == 2
    assert not grid_warnings(spec, points(100), [])


def test_guided_retry_finds_legal_continuation_without_changing_recorded_position():
    from game_platform.ui_authoring import winning_continuation

    class Trial:
        current = {"winner": 1}
        progress = {"attempt": 1, "seed": 49, "result": {"turn": ["a"], "state": {}},
                    "ctx": {"players": [{"id": "a"}, {"id": "b"}], "move_count": 0}}

        def __init__(self):
            self.logic = self

        def has(self, callback):
            return True

        def seat(self):
            return 0

        def call(self, callback, state, player, *, ctx, seed):
            return {"choice": seed == 49 + 7919}

        def apply_move(self, seat, move):
            winner = "b" if move["choice"] else "a"
            self.progress["ctx"]["move_count"] += 1
            self.progress["result"] = {"turn": None, "outcome": {"kind": "win", "winner_ids": [winner]}}

    trial = Trial()
    initial = json.loads(json.dumps(trial.progress))
    assert winning_continuation(trial) == {0: {"choice": True}}
    assert trial.progress == initial
    class LongTrial(Trial):
        def apply_move(self, seat, move):
            if self.progress["ctx"]["move_count"] == 99:
                return super().apply_move(seat, move)
            self.progress["ctx"]["move_count"] += 1

        def call(self, callback, state, player, *, ctx, seed):
            return {"choice": seed == 49 + 99 + 7919}

    long_trial = LongTrial()
    assert winning_continuation(long_trial) == {}
    assert winning_continuation(long_trial, policy_only=True) == {"retry_policy": 1}
    assert long_trial.progress == initial
    trial.progress["attempt"] = 0
    assert winning_continuation(trial) == {}


@pytest.mark.parametrize("policy,expected", [(0, 0), (5, 5), (True, None), (6, None), (-1, None)])
def test_retry_worker_uses_current_failed_scenario_and_only_returns_a_policy(monkeypatch, policy, expected):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from game_platform import ui_authoring as ui

    row = {"revision": 2, "failure": "wrong winner", "ctx": {"move_count": 100},
           "attempt": 4, "index": 0}
    store = SimpleNamespace(atomic=nullcontext, raw_get=lambda ref: {"chunks": 1})
    body = SimpleNamespace(server_code="code", unit_tests={"cases": []}, allowed_player_counts=[2],
                           all_state_public=True, declarative_ui={}, private="excluded")
    monkeypatch.setattr(ui.traces, "_read_chunks", lambda *args: json.dumps(row))
    calls = []

    def simulate(command, **options):
        assert command[-1] == "--retry-policy" and options["timeout"] == 25
        data = json.loads(options["input"])
        assert "private" not in data["body"] and data["attempt"] == 5
        calls.append(command)
        return SimpleNamespace(stdout=json.dumps({"retry_policy": policy, "game_id": "ignored"}))

    monkeypatch.setattr(ui.subprocess, "run", simulate)
    assert ui._long_retry_policy(store, "ref", body, 1) is None
    assert ui._long_retry_policy(store, "ref", body, 2) == expected
    row["failure"] = None
    assert ui._long_retry_policy(store, "ref", body, 2) is None
    assert len(calls) == 1


@pytest.mark.parametrize("prefix", [0, 4])
def test_independent_case_repairs_keep_progress_across_multiple_failures(monkeypatch, prefix):
    runs = []

    def respond(instructions, prompt, **options):
        assert [tool["name"] for tool in options["tools"]] == ["explore_position"]
        advance = options["advance"]
        initial = [{"script": "ready"}] * prefix + [{"script": "broken"}] * 3
        result = advance(json.dumps({"cases": initial, "defect": ""}))
        for n in range(3):
            assert result[1] is team.FIX_CASE
            result = advance(json.dumps({"replacement": {"script": str(n)}, "defect": ""}))
        assert result[1] is team.SUITE
        assert advance('{"cases": [], "defect": ""}') is None
        return "{}"

    def verify(draft, mechanics, cases, *, first=1, **options):
        runs.append(first)
        for index, case in enumerate(cases[first-1:], first):
            if case["script"] == "broken":
                return {"ok": False, "case": index}
        return {"ok": True} if first == 1 else None

    monkeypatch.setattr(team.checks, "verify", verify)
    monkeypatch.setattr(team.checks, "diagnose_repair",
                        lambda d, m, c, first, **kw: verify(d, m, c, first=first))
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    build.validate({})
    assert build.count == 1
    assert [case["script"] for case in build.cases] == ["ready"] * prefix + ["0", "1", "2"]
    assert runs == ([1, 5, 6, 7, 1] if prefix else [1, 1, 1, 1])


def test_missing_evidence_uses_one_repair_and_a_fresh_tester_on_the_same_draft(monkeypatch):
    contexts = []

    def respond(instructions, prompt, **options):
        contexts.append(json.loads(prompt))
        advance = options["advance"]
        if len(contexts) == 1:
            advance('{"cases": [], "defect": "", "missing_evidence": "rare finish"}')
        assert "rare finish" in contexts[-1]["earlier_diagnostic"]
        advance('{"cases": [{"script": "verified"}], "defect": "", "missing_evidence": ""}')
        advance('{"cases": [], "defect": "", "missing_evidence": ""}')
        return "{}"

    monkeypatch.setattr(team.checks, "verify", lambda *args, **options: {"ok": True})
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    assert build.validate({"server_code": "unchanged"})["ok"]
    assert contexts[0]["rules"] == contexts[1]["rules"] == {"server_code": "unchanged"}
    assert build.repairs == 1 and build.count == 2
    build.cases = []
    build.count = team.MAX_SPECIALISTS - team.MAX_REVIEWS - 1
    contexts.clear()
    with pytest.raises(ValueError, match="rare finish"):
        build.validate({"server_code": "unchanged"})
    assert len(contexts) == 1 and build.count == team.MAX_SPECIALISTS - team.MAX_REVIEWS


def test_verified_short_suite_retains_tester_questions_for_independent_review(monkeypatch):
    seen = []

    def respond(instructions, prompt, **options):
        if options["security_review"]:
            issues = json.loads(prompt)["prior_findings"][-1]["tester_uncertainties"]
            assert issues == ["Check schema boundary", "Check terminal boundary"]
            return json.dumps({"approved": False, "repair": "rules", "findings": ["unverified result"]})
        advance = options["advance"]
        assert advance(json.dumps({"cases": [{"script": "replay"}], "defect": "",
                                   "missing_evidence": "Check schema boundary"}))[1] == team.SUITE
        assert advance(json.dumps({"cases": [], "defect": "",
                                   "missing_evidence": "Check terminal boundary"})) is None
        return "{}"

    def verify(draft, mechanics, cases, *, ui=False):
        seen.append((ui, cases))
        return {"ok": True}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    draft = {"declarative_ui": {}}
    build.validate(draft)
    with pytest.raises(ValueError, match="unverified result"):
        build.review(draft, {})
    assert seen == [(False, [{"script": "replay"}]), (True, [{"script": "replay"}])]
    assert build.authorized is None


def test_only_host_rehearsal_can_supply_a_probe_position(monkeypatch):
    draft = {"server_code": "first"}
    turn = {"ctx": {"move_count": 1}, "before": {"state": {"value": 42}}}
    attempts = []

    def respond(instructions, prompt, **options):
        probe = options["call_tool"]
        request = {"seed": 21, "players": 2, "start_ply": 1, "script": "return start.ply;"}
        for change in ({"seed": 66}, {"players": 3}, {"start_ply": 2}, {"seeds": 2}):
            assert "error" in probe("explore_position", {**request, **change})
        assert probe("explore_position", {**request, "checkpoint": {"state": "fake"}}) == {"sample": "1"}
        draft["server_code"] = "second"
        assert "error" in probe("explore_position", request)
        options["advance"]('{"defect": "stop here"}')

    def explore(draft, **kwargs):
        attempts.append(kwargs["checkpoint"])
        return {"sample": "1"}

    monkeypatch.setattr(team.checks, "explore_position", explore)
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    build.example = {"seed": 21, "players": 2}
    build.rehearsal = (build.rules_key(draft), [{}, turn])
    with pytest.raises(ValueError, match="stop here"):
        build.validate(draft)
    assert attempts == [{"ctx": turn["ctx"], "result": turn["before"]}]


def test_replay_helper_freezes_indices_and_requests_real_moves():
    replay = {"seed": 66, "players": 2, "move_indices": [1, 0]}
    example = {"replays": [replay]}
    case = {"seed": 66, "players": 2, "script": """
        const {before,move,after}=yield* replayTo();
        return before.ply===1 && move.id===3 && after.ply===2;
    """}
    bound = team.bind_replay(case, example)
    replay["move_indices"].reverse()
    assert team.bind_replay(bound, example) == bound
    step = team.checks._generator(bound["script"])
    assert step({"ply": 0, "moves": [{"id": 1}, {"id": 2}]}) == [False, {"move": {"id": 2}}]
    assert step({"ply": 1, "moves": [{"id": 3}]}) == [False, {"move": {"id": 3}}]
    assert step({"ply": 2}) == [True, True]
    for override in ({"players": 3}, {"seed": 67}):
        with pytest.raises(ValueError, match="exact player count"):
            team.bind_replay({**case, **override}, example)
    replay["move_indices"] = ["invalid"]
    with pytest.raises(ValueError, match="move_indices"):
        team.bind_replay(case, example)


def test_revision_requires_a_fresh_review_of_the_original_and_the_exact_change():
    original = {"declarative_ui": {}, "server_code": "function allowed(n) { return n > 10; }",
                "rules": "At least ten.", "description": "A gme."}
    changed = {**original, "server_code": original["server_code"].replace(">", ">="), "description": "A game."}
    requests = []

    def review(instructions, prompt, **options):
        assert options["security_review"] and not options["tools"]
        data = json.loads(prompt)
        assert data["comparison"]["original_server_code"] == original["server_code"]
        assert data["comparison"]["original_description"] == original["description"]
        assert data["candidate"]["server_code"] == changed["server_code"]
        requests.append(data)
        if len(requests) == 1:
            raise team.CompactedReview()
        return json.dumps({"approved": True, "repair": "none", "findings": [],
                           "evidence": ["Boundary is now inclusive as documented."]})

    build = host(review)
    build.set_revision(original, changed)
    with pytest.raises(ValueError, match="exact candidate"):
        build.review(original, {}, revision=True)
    build.review(changed, {}, revision=True)
    assert len(requests) == 2 and requests[0] == requests[1]
    assert build.authorized == team.digest(changed)
    assert build.revision["original_hash"] == team.digest(original)


def test_trusted_rules_revision_still_requires_independent_review_and_preserves_identity(monkeypatch):
    original = {"game_id": "one", "declarative_ui": {"ui_code": "render"}, "server_code": "original",
                "unit_tests": {"cases": ["old"]}, "rules": "old"}
    revised = {**original, "server_code": "new rules", "rules": "more than a local correction " * 10,
               "unit_tests": {"cases": ["old", "new"]}}
    mechanics = ["Resolve the revised scoring boundary"]

    calls = []
    def verify(draft, mechanics, cases, *, ui=False):
        calls.append(ui)
        return {"ok": True, "evidence": [{"case": 1, "ui_path": ["confirmed"]}]}

    monkeypatch.setattr(team.checks, "verify", verify)
    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        if options["schema"] is team.SUITE:
            assert context["original_rules"] == "old"
            assert context["rules"]["rules"] == revised["rules"]
            assert context["plan"]["mechanics"] == mechanics
            assert team.agent_text("team/revision") in instructions and context["player_messages"]
            advance = options["advance"]
            _, schema = advance(json.dumps({"cases": [{"script": "boundary"}], "defect": ""}))
            assert schema is team.SUITE
            assert advance(json.dumps({"cases": [], "defect": ""})) is None
            return "{}"
        assert context["coverage"]["evidence"][0]["ui_path"] == ["confirmed"]
        assert context["cases"] == [{"script": "boundary"}]
        assert team.agent_text("team/trusted-change") in instructions
        assert team.agent_text("team/limited-change") not in instructions
        assert options["security_review"] and not options["tools"]
        data = json.loads(prompt)["comparison"]
        assert data["rules_contract"]["unit_tests"] == {
            "original": original["unit_tests"], "candidate": revised["unit_tests"]}
        return json.dumps({"approved": False, "repair": "rules", "findings": ["Unrelated change"]})

    build = host(respond)
    with pytest.raises(ValueError, match="original identity"):
        build.set_revision(original, revised)
    with pytest.raises(ValueError, match="original identity"):
        build.set_revision(original, dict(revised, game_id="other"), delegated=True)
    build.set_revision(original, revised, delegated=True)
    build.lock({"mechanics": mechanics})
    with pytest.raises(ValueError, match="Unrelated change"):
        build.review(revised, {}, revision=True)
    assert calls == [False, True]
    assert build.authorized is None


def test_trusted_revision_tester_can_correct_a_board_path_before_locking_cases(monkeypatch):
    mechanics = ["Confirm a legal action on the revised board"]
    draft = {"declarative_ui": {"ui_code": "revised renderer", "assets": {"icon": "fixture"}}}
    implicit = {"script": "play the server move"}
    explicit = {"script": "play the move using explicit board events"}
    runs = []

    def verify(inputs, checklist, cases, *, ui=False):
        assert checklist == mechanics
        runs.append((ui, cases[0]))
        if ui and cases == [implicit]:
            return {"ok": False, "case": 1, "error": "This move requires explicit UI events."}
        return {"ok": True, "evidence": []}

    def respond(instructions, prompt, **options):
        assert json.loads(prompt)["presentation"] == {"ui_code": "revised renderer"}
        assert team.agent_text("team/ui-evidence") in instructions
        advance = options["advance"]
        detail, schema = advance(json.dumps({"cases": [implicit], "defect": ""}))
        assert "requires explicit UI events" in detail
        assert schema is team.FIX_CASE
        _, schema = advance(json.dumps({"replacement": explicit, "defect": ""}))
        assert schema is team.SUITE
        assert advance(json.dumps({"cases": [], "defect": ""})) is None
        return "{}"

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.revision = {"delegated": True, "changed_fields": ["declarative_ui"]}
    build.lock({"mechanics": mechanics})

    build.validate(draft)
    build.validate(draft, ui=True)

    assert build.cases == [explicit]
    assert runs == [(False, implicit), (True, implicit), (False, explicit), (True, explicit)]


@pytest.mark.parametrize("delegated", [False, True])
def test_revision_reviewer_sees_existing_practice_bindings(delegated):
    steps = [{"text": "Opening", "move": None}, {"move": {}, "text": "Start"},
             {"move": {"to": 2}, "text": "Choose"}, {"move": {"to": 3}, "text": "Continue"},
             {"move": {"to": 4}}, {"move": {"to": 5}, "text": "Finish"}]
    original = {"declarative_ui": {}, "allowed_player_counts": [2, 3], "walkthrough": {"steps": steps},
                "interactive_tutorial": {"examples": [5, 1, 2, 3]}}
    revised = {**original, "walkthrough": {"player_count": 3, "seed": 7, "steps": [
        steps[1], {"text": "Aside"}, {"move": {"to": 1}, "text": "Choose"},
        {**steps[3], "text": "Advance"}, steps[4], steps[5]]}}

    def review(instructions, prompt, **options):
        assert "practice_impact" in instructions
        data = json.loads(prompt)
        assert data["comparison"]["original_walkthrough"] == original["walkthrough"]
        assert data["candidate"]["walkthrough"] == revised["walkthrough"]
        assert data["comparison"]["practice_impact"] == {
            "original_examples": [5, 1, 2, 3], "player_count_changed": True, "seed_changed": True,
            "prior_moves_changed": [5, 3], "move_changed": [2], "caption_changed": [3],
            "missing_move": [], "missing_caption": [],
        }
        return json.dumps({"approved": True, "repair": "none", "findings": [],
                           "evidence": ["The requested practice changes are consistent."]})

    build = host(review)
    build.set_revision(original, revised, delegated=delegated)
    build.review(revised, {}, revision=True)
    assert build.authorized == team.digest(revised)


def test_practice_impact_counts_silent_moves_and_reports_lost_examples():
    steps = [{"move": {"to": n}, "text": "Play"} for n in range(1, 6)]
    before = {"walkthrough": {"steps": steps}, "allowed_player_counts": [3, 2],
              "interactive_tutorial": {"examples": [4, 5]}}
    after = {"walkthrough": {"player_count": 2, "steps": [
        {"move": {"to": 0}}, *steps[1:3], {"move": {"to": 4}}]}}
    impact = team.practice_impact(before, after)
    assert impact is not None
    assert not impact["player_count_changed"]
    assert impact["prior_moves_changed"] == [4, 5]
    assert impact["move_changed"] == []
    assert impact["missing_caption"] == [4]
    assert impact["missing_move"] == [5]


def test_revision_tracks_fallback_examples_only_for_an_existing_walkthrough_without_a_lesson():
    steps = [{"move": {"to": n}, "text": "Play"} for n in range(1, 8)]
    original = {"declarative_ui": {}, "walkthrough": {"steps": [{"text": "Goal"}, *steps]}}
    revised = {**original, "walkthrough": {"steps": [
        {"move": s["move"]} if i < 4 else s for i, s in enumerate(steps)]}}
    build = host(None)
    build.set_revision(original, revised)
    assert build.revision is not None
    impact = build.revision["practice_impact"]
    assert impact["original_examples"] == [1, 2, 3]
    assert impact["candidate_fallback_examples"] == [5, 6]
    assert impact["missing_caption"] == [1, 2, 3]

    single = {**original, "allowed_player_counts": [1, 2]}
    build.set_revision(single, {**single, "allowed_player_counts": [2]}, delegated=True)
    assert build.revision is not None
    assert build.revision["practice_impact"]["player_count_changed"]

    build.set_revision({"declarative_ui": {}}, original)
    assert build.revision is not None
    assert "practice_impact" not in build.revision
    build.set_revision(original, {**original, "declarative_ui": {"v": 2}})
    assert build.revision is not None
    assert "practice_impact" not in build.revision
    lesson = {"examples": []}
    build.set_revision(dict(original, interactive_tutorial=lesson), dict(revised, interactive_tutorial=lesson))
    assert build.revision is not None
    assert "practice_impact" not in build.revision


def test_revision_shows_changed_artwork_even_outside_sampled_frames():
    svg = {"media_type": "image/svg+xml", "uri": "data:image/svg+xml;base64,PHN2Zy8+"}
    png = {"media_type": "image/png", "uri": "data:image/png;base64,iVBORw0KGgo="}
    original = {"declarative_ui": {"assets": {"remove": svg, "replace": png, "keep": png}}}
    candidate = {"declarative_ui": {"assets": {"new": png, "replace": svg, "keep": png}}}

    def review(_instructions, prompt, **options):
        assert json.loads(prompt)["comparison"]["changed_artwork"] == {
            "new": {"before": None, "after": {"image_number": 1}},
            "remove": {"before": {"svg": "<svg/>"}, "after": None},
            "replace": {"before": {"image_number": 2}, "after": {"svg": "<svg/>"}},
        }
        assert options["inputs"] == [{"type": "image", "url": png["uri"]}] * 2
        return json.dumps({"approved": False, "repair": "presentation", "findings": ["Missing symbol"]})

    build = host(review)
    build.set_revision(original, candidate)
    with pytest.raises(ValueError, match="Missing symbol"):
        build.review(candidate, {}, revision=True)
    assert build.authorized is None
    candidate["declarative_ui"]["assets"]["new"] = {**png, "uri": "https://example.invalid/"}
    with pytest.raises(ValueError, match="inline game image"):
        build.set_revision(original, candidate)
    assert build.revision is None


def test_compacted_reviews_cannot_authorize_even_after_all_retries():
    def review(*args, **options):
        raise team.CompactedReview()

    build = host(review)
    original = {"declarative_ui": {}, "rules": "One"}
    changed = {**original, "rules": "One."}
    build.set_revision(original, changed)
    with pytest.raises(ValueError, match="fresh context"):
        build.review(changed, {}, revision=True)
    assert build.authorized is None and build.count == team.MAX_REVIEWS


def test_fresh_tester_repairs_the_stalled_case_then_reruns_the_whole_suite(monkeypatch):
    attempts = []

    def verify(draft, mechanics, cases, **options):
        attempts.append([case["script"] for case in cases])
        return {"ok": cases[1]["script"] == "fixed", "case": 2, "error": "assertion"}

    def respond(instructions, prompt, **options):
        advance = options["advance"]
        if not attempts:
            advance(json.dumps({"cases": [{"script": "accepted"}, {"script": "broken"}], "defect": ""}))
            for _ in range(2):
                advance('{"replacement":{"script":"broken"},"defect":""}')
            pytest.fail("Expected a fresh tester after repeated failures")
        assert options["schema"] == team.FIX_CASE
        assert json.loads(prompt)["failing_case"] == {"script": "broken"}
        assert advance('{"replacement":{"script":"fixed"},"defect":""}')[1] == team.SUITE
        assert advance('{"cases":[],"defect":""}') is None
        return "{}"

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": ["A decision"]})
    assert build.validate({})["ok"]
    assert build.count == 2
    assert attempts == [["accepted", "broken"]] * 3 + [["accepted", "fixed"]]


def test_contradictory_approval_requires_reviewer_clarification_and_can_still_fail():
    def review(_instructions, _prompt, **options):
        assert options["security_review"] and not options["web_search"]
        clarify = options["advance"]
        answer = {"approved": True, "findings": ["Unclear rule"], "repair": "none",
                  "additional_tests": "", "evidence": ["One result"]}
        assert clarify(json.dumps(answer))[1] == team.VERDICT
        answer.update(approved=False, repair="rules", findings=["Wrong objective"])
        assert clarify(json.dumps(answer)) is None
        return json.dumps(answer)

    build = host(review)
    original = {"declarative_ui": {}, "rules": "One"}
    changed = {**original, "rules": "Two"}
    build.set_revision(original, changed)
    with pytest.raises(ValueError, match="Wrong objective"):
        build.review(changed, {}, revision=True)
    assert build.authorized is None
    assert build.reviews == 1


@pytest.mark.parametrize("flag", [1, 2])
def test_only_actual_reviewed_fixtures_can_be_replaced(monkeypatch, flag):
    opening = {"mechanic": 1, "kind": "positive", "script": "accepted"}
    invalid = {"mechanic": 1, "kind": "edge", "script": "bad setup"}
    extra = {"mechanic": 1, "kind": "edge", "script": "conserving setup"}
    expected = [opening, extra] if flag == 2 else [opening, invalid, extra]
    runs = []

    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        if options["schema"] is team.SUITE:
            assert context["existing_cases"] == expected[:-1]
            if flag == 2:
                assert context["invalid_setups"] == [invalid]
                wrong = {**extra, "mechanic": 2}
                correction = options["advance"](json.dumps({"cases": [wrong], "defect": ""}))
                assert "same mechanic" in correction[0]
            assert options["advance"](json.dumps({"cases": [extra], "defect": ""})) is None
            return "{}"
        passed = context["cases"] == expected
        return json.dumps({"approved": passed, "repair": "none" if passed else "tests",
                           "findings": [] if passed else ["Check the setup"], "evidence": ["checked"],
                           "invalid_fixtures": [] if passed else [flag]})

    def verify(draft, mechanics, cases, *, ui=False):
        runs.append((ui, cases))
        return {"ok": True, "evidence": [{"case": 1}, {"case": 2, "fixture": {"ply": 2}}]}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    build.cases = [opening, invalid]
    draft = {"declarative_ui": {}}
    build.review(draft, {})
    assert runs == [(True, [opening, invalid]), (False, expected), (True, expected)]
    assert build.cases == expected and build.authorized == team.digest(draft)


def test_shared_fixture_correction_is_scoped_replayed_and_reviewed(monkeypatch):
    cases = [{"script": f"setup {i}; check {i}", "kind": "edge", "mechanic": 1, "seed": i}
             for i in range(4)]
    expected = [cases[0], cases[2], *[{**cases[i], "script": f"fixed {i}; check {i}"} for i in (1, 3)]]
    runs = []

    def respond(instructions, prompt, **options):
        data = json.loads(prompt)
        if options["schema"] is team.REPAIR_SETUPS:
            assert data["invalid_setups"] == cases[1::2]
            with pytest.raises(ValueError, match="unique"):
                team.patch_setups(data["invalid_setups"], [{"setups": [1], "find": "1", "replace": "0"}])
            for targets, find, error in [([1, 1], "setup", "once"), ([3], "setup", "index"),
                                         ([2, 1], "setup", None)]:
                response = options["advance"](json.dumps({
                    "patches": [{"setups": targets, "find": find, "replace": "fixed"}],
                    "cases": [], "defect": ""}))
                if error:
                    assert error in response[0] and response[1] is team.REPAIR_SETUPS
                else:
                    assert response is None
            return "{}"
        approved = data["cases"] == expected
        if approved:
            assert data["prior_findings"][-1]["invalid_setups"] == cases[1::2]
        return json.dumps({"approved": approved, "repair": "none" if approved else "tests",
                           "findings": [] if approved else ["Fix stale setup"], "evidence": ["checked"],
                           "invalid_fixtures": [] if approved else [2, 4]})

    def verify(draft, mechanics, suite, *, ui=False):
        runs.append((ui, suite))
        return {"ok": True, "evidence": [{"case": i, "fixture": {}} for i in (2, 4)]}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    build.cases = cases
    draft = {"declarative_ui": {"strings": {}}}
    build.review(draft, {})
    assert runs == [(True, cases), (False, expected), (True, expected)]
    assert build.authorized == team.digest(draft)


@pytest.mark.parametrize("after_suite", [False, True])
def test_interrupted_tester_resumes_the_same_rules_and_preserves_an_audit(monkeypatch, after_suite):
    calls = []
    base = [{"script": "accepted"}]

    def respond(_instructions, prompt, **options):
        data = json.loads(prompt)
        assert data["rules"]["server_code"] == "unchanged"
        assert options["timeout_seconds"] == team.TESTER_SECONDS
        advance = options["advance"]
        calls.append(data)
        if len(calls) == 1:
            if after_suite:
                assert advance(json.dumps({"cases": base, "defect": ""}))[1] == team.SUITE
            raise team.TransientBuildError("interrupted")
        if after_suite:
            assert data["existing_cases"] == base
        else:
            assert advance(json.dumps({"cases": base, "defect": ""}))[1] == team.SUITE
        assert advance('{"cases":[],"defect":""}') is None
        return "{}"

    monkeypatch.setattr(team.checks, "verify", lambda *a, **kw: {"ok": True})
    build = host(respond)
    build.lock({"mechanics": ["Required choice"]})
    assert build.validate({"server_code": "unchanged"})["ok"]
    assert build.cases == base and len(calls) == 2 and build.repairs == 1


@pytest.mark.parametrize("mode", ["stale", "same", "different_seed", "defect", "uncertain"])
def test_only_a_stale_provisional_case_can_be_repaired_by_an_independent_tester(monkeypatch, mode):
    replayed = []
    base = dict(mechanic=1, players=2, seed=7)
    cases = [dict(base, kind=kind, script=kind) for kind in ("positive", "negative", "edge")]
    draft = {"server_code": "current"}

    def respond(instructions, prompt, **options):
        assert options["schema"] == team.AUDIT_CASE and not options["tools"]
        assert json.loads(prompt)["original"] == cases[2]
        replacement = {**cases[2], "script": "fixed"}
        if mode == "different_seed":
            replacement["seed"] += 1
        decision = {"defect": "current_game_defect", "uncertain": "uncertain"}.get(mode, "stale_test")
        return json.dumps({"replacement": replacement, "decision": decision,
                           "justification": "Broken move" if mode == "defect" else "Field was renamed."})

    def verify(inputs, mechanics, suite, **options):
        replayed.append([item["script"] for item in suite])
        if inputs == draft and suite[2]["script"] == "fixed":
            return {"ok": True}
        return {"ok": False, "case": 3, "error": "failed assertion"}

    build = host(respond)
    build.lock({"mechanics": ["Action"]})
    build.cases = cases
    build.provisional_sources[3] = build.rules_key(draft if mode == "same" else {"server_code": "old"})
    monkeypatch.setattr(team.checks, "verify", verify)
    if mode == "stale":
        build.validate(draft)
        assert replayed == [["positive", "negative", "edge"], ["positive", "negative", "fixed"]]
        assert build.prior_findings[0]["original"] == cases[2] and build.authorized is None
        with pytest.raises(ValueError, match="failed assertion"):
            build.validate({"server_code": "later regression"})
        assert build.count == 1
    else:
        with pytest.raises(ValueError, match="failed assertion|preserve case identity|Broken move|could not verify"):
            build.validate(draft)
        assert build.cases == cases and not build.results and build.authorized is None


@pytest.mark.parametrize("outcome", ["corrected", "exhausted", "defect"])
def test_provisional_test_is_repaired_before_replacing_original(monkeypatch, outcome):
    base = dict(mechanic=1, players=2, seed=7)
    original = [dict(base, kind=kind, script=kind) for kind in ("positive", "negative", "edge")]
    calls = []

    def verify(inputs, mechanics, suite, **options):
        script = suite[2]["script"]
        calls.append(script)
        if script == "replayed":
            return {"ok": True}
        return {"ok": False, "case": 3, "error": "First play a legal setup move.",
                "evidence": [{"case": 1}, {"case": 2}]}

    def respond(instructions, prompt, **options):
        advance = options["advance"]
        response = {"decision": "stale_test", "justification": "Keep the same boundary.",
                    "replacement": {**original[2], "script": "invalid"}}
        for _ in range(3 if outcome == "exhausted" else 1):
            retry, schema = advance(json.dumps(response))
            assert "First play a legal setup move" in retry and schema is team.AUDIT_CASE
            assert build.cases == original and not build.prior_findings
        if outcome == "defect":
            response["decision"] = "current_game_defect"
        response["replacement"]["script"] = "replayed"
        assert advance(json.dumps(response)) is None
        return json.dumps(response)

    build = host(respond)
    build.lock({"mechanics": ["Check the boundary"]})
    build.cases = list(original)
    build.provisional_sources[3] = build.rules_key({"server_code": "old"})
    monkeypatch.setattr(team.checks, "verify", verify)
    draft = {"server_code": "current"}
    if outcome == "corrected":
        assert build.validate(draft)["ok"]
        assert calls == ["edge", "invalid", "replayed"]
        assert build.cases[2]["script"] == "replayed"
        assert build.prior_findings[0]["original"] == original[2]
        assert build.prior_findings[0]["replacement"] == build.cases[2]
    else:
        with pytest.raises(ValueError, match="Replacement did not pass replay|found a rules defect"):
            build.validate(draft)
        assert calls == ["edge"] + ["invalid"] * (3 if outcome == "exhausted" else 1)
        assert build.cases == original and not build.prior_findings and 3 in build.provisional_sources
    assert build.count == 1 and build.authorized is None


@pytest.mark.parametrize("mode", ["allow", "same_rules", "changed_case", "wrong_index", "no_trace", "different_moves",
                                  "dynamic", "old_still_passes", "old_path_changed", "old_error", "new_error"])
def test_only_disputed_assertion_on_identical_requests_can_change(monkeypatch, mode):
    base = dict(mechanic=1, players=2, seed=7)
    cases = [dict(base, kind=kind, script=kind) for kind in ("positive", "negative", "edge")]
    cases[2]["events"] = [{"type": "tap", "id": "target"}]
    draft = {"server_code": "old", "declarative_ui": {}}

    def respond(instructions, prompt, **options):
        data = json.loads(prompt)
        if options["schema"] == team.AUDIT_ASSERTION:
            assert data["original"] == cases[2] and data["finding"] == "Wrong total"
            return json.dumps({"edits": [{"find": "edge", "replace": "corrected"}],
                               "decision": "stale_test", "justification": "Count the last move."})
        assert options["security_review"]
        if data["candidate"]["server_code"] == "old":
            return json.dumps({"approved": False, "findings": ["Wrong total"], "repair": "rules",
                               "wrong_expectations": [4 if mode == "wrong_index" else 3]})
        if mode == "dynamic":
            assert data["prior_findings"][-1]["assertion_replay"] == {
                "original_requests": "original", "repaired_requests": "changed"}
        assert data["prior_findings"][-1]["original"] == cases[2]
        assert data["prior_findings"][-1]["replacement"]["script"] == "corrected"
        return json.dumps({"approved": True, "findings": [], "repair": "none", "evidence": ["Correct total"]})

    def verify(inputs, mechanics, suite, *, ui=False):
        if ui and mode == "no_trace":
            return {"ok": True, "evidence": [{"case": 3}]}
        if not ui and mode in ("dynamic", "old_still_passes", "old_path_changed", "old_error", "new_error"):
            if inputs["server_code"] == "old":
                assert suite[0]["script"] == "corrected"
                return {"ok": mode == "old_still_passes", "case": 1, "assertion_failed": mode != "old_error",
                        "failed_requests_hash": "changed" if mode == "old_path_changed" else "original"}
            if suite[2]["script"] != "corrected":
                return {"ok": False, "case": 3, "assertion_failed": mode != "new_error",
                        "failed_requests_hash": "changed"}
            return {"ok": True, "evidence": [{"case": 3, "requests_hash": "changed"}]}
        if not ui and suite[2]["script"] != "corrected":
            return {"ok": False, "case": 3, "error": "failed assertion"}
        if not ui and mode == "different_moves":
            return {"ok": False, "case": 4, "error": "unrelated failure",
                    "evidence": [{"case": 3, "requests_hash": "changed"}]}
        return {"ok": True, "evidence": [{"case": 3, "requests_hash": "original"}]}

    build = host(respond)
    build.lock({"mechanics": ["Count the total"]})
    build.cases = cases
    monkeypatch.setattr(team.checks, "verify", verify)
    with pytest.raises(ValueError, match="Wrong total"):
        build.review(draft, {})
    if mode != "same_rules":
        draft["server_code"] = "repaired"
    if mode == "changed_case":
        build.cases = [*cases[:2], {**cases[2], "seed": 8}]
    if mode not in ("allow", "dynamic"):
        with pytest.raises(ValueError, match="failed assertion|identical sequence") as error:
            build.validate(draft)
        assert "unrelated failure" not in str(error.value)
        assert build.cases[2]["script"] == "edge" and build.authorized is None
        return
    build.validate(draft)
    assert build.cases[2] == {**cases[2], "script": "corrected"}
    assert build.authorized is None and not build.wrong_expectations
    build.review(draft, {})
    assert build.authorized == team.digest(draft)


@pytest.mark.parametrize("mode", ["confirmed", "regression", "changed_path", "runtime_error"])
def test_omitted_expectation_needs_review_and_the_same_requests(monkeypatch, mode):
    cases = [dict(mechanic=1, players=2, seed=7, kind=k, script=k) for k in ("positive", "negative", "edge")]
    calls = []
    original = {"server_code": "old", "declarative_ui": {}}

    def respond(_instructions, prompt, **options):
        data = json.loads(prompt)
        calls.append(options["schema"])
        if options["schema"] is team.EXPECTATION_CHECK:
            assert options["security_review"]
            assert data["case"] == cases[0] and data["original"] == {"server_code": "old"}
            assert data["candidate"] == {"server_code": "new"} and data["finding"] == "Wrong available options"
            return json.dumps({"stale": mode in {"confirmed", "runtime_error"},
                               "reason": "The removed option was the reported defect."})
        if options["schema"] is team.AUDIT_ASSERTION:
            assert "removed option" in data["finding"]
            return json.dumps({"decision": "stale_test", "justification": "The invalid option disappeared.",
                               "edits": [{"find": "positive", "replace": "corrected"}]})
        return json.dumps({"approved": False, "findings": ["Wrong available options"], "repair": "rules"})

    def verify(draft, mechanics, suite, *, ui=False):
        if draft["server_code"] == "new" and suite[0] == cases[0]:
            if mode == "runtime_error":
                return {"ok": False, "case": 1, "error": "rules threw", "failed_requests_hash": "same"}
            return {"ok": False, "case": 1, "error": "old expectation", "assertion_failed": True,
                    "failed_requests_hash": "changed" if mode == "changed_path" else "same"}
        return {"ok": True, "evidence": [{"case": 1, "requests_hash": "same"}]}

    build = host(respond)
    build.lock({"mechanics": ["Available options"]})
    build.cases = cases.copy()
    monkeypatch.setattr(team.checks, "verify", verify)
    with pytest.raises(ValueError, match="Wrong available options"):
        build.review(original, {})
    new = {"server_code": "new", "declarative_ui": {}}
    if mode == "confirmed":
        assert build.validate(new)["ok"]
        assert calls == [team.VERDICT, team.EXPECTATION_CHECK, team.AUDIT_ASSERTION]
        assert build.cases[0] == {**cases[0], "script": "corrected"}
    else:
        error = "rules threw" if mode == "runtime_error" else "old expectation"
        for _ in range(2):
            with pytest.raises(ValueError, match=error):
                build.validate(new)
        assert build.cases == cases
        assert calls == [team.VERDICT] + ([team.EXPECTATION_CHECK] if mode == "regression" else [])
    assert build.authorized is None


@pytest.mark.parametrize("omitted", [False, True])
def test_disputed_assertions_on_both_sides_of_a_broken_path_are_audited(monkeypatch, omitted):
    cases = [dict(mechanic=1, players=2, seed=7, kind=k, script=k) for k in ("positive", "negative", "edge")]
    fixed = [{**case, "script": case["kind"] + "-fixed"} for case in cases]
    expected = [fixed[0], fixed[2], fixed[1]]
    draft = {"server_code": "old", "declarative_ui": {}}

    def respond(_instructions, prompt, **options):
        data = json.loads(prompt)
        if options["schema"] is team.EXPECTATION_CHECK:
            assert omitted and data["case"] == cases[2] and data["finding"] == "Correct choices"
            return json.dumps({"stale": True, "reason": "The rule repair corrected the edge result."})
        if options["schema"] == team.AUDIT_ASSERTION:
            script = data["original"]["script"]
            return json.dumps({"decision": "stale_test", "justification": "Correct the expected result.",
                               "edits": [{"find": script, "replace": script + "-fixed"}]})
        if options["schema"] == team.SUITE:
            assert data["invalid_paths"] == [cases[1]] and data["existing_cases"] == expected[:2]
            assert options["advance"](json.dumps({"cases": [fixed[1]], "defect": ""})) is None
            return "{}"
        assert options["security_review"]
        if data["candidate"]["server_code"] == "old":
            return json.dumps({"approved": False, "findings": ["Correct choices"], "repair": "rules",
                               "invalid_paths": [2], "wrong_expectations": [1] if omitted else [1, 3]})
        assert data["cases"] == expected
        assert [f["case"] for f in data["prior_findings"] if "case" in f] == [1, 3]
        return json.dumps({"approved": True, "findings": [], "repair": "none", "evidence": ["Verified"]})

    def verify(inputs, mechanics, suite, *, ui=False):
        evidence = []
        for index, case in enumerate(suite, 1):
            if inputs["server_code"] == "new" and case in cases:
                return {"ok": False, "case": index, "evidence": evidence}
            evidence.append({"case": index, "requests_hash": case["kind"]})
        return {"ok": True, "evidence": evidence}

    def preflight(inputs, mechanics, suite, first, *, ui):
        assert first == 2 and suite[:2] == [cases[1], fixed[0]]
        if suite[2] == cases[2]:
            return {"ok": False, "case": 3, "assertion_failed": True, "failed_requests_hash": "edge"}
        return None

    build = host(respond)
    build.lock({"mechanics": ["Choices"]})
    build.cases = list(cases)
    monkeypatch.setattr(team.checks, "verify", verify)
    monkeypatch.setattr(team.checks, "diagnose_repair", preflight)
    with pytest.raises(ValueError, match="Correct choices"):
        build.review(draft, {})
    draft["server_code"] = "new"
    assert build.validate(draft)["ok"] and build.cases == expected
    assert build.authorized is None and not build.wrong_expectations and not build.invalid_paths
    build.review(draft, {})
    assert build.authorized == team.digest(draft)


def test_expectation_edits_copy_untouched_setup_and_require_unique_literals():
    case = {"script": "start; check(2,2)", "seed": 42, "events": [{"type": "tap"}]}
    fixed = team.edit_assertion(case, [{"find": "2,", "replace": "3,"}, {"find": "2)", "replace": "4)"}])
    assert fixed == {**case, "script": "start; check(3,4)"}
    assert case["script"] == "start; check(2,2)"
    for find in ("", "2", "missing"):
        with pytest.raises(ValueError):
            team.edit_assertion(case, [{"find": find, "replace": "3"}])


@pytest.mark.parametrize("mode", ["same", "other_action", "other_rejection", "unlisted"])
def test_newly_legal_edge_move_must_match_the_reviewed_rejection(monkeypatch, mode):
    base = dict(mechanic=1, players=2, seed=7)
    cases = [dict(base, kind=kind, script=kind) for kind in ("positive", "negative", "edge")]
    draft = {"server_code": "old", "declarative_ui": {}}

    def respond(_instructions, prompt, **options):
        if options["schema"] is team.AUDIT_ASSERTION:
            assert mode == "other_rejection"
            return json.dumps({"decision": "uncertain", "edits": [], "justification": "Unverified"})
        if options["schema"] is team.AUDIT_CASE:
            assert mode in ("same", "other_action")
            return json.dumps({"decision": "stale_test", "justification": "Now permitted",
                               "replacement": {**cases[2], "script": "accepted"}})
        assert options["security_review"]
        return json.dumps({"approved": False, "findings": ["A legal move was rejected"], "repair": "rules",
                           "wrong_expectations": [] if mode == "unlisted" else [3]})

    def verify(inputs, mechanics, suite, **kwargs):
        if inputs["server_code"] == "old":
            return {"ok": True, "evidence": [{"case": 3, "requests_hash": "full", "rejection_keys": ["key"]}]}
        if suite[2]["script"] == "accepted":
            return {"ok": True, "evidence": [{"case": 3, "target_key": "other" if mode == "other_action" else "key"}]}
        return {"ok": False, "case": 3, "error": "Unexpected acceptance",
                "accepted_rejection_key": "different" if mode == "other_rejection" else "key"}

    build = host(respond)
    build.lock({"mechanics": ["Verify eligibility"]})
    build.cases = list(cases)
    monkeypatch.setattr(team.checks, "verify", verify)
    with pytest.raises(ValueError, match="legal move was rejected"):
        build.review(draft, {})
    draft["server_code"] = "repaired"
    if mode == "same":
        assert build.validate(draft)["ok"]
        assert build.cases[2]["script"] == "accepted"
        assert build.prior_findings[-1]["original"] == cases[2]
    else:
        with pytest.raises(ValueError, match="identical prefix|could not verify|Unexpected acceptance"):
            build.validate(draft)
        assert build.cases == cases
    assert build.authorized is None


@pytest.mark.parametrize("mode", ["replace", "unchanged", "different_case", "unlisted", "all", "overlap"])
def test_only_reviewed_paths_can_be_rebuilt_after_a_rules_change(monkeypatch, mode):
    base = dict(mechanic=1, players=2, seed=7)
    cases = [dict(base, kind=kind, script=kind) for kind in ("positive", "negative", "edge")]
    draft = {"server_code": "old", "declarative_ui": {}}
    replacement = {**cases[0], "script": "legal continuation"}
    expected = [*cases[1:], replacement]

    def respond(_instructions, prompt, **options):
        data = json.loads(prompt)
        if options["schema"] == team.SUITE:
            assert mode == "replace" and data["invalid_paths"] == [cases[0]]
            assert data["existing_cases"] == cases[1:]
            for bad in ({**replacement, "seed": 8}, {**replacement, "kind": "edge"}):
                response = options["advance"](json.dumps({"cases": [bad], "defect": ""}))
                assert "preserving mechanic" in response[0]
            assert options["advance"](json.dumps({"cases": [replacement], "defect": ""})) is None
            return "{}"
        assert options["security_review"]
        if data["candidate"]["server_code"] == "old":
            return json.dumps({"approved": False, "findings": ["Illegal continuation"], "repair": "rules",
                               "invalid_paths": {"unlisted": [2], "all": [1, 2, 3]}.get(mode, [1]),
                               "wrong_expectations": [1] if mode == "overlap" else []})
        assert data["cases"] == expected
        assert data["prior_findings"][-1]["invalid_paths"] == [cases[0]]
        assert data["prior_findings"][-1]["replacements"] == [replacement]
        return json.dumps({"approved": True, "findings": [], "repair": "none", "evidence": ["Replayed"]})

    def verify(inputs, mechanics, suite, *, ui=False):
        if not ui and suite != expected:
            return {"ok": False, "case": 1, "error": "Illegal move"}
        return {"ok": True, "evidence": [{"case": i, "requests_hash": f"trace{i}"} for i in (1, 2, 3)]}

    build = host(respond)
    build.lock({"mechanics": ["Continuation"]})
    build.cases = cases
    monkeypatch.setattr(team.checks, "verify", verify)
    monkeypatch.setattr(team.checks, "diagnose_repair", lambda *a, **kw: None)
    with pytest.raises(ValueError, match="Illegal continuation"):
        build.review(draft, {})
    if mode != "unchanged":
        draft["server_code"] = "corrected"
    if mode == "different_case":
        build.cases = [{**cases[0], "script": "changed"}, *cases[1:]]
    if mode != "replace":
        with pytest.raises(ValueError, match="Illegal move"):
            build.validate(draft)
        assert build.authorized is None
        return
    build.validate(draft)
    assert build.cases == expected and not build.invalid_paths and build.authorized is None
    build.review(draft, {})
    assert build.authorized == team.digest(draft)


@pytest.mark.parametrize("mode", ["confirmed", "unchanged_schema", "uncertain", "changed_case", "unrecorded"])
def test_retained_schema_dependency_needs_failed_replay_and_independent_review(monkeypatch, mode):
    cases = [dict(mechanic=1, players=2, seed=5, kind=kind, script=kind)
             for kind in ("positive", "negative", "edge")]
    cases.append({**cases[0], "script": "unchanged"})
    original = {"declarative_ui": {}, "server_code": "old", "unit_tests": {"move_schema": {"type": "number"}}}
    draft = {**original, "server_code": "new"}
    if mode != "unchanged_schema":
        draft["unit_tests"] = {"move_schema": {"type": "object"}}
    replacements = [{**c, "script": "adapted " + c["kind"]} for c in cases[:3]]
    expected = [cases[3], *replacements]
    calls = []

    def respond(instructions, prompt, **options):
        data = json.loads(prompt)
        calls.append(options["schema"])
        if options["schema"] == team.PATH_CHECK:
            assert options["security_review"] and data["case"] == cases[1]
            assert data["candidate"] == team.logic_fields(draft) and data["original"] == team.logic_fields(original)
            assert "wrong input" in data["failure"]
            return json.dumps({"invalidated": mode == "confirmed", "reason": "The action was replaced."})
        if options["schema"] == team.SUITE:
            assert data["invalid_paths"] == cases[:3] and data["existing_cases"] == cases[3:]
            assert options["advance"](json.dumps({"cases": replacements, "defect": ""})) is None
            return "{}"
        assert options["security_review"]
        if data["candidate"]["server_code"] == "old":
            return json.dumps({"approved": False, "findings": ["Old action"], "repair": "rules",
                               "invalid_paths": [1, 3]})
        assert data["cases"] == expected
        assert data["prior_findings"][-1]["invalid_paths"] == cases[:3]
        return json.dumps({"approved": True, "findings": [], "repair": "none", "evidence": ["Checked"]})

    def verify(inputs, mechanics, suite, *, ui=False):
        if inputs["server_code"] == "new" and suite != expected:
            return {"ok": False, "case": 1, "error": "changed"}
        return {"ok": True, "evidence": [{"case": i, "requests_hash": str(i)}
                                         for i in (1, 2, 3, 4) if i != 2 or mode != "unrecorded"]}

    def preflight(inputs, mechanics, ordered, first, *, ui):
        assert ordered == [cases[0], cases[2], cases[1], cases[3]] and first == 3 and not ui
        return {"ok": False, "case": 3, "error": "wrong input"}

    build = host(respond)
    build.lock({"mechanics": ["Decision"]})
    build.cases = list(cases)
    monkeypatch.setattr(team.checks, "verify", verify)
    monkeypatch.setattr(team.checks, "diagnose_repair", preflight)
    with pytest.raises(ValueError, match="Old action"):
        build.review(original, {})
    if mode == "changed_case":
        build.cases[1] = {**cases[1], "script": "altered"}
    if mode != "confirmed":
        with pytest.raises(ValueError, match="Retained case 2 failed|reviewed suite changed"):
            build.validate(draft)
        assert team.SUITE not in calls and build.authorized is None
        assert (team.PATH_CHECK in calls) == (mode == "uncertain")
        if mode == "uncertain":
            with pytest.raises(ValueError, match="Retained case 2 failed"):
                build.validate(draft)
            assert calls.count(team.PATH_CHECK) == 1
        return
    assert build.validate(draft)["ok"] and build.cases == expected
    assert calls == [team.VERDICT, team.PATH_CHECK, team.SUITE] and build.authorized is None
    build.review(draft, {})
    assert build.authorized == team.digest(draft)


def test_large_checklist_keeps_sections_provisional_until_full_replay(monkeypatch):
    from threading import Barrier

    mechanics = [f"Choice {i}" for i in range(15)]
    assignments = []
    reports = []
    concurrent = Barrier(2, timeout=10)

    def respond(instructions, prompt, **options):
        section = json.loads(prompt)["plan"]["mechanics"]
        assignments.append(section)
        assert options["paired_specialist"] and options["tools"] == [team.EXPLORE]
        assert team.agent_text("team/section", count=len(section), max_cases=24, steps=1000) in instructions
        assert not build.cases and not build.results and build.authorized is None
        if len(assignments) <= 2:
            concurrent.wait()
            if section == mechanics[7:]:
                options["advance"]('{"defect":"confirmed issue"}')
        cases = [{"script": item, "mechanic": i} for i, item in enumerate(section, 1)]
        gap = "Check the uncommon branch" if section == mechanics[:7] else ""
        advance = options["advance"]
        assert advance(json.dumps({"cases": cases, "missing_evidence": gap, "defect": ""}))[1] is team.SUITE
        assert advance('{"cases":[],"defect":""}') is None
        return "{}"

    def verify(draft, checklist, cases, *, ui=False):
        assert [case["script"] for case in cases] == checklist
        assert [case["mechanic"] for case in cases] == list(range(1, len(checklist) + 1))
        reports.append((len(checklist), draft["server_code"], ui))
        if len(checklist) == 15 and draft["server_code"] == "incompatible":
            return {"ok": False, "error": "earlier action no longer works"}
        return {"ok": True, "steps": len(checklist)}

    monkeypatch.setattr(team.checks, "verify", verify)
    build = host(respond)
    build.lock({"mechanics": mechanics})
    with pytest.raises(ValueError, match="confirmed issue"):
        build.validate({"server_code": "first"})
    assert not build.results and not build.cases
    with pytest.raises(ValueError, match="earlier action"):
        build.validate({"server_code": "incompatible"})
    assert not build.results and build.authorized is None
    draft = {"server_code": "fixed", "declarative_ui": {"ui_code": "render"}}
    build.validate(draft)
    build.validate(draft, ui=True)
    assert sorted(assignments[:2], key=len) == [mechanics[:7], mechanics[7:]]
    assert assignments[2:] == [mechanics[7:]]
    assert reports == [(7, "first", False), (8, "incompatible", False),
                       (15, "incompatible", False), (15, "fixed", False), (15, "fixed", True)]
    assert build.prior_findings[0]["tester_uncertainties"] == ["Check the uncommon branch"]


def test_computation_is_scoped_to_consulted_specialist_inputs():
    calls = []

    def respond(instructions, prompt, **options):
        if not options['tools']:
            assert 'research' in instructions or options['security_review']
            assert not options.get('call_tool')
            return '{"answer":"none"}'
        assert [spec['name'] for spec in options['tools']] == ['run_draft_code']
        ask = options['call_tool']
        args = {"runtime": "node", "source": "console.log(draft)"}
        for name in ("patch_draft", "inspect_asset", "read_scratch_file", "test_game"):
            assert 'error' in ask(name, {})
        assert 'error' in ask('run_draft_code', dict(args, save_as="new"))
        for _ in range(3):
            assert ask('run_draft_code', args) == {"output": "ok"}
        assert 'error' in ask('run_draft_code', args)
        return '{"answer":"computed"}'

    build = host(respond)
    build.compute = lambda args, fields: calls.append(fields) or {"output": "ok"}
    draft = {"server_code": "rules", "declarative_ui": {"ui_code": "ui"}, "extra": "private"}
    build.consult("server", "logic", draft)
    build.consult("client", "presentation", draft)
    build.consult("research", "research", draft)
    build.specialist("review", "", {}, team.VERDICT)
    assert calls == [{"server_code": "rules"}] * 3 + [
        {"server_code": "rules", "declarative_ui": {"ui_code": "ui"}}] * 3


def test_revision_preserves_original_when_reviewer_requests_more_play_evidence(monkeypatch):
    package = {"declarative_ui": {"ui_code": "render"}, "description": "typo"}
    revised = {**package, "description": "type"}
    def respond(instructions, prompt, **options):
        context = json.loads(prompt)
        if options["schema"] is team.SUITE:
            assert "verify a visible effect" in context["review"]
            assert options["advance"](json.dumps({"cases": [{"script": "extra"}], "defect": ""})) is None
            return "{}"
        assert context["revision"] and team.agent_text("team/limited-change") in instructions
        assert context["comparison"]["original_description"] == "typo"
        assert context["completed_scenarios"] == ["won"]
        if context["cases"]:
            assert context["coverage"]["ok"]
            return json.dumps({"approved": True, "repair": "none", "findings": [], "evidence": ["confirmed"]})
        return json.dumps({"approved": False, "repair": "tests", "findings": ["verify a visible effect"]})

    monkeypatch.setattr(team.checks, "verify", lambda *_a, **_kw: {"ok": True})
    build = host(respond)
    build.set_revision(package, revised)
    build.review(revised, {"completed": ["won"]}, revision=True)
    assert build.reviews == 2 and build.authorized == team.digest(revised)
