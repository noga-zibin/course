"""Start or reload the production service, retaining its systemd identity."""

import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path("/opt/game-platform")
SOURCE = ROOT / "game_platform"
CADDY = Path("/etc/caddy/Caddyfile")
SLOTS = ROOT / "server-slots"
UNIT = "game-platform.service"
PROXY_DRAIN_SECONDS = 3
DIRECTIVE = re.compile(r"(?m)^(\s*reverse_proxy 127\.0\.0\.1:)(800[012])(?= [\{]|$)")
LOCAL = "\nhttp://127.0.0.1:8000 {\n    bind 127.0.0.1\n    reverse_proxy 127.0.0.1:%d {\n        lb_try_duration 15s\n    }\n}\n"


def active_port(config):
    ports = {int(port) for _, port in DIRECTIVE.findall(config)}
    if len(ports) != 1:
        raise RuntimeError("Unrecognized BuildPlay proxy configuration")
    return ports.pop()


def route(config, port):
    active_port(config)
    return DIRECTIVE.sub(lambda match: match[1] + str(port), config)


def change_route(config):
    previous = CADDY.read_text()
    with tempfile.TemporaryDirectory(dir=CADDY.parent) as directory:
        candidate = Path(directory) / "Caddyfile"
        shutil.copy2(CADDY, candidate)
        candidate.write_text(config)
        subprocess.run(["caddy", "validate", "--adapter", "caddyfile", "--config", candidate],
                       check=True, stdout=subprocess.DEVNULL)
        os.replace(candidate, CADDY)
        try:
            subprocess.run(["systemctl", "reload", "caddy"], check=True)
        except BaseException:
            candidate.write_text(previous)
            candidate.chmod(0o644)
            os.replace(candidate, CADDY)
            raise


def stage(port):
    slot = SLOTS / str(port)
    slot.mkdir(parents=True, exist_ok=True)
    # Keep the live generation's imports, JS dependencies and assets stable
    # while the canonical checkout and its virtualenv are updated.
    for name in ("game_platform", "venv", "agent-venv"):
        if (slot / name).exists():
            shutil.rmtree(slot / name)
    subprocess.run(["git", "clone", "-q", "--local", "--no-checkout", str(SOURCE),
                    str(slot / "game_platform")], check=True)
    sha = subprocess.check_output(["git", "-C", SOURCE, "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "-C", slot / "game_platform", "checkout", "-q", "--detach", sha], check=True)
    (slot / "game_platform/static/app").symlink_to((SOURCE / "static/app").resolve(strict=True))

    def copy_environment(source, target):
        subprocess.run(["cp", "-a", "--reflink=auto", source.resolve(strict=True), target], check=True)

    copy_environment(ROOT / ".venv", slot / "venv")
    marker = ROOT / "builder-codex-user"
    if marker.is_file() and marker.stat().st_size and (slot / "game_platform/requirements-agent.txt").exists():
        copy_environment(ROOT / ".agent-venv", slot / "agent-venv")
    return slot


def worker(port, fd=None):
    slot = SLOTS / str(port)
    command = [str(slot / "venv/bin/python"), "-P", "-m", "game_platform.main",
               "--config", str(ROOT / "config.json"), "--slot-port", str(port)]
    env = {**os.environ, "PYTHONPATH": str(slot), "BUILDPLAY_CHAT_MEDIA_DIR": "/var/lib/buildplay-chat-media"}
    env.pop("NOTIFY_SOCKET", None)
    env.pop("BUILDPLAY_AGENT_PYTHON", None)
    if (slot / "agent-venv").is_dir():
        env["BUILDPLAY_AGENT_PYTHON"] = str(slot / "agent-venv/bin/python")
    if fd is None:
        return command, env
    return subprocess.Popen([*command, "--handoff-fd", str(fd)], pass_fds=(fd,), env=env)


def promote(pid):
    subprocess.run(["systemd-notify", f"--pid={pid}"], check=True)
    current = subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", UNIT])
    if int(current) != pid:
        raise RuntimeError("systemd did not adopt the selected worker")


def rollback():
    config = CADDY.read_text()
    port = active_port(config)
    if port != 8000:
        if (SOURCE / "deploy/reload-production.sh").exists():
            # The service is stopped. Restage the restored source, venv and
            # web link, including same-revision write-mode rollbacks.
            stage(port)
        else:
            change_route(route(config.replace(LOCAL % port, ""), 8000))
    subprocess.run(["systemctl", "start", UNIT], check=True)


def start():
    port = active_port(CADDY.read_text())
    if port == 8000:
        # The original unit may restart before the first two-port deployment.
        python = str(ROOT / ".venv/bin/python")
        os.execv(python, [python, "-m", "game_platform.main", "--config", str(ROOT / "config.json")])
    cmd, env = worker(port)
    os.execve(cmd[0], cmd, env)


def reload(old_pid):
    previous = CADDY.read_text()
    old_port = active_port(previous)
    port = 8002 if old_port == 8001 else 8001
    argv = Path(f"/proc/{old_pid}/cmdline").read_bytes().split(b"\0")
    if old_port != 8000 and (b"--slot-port" not in argv or
                             argv[argv.index(b"--slot-port") + 1] != str(old_port).encode()):
        raise RuntimeError("Refusing to stage over a slot inconsistent with the live worker")
    stage(port)
    old_fd = os.pidfd_open(old_pid)
    poll = select.poll()
    poll.register(old_fd, select.POLLIN)
    parent, child = socket.socketpair()
    with parent, child:
        capture = Path(f"/run/buildplay-handoff/capture-{old_pid}")
        started_ns = time.monotonic_ns()
        capture.write_text(str(started_ns))
        candidate = worker(port, child.fileno())
        child.close()
        moved = routed = draining = activated = False
        try:
            Path(f"/run/buildplay-handoff/drained-{old_pid}").unlink(missing_ok=True)
            parent.settimeout(900)  # The active server keeps serving during full game/code warm-up.
            if parent.recv(1) != b"R":
                raise RuntimeError("Standby exited before it was ready")
            # The new port already has a listen backlog. Switch Caddy before
            # draining, so new connections never have to hit a closed port.
            promote(candidate.pid)
            moved = True
            next_config = route(previous, port)
            change_route(next_config)
            routed = True
            started = time.monotonic()
            # Some existing client connections can still route through Caddy's
            # previous configuration briefly after reload returns. Keep their
            # upstream available while they drain. The standby is still fenced.
            time.sleep(PROXY_DRAIN_SECONDS)
            draining = True
            signal.pidfd_send_signal(old_fd, signal.SIGINT if old_port == 8000 else signal.SIGTERM)
            poll.poll()  # Includes HTTP drain, worker shutdown and write-back flush.
            changes = {}
            if old_port != 8000:
                receipt = Path(f"/run/buildplay-handoff/drained-{old_pid}")
                if not receipt.is_file():
                    raise RuntimeError("Old worker exited without confirming its final flush")
                record = receipt.read_bytes()
                if record:
                    report = json.loads(record)
                    if report.get("started") == started_ns:
                        changes = report
                receipt.unlink()
            parent.sendall(b"A" + json.dumps(changes).encode())
            parent.shutdown(socket.SHUT_WR)
            activated = True
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=90) as reply:
                if reply.status != 200:
                    raise RuntimeError("New worker failed its health check")
            elapsed = time.monotonic() - started
            print(f"Production handoff {old_port} -> {port}, healthy in {elapsed:.3f}s", flush=True)
            if old_port == 8000:
                change_route(next_config + LOCAL % port)
        except BaseException:
            if not draining:
                if routed:
                    change_route(previous)
                if moved:
                    promote(old_pid)
                candidate.terminate()
                candidate.wait()
            elif not activated:
                # The old writer has been told to drain. Never start another
                # writer ahead of it. Systemd recovers the selected slot cold.
                poll.poll()
                candidate.kill()
                candidate.wait()
            raise
        finally:
            capture.unlink(missing_ok=True)
            os.close(old_fd)


if __name__ == "__main__":
    if sys.argv[1] == "start":
        start()
    elif sys.argv[1] == "reload":
        reload(int(sys.argv[2]))
    elif sys.argv[1] == "rollback":
        subprocess.run(["systemctl", "stop", UNIT], check=True)
        rollback()
    elif sys.argv[1] == "assets":
        port = active_port(CADDY.read_text())
        if port != 8000:
            app = SLOTS / str(port) / "game_platform/static/app"
            tmp = app.with_name(".app-new")
            tmp.unlink(missing_ok=True)
            tmp.symlink_to((SOURCE / "static/app").resolve(strict=True))
            tmp.replace(app)
