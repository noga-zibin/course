"""Run a narrowly scoped Playwright preview on the existing authoring page."""
import json
from pathlib import Path
import secrets
import subprocess

ROOT = Path(__file__).resolve().parent
DEPOT = Path("/opt/buildplay-game-audit")
MOUNT = "/run/buildplay-preview"


def preview_game(body, *, example=0, clicks=()):
    cases = body.unit_tests.get("cases", [])
    if not 0 <= example < len(cases):
        return {"error": "Choose a zero-based example index from the game package."}
    candidate = {"declarative_ui": body.declarative_ui, "unit_tests": {"cases": [cases[example]]},
                 "all_state_public": body.all_state_public, "public_rules_state": body.all_state_public}
    payload = json.dumps({"candidate": candidate, "clicks": clicks}, ensure_ascii=False).encode()
    if len(payload) > 900_000:
        return {"error": "The playground input is too large."}

    modules = DEPOT / "current/game_platform/node_modules"
    if not (modules / "playwright").is_dir():
        return {"error": "The BuildPlay Playwright runtime is unavailable."}
    sources = {"static": ROOT / "static", "portal": (ROOT / "static/app").resolve(),
               "runner.cjs": ROOT / "tools/builder-playwright.cjs", "node_modules": modules.resolve()}
    mounts = " ".join(f"{source}:{MOUNT}/{name}" for name, source in sources.items())
    unit = "buildplay-builder-preview-" + secrets.token_hex(12) + ".service"
    command = [
        "/usr/bin/systemd-run", "--quiet", "--pipe", "--wait", "--collect", f"--unit={unit}",
        "--working-directory=/tmp", "--property=DynamicUser=yes", "--property=PrivateNetwork=yes",
        "--property=PrivateDevices=yes", "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
        "--property=ProtectKernelTunables=yes", "--property=ProtectControlGroups=yes",
        "--property=NoNewPrivileges=yes", f"--property=BindReadOnlyPaths={mounts}",
        "--property=TemporaryFileSystem=/opt/game-platform:ro /tmp:size=128M,mode=1777",
        "--property=InaccessiblePaths=-/etc/game-platform -/run/credentials -/run/user "
        "-/run/systemd/private -/run/dbus/system_bus_socket -/run/docker.sock",
        "--property=KillMode=control-group", "--property=TimeoutStopSec=3", "--property=RuntimeMaxSec=65",
        # The Expo renderer and the sandboxed preview iframe can use separate
        # renderer processes. Chromium counts each of their threads as a task.
        "--property=MemoryMax=750M", "--property=MemorySwapMax=0", "--property=TasksMax=160",
        "--property=CPUQuota=50%", "--property=Nice=15", "--property=IOSchedulingClass=idle",
        f"--setenv=PLAYWRIGHT_BROWSERS_PATH={DEPOT / 'browsers'}", "--setenv=HOME=/tmp",
        "--setenv=XDG_CACHE_HOME=/tmp/cache", "--setenv=XDG_CONFIG_HOME=/tmp/config", "--setenv=NODE_OPTIONS=",
        "/usr/bin/node", f"{MOUNT}/runner.cjs",
    ]
    try:
        run = subprocess.run(command, input=payload, capture_output=True, timeout=75)
        if run.returncode:
            return {"error": "The isolated Playwright browser could not start or exceeded its resource limits."}
        return json.loads(run.stdout)
    except subprocess.TimeoutExpired:
        return {"error": "The isolated Playwright browser timed out."}
    except (OSError, ValueError):
        return {"error": "The isolated Playwright browser returned no usable result."}
