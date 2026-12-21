"""Stage a replacement VM. Ownership transfer is a separate, explicit step."""
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

from game_platform.firebase_runtime import ROOT, atomic, relative
from game_platform.runtime_vm import SOURCE, user_command


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def install_web(user, sha):
    def api(path):
        return user_command(user, "gh", "api", "repos/yoav-zibin/course/actions/" + path,
                            stdout=subprocess.PIPE).stdout

    runs = json.loads(api(f"workflows/ci.yml/runs?branch=main&event=push&head_sha={sha}&status=success"))
    run_id = next(row["id"] for row in runs["workflow_runs"] if row["head_sha"] == sha)
    artifacts = json.loads(api(f"runs/{run_id}/artifacts?per_page=100"))["artifacts"]
    artifact, = [item for item in artifacts if item["name"] == "BuildPlay-web" and not item["expired"]]
    source = artifact["workflow_run"]
    if (source["head_sha"] != sha or source["id"] != run_id or source["head_branch"] != "main"
            or source["repository_id"] != source["head_repository_id"]):
        raise ValueError("Unexpected web archive origin")
    raw = api(f'artifacts/{artifact["id"]}/zip')
    if artifact["digest"] != "sha256:" + hashlib.sha256(raw).hexdigest():
        raise ValueError("Web archive verification failed")
    with zipfile.ZipFile(io.BytesIO(raw)) as zipped:
        archive = zipped.read("portal-web.tar.gz")
    destination = ROOT / "web-builds" / sha
    destination.parent.mkdir(exist_ok=True)
    if not destination.exists():
        with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
                for entry in tar:
                    if (not (entry.isdir() or entry.isfile()) or Path(entry.name).parts[:1] != ("app",)
                            or ".." in Path(entry.name).parts):
                        raise ValueError("Unsafe web bundle entry")
                tar.extractall(staging, filter="data")
            Path(staging).chmod(0o755)
            Path(staging).rename(destination)
    if json.loads((destination / "app/version.json").read_bytes())["commit"] != sha:
        raise ValueError("Mismatched web revision")
    link = SOURCE / "static/app"
    if not link.exists():
        link.symlink_to(destination / "app")
    if link.resolve() != destination / "app":
        raise ValueError("Unexpected existing web link")


def network():
    # The relay addresses are specific to the new Google Compute Engine NIC.
    def address(path):
        url = "http://169.254.169.254/computeMetadata/v1/instance/network-interfaces/0/" + path
        request = urllib.request.Request(url, headers={"Metadata-Flavor": "Google"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5) as reply:
            return str(ipaddress.IPv4Address(reply.read().decode().strip()))

    internal, external = address("ip"), address("access-configs/0/external-ip")
    relay = Path("/etc/turnserver.conf")
    data = relay.read_text()
    for key, address_value in (("listening-ip", internal), ("relay-ip", internal),
                               ("external-ip", external + "/" + internal)):
        data = re.sub(rf"^{key}=.*$", f"{key}={address_value}", data, flags=re.M)
    atomic(relay, data.encode(), 0o640, (0, relay.stat().st_gid))


def provision(runtime, jobs):
    user = jobs["user"]
    sha = subprocess.check_output(["git", "-C", SOURCE, "rev-parse", "HEAD"], text=True).strip()
    run("bash", SOURCE / "deploy/sync-runtime.sh")
    install_web(user, sha)
    network()
    run("apparmor_parser", "-r", "/etc/apparmor.d/buildplay-bwrap")
    depot = Path("/opt/buildplay-game-audit")
    tools = depot / "current/game_platform"
    tools.mkdir(parents=True, exist_ok=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(SOURCE / name, tools / name)
    run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", cwd=tools)
    run(tools / "node_modules/.bin/playwright", "install", "chromium",
        env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(depot / "browsers")})
    account = pwd.getpwnam(user)
    home = Path(account.pw_dir)
    repo = home / "dev/game_platform"
    if not (repo / ".git").exists():
        user_command(user, "mkdir", "-p", repo.parent)
        user_command(user, "git", "clone", "git@github.com:yoav-zibin/course.git", str(repo))
    for checkout in jobs["worktrees"]:
        target = home / relative(checkout)
        if not target.exists():
            user_command(user, "mkdir", "-p", target.parent)
            if checkout == ".local/share/buildplay-ci-health/course":
                # The CI monitor needs its own branch and fetches for disposable repair checkouts.
                user_command(user, "git", "clone", "--local", repo, target)
                user_command(user, "git", "-C", target, "remote", "set-url", "origin",
                             "git@github.com:yoav-zibin/course.git")
            else:
                user_command(user, "git", "-C", repo, "worktree", "add", "--detach", target, sha)
    run("install", "-d", "-m", "755", "/var/log/game-platform")
    run("install", "-d", "-m", "700", "/var/lib/buildplay-chat-media")
    run("systemctl", "daemon-reload")
    run("loginctl", "enable-linger", user)
    run("systemctl", "start", f"user@{account.pw_uid}.service")
    run(ROOT / ".venv/bin/python", "-m", "game_platform.deployment_cache", ROOT / "config.json", sha, cwd=ROOT)
    ports = set(re.findall(r"reverse_proxy 127.0.0.1:(800[12])", Path("/etc/caddy/Caddyfile").read_text()))
    if len(ports) != 1:
        raise ValueError("Unexpected initial proxy configuration")
    run("python3", SOURCE / "deploy/slot-manager.py", "stage", ports.pop())
    restore_queues(runtime, user)
    atomic(ROOT / "provisioned", sha.encode())
    print("Prepared replacement. Reconcile delivery queues and fence the old VM before activation.")


def queue_command(runtime, user, action, *args):
    user_command(user, ROOT / ".venv/bin/python", "-I", "/usr/local/lib/buildplay/backup_queues.py",
                 action, "--project", runtime.connection["project_id"],
                 "--namespace", runtime.connection["namespace"], *args)


def restore_queues(runtime, user):
    home = Path(pwd.getpwnam(user).pw_dir)
    mail = Path("/var/lib/buildplay-mail")
    run("install", "-d", "-o", user, "-g", user, "-m", "700", mail)
    output = home / ".local/state/buildplay-queue-restore"
    queue_command(runtime, user, "restore", "--output", output)
    for name, path in (("mail", mail / "outbox.sqlite3"),
                       ("feedback", home / ".local/share/buildplay-bug-reports/feedback.sqlite3")):
        if list(path.parent.glob(path.name + "*")):
            raise RuntimeError("Preserve existing queue and WAL files before recovery")
        user_command(user, "install", "-m", "600", output / (name + ".sqlite3"), path)


def activate(runtime):
    _, jobs = runtime.read("jobs")
    user = jobs["user"]
    marker = ROOT / "provisioned"
    if marker.read_text() != subprocess.check_output(["git", "-C", SOURCE, "rev-parse", "HEAD"], text=True).strip():
        raise ValueError("Replacement revision changed")
    queue_command(runtime, user, "claim")
    run("systemctl", "enable", *jobs["system_units"])
    run("systemctl", "start", "buildplay-outbound-mail.service", "game-platform.service")
    run("systemctl", "start", "buildplay-queue-shutdown.service")
    run("systemctl", "reload-or-restart", "caddy.service", "coturn.service")
    run("systemctl", "start", *[unit for unit in jobs["system_units"] if unit.endswith(".timer")])
    user_command(user, "systemctl", "--user", "daemon-reload")
    user_command(user, "systemctl", "--user", "enable", "--now", *jobs["user_units"])
    marker.unlink()
