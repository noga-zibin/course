"""Run one blind Portal playtest using the isolated Build Codex transport."""
from __future__ import annotations

import base64
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
import re
import selectors
import stat
import time

from jsonschema import Draft202012Validator

from .game_builder_codex import ToolImage, run_codex

MODES = ("computer", "pass_and_play", "multiplayer")
KEYS = ("Enter", "Escape", "Tab", "Shift+Tab", "Space",
        "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
        "PageUp", "PageDown", "Home", "End")
MAX_REPLY_BYTES = 2_000_000
MAX_IMAGE_BYTES = 1_200_000
MAX_VISIBLE_TEXT = 12_000
MAX_ACTIONS = 800
LONG_SAME_DEVICE_ACTIONS = 4500
LONG_FIXED_ONLINE_ACTIONS = 1600


class PlaytestError(RuntimeError):
    pass


def record(**fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def integer(minimum, maximum):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def string(maximum):
    return {"type": "string", "maxLength": maximum}


POINT = record(x=integer(0, 4095), y=integer(0, 4095))
ACTION_SCHEMAS = {
    "wait_for_turn": ("Wait briefly for your assigned online Portal board to be ready or the result, then observe that viewport. A timeout still returns a current screenshot. This does not play a move.", record()),
    "observe": ("Read the current Portal screenshot and the text visible in this viewport.", record()),
    "tap": ("Tap a point in the current viewport using its screenshot coordinates.", POINT),
    "drag": ("Drag a visible game object between two points in the current viewport.",
             record(**{"from": POINT, "to": POINT})),
    "scroll": ("Scroll from a point in the current viewport.",
               record(**POINT["properties"], deltaX=integer(-1200, 1200), deltaY=integer(-1200, 1200))),
    "key": ("Press a navigation or activation key in the current Portal view.",
            record(key={"type": "string", "enum": list(KEYS)})),
    "switch_seat": ("Switch between entitled Portal views in a multiplayer review. "
                    "Use the ordinary on-screen pass-and-play handoff in a shared view.",
                    record(seat=integer(1, 10))),
}
ACTION_VALIDATORS = {name: Draft202012Validator(schema) for name, (_, schema) in ACTION_SCHEMAS.items()}

OBSERVATIONS = {"type": "array", "items": integer(1, MAX_ACTIONS), "maxItems": 12}
SCORE = record(grade={"anyOf": [integer(1, 5), {"type": "null"}]}, evidence=string(600),
               observations=OBSERVATIONS)
FINDING = record(
    severity={"type": "string", "enum": ["blocker", "major", "polish"]},
    action=string(500), observed=string(700), expected=string(700),
    observations={**OBSERVATIONS, "minItems": 1},
)
REPORT = record(
    grades=record(onboarding=SCORE, control_clarity=SCORE, feedback=SCORE, match_flow=SCORE),
    findings={"type": "array", "items": FINDING, "maxItems": 20},
    rules={"type": "string", "enum": ["used", "skipped", "unavailable"]},
    walkthrough={"type": "string", "enum": ["finished", "partly_used", "skipped", "unavailable"]},
    result=string(500),
    incomplete_reason=string(600),
)
REPORT_VALIDATOR = Draft202012Validator(REPORT)


def extended_report(action_limit):
    schema = deepcopy(REPORT)
    entries = [*schema["properties"]["grades"]["properties"].values(),
               schema["properties"]["findings"]["items"]]
    for entry in entries:
        observations = entry["properties"]["observations"]
        observations["items"] = integer(1, action_limit)
    return schema


class BrowserPipe:
    """Bound the trusted host's line protocol. Nothing here is a model tool."""

    def __init__(self, reader, writer, *, timeout=30):
        self.reader = reader
        self.writer = writer
        self.timeout = timeout
        self.buffer = bytearray()

    def __call__(self, command):
        try:
            self.writer.write(json.dumps(command).encode() + b"\n")
            self.writer.flush()
            deadline = time.monotonic() + self.timeout
            with selectors.DefaultSelector() as selector:
                selector.register(self.reader, selectors.EVENT_READ)
                while True:
                    end = self.buffer.find(b"\n")
                    if end > MAX_REPLY_BYTES or len(self.buffer) > MAX_REPLY_BYTES:
                        raise PlaytestError("Browser reply exceeded its limit.")
                    if end >= 0:
                        response = json.loads(self.buffer[:end])
                        del self.buffer[:end + 1]
                        return response
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise PlaytestError("Browser reply timed out.")
                    chunk = os.read(self.reader.fileno(), 65536)
                    if not chunk:
                        raise PlaytestError("Browser closed before providing a reply.")
                    self.buffer.extend(chunk)
        except (OSError, UnicodeError, ValueError) as exc:
            raise PlaytestError("Browser protocol failed.") from exc


class DeadlineBrowserPipe:
    """Optional exclusive host callable for one SeatBrowserBroker.

    Supply fresh binary subprocess pipes. The broker lock serializes every
    call, including switches and probes. Never mix buffered I/O with this
    callable. A failed switch leaves the active seat unknown until another
    explicit switch succeeds. The caller must handle a blocked action if
    the broker still considers the old seat selected. A cached broker.ready()
    result makes no host call and cannot establish authority to dispatch.

    Bind private dispatch events to the run independently. Sequence counts
    attempts, dispatch numbers count seat actions only (including the final
    observe after waiting). Only a written event confirms a full pipe write.
    A reply cannot certify server acceptance, reviewer delivery or a pause.
    Callbacks must be prompt. Any exception or missing completion invalidates
    the stream, even if a previous event was already recorded.

    record_wire adds private SHA-256 digests of both LF-terminated frames.
    Pair replied rows with timed host_reply records by sequence and both
    hashes, including unsuccessful switches. Never publish these digests
    to players. A command may contain a single guessable key.
    """

    def __init__(self, reader, writer, *, players, deadline_ns, stop_requested, timeout=30, record_dispatch=None,
                 record_wire=False):
        if (type(players) is not int or not 2 <= players <= 10 or type(deadline_ns) is not int
                or type(timeout) not in (float, int) or not 0 < timeout < float("inf")
                or not callable(stop_requested) or record_dispatch is not None and not callable(record_dispatch)
                or type(record_wire) is not bool or record_wire and record_dispatch is None):
            raise ValueError("Expected a bounded broker pipe and stop predicate.")
        self.reader, self.writer = reader, writer
        self._deadline = deadline_ns
        self._timeout = int(timeout * 1_000_000_000)
        self._stop = stop_requested
        self._record = record_dispatch
        self._record_wire = record_wire
        self._players = players
        self._active: int | None = 1
        self._dispatches = {seat: 0 for seat in range(1, players + 1)}
        self._sequence = self._ordinal = 0
        self._blocked = False
        if not all(stat.S_ISFIFO(os.fstat(pipe.fileno()).st_mode) for pipe in (reader, writer)):
            raise ValueError("The broker requires two dedicated pipes.")
        self._limit = min(4096, os.fpathconf(writer.fileno(), "PC_PIPE_BUF"))
        os.set_blocking(reader.fileno(), False)
        os.set_blocking(writer.fileno(), False)

    def _check(self, deadline):
        stopped = self._stop()
        now = time.monotonic_ns()
        if stopped is not False or now >= deadline:
            raise PlaytestError("Browser dispatch stopped or expired.")
        return now

    def _emit(self, kind, row, stamp, **extra):
        if self._record is not None:
            try:
                self._record({**row, "kind": kind, "monotonic_ns": stamp, **extra})
            except Exception:
                self._record = None
                raise PlaytestError("Private browser dispatch recording failed.") from None

    def _exchange(self, frame, deadline, row):
        reader, writer = self.reader.fileno(), self.writer.fileno()
        data = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(reader, selectors.EVENT_READ)
            selector.register(writer, selectors.EVENT_WRITE)
            while True:
                remaining = (deadline - self._check(deadline)) / 1_000_000_000
                ready = selector.select(min(remaining, 0.1))
                if not ready:
                    continue
                if "write_ns" not in row:
                    if any(key.fd == reader for key, _ in ready):
                        raise PlaytestError("Unexpected data before browser command.")
                    # No buffered flush or retries. A nonblocking pipe write
                    # within PIPE_BUF must send the entire frame atomically.
                    row["write_ns"] = self._check(deadline)
                    size = os.write(writer, frame)
                    written = self._check(deadline)
                    if size != len(frame):
                        raise PlaytestError("Incomplete browser command.")
                    if self._record_wire:
                        row["command_sha256"] = sha256(frame).hexdigest()
                    self._emit("written", row, written)
                    selector.unregister(writer)
                    continue
                self._check(deadline)
                chunk = os.read(reader, 65536)
                self._check(deadline)
                if not chunk or len(data) + len(chunk) > MAX_REPLY_BYTES:
                    raise PlaytestError("Incomplete or oversized browser reply.")
                data.extend(chunk)
                if b"\n" in chunk:
                    if data.find(b"\n") != len(data) - 1 or selector.select(0):
                        raise PlaytestError("Unexpected trailing browser output.")
                    if self._record_wire:
                        # Match the timed host's exact LF-terminated frame. Do
                        # not reserialize the JSON or expose it to other seats.
                        row["reply_sha256"] = sha256(data).hexdigest()
                    return json.loads(data.decode(), object_pairs_hook=self._unique_fields,
                                      parse_constant=self._finite_float, parse_float=self._finite_float)

    @staticmethod
    def _finite_float(token):
        number = float(token)
        if not math.isfinite(number):
            raise PlaytestError("Invalid browser number.")
        return number

    @staticmethod
    def _unique_fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise PlaytestError("Ambiguous browser reply.")
        return result

    def _validate(self, reply, action, seat):
        if not isinstance(reply, dict) or type(reply.get("ok")) is not bool:
            raise PlaytestError("Invalid browser reply.")
        expected = {"ok"}
        if reply["ok"] and action in ("probe_waiting_seat", "observe"):
            expected.add("ready" if action == "probe_waiting_seat" else "view")
        if reply.keys() != expected:
            raise PlaytestError("Mismatched browser reply.")
        if action == "switch_seat":
            self._active = seat if reply["ok"] else None
        if not reply["ok"]:
            return
        if action == "probe_waiting_seat" and type(reply.get("ready")) is not bool:
            raise PlaytestError("Invalid seat probe.")
        if action == "observe":
            view = BrowserObservation.from_reply(reply)
            ordinal = reply["view"].get("ordinal")
            if ((view.seat, view.seats) != (seat, self._players)
                    or type(ordinal) is not int or ordinal <= self._ordinal):
                raise PlaytestError("Unexpected browser frame.")
            self._ordinal = ordinal

    def __call__(self, command):
        if self._blocked:
            raise PlaytestError("Browser pipe is no longer available.")
        # A partial request, recorder failure or interrupt must never let a
        # later request consume this request's reply.
        self._blocked = True
        deadline = min(self._deadline, time.monotonic_ns() + self._timeout)
        self._sequence += 1
        row: dict[str, str | int] = {"sequence": self._sequence}
        try:
            action = command["action"]
            explicit = action in ("switch_seat", "probe_waiting_seat")
            seat = command["seat"] if explicit else self._active
            if (type(action) is not str or type(seat) is not int or seat not in self._dispatches
                    or not explicit and action not in ("observe", "tap", "drag", "scroll", "key")):
                raise PlaytestError("Unknown browser action or seat.")
            row.update(action=action, seat=seat)
            if not explicit:
                self._dispatches[seat] += 1
                row["dispatch"] = self._dispatches[seat]
            frame = json.dumps(command, allow_nan=False).encode() + b"\n"
            if len(frame) > self._limit:
                raise PlaytestError("Oversized browser command.")
            self._emit("admitted", row, self._check(deadline))
            reply = self._exchange(frame, deadline, row)
            self._validate(reply, action, seat)
            if action == "observe" and reply["ok"]:
                row["ordinal"] = self._ordinal
            self._emit("replied", row, self._check(deadline), ok=reply["ok"])
            self._check(deadline)
        except BaseException as exc:
            self._emit("incomplete" if "write_ns" in row else "refused", row, time.monotonic_ns())
            if isinstance(exc, Exception):
                raise PlaytestError("Browser dispatch could not be confirmed.") from None
            raise
        self._blocked = False
        return reply

    def finish_wire(self):
        """Retire a quiescent timed pipe once, after joining all callers.

        Keep the returned receipt separately from the recorded rows. A
        callback that appends a row and then fails cannot produce a receipt.
        The owner still closes the descriptors and witnesses process exit.
        """
        if self._blocked or not self._record_wire or not self._sequence:
            raise PlaytestError("Browser transport cannot be certified.")
        self._blocked = True
        return {"kind": "broker_pipe_closed", "commands": self._sequence, "seats": self._players,
                "deadline_ns": self._deadline}


def verify_timed_replies(dispatches, host_replies, *, deadline_ns: int) -> int:
    """Pair a complete private broker stream with the host_reply subset in file order.

    The caller binds both logs to the same invocation, clock and clean exit.
    This checks transport only. The host's write callback can run after the
    broker reads the reply, so their completion timestamps are independent.
    """
    def require(condition):
        if not condition:
            raise PlaytestError("Incomplete or inconsistent browser transport receipts.")

    require(type(deadline_ns) is int and deadline_ns > 0)
    rows, replies = list(dispatches), list(host_replies)
    require(replies and len(rows) == 3 * len(replies))
    last_reply = last_host = last_ordinal = 0
    selected = 1
    counts = {}
    for index, host in enumerate(replies):
        admitted, written, reply = rows[index * 3:index * 3 + 3]
        for row, kind in zip((admitted, written, reply, host), ("admitted", "written", "replied", "host_reply")):
            require(isinstance(row, dict) and row.get("kind") == kind)
            require(type(row.get("sequence")) is int and row["sequence"] == index + 1)
        require(type(host.get("command_seat")) is int and 1 <= host["command_seat"] <= 10)
        require(host.get("command") in ("observe", "tap", "drag", "scroll", "key", "switch_seat", "probe_waiting_seat"))
        for row in (admitted, written, reply):
            require(type(row.get("seat")) is int and row["seat"] == host["command_seat"])
            require(row.get("action") == host["command"] and type(row.get("monotonic_ns")) is int)
        seat = host["command_seat"]
        if host["command"] in ("switch_seat", "probe_waiting_seat"):
            require(all("dispatch" not in row for row in (admitted, written, reply)))
            if host["command"] == "switch_seat":
                selected = seat if host.get("ok") else None
        else:
            require(selected == seat)
            counts[seat] = counts.get(seat, 0) + 1
            for row in (admitted, written, reply):
                require(type(row.get("dispatch")) is int and row["dispatch"] == counts[seat])
        for key in ("command_sha256", "reply_sha256"):
            require(isinstance(host.get(key), str) and re.fullmatch("[a-f0-9]{64}", host[key]))
            require(host[key] == reply.get(key))
        require(written.get("command_sha256") == host["command_sha256"])
        require(host.get("active") is False and "ordinal" in host)
        require(type(host.get("ok")) is bool and reply.get("ok") is host["ok"])
        ordinal = host["ordinal"]
        if host["ok"] and host["command"] == "observe":
            require(type(ordinal) is int and ordinal > last_ordinal and type(reply.get("ordinal")) is int)
            last_ordinal = ordinal
        else:
            require(ordinal is None)
        require(reply.get("ordinal") == ordinal)
        for key in ("received_ns", "written_ns"):
            require(isinstance(host.get(key), str) and re.fullmatch("[1-9][0-9]{0,19}", host[key]))
        start, end = int(host["received_ns"]), int(host["written_ns"])
        require(type(written.get("write_ns")) is int and type(reply.get("write_ns")) is int
                and written["write_ns"] == reply["write_ns"])
        require(last_reply <= admitted["monotonic_ns"] <= written["write_ns"] <= written["monotonic_ns"]
                <= reply["monotonic_ns"] < deadline_ns)
        require(last_host <= start <= end < deadline_ns and written["write_ns"] <= start <= reply["monotonic_ns"])
        last_reply, last_host = reply["monotonic_ns"], end
    return len(replies)


def verify_closed_transport(dispatches, host_events, broker_close, *, players: int, deadline_ns: int) -> int:
    """Require both independent counts, even when both logs lost the same tail.

    Pass the complete private host events in order and the returned finish_wire
    receipt. Bind the invocation, successful exits and delivery logs separately.
    """
    if (type(players) is not int or not 2 <= players <= 10 or type(deadline_ns) is not int
            or not isinstance(broker_close, dict) or type(broker_close.get("commands")) is not int
            or type(broker_close.get("deadline_ns")) is not int or type(broker_close.get("seats")) is not int
            or broker_close != {"kind": "broker_pipe_closed", "commands": broker_close["commands"],
                                "seats": players, "deadline_ns": deadline_ns}):
        raise PlaytestError("Missing or inconsistent broker closure.")
    replies = []
    closed = False
    for row in host_events:
        if not isinstance(row, dict):
            raise PlaytestError("Invalid host event.")
        if row.get("kind") == "host_reply":
            if closed or type(row.get("command_seat")) is not int or not 1 <= row["command_seat"] <= players:
                raise PlaytestError("Unexpected host reply.")
            replies.append(row)
        elif row.get("kind") == "host_pipe_closed":
            if (closed or type(row.get("commands")) is not int or type(row.get("seats")) is not int
                    or row != {**broker_close, "kind": "host_pipe_closed", "deadline_ns": str(deadline_ns)}):
                raise PlaytestError("Unexpected host closure.")
            closed = True
    if not closed or broker_close["commands"] != len(replies):
        raise PlaytestError("Missing host closure or replies.")
    return verify_timed_replies(dispatches, replies, deadline_ns=deadline_ns)


@dataclass(frozen=True)
class BrowserObservation:
    width: int
    height: int
    seat: int
    seats: int
    text: str
    screenshot: str

    @classmethod
    def from_reply(cls, reply):
        try:
            view = reply["view"]
            width, height, seat, seats = (view[key] for key in ("width", "height", "seat", "seats"))
            if (not all(type(value) is int for value in (width, height, seat, seats))
                    or not (1 <= width <= 4096 and 1 <= height <= 4096 and 1 <= seat <= seats <= 10)):
                raise ValueError("Invalid viewport")
            text = view["text"]
            image = view["screenshot"]
            mime, encoded = image["mime_type"], image["data"]
            if not isinstance(text, str) or not isinstance(encoded, str) or len(encoded) > 4 * MAX_IMAGE_BYTES // 3:
                raise ValueError("Invalid observation")
            magic = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}[mime]
            decoded = base64.b64decode(encoded, validate=True)
            if len(decoded) > MAX_IMAGE_BYTES or not decoded.startswith(magic):
                raise ValueError("Invalid screenshot")
        except (KeyError, TypeError, ValueError) as exc:
            raise PlaytestError("Browser did not provide a supported player observation.") from exc
        return cls(width, height, seat, seats, text[:MAX_VISIBLE_TEXT], f"data:{mime};base64,{encoded}")

    def model_content(self, number):
        # Deliberately rebuild the boundary. Do not pass a renderer reply or
        # browser diagnostic through, even when a trusted host produced it.
        return ToolImage({
            "observation": number, "viewport": {"width": self.width, "height": self.height},
            "visible_text": self.text, "view": self.seat, "views": self.seats,
        }, self.screenshot)


class PlayerControls:
    def __init__(self, browser, mode, *, allow_seat_switch=False, wait_for_turn=False, long_same_device=False,
                 fixed_online: tuple[int, int] | None = None):
        if long_same_device and (mode != "pass_and_play" or allow_seat_switch or wait_for_turn):
            raise ValueError("The extended budget requires ordinary same-device play.")
        if fixed_online is not None and (mode != "multiplayer" or allow_seat_switch or long_same_device):
            raise ValueError("The extended online budget requires an ordinary fixed online seat.")
        if wait_for_turn and (mode != "multiplayer" or allow_seat_switch):
            raise ValueError("Wait for turn requires a fixed online seat.")
        self.browser = browser
        self.mode = mode
        self.actions = self.observations = 0
        self.action_limit = LONG_SAME_DEVICE_ACTIONS if long_same_device else MAX_ACTIONS
        if fixed_online is not None:
            self.action_limit = LONG_FIXED_ONLINE_ACTIONS
        self.fixed_online = fixed_online
        self.action_limit_reached = False
        self.view = None
        self.names = tuple(name for name in ACTION_SCHEMAS
                           if (name != "switch_seat" or (mode == "multiplayer" and allow_seat_switch))
                           and (name != "wait_for_turn" or wait_for_turn))

    def tools(self):
        return [{"type": "function", "name": name, "description": ACTION_SCHEMAS[name][0],
                 "inputSchema": ACTION_SCHEMAS[name][1]} for name in self.names]

    def call(self, name, args):
        if name not in self.names or not ACTION_VALIDATORS[name].is_valid(args):
            return {"error": "Choose one of the listed Portal actions and its supported arguments."}
        if self.actions >= self.action_limit:
            self.action_limit_reached = True
            return {"error": "The action limit was reached. Record any gaps in the review."}
        if name != "observe" and self.view is None:
            return {"error": "Observe the current Portal view before interacting."}
        if name in {"tap", "scroll", "drag"}:
            points = (args["from"], args["to"]) if name == "drag" else (args,)
            if any(point["x"] >= self.view.width or point["y"] >= self.view.height for point in points):
                return {"error": "Choose points inside the current viewport."}
        if name == "switch_seat" and args["seat"] > self.view.seats:
            return {"error": "That Portal view is unavailable."}
        self.actions += 1
        result = self.browser({"action": name, **args})
        if not isinstance(result, dict) or result.get("ok") is not True:
            return {"error": "The Portal did not accept that interaction. Observe the current view."}
        if name in {"observe", "wait_for_turn"}:
            view = BrowserObservation.from_reply(result)
            if self.fixed_online is not None and (view.seat, view.seats) != self.fixed_online:
                raise PlaytestError("The Portal observation does not belong to the assigned reviewer seat.")
            self.view = view
            self.observations += 1
            return self.view.model_content(self.observations)
        if name == "switch_seat":
            self.view = None
        return {"ok": True}


class _OpeningCapture:
    """Attach one private assessment to an ordinary fixed-seat read."""

    def __init__(self, controls, record_opening):
        self.controls = controls
        self.record = record_opening
        self.receipts = []
        self.attempted = False
        self.pending = None
        score = deepcopy(SCORE)
        score["properties"]["observations"]["items"] = integer(1, controls.action_limit)
        self.schema = record(opening={"anyOf": [score, {"type": "null"}]})
        self.validator = Draft202012Validator(self.schema)

    def tools(self):
        tools = self.controls.tools()
        for tool in tools:
            if tool["name"] in {"observe", "wait_for_turn"}:
                tool["inputSchema"] = self.schema
        return tools

    def emit(self, kind, **fields):
        seat, players = self.controls.fixed_online
        try:
            self.record({"kind": kind, "seat": seat, "players": players, **fields})
        except Exception:
            raise PlaytestError("Private opening evidence could not be recorded.") from None

    def track_read(self, image, tool, submitted):
        digest = sha256(base64.b64decode(image.url.partition(",")[2], validate=True)).hexdigest()
        receipt = {"tool": tool, "action": self.controls.actions,
                   "observation": self.controls.observations, "image_sha256": digest}
        self.pending = receipt

        def flushed(monotonic_ns):
            if self.pending is not receipt:
                raise PlaytestError("Unexpected opening delivery receipt.")
            self.pending = None
            receipt["monotonic_ns"] = monotonic_ns
            if submitted:
                self.emit("delivered", **receipt)
            else:
                self.receipts.append(receipt)

        return ToolImage(image.info, image.url, on_flushed=flushed)

    def call(self, name, args):
        if self.pending is not None:
            raise PlaytestError("Missing opening delivery receipt.")
        if name not in {"observe", "wait_for_turn"}:
            return self.controls.call(name, args)
        invalid = {"error": "Choose one of the listed Portal actions and its supported arguments."}
        opening = args.get("opening") if isinstance(args, dict) else None
        if opening is not None:
            if self.attempted:
                return invalid
            self.attempted = True
        if not self.validator.is_valid(args):
            return invalid
        if self.controls.actions >= self.controls.action_limit:
            return self.controls.call(name, {})
        if opening is not None:
            grade, refs = opening["grade"], opening["observations"]
            try:
                opening["evidence"].encode("utf-8")
            except UnicodeEncodeError:
                return invalid
            if (not self.receipts or not opening["evidence"].strip()
                    or (grade is not None and (type(grade) is not int or not refs))
                    or any(type(i) is not int or i > len(self.receipts) for i in refs)
                    or len(set(refs)) != len(refs)):
                return invalid
            self.emit("submitted", tool=name, action=self.controls.actions + 1,
                      monotonic_ns=time.monotonic_ns(), observations_before=len(self.receipts),
                      opening=deepcopy(opening), citations=[self.receipts[i - 1].copy() for i in refs])
        result = self.controls.call(name, {})
        if isinstance(result, ToolImage) and (opening is not None or not self.attempted):
            return self.track_read(result, name, opening is not None)
        return result


class _ToolReceipts:
    """One serial stream per reviewer, separate from the reviewer-visible tools."""

    def __init__(self, controls, record):
        self.controls = controls
        self.record = record
        self.calls = 0
        self.pending = None

    def emit(self, kind, stamp, **fields):
        try:
            self.record({"kind": kind, "monotonic_ns": stamp, "actions_dispatched": self.controls.actions,
                         "observations": self.controls.observations, **fields})
        except Exception:
            raise PlaytestError("Private tool evidence could not be recorded.") from None

    def admit(self, tool, stamp):
        if self.pending is not None:
            raise PlaytestError("Missing tool reply receipt.")
        self.calls += 1
        index = self.pending = self.calls
        self.emit("admitted", stamp, call=index, tool=tool)

        def complete(outcome, flushed_ns, image_sha256):
            if self.pending != index:
                raise PlaytestError("Unexpected tool reply receipt.")
            self.emit("flushed", flushed_ns, call=index, outcome=outcome, image_sha256=image_sha256)
            self.pending = None

        return complete

    def finish(self, returned):
        self.emit("final", time.monotonic_ns(), calls=self.calls, pending=self.pending, returned=returned)


@dataclass(frozen=True)
class PlayerReview:
    mode: str
    players: int
    observations: int
    assessment: dict


def review_lane(codex_user, browser, *, mode, players, instructions, allow_seat_switch=False,
                wait_for_turn=False, long_same_device=False, record_action_usage=None,
                long_fixed_online_role: str | None = None, long_fixed_online_seat: int | None = None,
                record_opening=None, record_tool_event=None):
    """Assess one lane. The host independently verifies completed real play.

    Optional record_tool_event(event) receives private metadata for each
    item/tool/call. Pair admitted and flushed by one-based call number.
    A denied RPC has tool=None. Compare cumulative counters to distinguish
    a local refusal from an error after dispatch. Only an image flush binds
    a local observation to its image digest. Flush confirms a full pipe
    write, not model consumption, host acceptance or a safe pause.
    The final row covers run_codex exit before assessment validation.
    A pending call, recorder failure or missing final row leaves incomplete
    evidence. The caller must bind each stream to its own run and seat.

    A trusted first-segment operator may supply record_opening(event) for a
    long fixed-seat wait review. Both reads then require opening, normally
    null. One non-null attempt submits onboarding with prior local citations.
    A null grade inside that object is a final abstention. Persist submitted
    before the read and require a matching delivered event for the same action
    and seat. Each citation and the delivery receipt bind the tool, dispatched
    action, local observation index, image SHA-256 and monotonic_ns sampled
    immediately after the complete response was flushed to the CLI.
    The operator binds both events to its run, verifies the opening window,
    seat map and image digests, and holds missing or unconfirmed evidence.
    These events never modify the reviewer's independent terminal report.
    """
    if mode not in MODES or type(players) is not int or not 1 <= players <= 10:
        raise ValueError("Choose a supported playtest mode and roster.")
    if not isinstance(instructions, str) or not instructions.strip():
        raise ValueError("The operator must configure the blind player instructions.")
    if long_same_device and players < 2:
        raise ValueError("The extended budget requires at least two same-device players.")
    fixed_online = None
    if long_fixed_online_role is not None or long_fixed_online_seat is not None:
        if (players < 2 or type(long_fixed_online_seat) is not int or not 1 <= long_fixed_online_seat <= players
                or long_fixed_online_role != ("starter" if long_fixed_online_seat == 1 else "guest")):
            raise ValueError("The extended online budget requires one exact fixed role and seat.")
        if record_action_usage is None:
            raise ValueError("The extended online budget requires a private action usage receipt.")
        fixed_online = (long_fixed_online_seat, players)
    controls = PlayerControls(browser, mode, allow_seat_switch=allow_seat_switch, wait_for_turn=wait_for_turn,
                              long_same_device=long_same_device, fixed_online=fixed_online)
    capture = None
    if record_opening is not None:
        if (fixed_online is None or wait_for_turn is not True
                or not callable(record_opening) or not callable(record_action_usage)):
            raise ValueError("Opening evidence requires a private callback and a long fixed online wait review.")
        capture = _OpeningCapture(controls, record_opening)
    interface = capture or controls
    if record_tool_event is not None and not callable(record_tool_event):
        raise ValueError("Tool evidence requires a private callback.")
    receipts = _ToolReceipts(controls, record_tool_event) if record_tool_event is not None else None
    extended = long_same_device or fixed_online is not None
    schema = extended_report(controls.action_limit) if extended else REPORT
    validator = Draft202012Validator(schema) if extended else REPORT_VALIDATOR
    returned = False
    try:
        text = run_codex(
            codex_user, instructions, json.dumps({"mode": mode, "players": players}),
            schema=schema, tools=interface.tools(), call_tool=interface.call,
            web_search=False, security_review=True, timeout_seconds=None if extended else 900,
            long_same_device_review=long_same_device, long_fixed_online_role=long_fixed_online_role,
            long_fixed_online_seat=long_fixed_online_seat,
            long_fixed_online_wait=fixed_online is not None and wait_for_turn,
            on_tool_call=receipts.admit if receipts is not None else None,
        )
        returned = True
    finally:
        try:
            if receipts is not None:
                receipts.finish(returned)
        finally:
            if record_action_usage is not None:
                record_action_usage({
                    "review_action_limit": controls.action_limit,
                    "actions_dispatched": controls.actions,
                    "action_limit_reached": controls.action_limit_reached,
                })
    try:
        assessment = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise PlaytestError("Reviewer did not return a structured assessment.") from exc
    if not validator.is_valid(assessment):
        raise PlaytestError("Reviewer did not return a structured assessment.")
    grades = list(assessment["grades"].values())
    citations = grades + assessment["findings"]
    if (not controls.observations
            or any(grade["grade"] is not None and not grade["observations"] for grade in grades)
            or any(number > controls.observations for entry in citations for number in entry["observations"])):
        raise PlaytestError("Reviewer did not provide valid observed Portal evidence.")
    return PlayerReview(mode, players, controls.observations, assessment)
