"""Monthly player spending alerts and private per-response usage records."""
from dataclasses import dataclass
from datetime import datetime
import logging
import time
import uuid
from zoneinfo import ZoneInfo

from game_platform.bug_reports import can_review_feedback, feedback_account_details
from game_platform.build_policy import BuildError
from game_platform.config import BugReportConfig
from game_platform.paging import decode_cursor, encode_cursor
from game_platform.query_store import retry_transaction


LOG = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
DOLLAR = 1_000_000_000  # Nanodollars.
ALERT = 100 * DOLLAR
SEARCH_FEE = 10_000_000
MAX_INPUT = 922_000
MONTHS = "agent_usage_months"
CALLS = "agent_usage_calls"
UNAVAILABLE = "The website agent is temporarily unavailable. Please try again later."


def month_at(now):
    return datetime.fromtimestamp(now, ET).strftime("%Y-%m")


def alert_account_text(account):
    def single_line(value):
        return " ".join(str(value).split())

    lines = [f"Display name: {single_line(account['display_name'])}"]
    if account["user_code"]:
        lines.append(f"User code: {single_line(account['user_code'])}")
    if account["email"]:
        lines.append(f"Account email: {single_line(account['email'])}")
    registered = datetime.fromisoformat(account["created_at"]).astimezone(ET)
    lines.append(f"Joined: {registered:%Y-%m-%d %Z}")
    lines.append("Linked sign-in methods:")
    for login in account["logins"]:
        fields = [login[key] for key in ("display_name", "login", "username", "phone") if login.get(key)]
        fields.extend(login.get("emails", ()))
        label = single_line(login["kind"])
        if fields:
            label += " · " + ", ".join(dict.fromkeys(single_line(field) for field in fields))
        lines.append(f"- {label}")
    if not account["logins"]:
        lines.append("- Guest account")
    return "\n".join(lines) + "\n\n"


def rates(inputs):
    # GPT-6.3 Astra, Standard, with long-context rates applied to the full request.
    return (16_000, 800, 60_000) if inputs > 272_000 else (8_000, 400, 40_000)


def response_usage(response):
    usage = response["usage"]
    inputs, output = usage["input_tokens"], usage["output_tokens"]
    details = usage.get("input_tokens_details") or {}
    cached = details.get("cached_tokens") or 0
    writes = details.get("cache_write_tokens") or 0
    long_writes = (details.get("cache_write_tokens_details") or {}).get("ttl_12h_tokens") or 0
    if (any(type(n) is not int or n < 0 for n in (inputs, output, cached, writes, long_writes))
            or cached + writes > inputs or long_writes > writes):
        raise ValueError("Invalid provider usage")
    items = response.get("output") or ()
    searches = sum(item["type"] == "web_search_call" for item in items)
    tools = sorted({item["name"][:100] for item in items
                    if item["type"] in {"function_call", "custom_tool_call"} and isinstance(item.get("name"), str)})
    input_rate, cached_rate, output_rate = rates(inputs)
    cost = ((inputs - cached - writes) * input_rate + cached * cached_rate + output * output_rate
            + (writes - long_writes) * (input_rate * 5 // 4)
            + long_writes * (input_rate * 5 // 2) + searches * SEARCH_FEE)
    return {"input_tokens": inputs, "output_tokens": output, "cached_input_tokens": cached,
            "cache_write_tokens": writes, "long_cache_write_tokens": long_writes,
            "web_search_calls": searches, "tools_used": tools, "cost_nanodollars": cost}


@dataclass(frozen=True)
class UsageContext:
    ledger: "AgentUsage"
    user_id: str
    feature: str
    reference: str
    activity: str
    platform_paid: bool = False


@dataclass(frozen=True)
class UsageCall:
    month_ref: object
    call_ref: object


class AgentUsage:
    def __init__(self, store, feedback_settings=None):
        self.store = store
        self.feedback_settings = feedback_settings if feedback_settings is not None else BugReportConfig()

    def context(self, user_id, feature, reference, activity, *, platform_paid=False):
        return UsageContext(self, user_id, feature, reference, activity, platform_paid)

    def previous_accounts(self, user, month):
        return [self.store.raw_get(self.store.ref(MONTHS, f"{alias}/{month}")) or {}
                for alias in user.replaced_user_ids]

    def resolve_account(self, user_id):
        user = self.store.get_user(user_id)
        while user and user.replaced_by_user_id:
            user = self.store.get_user(user.replaced_by_user_id)
        return user

    def active_account(self, user_id):
        user = self.resolve_account(user_id)
        if not user or user.replaced_by_user_id or user.deletion_started_at:
            raise BuildError("This account can no longer run the website agent.")
        return user

    def account_month(self, user, month):
        month_ref = self.store.ref(MONTHS, f"{user.id}/{month}")
        totals = self.store.raw_get(month_ref)
        if totals:
            return month_ref, totals
        totals = {
            "user_id": user.id, "month": month, "spent_nanodollars": 0,
            "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0,
        }
        self.store.raw_put(month_ref, totals)
        return month_ref, totals

    def start_call(self, context, model):
        # Record in-flight work for auditing. An interrupted request has no
        # known cost, so it never ties up funds or affects later requests.
        call_id = uuid.uuid4().hex
        call_ref = self.store.ref(CALLS, call_id)

        def admit():
            user = self.active_account(context.user_id)
            now = time.time()
            month = month_at(now)
            month_ref, _ = self.account_month(user, month)
            exempt = context.platform_paid or can_review_feedback(user, self.feedback_settings)
            self.store.raw_put(call_ref, {
                "id": call_id, "user_id": user.id, "account_month": month_ref.id,
                "month": month, "started_at": now, "feature": context.feature,
                "activity": context.activity, "reference": context.reference, "model": model,
                "reserved_nanodollars": 0, "state": "started", "budget_exempt": exempt,
                "platform_paid": context.platform_paid,
            })
            return UsageCall(month_ref, call_ref)

        return retry_transaction(self.store, admit)

    def settle(self, entry, *, response=None, rejected=False):
        """Count only reported usage, retaining uncertain calls for review."""
        usage = {}
        if response is not None and response.get("usage"):
            try:
                usage = response_usage(response)
            except (KeyError, ValueError, TypeError):
                LOG.error("Could not read website agent token usage")
        state = "settled" if usage else "rejected" if rejected else "unconfirmed"

        def record():
            call = self.store.raw_get(entry.call_ref)
            totals = self.store.raw_get(entry.month_ref)
            if not call or call.get("state") != "started" or not totals or totals.get("tombstone"):
                return
            self.store.raw_put(entry.call_ref, {
                **call, **usage, "state": state, "finished_at": time.time(),
                "response_id": response.get("id") if response else None,
            })
            if not usage:
                return
            totals = dict(totals)
            platform = call.get("platform_paid", False)
            spent = usage["cost_nanodollars"]
            prefix = "platform_" if platform else ""
            for field, value in (("spent_nanodollars", spent), ("input_tokens", usage["input_tokens"]),
                                 ("output_tokens", usage["output_tokens"])):
                totals[prefix + field] = totals.get(prefix + field, 0) + value
            self.store.raw_put(entry.month_ref, totals)
            if not platform:
                self._queue_alert(call)

        retry_transaction(self.store, record)

    def _queue_alert(self, call):
        # A response can arrive after the original account was merged.
        # Record the original cost, then check the surviving account's
        # combined spending and alert history in the same transaction.
        user = self.resolve_account(call["user_id"])
        if (not user or user.deletion_started_at or call.get("budget_exempt")
                or can_review_feedback(user, self.feedback_settings)):
            return
        month = call["month"]
        ref, totals = self.account_month(user, month)
        months = [totals, *self.previous_accounts(user, month)]
        spent = sum(row.get("spent_nanodollars", 0) for row in months)
        if spent >= ALERT and not any(row.get("alert", {}).get("threshold_nanodollars") == ALERT for row in months):
            self.store.raw_put(ref, {**totals, "alert_pending": True, "alert": {
                "threshold_nanodollars": ALERT,
                "spent_nanodollars": spent, "feature": call["feature"],
                "activity": call["activity"], "reference": call["reference"],
                "account_details": alert_account_text(feedback_account_details(user)),
            }})

    def reclassify_verification(self, user_id, month, report, call_ids):
        """Move audited legacy follow-up calls to the platform, once per call."""
        if not 1 <= len(call_ids) <= 50 or len(set(call_ids)) != len(call_ids):
            raise ValueError("Invalid verification batch")
        month_ref = self.store.ref(MONTHS, f"{user_id}/{month}")

        def apply():
            totals = dict(self.store.raw_get(month_ref) or {})
            if totals.get("user_id") != user_id or totals.get("tombstone"):
                raise ValueError("Unknown account month")
            moved = 0
            for identifier in call_ids:
                ref = self.store.ref(CALLS, identifier)
                call = self.store.raw_get(ref)
                if (not call or call.get("account_month") != month_ref.id or call.get("user_id") != user_id
                        or call.get("reference") != report or call.get("feature") != "feedback"
                        or call.get("activity") != "trusted review" or call.get("state") not in ("settled", "unconfirmed")):
                    raise ValueError("Invalid feedback call")
                if call.get("platform_paid"):
                    continue
                if call["state"] == "unconfirmed":
                    totals["reserved_nanodollars"] -= call["reserved_nanodollars"]
                else:
                    for field in ("spent_nanodollars", "input_tokens", "output_tokens"):
                        amount = call["cost_nanodollars" if field == "spent_nanodollars" else field]
                        totals[field] -= amount
                        totals["platform_" + field] = totals.get("platform_" + field, 0) + amount
                self.store.raw_put(ref, {**call, "platform_paid": True, "budget_exempt": True,
                                         "verification_reclassified_at": time.time()})
                moved += 1
            if min(totals[k] for k in ("reserved_nanodollars", "spent_nanodollars", "input_tokens", "output_tokens")) < 0:
                raise ValueError("Inconsistent account totals")
            if moved:
                self.store.raw_put(month_ref, totals)
            return {"moved": moved}

        return retry_transaction(self.store, apply)

    def inspect(self, user_id, month, limit, cursor):
        month = month or month_at(time.time())
        ref = self.store.ref(MONTHS, f"{user_id}/{month}")
        scope = [self.store.namespace, CALLS, ref.id]
        after = decode_cursor(scope, cursor)
        summary = self.store.raw_get(ref)
        if not summary or summary.get("tombstone"):
            return {"month": month, "summary": None, "items": [], "next_cursor": None}
        rows = self.store._query(CALLS, [("account_month", "==", ref.id)], limit=limit + 1, after=after)
        return {
            "month": month, "summary": summary, "items": [row.to_dict() for row in rows[:limit]],
            "next_cursor": encode_cursor(scope, rows[limit - 1].id) if len(rows) > limit else None,
        }

    def send_alerts(self, sender, recipient):
        for doc in self.store._query(MONTHS, [("alert_pending", "==", True)], limit=50):
            def pending_account():
                row = self.store.raw_get(doc.reference)
                if not row or not row.get("alert_pending"):
                    return None
                user = self.resolve_account(row["user_id"])
                if (row["alert"].get("threshold_nanodollars") != ALERT or not user
                        or user.deletion_started_at or can_review_feedback(user, self.feedback_settings)):
                    self.store.raw_put(doc.reference, {**row, "alert_pending": False})
                    return None
                return row

            row = retry_transaction(self.store, pending_account)
            if row is None:
                continue
            alert = row["alert"]
            user, month = row["user_id"], row["month"]
            subject = f"BuildPlay user reached ${ALERT // DOLLAR} in monthly agent usage"
            summary = (f"Account {user} used ${alert['spent_nanodollars'] / DOLLAR:.2f} in {month} ET.\n"
                       "Estimated API spend at standard rates.\n")
            dedupe = f"agent-usage/{ALERT // DOLLAR}/{doc.id}"
            sender.send_message(
                recipient, subject, f"{summary}\n{alert['account_details']}"
                f"Activity: {alert['feature']} / {alert['activity']}\n"
                f"Reference: {alert['reference']}\n"
                f"Review usage on the admin listener at /admin/agent-usage/{user}?month={month}\n",
                dedupe=dedupe,
            )

            def mark_sent():
                current = self.store.raw_get(doc.reference)
                if current and current.get("alert_pending"):
                    self.store.raw_put(doc.reference, {**current, "alert_pending": False})

            retry_transaction(self.store, mark_sent)

    def run(self, stopped, sender, recipient):
        while not stopped.is_set():
            try:
                self.send_alerts(sender, recipient)
            except Exception as exc:
                LOG.warning("Website agent usage alert failed (%s)", type(exc).__name__)
            stopped.wait(30)
