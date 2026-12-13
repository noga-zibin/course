"""Rolling account budgets, durable attempts and confirmation across restarts."""
import json
from concurrent.futures import ThreadPoolExecutor

from game_platform import outbound_mail as mail


def test_duplicate_requests_and_alerts_obey_both_rolling_limits(tmp_path, monkeypatch):
    clock = [200000.0]
    monkeypatch.setattr(mail.time, "time", lambda: clock[0])
    box = mail.Outbox(tmp_path / "db")
    payload = {"to": ["player@example.org"], "subject": "Feedback", "text": "Fixed"}
    with ThreadPoolExecutor(4) as pool:
        ids = list(pool.map(lambda _: box.enqueue("test", payload, "same")["id"], range(8)))
    assert len(set(ids)) == 1
    for n in range(14):
        box.enqueue("feedback", payload, str(n))
    sent = []
    for _ in range(10):
        job = box.claim(clock[0])
        sent.append(job["reason"])
        box.complete(job, json.loads(job["remaining"]), {}, "Gmail accepted")
    assert sent[0] == "Gmail capacity warning" and box.claim(clock[0]+59) is None
    clock[0] += 61
    with box.transaction() as db:
        db.executemany("INSERT INTO external_sent VALUES(?,?)", [(str(i), clock[0]-600) for i in range(439)])
    job = box.claim(clock[0])
    assert job["reason"] == "Gmail capacity warning"
    box.complete(job, [mail.OWNER], {}, "Gmail accepted")
    assert box.claim(clock[0]) is None
    assert box.claim(clock[0]+86401)


def test_restart_preserves_ambiguous_send_and_retries_pre_data_failure(tmp_path):
    box = mail.Outbox(tmp_path / "db")
    payload = {"to": ["a@example.org"], "subject": "Report", "text": "Details"}
    for key in ("a", "b"):
        box.enqueue("report", payload, key)
    a = box.claim(mail.time.time())
    b = box.claim(mail.time.time())
    box.before_data(b, ["a@example.org"], {})
    box.interrupted()
    with box.transaction() as db:
        assert db.execute("SELECT status FROM messages WHERE id=?", (a["id"],)).fetchone()[0] == "queued"
        assert db.execute("SELECT status FROM messages WHERE id=?", (b["id"],)).fetchone()[0] == "uncertain"


def test_partial_delivery_retries_only_transient_recipients(tmp_path):
    box = mail.Outbox(tmp_path / "db")
    recipients = ["a@example.org", "b@example.org", "c@example.org"]
    box.enqueue("report", {"to": recipients, "subject": "Reply", "text": "Fixed"}, "key")
    job = box.claim(mail.time.time())
    box.complete(job, recipients[:1], {recipients[1]: 450, recipients[2]: 550}, "SMTP results", retry=True)
    retry = box.claim(mail.time.time()+11)
    assert json.loads(retry["remaining"]) == recipients[1:2]
    box.complete(retry, recipients[1:2], {}, "Gmail accepted")
    with box.transaction() as db:
        row = db.execute("SELECT * FROM mail_history").fetchone()
        assert row["status"] == "partial" and row["attempt_count"] == 2
        assert json.loads(row["rejected"]) == recipients[2:]


def test_credential_expires_and_audit_body_is_redacted(tmp_path):
    box = mail.Outbox(tmp_path / "db")
    box.enqueue("Login code", {"to": ["a@example.org"], "subject": "Login", "text": "code is 123456"}, "a", 600)
    assert box.claim(mail.time.time()+601) is None
    with box.transaction() as db:
        row = db.execute("SELECT * FROM mail_history").fetchone()
        assert row["status"] == "expired" and "123456" not in row["payload"]
        assert row["attempt_count"] == 0


def test_retired_report_sender_cannot_enqueue_mail(tmp_path):
    import pytest
    box = mail.Outbox(tmp_path / "db")
    with pytest.raises(ValueError, match="Portal"):
        box.enqueue("Feedback", {"to": ["player@example.org"], "subject": "Report", "text": "Update"},
                    "feedback/report/old")


def test_owner_digest_has_one_recipient_and_uses_the_buildplay_address(tmp_path):
    box = mail.Outbox(tmp_path / "db")
    box.enqueue("Daily feedback approvals", {"to": [mail.OWNER], "bcc": ["admin@example.org"],
                "subject": "Approvals", "text": "Review the proposal."}, "daily-feedback-approvals/2026-12-13")
    job = box.claim(mail.time.time())
    message = mail.mime(json.loads(job["payload"]), job["message_id"])
    assert json.loads(job["remaining"]) == [mail.OWNER]
    assert message["From"].addresses[0].addr_spec == "admin@buildplay.fun"
    assert message["Bcc"] is None
