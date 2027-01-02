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
checkpoint_dir = os.environ.get("E2E_BLIND_CHECKPOINT_DIR")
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
    if os.environ.get("E2E_VISUAL_PUZZLES") == "1":
        from game_platform.e2e.visual_puzzles import install

        install()
    if os.environ.get("E2E_VISUAL_CLUBS") == "1":
        from game_platform import clubs

        # Only the disposable gallery uses a reproducible first invitation.
        # Exercise the real QR renderer, link, membership checks and rotation.
        create_club = clubs.create

        def create_gallery_club(platform, user, body):
            result = create_club(platform, user, body)
            if body.slug.startswith("visual-table-"):
                club = clubs.lookup(platform._store, body.slug)
                club["secret"] = body.slug.ljust(32, "_")
                clubs.save(platform._store, club)
            return result

        clubs.create = create_gallery_club

        # Keep both rotated QR codes repeatable in the invitation journey.
        # Verify the real rotation before assigning a distinct fixture link.
        change_club = clubs.change
        rotations = {}

        def change_gallery_club(platform, user, slug, body):
            if body.action != "rotate" or not slug.startswith("visual-invite-"):
                return change_club(platform, user, slug, body)
            store = platform._store
            previous = clubs.lookup(store, slug)["secret"]
            result = change_club(platform, user, slug, body)
            club = clubs.lookup(store, slug)
            if not club["secret"] or club["secret"] == previous:
                raise RuntimeError("Club invitation did not rotate")
            rotations[slug] = rotations.get(slug, 0) + 1
            club["secret"] = f"{slug}-{rotations[slug]}".ljust(32, "_")
            clubs.save(store, club)
            return result

        clubs.change = change_gallery_club
    if os.environ.get("CHAOS_ONLINE_TAPS") == "1":
        from game_platform.audit.online_taps import plan

        @app.get("/e2e/online-taps/{match_id}")
        def online_taps(match_id: str):
            return plan(app.state.platform, match_id)

    deadline = os.environ.get("E2E_BLIND_DEADLINE_NS")
    if deadline is not None:
        from game_platform.e2e import blind_timing

        if not checkpoint_dir or not ready_file:
            raise RuntimeError("Expected an isolated blind-checkpoint server")
        with blind_timing.install(app, Path(checkpoint_dir), config_path, deadline):
            return serve(app, options, native_close=Path(checkpoint_dir) / "native-close")
    return serve(app, options)


def serve(app, options, native_close=None):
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
        server = uvicorn.Server(uvicorn.Config(app, **options))
        if checkpoint_dir:
            # The host signals after closing the browser. A terminal match
            # drains its timing stream without requesting a checkpoint.
            closing = threading.Event()
            request = Path(checkpoint_dir) / "checkpoint-close.json"

            def await_checkpoint():
                while not closing.wait(0.1):
                    if request.is_file() or (native_close is not None and native_close.is_file()):
                        server.should_exit = True
                        return

            watcher = threading.Thread(target=await_checkpoint, daemon=True)
            watcher.start()
            try:
                server.run(sockets=[listener])
            finally:
                closing.set()
                watcher.join()
        else:
            server.run(sockets=[listener])


uvicorn.run = run_fixture_server

sys.argv = ["game_platform.main", "--config", str(config_path)]
runpy.run_module("game_platform.main", run_name="__main__")
