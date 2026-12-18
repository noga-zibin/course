"""Broker queued browser audits to isolated processes on the production VM."""

import argparse
import concurrent.futures
import json
import logging
from pathlib import Path
import secrets
import subprocess
import time

from game_platform import firestore_write_mode, game_browser_audit as audit, game_traces
from game_platform.account_deletion_worker import open_store
from game_platform.config import load_config

logger = logging.getLogger(__name__)
DEPOT = Path("/opt/buildplay-game-audit")
PYTHON = "/opt/game-platform/.venv/bin/python"
SLOTS = 2
LEASE_SECONDS = 1320


def take_jobs(store, limit, now, active_game_ids=()):
    """Scan past unavailable jobs and allow one active audit per existing game."""
    after = None
    remaining = limit
    scheduled_games = set(active_game_ids)
    while remaining:
        docs = store._query(game_traces.TRACE_KIND, (("kind", "==", audit.PENDING),),
                            limit=24, after=after)
        if not docs:
            return
        for doc in docs:
            job = doc.to_dict()
            game_id = job["game_id"]
            if game_id in scheduled_games or not audit.available(job, now):
                continue
            token = secrets.token_hex(16)
            leased = audit.claim(store, job["submission_id"], token, now, LEASE_SECONDS)
            if leased:
                if game_id is not None:
                    scheduled_games.add(game_id)
                yield leased
                remaining -= 1
                if not remaining:
                    return
        if len(docs) < 24:
            return
        after = docs[-1].id


def run_browser(candidate):
    # Start a separate unit for each candidate. The disposable web server and
    # Chromium share their own loopback network and never receive VM credentials.
    repo = (DEPOT / "current").resolve(strict=True) / "game_platform"
    payload = json.dumps(candidate).encode()
    if len(payload) > 2_000_000:
        raise ValueError("Browser candidate exceeds the VM transport limit")
    unit = "game-platform-browser-audit-run-" + secrets.token_hex(12)
    result = subprocess.run([
        "/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--collect",
        f"--unit={unit}", "--slice=buildplay-audits.slice", f"--working-directory={repo}",
        "--property=Type=exec", "--property=DynamicUser=yes",
        "--property=PrivateNetwork=yes", "--property=PrivateDevices=yes",
        "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
        "--property=ProtectKernelTunables=yes", "--property=ProtectKernelModules=yes",
        "--property=ProtectControlGroups=yes", "--property=NoNewPrivileges=yes",
        "--property=TemporaryFileSystem=/opt/game-platform:ro /tmp:size=512M,mode=1777",
        "--property=BindReadOnlyPaths=/opt/game-platform/.venv",
        "--property=InaccessiblePaths=-/run/credentials -/run/user -/run/systemd/private "
        "-/run/dbus/system_bus_socket -/run/docker.sock",
        "--property=RuntimeMaxSec=1200", "--property=MemoryMax=1536M",
        "--property=TasksMax=112", "--property=Nice=15", "--property=IOSchedulingClass=idle",
        "--setenv=XDG_CACHE_HOME=/tmp/cache", "--setenv=XDG_CONFIG_HOME=/tmp/config",
        "--setenv=E2E_PYTHON=" + PYTHON,
        "--setenv=PLAYWRIGHT_BROWSERS_PATH=" + str(DEPOT / "browsers"),
        "--setenv=PYTHONDONTWRITEBYTECODE=1",
        PYTHON, str(repo / "audit/submission-browser.py"), "vm-candidate",
    ], input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=1230)
    return audit.BrowserReport.model_validate_json(result.stdout)


def verify_job(store, job):
    identity, token = job["submission_id"], job["lease_token"]
    try:
        report = run_browser(audit.candidate(store, job))
        audit.record_result(store, identity, report, "vm:" + secrets.token_hex(8), lease_token=token)
        logger.info("Recorded VM browser verdict for %d device/roster runs", len(report.runs))
    except Exception as error:
        logger.warning("VM browser audit requires retry (%s)", type(error).__name__)
        audit.defer(store, identity, token, time.time())


def serve(store):
    with concurrent.futures.ThreadPoolExecutor(max_workers=SLOTS) as workers:
        active = {}
        while True:
            for future in tuple(active):
                if future.done():
                    future.result()
                    del active[future]
            if len(active) < SLOTS:
                active_games = {game_id for game_id in active.values() if game_id is not None}
                for job in take_jobs(store, SLOTS - len(active), time.time(), active_games):
                    active[workers.submit(verify_job, store, job)] = job["game_id"]
            if active:
                concurrent.futures.wait(active, timeout=15, return_when=concurrent.futures.FIRST_COMPLETED)
            else:
                time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check-config", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = load_config(args.config)
        if not args.check_config and firestore_write_mode.ram_first_enabled(args.config):
            raise ValueError("The browser audit worker requires the API to own its writes")
        if config.server.public_base_url.rstrip("/") != "https://buildplay.fun":
            raise ValueError("The VM worker requires the production audit configuration")
        client, store = open_store(config)
        try:
            if args.check_config:
                store._query(game_traces.TRACE_KIND, (("kind", "==", audit.PENDING),), limit=1)
            else:
                serve(store)
        finally:
            client.close()
    except Exception as error:
        parser.exit(1, f"Browser audit worker unavailable ({type(error).__name__})\n")


if __name__ == "__main__":
    main()
