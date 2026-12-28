"""Boundary checks for independent player review, without a model or browser."""
import base64
import json

import pytest

from game_platform import player_playtest


def observation():
    return {"ok": True, "view": {
        "width": 390, "height": 844, "seat": 1, "seats": 3,
        "text": "Rules. Choose how to play.",
        "screenshot": {
            "mime_type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8\xffframe").decode(),
        },
        "controls": [{"label": "Private host selector"}],
        "version": "private candidate designation",
    }, "private_state": {"secret": "private host diagnostic"}}


def report():
    return {
        "grades": {name: {"grade": 4, "evidence": "Observed Portal behavior.", "observations": [1]}
                   for name in ("onboarding", "control_clarity", "feedback", "match_flow")},
        "findings": [], "rules": "used", "walkthrough": "finished",
        "result": "The terminal screen announced a winner.", "incomplete_reason": "",
    }


def test_only_player_actions_and_observations_pass_the_boundary():
    commands = []

    def browser(command):
        commands.append(command)
        return observation() if command["action"] == "observe" else {
            "ok": False, "error": "Private browser diagnostic",
        }

    controls = player_playtest.PlayerControls(browser, "computer")
    assert {tool["name"] for tool in controls.tools()} == {"observe", "tap", "drag", "scroll", "key"}
    for name, args in (
        ("tap", {"x": 1, "y": 1}), ("shell", {"command": "ls"}),
        ("key", {"key": "F12"}), ("switch_seat", {"seat": 2}),
    ):
        assert "error" in controls.call(name, args)
    assert commands == []

    screenshot = controls.call("observe", {})
    assert screenshot.info == {
        "observation": 1, "viewport": {"width": 390, "height": 844},
        "visible_text": "Rules. Choose how to play.", "view": 1, "views": 3,
    }
    assert screenshot.url.startswith("data:image/jpeg;base64,")
    assert "error" in controls.call("tap", {"x": 390, "y": 1})
    assert "error" in controls.call("tap", {"x": 1, "y": 1, "selector": "body"})
    rejected = controls.call("tap", {"x": 1, "y": 1})
    assert "Private" not in rejected["error"]
    assert commands == [{"action": "observe"}, {"action": "tap", "x": 1, "y": 1}]


@pytest.mark.parametrize("citation", [1, 2])
def test_review_uses_fresh_restricted_turn_and_requires_real_observation(monkeypatch, citation):
    def run(user, instructions, prompt, **options):
        assert user == "unprivileged-test-runner"
        assert instructions == "Fixed reviewer rubric"
        assert json.loads(prompt) == {"mode": "multiplayer", "players": 3}
        assert not options["web_search"] and options["security_review"]
        assert "switch_seat" not in {tool["name"] for tool in options["tools"]}
        options["call_tool"]("observe", {})
        accepted = report()
        accepted["grades"]["feedback"]["observations"] = [citation]
        return json.dumps(accepted)

    def review():
        return player_playtest.review_lane(
            "unprivileged-test-runner", lambda _: observation(), mode="multiplayer",
            players=3, instructions="Fixed reviewer rubric",
        )

    monkeypatch.setattr(player_playtest, "run_codex", run)
    if citation == 1:
        result = review()
        assert result.observations == 1
        assert result.assessment["grades"]["feedback"]["grade"] == 4
        assert not hasattr(result, "completed")
    else:
        with pytest.raises(player_playtest.PlaytestError, match="observed Portal evidence"):
            review()


def test_seat_switch_requires_explicit_multiplayer_assignment():
    commands = []

    def browser(command):
        commands.append(command)
        return observation()

    controls = player_playtest.PlayerControls(browser, "multiplayer", allow_seat_switch=True)
    controls.call("observe", {})
    assert controls.call("switch_seat", {"seat": 2}) == {"ok": True}
    assert commands[-1] == {"action": "switch_seat", "seat": 2}
    assert "error" in controls.call("tap", {"x": 1, "y": 1})


@pytest.mark.parametrize("mode", ["computer", "multiplayer"])
def test_extended_review_requires_same_device_mode(mode):
    with pytest.raises(ValueError, match="ordinary same-device"):
        player_playtest.review_lane(
            "test-runner", lambda _: observation(), mode=mode, players=4,
            instructions="Fixed reviewer rubric", long_same_device=True,
        )


def test_extended_same_device_review_preserves_visible_tools_and_counts_actions(monkeypatch):
    usage = {}
    dispatched = []

    def browser(command):
        dispatched.append(command)
        return observation()

    def run(user, instructions, prompt, **options):
        assert json.loads(prompt) == {"mode": "pass_and_play", "players": 4}
        assert options["long_same_device_review"] is True
        assert options["security_review"] and not options["web_search"]
        assert {tool["name"] for tool in options["tools"]} == {"observe", "tap", "drag", "scroll", "key"}
        call = options["call_tool"]
        for _ in range(player_playtest.LONG_SAME_DEVICE_ACTIONS):
            call("observe", {})
        assert "action limit" in call("observe", {})["error"]
        assessment = report()
        assessment["grades"]["feedback"]["observations"] = [4500]
        return json.dumps(assessment)

    monkeypatch.setattr(player_playtest, "run_codex", run)
    result = player_playtest.review_lane(
        "test-runner", browser, mode="pass_and_play", players=4, instructions="Fixed reviewer rubric",
        long_same_device=True, record_action_usage=usage.update,
    )
    assert len(dispatched) == result.observations == 4500
    assert usage == {"review_action_limit": 4500, "actions_dispatched": 4500, "action_limit_reached": True}
    assert player_playtest.REPORT_VALIDATOR.is_valid(result.assessment) is False


@pytest.mark.parametrize("extended,expected_seconds", [(False, 900), (True, 2400)])
def test_restricted_same_device_transport_deadline(monkeypatch, extended, expected_seconds):
    from game_platform import game_builder_codex as transport

    session = transport.Session.__new__(transport.Session)
    thread = {"thread": {"id": "test"}, "model": transport.MODEL, "approvalPolicy": "never",
              "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []}
    monkeypatch.setattr(transport.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(session, "initialize", lambda: None)
    monkeypatch.setattr(session, "request", lambda *args: thread)

    def run_turn(thread_id, request_id, prompt, schema, effort, call_tool, web_search, deadline, inputs):
        assert deadline == 100 + expected_seconds
        return "done"

    monkeypatch.setattr(session, "run_turn", run_turn)
    tools = [{"name": name} for name in ("observe", "tap", "drag", "scroll", "key")]
    assert session.run("Rubric", '{"mode":"pass_and_play","players":4}',
                       tools=tools, security_review=True, timeout_seconds=None if extended else 900,
                       long_same_device_review=extended) == "done"
    if extended:
        with pytest.raises(ValueError, match="restricted same-device"):
            session.run("Rubric", '{"mode":"multiplayer","players":4}',
                        tools=tools, security_review=True, long_same_device_review=True)
