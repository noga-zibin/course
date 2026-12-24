"""Run BuildPlay's host-mediated model turns through the Responses API."""
import json
import logging
import os
import time

import httpx
from jsonschema import ValidationError, validate

from game_platform.agent_usage import BudgetExceeded, MAX_INPUT
from game_platform.build_policy import BuildError, CompactedReview, TransientBuildError
from game_platform.game_builder_codex import (
    CATALOG_SECONDS, CREATION_SECONDS, EDIT_SECONDS, IDLE_SECONDS, MODEL, REVIEW_SECONDS,
    ReviewTurn, ToolImage,
)

LOGGER = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 48
RESPONSES = "https://api.openai.com/v1/responses"


def read_private_file(path):
    with path.open(encoding="utf-8") as stream:
        if os.fstat(stream.fileno()).st_mode & 0o077:
            raise ValueError("OpenAI configuration must be private")
        return stream.read().strip()


def input_image(url):
    if not url.startswith(("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")):
        raise BuildError("The API agent expected an inline image.")
    return {"type": "input_image", "image_url": url, "detail": "auto"}


def user_message(prompt, inputs):
    content = [{"type": "input_text", "text": prompt}]
    for part in inputs:
        if part["type"] == "text":
            content.append({"type": "input_text", "text": part["text"]})
        elif part["type"] == "image":
            content.append(input_image(part["url"]))
        else:
            raise BuildError("The API agent received an unsupported attachment.")
    return {"role": "user", "content": content}


def tool_output(reply):
    if isinstance(reply, ToolImage):
        return [{"type": "input_text", "text": json.dumps(reply.info, ensure_ascii=False)},
                input_image(reply.url)]
    return json.dumps(reply, ensure_ascii=False)


def remaining_time(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TransientBuildError("The API agent timed out.")
    return remaining


def stream_response(client, payload, deadline, renew):
    remaining = remaining_time(deadline)
    timeout = httpx.Timeout(min(IDLE_SECONDS, remaining), connect=min(10, remaining))
    with client.stream("POST", RESPONSES, json={**payload, "stream": True}, timeout=timeout) as response:
        if response.is_error:
            response.read()
            response.raise_for_status()
        for line in response.iter_lines():
            remaining_time(deadline)
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            event = json.loads(line[6:])
            if renew:
                renew()
            if event["type"] in {"response.completed", "response.incomplete", "response.failed"}:
                return event["response"]
            if event["type"] == "error":
                return {"status": "failed", "error": event}
    raise TransientBuildError("The API agent lost its response stream.")


def api_error_code(response):
    try:
        return response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None


def reserve_response(client, payload, deadline, context, web_search_required):
    payload = dict(payload)
    web_types = {"web_search", "web_search_preview"}
    web_search = any(tool["type"] in web_types for tool in payload["tools"])
    if web_search:
        payload["max_tool_calls"] = 1
    else:
        fields = ("model", "instructions", "input", "tools", "tool_choice", "text", "reasoning", "truncation",
                  "parallel_tool_calls")
        count = client.post(f"{RESPONSES}/input_tokens",
                            json={field: payload[field] for field in fields if field in payload},
                            timeout=min(30, remaining_time(deadline)))
        count.raise_for_status()
        inputs = count.json()["input_tokens"]
        if type(inputs) is not int or not 0 <= inputs <= MAX_INPUT:
            raise BuildError("The agent request is too large to process.")
    try:
        reservation = context.ledger.reserve(context, payload["model"], 0 if web_search else inputs,
                                             payload["max_output_tokens"], web_search=web_search)
    except BudgetExceeded:
        if not web_search or web_search_required:
            raise
        # Build's catalog and authoring tools can continue when an optional
        # hosted search no longer fits in the remaining budget.
        payload["tools"] = [tool for tool in payload["tools"] if tool["type"] not in web_types]
        payload.pop("max_tool_calls")
        return reserve_response(client, payload, deadline, context, False)
    payload["max_output_tokens"] = reservation.max_output_tokens
    payload["prompt_cache_options"] = {"ttl": "30m"}
    return payload, reservation


def request_rejected(status):
    return status in {400, 401, 403, 404, 413, 422, 429}


def budgeted_response(client, payload, deadline, renew, context, web_search_required):
    payload, reservation = reserve_response(client, payload, deadline, context, web_search_required)
    result = None
    rejected = False
    try:
        result = stream_response(client, payload, deadline, renew)
        return result
    except httpx.HTTPStatusError as exc:
        rejected = request_rejected(exc.response.status_code)
        raise
    finally:
        context.ledger.settle(reservation, response=result, rejected=rejected)


def run_responses(key, instructions, prompt, *, schema=None, tools=(), call_tool=None, web_search=False,
                  effort="medium", timeout_seconds=None, creation_deadline=None, renew_creation=None,
                  advance=None, inputs=(), security_review=False, initial_effort=None, paired_specialist=False,
                  usage_callback=None, usage_context=None, web_search_required=False):
    allowed = {tool["name"]: tool["inputSchema"] for tool in tools}
    functions = [
        {"type": "function", "name": tool["name"], "description": tool["description"],
         "parameters": tool["inputSchema"], "strict": False}
        for tool in tools
    ]
    if web_search:
        functions.append({"type": "web_search"})
    author = "test_game_draft" in allowed
    seconds = (CREATION_SECONDS if creation_deadline is not None else EDIT_SECONDS) if author else CATALOG_SECONDS
    deadline = time.monotonic() + min(seconds, timeout_seconds if timeout_seconds is not None else seconds)
    if creation_deadline is not None:
        deadline = min(deadline, creation_deadline)
    last_renewal = time.monotonic()

    def renew():
        nonlocal last_renewal
        now = time.monotonic()
        if now - last_renewal >= 120:
            renew_creation()
            last_renewal = now

    items = []
    payload = {
        "model": MODEL, "instructions": instructions, "input": items,
        "tools": functions, "parallel_tool_calls": False, "store": False,
        "truncation": "disabled", "include": ["reasoning.encrypted_content"],
        "max_output_tokens": 24000, "service_tier": "default",
    }
    review_allowance = REVIEW_SECONDS if author and creation_deadline is None else 0
    turn_effort = initial_effort or effort
    try:
        with httpx.Client(headers={"Authorization": f"Bearer {key}"}, trust_env=False) as client:
            while True:
                items.append(user_message(prompt, inputs))
                payload["reasoning"] = {"effort": turn_effort}
                if schema is None:
                    payload.pop("text", None)
                else:
                    payload["text"] = {"format": {"type": "json_schema", "name": "buildplay_agent",
                                                   "schema": schema, "strict": True}}
                text = run_turn(client, payload, allowed, call_tool, schema, deadline,
                                renew if renew_creation else None, security_review, usage_callback,
                                usage_context, web_search_required)
                before_advance = time.monotonic()
                following = advance(text) if advance else None
                if following is None:
                    return text
                if security_review and creation_deadline is not None:
                    deadline = min(creation_deadline, deadline + time.monotonic() - before_advance)
                turn_effort = effort
                if isinstance(following, ReviewTurn):
                    prompt, schema, inputs = following.prompt, following.schema, following.inputs
                    turn_effort = following.effort or effort
                    deadline += review_allowance
                    review_allowance = 0
                else:
                    prompt, schema = following
                    inputs = ()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        code = api_error_code(exc.response)
        LOGGER.warning("BuildPlay Responses API request failed (HTTP %s)", status)
        if code == "context_length_exceeded":
            if security_review:
                raise CompactedReview("The full evidence must fit in a fresh review.") from None
            raise TransientBuildError("The API agent reached its context limit.") from None
        if status >= 500 or code == "rate_limit_exceeded":
            raise TransientBuildError("The API agent is temporarily unavailable.") from None
        if code in {"credit_balance_exhausted", "insufficient_quota"}:
            raise BuildError("BuildPlay's API credit balance or quota was exhausted.") from None
        raise BuildError("The API agent is currently unavailable.") from None
    except httpx.TransportError:
        raise TransientBuildError("The API agent lost its connection.") from None


def run_turn(client, payload, allowed, call_tool, schema, deadline, renew, security_review, usage_callback,
             usage_context, web_search_required):
    items = payload["input"]
    for round_number in range(MAX_TOOL_ROUNDS + 1):
        try:
            request_deadline = min(deadline, time.monotonic() + 360)
            if usage_context is not None:
                result = budgeted_response(client, payload, request_deadline, renew, usage_context, web_search_required)
            else:
                result = stream_response(client, payload, request_deadline, renew)
            if usage_callback:
                usage_callback(result)
            if result["status"] != "completed":
                if result.get("incomplete_details", {}).get("reason") == "max_output_tokens":
                    raise TransientBuildError("The API agent reached its response limit.")
                if (result.get("error") or {}).get("code") == "context_length_exceeded" and security_review:
                    raise CompactedReview("The full evidence must fit in a fresh review.")
                raise BuildError("The API agent did not complete its response.")
            output = result["output"]
            if security_review and any(item["type"] == "compaction" for item in output):
                raise CompactedReview("Review context was compacted. A fresh review is required.")
            calls = [item for item in output if item["type"] == "function_call"]
            items.extend(output)
            if not calls:
                texts = [content["text"] for item in output if item["type"] == "message"
                         for content in item["content"] if content["type"] == "output_text"]
                text = "".join(texts)
                if not text.strip():
                    raise BuildError("The API agent returned no usable response.")
                if schema is not None:
                    validate(json.loads(text), schema)
                return text
        except (ValueError, KeyError, TypeError, ValidationError) as exc:
            LOGGER.warning("BuildPlay Responses API result failed validation (%s)", type(exc).__name__)
            raise TransientBuildError("The API agent did not return a usable response.") from None
        if round_number == MAX_TOOL_ROUNDS:
            break
        for call in calls:
            remaining_time(deadline)
            name = call["name"]
            if call_tool is None or name not in allowed:
                raise BuildError("The API agent requested a tool outside its scope.")
            try:
                arguments = json.loads(call["arguments"])
                validate(arguments, allowed[name])
            except (ValueError, ValidationError):
                reply = {"error": "Arguments do not match the tool schema."}
            else:
                reply = call_tool(name, arguments)
            items.append({"type": "function_call_output", "call_id": call["call_id"], "output": tool_output(reply)})
    raise TransientBuildError("The API agent reached its tool call limit.")
