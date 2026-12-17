# BuildPlay outbound email

Server sign-in codes, magic links, verification-cap alerts and feedback approval reminders use one private queue. Player feedback conversations stay in the Portal. The Unix socket acknowledges a request after the SQLite transaction commits.

The worker sends every message through [Resend SMTP](https://resend.com/docs/send-with-smtp) using verified STARTTLS on port 587. The envelope sender and Reply-To are `admin@buildplay.fun`. The From header is `BuildPlay <admin@buildplay.fun>`. There is no Gmail transport. The client requires Resend so an old Gmail worker rejects a new request before enqueueing it.

## Production setup

Install the worker first. Provision the sending key in the root-only file `/etc/buildplay/resend-key` with mode 0600. The service reads a private copy through systemd. Keep the key out of the app config. Check that no message is in flight before replacing the mail worker.

```sh
sudo install -D -m 0644 outbound_mail.py /usr/local/lib/buildplay/outbound_mail.py
sudo install -m 0644 deploy/buildplay-outbound-mail.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable buildplay-outbound-mail.service
sudo systemctl restart buildplay-outbound-mail.service
sudo systemctl is-active buildplay-outbound-mail.service
```

After deploying the matching server, set `auth.email.provider` to `resend` using the [staged configuration reload](../README.md#production-configuration-changes). Legacy `gmail` and `smtp` values select the Resend queue during upgrades. Development can use `log`.

Verify with a login code requested through `POST /auth/email/start` for a controlled direct mailbox and an active Apple private relay address. Check inbox arrival and the receiving server's Authentication-Results for DKIM and DMARC aligned with `buildplay.fun`. For Apple forwarding inspect the original iCloud checks, since the final mailbox also authenticates the relay.

## Operations

The private ledger is `/var/lib/buildplay-mail/outbox.sqlite3`. Run as the service user.

```sh
python3 /usr/local/lib/buildplay/outbound_mail.py status
python3 /usr/local/lib/buildplay/outbound_mail.py recent
python3 /usr/local/lib/buildplay/outbound_mail.py show MAIL_UUID
```

The `mail_history` view includes queue delay, attempt count and outcome. The `attempts` table records each SMTP attempt, provider, recipients, response classification, Message-ID and times. Authentication messages expire with their challenge. The worker redacts codes and tokens on completion, expiry or uncertain delivery. Treat recipient lists, message bodies and attachments as private.

The worker allows 10 attempts per rolling minute and 450 per rolling day. Warnings to the owner count against those budgets. A separate warning fires when recipients accepted today plus ready recipients reach 90 of the [Resend Free daily allowance](https://resend.com/docs/knowledge-base/account-quotas-and-limits). This estimate resets at midnight UTC and excludes other clients and inbound mail. Check the Resend dashboard for actual plan usage.

Transient failures retry with backoff through Resend only. Quota responses pause sending and appear in the service journal. If SMTP disconnects during DATA, the ledger marks delivery uncertain to avoid duplicate sends. Check Resend before acting on those entries. SMTP acceptance alone cannot confirm inbox delivery.
