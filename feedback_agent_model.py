"""Give the trusted feedback worker a metered model connection scoped to one report."""
import asyncio
import hashlib
import hmac
import json
import threading
import time

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from game_platform.agent_usage import BudgetExceeded, UNAVAILABLE
from game_platform.build_policy import BuildError
from game_platform.game_builder_codex import MODEL
from game_platform.game_builder_responses import RESPONSES, request_rejected, reserve_response
from game_platform.report_build import current


TERMINAL = {"response.completed", "response.incomplete", "response.failed"}
TOKEN_LIFETIME = 660  # A feedback unit is bounded to ten minutes.
MAX_BODY = 32 * 1024 * 1024
CLIENT_FIELDS = ("input", "instructions", "tools", "tool_choice", "reasoning", "text", "parallel_tool_calls")
LOCAL_TOOLS = {"function", "custom", "namespace", "apply_patch"}
WEB_TOOLS = {"web_search", "web_search_preview"}


def signature(key, identifier, version, expiry):
    data = json.dumps(["feedback model", identifier, version, expiry]).encode()
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def bearer_matches(request, report, identifier):
    value = request.headers.get("authorization", "")
    if len(value) > 100 or not value.startswith("Bearer "):
        return False
    expiry, _, digest = value[7:].partition(".")
    key = request.app.state.automation_digest
    timestamp = expiry.removeprefix("v")
    return bool(key and timestamp.isascii() and timestamp.isdigit() and int(timestamp) >= time.time()
                and len(digest) == 64 and digest.isascii()
                and hmac.compare_digest(signature(key, identifier, report["updated_at"], expiry), digest))


def model_error(status, message, code):
    return JSONResponse({"error": {"type": "invalid_request_error", "message": message, "code": code}},
                        status_code=status, headers={"Cache-Control": "no-store"})


def payload_for(body):
    if (not isinstance(body, dict) or body.get("model") != MODEL or not isinstance(body.get("input"), list)
            or any(not isinstance(item, dict) or item.get("type") in
                   {"prompt_cache_breakpoint", "configuration_update", "item_reference"} for item in body["input"])):
        raise ValueError("Invalid model request")
    tools = body.get("tools", [])
    if not isinstance(tools, list) or any(not isinstance(tool, dict) or tool.get("type") not in
                                          LOCAL_TOOLS | WEB_TOOLS for tool in tools):
        raise ValueError("Invalid model tools")
    reasoning = body.get("reasoning") or {}
    if not isinstance(reasoning, dict) or reasoning.keys() - {"effort", "summary", "generate_summary"}:
        raise ValueError("Unsupported reasoning options")
    return {**{key: body[key] for key in CLIENT_FIELDS if key in body},
            "tools": tools, "model": MODEL, "stream": True, "store": False,
            "include": ["reasoning.encrypted_content"], "truncation": "disabled",
            "max_output_tokens": 24_000, "service_tier": "default"}


def relay(api_key, payload, context):
    deadline = time.monotonic() + 360
    client = httpx.Client(headers={"Authorization": f"Bearer {api_key}"}, trust_env=False,
                          timeout=httpx.Timeout(120, connect=10))
    reservation = None
    try:
        search_required = payload.get("tool_choice") not in (None, "auto")
        payload, reservation = reserve_response(client, payload, deadline, context, search_required)
        remote = client.send(client.build_request("POST", RESPONSES, json=payload), stream=True)
        remote.raise_for_status()
    except BaseException as exc:
        client.close()
        if reservation is not None:
            rejected = isinstance(exc, httpx.HTTPStatusError) and request_rejected(exc.response.status_code)
            context.ledger.settle(reservation, rejected=rejected)
        if isinstance(exc, BudgetExceeded):
            return model_error(402, str(exc), "buildplay_monthly_budget")
        if isinstance(exc, httpx.HTTPStatusError):
            return model_error(exc.response.status_code, UNAVAILABLE, "buildplay_provider_request")
        if isinstance(exc, httpx.TransportError):
            return model_error(502, UNAVAILABLE, "buildplay_provider_connection")
        raise

    closed = threading.Lock()
    accounted = False

    def close():
        if closed.acquire(blocking=False):
            remote.close()
            client.close()
            # If no terminal event set actual usage, keep the reserved amount.
            if not accounted:
                context.ledger.settle(reservation)

    def read():
        nonlocal accounted
        try:
            for line in remote.iter_lines():
                if time.monotonic() > deadline:
                    break
                if line.startswith("data: ") and line != "data: [DONE]":
                    event = json.loads(line[6:])
                    if event.get("type") in TERMINAL:
                        response = event["response"]
                        context.ledger.settle(reservation, response=response)
                        accounted = True
                yield (line + "\n").encode()
        finally:
            close()

    return StreamingResponse(read(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"}, background=BackgroundTask(close))


def install(app, ledger, api_key, credit_monitor, require_local, require_admin):
    def report_header(identifier):
        return ledger.store._read_doc(ledger.store.ref("bug_reports", identifier))

    @app.post("/admin/bug-reports/{identifier}/agent-model", dependencies=[Depends(require_admin)])
    def issue(identifier: str, version: str, request: Request, verification: bool = False):
        report = report_header(identifier)
        if not current(report, version) or report.get("automatic") or not report.get("reporter_user_id"):
            raise HTTPException(404, "Feedback version is no longer available")
        expiry = str(int(time.time()) + TOKEN_LIFETIME)
        # Only the authenticated dispatcher can choose the payer. Include the
        # purpose in the signed token, never in the model's request body.
        if verification:
            expiry = "v" + expiry
        digest = signature(request.app.state.automation_digest, identifier, version, expiry)
        return JSONResponse({"token": f"{expiry}.{digest}"}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/feedback-agent/{identifier}/v1/responses", dependencies=[Depends(require_local)])
    async def respond(identifier: str, request: Request):
        report = await run_in_threadpool(report_header, identifier)
        if (not report or report.get("tombstone") or report["status"] == "deleted"
                or report.get("automatic") or not report.get("reporter_user_id")
                or not bearer_matches(request, report, identifier)):
            return model_error(401, "Feedback session expired.", "buildplay_feedback_session")
        if not api_key or (credit_monitor is not None and not await run_in_threadpool(credit_monitor.use_api)):
            return model_error(503, UNAVAILABLE, "buildplay_provider_unavailable")
        data = bytearray()
        try:
            async with asyncio.timeout(15):
                async for part in request.stream():
                    if len(data) + len(part) > MAX_BODY:
                        return model_error(413, "Agent context is too large.", "buildplay_context_size")
                    data.extend(part)
            payload = payload_for(json.loads(data))
        except (ValueError, TypeError, RecursionError):
            return model_error(400, "Unsupported feedback model request.", "buildplay_invalid_request")
        except TimeoutError:
            return model_error(408, "Timed out receiving the agent request.", "buildplay_upload_timeout")
        del data
        feature = "game_build" if report.get("build") else "feedback"
        verification = request.headers["authorization"].startswith("Bearer v")
        context = ledger.context(report["reporter_user_id"], feature, identifier,
                                 "website verification" if verification else "trusted review",
                                 platform_paid=verification)
        try:
            return await run_in_threadpool(relay, api_key, payload, context)
        except BuildError as exc:
            return model_error(400, str(exc), "buildplay_agent_request")
