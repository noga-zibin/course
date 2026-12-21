"""Install the authenticated BuildPlay job inventory. Never run a job to verify it."""
import argparse
import base64
import json
from pathlib import Path
import pwd
import subprocess

from game_platform.firebase_runtime import ROOT, connect, relative
from game_platform.agent_content import validate
from game_platform.deploy.install_user import write_files

SOURCE = ROOT / "game_platform"
SYSTEM_ROOTS = ("etc/systemd/system/", "etc/buildplay/", "etc/superfan/", "etc/game-platform/",
                "usr/local/lib/buildplay/", "usr/local/lib/buildplay-weekly-chaos/", "usr/local/lib/superfan/",
                "opt/game-platform/setup/")
SYSTEM_FILES = {"etc/turnserver.conf", "etc/caddy/Caddyfile", "etc/google-cloud-ops-agent/config.yaml",
                "etc/apparmor.d/buildplay-bwrap", "opt/game-platform/builder-codex-user",
                "opt/game-platform/config.analytics.key", "opt/game-platform/ram-write-back.enabled"}
USER_ROOTS = (".config/buildplay/audit-root-github-monitor.json", ".config/systemd/user/", ".local/share/buildplay-", ".local/state/buildplay-",
              ".local/share/game-platform-performance/", ".local/bin/buildplay-", ".local/bin/course-",
              "Documents/Codex/")


def plan(entries, *, user=False, initial=False):
    result = {}
    for name, spec in entries.items():
        path = relative(name)
        if not name.startswith(USER_ROOTS if user else SYSTEM_ROOTS) and (user or name not in SYSTEM_FILES):
            raise ValueError("Unexpected VM installation path")
        if spec.get("initial") and not initial:
            continue
        mode = spec["mode"]
        if mode not in (0o600, 0o640, 0o644, 0o700, 0o750, 0o755):
            raise ValueError("Invalid VM file permissions")
        if "source" in spec:
            source = SOURCE / relative(spec["source"])
            if not source.resolve().is_relative_to(SOURCE) or source.is_symlink():
                raise ValueError("Invalid job source")
            data = source.read_bytes()
        elif "base64" in spec:
            data = base64.b64decode(spec["base64"], validate=True)
        else:
            data = spec["text"].encode()
        result[path] = (data, mode, spec.get("group"))
    return result


def user_command(user, *args, **kwargs):
    return subprocess.run(["runuser", "-u", user, "--", "env", "-u", "NODE_OPTIONS",
                           "XDG_RUNTIME_DIR=/run/user/" + str(pwd.getpwnam(user).pw_uid), *args],
                          cwd="/", check=True, **kwargs)


def sync(runtime, *, initial=False, verify=False):
    rev, jobs = runtime.read("jobs")
    user = jobs["user"]
    if pwd.getpwnam(user).pw_uid == 0:
        raise ValueError("Expected a non-root job owner")
    system = plan(jobs["system"], initial=initial)
    personal = plan(jobs["home"], user=True, initial=initial)
    if not verify:
        write_files(Path("/"), system)
        files = {str(k): (base64.b64encode(data).decode(), mode) for k, (data, mode, _) in personal.items()}
        payload = {"files": files, "directories": jobs["directories"], "cron": None if initial else jobs["cron"]}
        # Use the installed root-owned helper, without importing the web package as the user.
        user_command(user, "/usr/bin/python3", "-I", "/usr/local/lib/buildplay/install-user.py",
                     input=json.dumps(payload).encode())
    print(f"Firebase jobs {rev} ({len(system)} system files, {len(personal)} user files)")
    return jobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "sync", "provision", "activate"))
    args = parser.parse_args()
    runtime = connect()
    runtime.settings()
    initial = args.action == "provision"
    if initial and subprocess.run(["systemctl", "is-active", "--quiet", "game-platform"]).returncode == 0:
        raise SystemExit("Provisioning requires an inactive replacement host")
    if args.action == "verify":
        validate(runtime.read("reference")[1]["files"])
        sync(runtime, initial=True, verify=True)
        return
    if args.action == "activate":
        from game_platform.deploy.bootstrap import activate
        return activate(runtime)
    runtime.hydrate(validate=validate)
    jobs = sync(runtime, initial=initial)
    if initial:
        from game_platform.deploy.bootstrap import provision
        provision(runtime, jobs)


if __name__ == "__main__":
    main()
