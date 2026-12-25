from datetime import datetime
import json
import time
from unittest.mock import Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from game_platform import agent_usage, feedback_agent_model, game_builder_responses
from game_platform.api import create_app
from game_platform.game_builder_codex import MODEL
from game_platform.query_store import QueryStore
from game_platform.report_build import ReportBuild
from game_platform.scaling_service import ScalablePlatform
from game_platform.tests.fake_firestore import query_store


def account():
    store = query_store("agent-budgets")
    platform = ScalablePlatform(store=store)
    return platform, platform.create_user(display_name="Player").id, agent_usage.AgentUsage(store)


def test_calendar_month_and_shared_reservations(monkeypatch):
    platform, user, ledger = account()
    old = datetime.fromisoformat("2027-03-01T04:59:59+00:00").timestamp()
    monkeypatch.setattr(agent_usage.time, "time", lambda: old)
    store = platform._store
    feb = store.ref(agent_usage.MONTHS, f"{user}/2027-02")
    store.raw_put(feb, {
        "user_id": user, "month": "2027-02", "spent_nanodollars": 19_900_000_000,
        "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0,
    })
    build = ledger.context(user, "game_build", "report-1", "review")
    personal = ledger.context(user, "personal_agent", "assistant-1", "match assistance")
    feedback = ledger.context(user, "feedback", "report-2", "trusted review")
    first = ledger.reserve(build, MODEL, 1_000, 24_000, web_search=False)
    assert first.month_ref.id == feb.id
    assert first.max_output_tokens == 9_750
    with pytest.raises(agent_usage.BudgetExceeded, match="March 1 at midnight ET"):
        ledger.reserve(personal, MODEL, 1, 100, web_search=False)
    ledger.settle(first, response={"id": "one", "usage": {"input_tokens": 1_000, "output_tokens": 9_750}})
    ledger.settle(first, response={"id": "one", "usage": {"input_tokens": 1_000, "output_tokens": 9_750}})
    assert store.raw_get(feb)["spent_nanodollars"] == 19_999_500_000
    retained = ledger.reserve(personal, MODEL, 1, 100, web_search=False)
    ledger.settle(retained)  # A lost response might still be billed.
    with pytest.raises(agent_usage.BudgetExceeded):
        ledger.reserve(feedback, MODEL, 1, 100, web_search=False)
    other = platform.create_user(display_name="Other").id
    assert ledger.reserve(ledger.context(other, "feedback", "report-3", "review"), MODEL,
                          1_000, 24_000, web_search=False).max_output_tokens == 24_000

    monkeypatch.setattr(agent_usage.time, "time", lambda: old + 1)
    assert ledger.reserve(feedback, MODEL, 1_000, 24_000, web_search=False).max_output_tokens == 24_000
    records = ledger.inspect(user, "2027-02", 1, None)
    assert records["next_cursor"]
    second = ledger.inspect(user, "2027-02", 1, records["next_cursor"])
    assert {records["items"][0]["state"], second["items"][0]["state"]} == {"settled", "unconfirmed"}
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


def test_alert_over_threshold_is_retried_and_deduplicated():
    platform, user, ledger = account()
    month = agent_usage.month_at(time.time())
    store = platform._store
    month_ref = store.ref(agent_usage.MONTHS, f"{user}/{month}")
    store.raw_put(month_ref, {"user_id": user, "month": month, "spent_nanodollars": agent_usage.ALERT - 10_000,
                             "reserved_nanodollars": 0, "input_tokens": 0, "output_tokens": 0})
    context = ledger.context(user, "feedback", "report-1", "review")
    mail = Mock()
    for expect_alert in (False, True, True):
        booking = ledger.reserve(context, MODEL, 0, 100, web_search=False)
        ledger.settle(booking, response={"id": booking.call_ref.id, "usage": {"input_tokens": 0, "output_tokens": 1}})
        assert bool(store.raw_get(month_ref).get("alert_pending")) is expect_alert
    mail.send_message.side_effect = [OSError("outbox offline"), None]
    with pytest.raises(OSError):
        ledger.send_alerts(mail, "owner@example.test")
    ledger.send_alerts(mail, "owner@example.test")
    ledger.send_alerts(mail, "owner@example.test")
    first, second = mail.send_message.call_args_list
    assert first == second
    assert user in first.args[2] and "report-1" in first.args[2]
    assert first.kwargs["dedupe"] == f"agent-usage/{month_ref.id}"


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
    report = "a" * 32
    header = platform._store.ref("bug_reports", report)
    row = {"id": report, "reporter_user_id": user, "status": "open", "updated_at": "v1", "build": True}
    platform._store.raw_put(header, row)
    assert ReportBuild(platform._store).usage_context({"id": report, "report_version": "v1"}, ledger).feature == "game_build"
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

    platform._store.raw_put(header, {**row, "updated_at": "v2"})
    assert local.post(proxy, headers=headers, json=body).status_code == 401
