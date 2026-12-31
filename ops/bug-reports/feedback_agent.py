"""Run one ephemeral Codex session in a disposable checkout and a bounded cgroup."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
from agent_content import prompt as agent_text, require_reference
from build_policy import CompactedReview, is_compaction
from game_builder_codex import MODEL, CodexFrameError, CodexTimeout, Session

POLICY = "ops/bug-reports/report-instructions.md"


def schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


STATES = {"pending": "handling", "pending_user": "open", "pending_owner": "escalated",
          "pending_verification": "handling", "closed": "handled", "verified": "handled"}
STRING = {"type": "string"}
REPORT = schema({"game_id": STRING, "state": {"type": "string", "enum": [*STATES, "acknowledged"]}, "investigation": STRING,
                 "scope": {"type": "string", "enum": ["routine", "game_change", "substantial", "player_experience_concern", "no_change"]},
                 "next_steps": STRING, "changes_summary": STRING, "score": {"type": ["integer", "null"]},
                 "rationale": STRING, "commit": STRING, "message": STRING, "reproduced": {"type": "boolean"}, "analysis_summary": STRING})
TRUSTED_REPORT = schema({**REPORT["properties"], "state": {
    "type": "string", "enum": [*REPORT["properties"]["state"]["enum"], "delegate_game"]}})
PLATFORM_PROPOSAL_REPORT = schema({
    "same_game_effect": {"type": "string", "enum": [
        "player_behavior", "build_or_verification_only", "unconfirmed", "not_applicable",
    ]},
    "player_result_before": STRING,
    "player_result_after": STRING,
    "ready_for_build_retry": {"type": "boolean"},
    **REPORT["properties"],
    "game_id": {"type": "string", "enum": [""]},
    "scope": {"type": "string", "enum": [
        scope for scope in REPORT["properties"]["scope"]["enum"] if scope != "game_change"
    ]},
})
AUDIT = schema({"findings": STRING, "changes": STRING, "reviews": {"type": "array", "items": schema({
    "run": STRING, "finding": STRING, "revisit": {"type": "boolean"}})}})
DECISION = schema({"decision": {"type": "string", "enum": ["approved", "declined", "unclear"]},
                   "reason": STRING})


class ReviewTurnRejected(RuntimeError):
    """Codex rejected a review RPC."""


class ReviewTurnIncomplete(RuntimeError):
    """The review turn ended before producing a usable answer."""

    def __init__(self, status):
        # Only fixed labels can reach worker activity. The transport may include private text.
        self.reason = {"failed": "turn failed", "interrupted": "turn interrupted"}.get(
            status if isinstance(status, str) else "", "unknown turn status")
        super().__init__(self.reason)


class ReviewResultTooLarge(ValueError):
    """The completed review answer exceeded the worker's size limit."""


class ReviewTransportJSONError(ValueError):
    """A Codex session message was not a valid JSON-RPC frame."""


class ReviewResultJSONError(ValueError):
    """The final agent answer could not be decoded as JSON."""


class ReviewCodexTimeout(CodexTimeout):
    """A Codex timeout tagged with the worker's fixed stage label."""

    def __init__(self, stage):
        super().__init__("The feedback review timed out.")
        self.stage = stage


class MonthlyBudgetExceeded(RuntimeError):
    """The website model connection rejected a turn on the player's budget."""


def git(directory, *args):
    return subprocess.run(["git", "-C", str(directory), *args], check=True, capture_output=True,
                          timeout=90, text=True).stdout.strip()


@contextmanager
def checkout(config, state):
    # Each checkout owns its HEAD/index/refs, even when two fixes land together.
    with tempfile.TemporaryDirectory(prefix="session-", dir=state) as temporary:
        directory = Path(temporary)
        repo = directory / "course"
        source = config["repository_path"]
        git(directory, "clone", "--quiet", "--local", "--no-checkout", source, str(repo))
        git(repo, "remote", "set-url", "origin", git(source, "remote", "get-url", "origin"))
        git(repo, "fetch", "--quiet", "origin", "main")
        git(repo, "checkout", "--quiet", "--detach", "FETCH_HEAD")
        git(repo, "config", "user.name", "BuildPlay feedback")
        git(repo, "config", "user.email", "codex@users.noreply.github.com")
        yield repo


def review_unit(run):
    return "buildplay-feedback-" + uuid.UUID(run).hex


def stop_review(run):
    subprocess.run(["systemctl", "--user", "--no-block", "stop", review_unit(run)],
                   capture_output=True, timeout=10)


def invoke(repo, prompt, contract, *, thread_file=None, run=None, images=(), security_review=False,
           model_connection=None):
    # Never resume a CLI thread. Only trusted direct turns receive their own
    # saved evidence. In particular an approval cannot resume a player session.
    require_reference()
    unit = review_unit(run or str(uuid.uuid4()))
    # Reviews use their supplied evidence and repository tools. Skip plugin
    # discovery, which loads the shared account catalog inside the review cgroup.
    args = ["systemd-run", "--user", "--quiet", "--pipe", "--wait", "--collect", "--unit", unit,
            "--slice=buildplay-feedback.slice", "-p", "MemoryMax=1200M", "-p", "MemorySwapMax=0",
            "-p", "CPUQuota=75%", "-p", "TasksMax=128", "-p", "Nice=10", "-p", "UMask=0077",
            "-p", "RuntimeMaxSec=600", "-p", "TimeoutStopSec=3", "-p", "KillMode=control-group",
            "--working-directory", str(repo), "codex", "app-server", "--listen", "stdio://",
            "--disable", "multi_agent",
            "--disable", "multi_agent_v2",
            "--disable", "plugins",
            "--disable", "remote_plugin"]
    env = None
    if model_connection is not None:
        base_url, token = model_connection
        env = {**os.environ, "BUILDPLAY_FEEDBACK_MODEL_TOKEN": token}
        # systemd-run takes the value from its environment, keeping the
        # report-scoped token out of the command line.
        args[1:1] = ["--setenv=BUILDPLAY_FEEDBACK_MODEL_TOKEN"]
        args.extend([
            "-c", 'model_provider="buildplay_feedback"',
            "-c", f"model_providers.buildplay_feedback.base_url={json.dumps(base_url)}",
            "-c", 'model_providers.buildplay_feedback.name="BuildPlay Feedback"',
            "-c", 'model_providers.buildplay_feedback.env_key="BUILDPLAY_FEEDBACK_MODEL_TOKEN"',
            "-c", 'model_providers.buildplay_feedback.wire_api="responses"',
            "-c", "model_providers.buildplay_feedback.supports_websockets=false",
            "-c", 'shell_environment_policy.filters.BUILDPLAY_FEEDBACK_MODEL_TOKEN="exclude"',
            "-c", "model_auto_compact_token_limit=922000",
        ])
    parent = os.environ.get("BUILDPLAY_FEEDBACK_PARENT")
    if parent in ("buildplay-feedback.service", "buildplay-feedback-evaluation.service"):
        args[1:1] = ["-p", "BindsTo=" + parent]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, **({"env": env} if env is not None else {})) as process:
        session = Session(process)
        stage = "session initialization"
        try:
            session.initialize()
            stage = "thread startup"
            started = session.request(2, "thread/start", {
                "model": MODEL, "allowProviderModelFallback": False, "ephemeral": True,
                "approvalPolicy": "never", "sandbox": "danger-full-access", "cwd": str(repo),
                "developerInstructions": agent_text("shared/platform"),
            })
            thread_id = started["thread"]["id"]
            stage = "turn processing"
            session.send({"id": 3, "method": "turn/start", "params": {
                "threadId": thread_id, "effort": "medium", "outputSchema": contract,
                "input": [{"type": "text", "text": prompt},
                          *({"type": "localImage", "path": str(path)} for path in images)]}})
            deadline = time.monotonic() + 595
            answer = ""
            while True:
                event = session.read(deadline)
                method, params = event.get("method"), event.get("params", {})
                if security_review and is_compaction(method, params):
                    raise CompactedReview("Retry proposal review with fresh context")
                if method and "id" in event:
                    session.deny(event)
                elif event.get("error"):
                    raise ReviewTurnRejected("Could not start review")
                elif method == "item/completed":
                    item = params["item"]
                    if item["type"] == "agentMessage" and item.get("phase") != "commentary":
                        answer = item["text"]
                elif method == "turn/completed":
                    status = params["turn"]["status"]
                    if status != "completed":
                        error = json.dumps(params["turn"].get("error"))
                        if model_connection and ("buildplay_monthly_budget" in error or
                                                 ("would exceed your $" in error and "monthly agent budget" in error)):
                            raise MonthlyBudgetExceeded()
                        raise ReviewTurnIncomplete(status)
                    if len(answer.encode()) > 128_000:
                        raise ReviewResultTooLarge("Review result exceeded the size limit")
                    try:
                        result = json.loads(answer)
                    except json.JSONDecodeError:
                        raise ReviewResultJSONError("Invalid JSON in the agent result") from None
                    if not isinstance(result, dict) or set(result) != set(contract["required"]):
                        raise ValueError("Incomplete agent result")
                    return result
        except (CodexFrameError, json.JSONDecodeError, UnicodeDecodeError):
            raise ReviewTransportJSONError("Invalid JSON-RPC frame in the Codex transport") from None
        except CodexTimeout as exc:
            raise ReviewCodexTimeout(stage) from exc
        finally:
            session.selector.close()
            try:
                subprocess.run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=10)
            finally:
                if process.poll() is None:
                    process.kill()
