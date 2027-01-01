"""Run one blind Portal host in the existing VM browser-audit slice."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import stat
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
DEPOT = Path("/opt/buildplay-game-audit")
WEB = Path("/opt/game-platform/game_platform/static/app")
PYTHON = Path("/opt/game-platform/.venv")
RUNTIME_FILES = (
    "deploy/retain_portal_entry_scripts.py",
    "schemas/declarative-ui.schema.json",
    "static/avatars/manifest.json",
    "static/avatars/shop/catalog.json",
    "static/backgrounds/catalog.json",
    "static/shared/device-storage.js",
    "frontends/portal/assets/shop-collections.json",
    "locales/en.json",
)


def stage_checkpoint(source: Path, target: Path, expected: str) -> None:
    # Only the fixed sibling of operator-owned setup is eligible. Keep the
    # original file out of the service mount and reject symlinks and devices.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(source, flags), "rb") as handle:
        info = os.fstat(handle.fileno())
        limit = 64 * 1024 * 1024
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > limit):
            raise ValueError("Expected an operator-owned private checkpoint")
        data = handle.read(limit + 1)
        if len(data) > limit or sha256(data).hexdigest() != expected:
            raise ValueError("Trusted checkpoint digest differs")
    with target.open("xb") as handle:
        handle.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--portal-app", type=Path, default=WEB)
    args = parser.parse_args()
    os.umask(0o077)
    setup_path = args.setup.resolve(strict=True)
    setup = json.loads(setup_path.read_text(encoding="utf-8"))
    catalog = (setup_path.parent / setup["catalog"]).resolve(strict=True)
    evidence = args.evidence.absolute()
    if evidence.exists() or not evidence.parent.is_dir() or os.getuid() == 0:
        parser.error("Run as the operator with a new evidence directory and an existing parent")
    required = [name for name in RUNTIME_FILES if not (ROOT / name).is_file()]
    if required:
        parser.error("The checkout is missing Portal runtime files: " + ", ".join(required))
    # Create the ignored target under the checkout owner before systemd lays
    # out nested bind mounts. Do not let the service manager create it as root.
    (ROOT / "static/app").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="blind-play-launch-") as temp:
        work = Path(temp)
        incoming = work / "input"
        outgoing = work / "output"
        incoming.mkdir()
        outgoing.mkdir()
        settings = {**setup, "catalog": "catalog.json"}
        (incoming / "setup.json").write_text(json.dumps(settings), encoding="utf-8")
        shutil.copyfile(catalog, incoming / "catalog.json")
        checkpoint = setup.get("checkpoint")
        if isinstance(checkpoint, dict) and isinstance(checkpoint.get("resume"), dict):
            try:
                stage_checkpoint(setup_path.parent / "checkpoint.json", incoming / "checkpoint.json",
                                 checkpoint["resume"]["checkpoint_sha256"])
            except (KeyError, OSError, ValueError):
                parser.error("The requested private checkpoint could not be staged")
        unit = "buildplay-blind-play-" + secrets.token_hex(12)
        # Only the isolated checkout, public renderer assets, synthetic
        # catalog and a fresh output directory are mounted for the host.
        mounts = [
            (ROOT, "/run/blind/repo"),
            (args.portal_app.resolve(strict=True), "/run/blind/repo/static/app"),
            (PYTHON.resolve(strict=True), "/run/blind/venv"),
            ((DEPOT / "current/game_platform/node_modules").resolve(strict=True), "/run/blind/node"),
            ((DEPOT / "browsers").resolve(strict=True), "/run/blind/browsers"),
            (incoming, "/run/blind/input"),
        ]
        if any(any(char.isspace() or char in ':\\' for char in str(source)) for source, _ in mounts):
            parser.error("The VM host requires launch paths without systemd mount separators")
        operator = pwd.getpwuid(os.getuid()).pw_name
        command = [
            "/usr/bin/sudo", "-n", "/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--collect",
            f"--unit={unit}", "--slice=buildplay-audits.slice",
            f"--uid={operator}", "--working-directory=/run/blind/repo",
            "--property=Type=exec", "--property=PrivateNetwork=yes", "--property=PrivateIPC=yes",
            "--property=PrivateDevices=yes", "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
            "--property=ProtectKernelTunables=yes", "--property=ProtectKernelModules=yes",
            "--property=ProtectControlGroups=yes", "--property=NoNewPrivileges=yes",
            "--property=TemporaryFileSystem=/opt/game-platform:ro /tmp:size=512M,mode=1777 /dev/shm:size=64M,mode=1777",
            "--property=InaccessiblePaths=-/run/credentials -/run/user -/run/systemd/private "
            "-/run/dbus/system_bus_socket -/run/docker.sock /etc/game-platform",
            # The audit slice has half a core. Leave half of that budget for
            # public board previews, including their sandbox startup time.
            "--property=CPUQuota=25%",
            "--property=RuntimeMaxSec=10800", "--property=MemoryMax=1536M", "--property=MemorySwapMax=0",
            "--property=TasksMax=192", "--property=Nice=15", "--property=IOSchedulingClass=idle",
            f"--property=BindPaths={outgoing}:/run/blind/output",
            "--property=BindReadOnlyPaths=" + " ".join(f"{source}:{target}" for source, target in mounts),
            "--setenv=HOME=/tmp", "--setenv=E2E_PYTHON=/run/blind/venv/bin/python",
            "--setenv=NODE_PATH=/run/blind/node", "--setenv=NODE_OPTIONS=",
            "--setenv=PLAYWRIGHT_BROWSERS_PATH=/run/blind/browsers",
            "/usr/bin/node", "/run/blind/repo/audit/blind-play-host.mjs",
            "/run/blind/input/setup.json", "/run/blind/output/receipt",
        ]
        try:
            result = subprocess.run(command, check=False)
        finally:
            receipt = outgoing / "receipt"
            if receipt.is_dir():
                shutil.copytree(receipt, evidence)
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
