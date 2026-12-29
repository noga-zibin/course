"""Estimate use of the linked organization’s API grant and queue owner emails."""
from calendar import monthrange
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import fcntl
import json
import logging
import os
import tempfile
import time
from zoneinfo import ZoneInfo

import httpx

from game_platform.game_builder_responses import read_private_file
from game_platform.senders import SenderError

LOGGER = logging.getLogger(__name__)
CHECK_SECONDS = 300
THRESHOLD = Decimal("0.8")
ALERT_SUBJECT = "BuildPlay API credits at 80% used"
REPORT_SUBJECT = "BuildPlay two-week API credit report"
ET = ZoneInfo("America/New_York")
BILLING = "https://platform.openai.com/settings/organization/billing/credit-grants"
COSTS = "https://api.openai.com/v1/organization/costs"


def timestamp(value):
    date = datetime.fromisoformat(value)
    if date.utcoffset() is None:
        raise ValueError("OpenAI credit dates need a timezone")
    return int(date.timestamp())


def next_renewal(anchor, month):
    year, month = anchor.year + (anchor.month - 1 + month) // 12, (anchor.month - 1 + month) % 12 + 1
    return int(anchor.replace(year=year, month=month,
                              day=min(anchor.day, monthrange(year, month)[1])).timestamp())


def format_date(unix):
    return datetime.fromtimestamp(unix, ET).strftime("%b %d, %Y %H:%M %Z")


def costs(client, start, end, project_id):
    total = project = Decimal(0)
    params = {"start_time": start, "end_time": end, "limit": 62, "group_by": "project_id"}
    while True:
        response = client.get(COSTS, params=params)
        response.raise_for_status()
        page = response.json()
        for bucket in page["data"]:
            for result in bucket["results"]:
                amount = result["amount"]
                if amount["currency"].lower() != "usd":
                    raise ValueError("Unexpected OpenAI costs currency")
                amount_usd = Decimal(str(amount["value"]))
                total += amount_usd
                if project_id and result["project_id"] == project_id:
                    project += amount_usd
        if not page["has_more"]:
            return total, project
        cursor = page["next_page"]
        if not cursor or cursor == params.get("page"):
            raise ValueError("Invalid OpenAI costs cursor")
        params["page"] = cursor


class CreditMonitor:
    def __init__(self, directory, settings):
        self.directory = directory
        self.mode_file = directory / "openai-website-agent-mode"
        self.stop_file = directory / "openai-credit-codex.stop"
        self.start = timestamp(settings["balance_observed_at"])
        self.grants = sorted((timestamp(grant["expires_at"]), Decimal(str(grant["available_usd"])))
                             for grant in settings["available_grants"])
        self.end = self.grants[-1][0]
        self.renewal_amount = Decimal(str(settings.get("renewal_amount_usd", 500)))
        self.project_id = settings.get("project_id")
        self.report_start = timestamp(settings["report_start"])
        self.report_at = timestamp(settings["report_at"])
        if (self.start >= self.end or self.report_start >= self.report_at
                or any(end <= self.start or not amount.is_finite() or amount <= 0
                       for end, amount in self.grants)
                or not self.renewal_amount.is_finite() or self.renewal_amount <= 0):
            raise ValueError("Invalid OpenAI credit monitoring period or amount")

    def cycle_at(self, now):
        anchor = datetime.fromtimestamp(self.end, timezone.utc)
        current = datetime.fromtimestamp(now, timezone.utc)
        months = (current.year - anchor.year) * 12 + current.month - anchor.month
        if next_renewal(anchor, months) > now:
            months -= 1
        return next_renewal(anchor, months), next_renewal(anchor, months + 1), self.renewal_amount

    def window(self, now):
        if now < self.end:
            return max([self.start, *(end for end, _ in self.grants if end <= now)])
        return self.cycle_at(now)[0]

    def mode(self):
        try:
            selection = self.mode_file.read_text().strip()
        except FileNotFoundError:
            return "auto"
        except OSError:
            return "codex"
        return selection if selection in {"auto", "api", "codex"} else "codex"

    def switch_to_codex(self):
        try:
            fd = os.open(self.stop_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return
        os.close(fd)
        LOGGER.info("BuildPlay reached the API credit threshold for automatic routing")

    def use_api(self):
        mode = self.mode()
        if mode != "auto":
            return mode == "api"
        return not self.stop_file.exists()

    def credit_estimate(self, client, now):
        if now >= self.end:
            start, end, grant = self.cycle_at(now)
            spent = costs(client, start, now, None)[0] if now > start else Decimal(0)
            return grant, min(grant, max(Decimal(0), spent)), end

        # Start from the observed grant balances, and estimate that spend uses
        # the soonest-expiring balance first. Expired balances are left out of
        # the active grant total even if they still had credits at expiry.
        remaining = [amount for _, amount in self.grants]
        boundaries = sorted({self.start, now, *(end for end, _ in self.grants if end < now)})
        for start, end in zip(boundaries, boundaries[1:]):
            spent = max(Decimal(0), costs(client, start, end, None)[0])
            for i, (expires, _) in enumerate(self.grants):
                if expires > start:
                    applied = min(remaining[i], spent)
                    remaining[i] -= applied
                    spent -= applied
        active = [(end, amount, remaining[i]) for i, (end, amount) in enumerate(self.grants) if end > now]
        grant = sum(amount for _, amount, _ in active)
        used = sum(amount - balance for _, amount, balance in active)
        return grant, used, active[0][0]

    def sent(self, key):
        return (self.directory / f"openai-credit-{key}.sent").exists()

    def send_once(self, sender, recipient, key, subject, body):
        # Freeze the exact mail payload before enqueueing so outbox retries use
        # the same dedupe key and content even if costs are revised.
        lock = self.directory / "openai-credit-monitor.lock"
        pending = self.directory / f"openai-credit-{key}.pending"
        sent = self.directory / f"openai-credit-{key}.sent"
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd), tempfile.TemporaryDirectory(dir=self.directory) as temporary:
            fcntl.flock(fd, fcntl.LOCK_EX)
            if sent.exists():
                return
            if not pending.exists():
                if body is None:
                    return
                staged = Path(temporary) / "message"
                staged.write_text(body)
                staged.replace(pending)
            sender.send_message(recipient, subject, pending.read_text(), dedupe=f"openai-credit/{key}")
            pending.replace(sent)

    def check(self, sender, recipient, now):
        # Retry queued mail before fetching costs, and let a failed delivery
        # leave other messages and the routing check eligible to proceed.
        failed = {}
        for kind, subject in (("alert", ALERT_SUBJECT), ("report", REPORT_SUBJECT)):
            for pending in self.directory.glob(f"openai-credit-{kind}-*.pending"):
                pending_key = pending.stem.removeprefix("openai-credit-")
                try:
                    self.send_once(sender, recipient, pending_key, subject, None)
                except (OSError, SenderError) as error:
                    failed[pending_key] = error
        self._check_costs(sender, recipient, now, failed)
        if failed:
            raise next(iter(failed.values()))

    def _check_costs(self, sender, recipient, now, failed):
        window = self.window(now)
        alert_key = f"alert-{window}"
        report_key = f"report-{self.report_at}"
        check_alert = (alert_key not in failed and now > self.start
                       and (not self.stop_file.exists() or not self.sent(alert_key)))
        report_due = report_key not in failed and now >= self.report_at and not self.sent(report_key)
        if not check_alert and not report_due:
            return
        key = read_private_file(self.directory / "openai-credit-admin.key")
        if not key:
            raise ValueError("OpenAI credit monitor key is empty")
        with httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=20, trust_env=False) as client:
            if check_alert:
                grant, used, expires = self.credit_estimate(client, now)
                if used >= grant * THRESHOLD:
                    self.switch_to_codex()
                    body = (f"Estimated API credits used: ${used:,.2f} of ${grant:,.2f}, based on OpenAI’s reported organization costs. "
                            f"Estimated remaining: ${grant - used:,.2f}.\n"
                            f"In auto mode, new website model sessions now use Codex. "
                            f"The next estimated expiration is {format_date(expires)}. "
                            f"Confirm the balance at {BILLING}.")
                    try:
                        self.send_once(sender, recipient, alert_key, ALERT_SUBJECT, body)
                    except (OSError, SenderError) as error:
                        failed[alert_key] = error
            if report_due:
                spent, project = costs(client, self.report_start, self.report_at, self.project_id)
                body = f"The linked organization reported ${spent:,.2f} in API costs."
                if self.project_id:
                    body += f" BuildPlay accounted for ${project:,.2f}."
                body = (f"From {format_date(self.report_start)} to {format_date(self.report_at)}.\n"
                        f"{body}\n\nConfirm available promotional credits at {BILLING}.")
                self.send_once(sender, recipient, report_key, REPORT_SUBJECT, body)

    def run(self, stopped, sender, recipient):
        while not stopped.is_set():
            try:
                self.check(sender, recipient, int(time.time()))
            except (OSError, httpx.HTTPError, ValueError, KeyError, ArithmeticError, SenderError) as exc:
                LOGGER.warning("OpenAI credit monitor check failed (%s)", type(exc).__name__)
            stopped.wait(CHECK_SECONDS)


def load_openai_build_settings(config_path):
    if config_path is None:
        return None, None
    directory = config_path.expanduser().resolve().parent
    try:
        key = read_private_file(directory / "openai-build-project.key") or None
    except FileNotFoundError:
        key = None
    except (OSError, ValueError):
        LOGGER.error("Could not load the private BuildPlay API key")
        key = None
    try:
        settings = json.loads(read_private_file(directory / "openai-credit-monitor.json"))
        monitor = CreditMonitor(directory, settings)
    except FileNotFoundError:
        monitor = None
    except (OSError, ValueError, KeyError, IndexError, ArithmeticError, TypeError):
        LOGGER.error("Could not load the private OpenAI credit monitor settings")
        monitor = None
    return key, monitor
