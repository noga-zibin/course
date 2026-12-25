"""Seat-scoped transports for concurrent independent Portal reviewers."""

from threading import Lock
import time

WAIT_SECONDS = 12
WAIT_POLL_SECONDS = 0.75


class SeatBrowserBroker:
    """Keep each reviewer permanently bound to one physical browser session.

    Pass the raw host pipe only to this trusted broker. A reviewer receives
    one bound callable and never receives the host's seat-switch operation.
    """

    _ACTIONS = frozenset({"observe", "tap", "drag", "scroll", "key"})
    _VIEW_FIELDS = ("seat", "seats", "width", "height", "text", "screenshot")

    def __init__(self, host, players, *, wait_for_turn=False):
        if type(players) is not int or not 2 <= players <= 10:
            raise ValueError("Seat broker requires an online roster")
        self._host = host
        self._players = players
        self._allow_wait = wait_for_turn
        self._active = 1
        self._ordinal = 0
        self._lock = Lock()
        self._bindings = {}

    def bind(self, seat, run_id):
        """Return a browser callable and a private observation receipt getter."""
        if (type(seat) is not int or not 1 <= seat <= self._players or
                not isinstance(run_id, str) or not run_id.strip()):
            raise ValueError("Expected a physical seat and reviewer run ID")
        with self._lock:
            if seat in self._bindings or run_id in self._bindings.values():
                raise ValueError("A reviewer is already bound to that seat or run")
            self._bindings[seat] = run_id
        ordinals = []

        def browser(command):
            if not isinstance(command, dict) or not isinstance(command.get("action"), str):
                return {"ok": False}
            if command == {"action": "wait_for_turn"} and self._allow_wait:
                if not self._wait_for_turn(seat):
                    return {"ok": False}
                command = {"action": "observe"}
            if command.get("action") not in self._ACTIONS:
                return {"ok": False}
            with self._lock:
                if not self._select(seat):
                    return {"ok": False}
                response = self._host(command)
                if response.get("ok") is not True:
                    return {"ok": False}
                if command["action"] != "observe":
                    return {"ok": True}
                view = response["view"]
                ordinal = view["ordinal"]
                if (view.get("seat") != seat or view.get("seats") != self._players or
                        type(ordinal) is not int or ordinal <= self._ordinal):
                    raise ValueError("Browser returned a frame from a different reviewer seat")
                observed = {name: view[name] for name in self._VIEW_FIELDS}
                self._ordinal = ordinal
                ordinals.append(ordinal)
                return {"ok": True, "view": observed}

        def receipt():
            with self._lock:
                return {"run_id": run_id, "seat": seat, "ordinals": list(ordinals)}

        return browser, receipt

    def ready(self, seat):
        """Ask whether the Portal can open an already assigned seat's lobby."""
        if type(seat) is not int:
            return False
        with self._lock:
            return seat in self._bindings and self._select(seat)

    def _wait_for_turn(self, seat):
        deadline = time.monotonic() + WAIT_SECONDS
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True
            if not self._lock.acquire(timeout=remaining):
                return True
            try:
                response = self._host({"action": "probe_waiting_seat", "seat": seat})
            finally:
                self._lock.release()
            if response.get("ok") is not True or type(response.get("ready")) is not bool:
                return False
            if response["ready"]:
                return True
            time.sleep(min(WAIT_POLL_SECONDS, max(0, deadline - time.monotonic())))

    def _select(self, seat):
        if self._active != seat:
            result = self._host({"action": "switch_seat", "seat": seat})
            if result.get("ok") is not True:
                return False
            self._active = seat
        return True
