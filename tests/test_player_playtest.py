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
