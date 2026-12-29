from decimal import Decimal
from unittest.mock import Mock

import httpx
import pytest

from game_platform import game_builder_responses, game_builder_team, openai_credit_monitor, senders
from game_platform.senders import LogSender, SenderError


def test_configured_build_runner_funds_all_roles_from_api(monkeypatch):
    from game_platform import game_builder

    calls = []
    def api(key, instructions, prompt, **kwargs):
        calls.append((key, kwargs.get("security_review", False)))
        return '{"answer":"ok"}'

    monkeypatch.setattr(game_builder, "run_responses", api)
    builder = game_builder.BuildAgent("operator", "http://localhost", api_key="fake")
    team = game_builder_team.BuildTeam(builder.respond, "", [], lambda *args, **kw: None, lambda: None)
    for role in ("review", "server", "localization"):
        assert team.specialist(role, "instructions", {}, game_builder_team.ADVICE) == {"answer": "ok"}
    assert calls == [("fake", True), ("fake", False), ("fake", False)]


def test_responses_stateless_tools_images_and_follow_up(monkeypatch):
    import json

    from game_platform.game_builder_codex import ReviewTurn, ToolImage

    image = "data:image/png;base64,AAAA"
    real_client = httpx.Client
    payloads = []
    schema = game_builder_team.ADVICE

    def handler(request):
        assert request.url == "https://api.openai.com/v1/responses"
        payload = json.loads(request.content)
        payloads.append(payload)
        assert payload["store"] is False
        assert payload["truncation"] == "disabled"
        if len(payloads) == 1:
            assert payload["input"][0]["content"][1]["image_url"] == image
            output = [{"type": "function_call", "name": "read_rules", "call_id": "call_1", "arguments": "{}"}]
        else:
            if len(payloads) == 2:
                result = payload["input"][-1]
                assert result["type"] == "function_call_output" and result["call_id"] == "call_1"
                assert result["output"][1]["image_url"] == image
            else:
                assert payload["input"][-1]["content"][0]["text"] == "Confirm the rule"
                assert payload["reasoning"]["effort"] == "high"
            output = [{"type": "message", "content": [{"type": "output_text", "text": '{"answer":"ok"}'}]}]
        event = json.dumps({"type": "response.completed", "response": {"status": "completed", "output": output}})
        return httpx.Response(200, text=f"data: {event}\n\n")

    def advance(text):
        assert text == '{"answer":"ok"}'
        return ReviewTurn("Confirm the rule", schema, [], "high") if len(payloads) == 2 else None

    monkeypatch.setattr(game_builder_responses.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    rules_tool = {"name": "read_rules", "description": "Read rules", "inputSchema": {"type": "object"}}
    assert game_builder_responses.run_responses(
        "fake", "instructions", "prompt", schema=schema, tools=[rules_tool],
        call_tool=lambda name, args: ToolImage({"rule": "one turn"}, image), web_search=False,
        effort="medium", timeout_seconds=10, advance=advance, inputs=[{"type": "image", "url": image}],
    ) == '{"answer":"ok"}'
    assert len(payloads) == 3


def test_responses_creation_reuses_absolute_deadline_after_an_hour(monkeypatch):
    from types import SimpleNamespace

    now = [100]
    deadlines = []
    monkeypatch.setattr(game_builder_responses, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def turn(client, payload, allowed, call_tool, schema, deadline, renew, security_review,
             usage_context, web_search_required):
        deadlines.append(deadline)
        return "continue"

    def advance(_):
        if len(deadlines) == 1:
            now[0] += 3700
            return "Continue the same build", None
        return None

    tool = {"name": "test_game_draft", "description": "Test draft", "inputSchema": {"type": "object"}}
    monkeypatch.setattr(game_builder_responses, "run_turn", turn)
    assert game_builder_responses.run_responses(
        "fake", "instructions", "build", tools=[tool], creation_deadline=7300, advance=advance,
    ) == "continue"
    assert deadlines == [7300, 7300]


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
    assert monitor.use_api()
    spend = Decimal(200)
    monitor.check(Sender(), "owner@example.test", monitor.report_at)
    monitor.check(Sender(), "owner@example.test", monitor.report_at + 3600)
    assert len(messages) == 2
    assert "$50.00" in messages[0][2]
    assert "BuildPlay accounted for $25.00" in messages[1][2]
    first_expiry = monitor.grants[0][0]
    assert monitor.credit_estimate(None, first_expiry) == (Decimal(150), Decimal(100), monitor.end)
    assert monitor.cycle_at(monitor.end)[2] == Decimal(500)
    assert monitor.stop_file.exists()
    assert not monitor.use_api()
    monitor.mode_file.write_text("api\n")
    assert monitor.use_api()
    monitor.mode_file.write_text("codex\n")
    assert not monitor.use_api()
    monitor.mode_file.write_text("auto\n")
    assert not monitor.use_api()


def test_credit_alert_retries_frozen_message_after_cost_revision(tmp_path, monkeypatch):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [{"expires_at": "2027-01-10T00:00:00Z", "available_usd": 500}],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
    })
    sender = Mock()
    sender.send_message.side_effect = SenderError("Temporary delivery failure")
    costs = Mock(return_value=(Decimal(400), Decimal(0)))
    monkeypatch.setattr(openai_credit_monitor, "costs", costs)
    monkeypatch.setattr(openai_credit_monitor, "read_private_file", lambda path: "fake")
    now = monitor.start + 60
    with pytest.raises(SenderError):
        monitor.check(sender, "owner@example.test", now)
    original = sender.send_message.call_args
    assert not monitor.sent(f"alert-{monitor.start}")

    costs.return_value = (Decimal(399), Decimal(0))
    sender.send_message.side_effect = None
    monitor.check(sender, "owner@example.test", now + 300)
    monitor.check(sender, "owner@example.test", now + 600)

    assert sender.send_message.call_args_list == [original, original]
    assert monitor.sent(f"alert-{monitor.start}")


def test_first_credit_alert_send_failure_does_not_delay_due_report(tmp_path, monkeypatch):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [{"expires_at": "2027-01-10T00:00:00Z", "available_usd": 500}],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
    })
    sender = Mock()
    sender.send_message.side_effect = [SenderError("Alert delivery failed"), None, None]
    costs = Mock(return_value=(Decimal(400), Decimal(0)))
    monkeypatch.setattr(openai_credit_monitor, "costs", costs)
    monkeypatch.setattr(openai_credit_monitor, "read_private_file", lambda path: "fake")
    recipient = "owner@example.test"
    alert_key = f"alert-{monitor.window(monitor.report_at)}"
    report_key = f"report-{monitor.report_at}"

    with pytest.raises(SenderError, match="Alert delivery failed"):
        monitor.check(sender, recipient, monitor.report_at)
    alert, report = sender.send_message.call_args_list
    assert alert.args[1] == openai_credit_monitor.ALERT_SUBJECT
    assert "$400.00" in alert.args[2]
    assert alert.kwargs["dedupe"] == f"openai-credit/{alert_key}"
    assert report.args[1] == openai_credit_monitor.REPORT_SUBJECT
    assert monitor.sent(report_key) and not monitor.sent(alert_key)

    costs.return_value = (Decimal(25), Decimal(0))
    monitor.check(sender, recipient, monitor.report_at + 300)
    assert sender.send_message.call_args_list == [alert, report, alert]
    assert monitor.sent(alert_key)


def test_missing_costs_key_preserves_the_last_routing_decision(tmp_path):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [{"expires_at": "2027-01-10T00:00:00Z", "available_usd": 500}],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
    })
    assert monitor.use_api()
    with pytest.raises(FileNotFoundError):
        monitor.check(None, "", monitor.start + 60)
    assert monitor.use_api()
    monitor.switch_to_codex()
    assert not monitor.use_api()


def test_credit_report_retries_frozen_mail_when_costs_are_unavailable(tmp_path, monkeypatch):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [{"expires_at": "2027-01-10T00:00:00Z", "available_usd": 500}],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
    })
    outbox = Mock()
    outbox.enqueue.return_value = {"status": "failed"}
    monkeypatch.setattr(senders, "OutboundMail", lambda: outbox)
    sender = senders.QueuedEmailSender()
    costs = Mock(return_value=(Decimal(25), Decimal(0)))
    monkeypatch.setattr(openai_credit_monitor, "costs", costs)
    read_key = Mock(return_value="fake")
    monkeypatch.setattr(openai_credit_monitor, "read_private_file", read_key)
    recipient = "owner@example.test"
    key = f"report-{monitor.report_at}"

    with pytest.raises(SenderError):
        monitor.check(sender, recipient, monitor.report_at)
    original = outbox.enqueue.call_args
    assert original.kwargs["key"] == f"openai-credit/{key}"
    assert "$25.00" in original.args[1]["text"]
    assert not monitor.sent(key)

    read_key.side_effect = FileNotFoundError
    outbox.enqueue.return_value = {"status": "queued"}
    with pytest.raises(FileNotFoundError):
        monitor.check(sender, recipient, monitor.report_at + 300)
    with pytest.raises(FileNotFoundError):
        monitor.check(sender, recipient, monitor.report_at + 600)

    assert outbox.enqueue.call_args_list == [original, original]
    assert monitor.sent(key)


def test_failed_credit_report_retry_does_not_block_threshold_alert(tmp_path, monkeypatch):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [{"expires_at": "2027-01-10T00:00:00Z", "available_usd": 500}],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
    })
    sender = Mock()
    report_failed = True

    def send(recipient, subject, body, *, dedupe):
        if report_failed and subject == openai_credit_monitor.REPORT_SUBJECT:
            raise SenderError("Report delivery failed")

    sender.send_message.side_effect = send
    costs = Mock(return_value=(Decimal(25), Decimal(0)))
    monkeypatch.setattr(openai_credit_monitor, "costs", costs)
    monkeypatch.setattr(openai_credit_monitor, "read_private_file", lambda path: "fake")
    recipient = "owner@example.test"
    report_key = f"report-{monitor.report_at}"
    alert_key = f"alert-{monitor.window(monitor.report_at)}"

    with pytest.raises(SenderError, match="Report delivery failed"):
        monitor.check(sender, recipient, monitor.report_at)
    original = sender.send_message.call_args
    assert original.kwargs["dedupe"] == f"openai-credit/{report_key}"
    assert "$25.00" in original.args[2]

    costs.return_value = (Decimal(400), Decimal(0))
    with pytest.raises(SenderError, match="Report delivery failed"):
        monitor.check(sender, recipient, monitor.report_at + 300)
    first_report, retry_report, alert = sender.send_message.call_args_list
    assert first_report == retry_report == original
    assert alert.args[1] == openai_credit_monitor.ALERT_SUBJECT
    assert alert.kwargs["dedupe"] == f"openai-credit/{alert_key}"
    assert monitor.sent(alert_key)
    assert not monitor.use_api()
    assert not monitor.sent(report_key)

    report_failed = False
    costs.return_value = (Decimal(20), Decimal(0))
    monitor.check(sender, recipient, monitor.report_at + 600)
    assert sender.send_message.call_count == 4
    assert sender.send_message.call_args == original
    assert monitor.sent(report_key)


def test_credit_monitor_accepts_the_default_email_sender(tmp_path):
    monitor = openai_credit_monitor.CreditMonitor(tmp_path, {
        "balance_observed_at": "2026-12-20T00:00:00Z",
        "available_grants": [{"expires_at": "2027-01-10T00:00:00Z", "available_usd": 500}],
        "report_start": "2026-12-24T00:00:00Z",
        "report_at": "2027-01-07T00:00:00Z",
    })

    monitor.send_once(LogSender(), "owner@example.test", "synthetic", "Credit alert", "Test body")

    assert monitor.sent("synthetic")
