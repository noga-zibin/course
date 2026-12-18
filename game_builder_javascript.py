"""Isolated QuickJS execution for authoring diagnostics."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

MAX_SOURCE_BYTES = 64 * 1024
MAX_RESULT_BYTES = 64 * 1024
MAX_BODY_BYTES = 6 * MAX_SOURCE_BYTES + 4096
TIMEOUT_ERROR = "JavaScript evaluation exceeded its time limit."


def evaluate(source, profile):
    from game_platform import declarative_ui, game_logic

    seconds, memory_bytes = {
        "scratch": (1.0, game_logic.MEMORY_LIMIT_BYTES),
        "server": (game_logic.TIME_LIMIT_SECONDS, game_logic.MEMORY_LIMIT_BYTES),
        "ui": (declarative_ui.TIME_LIMIT_SECONDS, declarative_ui.MEMORY_LIMIT_BYTES),
    }[profile]
    try:
        # The production service starts as root. Drop that identity before
        # loading QuickJS and keep the service environment out of the worker.
        sandbox = {}
        if sys.platform == "linux" and os.geteuid() == 0:
            sandbox = {"user": "nobody", "group": "nogroup", "extra_groups": []}
        process = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
             str(seconds), str(memory_bytes), str(game_logic.STACK_LIMIT_BYTES)],
            input=source.encode("utf-8"), capture_output=True, timeout=3, check=True,
            env={} if sys.platform == "linux" else None, **sandbox,
        )
        return json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": TIMEOUT_ERROR}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {"ok": False, "error": "The JavaScript worker could not complete the evaluation."}


def evaluate_in_worker(source, seconds, memory_bytes, stack_bytes):
    import quickjs

    context = quickjs.Context()
    context.set_memory_limit(memory_bytes)
    context.set_max_stack_size(stack_bytes)
    context.set_time_limit(seconds)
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
    source = sys.stdin.buffer.read(MAX_SOURCE_BYTES).decode("utf-8")
    print(evaluate_in_worker(source, float(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])))
