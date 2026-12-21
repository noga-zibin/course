"""Publish separate private runtime settings for trusted review services."""
import json
import os
from pathlib import Path
import pwd
import tempfile
import sys

sys.path.insert(0, "/opt/game-platform")
from game_platform.config import load_config

directory = Path("/run/buildplay-review")
directory.mkdir(mode=0o711, exist_ok=True)
if directory.is_symlink() or directory.stat().st_uid != 0 or directory.stat().st_mode & 0o022:
    raise SystemExit("Unsafe review configuration directory")
owner = pwd.getpwnam("yoav_zibin")
source = load_config(Path("/opt/game-platform/config.json"))


def publish(name, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as f:
        try:
            json.dump(data, f)
            f.flush()
            os.fchown(f.fileno(), owner.pw_uid, owner.pw_gid)
            os.replace(f.name, directory / name)
        finally:
            Path(f.name).unlink(missing_ok=True)


provider = source.auth.email.provider
publish("service.json", {"auth": {"email": {"provider": provider}}})
if source.master_password:
    publish("admin.json", {"master_password": source.master_password})
else:
    (directory / "admin.json").unlink(missing_ok=True)
