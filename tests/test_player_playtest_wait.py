"""A fixed-seat waiting call returns only a recorded observation and releases the dispatcher."""
import base64
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from game_platform import player_playtest, player_playtest_seats
from game_platform.game_builder_codex import ToolImage


class Host:
    def __init__(self):
        self.seat = 1
        self.ordinal = 0
        self.disputed_next_observation = False
        self.commands = []
        self.probing = Event()
        self.active_gesture = Event()

    def __call__(self, command):
        self.commands.append(command)
        action = command["action"]
        if action == "probe_waiting_seat":
            assert command == {"action": "probe_waiting_seat", "seat": 2}
            self.probing.set()
            return {"ok": True, "ready": self.active_gesture.is_set()}
        if action == "switch_seat":
            self.seat = command["seat"]
        if action == "tap":
            assert self.seat == 1
            self.active_gesture.set()
        if action == "observe":
            self.ordinal += 1
            if self.disputed_next_observation:
                # The host archives the disputed image and delivers only the recapture.
                self.ordinal += 1
                self.disputed_next_observation = False
            return {"ok": True, "view": {
                "seat": self.seat, "seats": 2, "ordinal": self.ordinal, "width": 390, "height": 844,
                "text": f"Fixed seat {self.seat}", "screenshot": {
                    "mime_type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8\xfffixture").decode(),
                },
            }}
        return {"ok": True}


def test_waiting_seat_releases_broker_and_gets_one_real_ordinal(monkeypatch):
    monkeypatch.setattr(player_playtest_seats, "WAIT_SECONDS", 2)
    monkeypatch.setattr(player_playtest_seats, "WAIT_POLL_SECONDS", 0.05)
    host = Host()
    broker = player_playtest_seats.SeatBrowserBroker(host, 2, wait_for_turn=True)
    active, active_receipt = broker.bind(1, "own-run")
    waiting, waiting_receipt = broker.bind(2, "other-run")
    assert waiting({"action": "wait_for_turn", "seat": 1}) == {"ok": False}
    assert waiting({"action": "probe_waiting_seat", "seat": 1}) == {"ok": False}
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(waiting, {"action": "wait_for_turn"})
        assert host.probing.wait(1)
        assert not future.done()
        assert active({"action": "tap", "x": 10, "y": 10}) == {"ok": True}
        observed = future.result(timeout=1)
    assert observed["view"]["seat"] == 2 and observed["view"]["text"] == "Fixed seat 2"
    assert "ordinal" not in observed["view"]
    assert waiting_receipt() == {"run_id": "other-run", "seat": 2, "ordinals": [1]}
    assert active_receipt()["ordinals"] == []
    assert [row["action"] for row in host.commands].count("observe") == 1


def test_timeout_gets_fresh_frame_and_default_has_no_wait_tool(monkeypatch):
    monkeypatch.setattr(player_playtest_seats, "WAIT_SECONDS", 0.05)
    monkeypatch.setattr(player_playtest_seats, "WAIT_POLL_SECONDS", 0.01)
    host = Host()
    ordinary = player_playtest_seats.SeatBrowserBroker(host, 2)
    browser, receipt = ordinary.bind(2, "old-run")
    assert browser({"action": "wait_for_turn"}) == {"ok": False}
    assert host.commands == [] and receipt()["ordinals"] == []
    controls = player_playtest.PlayerControls(browser, "multiplayer")
    assert "wait_for_turn" not in {tool["name"] for tool in controls.tools()}

    enabled = player_playtest_seats.SeatBrowserBroker(host, 2, wait_for_turn=True)
    browser, receipt = enabled.bind(2, "new-run")
    controls = player_playtest.PlayerControls(browser, "multiplayer", wait_for_turn=True)
    assert controls.call("wait_for_turn", {}).get("error")
    assert controls.call("observe", {}).info["observation"] == 1
    result = controls.call("wait_for_turn", {})
    assert result.info["observation"] == 2 and result.info["view"] == 2
    assert receipt()["ordinals"] == [1, 2] and controls.actions == 2
    assert not host.active_gesture.is_set()


@pytest.mark.parametrize("mode, switches", [("computer", False), ("pass_and_play", False), ("multiplayer", True)])
def test_wait_is_only_for_fixed_online_control(mode, switches):
    with pytest.raises(ValueError, match="fixed online seat"):
        player_playtest.PlayerControls(lambda _: None, mode, allow_seat_switch=switches, wait_for_turn=True)


@pytest.mark.parametrize("fixed_online", [None, (2, 2)])
def test_wait_maps_only_delivered_recapture_to_reviewers_fixed_seat(fixed_online):
    host = Host()
    host.active_gesture.set()
    broker = player_playtest_seats.SeatBrowserBroker(host, 2, wait_for_turn=True)
    browser, receipt = broker.bind(2, "wait-and-recheck")
    controls = player_playtest.PlayerControls(browser, "multiplayer", wait_for_turn=True, fixed_online=fixed_online)
    initial = controls.call("observe", {})
    assert isinstance(initial, ToolImage)
    assert initial.info["observation"] == 1
    host.disputed_next_observation = True
    delivered = controls.call("wait_for_turn", {})
    assert isinstance(delivered, ToolImage)
    assert delivered.info["observation"] == 2 and delivered.info["view"] == 2
    assert receipt() == {"run_id": "wait-and-recheck", "seat": 2, "ordinals": [1, 3]}
    assert controls.actions == 2


def test_extended_wait_rejects_an_observation_from_the_wrong_seat():
    host = Host()
    host.seat = 2
    controls = player_playtest.PlayerControls(host, "multiplayer", wait_for_turn=True, fixed_online=(2, 2))
    initial = controls.call("observe", {})
    assert isinstance(initial, ToolImage)
    assert initial.info["view"] == 2
    host.seat = 1

    def crossed_reply(command):
        assert command == {"action": "wait_for_turn"}
        return host({"action": "observe"})

    controls.browser = crossed_reply
    with pytest.raises(player_playtest.PlaytestError, match="assigned reviewer seat"):
        controls.call("wait_for_turn", {})
    assert controls.view is not None
    assert controls.view.seat == 2
    assert controls.observations == 1
