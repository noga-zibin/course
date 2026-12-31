"""Process policy for short-lived Build validators. No service configuration in children."""
import os
from pathlib import Path
import sys

restricted = False


def environment():
    # Keep the package import root, including an operator's temporary symlink.
    # Do not inherit provider tokens, cloud settings, search paths or proxies.
    return {"PYTHONPATH": str(Path(__file__).absolute().parent.parent),
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1"}


def restrict(*, cpu_seconds):
    """Load trusted modules first, then shed privileges before reading any game data."""
    global restricted
    if sys.platform != "linux":
        return
    import resource
    import pwd

    # Some production checkouts are unreadable after dropping the service UID.
    from game_platform import (declarative_ui, game_artifacts, game_checks, game_contract,
                               game_text, game_traces, game_tutorial, game_ui_actions,
                               game_walkthrough, public_game_state, translation)
    from game_platform.game_catalog import game_categories
    game_categories()
    if os.geteuid() == 0:
        nobody = pwd.getpwnam("nobody")
        os.setgroups([])
        os.setgid(nobody.pw_gid)
        os.setuid(nobody.pw_uid)
    for key, limit in ((resource.RLIMIT_AS, 768 * 1024 * 1024), (resource.RLIMIT_CPU, cpu_seconds),
                       (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        _, hard = resource.getrlimit(key)
        cap = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
        resource.setrlimit(key, (cap, cap))

    # Defense in depth for accidental I/O in Python validators. QuickJS itself
    # has no file, network, process or credential bindings.
    def deny_io(event, args):
        if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.fork", "os.system")):
            raise PermissionError("Unavailable in game checks")

    sys.addaudithook(deny_io)
    restricted = True
