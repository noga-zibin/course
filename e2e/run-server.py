"""Start the disposable loopback Playwright server."""

import os
import runpy
import socket
import sys
import threading
from pathlib import Path

import uvicorn

config_path = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(config_path.parent))
from game_platform.config import load_config

config = load_config(config_path)
if (config.server.host != "127.0.0.1" or config.firestore.enabled
        or config.data_file.path.resolve().parent != config_path.parent
        or config.master_password != "e2e-test-master"
        or config.auth.google.client_id):
    raise RuntimeError("Expected a disposable loopback configuration")

ready_file = os.environ.get("E2E_READY_FILE")
match_seed = os.environ.get("E2E_MATCH_SEED")
original_run = uvicorn.run


def run_fixture_server(app, **options):
    # The browser and its disposable API compete for the same runner CPUs.
    # Dedicated admission tests inject pressure, independent of runner load.
    rate = app.state.game_validation_rate
    rate.cpu_pressure = lambda: False
    rate.cpu_usage = lambda: {"process_cpu_percent": 0, "machine_cpu_percent": 0}
    # Two browser workers may import fixtures together. The fixture server
    # keeps the shared two-slot ceiling and has no public probe workload.
    rate.authoring_slot = threading.BoundedSemaphore(2)
    if match_seed is not None:
        app.state.platform._new_seed = lambda: int(match_seed)
    if os.environ.get("CHAOS_ONLINE_TAPS") == "1":
        from game_platform.audit.online_taps import plan

        @app.get("/e2e/online-taps/{match_id}")
        def online_taps(match_id: str):
            return plan(app.state.platform, match_id)

    if not ready_file:
        return original_run(app, **options)
    # Keep the reserved socket open throughout startup. A different
    # local server cannot take the port between discovery and launch.
    with socket.create_server(("127.0.0.1", 0), backlog=256) as listener:
        ready = Path(ready_file)
        pending = ready.with_suffix(".pending")
        options["port"] = listener.getsockname()[1]
        pending.write_text(str(options["port"]), encoding="ascii")
        pending.replace(ready)
        uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=[listener])


uvicorn.run = run_fixture_server

sys.argv = ["game_platform.main", "--config", str(config_path)]
runpy.run_module("game_platform.main", run_name="__main__")
