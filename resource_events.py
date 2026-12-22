"""Fixed-cardinality resource alerts for Cloud Logging and the daily review."""
import logging
import threading
from collections import Counter
from pathlib import Path

from game_platform.observability import log_event


def _emit(rule, count, **sample):
    log_event("resource_limit", f"BuildPlay resource limit reached ({rule})",
              level=logging.ERROR, rule=rule, occurrences=count, **sample)


class LimitEvents:
    """Log the first hit immediately. Count repeat hits without flooding the disk."""

    def __init__(self):
        self.lock = threading.Lock()
        self.counts = Counter()
        self.immediate = Counter()
        self.account_sampled = set()
        self.timer = None

    def record(self, rule, **sample):
        # Callers supply constant rules. Admission may attach an operator-only
        # sample with a verified account or opaque visitor tag.
        with self.lock:
            self.counts[rule] += 1
            has_account = bool(sample.get("user_id"))
            emit = self.counts[rule] == 1 or (has_account and rule not in self.account_sampled)
            if emit:
                self.immediate[rule] += 1
                if has_account:
                    self.account_sampled.add(rule)
            if self.timer is None:
                self.timer = threading.Timer(60, self.flush)
                self.timer.daemon = True
                self.timer.start()
        if emit:
            _emit(rule, 1, **sample)

    def flush(self):
        with self.lock:
            repeats = self.counts - self.immediate
            self.counts.clear()
            self.immediate.clear()
            self.account_sampled.clear()
            if self.timer:
                self.timer.cancel()
                self.timer = None
        for rule, count in repeats.items():
            _emit(rule, count)


_events = LimitEvents()
limit_hit = _events.record
flush_limits = _events.flush


def rejection(rule, status, detail):
    from fastapi import HTTPException

    limit_hit(rule)
    error = HTTPException(status, detail)
    error.limit_logged = True
    return error


def worker_limits():
    """Poll cumulative cgroup counters for the active worker and all its children."""
    path = Path("/proc/self/cgroup")
    if not path.exists():
        return None
    membership = path.read_text().strip()
    if not membership.startswith("0::/system.slice/game-platform.service/slot-"):
        return None
    group = Path("/sys/fs/cgroup") / membership.removeprefix("0::/")

    def counters():
        cpu = dict(line.split() for line in (group / "cpu.stat").read_text().splitlines())
        memory = dict(line.split() for line in (group / "memory.events").read_text().splitlines())
        return {"api_cpu_quota": int(cpu.get("nr_throttled", 0)),
                **{"api_memory_" + key: int(memory[key]) for key in ("high", "max", "oom_kill")}}

    previous = counters()

    def poll():
        current = counters()
        for rule, count in current.items():
            if count > previous[rule]:
                limit_hit(rule)
        previous.update(current)

    return poll
