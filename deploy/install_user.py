"""Unprivileged half of VM setup. The parent sends only this user's files."""
import base64
import grp
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def relative(name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError("Invalid user path")
    return path


def write_files(base, files):
    for name, (data, mode, group) in files.items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700 if base != Path("/") else 0o755)
        if not path.parent.resolve().is_relative_to(base) or path.is_symlink():
            raise ValueError("Unsafe VM file path")
        owner = (0, grp.getgrnam(group).gr_gid) if group else None
        if path.exists() and path.read_bytes() == data and path.stat().st_mode & 0o7777 == mode:
            if not owner or (path.stat().st_uid, path.stat().st_gid) == owner:
                continue
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            try:
                stream.write(data)
                stream.flush()
                if owner:
                    os.fchown(stream.fileno(), *owner)
                os.fchmod(stream.fileno(), mode)
                os.replace(stream.name, path)
            finally:
                Path(stream.name).unlink(missing_ok=True)


def apply_user():
    """Operate inside the home directory only with its owner's privileges."""
    if os.getuid() == 0:
        raise ValueError("Expected the unprivileged service account")
    payload = json.load(sys.stdin)
    home = Path.home()
    for directory in payload["directories"]:
        (home / relative(directory)).mkdir(parents=True, exist_ok=True, mode=0o700)
    write_files(home, {relative(k): (base64.b64decode(v), mode, None)
                       for k, (v, mode) in payload["files"].items()})
    # Preserve unrelated cron entries and avoid duplicate dispatch on repeated installs.
    if payload["cron"] is None:
        return
    current = subprocess.run(["crontab", "-l"], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    if current.returncode and "no crontab" not in current.stderr:
        raise RuntimeError("Could not inspect crontab")
    managed = ("/buildplay-carousel-review/", "/buildplay-ci-review/", "/buildplay-ci-health/")
    others = [line for line in current.stdout.splitlines()
              if not any(pattern in line for pattern in managed) and line != "# BuildPlay CI health monitor"]
    cron = "".join(line + "\n" for line in others) + payload["cron"]
    if cron != current.stdout:
        subprocess.run(["crontab", "-"], input=cron, text=True, check=True)


if __name__ == "__main__":
    apply_user()
