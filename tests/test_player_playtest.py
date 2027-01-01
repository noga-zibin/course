"""Boundary checks for independent player review, without a model or browser."""
import base64
from contextlib import ExitStack
from hashlib import sha256
import json
import os
import time
from types import SimpleNamespace

import pytest

from game_platform import player_playtest
from game_platform.game_builder_codex import ToolImage
from game_platform.player_playtest_seats import SeatBrowserBroker


def observation(*, seat: int = 1, seats: int = 3):
    return {"ok": True, "view": {
        "width": 390, "height": 844, "seat": seat, "seats": seats,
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


@pytest.fixture
def broker_wire(monkeypatch, request):
    """Two real pipes with a synchronous synthetic host at the raw write."""
    with ExitStack() as stack:
        def pair():
            read, write = os.pipe()
            return (stack.enter_context(os.fdopen(read, "rb", buffering=0)),
                    stack.enter_context(os.fdopen(write, "wb", buffering=0)))

        reader, replies = pair()
        commands, writer = pair()
        wire = SimpleNamespace(rows=[], commands=[], stopped=False, offset=0, reply=b'{"ok":true}\n',
                               on_record=None, on_write=None, short=False, writer=writer, replies=replies)
        write = os.write

        def respond(fd, data):
            if fd != writer.fileno():
                return write(fd, data)
            size = write(fd, data)
            wire.commands.append(json.loads(commands.read(size)))
            if wire.on_write:
                wire.on_write()
            if wire.reply:
                replies.write(wire.reply)
            return size - 1 if wire.short else size

        def record(row):
            wire.rows.append(row)
            if wire.on_record:
                wire.on_record(row)

        monkeypatch.setattr(player_playtest, "os", SimpleNamespace(**{**vars(os), "write": respond}))
        monkeypatch.setattr(player_playtest, "time", SimpleNamespace(
            monotonic_ns=lambda: time.monotonic_ns() + wire.offset))
        wire.pipe = player_playtest.DeadlineBrowserPipe(
            reader, writer, players=3, timeout=2, deadline_ns=time.monotonic_ns() + 10_000_000_000,
            stop_requested=lambda: wire.stopped, record_dispatch=record,
            record_wire=getattr(request, "param", False))
        assert not os.get_blocking(reader.fileno()) and not os.get_blocking(writer.fileno())
        yield wire


def test_deadline_pipe_orders_probes_switches_and_actions_privately(broker_wire):
    wire = broker_wire
    broker = SeatBrowserBroker(wire.pipe, 3, wait_for_turn=True)
    first, _ = broker.bind(1, "first")
    second, receipt = broker.bind(2, "second")
    view = observation(seat=2)
    del view["private_state"]
    view["view"]["ordinal"] = 7
    replies = iter([b'{"ok":true,"ready":true}\n', b'{"ok":true}\n', json.dumps(view).encode() + b"\n",
                    b'{"ok":false}\n', b'{"ok":true}\n', b'{"ok":true}\n'])
    wire.on_write = lambda: setattr(wire, "reply", next(replies))
    observed = second({"action": "wait_for_turn"})["view"]
    assert isinstance(observed, dict) and observed["seat"] == 2
    assert receipt()["ordinals"] == [7]
    assert second({"action": "tap", "x": 123, "y": 456}) == {"ok": False}
    assert first({"action": "key", "key": "Enter"}) == {"ok": True}
    assert [row["kind"] for row in wire.rows] == ["admitted", "written", "replied"] * 6
    assert [(row["sequence"], row["seat"], row["action"], row.get("dispatch")) for row in wire.rows[::3]] == [
        (1, 2, "probe_waiting_seat", None), (2, 2, "switch_seat", None), (3, 2, "observe", 1),
        (4, 2, "tap", 2), (5, 1, "switch_seat", None), (6, 1, "key", 1),
    ]
    assert wire.rows[8]["ordinal"] == 7 and wire.rows[11]["ok"] is False
    assert all(set(row) <= {"sequence", "seat", "action", "dispatch", "kind", "monotonic_ns",
                           "write_ns", "ok", "ordinal"} for row in wire.rows)
    for admitted, written, reply in zip(wire.rows[::3], wire.rows[1::3], wire.rows[2::3]):
        assert admitted["monotonic_ns"] <= written["write_ns"] <= written["monotonic_ns"] <= reply["monotonic_ns"]


@pytest.mark.parametrize("broker_wire", [True], indirect=True)
def test_deadline_pipe_pairs_exact_private_frames_even_on_refusal(broker_wire):
    wire = broker_wire
    wire.reply = b'{ "ok" : false }\n'
    command = {"action": "switch_seat", "seat": 2}
    assert wire.pipe(command) == {"ok": False}
    admitted, written, reply = wire.rows
    assert "command_sha256" not in admitted and "reply_sha256" not in written
    assert reply["command_sha256"] == written["command_sha256"] == sha256(
        json.dumps(command).encode() + b"\n").hexdigest()
    assert reply["reply_sha256"] == sha256(wire.reply).hexdigest()
    assert reply["ok"] is False
    # The browser's callback can run later than our read of the same reply.
    host = {"kind": "host_reply", "sequence": 1, "command_seat": 2, "command": "switch_seat",
            "active": False, "ok": False, "ordinal": None, "command_sha256": reply["command_sha256"],
            "reply_sha256": reply["reply_sha256"], "received_ns": str(written["monotonic_ns"]),
            "written_ns": str(reply["monotonic_ns"] + 1)}
    cutoff = reply["monotonic_ns"] + 2
    verify = player_playtest.verify_timed_replies
    assert verify(wire.rows, [host], deadline_ns=cutoff) == 1
    for change in ({"ok": True}, {"reply_sha256": "0" * 64}, {"sequence": 2}, {"command_seat": 1},
                   {"written_ns": str(cutoff)}, {"received_ns": "1"}):
        with pytest.raises(player_playtest.PlaytestError):
            verify(wire.rows, [{**host, **change}], deadline_ns=cutoff)
    with pytest.raises(player_playtest.PlaytestError):
        verify(wire.rows[:-1], [host], deadline_ns=cutoff)


@pytest.mark.parametrize("broker_wire", [True], indirect=True)
def test_private_transport_requires_independent_final_counts(broker_wire):
    wire = broker_wire
    host = []
    for seat, action, ok in [(3, "switch_seat", False), (1, "switch_seat", True), (1, "tap", True)]:
        wire.reply = json.dumps({"ok": ok}).encode() + b"\n"
        command = {"action": action, "seat": seat} if action == "switch_seat" else {"action": action, "x": 1, "y": 2}
        assert wire.pipe(command) == {"ok": ok}
        written, reply = wire.rows[-2:]
        host.append({"kind": "host_reply", "sequence": len(host) + 1, "command_seat": seat, "command": action,
                     "active": False, "ok": ok, "ordinal": None, "command_sha256": reply["command_sha256"],
                     "reply_sha256": reply["reply_sha256"], "received_ns": str(written["monotonic_ns"]),
                     "written_ns": str(reply["monotonic_ns"])})
    final = wire.pipe.finish_wire()
    deadline = final["deadline_ns"]
    footer = {"kind": "host_pipe_closed", "commands": 3, "seats": 3, "deadline_ns": str(deadline)}

    def verify(rows, events):
        return player_playtest.verify_closed_transport(rows, events, final, players=3, deadline_ns=deadline)

    assert verify(wire.rows, host + [footer]) == 3
    for events in (host, host + [footer, footer], [footer] + host, host + [{**footer, "commands": 2}]):
        with pytest.raises(player_playtest.PlaytestError):
            verify(wire.rows, events)
    with pytest.raises(player_playtest.PlaytestError):
        verify(wire.rows[:-3], host[:-1] + [footer])
    with pytest.raises(player_playtest.PlaytestError):
        wire.pipe.finish_wire()
    with pytest.raises(player_playtest.PlaytestError):
        wire.pipe(command)
    assert len(wire.commands) == 3


@pytest.mark.parametrize("broker_wire", [True], indirect=True)
def test_private_transport_cannot_certify_partial_recording(broker_wire):
    def fail_after_append(row):
        if row["kind"] == "replied":
            raise OSError

    broker_wire.on_record = fail_after_append
    with pytest.raises(player_playtest.PlaytestError):
        broker_wire.pipe({"action": "switch_seat", "seat": 1})
    assert broker_wire.rows[-1]["kind"] == "replied"
    with pytest.raises(player_playtest.PlaytestError):
        broker_wire.pipe.finish_wire()


@pytest.mark.parametrize("recover", [False, True])
def test_deadline_pipe_failed_switch_requires_explicit_selection(broker_wire, recover):
    wire = broker_wire
    broker = SeatBrowserBroker(wire.pipe, 3)
    first, _ = broker.bind(1, "one")
    second, _ = broker.bind(2, "two")
    wire.reply = b'{"ok":false}\n'
    assert not broker.ready(2)
    wire.reply = b'{"ok":true}\n'
    if recover:
        assert broker.ready(2)
        assert second({"action": "tap", "x": 1, "y": 2}) == {"ok": True}
        assert wire.rows[-1]["seat"] == 2
    else:
        with pytest.raises(player_playtest.PlaytestError):
            first({"action": "tap", "x": 1, "y": 2})
        assert len(wire.commands) == 1


def test_deadline_pipe_rechecks_followup_inside_broker_lock(broker_wire, monkeypatch):
    wire = broker_wire
    broker = SeatBrowserBroker(wire.pipe, 3)
    second, _ = broker.bind(2, "two")
    select = broker._select

    def switch_then_expire(seat):
        assert broker._lock.locked() and select(seat)
        wire.offset = 11_000_000_000
        return True

    monkeypatch.setattr(broker, "_select", switch_then_expire)
    with pytest.raises(player_playtest.PlaytestError):
        second({"action": "observe"})
    assert wire.commands == [{"action": "switch_seat", "seat": 2}]
    assert wire.rows[-1]["kind"] == "refused" and wire.rows[-1]["sequence"] == 2


@pytest.mark.parametrize("failure", ["stop", "expiry", "timeout", "postwrite", "short", "callback", "postreply"])
def test_deadline_pipe_latches_cutoff_and_incomplete_io(broker_wire, failure):
    wire = broker_wire
    wire.reply = b'{"ok":true,"ready":false}\n'

    def transition(row):
        if row["kind"] == "admitted":
            if failure == "stop":
                wire.stopped = True
            elif failure == "expiry":
                wire.offset = 11_000_000_000
            elif failure == "timeout":
                wire.offset = 3_000_000_000
            elif failure == "callback":
                raise RuntimeError("private recorder")
        if row["kind"] == "replied" and failure == "postreply":
            wire.stopped = True

    wire.on_record = transition
    wire.short = failure == "short"
    if failure == "postwrite":
        wire.on_write = lambda: setattr(wire, "stopped", True)
    with pytest.raises(player_playtest.PlaytestError) as error:
        wire.pipe({"action": "probe_waiting_seat", "seat": 3})
    assert "private" not in str(error.value)
    wire.stopped, wire.offset = False, 0
    with pytest.raises(player_playtest.PlaytestError):
        wire.pipe({"action": "observe"})
    assert len(wire.commands) == int(failure in {"postwrite", "short", "postreply"})
    if failure == "postreply":
        assert [row["kind"] for row in wire.rows] == ["admitted", "written", "replied", "incomplete"]


@pytest.mark.parametrize("blocked", ["writer", "partial_reply", "late_ready"])
def test_deadline_pipe_bounds_waits_on_both_descriptors(monkeypatch, broker_wire, blocked):
    wire = broker_wire
    if blocked == "writer":
        while wire.writer.write(b"x" * 4096):
            pass
    elif blocked == "partial_reply":
        wire.reply = b'{"ok":'
    selector = player_playtest.selectors.DefaultSelector()
    select = selector.select
    waits = []

    def advance(timeout):
        waits.append(timeout)
        ready = select(0)
        if not ready or blocked == "late_ready":
            wire.offset = 3_000_000_000
        return ready

    monkeypatch.setattr(selector, "select", advance)
    monkeypatch.setattr(player_playtest.selectors, "DefaultSelector", lambda: selector)
    with pytest.raises(player_playtest.PlaytestError):
        wire.pipe({"action": "observe"})
    assert waits and all(0 < delay <= 0.1 for delay in waits)
    assert len(wire.commands) == int(blocked == "partial_reply")
    assert wire.rows[-1]["kind"] == ("incomplete" if blocked == "partial_reply" else "refused")


@pytest.mark.parametrize("reply", [b'{"ok":true}\n{}\n', b'{"ok":false,"ok":true}\n', b'{"ok":1}\n',
                                   b'{"ok":true,"ready":false}\n', b'{"ok":true,"view":{}}\n',
                                   b'{"ok":false,"ready":true}\n', b'broken\n'])
def test_deadline_pipe_rejects_ambiguous_replies(broker_wire, reply):
    broker_wire.reply = reply
    broker = SeatBrowserBroker(broker_wire.pipe, 3)
    second, _ = broker.bind(2, "second")
    with pytest.raises(player_playtest.PlaytestError):
        second({"action": "key", "key": "Space"})
    assert broker_wire.rows[-1]["kind"] == "incomplete"
    assert broker_wire.commands == [{"action": "switch_seat", "seat": 2}]


@pytest.mark.parametrize("number", [b"NaN", b"1e999"])
def test_deadline_pipe_rejects_nonfinite_frame_metadata(broker_wire, number):
    view = observation()["view"]
    view.update(ordinal=1, extra="bad_number")
    frame = json.dumps({"ok": True, "view": view}).encode()
    broker_wire.reply = frame.replace(b'"bad_number"', number) + b"\n"
    with pytest.raises(player_playtest.PlaytestError):
        broker_wire.pipe({"action": "observe"})
    assert broker_wire.rows[-1]["kind"] == "incomplete"


@pytest.mark.parametrize("command", [{"action": "private"}, {"action": "tap", "x": float("nan")},
                                     {"action": "key", "key": "x" * 4096}])
def test_deadline_pipe_refuses_unknown_or_unsafe_commands(broker_wire, command):
    with pytest.raises(player_playtest.PlaytestError):
        broker_wire.pipe(command)
    assert not broker_wire.commands and "private" not in json.dumps(broker_wire.rows)


@pytest.mark.parametrize("seat,ordinal", [(2, 8), (1, 7)])
def test_deadline_pipe_never_delivers_misattributed_or_repeated_frame(broker_wire, seat, ordinal):
    broker = SeatBrowserBroker(broker_wire.pipe, 3)
    first, receipt = broker.bind(1, "first")
    for who, number in [(1, 7), (seat, ordinal)]:
        view = observation(seat=who)["view"]
        view["ordinal"] = number
        broker_wire.reply = json.dumps({"ok": True, "view": view}).encode() + b"\n"
        if not broker_wire.commands:
            assert first({"action": "observe"})["ok"]
        else:
            with pytest.raises(player_playtest.PlaytestError):
                first({"action": "observe"})
    assert receipt()["ordinals"] == [7]
    assert broker_wire.rows[-1]["kind"] == "incomplete"


def test_deadline_pipe_refuses_unsolicited_data_before_writing(broker_wire):
    broker_wire.replies.write(b'{"ok":true}\n')
    with pytest.raises(player_playtest.PlaytestError):
        broker_wire.pipe({"action": "key", "key": "Enter"})
    assert not broker_wire.commands
    assert broker_wire.rows[-1]["kind"] == "refused"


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
    assert isinstance(screenshot, ToolImage)
    assert screenshot.on_flushed is None
    assert screenshot.info == {
        "observation": 1, "viewport": {"width": 390, "height": 844},
        "visible_text": "Rules. Choose how to play.", "view": 1, "views": 3,
    }
    assert screenshot.url.startswith("data:image/jpeg;base64,")
    assert "error" in controls.call("tap", {"x": 390, "y": 1})
    assert "error" in controls.call("tap", {"x": 1, "y": 1, "selector": "body"})
    rejected = controls.call("tap", {"x": 1, "y": 1})
    assert isinstance(rejected, dict)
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


@pytest.mark.parametrize("mode,role,seat,switch,wait,same_device", [
    ("computer", "starter", 1, False, False, False),
    ("pass_and_play", "starter", 1, False, False, True),
    ("multiplayer", "guest", 1, False, False, False),
    ("multiplayer", "starter", None, False, False, False),
    ("multiplayer", "guest", 4, False, False, False),
    ("multiplayer", "guest", 2, True, False, False),
    ("multiplayer", "guest", 2, True, True, False),
])
def test_extended_online_review_requires_ordinary_exact_fixed_seat(mode, role, seat, switch, wait, same_device):
    with pytest.raises(ValueError, match="extended"):
        player_playtest.review_lane(
            "test-runner", lambda _: observation(), mode=mode, players=3,
            instructions="Fixed reviewer rubric", allow_seat_switch=switch, wait_for_turn=wait,
            long_same_device=same_device, long_fixed_online_role=role, long_fixed_online_seat=seat,
            record_action_usage=lambda _: None,
        )


@pytest.mark.parametrize("role,seat", [("starter", 1), ("guest", 2)])
@pytest.mark.parametrize("wait", [False, True])
def test_extended_online_review_preserves_seat_and_action_citations(monkeypatch, role, seat, wait):
    usage = {}

    def browser(_):
        return observation(seat=seat)

    def run(user, instructions, prompt, **options):
        assert json.loads(prompt) == {"mode": "multiplayer", "players": 3}
        assert (options["long_fixed_online_role"], options["long_fixed_online_seat"]) == (role, seat)
        assert options["security_review"] and not options["web_search"]
        assert options["long_fixed_online_wait"] is wait
        tools = {"observe", "tap", "drag", "scroll", "key"}
        if wait:
            tools.add("wait_for_turn")
        assert {tool["name"] for tool in options["tools"]} == tools
        assert all(tool["inputSchema"] == player_playtest.record() for tool in options["tools"]
                   if tool["name"] in {"observe", "wait_for_turn"})
        call = options["call_tool"]
        call("observe", {})
        for _ in range(1599):
            call("wait_for_turn" if wait else "observe", {})
        assert "action limit" in call("observe", {})["error"]
        assessment = report()
        assessment["grades"]["feedback"]["observations"] = [1600]
        return json.dumps(assessment)

    monkeypatch.setattr(player_playtest, "run_codex", run)
    result = player_playtest.review_lane(
        "test-runner", browser, mode="multiplayer", players=3,
        instructions="Fixed reviewer rubric", wait_for_turn=wait,
        long_fixed_online_role=role, long_fixed_online_seat=seat,
        record_action_usage=usage.update,
    )
    assert result.observations == 1600
    assert usage == {"review_action_limit": 1600, "actions_dispatched": 1600, "action_limit_reached": True}
    assert not player_playtest.REPORT_VALIDATOR.is_valid(result.assessment)


def opening_review(browser, record, usage, **overrides):
    options = dict(mode="multiplayer", players=3, instructions="Fixed reviewer rubric",
                   wait_for_turn=True, long_fixed_online_role="guest", long_fixed_online_seat=2,
                   record_action_usage=usage.update, record_opening=record)
    return player_playtest.review_lane("test-runner", browser, **{**options, **overrides})


@pytest.mark.parametrize("overrides", [
    {"wait_for_turn": False},
    {"long_fixed_online_role": None, "long_fixed_online_seat": None},
    {"record_opening": True},
    {"record_action_usage": False},
])
def test_opening_requires_long_fixed_wait_and_trusted_callback(monkeypatch, overrides):
    monkeypatch.setattr(player_playtest, "run_codex", lambda *a, **kw: pytest.fail("unexpected session"))
    with pytest.raises(ValueError, match="Opening evidence"):
        opening_review(None, lambda _: None, {}, **overrides)


@pytest.mark.parametrize("read,grade", [("observe", 5), ("wait_for_turn", None)])
def test_opening_is_private_and_bound_to_the_next_flushed_read(monkeypatch, read, grade):
    events, commands, usage = [], [], {}
    opening = {"grade": grade, "observations": [1], "evidence": "Private assessment \U0001f3b2"}
    digest = sha256(b"\xff\xd8\xffframe").hexdigest()
    following = b"\xff\xd8\xffnext"

    def browser(command):
        commands.append(command)
        reply = observation(seat=2)
        if len(commands) == 3:
            assert [event["kind"] for event in events] == ["submitted"]
            reply["view"]["screenshot"]["data"] = base64.b64encode(following).decode()
        return reply

    def run(user, instructions, prompt, **options):
        assert json.loads(prompt) == {"mode": "multiplayer", "players": 3}
        tools = {tool["name"]: tool["inputSchema"] for tool in options["tools"]}
        assert set(tools) == {"observe", "wait_for_turn", "tap", "drag", "scroll", "key"}
        assert tools["observe"] == tools["wait_for_turn"]
        assert tools["observe"]["required"] == ["opening"]
        call = options["call_tool"]
        call("observe", {"opening": None}).on_flushed(100)
        call("tap", {"x": 1, "y": 1})
        image = call(read, {"opening": opening})
        assert image.info["observation"] == 2 and "Private" not in repr(image)
        assert len(events) == 1
        image.on_flushed(player_playtest.time.monotonic_ns())
        assert len(events) == 2
        with pytest.raises(player_playtest.PlaytestError, match="Unexpected opening"):
            image.on_flushed(player_playtest.time.monotonic_ns())
        if grade is None:
            rejected = call("observe", {"opening": {**opening, "grade": 4}})
            assert "error" in rejected and "Private" not in repr(rejected)
            assert len(events) == 2
            assert call("observe", {"opening": None}).on_flushed is None
        return json.dumps(report())

    monkeypatch.setattr(player_playtest, "run_codex", run)
    result = opening_review(browser, events.append, usage)
    assert result.assessment == report()
    assert commands[:3] == [{"action": "observe"}, {"action": "tap", "x": 1, "y": 1}, {"action": read}]
    assert usage["actions_dispatched"] == len(commands) == (4 if grade is None else 3)
    submitted, delivered = events
    assert submitted.pop("monotonic_ns") <= delivered.pop("monotonic_ns")
    binding = {"seat": 2, "players": 3, "action": 3, "tool": read}
    assert submitted == {**binding, "kind": "submitted", "opening": opening, "observations_before": 1,
                         "citations": [{"observation": 1, "image_sha256": digest, "action": 1,
                                        "tool": "observe", "monotonic_ns": 100}]}
    assert delivered == {**binding, "kind": "delivered", "observation": 2,
                         "image_sha256": sha256(following).hexdigest()}


def test_opening_cannot_be_submitted_after_the_action_cap(monkeypatch):
    events, usage = [], {}

    def run(*args, call_tool, **kwargs):
        call_tool("observe", {"opening": None}).on_flushed(100)
        opening = {"grade": 4, "observations": [1], "evidence": "Private"}
        assert "action limit" in call_tool("wait_for_turn", {"opening": opening})["error"]
        return json.dumps(report())

    monkeypatch.setattr(player_playtest, "LONG_FIXED_ONLINE_ACTIONS", 1)
    monkeypatch.setattr(player_playtest, "run_codex", run)
    opening_review(lambda _: observation(seat=2), events.append, usage)
    assert events == []
    assert usage == {"review_action_limit": 1, "actions_dispatched": 1, "action_limit_reached": True}


@pytest.mark.parametrize("invalid", [
    {"grade": True}, {"grade": 1.0}, {"grade": 6}, {"evidence": " "}, {"evidence": "x" * 601},
    {"observations": []}, {"observations": [1.0]}, {"observations": [1, 1]}, {"observations": [2]},
    {"seat": 1}, {"evidence": "invalid \ud800"}, {"evidence": "\udfff"},
])
def test_opening_rejects_invalid_attempt_without_retry_or_browser_dispatch(monkeypatch, invalid):
    events, usage = [], {}

    def run(*args, call_tool, **kwargs):
        opening = {"grade": 4, "observations": [1], "evidence": "Private assessment"}
        call_tool("observe", {"opening": None}).on_flushed(100)
        for entry in ({**opening, **invalid}, opening):
            assert "error" in call_tool("wait_for_turn", {"opening": entry})
        return json.dumps(report())

    monkeypatch.setattr(player_playtest, "run_codex", run)
    opening_review(lambda _: observation(seat=2), events.append, usage)
    assert events == [] and usage["actions_dispatched"] == 1


@pytest.mark.parametrize("failure", ["interrupted", "wrong_seat", "rejected", "recorder", "unsent"])
def test_opening_never_confirms_an_unflushed_or_failed_read(monkeypatch, failure):
    events, usage = [], {}

    def record(event):
        events.append(event)
        if failure == "recorder":
            raise RuntimeError("Private diagnostic")

    def browser(command):
        if events and failure == "rejected":
            return {"ok": False}
        return observation(seat=1 if events and failure == "wrong_seat" else 2)

    def run(*args, call_tool, **kwargs):
        call_tool("observe", {"opening": None}).on_flushed(100)
        call_tool("observe", {"opening": {"grade": 3, "observations": [1], "evidence": "Private"}})
        if failure == "interrupted":
            raise player_playtest.PlaytestError("Transport interrupted")
        return json.dumps(report())

    monkeypatch.setattr(player_playtest, "run_codex", run)
    if failure in {"rejected", "unsent"}:
        opening_review(browser, record, usage)
    else:
        with pytest.raises(player_playtest.PlaytestError) as error:
            opening_review(browser, record, usage)
        assert "diagnostic" not in str(error.value)
    assert [event["kind"] for event in events] == ["submitted"]
    assert usage["actions_dispatched"] == (1 if failure == "recorder" else 2)


@pytest.mark.parametrize("failure_at,failure", [
    (10, "short"), (10, "flush"), (13, "short"), (13, "flush"), (13, "no_write"), (None, None),
])
def test_opening_transport_confirms_each_full_flush_before_next_rpc(monkeypatch, failure_at, failure):
    from game_platform import game_builder_codex as transport

    events, usage, flushed, receipts = [], {}, [], []
    clock = 0

    class Pipe:
        def write(self, frame):
            assert frame.endswith(b"\n")
            assert not any(private in frame for private in (
                b"Private", b"on_flushed", b"opening", b"monotonic_ns", b"image_sha256", b"private_state",
            ))
            self.identifier = json.loads(frame)["id"]
            if self.identifier == failure_at:
                if failure == "short":
                    return len(frame) - 1
                if failure == "no_write":
                    return None
            return len(frame)

        def flush(self):
            nonlocal clock
            if self.identifier == failure_at and failure == "flush":
                raise BrokenPipeError
            if self.identifier == 13:
                assert [event["kind"] for event in events] == ["submitted"]
            clock += 10
            flushed.append(self.identifier)

    def run(user, instructions, prompt, **options):
        calls = iter([
            ("observe", {"opening": None}), ("tap", {"x": 1, "y": 1}),
            ("wait_for_turn", {"opening": None}),
            ("observe", {"opening": {"grade": 4, "observations": [2, 1], "evidence": "Private"}}),
        ])

        def read(deadline):
            nonlocal clock
            clock += 1
            if len(flushed) == 5:
                assert [event["kind"] for event in events] == ["submitted", "delivered"]
                raise transport.CodexSessionLost("Interrupted immediately after flush")
            tool, args = next(calls)
            return {"method": "item/tool/call", "id": 9 + len(flushed),
                    "params": {"threadId": "t", "tool": tool, "arguments": args}}

        session = transport.Session.__new__(transport.Session)
        session.process = SimpleNamespace(stdin=Pipe())
        session.on_tool_call = options["on_tool_call"]
        session.allowed_tools = {tool["name"] for tool in options["tools"]}
        session.read = read
        return session.run_turn("t", 3, prompt, None, "medium", options["call_tool"], False,
                                transport.time.monotonic() + 2400)

    monkeypatch.setattr(transport.time, "monotonic_ns", lambda: clock)
    monkeypatch.setattr(player_playtest, "run_codex", run)
    with pytest.raises(transport.CodexSessionLost):
        opening_review(lambda _: observation(seat=2), events.append, usage, record_tool_event=receipts.append)
    assert receipts[-1]["kind"] == "final" and not receipts[-1]["returned"]
    assert receipts[-1]["pending"] == (failure_at - 9 if failure else None)
    assert [row["monotonic_ns"] for row in receipts if row["kind"] == "flushed"] == [
        21, 32, 43, 54,
    ][:len(flushed) - 1]
    assert usage["review_action_limit"] == 1600
    assert usage["actions_dispatched"] == (1 if failure_at == 10 else 4)
    if failure_at == 10:
        assert not events and flushed == [3]
        return
    assert [row["kind"] for row in events] == (["submitted"] if failure else ["submitted", "delivered"])
    assert events[0]["monotonic_ns"] == 44
    assert [(row["observation"], row["action"], row["tool"], row["monotonic_ns"])
            for row in events[0]["citations"]] == [(2, 3, "wait_for_turn", 43), (1, 1, "observe", 21)]
    if failure:
        assert flushed == [3, 10, 11, 12]
    else:
        assert events[1]["monotonic_ns"] == 54


def test_private_tool_receipts_pair_all_replies_without_changing_frames(monkeypatch):
    from game_platform import game_builder_codex as transport

    class Pipe:
        def __init__(self):
            self.frames = []

        def write(self, frame):
            self.frames.append(frame)
            return len(frame)

        def flush(self):
            pass

    def run(user, instructions, prompt, **options):
        calls = [
            ("private-unregistered", {}), ("tap", {"x": 1, "y": 2}), ("observe", {}),
            ("tap", {"x": 2, "y": 1}), ("key", {"key": "Enter"}),
        ]
        events = iter([
            *[{"method": "item/tool/call", "id": f"private-{index}",
               "params": {"threadId": "private-thread", "tool": tool, "arguments": args}}
              for index, (tool, args) in enumerate(calls)],
            {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": json.dumps(report())}}},
            {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        ])
        session = transport.Session.__new__(transport.Session)
        session.process = SimpleNamespace(stdin=pipe)
        session.read = lambda deadline: next(events)
        session.request = lambda *_: {
            "thread": {"id": "private-thread"}, "model": transport.MODEL, "approvalPolicy": "never",
            "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": [],
        }
        return session.run(instructions, prompt, **options)

    def browser(command):
        return observation() if command["action"] == "observe" else {"ok": command["action"] == "key"}

    monkeypatch.setattr(player_playtest, "run_codex", run)
    rows = []
    messages = []
    for recorder in (None, rows.append):
        pipe = Pipe()
        result = player_playtest.review_lane("test", browser, mode="multiplayer", players=3,
                                             instructions="Private", record_tool_event=recorder)
        assert result.observations == 1
        messages.append(pipe.frames)
    assert messages[0] == messages[1]
    assert [row["kind"] for row in rows] == ["admitted", "flushed"] * 5 + ["final"]
    assert [row["call"] for row in rows[:-1]] == [i for i in range(1, 6) for _ in range(2)]
    assert [row["tool"] for row in rows[:-1:2]] == [None, "tap", "observe", "tap", "key"]
    assert [(row["outcome"], row["actions_dispatched"], row["observations"]) for row in rows[1::2]] == [
        ("denied", 0, 0), ("error", 0, 0), ("image", 1, 1), ("error", 2, 1), ("text", 3, 1),
    ]
    assert rows[5]["image_sha256"] == sha256(b"\xff\xd8\xffframe").hexdigest()
    assert rows[-1]["returned"] and rows[-1]["pending"] is None and rows[-1]["calls"] == 5
    assert all(value is None or type(value) in (bool, int) or value in {
        "admitted", "flushed", "final", "tap", "observe", "key", "denied", "error", "image", "text",
        rows[5]["image_sha256"],
    } for row in rows for value in row.values())


@pytest.mark.parametrize("params,failure,actions,observations", [
    ({"threadId": "t", "tool": "unavailable", "arguments": {}}, "interrupt", 0, 0),
    ({"threadId": "t", "tool": "tap", "arguments": {}}, "interrupt", 0, 0),
    ({"threadId": "t", "tool": "observe", "arguments": {}}, "interrupt", 1, 1),
    ({"threadId": "t", "tool": "observe", "arguments": {}}, "recorder", 1, 1),
    ([], "malformed", 0, 0),
    ({"threadId": "t", "arguments": {}}, "malformed", 0, 0),
    ({"threadId": "t", "tool": []}, "malformed", 0, 0),
    ({"threadId": "t", "tool": "observe"}, "malformed", 0, 0),
])
def test_unconfirmed_tool_reply_remains_pending(monkeypatch, params, failure, actions, observations):
    from game_platform import game_builder_codex as transport

    rows, usage = [], {}

    def record(row):
        if failure == "recorder" and row["kind"] == "flushed":
            raise ValueError("private diagnostic")
        rows.append(row)

    class Pipe:
        def write(self, frame):
            self.identifier = json.loads(frame)["id"]
            return len(frame)

        def flush(self):
            if self.identifier == 10 and failure == "interrupt":
                raise KeyboardInterrupt

    def run(user, instructions, prompt, **options):
        session = transport.Session.__new__(transport.Session)
        session.process = SimpleNamespace(stdin=Pipe())
        session.on_tool_call = options["on_tool_call"]
        session.allowed_tools = {item["name"] for item in options["tools"]}
        messages = iter([{"method": "item/tool/call", "id": 10, "params": params}])
        session.read = lambda _: next(messages)
        return session.run_turn("t", 3, prompt, None, "medium", options["call_tool"], False,
                                transport.time.monotonic() + 900)

    monkeypatch.setattr(player_playtest, "run_codex", run)
    expected = {"interrupt": KeyboardInterrupt, "malformed": transport.CodexFrameError,
                "recorder": player_playtest.PlaytestError}
    with pytest.raises(expected[failure]) as error:
        player_playtest.review_lane("test", lambda _: observation(), mode="computer", players=3,
                                    instructions="Private", record_tool_event=record,
                                    record_action_usage=usage.update)
    assert "private diagnostic" not in str(error.value)
    assert [row["kind"] for row in rows] == ["admitted", "final"]
    assert rows[-1]["pending"] == rows[0]["call"] == 1 and not rows[-1]["returned"]
    assert rows[-1]["actions_dispatched"] == usage["actions_dispatched"] == actions
    assert rows[-1]["observations"] == observations


@pytest.mark.parametrize("identity", [{}, {"id": True}, {"id": None}, {"id": {}}, {"id": []}, {"id": 1.5}])
def test_malformed_rpc_id_records_admission_before_rejecting_dispatch(identity, monkeypatch):
    from game_platform import game_builder_codex as transport

    session = transport.Session.__new__(transport.Session)
    session.allowed_tools = {"observe"}
    rows = []
    controls = player_playtest.PlayerControls(lambda _: pytest.fail("Dispatched malformed RPC"), "computer")
    session.on_tool_call = player_playtest._ToolReceipts(controls, rows.append).admit
    request = {**identity, "method": "item/tool/call",
               "params": {"threadId": "t", "tool": "observe", "arguments": {}}}
    monkeypatch.setattr(session, "read", lambda _: request)
    monkeypatch.setattr(session, "send", lambda event: None)
    with pytest.raises(transport.CodexFrameError):
        session.run_turn("t", 3, "prompt", None, "medium", controls.call, False, transport.time.monotonic() + 900)
    assert [row["kind"] for row in rows] == ["admitted"]
    assert controls.actions == 0


@pytest.mark.parametrize("assignment", [(2, 3), (1, 4)])
@pytest.mark.parametrize("wait", [False, True])
def test_extended_online_observation_rejects_wrong_seat_or_roster(assignment, wait):
    controls = player_playtest.PlayerControls(
        lambda _: observation(), "multiplayer", fixed_online=assignment, wait_for_turn=wait,
    )
    with pytest.raises(player_playtest.PlaytestError, match="assigned reviewer seat"):
        controls.call("observe", {})
    assert controls.view is None and controls.observations == 0


def test_restricted_fixed_online_transport_deadline(monkeypatch):
    from game_platform import game_builder_codex as transport

    session = transport.Session.__new__(transport.Session)
    thread = {"thread": {"id": "test"}, "model": transport.MODEL, "approvalPolicy": "never",
              "sandbox": {"type": "readOnly"}, "runtimeWorkspaceRoots": []}
    monkeypatch.setattr(transport.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(session, "initialize", lambda: None)
    monkeypatch.setattr(session, "request", lambda *args: thread)

    def run_turn(thread_id, request_id, prompt, schema, effort, call_tool, web_search, deadline, inputs):
        assert deadline == 2500
        assert json.loads(prompt) == {"mode": "multiplayer", "players": 4}
        return "done"

    monkeypatch.setattr(session, "run_turn", run_turn)
    prompt = '{"mode":"multiplayer","players":4}'
    tools = [{"name": name} for name in ("observe", "tap", "drag", "scroll", "key")]
    assert session.run("Rubric", prompt, tools=tools, security_review=True,
                       long_fixed_online_role="guest", long_fixed_online_seat=4) == "done"
    wait_tools = [*tools, {"name": "wait_for_turn"}]
    assert session.run("Rubric", prompt, tools=wait_tools, security_review=True,
                       long_fixed_online_role="guest", long_fixed_online_seat=4, long_fixed_online_wait=True) == "done"
    with pytest.raises(ValueError, match="one restricted fixed online"):
        session.run("Rubric", prompt, tools=wait_tools, security_review=True,
                    long_fixed_online_role="guest", long_fixed_online_seat=4)
    with pytest.raises(ValueError, match="one restricted fixed online"):
        session.run("Rubric", prompt, tools=[*wait_tools, wait_tools[-1]], security_review=True,
                    long_fixed_online_role="guest", long_fixed_online_seat=4, long_fixed_online_wait=True)
    with pytest.raises(ValueError, match="exact fixed online role and seat"):
        session.run("Rubric", prompt, tools=wait_tools, security_review=True, long_fixed_online_wait=True)
    with pytest.raises(ValueError, match="exact fixed role and seat"):
        session.run("Rubric", prompt, tools=tools, security_review=True,
                    long_fixed_online_role="starter", long_fixed_online_seat=4)
    with pytest.raises(ValueError, match="one restricted fixed online"):
        session.run("Rubric", prompt, tools=tools, security_review=True, advance=lambda _: None,
                    long_fixed_online_role="guest", long_fixed_online_seat=4)
