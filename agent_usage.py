"""Monthly player budgets and private per-response usage records."""
from dataclasses import dataclass
from datetime import datetime
import logging
import time
import uuid
from zoneinfo import ZoneInfo

from game_platform.build_policy import BuildError
from game_platform.paging import decode_cursor, encode_cursor
from game_platform.query_store import retry_transaction


LOG = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
DOLLAR = 1_000_000_000  # Nanodollars.
ALERT = 10 * DOLLAR
CAP = 20 * DOLLAR
SEARCH_FEE = 10_000_000
MAX_INPUT = 922_000
MIN_OUTPUT = 16
MONTHS = "agent_usage_months"
CALLS = "agent_usage_calls"
UNAVAILABLE = "The website agent is temporarily unavailable. Please try again later."


def month_at(now):
    return datetime.fromtimestamp(now, ET).strftime("%Y-%m")


def rates(inputs):
    # GPT-6.2 Sol, Standard, with long-context rates applied to the full request.
    return (4000, 200, 15000) if inputs > 272_000 else (2000, 100, 10000)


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


class BudgetExceeded(BuildError):
    def __init__(self, now):
        current = datetime.fromtimestamp(now, ET)
        year, month = divmod(current.year * 12 + current.month, 12)
        reset = current.replace(year=year, month=month + 1, day=1)
        super().__init__(
            f"This request would exceed your $20 monthly agent budget. Your budget resets "
            f"on {reset:%B 1} at midnight ET."
        )


@dataclass(frozen=True)
class UsageContext:
    ledger: "AgentUsage"
    user_id: str
    feature: str
    reference: str
    activity: str


@dataclass(frozen=True)
class Reservation:
    month_ref: object
    call_ref: object
    max_output_tokens: int


class AgentUsage:
    def __init__(self, store):
        self.store = store

    def context(self, user_id, feature, reference, activity):
        return UsageContext(self, user_id, feature, reference, activity)

    def previous_accounts(self, user, month):
        return [self.store.raw_get(self.store.ref(MONTHS, f"{alias}/{month}")) or {}
                for alias in user.replaced_user_ids]

    def active_account(self, user_id):
        user = self.store.get_user(user_id)
        while user and user.replaced_by_user_id:
            user = self.store.get_user(user.replaced_by_user_id)
        if not user or user.replaced_by_user_id or user.deletion_started_at:
            raise BuildError("This account can no longer run the website agent.")
        return user

    def account_budget(self, user, month):
        month_ref = self.store.ref(MONTHS, f"{user.id}/{month}")
        totals = self.store.raw_get(month_ref) or {
            "user_id": user.id, "month": month, "spent_nanodollars": 0,
            "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0,
        }
        months = [totals, *self.previous_accounts(user, month)]
        available = CAP - sum(row.get("spent_nanodollars", 0) + row.get("reserved_nanodollars", 0)
                              for row in months)
        return month_ref, totals, available

    def require_codex_budget(self, user_id):
        def check():
            now = time.time()
            _, _, available = self.account_budget(self.active_account(user_id), month_at(now))
            if available <= 0:
                raise BudgetExceeded(now)

        retry_transaction(self.store, check)

    def reserve(self, context, model, inputs, max_output, *, web_search):
        # A single hosted search can add a second model pass with provider-supplied
        # input. Reserve both full input windows. The request limits hosted tool
        # calls to one and applies a single output cap across reasoning and text.
        billable_inputs = 2 * MAX_INPUT if web_search else inputs
        input_rate, _, output_rate = rates(billable_inputs)
        fixed = billable_inputs * (input_rate * 5 // 4) + (SEARCH_FEE if web_search else 0)
        call_id = uuid.uuid4().hex
        call_ref = self.store.ref(CALLS, call_id)

        def admit():
            user = self.active_account(context.user_id)
            now = time.time()
            month = month_at(now)
            month_ref, totals, available = self.account_budget(user, month)
            max_tokens = min(max_output, (available - fixed) // output_rate)
            if max_tokens < MIN_OUTPUT:
                raise BudgetExceeded(now)
            reserved = fixed + max_tokens * output_rate
            self.store.raw_put(month_ref, {**totals, "reserved_nanodollars":
                                          totals["reserved_nanodollars"] + reserved})
            self.store.raw_put(call_ref, {
                "id": call_id, "user_id": user.id, "account_month": month_ref.id,
                "month": month, "started_at": now, "feature": context.feature,
                "activity": context.activity, "reference": context.reference, "model": model,
                "reserved_nanodollars": reserved, "state": "reserved",
            })
            return Reservation(month_ref, call_ref, max_tokens)

        return retry_transaction(self.store, admit)

    def settle(self, reservation, *, response=None, rejected=False):
        """Retain the reservation if the provider might have billed without reporting usage."""
        usage = {}
        if response is not None and response.get("usage"):
            try:
                usage = response_usage(response)
            except (KeyError, ValueError, TypeError):
                LOG.error("Could not read website agent token usage")
        state = "settled" if usage else "rejected" if rejected else "unconfirmed"

        def record():
            call = self.store.raw_get(reservation.call_ref)
            totals = self.store.raw_get(reservation.month_ref)
            if not call or call.get("state") != "reserved" or not totals or totals.get("tombstone"):
                return
            self.store.raw_put(reservation.call_ref, {
                **call, **usage, "state": state, "finished_at": time.time(),
                "response_id": response.get("id") if response else None,
            })
            if state == "unconfirmed":
                return
            totals = {**totals, "reserved_nanodollars": totals["reserved_nanodollars"] - call["reserved_nanodollars"]}
            if usage:
                spent = usage["cost_nanodollars"]
                if spent > call["reserved_nanodollars"]:
                    LOG.error("Provider usage exceeded a website agent reservation")
                totals["spent_nanodollars"] += spent
                totals["input_tokens"] += usage["input_tokens"]
                totals["output_tokens"] += usage["output_tokens"]
                user = self.store.get_user(call["user_id"])
                previous = self.previous_accounts(user, call["month"]) if user and user.replaced_user_ids else []
                total_spent = totals["spent_nanodollars"] + sum(row.get("spent_nanodollars", 0) for row in previous)
                if total_spent > ALERT and not any("alert" in row for row in [totals, *previous]):
                    totals["alert_pending"] = True
                    totals["alert"] = {
                        "spent_nanodollars": total_spent,
                        "feature": call["feature"], "activity": call["activity"],
                        "reference": call["reference"],
                    }
            self.store.raw_put(reservation.month_ref, totals)

        retry_transaction(self.store, record)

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
            row = doc.to_dict()
            alert = row["alert"]
            user, month = row["user_id"], row["month"]
            sender.send_message(
                recipient, "BuildPlay user passed $10 in monthly agent usage",
                f"Account {user} used ${alert['spent_nanodollars'] / DOLLAR:.2f} in {month} ET.\n"
                f"Activity: {alert['feature']} / {alert['activity']}\n"
                f"Reference: {alert['reference']}\n"
                f"Review usage on the admin listener at /admin/agent-usage/{user}?month={month}\n",
                dedupe=f"agent-usage/{doc.id}",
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
