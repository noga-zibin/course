from decimal import Decimal

import httpx

from game_platform import game_builder_responses, game_builder_team, openai_credit_monitor


def test_only_localization_and_advisory_calls_use_responses():
    calls = []

    def codex(*args, **kwargs):
        calls.append("codex")
        return '{"answer":"ok"}'

    def api(*args, **kwargs):
        calls.append("api")
        return '{"answer":"ok"}'

    team = game_builder_team.BuildTeam(codex, "", [], lambda *args, **kw: None,
                                       lambda: None, respond_via_api=api)
    schema = game_builder_team.ADVICE
    team.specialist("review", "review", {}, schema)
    team.specialist("server", "write server", {}, schema)
    team.consult("server", "Give advice", {})
    team.specialist("localization", "translate", {}, schema)
    assert calls == ["codex", "codex", "api", "api"]


def test_responses_stateless_tool_round_trip(monkeypatch):
    import json

    real_client = httpx.Client
    payloads = []

    def handler(request):
        assert request.url == "https://api.openai.com/v1/responses"
        payload = json.loads(request.content)
        payloads.append(payload)
        assert payload["store"] is False
        if len(payloads) == 1:
            output = [{"type": "function_call", "name": "read_rules", "call_id": "call_1", "arguments": "{}"}]
        else:
            assert payload["input"][-1] == {"type": "function_call_output", "call_id": "call_1",
                                             "output": '{"rule": "one turn"}'}
            output = [{"type": "message", "content": [{"type": "output_text", "text": '{"answer":"ok"}'}]}]
        return httpx.Response(200, json={"status": "completed", "output": output})

    monkeypatch.setattr(game_builder_responses.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    rules_tool = {"name": "read_rules", "description": "Read rules", "inputSchema": {"type": "object"}}
    assert game_builder_responses.run_responses(
        "fake", "instructions", "prompt", schema=game_builder_team.ADVICE, tools=[rules_tool],
        call_tool=lambda name, args: {"rule": "one turn"}, web_search=False,
        effort="medium", timeout_seconds=10,
    ) == '{"answer":"ok"}'
    assert len(payloads) == 2


def test_credit_monitor_applies_prorated_threshold_and_queues_once(tmp_path, monkeypatch):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [
            {"expires_at": "2027-01-10T00:00:00Z", "available_usd": 100},
            {"expires_at": "2027-01-15T00:00:00Z", "available_usd": 150},
        ],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
        "project_id": "proj_test",
    })
    messages = []

    class Sender:
        def send_message(self, recipient, subject, body, *, dedupe):
            messages.append((recipient, subject, body, dedupe))

    spend = Decimal("199.99")
    monkeypatch.setattr(openai_credit_monitor, "read_private_file", lambda path: "fake")
    monkeypatch.setattr(openai_credit_monitor, "costs", lambda *args: (spend, Decimal(25)))
    monitor.check(Sender(), "owner@example.test", monitor.report_at - 1)
    assert not messages
    spend = Decimal(200)
    monitor.check(Sender(), "owner@example.test", monitor.report_at)
    monitor.check(Sender(), "owner@example.test", monitor.report_at + 3600)
    assert len(messages) == 2
    assert "$50.00" in messages[0][2]
    assert "BuildPlay accounted for $25.00" in messages[1][2]
    first_expiry = monitor.grants[0][0]
    assert monitor.credit_estimate(None, first_expiry) == (Decimal(150), Decimal(100), monitor.end)
    assert monitor.cycle_at(monitor.end)[2] == Decimal(500)
