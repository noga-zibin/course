"""Private durable input, result and outbox ledger shared by the VM services."""
from contextlib import contextmanager
import json
import sqlite3
import time
import uuid


FOLLOWUP_SECONDS = 2 * 60 * 60


@contextmanager
def database(state):
    db = sqlite3.connect(state / "feedback.sqlite3", timeout=20)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(state):
    with database(state) as db:
        db.execute("PRAGMA journal_mode=WAL")
        # Serving and evaluation can start together against an older database.
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            seq INTEGER PRIMARY KEY, event TEXT UNIQUE NOT NULL, run TEXT UNIQUE NOT NULL,
            report TEXT NOT NULL, source TEXT NOT NULL, input TEXT NOT NULL, priority INTEGER NOT NULL,
            due REAL NOT NULL, attempts INTEGER DEFAULT 0, error TEXT, prepared TEXT,
            finished REAL, delivery TEXT, delivered REAL, evaluated REAL,
            build_poll_due REAL, retry_due REAL)""")
        job_columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
        if "build_poll_due" not in job_columns:
            db.execute("ALTER TABLE jobs ADD COLUMN build_poll_due REAL")
        if "retry_due" not in job_columns:
            db.execute("ALTER TABLE jobs ADD COLUMN retry_due REAL")
        db.execute("CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(finished, due, priority)")
        db.execute("CREATE TABLE IF NOT EXISTS cursors (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, job INTEGER NOT NULL,
                      kind TEXT NOT NULL, created REAL NOT NULL, eligible_at REAL, scheduled_by TEXT)""")
        activity_columns = {row["name"] for row in db.execute("PRAGMA table_info(activity)")}
        if "eligible_at" not in activity_columns:
            db.execute("ALTER TABLE activity ADD COLUMN eligible_at REAL")
        if "scheduled_by" not in activity_columns:
            db.execute("ALTER TABLE activity ADD COLUMN scheduled_by TEXT")
        db.execute("CREATE TABLE IF NOT EXISTS audits (created REAL, result TEXT)")


def enqueue(db, identifier, event, source, data=None, *, priority=0, delay=0):
    eligible_at = time.time() + delay
    inserted = db.execute("""INSERT OR IGNORE INTO jobs(event,run,report,source,input,priority,due)
                  VALUES(?,?,?,?,?,?,?)""", (event, str(uuid.uuid4()), identifier, source,
                  json.dumps(data or {}), priority, eligible_at))
    if inserted.rowcount:
        log_event(db, inserted.lastrowid, "queued", eligible_at=eligible_at)


def log_event(db, seq, kind, *, eligible_at=None, scheduled_by=None):
    """Record event-time eligibility and the source of an attempt's schedule when known."""
    db.execute("INSERT INTO activity(job,kind,created,eligible_at,scheduled_by) VALUES(?,?,?,?,?)",
               (seq, kind, time.time(), eligible_at, scheduled_by))


def cursor(db, name):
    row = db.execute("SELECT value FROM cursors WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


def checkpoint(db, name, value):
    db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?)", (name, json.dumps(value)))



def release_daily_jobs(state):
    with database(state) as db:
        migration = "two-hour-followups-v1"
        if cursor(db, migration):
            return
        db.execute("""UPDATE jobs SET due=min(due, ?), priority=0
                      WHERE finished IS NULL AND attempts=0
                        AND prepared IS NULL AND build_poll_due IS NULL AND retry_due IS NULL
                        AND source IN ('submission', 'reply', 'recovery')""", (time.time(),))
        # Normalize legacy backoff once. Preserve Build polling, failed
        # attempts, prepared results and immediate resumes after approval.
        for key in ("verification_delay", "pending_delay"):
            path = "$." + key
            db.execute("""UPDATE jobs SET due=(SELECT min(created) FROM activity
                              WHERE job=jobs.seq AND kind='queued') + ?,
                          input=json_set(input, ?, ?)
                          WHERE finished IS NULL AND attempts=0 AND source='followup'
                            AND prepared IS NULL AND build_poll_due IS NULL AND retry_due IS NULL
                            AND json_type(input, ?)='integer'
                            AND EXISTS (SELECT 1 FROM activity WHERE job=jobs.seq AND kind='queued')""",
                       (FOLLOWUP_SECONDS, path, FOLLOWUP_SECONDS, path))
        checkpoint(db, migration, True)
