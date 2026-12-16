"""Run one ephemeral Codex session in a disposable checkout and a bounded cgroup."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parent
MODEL = "gpt-6.2-sol"
POLICY = "ops/bug-reports/report-instructions.md"
URL = "https://github.com/yoav-zibin/course/blob/main/" + POLICY


def schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


STATES = {"pending": "handling", "pending_user": "open", "pending_owner": "escalated",
          "pending_verification": "handling", "closed": "handled", "verified": "handled"}
STRING = {"type": "string"}
REPORT = schema({"state": {"type": "string", "enum": [*STATES, "acknowledged"]}, "investigation": STRING,
                 "scope": {"type": "string", "enum": ["routine", "game_change", "substantial", "player_experience_concern", "no_change"]},
                 "next_steps": STRING, "changes_summary": STRING, "score": {"type": ["integer", "null"]},
                 "rationale": STRING, "commit": STRING, "message": STRING, "reproduced": {"type": "boolean"}, "analysis_summary": STRING})
AUDIT = schema({"findings": STRING, "changes": STRING, "reviews": {"type": "array", "items": schema({
    "run": STRING, "finding": STRING, "revisit": {"type": "boolean"}})}})
DECISION = schema({"decision": {"type": "string", "enum": ["approved", "declined", "unclear"]},
                   "reason": STRING})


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


def invoke(repo, prompt, contract, *, thread_file=None, run=None, images=()):
    directory = repo.parent
    output = directory / "answer.json"
    spec = directory / "schema.json"
    spec.write_text(json.dumps(contract))
    unit = review_unit(run or str(uuid.uuid4()))
    session = str(uuid.UUID(thread_file.read_text().strip())) if thread_file and thread_file.exists() else None
    args = ["systemd-run", "--user", "--quiet", "--pipe", "--wait", "--collect", "--unit", unit,
            "--slice=buildplay-feedback.slice", "-p", "MemoryMax=1200M", "-p", "MemorySwapMax=0",
            "-p", "CPUQuota=75%", "-p", "TasksMax=128", "-p", "Nice=10", "-p", "UMask=0077",
            "-p", "RuntimeMaxSec=600", "-p", "TimeoutStopSec=3", "-p", "KillMode=control-group",
            "--working-directory", str(repo), "codex", "exec", "-C", str(repo),
            *(["resume", session] if session else []), *(["--json"] if thread_file else ["--ephemeral"]),
            "--dangerously-bypass-approvals-and-sandbox", "--model", MODEL,
            "-c", 'model_reasoning_effort="medium"', "--output-schema", str(spec),
            "-o", str(output), *[flag for image in images for flag in ("--image", str(image))], "-"]
    parent = os.environ.get("BUILDPLAY_FEEDBACK_PARENT")
    if parent in ("buildplay-feedback.service", "buildplay-feedback-evaluation.service"):
        args[1:1] = ["-p", "BindsTo=" + parent]
    try:
        with (directory / "agent.log").open("wb") as log:
            subprocess.run(args, input=prompt.encode(), stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=605)
        if thread_file and not session:
            with (directory / "agent.log").open(errors="replace") as events:
                for line in events:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict) and event.get("type") == "thread.started":
                        thread_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        temporary = thread_file.with_suffix(".tmp")
                        temporary.write_text(str(uuid.UUID(event["thread_id"])))
                        temporary.replace(thread_file)
                        break
                else:
                    raise RuntimeError("Codex did not return the new feedback session ID")
        if output.stat().st_size > 128_000:
            raise ValueError("Oversized agent result")
        result = json.loads(output.read_text())
        if not isinstance(result, dict) or set(result) != set(contract["required"]):
            raise ValueError("Incomplete agent result")
        return result
    except (subprocess.SubprocessError, OSError) as exc:
        # Stop descendants even if the CLI wrapper or parent timed out.
        subprocess.run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=10)
        raise RuntimeError("Codex session failed or timed out") from exc
