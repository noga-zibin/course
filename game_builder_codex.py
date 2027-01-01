"""Run BuildPlay's game agent through the VM's authenticated Codex CLI."""
from __future__ import annotations

import base64
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import selectors
import subprocess
import time
import uuid

if __package__:
    from .build_policy import CompactedReview, is_compaction
else:  # Standalone feedback service, outside the web package.
    from build_policy import CompactedReview, is_compaction

MODEL = "gpt-6.3-astra"
IDLE_SECONDS = 240
CATALOG_SECONDS = 900
LONG_SAME_DEVICE_REVIEW_SECONDS = 2400
LONG_FIXED_ONLINE_REVIEW_SECONDS = 2400
EDIT_SECONDS = 40 * 60
CREATION_SECONDS = 3 * 60 * 60
REVIEW_SECONDS = 180
WORKSPACE = "/run/buildplay-work"


@dataclass(frozen=True)
class ReviewTurn:
    prompt: str
    schema: dict
    inputs: list
    effort: str | None = None


@dataclass(frozen=True)
class ToolImage:
    """Only host-rendered data may become an inputImage item."""
    info: dict
    url: str
    # Host-only receipt hook. content_items projects only info and url.
    on_flushed: Callable[[int], None] | None = field(default=None, repr=False, compare=False)


def content_items(content):
    if isinstance(content, ToolImage):
        if not content.url.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")):
            raise ValueError("Expected inline preview.")
        return [*content_items(content.info), {"type": "inputImage", "imageUrl": content.url}]
    return [{"type": "inputText", "text": json.dumps(content, ensure_ascii=False)}]


class CodexError(Exception):
    pass


class CodexFrameError(ValueError):
    """The decoded transport frame was not a JSON-RPC object."""


class CodexInterrupted(CodexError):
    """The runner can start a fresh session for the same request."""


class CodexTimeout(CodexInterrupted):
    """The response deadline expired."""


class CodexSessionLost(CodexInterrupted):
    """The transport closed before the expected response."""


def command(unit, *, web_search=False, creation=False, paired_specialist=False):
    # No shared home, user identity, VM configuration or automation credentials.
    # The host mediates local API calls. The CLI needs DNS and the model provider.
    share = 2 if paired_specialist else 1
    properties = [
        f"CPUQuota={50//share}%", f"MemoryMax={800//share}M", "MemorySwapMax=0", f"TasksMax={64//share}",
        "Nice=10", "IOSchedulingClass=idle", "UMask=0077", "LimitNOFILE=1024",
        "LimitCORE=0", "LimitFSIZE=32M", f"RuntimeMaxSec={CREATION_SECONDS + 60 if creation else 2700}", "TimeoutStopSec=3",
        "KillMode=control-group", "NoNewPrivileges=yes", "ProtectSystem=strict",
        "DynamicUser=yes", "ProtectHome=yes", "PrivateDevices=yes",
        # DynamicUser forces PrivateTmp and can mask a size limit mounted at /tmp.
        f"TemporaryFileSystem={WORKSPACE}:size={128//share}M,nr_inodes={4096//share},mode=1777 "
        f"/dev/shm:size={16//share}M,mode=1777",
        "PrivateIPC=yes", "RestrictRealtime=yes", "LockPersonality=yes", "RestrictNamespaces=yes",
        "ProtectControlGroups=yes", "ProtectKernelModules=yes", "RestrictSUIDSGID=yes",
        "ProtectProc=invisible", "ProtectKernelTunables=yes", "CapabilityBoundingSet=",
        "IPAddressDeny=127.0.0.0/8 ::1/128 169.254.0.0/16 fe80::/10 10.0.0.0/8 "
        "172.16.0.0/12 192.168.0.0/16 fc00::/7",
        "IPAddressAllow=127.0.0.53/32",  # systemd-resolved stub
        "InaccessiblePaths=/tmp /var/tmp -/run/lock -/dev/mqueue -/opt/game-platform -/etc/game-platform -/run/user -/run/buildplay-review "
        "-/var/lib/buildplay-chat-media -/run/credentials -/run/docker.sock "
        "-/run/systemd/private -/run/dbus/system_bus_socket",
    ]
    arguments = [
        "/usr/bin/systemd-run", "--quiet", "--pipe", "--wait", "--collect",
        "--unit=" + unit, f"--working-directory={WORKSPACE}",
        f"--setenv=HOME={WORKSPACE}", f"--setenv=TMPDIR={WORKSPACE}", "--setenv=NODE_OPTIONS=",
    ]
    for item in properties:
        arguments.extend(["--property", item])
    arguments.extend(["/usr/bin/codex", "app-server", "--listen", "stdio://"])
    # Keep the CLI transport for host-supplied dynamic tools. The only host
    # dispatches permitted by Session are the tools registered at thread start.
    for feature in ("shell_tool", "shell_snapshot", "view_image", "plugins", "apps",
                    "multi_agent", "multi_agent_v2", "skill_search", "hooks", "code_mode",
                    "unified_exec", "browser_use", "browser_use_external",
                    "browser_use_full_cdp_access", "image_generation", "in_app_browser", "sleep_tool",
                    "remote_plugin", "skill_mcp_dependency_install", "tool_suggest"):
        arguments.extend(["--disable", feature])
    search_mode = "live" if web_search else "disabled"
    arguments.extend([
        "-c", 'approval_policy="never"', "-c", 'sandbox_mode="read-only"',
        "-c", f'web_search="{search_mode}"', "-c", "mcp_servers={}", "-c", "memory.enabled=false",
        "--enable", "skip_host_skill_discovery",
    ])
    return arguments


class Session:
    """Read only the JSON-RPC events needed for an ephemeral authoring thread."""

    security_review = False
    # The host returns one completion callback per call. Never pass RPC IDs,
    # arguments, unregistered names or reply bodies across this boundary.
    on_tool_call: Callable[[str | None, int], Callable[[str, int, str | None], None]] | None = None

    def __init__(self, process):
        self.process = process
        self.buffer = bytearray()
        self.selector = selectors.DefaultSelector()
        self.selector.register(process.stdout, selectors.EVENT_READ)

    def send(self, event, *, on_flushed=None):
        frame = json.dumps(event, ensure_ascii=False).encode() + b"\n"
        try:
            if self.process.stdin.write(frame) != len(frame):
                raise CodexSessionLost("The game builder could not write a complete Codex frame.")
            self.process.stdin.flush()
        except BrokenPipeError as exc:
            raise CodexSessionLost("The game builder lost its Codex session.") from exc
        if on_flushed is not None:
            on_flushed(time.monotonic_ns())

    def read(self, deadline):
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CodexTimeout("The game builder timed out.")
            end = self.buffer.find(b"\n")
            if end != -1:
                line = self.buffer[:end]
                del self.buffer[:end + 1]
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise CodexFrameError("Expected a JSON-RPC object.")
                return event
            if len(self.buffer) > 4_000_000:
                raise CodexError("The game builder received an oversized response.")
            if not self.selector.select(remaining):
                raise CodexTimeout("The game builder timed out.")
            chunk = os.read(self.process.stdout.fileno(), 65536)
            if not chunk:
                raise CodexSessionLost("The game builder lost its Codex session.")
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
            complete = self._admit_tool(event)
            if "id" in event and "method" in event:
                self.deny(event, complete)

    def _admit_tool(self, event, thread_id=None):
        if self.on_tool_call is None or event.get("method") != "item/tool/call":
            return None
        # Open a pending receipt even if dispatch will fail parsing the request.
        params = event.get("params")
        name = params.get("tool") if isinstance(params, dict) else None
        current = thread_id is not None and isinstance(params, dict) and params.get("threadId") == thread_id
        offered = current and isinstance(name, str) and name in self.allowed_tools
        complete = self.on_tool_call(name if offered else None, time.monotonic_ns())
        if type(event.get("id")) not in (int, str) or not callable(complete):
            raise CodexFrameError("Incomplete tool request or receipt callback.")
        if (thread_id is not None and not isinstance(params, dict)
                or current and not isinstance(name, str) or offered and "arguments" not in params):
            raise CodexFrameError("Malformed tool request.")
        return complete

    def deny(self, event, complete=None):
        reply = {"id": event["id"], "error": {"code": -32601, "message": "Unavailable in the game builder."}}
        if complete is not None:
            self.send(reply, on_flushed=lambda stamp: complete("denied", stamp, None))
        else:
            self.send(reply)

    def send_tool_reply(self, reply, content, complete):
        image = content if isinstance(content, ToolImage) else None
        if complete is None:
            if image is not None and image.on_flushed is not None:
                self.send(reply, on_flushed=image.on_flushed)
            else:
                self.send(reply)
            return

        outcome = "text" if reply["result"]["success"] else "error"
        digest = None
        if image is not None:
            outcome = "image"
            digest = sha256(base64.b64decode(image.url.partition(",")[2], validate=True)).hexdigest()

        def flushed(stamp):
            complete(outcome, stamp, digest)
            if image is not None and image.on_flushed is not None:
                image.on_flushed(stamp)

        self.send(reply, on_flushed=flushed)

    def initialize(self):
        self.request(1, "initialize", {
            "clientInfo": {"name": "buildplay-builder", "version": "1.0"},
            "capabilities": {"experimentalApi": True},
        })
        self.send({"method": "initialized"})

    def run(self, instructions, prompt, *, tools=(), call_tool=None, schema=None,
            web_search=False, effort="medium", advance=None, inputs=(), login=None, timeout_seconds=None,
            security_review=False, creation_deadline=None, renew_creation=None, initial_effort=None,
            long_same_device_review=False, long_fixed_online_role: str | None = None,
            long_fixed_online_seat: int | None = None, long_fixed_online_wait: bool = False,
            on_tool_call=None):
        self.security_review = security_review
        self.on_tool_call = on_tool_call
        tools = list(tools)
        self.allowed_tools = {tool["name"] for tool in tools}
        long_fixed_online = long_fixed_online_role is not None or long_fixed_online_seat is not None
        if type(long_fixed_online_wait) is not bool or (long_fixed_online_wait and not long_fixed_online):
            raise ValueError("The extended wait tool requires one exact fixed online role and seat.")
        if long_same_device_review or long_fixed_online:
            setup = json.loads(prompt)
            expected_mode = "multiplayer" if long_fixed_online else "pass_and_play"
            allowed_review_tools = {"observe", "tap", "drag", "scroll", "key"}
            if long_fixed_online_wait:
                allowed_review_tools.add("wait_for_turn")
            if (not isinstance(setup, dict) or set(setup) != {"mode", "players"}
                    or setup["mode"] != expected_mode
                    or type(setup["players"]) is not int or not 2 <= setup["players"] <= 10
                    or self.allowed_tools != allowed_review_tools or len(tools) != len(allowed_review_tools)
                    or not security_review or web_search or advance is not None or inputs
                    or timeout_seconds is not None or creation_deadline is not None or renew_creation is not None):
                raise ValueError(f"The extended budget requires one restricted "
                                 f"{'fixed online' if long_fixed_online else 'same-device'} player review.")
            if long_fixed_online and (long_same_device_review or type(long_fixed_online_seat) is not int
                                      or not 1 <= long_fixed_online_seat <= setup["players"]
                                      or long_fixed_online_role != ("starter" if long_fixed_online_seat == 1 else "guest")):
                raise ValueError("The extended online budget requires one exact fixed role and seat.")
        self.initialize()
        if login:
            self.request(0, "account/login/start", {"type": "chatgptAuthTokens", **login})
        thread = self.request(2, "thread/start", {
            "model": MODEL, "allowProviderModelFallback": False,
            "approvalPolicy": "never", "sandbox": "read-only",
            "cwd": WORKSPACE, "environments": [], "runtimeWorkspaceRoots": [],
            "selectedCapabilityRoots": [], "ephemeral": True,
            "baseInstructions": instructions, "dynamicTools": tools,
        })
        if (thread["model"] != MODEL or thread["approvalPolicy"] != "never"
                or thread["sandbox"]["type"] != "readOnly" or thread["runtimeWorkspaceRoots"]):
            raise CodexError("Codex returned an unexpected permission or model configuration.")
        thread_id = thread["thread"]["id"]
        author = "test_game_draft" in self.allowed_tools
        seconds = EDIT_SECONDS if author else CATALOG_SECONDS
        if long_same_device_review:
            seconds = LONG_SAME_DEVICE_REVIEW_SECONDS
        elif long_fixed_online:
            seconds = LONG_FIXED_ONLINE_REVIEW_SECONDS
        self.renew_creation = None
        if author and creation_deadline is not None:
            seconds = CREATION_SECONDS
            self.renew_creation = renew_creation
            self.last_renewal = time.monotonic()
        deadline = time.monotonic() + (min(seconds, timeout_seconds) if timeout_seconds else seconds)
        # A new game's single wall clock includes specialist calls, visual
        # review and recovery. Edits retain their existing review allowance.
        if creation_deadline is not None:
            deadline = min(deadline, creation_deadline)
        review_allowance = REVIEW_SECONDS if author and creation_deadline is None else 0
        request_id = 3
        turn_effort = initial_effort or effort
        while True:
            text = self.run_turn(thread_id, request_id, prompt, schema, turn_effort, call_tool, web_search, deadline, inputs)
            host_start = time.monotonic()
            following = advance(text) if advance else None
            if following is None:
                return text
            if security_review and creation_deadline is not None:
                # Host-only guided play may run between review turns. Preserve
                # the reviewer's own time budget inside the shared creation deadline.
                deadline = min(creation_deadline, deadline + (time.monotonic() - host_start))
            turn_effort = effort
            if isinstance(following, ReviewTurn):
                turn_effort = following.effort or effort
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
        # Generation must stay inside the job lease. Only the creation lead
        # can check ownership and renew while streaming a long artifact.
        generation_deadline = min(turn_deadline, time.monotonic() + 360)
        deadline = min(generation_deadline, time.monotonic() + IDLE_SECONDS)
        text = ""
        while True:
            event = self.read(deadline)
            method, params = event.get("method"), event.get("params", {})
            if is_compaction(method, params):
                if self.security_review:
                    raise CompactedReview("Review context was compacted. A fresh review is required.")
                continue
            if method is None and event.get("id") == request_id and "error" in event:
                raise CodexError("Codex could not start the build turn. Try again in this chat.")
            if method == "item/tool/call":
                complete = self._admit_tool(event, thread_id if call_tool else None)
                if not call_tool or params.get("threadId") != thread_id:
                    if "id" in event:
                        self.deny(event, complete)
                    continue
                if params["tool"] not in self.allowed_tools:
                    self.deny(event, complete)
                    continue
                content = call_tool(params["tool"], params["arguments"])
                success = not isinstance(content, dict) or "error" not in content
                reply = {"id": event["id"], "result": {"success": success,
                         "contentItems": content_items(content)}}
                self.send_tool_reply(reply, content, complete)
                generation_deadline = min(turn_deadline, time.monotonic() + 360)
                deadline = min(generation_deadline, time.monotonic() + IDLE_SECONDS)
            elif method and "id" in event:
                self.deny(event)
            elif (method in {"item/agentMessage/delta", "item/reasoning/textDelta", "item/reasoning/summaryTextDelta"}
                  and params.get("threadId") == thread_id and params.get("delta")):
                now = time.monotonic()
                if self.renew_creation and now - self.last_renewal >= 120:
                    self.renew_creation()
                    self.last_renewal = now
                    generation_deadline = min(turn_deadline, now + 360)
                deadline = min(generation_deadline, now + IDLE_SECONDS)
            elif method == "item/started":
                item_type = params["item"]["type"]
                if item_type not in {"userMessage", "agentMessage", "functionCallOutput", "plan",
                                     "reasoning", "dynamicToolCall"} and not (
                        item_type == "webSearch" and web_search):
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
    if expires < time.time() + CREATION_SECONDS + 60:
        # Use the CLI's normal refresh/locking under the login owner, with
        # fixed RPCs only. This process never receives any player input.
        with subprocess.Popen(
            ["/usr/bin/codex", "app-server", "--listen", "stdio://"],
            **({"user": account.pw_uid, "group": account.pw_gid, "extra_groups": []}
               if os.geteuid() != account.pw_uid else {}), cwd="/",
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


def run_codex(user, instructions, prompt, *, web_search=False, paired_specialist=False, **options):
    from game_platform.agent_content import require_reference
    require_reference()
    import pwd
    account = pwd.getpwnam(user)
    if not account.pw_uid:
        raise CodexError("The game builder must use an unprivileged Codex account.")
    unit = "buildplay-builder-" + uuid.uuid4().hex + ".service"
    try:
        login = builder_login(account)
        creation = options.get("creation_deadline") is not None and any(
            tool["name"] == "test_game_draft" for tool in options.get("tools", ()))
        args = command(unit, web_search=web_search, creation=creation, paired_specialist=paired_specialist)
        with subprocess.Popen(args, stdin=subprocess.PIPE,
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
