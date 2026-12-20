"""Shared Git object cache and scoped read-only access to a pinned core tree."""

import fcntl
import os
from pathlib import PurePosixPath
import subprocess
import time

CORE_REMOTE = "https://github.com/yoav-zibin/course.git"
CORE_REF = "refs/buildplay/core"
CORE_TOOLS = {"list_core_directory", "read_core_file"}
PAGE_SIZE = 60
TEXT_PAGE_BYTES = 16 * 1024


class CoreSourceError(RuntimeError):
    pass


class CoreRepository:
    def __init__(self, directory):
        self.directory = directory

    def git(self, *arguments, timeout=8):
        return subprocess.run(
            ["git", "--git-dir", str(self.directory), *arguments],
            check=True, capture_output=True, timeout=timeout,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"},
        ).stdout

    def snapshot(self):
        """Pin the shared builder mirror without a network call on warm reads."""
        try:
            commit = self.git("rev-parse", "--verify", CORE_REF).decode("ascii").strip()
        except (OSError, subprocess.SubprocessError):
            return self.refresh()
        return CoreSnapshot(self, commit)

    def refresh(self):
        # The mirror has no working tree or local commits. Moving its ref to
        # upstream gives each author a clean equivalent of a rebased checkout.
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (self.directory / "buildplay-refresh.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if not (self.directory / "HEAD").is_file():
                    self.git("init", "--bare", "--quiet")
                for attempt in range(2):
                    try:
                        self.git("-c", "gc.auto=0", "fetch", "--quiet", "--no-tags", "--depth=1",
                                 "--no-write-fetch-head", CORE_REMOTE,
                                 f"+refs/heads/main:{CORE_REF}", timeout=45)
                        break
                    except (OSError, subprocess.SubprocessError):
                        if attempt:
                            raise
                        time.sleep(1)
                return CoreSnapshot(self, self.git("rev-parse", CORE_REF).decode("ascii").strip())
        except (OSError, subprocess.SubprocessError):
            raise CoreSourceError("BuildPlay could not refresh the core repository from GitHub.") from None


class CoreSnapshot:
    def __init__(self, repository, commit):
        self.repository = repository
        self.commit = commit

    def _entries(self, path):
        if path != "core" and not path.startswith("core/"):
            raise CoreSourceError("Use paths under core/.")
        relative = path.removeprefix("core").lstrip("/")
        if path != "core" and any(part in {"", ".", ".."} for part in path.split("/")[1:]):
            raise CoreSourceError("Use a normalized path under core/.")
        ref = f"{self.commit}:{relative}" if relative else self.commit
        try:
            listing = self.repository.git("ls-tree", "-z", "-l", ref)
        except subprocess.SubprocessError:
            raise CoreSourceError("No such core directory.") from None
        entries = []
        for record in listing.split(b"\0"):
            if not record:
                continue
            metadata, name = record.split(b"\t", 1)
            mode, kind, oid, size = metadata.decode("ascii").split()
            entries.append((name.decode("utf-8", errors="replace"), mode, kind, oid,
                            int(size) if size != "-" else None))
        return entries

    def list_directory(self, path, offset):
        if type(offset) is not int or offset < 0:
            raise CoreSourceError("Use a nonnegative offset.")
        entries = self._entries(path)
        return {"commit": self.commit, "path": path, "entries": [
            {"name": name, "type": "file" if mode in {"100644", "100755"} else kind,
             "bytes": size}
            for name, mode, kind, _, size in entries[offset:offset + PAGE_SIZE]
        ], "next_offset": offset + PAGE_SIZE if offset + PAGE_SIZE < len(entries) else None}

    def read_file(self, path, start_line, line_count, column=0):
        if (type(start_line) is not int or type(line_count) is not int or type(column) is not int
                or start_line < 1 or not 1 <= line_count <= 200 or column < 0
                or not path.startswith("core/") or path.endswith("/")):
            raise CoreSourceError("Use a core file path, a 1-based line, and a line count of 1 to 200.")
        file_path = PurePosixPath(path)
        parent, _, name = path.rpartition("/")
        if str(file_path) != path or name in {".", ".."}:
            raise CoreSourceError("Use a normalized path under core/.")
        for entry_name, mode, _, oid, size in self._entries(parent):
            if name == entry_name and mode in {"100644", "100755"}:
                if size is None or size > 4 * 1024 * 1024:
                    raise CoreSourceError("Only tracked text files up to 4 MiB can be read.")
                try:
                    raw = self.repository.git("cat-file", "blob", oid)
                    if b"\0" in raw:
                        raise UnicodeError
                    lines = raw.decode("utf-8").splitlines(keepends=True)
                except UnicodeError:
                    raise CoreSourceError("This core file is not UTF-8 text.") from None
                except subprocess.SubprocessError:
                    raise CoreSourceError("The core file could not be read.") from None
                break
        else:
            raise CoreSourceError("No such tracked core text file.")
        line_index = start_line - 1
        text = ""
        # Bound the tool response even for minified files with very long lines.
        # Paginate in Unicode code points using a worst-case byte estimate.
        char_budget = TEXT_PAGE_BYTES // 4
        end = min(line_index + line_count, len(lines))
        while line_index < end:
            part = lines[line_index][column:]
            remaining = char_budget - len(text)
            if len(part) > remaining:
                text += part[:remaining]
                column += remaining
                break
            text += part
            line_index += 1
            column = 0
        return {"commit": self.commit, "path": path, "text": text, "start_line": start_line,
                "next_line": line_index + 1 if line_index < len(lines) else None,
                "next_column": column}
