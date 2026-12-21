"""Host-mediated scratch writes. Isolated programs only receive copies."""
from game_platform.resource_events import limit_hit
from threading import Lock

MAX_FILES = 16
BUILD_BYTES = 6 * 1024 * 1024
PERSONAL_BYTES = 512 * 1024
_lock = Lock()


def write(path, text, limit):
    data = text.encode("utf-8")
    with _lock:
        siblings = [p for p in path.parent.iterdir() if p != path]
        if len(siblings) >= MAX_FILES:
            limit_hit("scratch_files")
            raise ValueError("The request reached its scratch file limit. Reuse an existing filename.")
        if len(data) + sum(p.stat().st_size for p in siblings) > limit:
            limit_hit("build_scratch_bytes" if limit == BUILD_BYTES else "personal_scratch_bytes")
            raise ValueError("The request reached its total scratch byte limit. Shorten an existing file.")
        path.write_bytes(data)
