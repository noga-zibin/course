"""Fixed-cardinality resource alerts for Cloud Logging and the daily review."""
import atexit
import logging
import threading
from collections import Counter

from game_platform.observability import log_event


def _emit(rule, count):
    log_event("resource_limit", f"BuildPlay resource limit reached ({rule})",
              level=logging.ERROR, rule=rule, occurrences=count)


class LimitEvents:
    """Log the first hit immediately. Count repeat hits without flooding the disk."""

    def __init__(self):
        self.lock = threading.Lock()
        self.counts = Counter()
        self.timer = None

    def record(self, rule):
        # Callers supply constants only. Never attach paths, header values,
        # identities, exception messages, filenames or request bodies.
        with self.lock:
            self.counts[rule] += 1
            first = self.counts[rule] == 1
            if self.timer is None:
                self.timer = threading.Timer(60, self.flush)
                self.timer.daemon = True
                self.timer.start()
        if first:
            _emit(rule, 1)

    def flush(self):
        with self.lock:
            counts, self.counts = self.counts, Counter()
            if self.timer:
                self.timer.cancel()
                self.timer = None
        for rule, count in counts.items():
            if count > 1:
                _emit(rule, count - 1)


_events = LimitEvents()
limit_hit = _events.record
atexit.register(_events.flush)


def rejection(rule, status, detail):
    from fastapi import HTTPException

    limit_hit(rule)
    error = HTTPException(status, detail)
    error.limit_logged = True
    return error
