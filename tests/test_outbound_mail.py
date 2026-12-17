"""Rolling account budgets, durable attempts and confirmation across restarts."""
import json
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

import pytest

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
        box.complete(job, json.loads(job["remaining"]), {}, "Resend accepted")
    assert sent[0] == "Resend capacity warning" and box.claim(clock[0]+59) is None
    clock[0] += 61
    with box.transaction() as db:
        db.executemany("""INSERT INTO attempts(mail,message_id,started,charged,recipients,outcome,provider)
                          VALUES('old',?,?,?,'[]','interrupted','resend')""",
                       [(str(i), clock[0]-600, clock[0]-600) for i in range(439)])
    job = box.claim(clock[0])
    assert job["reason"] == "Resend capacity warning"
    box.complete(job, [mail.OWNER], {}, "Resend accepted")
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
    box.complete(retry, recipients[1:2], {}, "Resend accepted")
    with box.transaction() as db:
        row = db.execute("SELECT * FROM mail_history").fetchone()
        assert row["status"] == "partial" and row["attempt_count"] == 2
        assert json.loads(row["rejected"]) == recipients[2:]


@pytest.mark.parametrize(("body", "code"), [
    ("code is 123456", "123456"),
    ("Enter this code in BuildPlay.\n\n001234\n\nIt expires in 10 minutes.", "001234"),
])
def test_credential_expires_and_audit_body_is_redacted(tmp_path, body, code):
    box = mail.Outbox(tmp_path / "db")
    box.enqueue("Login code", {"to": ["a@example.org"], "subject": "Login", "text": body}, "a", 600)
    assert box.claim(mail.time.time()+601) is None
    with box.transaction() as db:
        row = db.execute("SELECT * FROM mail_history").fetchone()
        assert row["status"] == "expired"
        assert json.loads(row["payload"])["text"] == body.replace(code, "[redacted]")
        assert row["attempt_count"] == 0


def test_retired_report_sender_cannot_enqueue_mail(tmp_path):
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


@pytest.mark.parametrize("provider", ["gmail", "smtp", "resend"])
def test_installed_config_uses_only_resend(provider):
    from game_platform.config import EmailAuthConfig
    from game_platform.senders import QueuedEmailSender, make_email_sender
    config = EmailAuthConfig(provider=provider, smtp_host="old.example.org", smtp_password="ignored")
    assert config.model_dump() == {"provider": "resend"}
    assert isinstance(make_email_sender(config), QueuedEmailSender)


def test_login_and_retry_use_only_authenticated_resend(tmp_path):
    box = mail.Outbox(tmp_path / "db")
    address = "user@privaterelay.appleid.com"
    payload = {"to": [address], "subject": "Login", "text": "code is 123456", "from": "old@example.org"}
    box.enqueue("Login code", payload, "login", 600)
    with patch.object(mail.smtplib, "SMTP") as connect, patch.object(mail.smtplib, "SMTP_SSL") as other:
        smtp = connect.return_value.__enter__.return_value
        smtp.login.side_effect = [mail.smtplib.SMTPAuthenticationError(535, b"failed"), None]
        smtp.mail.return_value = smtp.rcpt.return_value = smtp.data.return_value = (250, b"ok")
        mail.send_one(box, box.claim(mail.time.time()), "test-key")
        smtp.data.assert_not_called()
        mail.send_one(box, box.claim(mail.time.time() + 11), "test-key")
        other.assert_not_called()
        assert [call.args for call in connect.call_args_list] == [("smtp.resend.com", 587)] * 2
        assert [call[0] for call in smtp.method_calls][:4] == ["starttls", "login", "starttls", "login"]
        smtp.login.assert_called_with("resend", "test-key")
        smtp.mail.assert_called_once_with("admin@buildplay.fun")
        smtp.rcpt.assert_called_once_with(address)
        msg = BytesParser(policy=policy.default).parsebytes(smtp.data.call_args.args[0])
        assert str(msg["From"]) == "BuildPlay <admin@buildplay.fun>"
        assert str(msg["Reply-To"]) == "admin@buildplay.fun"
    with box.transaction() as db:
        assert [tuple(r) for r in db.execute("SELECT provider,outcome FROM attempts ORDER BY id")] == [
            ("resend", "SMTP 535"), ("resend", "Resend accepted")]
        assert "123456" not in db.execute("SELECT payload FROM messages").fetchone()[0]


def test_recipient_warning_and_quota_pause(tmp_path):
    box = mail.Outbox(tmp_path / "db")
    payload = {"to": [f"user{n}@example.org" for n in range(90)], "subject": "Notice", "text": "Hi"}
    with pytest.raises(ValueError, match="Only Resend"):
        box.enqueue("Notice", payload, "bad", required_provider="gmail")
    box.enqueue("Notice", payload, "notice")
    job = box.claim(mail.time.time())
    assert job["reason"] == "Resend capacity warning"
    assert json.loads(job["remaining"]) == [mail.OWNER]
    box.complete(job, [], {}, "SMTP 450", quota=True, retry=True)
    assert box.claim(mail.time.time() + 30) is None
    assert box.claim(mail.time.time() + 61)["id"] == job["id"]
