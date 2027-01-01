"""Use the shared VM's installed push checks in independent worker clones."""
import os
from pathlib import Path
import subprocess

SHARED_HOOK = Path.home() / "dev/game_platform/.git/hooks/pre-push"


def link_pre_push(checkout):
    # A shared clone borrows objects, but Git does not copy its hooks.
    # Use only the operator-installed wrapper, never a file from the review.
    hooks = checkout / ".git/hooks"
    hook = hooks / "pre-push"
    if not SHARED_HOOK.is_file() or not os.access(SHARED_HOOK, os.X_OK):
        print("Shared VM pre-push hook unavailable.", flush=True)
        return
    if (not hooks.is_dir() or hooks.is_symlink() or hooks.parent.is_symlink()
            or hook.exists() or hook.is_symlink()):
        return
    effective = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "hooks/pre-push"],
        cwd=checkout, text=True, timeout=10,
    ).strip()
    if Path(effective) == hook.absolute():
        hook.symlink_to(SHARED_HOOK)
