"""Ephemeral computation for one author. The only exchange with the host is bounded pipes."""
import base64
import json
import os
from pathlib import Path
import secrets
import selectors
import subprocess
import time

from game_platform.resource_events import limit_hit

MAX_INPUT = 6 * 1024 * 1024
MAX_TEXT = 64 * 1024
MAX_IMAGE = 1024 * 1024
RUNTIMES = {"python", "node", "svg", "image", "pdf"}


def command():
    # No paths, arguments, unit settings or program text supplied by a caller.
    # Never bind a writable host directory, checkout, /proc, /sys, /run or /home.
    properties = [
        "Type=exec", "DynamicUser=yes", "AppArmorProfile=buildplay-bwrap",
        "NoNewPrivileges=yes", "PrivateNetwork=yes", "PrivateDevices=yes", "PrivateIPC=yes",
        "ProtectHome=yes", "ProtectSystem=strict", "ProtectControlGroups=yes",
        "ProtectKernelModules=yes", "LockPersonality=yes",
        "TemporaryFileSystem=/work:size=32M,nr_inodes=512,nodev,nosuid,noexec,mode=1777",
        "RuntimeMaxSec=12", "TimeoutStopSec=1", "KillMode=control-group", "MemoryMax=256M",
        "MemorySwapMax=0", "TasksMax=16", "CPUQuota=50%", "Nice=15", "IOSchedulingClass=idle",
        "LimitCORE=0", "LimitNOFILE=128", "LimitFSIZE=8388608", "LimitCPU=5",
    ]
    args = [
        "/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--collect", "--expand-environment=no",
        "--unit=buildplay-draft-" + secrets.token_hex(12), "--slice=buildplay-audits.slice",
        *("--property=" + p for p in properties),
        "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--assert-userns-disabled",
        "--new-session", "--die-with-parent", "--cap-drop", "ALL", "--clearenv", "--hostname", "draft",
        "--setenv", "HOME", "/work", "--setenv", "TMPDIR", "/work", "--setenv", "LANG", "C.UTF-8",
        "--setenv", "PATH", "/usr/bin", "--bind", "/work", "/work", "--chdir", "/work",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "python3.12", "/usr/bin/python3",
    ]
    for path in ("/usr/bin/python3.12", "/usr/bin/node", "/usr/bin/rsvg-convert", "/usr/bin/pdftotext",
                 "/usr/lib64", "/usr/lib/x86_64-linux-gnu", "/usr/lib/python3.12",
                 "/usr/lib/python3/dist-packages/PIL", "/usr/share/fonts", "/etc/fonts"):
        args.extend(["--ro-bind", path, path])
    for device in ("null", "zero", "urandom", "random"):
        args.extend(["--dev-bind", "/dev/" + device, "/dev/" + device])
    # The launcher is installed code, passed literally. Never put request data in argv.
    launcher = Path(__file__).with_name("game_builder_sandbox_worker.py").read_text(encoding="utf-8")
    return [*args, "--remount-ro", "/", "/usr/bin/python3", "-I", "-S", "-B", "-c", launcher]


def exchange(payload, maximum):
    """Do not let an untrusted program fill host RAM or a temporary output file."""
    if len(payload) > MAX_INPUT:
        limit_hit("sandbox_input")
        raise ValueError("Use fewer scratch files. Sandbox input exceeds 6 MiB.")
    deadline = time.monotonic() + 16
    with subprocess.Popen(command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as process:
        try:
            output = bytearray()
            pending = memoryview(payload)
            with selectors.DefaultSelector() as poll:
                poll.register(process.stdin, selectors.EVENT_WRITE)
                poll.register(process.stdout, selectors.EVENT_READ)
                while poll.get_map():
                    ready = poll.select(max(0, deadline - time.monotonic()))
                    if not ready or time.monotonic() >= deadline:
                        limit_hit("sandbox_timeout")
                        raise ValueError("Sandbox deadline reached.")
                    for key, _ in ready:
                        if key.fileobj is process.stdin:
                            pending = pending[os.write(key.fd, pending[:4096]):]
                            if not pending:
                                poll.unregister(key.fd)
                                process.stdin.close()
                        else:
                            chunk = os.read(key.fd, 8192)
                            if not chunk:
                                poll.unregister(key.fd)
                            output.extend(chunk)
                            if len(output) > maximum:
                                limit_hit("sandbox_output")
                                raise ValueError("Sandbox output limit reached. Print a smaller sample.")
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
            return status, bytes(output)
        finally:
            if process.poll() is None:
                process.kill()  # systemd also kills the whole service at RuntimeMaxSec.


def run(runtime, source, draft, files):
    if runtime not in RUNTIMES or not isinstance(source, str) or not source:
        raise ValueError("Select python, node, svg, image or pdf and supply input.")
    image = runtime in {"svg", "image"}
    limit = 850_000 if image or runtime == "pdf" else MAX_TEXT
    if len(source.encode()) > limit:
        limit_hit("sandbox_source")
        raise ValueError("Sandbox source is too large.")
    data = json.dumps([runtime, source, draft, files], ensure_ascii=False, allow_nan=False).encode()
    try:
        status, output = exchange(data, MAX_IMAGE if image else MAX_TEXT)
    except (OSError, subprocess.SubprocessError):
        limit_hit("sandbox_launch_or_timeout")
        return {"error": "Isolated runtime unavailable or timed out."}
    if status and not output:
        limit_hit("sandbox_terminated")
    if image:
        if status or not output.startswith(b"\x89PNG\r\n\x1a\n"):
            return {"error": "Unable to render this image within limits."}
        return {"png": base64.b64encode(output).decode("ascii")}
    text = output.decode("utf-8", errors="replace")
    if status:
        return {"error": text[-3000:] or "Sandbox unavailable or resource limit reached."}
    return {"output": text}
