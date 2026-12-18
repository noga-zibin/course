"""Shared Build isolation, replay and publication invariants."""
import json

import pytest

from game_platform import game_builder_team as team


def host(respond):
    return team.BuildTeam(respond, "isolated", [{"role": "user", "text": "original request"}],
                          lambda *a, **kw: None, lambda: None)


def test_specialists_cannot_delegate_or_consume_the_review_reserve():
    calls = []

    def consult(instructions, prompt, **options):
        assert instructions.startswith("isolated")
        assert not options["tools"] and not options.get("call_tool")
        assert options["timeout_seconds"] == 300
        calls.append(options["web_search"])
        return '{"answer":"advice"}'

    build = host(consult)
    for role in ["research"] + ["client"] * 6:
        assert build.consult(role, "task", {}) == {"answer": "advice"}
    with pytest.raises(ValueError, match="reserved"):
        build.consult("server", "more", {})
    with pytest.raises(ValueError, match="Unknown"):
        build.consult("publish", "release", {})
    assert calls == [True] + [False] * 6
    build.count = 10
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


def test_independent_review_fails_closed_then_binds_repaired_candidate(monkeypatch):
    calls = []

    def review(instructions, prompt, **options):
        assert options["tools"] == [] and not options.get("call_tool")
        evidence = json.loads(prompt)
        assert evidence["player_messages"][0]["text"] == "original request"
        assert evidence["completed_scenarios"] == [{"moves": 4}]
        assert evidence["candidate"]["walkthrough"]["steps"][1] == {"move": 2}
        assert evidence["coverage"]["ok"] and options["inputs"] == ["frame"]
        calls.append(evidence["candidate"]["rules"])
        return json.dumps({"approved": True, "repair": "none", "findings": ["missing choice"] if len(calls) == 1 else [],
                           "evidence": ["move observed"]})

    build = host(review)
    build.lock({"mechanics": ["Required choice"]})
    monkeypatch.setattr(build, "validate", lambda *a, **kw: {"ok": True})
    build.frames = ([], ["frame"])
    draft = {"rules": "draft", "walkthrough": {"steps": [{"move": 1, "text": "first"}, {"move": 2}]}}
    play = {"completed": [{"moves": 4}]}
    with pytest.raises(ValueError, match="missing choice"):
        build.review(draft, play)
    with pytest.raises(ValueError, match="rejected"):
        build.review(draft, play)
    assert build.authorized is None
    draft["rules"] = "fixed"
    build.review(draft, play)
    assert build.authorized == team.digest(draft)
    draft["description"] = "changed"
    assert build.authorized != team.digest(draft)
    with pytest.raises(ValueError, match="limit"):
        build.review(draft, play)
    assert calls == ["draft", "fixed"]
