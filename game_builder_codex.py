"""Run BuildPlay's game agent through the VM's authenticated Codex CLI."""
from __future__ import annotations

import base64
import contextlib
from dataclasses import dataclass
import json
import os
from pathlib import Path
import selectors
import subprocess
import time
import uuid

if __package__:
    from .build_policy import COMPACT_AT, check_context
else:  # Standalone feedback service, outside the web package.
    from build_policy import COMPACT_AT, check_context

MODEL = "gpt-6-luna"
IDLE_SECONDS = 240
TURN_SECONDS = 900
REVIEW_SECONDS = 180


@dataclass(frozen=True)
class ReviewTurn:
    prompt: str
    schema: dict
    inputs: list


class CodexError(Exception):
    pass


class CodexInterrupted(CodexError):
    """The runner can start a fresh session for the same request."""


def command(unit, *, web_search=False):
    # No shared home, user identity, VM configuration or automation credentials.
    # The host mediates local API calls. The CLI needs DNS and the model provider.
    properties = [
        "CPUQuota=50%", "MemoryMax=800M", "MemorySwapMax=0", "TasksMax=64",
        "Nice=10", "UMask=0077", "RuntimeMaxSec=2700", "TimeoutStopSec=3",
        "KillMode=control-group", "NoNewPrivileges=yes", "ProtectSystem=strict",
        "DynamicUser=yes", "ProtectHome=yes", "PrivateTmp=yes", "PrivateDevices=yes",
        "ProtectProc=invisible", "ProtectKernelTunables=yes", "CapabilityBoundingSet=",
        "IPAddressDeny=127.0.0.1/32 ::1/128 169.254.0.0/16 fe80::/10",
        "InaccessiblePaths=-/opt/game-platform -/etc/game-platform -/run/user -/run/buildplay-review "
        "-/var/lib/buildplay-chat-media -/run/credentials",
    ]
    arguments = [
        "/usr/bin/systemd-run", "--quiet", "--pipe", "--wait", "--collect",
        "--unit=" + unit, "--working-directory=/tmp",
        "--setenv=HOME=/tmp", "--setenv=NODE_OPTIONS=",
    ]
    for item in properties:
        arguments.extend(["--property", item])
    arguments.extend(["/usr/bin/codex", "app-server", "--listen", "stdio://"])
    for feature in ("shell_tool", "shell_snapshot", "view_image", "plugins", "apps",
                    "multi_agent", "multi_agent_v2", "skill_search", "hooks", "code_mode"):
        arguments.extend(["--disable", feature])
    search_mode = "live" if web_search else "disabled"
    arguments.extend([
        "-c", f"model_auto_compact_token_limit={COMPACT_AT}",
        "-c", 'approval_policy="never"', "-c", 'sandbox_mode="read-only"',
        "-c", f'web_search="{search_mode}"', "-c", "mcp_servers={}", "-c", "memory.enabled=false",
        "--enable", "skip_host_skill_discovery",
    ])
    return arguments


class Session:
    """Read only the JSON-RPC events needed for an ephemeral authoring thread."""

    def __init__(self, process):
        self.process = process
        self.buffer = bytearray()
        self.selector = selectors.DefaultSelector()
        self.selector.register(process.stdout, selectors.EVENT_READ)

    def send(self, event):
        try:
            self.process.stdin.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
            self.process.stdin.flush()
        except BrokenPipeError as exc:
            raise CodexInterrupted("The game builder lost its Codex session.") from exc

    def read(self, deadline):
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CodexInterrupted("The game builder timed out.")
            end = self.buffer.find(b"\n")
            if end != -1:
                line = self.buffer[:end]
                del self.buffer[:end + 1]
                return json.loads(line)
            if len(self.buffer) > 4_000_000:
                raise CodexError("The game builder received an oversized response.")
            if not self.selector.select(remaining):
                raise CodexInterrupted("The game builder timed out.")
            chunk = os.read(self.process.stdout.fileno(), 65536)
            if not chunk:
                raise CodexInterrupted("The game builder lost its Codex session.")
            self.buffer.extend(chunk)

    def request(self, id, method, params):
        self.send({"id": id, "method": method, "params": params})
        deadline = time.monotonic() + 45
        while True:
            event = self.read(deadline)
            if event.get("id") == id and "method" not in event:
                if "error" in event:
                    raise CodexError("The game builder could not start its Codex session.")
                return event["result"]
            if "id" in event and "method" in event:
                self.deny(event)

    def deny(self, event):
        self.send({"id": event["id"], "error": {"code": -32601, "message": "Unavailable in the game builder."}})

    def initialize(self):
        self.request(1, "initialize", {
            "clientInfo": {"name": "buildplay-builder", "version": "1.0"},
            "capabilities": {"experimentalApi": True},
        })
        self.send({"method": "initialized"})

    def run(self, instructions, prompt, *, tools=(), call_tool=None, schema=None,
            web_search=False, effort="medium", advance=None, inputs=(), login=None):
        self.initialize()
        if login:
            self.request(0, "account/login/start", {"type": "chatgptAuthTokens", **login})
        thread = self.request(2, "thread/start", {
            "model": MODEL, "allowProviderModelFallback": False,
            "approvalPolicy": "never", "sandbox": "read-only",
            "cwd": "/tmp", "environments": [], "runtimeWorkspaceRoots": [],
            "selectedCapabilityRoots": [], "ephemeral": True,
            "baseInstructions": instructions, "dynamicTools": list(tools),
        })
        if (thread["model"] != MODEL or thread["approvalPolicy"] != "never"
                or thread["sandbox"]["type"] != "readOnly" or thread["runtimeWorkspaceRoots"]):
            raise CodexError("Codex returned an unexpected permission or model configuration.")
        thread_id = thread["thread"]["id"]
        deadline = time.monotonic() + TURN_SECONDS
        review_allowance = REVIEW_SECONDS
        request_id = 3
        while True:
            text = self.run_turn(thread_id, request_id, prompt, schema, effort, call_tool, web_search, deadline, inputs)
            following = advance(text) if advance else None
            if following is None:
                return text
            if isinstance(following, ReviewTurn):
                # One allowance per session, even when the review asks for several revisions.
                deadline += review_allowance
                review_allowance = 0
                prompt, schema, inputs = following.prompt, following.schema, following.inputs
            else:
                inputs = ()
                prompt, schema = following
            request_id += 1

    def run_turn(self, thread_id, request_id, prompt, schema, effort, call_tool, web_search, turn_deadline, inputs=()):
        turn = {"threadId": thread_id, "effort": effort, "environments": [],
                "input": [{"type": "text", "text": prompt}, *inputs]}
        if schema:
            turn["outputSchema"] = schema
        # A turn can begin emitting events as soon as it starts. Handle both
        # its RPC response and its notifications in the same loop.
        self.send({"id": request_id, "method": "turn/start", "params": turn})
        # Cap uninterrupted generation below the build lease. Each actual tool
        # call renews that lease. Streaming a long reducer is useful activity.
        generation_deadline = min(turn_deadline, time.monotonic() + 360)
        deadline = min(generation_deadline, time.monotonic() + IDLE_SECONDS)
        text = ""
        while True:
            event = self.read(deadline)
            method, params = event.get("method"), event.get("params", {})
            check_context(method, params)
            if method is None and event.get("id") == request_id and "error" in event:
                raise CodexError("Codex could not start the build turn. Try again in this chat.")
            if method == "item/tool/call" and call_tool and params.get("threadId") == thread_id:
                content = call_tool(params["tool"], params["arguments"])
                success = not isinstance(content, dict) or "error" not in content
                self.send({"id": event["id"], "result": {"success": success,
                           "contentItems": [{"type": "inputText", "text": json.dumps(content, ensure_ascii=False)}]}})
                generation_deadline = min(turn_deadline, time.monotonic() + 360)
                deadline = min(generation_deadline, time.monotonic() + IDLE_SECONDS)
            elif method and "id" in event:
                self.deny(event)
            elif method == "item/agentMessage/delta" and params.get("threadId") == thread_id and params.get("delta"):
                deadline = min(generation_deadline, time.monotonic() + IDLE_SECONDS)
            elif method == "item/started":
                item_type = params["item"]["type"]
                if item_type in {"commandExecution", "fileChange", "mcpToolCall", "collabAgentToolCall"} or (
                    item_type == "webSearch" and not web_search
                ):
                    raise CodexError("Codex tried to use a tool outside the BuildPlay authoring scope.")
            elif method == "item/completed":
                item = params["item"]
                if item["type"] == "agentMessage" and item.get("phase") != "commentary":
                    text = item["text"]
            elif method == "turn/completed":
                if params["turn"]["status"] != "completed" or not text.strip():
                    raise CodexInterrupted("Codex did not finish the build turn.")
                return text


def builder_login(account):
    # Only the trusted host manages refresh tokens. Never mount ~/.codex in a
    # build, even read-only: it contains other sessions and operator settings.
    home = Path(account.pw_dir)
    path = home / ".codex" / "auth.json"
    tokens = json.loads(path.read_bytes())["tokens"]
    payload = tokens["access_token"].split(".")[1]
    expires = json.loads(base64.urlsafe_b64decode(payload + "==="))["exp"]
    if expires < time.time() + 3600:
        # Use the CLI's normal refresh/locking under the login owner, with
        # fixed RPCs only. This process never receives any player input.
        with subprocess.Popen(
            ["/usr/bin/codex", "app-server", "--listen", "stdio://"],
            user=account.pw_uid, group=account.pw_gid, extra_groups=[], cwd="/",
            env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as process:
            session = Session(process)
            try:
                session.initialize()
                session.request(2, "account/read", {"refreshToken": True})
            finally:
                session.selector.close()
                process.kill()
        tokens = json.loads(path.read_bytes())["tokens"]
    return {"accessToken": tokens["access_token"], "chatgptAccountId": tokens["account_id"]}


def run_codex(user, instructions, prompt, *, web_search=False, **options):
    import pwd
    account = pwd.getpwnam(user)
    if not account.pw_uid:
        raise CodexError("The game builder must use an unprivileged Codex account.")
    unit = "buildplay-builder-" + uuid.uuid4().hex + ".service"
    try:
        login = builder_login(account)
        with subprocess.Popen(command(unit, web_search=web_search), stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            session = Session(process)
            try:
                return session.run(instructions, prompt, login=login, web_search=web_search, **options)
            finally:
                session.selector.close()
                # The system unit owns the subprocess group. Stop it even
                # when a turn ends early because publication already committed.
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    subprocess.run(["/usr/bin/systemctl", "stop", unit], timeout=10,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if process.poll() is None:
                    process.terminate()
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        raise CodexError("The VM's Codex runner is unavailable. Try again in this chat.") from exc
