"""Isolated QuickJS execution for authoring diagnostics."""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

MAX_SOURCE_BYTES = 64 * 1024
MAX_RESULT_BYTES = 64 * 1024
MAX_BODY_BYTES = 6 * MAX_SOURCE_BYTES + 4096
TIMEOUT_ERROR = "JavaScript evaluation exceeded its time limit."
_planner_slots = threading.BoundedSemaphore(2)


class _PlannerPhaseError(ValueError):
    """A fixed failure category, never a JavaScript exception message."""

    def __init__(self, phase):
        self.phase = phase if phase in ("busy", "source", "invocation") else "unknown"
        super().__init__(self.phase)


def planner_failure_reason(exc):
    if isinstance(exc, _PlannerPhaseError):
        return exc.phase
    if isinstance(exc, subprocess.TimeoutExpired):
        return "worker_timeout"
    if isinstance(exc, subprocess.CalledProcessError):
        return "worker_exit"
    if isinstance(exc, OSError):
        return "worker_os"
    if isinstance(exc, json.JSONDecodeError):
        return "invalid_json"
    return "unknown"


def _run_worker(payload, seconds, memory_bytes, stack_bytes, *flags):
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
               str(seconds), str(memory_bytes), str(stack_bytes), *flags]
    if sys.platform == "linux" and os.geteuid() == 0:
        # Popen's user/group options force fork on Linux. gRPC's fork handlers
        # can start threads that abort before exec. Keep the vfork path available
        # and drop privileges in a clean executable before starting Python.
        # Fail closed if the launcher or sandbox account is unavailable.
        command = ["/usr/bin/setpriv", "--reuid=nobody", "--regid=nogroup",
                   "--clear-groups", "--no-new-privs", "--", *command]
    process = subprocess.run(
        command, input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=3, check=True, env={},
    )
    return json.loads(process.stdout)


def evaluate(source, profile):
    from game_platform import declarative_ui, game_logic

    seconds, memory_bytes = {
        "scratch": (1.0, game_logic.MEMORY_LIMIT_BYTES),
        "server": (game_logic.TIME_LIMIT_SECONDS, game_logic.MEMORY_LIMIT_BYTES),
        "ui": (declarative_ui.TIME_LIMIT_SECONDS, declarative_ui.MEMORY_LIMIT_BYTES),
    }[profile]
    try:
        return _run_worker(source.encode("utf-8"), seconds, memory_bytes, game_logic.STACK_LIMIT_BYTES)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": TIMEOUT_ERROR}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {"ok": False, "error": "The JavaScript worker could not complete the evaluation."}


def plan_events(source, args, seconds, memory_bytes, stack_bytes):
    from game_platform import game_builder_worker

    # Validators are already disposable and their audit hook forbids spawning.
    # In the API, never retry a failed planner in the listener process.
    if game_builder_worker.restricted:
        return _plan_in_worker(source, args, seconds, memory_bytes, stack_bytes)
    if not _planner_slots.acquire(blocking=False):
        raise _PlannerPhaseError("busy")
    try:
        payload = json.dumps([source, args], ensure_ascii=False).encode("utf-8")
        reply = _run_worker(payload, seconds, memory_bytes, stack_bytes, "--plan")
        # Successful JS results are always encoded strings or null. Only the
        # Python worker can send a phase marker outside that encoding.
        if isinstance(reply, dict):
            raise _PlannerPhaseError(reply.get("failure"))
        return reply
    finally:
        _planner_slots.release()


def _planner_checkpoint():
    # The dedicated --plan child already has a private stdout pipe. A tab
    # is valid leading JSON whitespace and survives a subsequent native abort.
    # An imported validator must never write to its caller's protocol.
    if __name__ == "__main__":
        sys.stdout.buffer.write(b"\t")
        sys.stdout.buffer.flush()


def aborted_planner_phase(cause):
    """Return only a fixed category. Never interpret a failed worker's result."""
    if not isinstance(cause, subprocess.CalledProcessError) or not isinstance(cause.output, bytes):
        return None
    if not cause.output:
        return "no_checkpoint"
    for count, phase in enumerate(("context", "source", "invocation", "cleanup", "reply"), 1):
        if cause.output == b"\t" * count:
            return phase
    # A native abort can also occur during interpreter shutdown. A literal
    # tab after the newline is outside the JSON and emitted only by Python.
    if cause.output.startswith(b"\t\t") and cause.output.endswith(b"\n\t"):
        return "after_reply"
    return None


def _plan_in_worker(source, args, seconds, memory_bytes, stack_bytes):
    _planner_checkpoint()
    import quickjs

    context = _context(seconds, memory_bytes, stack_bytes)
    context.eval("Math.random = function(){throw new Error('randomness is unavailable in presentation')}; Date = undefined;")
    phase = "source"
    try:
        _planner_checkpoint()
        context.eval(source)
        phase = "invocation"
        _planner_checkpoint()
        raw = context.eval(
            "typeof planUiEvents === 'function' ? JSON.stringify(planUiEvents(...JSON.parse("
            + json.dumps(args) + "))) : 'null'")
    except quickjs.JSException:
        raise _PlannerPhaseError(phase) from None
    _planner_checkpoint()
    return raw if isinstance(raw, str) and len(raw.encode("utf-8")) <= 8192 else None


def _context(seconds, memory_bytes, stack_bytes):
    import quickjs

    context = quickjs.Context()
    context.set_memory_limit(memory_bytes)
    context.set_max_stack_size(stack_bytes)
    context.set_time_limit(seconds)
    return context


def evaluate_in_worker(source, seconds, memory_bytes, stack_bytes):
    import quickjs

    context = _context(seconds, memory_bytes, stack_bytes)
    stringify = context.eval("JSON.stringify.bind(JSON)")
    started = time.process_time()
    try:
        result = context.eval(source)
        if isinstance(result, quickjs.Object):
            # JSON serialization can run user-defined getters or toJSON.
            # Give it only the remainder of the original execution budget.
            remaining = seconds - (time.process_time() - started)
            if remaining <= 0:
                return json.dumps({"ok": False, "error": TIMEOUT_ERROR})
            context.set_time_limit(remaining)
            encoded = stringify(result)
            if encoded is not None and len(encoded) > MAX_RESULT_BYTES:
                return json.dumps({"ok": False, "error": "The evaluation result is too large."})
            result = json.loads(encoded)
        output = json.dumps({"ok": True, "result": result}, ensure_ascii=True, allow_nan=False)
        if len(output) <= MAX_RESULT_BYTES:
            return output
        error = "The evaluation result is too large."
    except quickjs.JSException as exc:
        error = str(exc)[:1000]
        if error.startswith("InternalError: interrupted"):
            error = TIMEOUT_ERROR
    except (ValueError, TypeError, RecursionError):
        error = "The evaluation result must be JSON-compatible."
    return json.dumps({"ok": False, "error": error})


if __name__ == "__main__":
    import resource

    # Bound native allocations as well as the JavaScript heap. The parent
    # supplies a separate wall deadline that also covers result serialization.
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    limits = (float(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
    if sys.argv[4:] == ["--plan"]:
        source, args = json.load(sys.stdin.buffer)
        try:
            reply = _plan_in_worker(source, args, *limits)
            _planner_checkpoint()
        except _PlannerPhaseError as exc:
            reply = {"failure": exc.phase}
        print(json.dumps(reply), end="\n\t", flush=True)
    else:
        source = sys.stdin.buffer.read(MAX_SOURCE_BYTES).decode("utf-8")
        print(evaluate_in_worker(source, *limits))
