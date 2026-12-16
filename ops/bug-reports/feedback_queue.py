"""Private durable input, result and outbox ledger shared by the VM services."""
from contextlib import contextmanager
import json
import sqlite3
import time
import uuid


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
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            seq INTEGER PRIMARY KEY, event TEXT UNIQUE NOT NULL, run TEXT UNIQUE NOT NULL,
            report TEXT NOT NULL, source TEXT NOT NULL, input TEXT NOT NULL, priority INTEGER NOT NULL,
            due REAL NOT NULL, attempts INTEGER DEFAULT 0, error TEXT, prepared TEXT,
            finished REAL, delivery TEXT, delivered REAL, evaluated REAL)""")
        db.execute("CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(finished, due, priority)")
        db.execute("CREATE TABLE IF NOT EXISTS cursors (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, job INTEGER NOT NULL,
                      kind TEXT NOT NULL, created REAL NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS audits (created REAL, result TEXT)")


def enqueue(db, identifier, event, source, data=None, *, priority=0, delay=0):
    inserted = db.execute("""INSERT OR IGNORE INTO jobs(event,run,report,source,input,priority,due)
                  VALUES(?,?,?,?,?,?,?)""", (event, str(uuid.uuid4()), identifier, source,
                  json.dumps(data or {}), priority, time.time() + delay))
    if inserted.rowcount:
        db.execute("INSERT INTO activity(job,kind,created) VALUES(?,?,?)", (inserted.lastrowid, "queued", time.time()))


def cursor(db, name):
    row = db.execute("SELECT value FROM cursors WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


def checkpoint(db, name, value):
    db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?)", (name, json.dumps(value)))



def release_daily_jobs(state):
    with database(state) as db:
        migration = "immediate-feedback-v1"
        if cursor(db, migration):
            return
        db.execute("""UPDATE jobs SET due=min(due, ?), priority=0
                      WHERE finished IS NULL AND attempts=0
                        AND source IN ('submission', 'reply', 'recovery')""", (time.time(),))
        db.execute("""UPDATE jobs SET due=min(due, (SELECT min(created) FROM activity
                          WHERE job=jobs.seq AND kind='queued')
                          + coalesce(json_extract(input, '$.verification_delay'),
                                     json_extract(input, '$.pending_delay'), 600))
                      WHERE finished IS NULL AND attempts=0 AND source='followup'
                        AND EXISTS (SELECT 1 FROM activity WHERE job=jobs.seq AND kind='queued')""")
        checkpoint(db, migration, True)
