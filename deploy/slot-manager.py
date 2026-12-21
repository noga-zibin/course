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


CGROUP = Path("/sys/fs/cgroup/system.slice") / UNIT
WARM_PERCENT = 9
ACTIVE_PERCENT = 90


def memory_budget(percent):
    total = int(Path("/proc/meminfo").read_text().splitlines()[0].split()[1]) * 1024
    return total * percent // 100 // 4096 * 4096


def check_headroom():
    available = next(int(line.split()[1]) * 1024 for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    if available < memory_budget(WARM_PERCENT) + 256 * 1024 * 1024:
        raise RuntimeError("Insufficient available RAM for safe deployment")


def configure(group, percent):
    # cpu.max expresses aggregate CPU time per period across all online cores.
    quota = os.cpu_count() * percent * 1000
    (group / "cpu.max").write_text(f"{quota} 100000")
    (group / "memory.max").write_text(str(memory_budget(percent)))
    if percent == ACTIVE_PERCENT:
        (group / "memory.high").write_text(str(memory_budget(80)))


def join(group, pid=0):
    (group / "cgroup.procs").write_text(str(pid))


def delegate(port):
    live = CGROUP / f"slot-{port}"
    live.mkdir(exist_ok=True)
    # On the first reload the old worker and its helpers are still in the
    # parent. Subsequent reload managers already run in systemd's .control.
    if str(os.getpid()) in (CGROUP / "cgroup.procs").read_text().split():
        control = CGROUP / "manager"
        control.mkdir(exist_ok=True)
        join(control)
    for pid in (CGROUP / "cgroup.procs").read_text().split():
        try:
            join(live, pid)
        except ProcessLookupError:
            pass
    (CGROUP / "cgroup.subtree_control").write_text("+cpu +memory")
    configure(live, ACTIVE_PERCENT)
    return live


def usage(group, phase):
    peak = int((group / "memory.peak").read_text())
    events = dict(line.split() for line in (group / "memory.events").read_text().splitlines())
    cpu = dict(line.split() for line in (group / "cpu.stat").read_text().splitlines())
    print(f"Deployment {phase} peak_bytes={peak} limit_bytes={(group / 'memory.max').read_text().strip()} "
          f"memory_max_events={events['max']} oom_kills={events['oom_kill']} "
          f"throttled_periods={cpu.get('nr_throttled', '0')}", flush=True)
    if int(cpu.get("nr_throttled", 0)):
        report_failure(f"api_{phase}_cpu_quota")
    if int(events["max"]) or peak >= memory_budget(10):
        report_failure(f"api_{phase}_memory_max")
        raise RuntimeError(f"{phase} exhausted warm-up memory budget")


def bounded(command):
    check_headroom()
    subprocess.run(["systemd-run", "--wait", "--collect", "--pipe", "--same-dir",
                    "-p", f"CPUQuota={os.cpu_count() * WARM_PERCENT}%",
                    "-p", f"MemoryMax={memory_budget(WARM_PERCENT)}", "-p", "MemorySwapMax=0",
                    sys.executable, str(Path(__file__).resolve()), "measure", *command], check=True)


def flush_queues():
    subprocess.run(["systemctl", "start", "buildplay-queue-flush.service"], check=True)


def report_failure(rule):
    print(f"ERROR resource_limit rule={rule}", file=sys.stderr, flush=True)
    script = Path(__file__).resolve().parents[1] / "ops/report_resource.py"
    if not script.exists():
        script = Path(__file__).with_name("report_resource.py")
    try:
        subprocess.run([ROOT / ".venv/bin/python", "-I", script, rule], timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        print("Failed to send resource alert", file=sys.stderr)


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
    return subprocess.Popen([*command, "--handoff-fd", str(fd)], pass_fds=(fd,), env=env,
                            preexec_fn=lambda: join(CGROUP / f"slot-{port}"))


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
    join(delegate(port))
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
    delegate(old_port)
    bounded([sys.executable, __file__, "stage", str(port)])
    check_headroom()
    standby = CGROUP / f"slot-{port}"
    if standby.exists():
        standby.rmdir()  # Refuse reuse if a previous worker is still alive.
    standby.mkdir()
    configure(standby, WARM_PERCENT)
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
            parent.settimeout(900)
            if parent.recv(1) != b"R":
                raise RuntimeError("Standby exited before it was ready")
            usage(standby, "standby")
            flush_queues()
            if candidate.poll() is not None:
                raise RuntimeError("Standby exited during queue backup")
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
            configure(standby, ACTIVE_PERCENT)
            parent.sendall(b"A" + json.dumps(changes).encode())
            parent.shutdown(socket.SHUT_WR)
            activated = True
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=90) as reply:
                if reply.status != 200:
                    raise RuntimeError("New worker failed its health check")
            elapsed = time.monotonic() - started
            print(f"Production handoff {old_port} -> {port}, healthy in {elapsed:.3f}s", flush=True)
            # Include work accepted during drain. A failed second snapshot
            # is logged by the backup unit and retried by the minute timer.
            try:
                flush_queues()
            except subprocess.CalledProcessError:
                report_failure("queue_backup_failed")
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
    if sys.argv[1] == "measure":
        group = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().split("::/")[1]
        try:
            subprocess.run(sys.argv[2:], check=True)
        finally:
            usage(group, "stage" if "stage" in sys.argv[2:] else "prepare")
    elif sys.argv[1] == "stage":
        stage(int(sys.argv[2]))
    elif sys.argv[1] == "prepare":
        bounded(sys.argv[2:])
    elif sys.argv[1] == "stopped":
        if os.getenv("SERVICE_RESULT") == "oom-kill" or os.getenv("EXIT_STATUS") == "KILL":
            report_failure("api_worker_killed")
    elif sys.argv[1] == "start":
        start()
    elif sys.argv[1] == "reload":
        try:
            reload(int(sys.argv[2]))
        except Exception:
            report_failure("api_handoff_failed")
            raise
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
