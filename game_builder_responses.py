"""Run scoped Build specialists through the OpenAI Responses API."""
import json
import logging
import os
import time

import httpx
from jsonschema import ValidationError, validate

from game_platform.build_policy import BuildError
from game_platform.game_builder_codex import MODEL

LOGGER = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 6


def read_private_file(path):
    with path.open(encoding="utf-8") as stream:
        if os.fstat(stream.fileno()).st_mode & 0o077:
            raise ValueError("OpenAI configuration must be private")
        return stream.read().strip()


def run_responses(key, instructions, prompt, *, schema, tools, call_tool, web_search,
                  effort, timeout_seconds, creation_deadline=None):
    deadline = time.monotonic() + timeout_seconds
    if creation_deadline is not None:
        deadline = min(deadline, creation_deadline)
    allowed = {tool["name"]: tool["inputSchema"] for tool in tools}
    functions = [
        {"type": "function", "name": tool["name"], "description": tool["description"],
         "parameters": tool["inputSchema"], "strict": False}
        for tool in tools
    ]
    if web_search:
        functions.append({"type": "web_search"})
    items = [{"role": "user", "content": prompt}]
    payload = {
        "model": MODEL, "instructions": instructions, "input": items,
        "tools": functions, "parallel_tool_calls": False, "store": False,
        "include": ["reasoning.encrypted_content"],
        "reasoning": {"effort": effort}, "max_output_tokens": 24000,
        "text": {"format": {"type": "json_schema", "name": "build_specialist",
                            "schema": schema, "strict": True}},
    }
    try:
        with httpx.Client(headers={"Authorization": f"Bearer {key}"}, trust_env=False) as client:
            for round_number in range(MAX_TOOL_ROUNDS + 1):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise BuildError("The API specialist timed out.")
                response = client.post("https://api.openai.com/v1/responses", json=payload,
                                       timeout=httpx.Timeout(remaining, connect=min(10, remaining)))
                response.raise_for_status()
                result = response.json()
                if result["status"] != "completed":
                    raise BuildError("The API specialist did not complete its response.")
                output = result["output"]
                calls = [item for item in output if item["type"] == "function_call"]
                if not calls:
                    texts = [content["text"] for item in output if item["type"] == "message"
                             for content in item["content"] if content["type"] == "output_text"]
                    text = "".join(texts)
                    validate(json.loads(text), schema)
                    return text
                if round_number == MAX_TOOL_ROUNDS:
                    break
                items.extend(output)
                for call in calls:
                    name = call["name"]
                    if call_tool is None or name not in allowed:
                        raise BuildError("The API specialist requested a tool outside its scope.")
                    try:
                        arguments = json.loads(call["arguments"])
                        validate(arguments, allowed[name])
                    except (ValueError, ValidationError):
                        reply = {"error": "Arguments do not match the tool schema."}
                    else:
                        reply = call_tool(name, arguments)
                    items.append({"type": "function_call_output", "call_id": call["call_id"],
                                  "output": json.dumps(reply, ensure_ascii=False)})
    except httpx.HTTPStatusError as exc:
        LOGGER.warning("Build specialist API request failed (HTTP %s)", exc.response.status_code)
        raise BuildError("The API specialist is currently unavailable.") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, ValidationError) as exc:
        LOGGER.warning("Build specialist API response failed (%s)", type(exc).__name__)
        raise BuildError("The API specialist did not return a usable response.") from None
    raise BuildError("The API specialist reached its tool call limit.")
