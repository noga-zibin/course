"""BuildPlay's private asynchronous Gmail outbox. Only the delivery worker uses SMTP."""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate
import hashlib
import imaplib
import json
import mimetypes
import os
from pathlib import Path
import re
import smtplib
import socket
import socketserver
import sqlite3
import ssl
import threading
import time
import uuid

ACCOUNT = "yoavgamingcoursezibin@gmail.com"
OWNER = "yoav.zibin@gmail.com"
FEEDBACK_FROM = "BuildPlay <admin@buildplay.fun>"
SOCKET = "/run/buildplay-mail/outbox.sock"
DATABASE = Path("/var/lib/buildplay-mail/outbox.sqlite3")
MINUTE = 10
DAY = 450
MAX_PACKET = 32 * 1024 * 1024


class QueueError(RuntimeError):
    pass


class OutboundMail:
    """Return only after the private broker commits the request to disk."""

    def __init__(self, path=SOCKET):
        self.path = str(path)

    def enqueue(self, reason, payload, *, key=None, ttl=None):
        data = json.dumps({"reason": reason, "payload": payload, "key": key or str(uuid.uuid4()), "ttl": ttl}).encode()
        if len(data) > MAX_PACKET:
            raise QueueError("Email exceeds queue size limit")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(10)
                conn.connect(self.path)
                conn.sendall(data + b"\n")
                with conn.makefile("rb") as reply:
                    result = json.loads(reply.readline(8192))
        except (OSError, ValueError) as exc:
            raise QueueError("Email queue is unavailable") from exc
        if "error" in result:
            raise QueueError(result["error"])
        return result


def addresses(payload):
    result = []
    seen = set()
    for field in ("to", "cc", "bcc"):
        values = payload.get(field, [])
        if not isinstance(values, list):
            raise ValueError("Invalid email recipients")
        for v in values:
            if not isinstance(v, str) or not re.fullmatch(r'[^\s<>,;@"\\]+@[^\s<>,;@"\\]+\.[^\s<>,;@"\\]+', v):
                raise ValueError("Invalid email address")
            if v.casefold() not in seen:
                result.append(v)
                seen.add(v.casefold())
    if not result or not payload.get("to"):
        raise ValueError("Missing email recipient")
    return result


def mime(payload, message_id):
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = FEEDBACK_FROM if payload.get("from") == FEEDBACK_FROM else f"BuildPlay <{ACCOUNT}>"
    for field in ("to", "cc"):
        if payload.get(field):
            msg[field] = ", ".join(payload[field])
    if payload.get("reply_to"):
        msg["Reply-To"] = payload["reply_to"]
    msg["Message-ID"] = message_id
    msg["Date"] = formatdate(localtime=False)
    msg["Subject"] = payload["subject"]
    for key, val in payload.get("headers", {}).items():
        if key not in ("In-Reply-To", "References"):
            raise ValueError("Unexpected email header")
        msg[key] = val
    msg.set_content(payload["text"])
    if payload.get("html"):
        msg.add_alternative(payload["html"], subtype="html")
    for attachment in payload.get("attachments", []):
        name = attachment["filename"]
        kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
        main, sub = kind.split("/", 1)
        msg.add_attachment(base64.b64decode(attachment["content"], validate=True),
                           maintype=main, subtype=sub, filename=name)
    return msg


class Outbox:
    def __init__(self, path=DATABASE):
        self.path = path
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY, dedupe TEXT NOT NULL UNIQUE, digest TEXT NOT NULL, reason TEXT NOT NULL,
                    payload TEXT NOT NULL, remaining TEXT NOT NULL, rejected TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL, priority INTEGER NOT NULL, queued REAL NOT NULL, due REAL NOT NULL,
                    expires REAL, finished REAL, result TEXT, scrubbed INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS auth_cleanup ON messages(status) WHERE expires IS NOT NULL AND scrubbed=0;
                CREATE INDEX IF NOT EXISTS ready ON messages(status,due,priority,queued);
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY, mail TEXT NOT NULL, message_id TEXT UNIQUE NOT NULL,
                    started REAL NOT NULL, charged REAL NOT NULL, finished REAL, recipients TEXT NOT NULL,
                    accepted TEXT NOT NULL DEFAULT '[]', refused TEXT NOT NULL DEFAULT '{}', outcome TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS charges ON attempts(charged);
                CREATE INDEX IF NOT EXISTS mail_attempts ON attempts(mail);
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS external_sent (uid TEXT PRIMARY KEY, sent REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS external_times ON external_sent(sent);
                CREATE VIEW IF NOT EXISTS mail_history AS SELECT m.*,
                    (SELECT count(*) FROM attempts WHERE mail=m.id) AS attempt_count,
                    (SELECT min(started) FROM attempts WHERE mail=m.id)-m.queued AS first_wait_seconds,
                    coalesce(m.finished,unixepoch())-m.queued AS elapsed_seconds FROM messages m;
            """)

            if "provider" not in {col[1] for col in db.execute("PRAGMA table_info(attempts)")}:
                db.execute("ALTER TABLE attempts ADD COLUMN provider TEXT NOT NULL DEFAULT 'gmail'")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()

    @staticmethod
    def insert(db, reason, payload, key, ttl, now, priority):
        recipients = addresses(payload)
        data = json.dumps(payload, sort_keys=True)
        digest = hashlib.sha256((reason + data).encode()).hexdigest()
        row = db.execute("SELECT id,status,digest,remaining,rejected FROM messages WHERE dedupe=?", (key,)).fetchone()
        if row:
            if row["digest"] != digest:
                raise ValueError("Email key already has a different message")
            result = {"id": row["id"], "status": row["status"]}
            if row["status"] == "partial":
                result["undelivered"] = json.loads(row["remaining"]) + json.loads(row["rejected"])
            return result
        identifier = str(uuid.uuid4())
        status = "failed" if len(recipients) > DAY else "queued"
        db.execute("""INSERT INTO messages(id,dedupe,digest,reason,payload,remaining,status,priority,queued,due,
                      expires,finished,result) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (identifier, key, digest, reason, data, json.dumps(recipients), status, priority, now, now,
                    now + ttl if ttl else None, now if status == "failed" else None,
                    "Recipient ceiling exceeded" if status == "failed" else None))
        return {"id": identifier, "status": status}

    def enqueue(self, reason, payload, key, ttl=None):
        if (not isinstance(reason, str) or not 1 <= len(reason) <= 300 or not isinstance(key, str)
                or not 1 <= len(key) <= 512 or ttl is not None and (type(ttl) is not int or ttl <= 0)):
            raise ValueError("Invalid email metadata")
        if key.startswith("feedback/"):
            raise ValueError("Reporter correspondence has moved to the Portal")
        payload = {**payload, "from": f"BuildPlay <{ACCOUNT}>"}
        if key.startswith("daily-feedback-approvals/"):
            payload.update({"from": FEEDBACK_FROM, "to": [OWNER]})
            payload.pop("cc", None)
            payload.pop("bcc", None)
        now = time.time()
        with self.transaction() as db:
            record = self.insert(db, reason, payload, key, ttl, now, 1 if ttl else 5)
            n = len(addresses(payload))
            if n >= 405:
                self.alert(db, "message recipient count", n, DAY, now)
            return record

    @staticmethod
    def setting(db, name):
        row = db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return row[0] if row else 0

    def alert(self, db, limit, demand, cap, now):
        marker = "alert/" + limit
        cooldown = 3600 if limit == "rolling minute" else 86400
        if self.setting(db, marker) > now - cooldown:
            return
        self.insert(db, "Gmail capacity warning", {"to": [OWNER], "subject": "BuildPlay Gmail capacity warning",
                    "text": f"The BuildPlay mail account {ACCOUNT} is approaching or exceeding its {limit} "
                            f"budget. Observed or queued demand: {demand}. Configured cap: {cap}. "
                            "The queue enforces the limit, including this alert. Review the outbound mail history."},
                    str(uuid.uuid4()), None, now, 0)
        db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (marker, now))

    def usage(self, db, since):
        return db.execute("""SELECT (SELECT count(*) FROM attempts WHERE provider='gmail' AND charged>?) +
                             (SELECT count(*) FROM external_sent WHERE sent>?)""", (since, since)).fetchone()[0]

    @staticmethod
    def redact_auth(db):
        # Keep the wording and recipients for audit. A queued credential is
        # needed only until it has been sent or its challenge has expired.
        for row in db.execute("""SELECT id,reason,payload FROM messages WHERE expires IS NOT NULL
                              AND scrubbed=0 AND status IN ('expired','failed','sent','partial')"""):
            payload = json.loads(row["payload"])
            if row["reason"] == "Login code":
                payload["text"] = re.sub(r"(?<=code is )\d+", "[redacted]", payload["text"])
            elif row["reason"] == "Sign-in link":
                payload["text"] = re.sub(r"(?<==)[^\s]+", "[redacted]", payload["text"])
            else:
                continue
            db.execute("UPDATE messages SET payload=?,scrubbed=1 WHERE id=?", (json.dumps(payload), row["id"]))

    def claim(self, now):
        with self.transaction() as db:
            db.execute("""UPDATE messages SET status='expired',finished=?,result='Expired before delivery'
                          WHERE status='queued' AND expires<=?""", (now, now))
            db.execute("UPDATE messages SET status='cancelled',finished=?,result='Moved to Portal' "
                       "WHERE status='queued' AND dedupe GLOB 'feedback/*'", (now,))
            self.redact_auth(db)
            ready = db.execute("SELECT count(*) FROM messages WHERE status='queued' AND due<=?", (now,)).fetchone()[0]
            if not ready:
                return None
            minute = self.usage(db, now - 60)
            daily = self.usage(db, now - 86400)
            if minute + ready >= 9:
                self.alert(db, "rolling minute", minute + ready, MINUTE, now)
            if daily + ready >= 405:
                self.alert(db, "rolling 24 hours", daily + ready, DAY, now)
            if minute >= MINUTE or daily >= DAY or self.setting(db, "provider_pause") > now:
                return None
            row = db.execute("""SELECT * FROM messages WHERE status='queued' AND due<=?
                                ORDER BY priority,queued,rowid LIMIT 1""", (now,)).fetchone()
            message_id = f"<{uuid.uuid4().hex}@buildplay.fun>"
            attempt = db.execute("""INSERT INTO attempts(mail,message_id,started,charged,recipients,outcome)
                                    VALUES(?,?,?,?,?,'connecting')""",
                                 (row["id"], message_id, now, now, row["remaining"])).lastrowid
            db.execute("UPDATE messages SET status='sending' WHERE id=?", (row["id"],))
            return {**dict(row), "attempt": attempt, "message_id": message_id}

    def before_data(self, job, accepted, refused):
        with self.transaction() as db:
            db.execute("UPDATE attempts SET outcome='transmitting',accepted=?,refused=? WHERE id=?",
                       (json.dumps(accepted), json.dumps(refused), job["attempt"]))

    def complete(self, job, accepted, refused, outcome, *, retry=False, quota=False):
        now = time.time()
        with self.transaction() as db:
            recipients = json.loads(job["remaining"])
            rejected = json.loads(job["rejected"])
            rejected.extend(r for r in recipients if refused.get(r, 0) >= 500 and not quota)
            remaining = [r for r in recipients if r not in accepted and r not in rejected]
            if remaining and retry:
                status = "queued"
            elif remaining or rejected:
                total = len(addresses(json.loads(job["payload"])))
                status = "partial" if len(remaining) + len(rejected) < total else "failed"
            else:
                status = "sent"
            count = db.execute("SELECT count(*) FROM attempts WHERE mail=?", (job["id"],)).fetchone()[0]
            due = now + min(3600, 10 * 2 ** min(count - 1, 9))
            if quota:
                db.execute("INSERT OR REPLACE INTO settings VALUES('provider_pause',?)", (now + 86400,))
                self.alert(db, "Google provider quota", count, DAY, now)
            db.execute("""UPDATE attempts SET charged=?,finished=?,outcome=?,accepted=?,refused=? WHERE id=?""",
                       (now, now, outcome, json.dumps(accepted), json.dumps(refused), job["attempt"]))
            db.execute("""UPDATE messages SET status=?,remaining=?,rejected=?,due=?,finished=?,result=? WHERE id=?""",
                       (status, json.dumps(remaining), json.dumps(rejected), due,
                        None if status == "queued" else now, outcome, job["id"]))
            self.redact_auth(db)

    def interrupted(self):
        with self.transaction() as db:
            now = time.time()
            db.execute("""UPDATE messages SET status='uncertain',result='Checking Gmail Sent for acceptance'
                 WHERE status='sending' AND id IN (SELECT mail FROM attempts WHERE outcome='transmitting')""")
            db.execute("UPDATE messages SET status='queued',due=? WHERE status='sending'", (now,))
            db.execute("""UPDATE attempts SET finished=?,charged=?,outcome=CASE outcome WHEN 'transmitting'
                       THEN 'uncertain' ELSE 'interrupted before DATA' END WHERE finished IS NULL""", (now, now))


def send_one(box, job, password):
    accepted, refused = [], {}
    transmitting = False
    try:
        payload = json.loads(job["payload"])
        msg = mime(payload, job["message_id"]).as_bytes()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20, context=ssl.create_default_context()) as smtp:
            smtp.login(ACCOUNT, password)
            code, response = smtp.mail(ACCOUNT)
            if code != 250:
                raise smtplib.SMTPResponseException(code, response)
            for address in json.loads(job["remaining"]):
                code, response = smtp.rcpt(address)
                if 200 <= code < 300:
                    accepted.append(address)
                elif b"quota" in response.lower() or b"sending limit" in response.lower():
                    raise smtplib.SMTPResponseException(code, response)
                else:
                    refused[address] = code
            if accepted:
                if job["expires"] is not None and job["expires"] <= time.time():
                    box.complete(job, [], refused, "Challenge expired before SMTP DATA", retry=True)
                    return
                box.before_data(job, accepted, refused)
                transmitting = True
                code, response = smtp.data(msg)
                if code != 250:
                    raise smtplib.SMTPResponseException(code, response)
            box.complete(job, accepted, refused, "Gmail accepted" if accepted else "Recipients refused", retry=True)
            transmitting = False
            # QUIT failure after confirmed acceptance must not undo that result.
            return
    except smtplib.SMTPResponseException as exc:
        with box.transaction() as db:
            if db.execute("SELECT finished FROM attempts WHERE id=?", (job["attempt"],)).fetchone()[0]:
                return
        quota = any(term in exc.smtp_error.lower() for term in (b"quota", b"sending limit", b"too many messages"))
        box.complete(job, [], refused, f"SMTP {exc.smtp_code}", retry=quota or exc.smtp_code < 500
                     or isinstance(exc, smtplib.SMTPAuthenticationError), quota=quota)
    except (OSError, smtplib.SMTPException) as exc:
        with box.transaction() as db:
            if db.execute("SELECT finished FROM attempts WHERE id=?", (job["attempt"],)).fetchone()[0]:
                return
        if transmitting:
            box.interrupted()
        else:
            box.complete(job, [], refused, type(exc).__name__, retry=True)
    except (ValueError, TypeError, KeyError) as exc:
        box.complete(job, [], {}, "Invalid MIME payload: " + type(exc).__name__)


def sync_sent(box, password):
    # Account for recent sends through Gmail itself and reconcile ambiguous SMTP responses.
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=20, ssl_context=ssl.create_default_context()) as mail:
        mail.login(ACCOUNT, password)
        status, folders = mail.list()
        if status != "OK":
            raise RuntimeError("Cannot list Gmail folders")
        folder = next(line.partition(b") ")[2].partition(b" ")[2] for line in folders if isinstance(line, bytes)
                      and b"\\sent" in line.partition(b") ")[0].lower().lstrip(b"(").split())
        if mail.select(folder, readonly=True)[0] != "OK":
            raise RuntimeError("Cannot open Sent")
        validity = mail.response("UIDVALIDITY")[1][0].decode()
        through = int(mail.response("UIDNEXT")[1][0]) - 1
        key = "sent/" + validity
        with box.transaction() as db:
            after = int(box.setting(db, key))
        if through <= after:
            return
        since = datetime.fromtimestamp(time.time() - 3 * 86400, timezone.utc).strftime("%d-%b-%Y")
        status, data = mail.uid("SEARCH", None, "UID", f"{after+1}:{through}", "SINCE", since)
        if status != "OK":
            raise RuntimeError("Cannot check Sent")
        for uid in data[0].split():
            status, parts = mail.uid("FETCH", uid, "(INTERNALDATE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            if status != "OK":
                raise RuntimeError("Cannot read Sent metadata")
            for part in parts:
                if not isinstance(part, tuple):
                    continue
                sent = time.mktime(imaplib.Internaldate2tuple(part[0]))
                mid = str(BytesParser(policy=policy.default).parsebytes(part[1]).get("Message-ID", ""))
                with box.transaction() as db:
                    found = db.execute("""SELECT a.id AS attempt,a.accepted,a.refused,a.outcome,m.* FROM attempts a
                                         JOIN messages m ON m.id=a.mail WHERE a.message_id=?""", (mid,)).fetchone()
                    if not found:
                        db.execute("INSERT OR IGNORE INTO external_sent VALUES(?,?)", (validity + "/" + uid.decode(), sent))
                if found and found["outcome"] == "uncertain":
                    box.complete(dict(found), json.loads(found["accepted"]), json.loads(found["refused"]),
                                 "Confirmed in Gmail Sent", retry=True)
        with box.transaction() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, through))


def serve(box, credentials, path):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(10)
            try:
                line = self.rfile.readline(MAX_PACKET + 2)
                if not line.endswith(b"\n") or len(line) > MAX_PACKET + 1:
                    raise ValueError("Invalid mail request size")
                request = json.loads(line)
                result = box.enqueue(**request)
            except Exception as exc:
                result = {"error": "Email enqueue failed: " + type(exc).__name__}
            self.wfile.write(json.dumps(result).encode() + b"\n")

    Path(path).unlink(missing_ok=True)
    with socketserver.UnixStreamServer(path, Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        box.interrupted()
        refresh = 0
        while True:
            try:
                settings = json.loads(credentials.read_text())
                if settings["username"].casefold() != ACCOUNT or credentials.stat().st_mode & 0o077:
                    raise ValueError("Invalid private Gmail settings")
                password = settings["password"]
                if time.monotonic() >= refresh:
                    sync_sent(box, password)
                    refresh = time.monotonic() + 60
                job = box.claim(time.time())
                if job:
                    send_one(box, job, password)
                else:
                    time.sleep(0.5)
            except Exception as exc:
                print("Gmail worker paused:", type(exc).__name__, flush=True)
                box.interrupted()
                time.sleep(10)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DATABASE)
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve")
    server.add_argument("--credentials", type=Path, required=True)
    server.add_argument("--socket", default=SOCKET)
    commands.add_parser("status")
    commands.add_parser("recent")
    detail = commands.add_parser("show")
    detail.add_argument("id")
    args = parser.parse_args()
    box = Outbox(args.db)
    if args.command == "serve":
        import fcntl
        with args.db.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            serve(box, args.credentials, args.socket)
        return
    with box.transaction() as db:
        if args.command == "status":
            print(json.dumps({"rolling_minute": box.usage(db, time.time()-60),
                  "rolling_day": box.usage(db, time.time()-86400),
                  "messages": dict(db.execute("SELECT status,count(*) FROM messages GROUP BY status"))}))
        elif args.command == "recent":
            for row in db.execute("""SELECT id,reason,status,queued,first_wait_seconds,attempt_count,result
                                     FROM mail_history ORDER BY queued DESC LIMIT 50"""):
                print(json.dumps(dict(row)))
        else:
            row = db.execute("SELECT * FROM mail_history WHERE id=?", (args.id,)).fetchone()
            if row is None:
                parser.error("Unknown mail ID")
            print(json.dumps({"message": dict(row), "attempts": [dict(a) for a in db.execute(
                "SELECT * FROM attempts WHERE mail=? ORDER BY id", (args.id,))]}, indent=2))


if __name__ == "__main__":
    main()
