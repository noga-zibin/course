from dataclasses import replace
from datetime import datetime
import json
import time
from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient
import httpx
import pytest

from game_platform import agent_usage, feedback_agent_model, game_builder_responses, senders
from game_platform.api import create_app
from game_platform.config import BugReportConfig
from game_platform.game_builder_codex import MODEL
from game_platform.models import LinkedAccount
from game_platform.outbound_mail import Outbox, QueueError
from game_platform.query_store import QueryStore
from game_platform.report_build import ReportBuild
from game_platform.scaling_service import ScalablePlatform
from game_platform.tests.fake_firestore import query_store


def account():
    store = query_store("agent-budgets")
    platform = ScalablePlatform(store=store)
    return platform, platform.create_user(display_name="Player").id, agent_usage.AgentUsage(store)


@pytest.mark.parametrize(("inputs", "input_rate", "cache_rate", "output_rate"), [
    (272_000, 8_000, 400, 40_000),
    (272_001, 16_000, 800, 60_000),
])
def test_astra_standard_usage_includes_cache_reads_and_writes(inputs, input_rate, cache_rate, output_rate):
    assert MODEL == "gpt-6.3-astra"
    usage = agent_usage.response_usage({"usage": {
        "input_tokens": inputs, "output_tokens": 3,
        "input_tokens_details": {"cached_tokens": 10, "cache_write_tokens": 6,
                                 "cache_write_tokens_details": {"ttl_12h_tokens": 2}},
    }})
    # Four 30-minute writes and two 12-hour writes each cost five input tokens in total.
    assert usage["cost_nanodollars"] == (inputs - 16 + 5 + 5) * input_rate + 10 * cache_rate + 3 * output_rate


def test_calendar_month_and_shared_reservations(monkeypatch):
    platform, user, ledger = account()
    old = datetime.fromisoformat("2027-03-01T04:59:59+00:00").timestamp()
    monkeypatch.setattr(agent_usage.time, "time", lambda: old)
    store = platform._store
    assert isinstance(store, QueryStore)
    feb = store.ref(agent_usage.MONTHS, f"{user}/2027-02")
    store.raw_put(feb, {
        "user_id": user, "month": "2027-02", "spent_nanodollars": agent_usage.CAP - 100_000_000,
        "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0,
    })
    build = ledger.context(user, "game_build", "report-1", "review")
    personal = ledger.context(user, "personal_agent", "assistant-1", "match assistance")
    feedback = ledger.context(user, "feedback", "report-2", "trusted review")
    first = ledger.reserve(build, MODEL, 1_000, 24_000, web_search=False)
    assert first is not None
    assert first.month_ref.id == feb.id
    assert first.max_output_tokens == 2_250
    with pytest.raises(agent_usage.BudgetExceeded, match="March 1 at midnight ET"):
        ledger.reserve(personal, MODEL, 1, 100, web_search=False)
    ledger.settle(first, response={"id": "one", "usage": {"input_tokens": 1_000, "output_tokens": 2_250}})
    ledger.settle(first, response={"id": "one", "usage": {"input_tokens": 1_000, "output_tokens": 2_250}})
    assert store.raw_get(feb)["spent_nanodollars"] == agent_usage.CAP - 2_000_000
    retained = ledger.reserve(personal, MODEL, 1, 100, web_search=False)
    ledger.settle(retained)  # A lost response might still be billed.
    with pytest.raises(agent_usage.BudgetExceeded):
        ledger.reserve(feedback, MODEL, 1, 100, web_search=False)
    other = platform.create_user(display_name="Other").id
    other_booking = ledger.reserve(ledger.context(other, "feedback", "report-3", "review"), MODEL,
                                   1_000, 24_000, web_search=False)
    assert other_booking is not None and other_booking.max_output_tokens == 24_000

    monkeypatch.setattr(agent_usage.time, "time", lambda: old + 1)
    next_month = ledger.reserve(feedback, MODEL, 1_000, 24_000, web_search=False)
    assert next_month is not None and next_month.max_output_tokens == 24_000
    records = ledger.inspect(user, "2027-02", 2, None)
    assert records["next_cursor"]
    second = ledger.inspect(user, "2027-02", 2, records["next_cursor"])
    assert sorted(r["state"] for r in records["items"] + second["items"]) == [
        "blocked", "blocked", "settled", "unconfirmed"]
    assert not second["next_cursor"]


def test_switched_builder_uses_codex_for_accounts_with_budget(monkeypatch):
    from game_platform import game_builder

    platform, user, ledger = account()
    context = ledger.context(user, "game_build", "report-1", "review")
    monitor = Mock()
    monitor.use_api.return_value = False
    codex = Mock(return_value="answer")
    monkeypatch.setattr(game_builder, "run_codex", codex)
    builder = game_builder.BuildAgent("operator", "http://localhost", api_key="fake", credit_monitor=monitor)
    builder.usage_context = context

    assert builder.respond("instructions", "prompt") == "answer"
    codex.assert_called_once_with("operator", "instructions", "prompt")
    month = agent_usage.month_at(time.time())
    store = platform._store
    assert isinstance(store, QueryStore)
    store.raw_put(store.ref(agent_usage.MONTHS, f"{user}/{month}"), {
        "user_id": user, "month": month, "spent_nanodollars": agent_usage.CAP, "reserved_nanodollars": 0,
    })
    with pytest.raises(agent_usage.BudgetExceeded):
        builder.respond("instructions", "prompt")
    assert codex.call_count == 1


def test_alert_over_threshold_is_retried_and_deduplicated(tmp_path, monkeypatch):
    platform, user, ledger = account()
    month = agent_usage.month_at(time.time())
    store = platform._store
    assert isinstance(store, QueryStore)
    assert isinstance(store, QueryStore)
    owner = store.get_user(user)
    assert owner is not None
    store.put_user(replace(owner, linked_accounts=(
        LinkedAccount(kind="email", identifier="player@example.test", linked_at=owner.created_at),
        LinkedAccount(kind="phone", identifier="+15550100123", linked_at=owner.created_at),
        LinkedAccount(kind="github", identifier="private-subject", linked_at=owner.created_at,
                      provider_profile={"login": "player-github", "token": "private-token"}),
        LinkedAccount(kind="apple", identifier="private-apple", linked_at=owner.created_at),
    )))
    month_ref = store.ref(agent_usage.MONTHS, f"{user}/{month}")
    store.raw_put(month_ref, {"user_id": user, "month": month, "spent_nanodollars": agent_usage.ALERT - 40_000,
                             "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0,
                             "alert": {"spent_nanodollars": 10 * agent_usage.DOLLAR + 1},
                             "alert_pending": False})
    context = ledger.context(user, "feedback", "report-1", "review")
    for expect_alert in (False, True, True):
        booking = ledger.reserve(context, MODEL, 0, 100, web_search=False)
        assert booking is not None
        ledger.settle(booking, response={"id": booking.call_ref.id, "usage": {"input_tokens": 0, "output_tokens": 1}})
        assert bool(store.raw_get(month_ref).get("alert_pending")) is expect_alert
    box = Outbox(tmp_path / "mail.sqlite3")
    enqueue = Mock(side_effect=[QueueError("outbox offline")])
    monkeypatch.setattr(senders, "OutboundMail", lambda: Mock(enqueue=enqueue))
    mail = senders.QueuedEmailSender()
    with pytest.raises(senders.SenderError):
        ledger.send_alerts(mail, "owner@example.test")
    assert store.raw_get(month_ref)["alert_pending"] is True
    renamed = store.get_user(user)
    assert renamed is not None
    store.put_user(replace(renamed, display_name="Renamed after alert"))

    refreshed = ledger.context(user, "personal_agent", "request-2", "chat")
    booking = ledger.reserve(refreshed, MODEL, 0, 100, web_search=False)
    assert booking is not None
    ledger.settle(booking, response={"id": booking.call_ref.id, "usage": {"input_tokens": 0, "output_tokens": 1}})
    enqueue.side_effect = box.enqueue
    ledger.send_alerts(mail, "owner@example.test")
    assert store.raw_get(month_ref)["alert_pending"] is False
    ledger.send_alerts(mail, "owner@example.test")
    first, second = enqueue.call_args_list
    assert first == second
    job = box.claim(time.time())
    assert job is not None
    payload = json.loads(job["payload"])
    assert user in payload["text"] and "report-1" in payload["text"]
    assert "request-2" not in payload["text"]
    for detail in ("Display name: Player", "player@example.test", "+15550100123", "player-github", "- apple"):
        assert detail in payload["text"]
    assert "private-" not in payload["text"] and "Renamed after alert" not in payload["text"]
    assert payload["subject"] == "BuildPlay user passed $20 in monthly agent usage"
    assert job["dedupe"] == f"agent-usage/20/{month_ref.id}"


@pytest.mark.parametrize("owner_pin", [False, True])
def test_trusted_accounts_keep_accounting_without_budget_or_alerts(owner_pin):
    platform, user_id, ledger = account()
    store = platform._store
    assert isinstance(store, QueryStore)
    user = store.get_user(user_id)
    assert user is not None
    if owner_pin:
        google = LinkedAccount(kind="google", identifier="owner-subject", linked_at=user.created_at)
        store.put_user(replace(user, linked_accounts=(google,)))
        ledger = agent_usage.AgentUsage(store, feedback_settings=BugReportConfig(feedback_owner_id=UUID(user_id)))
    else:
        store.put_user(replace(user, trusted_reporter=True))

    month = agent_usage.month_at(time.time())
    month_ref = store.ref(agent_usage.MONTHS, f"{user_id}/{month}")
    store.raw_put(month_ref, {"user_id": user_id, "month": month, "spent_nanodollars": agent_usage.CAP,
                             "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0})
    context = ledger.context(user_id, "feedback", "report-1", "trusted review")
    ledger.require_codex_budget(user_id)
    booking = ledger.reserve(context, MODEL, 1_000, 24_000, web_search=True)
    assert booking is not None
    assert booking.max_output_tokens == 24_000
    ledger.settle(booking, response={"id": "resp", "usage": {"input_tokens": 1_000, "output_tokens": 100}})
    summary = ledger.inspect(user_id, month, 50, None)
    assert summary["summary"]["spent_nanodollars"] == agent_usage.CAP + 12_000_000
    assert "alert" not in summary["summary"] and summary["items"][0]["budget_exempt"] is True


def test_alert_pending_when_account_becomes_trusted_is_suppressed():
    platform, user, ledger = account()
    store = platform._store
    assert isinstance(store, QueryStore)
    month = agent_usage.month_at(time.time())
    month_ref = store.ref(agent_usage.MONTHS, f"{user}/{month}")
    store.raw_put(month_ref, {"user_id": user, "month": month, "alert_pending": True,
                             "alert": {"threshold_nanodollars": agent_usage.ALERT,
                                       "spent_nanodollars": agent_usage.ALERT + 1}})
    account_record = store.get_user(user)
    assert account_record is not None
    store.put_user(replace(account_record, trusted_reporter=True))
    mail = Mock()
    ledger.send_alerts(mail, "owner@example.test")
    mail.send_message.assert_not_called()
    assert store.raw_get(month_ref)["alert_pending"] is False


@pytest.mark.parametrize("already_alerted", [False, True])
def test_alert_counts_a_response_settled_after_account_merge(already_alerted):
    platform, source_id, ledger = account()
    survivor = platform.create_user(display_name="Surviving player")
    store = platform._store
    assert isinstance(store, QueryStore)
    source = store.get_user(source_id)
    assert source is not None
    context = ledger.context(source_id, "feedback", "report-in-flight", "review")
    booking = ledger.reserve(context, MODEL, 0, 100, web_search=False)
    assert booking is not None
    month = store.raw_get(booking.month_ref)["month"]
    survivor_ref = store.ref(agent_usage.MONTHS, f"{survivor.id}/{month}")
    source_spent = agent_usage.ALERT if already_alerted else agent_usage.ALERT // 2
    survivor_spent = agent_usage.ALERT + 10_000 if already_alerted else agent_usage.ALERT // 2
    store.raw_put(booking.month_ref, {**store.raw_get(booking.month_ref), "spent_nanodollars": source_spent})
    original_alert = {"spent_nanodollars": survivor_spent, "reference": "earlier-report",
                      "threshold_nanodollars": agent_usage.ALERT, "feature": "feedback", "activity": "review"}
    store.raw_put(survivor_ref, {
        "user_id": survivor.id, "month": month, "spent_nanodollars": survivor_spent,
        "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0,
        **({"alert": original_alert, "alert_pending": False} if already_alerted else {}),
    })
    with store.atomic():
        store.put_user(replace(source, replaced_by_user_id=survivor.id))
        store.put_user(replace(survivor, replaced_user_ids=(source_id,)))

    ledger.settle(booking, response={"id": booking.call_ref.id, "usage": {"input_tokens": 0, "output_tokens": 1}})

    source_month = store.raw_get(booking.month_ref)
    assert source_month["reserved_nanodollars"] == 0
    assert source_month["spent_nanodollars"] == source_spent + 40_000
    assert "alert" not in source_month
    survivor_month = store.raw_get(survivor_ref)
    assert survivor_month["alert_pending"] is not already_alerted
    alert = survivor_month["alert"]
    if already_alerted:
        assert alert == original_alert
    else:
        assert alert["spent_nanodollars"] == agent_usage.ALERT + 40_000
        assert alert["reference"] == "report-in-flight"
        assert (alert["feature"], alert["activity"]) == ("feedback", "review")
        assert "Display name: Surviving player" in alert["account_details"]


def test_responses_counts_and_settles_each_tool_round(monkeypatch):
    _, user, ledger = account()
    ctx = ledger.context(user, "personal_agent", "request-1", "chat")
    real_client = httpx.Client
    rounds = []

    def handle(request):
        payload = json.loads(request.content)
        if request.url.path.endswith("/input_tokens"):
            assert payload["instructions"] == "instructions"
            return httpx.Response(200, json={"input_tokens": 1_000})
        assert payload["prompt_cache_options"] == {"ttl": "30m"}
        month = agent_usage.month_at(time.time())
        assert ledger.inspect(user, month, 50, None)["summary"]["reserved_nanodollars"] > 0
        rounds.append(payload)
        output = [{"type": "message", "content": [{"type": "output_text", "text": "answer"}]}]
        if len(rounds) == 1:
            output = [{"type": "function_call", "name": "read_board", "arguments": "{}", "call_id": "one"}]
        result = {"id": f"response-{len(rounds)}", "status": "completed",
                  "usage": {"input_tokens": 1_000, "output_tokens": 25}, "output": output}
        return httpx.Response(200, text="data: " + json.dumps({"type": "response.completed", "response": result}) + "\n\n")

    monkeypatch.setattr(game_builder_responses.httpx, "Client",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs))
    tool = {"name": "read_board", "description": "Read board", "inputSchema": {"type": "object"}}
    assert game_builder_responses.run_responses(
        "fake", "instructions", "recommend a move", tools=[tool], call_tool=lambda *args: {}, usage_context=ctx,
    ) == "answer"
    assert rounds[1]["input"][-1]["type"] == "function_call_output"
    audit = ledger.inspect(user, None, 50, None)
    assert audit["summary"]["input_tokens"] == 2_000
    assert audit["summary"]["output_tokens"] == 50
    assert audit["summary"]["reserved_nanodollars"] == 0
    assert sorted(call["response_id"] for call in audit["items"]) == ["response-1", "response-2"]


def test_report_attribution_and_trusted_session_is_bound_to_report_version(monkeypatch):
    platform, user, ledger = account()
    store = platform._store
    assert isinstance(store, QueryStore)
    report = "a" * 32
    header = store.ref("bug_reports", report)
    row = {"id": report, "reporter_user_id": user, "status": "open", "updated_at": "v1", "build": True}
    store.raw_put(header, row)
    context = ReportBuild(store).usage_context({"id": report, "report_version": "v1"}, ledger)
    assert context is not None and context.feature == "game_build"
    app = create_app(platform, master_password="local-test", automation_port=8003,
                     game_builder_api_key="fake", agent_usage=ledger)
    local = TestClient(app, base_url="http://127.0.0.1:8003", client=("127.0.0.1", 12345))
    path = f"/admin/bug-reports/{report}/agent-model?version=v1"
    proxy = f"/internal/feedback-agent/{report}/v1/responses"
    assert local.post(path).status_code == 401
    admin = {"Authorization": "Bearer local-test"}
    response = local.post(path, headers=admin)
    assert response.status_code == 200
    headers = {"Authorization": "Bearer " + response.json()["token"]}
    assert local.get(f"/admin/agent-usage/{user}", headers=headers).status_code == 401
    assert local.get(f"/admin/agent-usage/{user}", headers=admin).status_code == 200

    relay = Mock(return_value=feedback_agent_model.model_error(402, "Budget exceeded", "buildplay_monthly_budget"))
    monkeypatch.setattr(feedback_agent_model, "relay", relay)
    body = {"model": MODEL, "input": [{"role": "user", "content": "feedback"}], "max_output_tokens": 600_000}
    assert local.post(proxy, headers=headers, json=body).status_code == 402
    args = relay.call_args.args
    assert args[1]["max_output_tokens"] == 24_000 and args[1]["store"] is False
    assert args[2].user_id == user and args[2].reference == report

    assert not args[2].platform_paid
    forged = {"Authorization": "Bearer v" + response.json()["token"]}
    assert local.post(proxy, headers=forged, json=body).status_code == 401
    signed = local.post(path + "&verification=true", headers=admin).json()["token"]
    verification = {"Authorization": "Bearer " + signed}
    assert local.post(proxy, headers=verification, json=body).status_code == 402
    assert relay.call_args.args[2].platform_paid

    store.raw_put(header, {**row, "updated_at": "v2"})
    assert local.post(proxy, headers=verification, json=body).status_code == 401
    assert local.post(proxy, headers=headers, json=body).status_code == 401

def test_block_alerts_include_holds_below_spend_threshold_and_skip_optional_search():
    _, user, ledger = account()
    ctx = ledger.context(user, "feedback", "ref", "trusted review")
    ledger.settle(ledger.reserve(ctx, MODEL, 0, 24000, web_search=True))
    mail = Mock()
    client = Mock()
    client.post.return_value.json.return_value = {"input_tokens": 1000}
    payload = {"tools": [{"type": "web_search"}], "model": MODEL, "max_output_tokens": 24000}
    stripped, reservation = game_builder_responses.reserve_response(
        client, payload, time.monotonic() + 30, ctx, False)
    assert stripped["tools"] == []
    ledger.settle(reservation, rejected=True)
    ledger.send_alerts(mail, "owner@example.test")
    mail.send_message.assert_not_called()
    with pytest.raises(agent_usage.BudgetExceeded):
        game_builder_responses.reserve_response(client, payload, time.monotonic() + 30, ctx, True)
    mail.send_message.side_effect = [RuntimeError("outbox offline"), None]
    with pytest.raises(RuntimeError):
        ledger.send_alerts(mail, "owner@example.test")
    ledger.send_alerts(mail, "owner@example.test")
    ledger.send_alerts(mail, "owner@example.test")
    first, retry = mail.send_message.call_args_list
    assert first == retry and first.kwargs["dedupe"].startswith("agent-block/")
    assert "blocked" in first.args[1] and "$40" in first.args[1]
    assert "$38.33" in first.args[2] and "$0.00" in first.args[2] and "ref" in first.args[2]


@pytest.mark.parametrize("retry", [False, True])
def test_first_block_after_merge_is_visible_at_the_alert_link_and_survives_released_holds(retry):
    platform, source, ledger = account()
    store = platform._store
    assert isinstance(store, QueryStore)
    store.raw_put(store.collection("meta").document("account_lookups"), {"ready": True})
    context = ledger.context(source, "feedback", "report", "trusted review")
    hold = ledger.reserve(context, MODEL, 0, 24000, web_search=True)
    survivor = platform.create_user(display_name="Survivor")
    platform.merge_users(caller_id=source, from_user_id=source, into_user_id=survivor.id,
                         into_password=survivor.password)
    merged = ledger.context(survivor.id, "feedback", "new-report", "trusted review")
    with pytest.raises(agent_usage.BudgetExceeded):
        ledger.reserve(merged, MODEL, 0, 24000, web_search=True)
    month = agent_usage.month_at(time.time())
    blocked, = ledger.inspect(survivor.id, month, 50, None)["items"]
    assert blocked["state"] == "blocked" and blocked["alert_pending"]
    mail = Mock()
    if retry:
        mail.send_message.side_effect = [RuntimeError("outbox offline"), None]
        with pytest.raises(RuntimeError):
            ledger.send_alerts(mail, "owner@example.test")
        ledger.settle(hold, rejected=True)
        ledger.settle(ledger.reserve(merged, MODEL, 0, 24000, web_search=True), rejected=True)
    ledger.send_alerts(mail, "owner@example.test")
    ledger.send_alerts(mail, "owner@example.test")
    attempts = mail.send_message.call_args_list
    assert len(attempts) == (2 if retry else 1) and attempts[0] == attempts[-1]
    blocked_ref = store.ref(agent_usage.CALLS, blocked["id"])
    assert attempts[0].kwargs["dedupe"] == f"agent-block/{blocked_ref.id}"
    assert f"/admin/agent-usage/{survivor.id}?month={month}" in attempts[0].args[2]
    assert "$38.33" in attempts[0].args[2] and "new-report" in attempts[0].args[2]
    assert store.raw_get(blocked_ref)["alert_pending"] is False


def test_background_checks_never_consume_reporter_budget_even_when_unconfirmed():
    platform, user, ledger = account()
    store = platform._store
    assert isinstance(store, QueryStore)
    month = agent_usage.month_at(time.time())
    ref = store.ref(agent_usage.MONTHS, f"{user}/{month}")
    store.raw_put(ref, {"user_id": user, "month": month, "reserved_nanodollars": agent_usage.CAP,
                        "spent_nanodollars": 0, "input_tokens": 0, "output_tokens": 0})
    ctx = ledger.context(user, "feedback", "report", "website verification", platform_paid=True)
    ledger.settle(ledger.reserve(ctx, MODEL, 0, 24000, web_search=True))
    ledger.settle(ledger.reserve(ctx, MODEL, 0, 24000, web_search=True),
                  response={"usage": {"input_tokens": 1000, "output_tokens": 100}})
    summary = store.raw_get(ref)
    assert summary["spent_nanodollars"] == 0 and summary["reserved_nanodollars"] == agent_usage.CAP
    assert summary["platform_spent_nanodollars"] == 12_000_000
    mail = Mock()
    ledger.send_alerts(mail, "owner@example.test")
    mail.send_message.assert_not_called()
    with pytest.raises(agent_usage.BudgetExceeded):
        ledger.require_codex_budget(user)
    ledger.send_alerts(mail, "owner@example.test")
    mail.send_message.assert_called_once()


def test_verification_credit_is_atomic_scoped_and_idempotent():
    _, user, ledger = account()
    month = agent_usage.month_at(time.time())
    ctx = ledger.context(user, "feedback", "report", "trusted review")
    ledger.settle(ledger.reserve(ctx, MODEL, 0, 24000, web_search=True))
    ledger.settle(ledger.reserve(ctx, MODEL, 1000, 24000, web_search=False),
                  response={"usage": {"input_tokens": 1000, "output_tokens": 100}})
    before = ledger.inspect(user, month, 50, None)
    ids = [c["id"] for c in before["items"]]
    for report, batch in (("other", ids), ("report", ids + ["missing"])):
        with pytest.raises(ValueError):
            ledger.reclassify_verification(user, month, report, batch)
    assert ledger.inspect(user, month, 50, None) == before
    assert ledger.reclassify_verification(user, month, "report", ids) == {"moved": 2}
    assert ledger.reclassify_verification(user, month, "report", ids) == {"moved": 0}
    after = ledger.inspect(user, month, 50, None)
    assert all(c["platform_paid"] for c in after["items"])
    assert after["summary"]["reserved_nanodollars"] == after["summary"]["spent_nanodollars"] == 0
    assert after["summary"]["platform_spent_nanodollars"] == 12_000_000
