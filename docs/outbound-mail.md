# BuildPlay outbound email

Server sign-in codes, magic links, verification-cap alerts, and reminders for feedback proposals still awaiting approval after three days enqueue through `outbound_mail.OutboundMail`. The private Unix socket acknowledges a request after its database transaction commits. The system worker logs into Gmail using the existing private app password. Player feedback conversations and their notifications stay in the Portal.

The worker budgets 10 attempts per rolling 60 seconds and 450 per rolling 24 hours for the sending account. A message can have up to 450 envelope recipients including copies. Every delivery attempt, retry and capacity warning uses the budget. On startup and every minute the worker checks Gmail Sent for other use of the account. Capacity warnings go to the owner's personal Gmail when observed usage plus ready demand reaches 9 in a minute or 405 in a day. Warnings have priority, are coalesced by limit, and wait for capacity if the budget is already exhausted. A Google quota refusal pauses the account for 24 hours. Google documents the consumer thresholds in [Gmail Help](https://support.google.com/mail/answer/22839?hl=en).

The private SQLite database is `/var/lib/buildplay-mail/outbox.sqlite3`. Inspect it on the VM using the installed module:

```sh
python3 ~/.local/share/buildplay-feedback-runtime/outbound_mail.py status
python3 ~/.local/share/buildplay-feedback-runtime/outbound_mail.py recent
python3 ~/.local/share/buildplay-feedback-runtime/outbound_mail.py show MAIL_UUID
```

The `mail_history` view includes reason, recipient lists, subject, body, enqueue time, time to first attempt, elapsed time, completion status and result. The `attempts` table records each SMTP attempt, its envelope recipients, accepted/refused addresses, response classification, Message-ID and times. Authentication messages expire at their challenge lifetime and the worker redacts the code or token from completed audit bodies. Other message contents and attachments stay private in the ledger.

Known transient failures retry with backoff. A disconnect during SMTP DATA leaves an uncertain result. The worker checks Gmail Sent for that attempt's exact Message-ID before confirming it. The ledger retains unresolved cases for inspection and avoids duplicate sends after an ambiguous acknowledgement. Gmail acceptance is recorded separately from any subsequent recipient-side bounce.

On the production VM install `deploy/buildplay-outbound-mail.service` in `/etc/systemd/system`, reload systemd, and enable and start the unit. The service owns the private socket and database directories. Use `auth.email.provider = "gmail"` for production. Historical SMTP configuration is accepted during upgrades and routes through the queue. `log` remains available for development.
