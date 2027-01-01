"""Persistent screenshot review queue. The VM's repair.lock serializes writers."""
from collections.abc import Iterable
from datetime import datetime, timedelta
import json
import sys
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_content import prompt as agent_text, require_reference
from scripts.ci_worker_hooks import link_pre_push

REPO = "yoav-zibin/course"
GATE = "ci.yml"  # Preserve the existing queue and historical reviews.
RELEASE = "post-release-visuals.yml"
DEVICE_WAIT = f"Waiting for {RELEASE}."
DEPLOY_WAIT = "Waiting for deployment and service health."
SITE = "site-visual.yml"
CHAT = "chat-visual.yml"
GUIDES = {
    GATE: agent_text("ops/visual"),
    SITE: agent_text("ops/site"),
    CHAT: agent_text("ops/chat"),
}


def atomic(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def key(run):
    return f"{run['id']}-{run['run_attempt']}"


def record(run):
    return {"id": run["id"], "attempt": run["run_attempt"], "sha": run["head_sha"],
            "event": run["event"], "result": run["conclusion"] or run["status"]}


def url(run):
    return f"https://github.com/{REPO}/actions/runs/{run['id']}/attempts/{run['attempt']}"


def earlier_web_evidence(queue):
    # A blocked push can move to earlier_web after its native screenshots
    # arrive but before the reviewer sees them. Keep both attempts listed.
    for item in queue.get("earlier_web", []):
        yield f"Additional web review {url(item)} {item['sha']}"
        if diagnostic := item.get("benchmark"):
            yield (f"Diagnostic screenshots for {item['id']}/{item['attempt']} "
                   f"{url(diagnostic)} {diagnostic['sha']} (benchmark only, cannot verify deployment)")


def gate_result(api, run, *, include_advisories=False, report_skipped_deploy=False):
    # A failed release can stop before creating the visual gate job.
    if run.get("post_release") and run["conclusion"] != "success":
        return "failure"
    jobs = api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs", per_page=100)
    if run.get("post_release") and any(
        job["conclusion"] in ("failure", "timed_out", "cancelled") or any(
            step["name"] == "Post-release visual warning" and step["conclusion"] == "success"
            for step in job.get("steps", [])
        ) for job in jobs["jobs"]
    ):
        return "failure"
    if include_advisories and any(
        step["name"] == "Report-only screenshot differences" and step["conclusion"] == "success"
        for job in jobs["jobs"] for step in job.get("steps", [])
    ):
        return "advisory"
    result = next((j["conclusion"] for j in jobs["jobs"] if j["name"] == "Visual expectations"), None)
    if report_skipped_deploy and result == run["conclusion"] == "success":
        for job in jobs["jobs"]:
            if job["name"] == "deploy" and job["conclusion"] == "success":
                skipped = {step["name"] for step in job.get("steps", []) if step["conclusion"] == "skipped"}
                if {"Deploy over SSH", "Verify deployed service health"} <= skipped:
                    return "deployment skipped"
    return result


def run_order(item):
    return item["id"], item["attempt"]


def coalesce(queue):
    # Migrate older state without changing the meaning of an in-flight check.
    # Older workers archived the whole push on recheck, even though the
    # prompt listed only its web run. Restore those pairs for the next
    # review without waking the worker or making a benchmark a verifier.
    if queue["open"] and (queue.get("report") or {}).get("status") == "recheck":
        pending = queue.get("earlier_web", [])
        missed = [item for item in queue.get("last_web_review", [])
                  if item.get("benchmark") and not item.get("benchmark_listed")
                  and item not in pending]
        if missed:
            queue["earlier_web"] = sorted(missed + pending, key=run_order)

    if len(queue["open"]) <= 1:
        return
    check = queue.get("check")
    if check and check["count"] == len(queue["open"]):
        check["count"] = 1
    elif check:
        queue.pop("check")
    queue["latest_review"] = max(queue["open"], key=run_order)
    queue["open"] = [queue["latest_review"]]
    queue.pop("session", None)
    queue["due"] = 0


def audit_run(workflow, run):
    # A daily chat dispatch checks out the native revision, which can predate
    # the dispatch ref. Keep diagnostics and legacy verification runs separate.
    if workflow == CHAT and run["event"] == "workflow_dispatch":
        match = re.fullmatch(r"Daily chat screenshots ([0-9a-f]{40})", run.get("display_title", ""))
        if match:
            return dict(run, head_sha=match[1], daily_chat=True)
    return run


def full_audit(workflow, run):
    # Old scheduled website audits may still be under review during rollout.
    return (run["event"] == "schedule" or run.get("daily_chat", False)
            or (workflow == SITE and run["event"] == "push"))


def latest_finished(queue, workflow, runs, api):
    # Capture availability lags main. Use the newest finished run for this
    # source, skipping unstarted cancellations and unrelated dispatches.
    for run in runs:
        if run["status"] != "completed":
            continue
        if workflow == GATE:
            if not run.get("post_release") and run["event"] != "push":
                continue
        elif not full_audit(workflow, run):
            continue
        if run["conclusion"] == "cancelled":
            if not run.get("post_release"):
                continue
            k = key(run)
            if k not in queue.get("unstarted", []):
                jobs = api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs", per_page=100)
                if jobs["jobs"]:
                    return run
                queue.setdefault("unstarted", []).append(k)
            continue
        return run
    return None


def review_gate_result(queue, run, api):
    check = queue.get("check")
    waiting = (run["event"] == "push" and check and not check["ready"]
               and (queue.get("report") or {}).get("open", "").startswith(DEPLOY_WAIT))
    if check and waiting and key(run) in check.get("skipped_deployments", ()):
        return "deployment skipped"
    result = gate_result(api, run, include_advisories=True, report_skipped_deploy=bool(waiting))
    if check and result == "deployment skipped":
        check.setdefault("skipped_deployments", []).append(key(run))
    return result


def discover(queue, workflow, runs, api):
    run = latest_finished(queue, workflow, runs, api)
    if not run:
        return
    k = key(run)
    if k in queue["seen"] or not is_newer(queue, run):
        return
    if workflow == GATE:
        result = review_gate_result(queue, run, api)
        needs_review = result == "advisory" or (
            result in ("failure", "timed_out") and
            (run.get("post_release") or run["conclusion"] != "success")
        )
        # Only deployed captures replace pending device work with a clean
        # comparison. A green web gate supplies no native evidence.
        catch_up = run.get("post_release") and result == "success" and queue["open"]
        if needs_review:
            enqueue(queue, run)
            return
        if catch_up:
            if not queue.get("check"):
                enqueue(queue, run)
            return
        if run.get("post_release") and result == "success":
            queue["latest_review"] = record(run)
    elif run["conclusion"] == "success":
        queue["latest_success"] = record(run)
        if workflow == SITE and run["event"] == "push" and queue["open"]:
            # A later clean run can verify a fix, but don't replace the
            # failed gallery before the reviewer has seen it.
            queue["seen"].append(k)
            return
        if queue["open"]:
            if not queue.get("check"):
                enqueue(queue, run)
            return
        # During a rerun GitHub hides the finished attempt. Keep its
        # watermark even when the clean audit needed no review.
        queue["latest_review"] = record(run)
    else:
        enqueue(queue, run)
        return
    queue["seen"].append(k)


def gate_evidence(queue, pushes, deployments, workspace, api, intervening: Iterable[dict] = ()):
    # The daily dispatch gets a fresh run ID after the native build. A
    # push during compilation can already be testing a newer revision.
    release = latest_finished(queue, GATE, deployments, api)

    def behind(push_id, push_sha):
        if not release or release["id"] < push_id:
            return True
        return release["head_sha"] != push_sha and includes(workspace, release["head_sha"], push_sha)

    latest = latest_finished(queue, GATE, pushes, api)
    for push in [*intervening, latest]:
        if not push:
            continue
        # Preserve intervening web evidence as before. A retry blocked by a
        # device run ID needs the same revision check as the latest push.
        if push is not latest and is_newer(queue, push):
            discover(queue, GATE, [push], api)
            continue
        if not behind(push["id"], push["head_sha"]):
            continue
        # A rerun hides the device attempt that actually set the watermark.
        # Compare its captured revision too before advancing the web cursor.
        watermark = queue.get("latest_review") or next(iter(queue["open"]), None)
        if watermark and watermark["id"] > push["id"]:
            if (release and run_order(record(release)) == run_order(watermark)
                    or watermark.get("event") == "workflow_dispatch"
                    and watermark["sha"] != push["head_sha"]
                    and includes(workspace, watermark["sha"], push["head_sha"])):
                push = dict(push, newer_than=run_order(watermark))
        previous = queue["open"][0] if queue["open"] and not queue.get("check") else None
        discover(queue, GATE, [push], api)
        if (previous and push.get("newer_than") == run_order(previous)
                and queue["open"][0]["id"] == push["id"] and not queue.get("late_release")):
            # Preserve the interrupted attempt even when it has left the listing.
            interrupted_key = f"{previous['id']}-{previous['attempt']}"
            queue["seen"] = [item for item in queue["seen"] if item != interrupted_key]
            if not release or key(release) != interrupted_key:
                queue["late_release"] = previous
    if release and queue["open"]:
        # Open reviews can outlive the push listing. Fall back to the listing
        # for records saved before the queue retained the event.
        current = queue["open"][0]
        if "event" not in current and any(r["event"] == "push" and r["id"] == current["id"] for r in pushes):
            current["event"] = "push"
        if current.get("event") == "push" and behind(current["id"], current["sha"]):
            discover_late_release(queue, release, api)
            # A newer capture may already be verifying the reviewed revision.
            return [r for r in deployments if r["status"] != "completed"]
    return deployments


def discover_late_release(queue, release, api):
    # A WebKit failure can arrive before an older deployment finishes on
    # devices. Preserve the push watermark and inspect the latest device
    # evidence independently. It cannot verify the newer push.
    if queue.get("late_release") or key(release) in queue["seen"]:
        return
    if gate_result(api, release, include_advisories=True) == "success":
        queue["seen"].append(key(release))
        return
    queue["late_release"] = record(release)
    if queue.get("check"):
        queue["last_check"] = queue.pop("check")
        queue["last_check"]["result"] = "late device evidence requires inspection"
        queue["due"] = 0


def is_newer(queue, run):
    # Keep the watermark after verification, so an older run from a second
    # source cannot reopen work when the current slot has been cleared.
    previous = queue.get("latest_review", next(iter(queue["open"]), None))
    return (previous is None or run_order(record(run)) > run_order(previous)
            or run.get("newer_than") == run_order(previous))


def enqueue(queue, run):
    k = key(run)
    if k not in queue["seen"] and is_newer(queue, run):
        if queue["open"]:
            previous = queue["open"][0]
            if previous.get("event") == "push" and not queue.get("check"):
                queue.setdefault("earlier_web", []).append(previous)
            if previous.get("event") == "workflow_dispatch" and run["event"] == "push":
                queue["requires_devices"] = True
        item = record(run)
        queue["seen"].append(k)
        queue["latest_review"] = item
        queue["open"] = [item]
        queue["due"] = 0
        queue.pop("session", None)
        if queue.get("check"):
            queue["last_check"] = queue.pop("check")
            queue["last_check"]["result"] = "superseded by newer screenshot evidence"

def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd, timeout=120, text=True).strip()


def fetch_objects(workspace):
    # Remember fetched history under a separate ref because delivery uses a different lock.
    git(workspace, "fetch", "--quiet", "--no-tags", "--refmap=", "--no-write-fetch-head",
        "origin", "refs/heads/main:refs/ci-health/screenshots-main")


def includes(workspace, revision, head):
    return subprocess.run(["git", "merge-base", "--is-ancestor", revision, head],
                          cwd=workspace, timeout=20).returncode == 0


def save(folder, queue):
    atomic(folder / "queue.json", json.dumps(queue, indent=2) + "\n")


def new_web_evidence(queue, run_id, attempt=1):
    if run_id <= queue["open"][0]["id"]:
        return False
    # A passed recheck leaves the original failure open. Don't wake the
    # reviewer again for the same evidence, or fall back to an older push.
    last = queue.get("last_check", {}).get("run")
    return (queue["check"]["ready"] or not last or last.get("event") != "push"
            or (run_id, attempt) > run_order(last))


def verify(queue, workflow, runs, workspace, api):
    check = queue.get("check")
    if not check:
        return
    target = check["revision"]
    result = None
    if workflow == GATE:
        # A push can replace a queued commit. A later green descendant also
        # exercises the fix, but never clears a failure the worker hasn't seen.
        current = queue["open"][0] if queue["open"] else None
        candidates = [
            r for r in runs if (r.get("post_release") or r["event"] == "push")
            and r["conclusion"] != "cancelled"
            and (current is None or run_order(record(r)) >= run_order(current))
        ]
        # GitHub lists newest first. An older exact match must not hide a
        # later deployment that includes the reviewed revision.
        run = None
        for candidate in candidates:
            if candidate["head_sha"] != target and not includes(workspace, target, candidate["head_sha"]):
                continue
            if len(queue["open"]) == check["count"]:
                # A partial retry cannot certify a fix. A recheck needs a
                # new attempt. Neither should fall back to older evidence.
                if check["ready"] and candidate["run_attempt"] > 1:
                    break
                if not check["ready"] and any(run_order(item) == run_order(record(candidate))
                                              for item in queue["open"]):
                    break
            if candidate["status"] == "completed":
                # Discovery can predate this wait or miss a push that
                # finished behind its cursor. Check the actual verifier too.
                result = review_gate_result(queue, candidate, api)
                if result == "deployment skipped":
                    continue
            run = candidate
            break
    else:
        # Only full audits can verify a fix. Keep legacy verification
        # dispatches separate from manual diagnostics.
        token = check.get("token")
        tracked = check.get("run")
        if tracked:
            run = next((r for r in runs if r["id"] == tracked["id"]
                        and r["run_attempt"] == tracked["attempt"]), None)
            if run is None:
                run = api(f"actions/runs/{tracked['id']}/attempts/{tracked['attempt']}")
            run = audit_run(workflow, run)
            if full_audit(workflow, run) and run["conclusion"] == "cancelled":
                # A cancelled audit has no replacement evidence for the open review.
                check.pop("run")
                return
        else:
            run = next((r for r in runs if token and r["event"] == "workflow_dispatch"
                        and r["display_title"] == "Visual verification " + token), None)
            if run is None:
                for candidate in runs:
                    if not full_audit(workflow, candidate):
                        continue
                    if candidate["event"] == "push":
                        # The fixing push usually predates the worker's report.
                        # Never let a stream of pending pushes hide completed evidence.
                        if (candidate["status"] != "completed" or not new_web_evidence(queue, candidate["id"])
                                or candidate["conclusion"] == "cancelled"
                                or not includes(workspace, target, candidate["head_sha"])):
                            continue
                    elif datetime.fromisoformat(candidate["created_at"]).timestamp() < check["started"]:
                        continue
                    # Only the first attempt ran the entire audit together.
                    if candidate["run_attempt"] > 1:
                        candidate = audit_run(workflow, api(f"actions/runs/{candidate['id']}/attempts/1"))
                    if candidate["conclusion"] != "cancelled":
                        run = candidate
                        break
    if not run:
        # Verification needs a new full device run. Allow for the next
        # daily build, the DST change, simulator queues and capture time.
        if workflow == GATE and time.time() - check["started"] > 30 * 3600:
            queue.pop("check")
            queue["notice"] = "No eligible CI run. Investigate the missing verification."
        return
    check["run"] = record(run)
    if run["status"] != "completed":
        return
    if workflow != GATE:
        result = run["conclusion"]
    if result == "success" and not includes(workspace, target, run["head_sha"]):
        # A concurrent push can become visible before the VM fetches it.
        fetch_objects(workspace)
        if not includes(workspace, target, run["head_sha"]):
            result = "wrong revision"
    queue["last_check"] = queue.pop("check")
    check["result"] = result
    if result != "success":
        if workflow != GATE or result in ("failure", "timed_out", "advisory"):
            enqueue(queue, run)
        queue["notice"] = f"Verification {url(check['run'])} returned {result}. Investigate it."
        return
    if len(queue["open"]) != check["count"] or not check["ready"]:
        queue["notice"] = "Verification passed. Finish the remaining investigations."
        return
    closed = {"runs": queue["open"], "check": check, "report": queue["report"], "time": time.time()}
    queue["history"].append(closed)
    if is_newer(queue, run):
        queue["latest_review"] = record(run)
    if key(run) not in queue["seen"]:
        queue["seen"].append(key(run))
    queue["open"] = []
    for field in ("notice", "session", "report", "failures", "due", "requires_devices"):
        queue.pop(field, None)


def accept_result(queue, result, checkout):
    keys = ("status", "bugs", "fixes", "open", "revision")
    if not isinstance(result, dict) or not all(isinstance(result.get(k), str) for k in keys):
        raise ValueError("Incomplete review report")
    status = result["status"]
    if status not in ("continue", "recheck", "verify") or (status == "verify" and result["open"].strip()):
        raise ValueError("Unresolved review")
    if not any(result[k].strip() for k in ("bugs", "fixes", "open")) or (status == "continue" and not result["open"].strip()):
        raise ValueError("Missing progress")
    if status != "continue":
        late = queue.get("late_release")
        if late and not any(f"{late['id']}/{late['attempt']}" in result[k] for k in ("bugs", "fixes", "open")):
            raise ValueError("Missing report for late deployment")
        revision = result["revision"]
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Invalid revision")
        git(checkout, "fetch", "--quiet", "--no-tags", "origin", "main")
        if (revision != git(checkout, "rev-parse", "HEAD") or
                not includes(checkout, revision, "origin/main") or
                any(not includes(checkout, run["sha"], revision) for run in queue["open"]) or
                (late and not includes(checkout, late["sha"], revision)) or
                git(checkout, "status", "--porcelain")):
            raise ValueError("Finish integrating and pushing the reviewed checkout")
        # A continuation or interrupted worker still owes this inspection,
        # even if another push arrives before the next batch.
        if late:
            queue.pop("late_release")
            queue["seen"].append(f"{late['id']}-{late['attempt']}")
            queue["last_device_review"] = late
        queue["check"] = {"revision": revision, "count": len(queue["open"]),
                          "ready": status == "verify", "started": time.time()}
        if late:
            queue["requires_devices"] = True
        if queue.get("earlier_web"):
            queue["last_web_review"] = [
                dict(item, benchmark_listed=True) if item.get("benchmark") else item
                for item in queue.pop("earlier_web")
            ]
    queue["report"] = result
    queue.pop("session", None)
    queue.pop("notice", None)
    queue["failures"] = 0
    queue["due"] = time.time() + 240


def review_scratch_parent():
    # The operations account's runtime mount has a size limit independent of root.
    runtime = Path("/run/user") / str(os.getuid())
    try:
        info = runtime.lstat()
        if (runtime.is_dir() and not runtime.is_symlink() and info.st_uid == os.getuid()
                and info.st_dev != Path("/").stat().st_dev):
            return runtime
    except FileNotFoundError:
        pass
    return None


def reviewer(folder, queue, workflow, workspace):
    checkout = folder / "course"
    if not checkout.exists():
        # Publish the clone only once it is complete. Preserve edits across timeouts.
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            clone = Path(temp) / "course"
            git(folder, "clone", "--quiet", "--shared", "--branch", "main", str(workspace), str(clone))
            git(clone, "remote", "set-url", "origin", f"git@github.com:{REPO}.git")
            git(clone, "config", "user.name", "Codex")
            git(clone, "config", "user.email", "codex@users.noreply.github.com")
            git(clone, "pull", "--ff-only", "origin", "main")
            clone.rename(checkout)

    link_pre_push(checkout)
    fields = ("status", "bugs", "fixes", "open", "revision")
    schema = folder / "schema.json"
    atomic(schema, json.dumps({"type": "object", "additionalProperties": False,
                              "properties": {k: {"type": "string"} for k in fields},
                              "required": fields}))
    output = folder / "result.json"
    output.unlink(missing_ok=True)
    require_reference()
    current = queue["open"][0]
    evidence = current.get("benchmark", current)
    prompt = agent_text("ops/review",
                 repo=REPO,
                 workflow=workflow,
                 runs=url(evidence) + " " + evidence["sha"],
                 guide=GUIDES[workflow],
                 report=json.dumps(queue.get('report')),
                 notice=queue.get('notice', ''),
                 last_check=json.dumps(queue.get('last_check')),
                 journal=folder / 'progress.md')
    if queue.get("earlier_web"):
        prompt += "\nAlso investigate differences in these earlier web runs, oldest first. Record each in the journal:\n"
        prompt += "\n".join(earlier_web_evidence(queue))
    if workflow == GATE:
        prompt += (
            '\nIf only fresh device captures remain after verifying web and deployment, '
            f'return recheck and begin the open field with "{DEVICE_WAIT}" '
            'so a successful web push does not repeat the same review.'
            '\nIf web checks have passed and only deployment and service health '
            'remain to be checked (possibly alongside fresh device captures), '
            f'begin the recheck open field with "{DEPLOY_WAIT}" instead. '
            'A successful job that skipped SSH and service health cannot verify deployment. '
            'List any pending device inspections after the first sentence.'
        )
    if "benchmark" in current:
        prompt += (
            f"\nThe current run is a diagnostic benchmark for blocked CI run {current['id']} "
            f"attempt {current['attempt']}. Check the revision in the benchmark title. "
            "It supplies screenshots only and cannot verify deployment."
        )
    late = queue.get("late_release")
    if late:
        prompt += (
            f"\nAlso inspect the latest previously missed deployment {url(late)} {late['sha']} "
            "independently. It finished behind a newer web review. Check every warning, "
            "failed job and changed capture under the same review rules. Keep the two "
            f"revisions separate. Include {late['id']}/{late['attempt']} and its findings in "
            "the bugs or fixes field. Record both attempts in the journal. Return continue "
            "until both inspections are done. Older evidence cannot verify newer work."
        )
    baseline = queue["history"][-1]["check"]["run"] if queue["history"] else None
    prompt += (
        "\nReview only the listed evidence. Compare the captures with "
        "the current approved references. Use the last verified review as historical "
        "context when useful: " + (url(baseline) if baseline else "none recorded") + ". "
        "Carry forward unresolved findings only if relevant to the current captures. "
        "Investigate every listed web difference even if a newer run passed. "
        "Skip unlisted attempts, and do not infer a pass for any missing captures."
    )
    log = folder / f"worker-{int(time.time())}.log"
    args = ["codex", "-a", "never", "exec", "-s", "danger-full-access"]
    if queue.get("session"):
        args += ["resume", queue["session"]]
    queue["worker_log"] = log.name
    save(folder, queue)
    with (
        tempfile.TemporaryDirectory(prefix="buildplay-visual-", dir=review_scratch_parent()) as scratch,
        log.open("w") as stream,
    ):
        prompt += (
            f"\nUse {scratch} for disposable artifact downloads, extracted captures and comparison renders. "
            "Use one large archive at a time and extract only the files needed for this batch. "
            "If scratch fills, release finished downloads and process a smaller batch. "
            "Scratch is cleared after each turn. Keep progress, artifact IDs and any unique evidence "
            "needed to resume alongside the existing progress journal."
        )
        args += ["--output-schema", str(schema), "-o", str(output), prompt]
        env = {**os.environ, "TMPDIR": scratch}
        with subprocess.Popen(args, cwd=checkout, stdin=subprocess.DEVNULL, stdout=stream,
                              stderr=subprocess.STDOUT, start_new_session=True, env=env) as proc:
            try:
                status = proc.wait(timeout=25 * 60)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                raise
    if status:
        raise subprocess.CalledProcessError(status, ["codex"])
    accept_result(queue, json.loads(output.read_text()), checkout)


def interrupted(folder, queue, reason):
    # Resume the same conversation when possible. Keep the checkout and
    # journal even if the CLI can no longer load the recorded session.
    log = folder / queue.get("worker_log", "none")
    if log.is_file():
        with log.open(errors="replace") as stream:
            session = re.search(r"(?m)^session id: ([a-f0-9-]{36})$", stream.read(4096))
        if session and reason in ("TimeoutExpired", "interrupted"):
            queue["session"] = session[1]
        else:
            queue.pop("session", None)
    failures = queue.get("failures", 0) + 1
    queue.update(failures=failures, due=time.time() + min(3600, 240 * 2**min(failures-1, 4)),
                 notice=f"Interrupted ({reason}). Resume from the journal and preserved checkout.")


def summary(root, queues):
    def stamp(t):
        return datetime.fromtimestamp(t, ET).strftime("%Y-%m-%d %H:%M %Z")

    lines = ["# BuildPlay screenshot reviews", "", "Updated " + stamp(time.time())]
    for workflow, q in queues.items():
        lines += ["", "## " + workflow, ""]
        if q.get("error"):
            lines.append("Monitor error — " + q["error"])
        if q.get("latest_success"):
            lines.append("Latest successful full audit " + url(q["latest_success"]))
        if q["open"]:
            status = "Verifying" if q.get("check") else "Reviewing" if q.get("working") else "Pending"
            lines.append(f"{status} · latest screenshot review")
            lines.append(url(q["open"][0]))
            lines.extend(earlier_web_evidence(q))
            if "benchmark" in q["open"][0]:
                lines.append("Diagnostic screenshots " + url(q["open"][0]["benchmark"]))
            if q.get("late_release"):
                lines.append("Additional deployment awaiting inspection " + url(q["late_release"]))
            if q.get("notice"):
                lines.append(q["notice"])
            check = q.get("check") or q.get("last_check")
            if check and check.get("run"):
                lines.append("Verification " + url(check["run"]) + " " + str(check.get("result") or check["run"]["result"]))
            elif q.get("check") and workflow != GATE:
                lines.append("Waiting for a complete website check on main." if workflow == SITE
                             else "Waiting for the next scheduled full audit.")
            elif q.get("check") and q.get("requires_devices"):
                lines.append("Waiting for a full device capture that includes the reviewed revision.")
            if skipped := (q.get("check") or {}).get("skipped_deployments"):
                lines.append(f"Web checks that skipped both deployment and service health · {len(skipped)}")
        else:
            lines.append("No open reviews.")
        reports = [entry for entry in q["history"] if entry["time"] > time.time() - 86400]
        for entry in reports + ([q] if q["open"] else []):
            if "time" in entry:
                lines.append("Verified " + stamp(entry["time"]) + " " + url(entry["check"]["run"]))
            for k, title in (("bugs", "Confirmed bugs"), ("fixes", "Fixes"), ("open", "Outstanding")):
                value = entry.get("report", {}).get(k)
                if value:
                    lines.append(f"- {title} — {value[:600]}")
    atomic(root / "summary.md", "\n\n".join(lines) + "\n")


def recent(api, workflow, days):
    # Earlier commits predate the release gate and have no visual job.
    since = datetime.now(ET).date() - timedelta(days=days)
    if workflow == GATE:
        since = max(since, datetime(2026, 12, 19).date())
    # GitHub limits filtered searches to 1,000 results. Split long windows.
    if days > 6 and workflow == GATE:
        runs = []
        end = datetime.now(ET).astimezone(ZoneInfo("UTC")).date()
        while end >= since:
            start = max(since, end - timedelta(days=4))
            runs.extend(window(api, workflow, start, end))
            end = start - timedelta(days=1)
        return runs
    return window(api, workflow, since)


def window(api, workflow, since, until=None):
    if until and until < since:
        return []
    page, runs = 1, []
    while True:
        batch = api(f"actions/workflows/{workflow}/runs", branch="main",
                    created=f"{since}..{until}" if until else f">={since}", per_page=100, page=page)["workflow_runs"]
        runs.extend(batch)
        if len(batch) < 100:
            return runs
        page += 1


def release_runs(runs):
    # Dispatch resolves main again. The workflow title carries the captured revision.
    for run in runs:
        match = re.fullmatch(r"(?:VM|Daily) screenshots ([0-9a-f]{40})", run["display_title"])
        if run["event"] == "workflow_dispatch" and match:
            yield dict(run, head_sha=match[1], post_release=True)


def discover_benchmark(queue, candidates, audits):
    # A failed WebKit gate cannot produce post-release peers. Only attach
    # diagnostic evidence to a reviewed push waiting for more screenshots.
    check = queue.get("check")
    if not check or check["ready"] or check.get("run") or not queue["open"]:
        return
    blocked = queue["open"][0]
    latest = next((r for r in candidates if r["event"] == "push"
                   and r["status"] == "completed" and r["conclusion"] != "cancelled"), None)
    if (not latest or latest["conclusion"] not in ("failure", "timed_out")
            or run_order(record(latest)) != run_order(blocked) or latest["head_sha"] != blocked["sha"]):
        return
    # The dispatch ref can have advanced. Match the requested checkout in
    # the title, never the workflow's head_sha. Keep the CI watermark intact.
    title = "Screenshot benchmark " + blocked["sha"]
    previous = blocked.get("benchmark", blocked)
    for run in audits:
        if (run["event"] != "workflow_dispatch" or run["display_title"] != title
                or run["id"] <= previous["id"] or run["run_attempt"] != 1
                or run["status"] != "completed" or run["conclusion"] == "cancelled"):
            continue
        benchmark = record(dict(run, head_sha=blocked["sha"]))
        queue["open"][0] = dict(blocked, benchmark=benchmark)
        queue["last_check"] = queue.pop("check")
        queue["last_check"]["result"] = "matching diagnostic screenshots available for review"
        queue["due"] = 0
        return


def intervening_pushes(queue, runs):
    # During long reviews multiple runs can finish between polls. Inspect
    # intervening pushes in order before normal discovery handles the latest.
    finished = [r for r in runs if r["event"] == "push" and r["status"] == "completed"
                and r["conclusion"] != "cancelled"]
    # On first use, leave historical runs alone but retain the latest for
    # retry if its jobs cannot be read before the next push completes.
    if "last_web_push" not in queue:
        queue["last_web_push"], queue["last_web_attempt"] = (
            run_order(record(finished[1])) if len(finished) > 1 else (0, 0))
    # A rerun keeps the push ID. Its job lookup can fail even if the
    # preceding attempt was already discovered successfully.
    previous = queue["last_web_push"], queue.get("last_web_attempt", 1)
    if not finished:
        return previous, []
    intervening = [run for run in reversed(finished[1:]) if run_order(record(run)) > previous]
    return max(run_order(record(finished[0])), previous), intervening


def gate_verification(queue, pushes, devices):
    # A clean web gate can verify a web-only repair immediately. Native
    # findings still require the full device matrix.
    check = queue.get("check")
    if not check or queue.get("requires_devices") or not queue["open"]:
        return devices
    current = queue["open"][0]
    if current.get("event") != "push" or queue.get("late_release"):
        return devices
    completed = [r for r in pushes if r["event"] == "push" and r["status"] == "completed"
                 and r["conclusion"] != "cancelled" and key(r) not in check.get("skipped_deployments", ())
                 and new_web_evidence(queue, r["id"], r["run_attempt"])]
    # A diagnostic can leave native work pending on a web review. Skip
    # redundant green pushes only for this explicit recheck. Keep failed
    # CI visible, and gate_evidence still inspects green runs for advisories.
    report = queue.get("report") or {}
    if not check["ready"] and report.get("open", "").startswith(DEVICE_WAIT):
        completed = [r for r in completed if r["conclusion"] != "success"]
    if completed and check["ready"] and completed[0]["run_attempt"] > 1:
        # A partial web rerun cannot certify the repair or hide a full capture.
        return devices
    return completed + devices


def tick(workspace, state, api, *, poll_only=False):
    root = state / "reviews"
    queues, ready = {}, []
    fetch_objects(workspace)
    for workflow in GUIDES:
        folder = root / workflow.removesuffix(".yml")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "queue.json"
        q = json.loads(path.read_text()) if path.exists() else {"open": [], "seen": [], "history": []}
        queues[workflow] = q
        coalesce(q)
        if q.pop("working", False):
            interrupted(folder, q, "interrupted")
        try:
            runs = sorted((audit_run(workflow, r) for r in recent(api, workflow, 1)),
                          key=lambda r: r["id"], reverse=True)
            audits, pushes = [], runs
            latest_push, intervening = intervening_pushes(q, pushes) if workflow in (SITE, GATE) else (None, [])
            if workflow == GATE:
                audits = sorted(recent(api, RELEASE, 2), key=lambda r: r["id"], reverse=True)
                runs = gate_evidence(q, pushes, list(release_runs(audits)), workspace, api, intervening)
            else:
                for run in intervening:
                    discover(q, workflow, [run], api)
            discover(q, workflow, runs, api)
            if latest_push is not None:
                q["last_web_push"], q["last_web_attempt"] = latest_push
            verifying = q.get("check")
            evidence = gate_verification(q, pushes, runs) if workflow == GATE else runs
            verify(q, workflow, evidence, workspace, api)
            if verifying and not q.get("check"):
                discover(q, workflow, runs, api)
            if workflow == GATE:
                discover_benchmark(q, pushes, audits)
            q.pop("error", None)
            if q["open"] and not q.get("check") and q.get("due", 0) <= time.time():
                ready.append(workflow)
        except (subprocess.SubprocessError, ValueError, OSError, KeyError, TypeError) as exc:
            q["error"] = type(exc).__name__
            print(workflow, "poll failed", q["error"], flush=True)
        save(folder, q)
    summary(root, queues)
    if not ready or poll_only:
        return
    # Fair rotation between the two audits and production gates, one worker
    # at a time under the existing cron lock. Never hold a worker for CI.
    workflow = min(ready, key=lambda w: queues[w].get("last_work", 0))
    folder = root / workflow.removesuffix(".yml")
    q = queues[workflow]
    q.update(working=True, last_work=time.time())
    save(folder, q)
    summary(root, queues)
    print("Reviewing", workflow, len(q["open"]), "attempts", flush=True)
    try:
        reviewer(folder, q, workflow, workspace)
    except (subprocess.SubprocessError, ValueError, OSError, KeyError) as exc:
        interrupted(folder, q, type(exc).__name__)
    finally:
        q.pop("working", None)
        save(folder, q)
        summary(root, queues)
