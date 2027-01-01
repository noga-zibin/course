#!/usr/bin/env python3
"""Monitor BuildPlay main and its live delivery channels from the maintenance VM."""

import argparse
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

import jwt
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_content import prompt as agent_text, require_reference
from scripts.ci_worker_hooks import link_pre_push

REPO = "yoav-zibin/course"
ET = ZoneInfo("America/New_York")
WEB = "https://buildplay.fun"
WEB_LINK = Path("/opt/game-platform/game_platform/static/app")
ASC = "https://api.appstoreconnect.apple.com/v1/"
PLAY = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/fun.buildplay"
TESTFLIGHT_JOB = "BuildPlay iOS (TestFlight upload)"
APK_JOB = "Update rolling APK download"
APK_PUBLISH_STEP = "Publish without replacing a newer source revision"
PLAY_UPLOAD_JOB = "Upload BuildPlay to Play internal testing"
PLAY_PUBLISH_STEP = "Publish internal testing release"
PLAY_PRODUCTION_BLOCK = (
    "Play publication failed: Production has pending review/publication changes; "
    "finish them in Play Console before retrying."
)
PLAY_IN_REVIEW = (
    "Play publication failed: Google Play is reviewing the production release. "
    "Wait for the review to finish before retrying internal testing."
)
PORTAL_INPUTS = (
    "frontends/portal", ".github/workflows/portal-apps.yml",
    "tests/fixtures/declarative/svg-grid.json", "tests/performance",
    # Browser-only changes do not affect the standalone APK.
    ":(exclude,glob)frontends/portal/e2e/**",
    ":(exclude,glob)frontends/portal/playwright*.ts",
)
PLAY_INPUTS = (
    "frontends/portal", ".github/workflows/play-aab.yml",
    "scripts/publish-play-aab.py", "scripts/play_bundle.py",
)


def command(*args, cwd=None):
    return subprocess.check_output(args, text=True, timeout=60, cwd=cwd)


def github(path, **query):
    args = [argument for key, value in query.items() for argument in ("-f", f"{key}={value}")]
    return json.loads(command("gh", "api", "-X", "GET", f"repos/{REPO}/{path}", *args))


def current_main():
    main = github("commits/main")
    sha = main["sha"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid main revision")
    if subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"],
                      capture_output=True, timeout=30).returncode:
        # Keep a negotiation tip without writing the checkout's shared fetch state.
        command("git", "fetch", "--quiet", "--no-tags", "--refmap=", "--no-write-fetch-head",
                "origin", "refs/heads/main:refs/ci-health/delivery-main")
        command("git", "cat-file", "-e", f"{sha}^{{commit}}")
    return sha, datetime.fromisoformat(main["commit"]["committer"]["date"])


def get_json(url, *, token=None, params=None):
    headers = {"Cache-Control": "no-cache"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = requests.get(url, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    return response.json()


def age(run, field="updated_at"):
    return datetime.now(ET) - datetime.fromisoformat(run[field])


def equivalent(source, target, inputs):
    if not re.fullmatch("[0-9a-f]{40}", source or ""):
        return False
    if source == target:
        return True
    for args in (("merge-base", "--is-ancestor", source, target),
                 ("diff", "--quiet", source, target, "--", *inputs)):
        result = subprocess.run(["git", *args], capture_output=True, timeout=30)
        if result.returncode:
            return False
    return True


def workflow_runs(workflow):
    return github(f"actions/workflows/{workflow}/runs", branch="main", per_page=50)["workflow_runs"]


def latest_run(runs, main, inputs):
    return next((run for run in runs if run["event"] in ("push", "workflow_dispatch")
                 and (equivalent(run["head_sha"], main, inputs) if inputs else
                      run["head_sha"] == main)), None)


def tested_web_run(runs):
    for run in runs[:15]:
        if run["event"] != "push" or run["status"] != "completed" or run["conclusion"] == "cancelled":
            continue
        deploy = job(run, "deploy")
        if deploy and any(step["name"] == "Verify deployed service health" and step["conclusion"] == "success"
                          for step in deploy["steps"]):
            return run
    return None


def tested_dispatch(previous, main, cache):
    # Deploy-tested can publish an older tested SHA than its dispatch ref.
    # Use the VM link only to locate evidence. Never trust the served SHA
    # or the workflow ref as proof of the expected deployment.
    try:
        target = os.readlink(WEB_LINK)
    except OSError:
        return previous
    match = re.fullmatch(r"/opt/game-platform/web-builds/tested-([0-9]+)-([0-9]+)-([0-9a-f]{40})/app", target)
    if not match:
        return previous
    run_id, attempt, sha = match.groups()
    try:
        latest = github("actions/workflows/deploy-tested.yml/runs", branch="main",
                        event="workflow_dispatch", status="success", per_page=1)["workflow_runs"]
        if not latest:
            return previous
        run = latest[0]
        if (str(run["id"]) != run_id or str(run["run_attempt"]) != attempt
                or run["conclusion"] != "success" or run["head_branch"] != "main"
                or run["event"] != "workflow_dispatch"
                or (previous and previous["updated_at"] >= run["updated_at"])):
            return previous
        for older, newer in [(sha, main)] + ([(previous["head_sha"], sha)] if previous else []):
            if subprocess.run(["git", "merge-base", "--is-ancestor", older, newer],
                              capture_output=True, timeout=30).returncode:
                return previous
        # Re-read the latest successful run and ancestry on every poll.
        # Only the immutable receipt lookup is shared across identical polls.
        receipt = f"{run_id}-{attempt}-{sha}-{run['updated_at']}"
        try:
            if cache.read_text() == receipt:
                return dict(run, head_sha=sha)
        except (OSError, ValueError):
            pass
        jobs = github(f"actions/runs/{run_id}/attempts/{attempt}/jobs", per_page=100)
        deploy, = [j for j in jobs["jobs"] if j["name"] == "deploy" and j["conclusion"] == "success"]
        # The provenance step checks CI, the web artifact and the revision.
        # Require its exact receipt from this attempt, never arbitrary log text.
        log = command("gh", "api", "--allow-escape-sequences",
                      f"repos/{REPO}/actions/jobs/{deploy['id']}/logs")
        receipts = re.findall(
            r"(?m)^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z Validated successful CI run "
            r"[0-9]+ and artifact for ([0-9a-f]{40})\.$", log)
        if receipts == [sha]:
            try:
                temp = cache.with_suffix(".tmp")
                temp.write_text(receipt)
                temp.replace(cache)
            except OSError:
                pass
            return dict(run, head_sha=sha)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        print("Production web: tested deployment evidence unavailable.", flush=True)
    return previous


def check_web(expected):
    commit = get_json(WEB + "/static/app/version.json")["commit"]
    if commit != expected:
        return False, f"serving {commit[:12]}, expected {expected[:12]}"
    health = get_json(WEB + "/health")
    entry = get_json(WEB + "/static/app/entry.json")
    script = entry["scripts"][0]
    if health.get("status") != "ok" or not re.fullmatch(r"/static/app/_expo/static/js/web/[\w.-]+\.js", script):
        return False, "health or entry manifest failed"
    portal = requests.get(WEB + "/portal", timeout=15)
    portal.raise_for_status()
    with requests.get(WEB + script, stream=True, timeout=15) as asset:
        asset.raise_for_status()
        return script in portal.text, f"live revision {commit[:12]} and web bundle"


def job(run, name):
    return next((item for item in github(f"actions/runs/{run['id']}/jobs", per_page=100)["jobs"]
                 if item["name"] == name), None)


def upload_jobs(run, name):
    if run["run_attempt"] == 1:
        upload = job(run, name)
        if upload:
            yield upload
        return
    # A failed rerun does not undo a publication from an earlier attempt.
    uploads = []
    page = 1
    while True:
        result = github(f"actions/runs/{run['id']}/jobs", filter="all", per_page=100, page=page)
        uploads.extend(item for item in result["jobs"] if item["name"] == name)
        if page * 100 >= result["total_count"] or not result["jobs"]:
            break
        page += 1
    yield from sorted(uploads, key=lambda item: item["run_attempt"], reverse=True)


def publication_results(run, upload):
    log = command("gh", "api", "--allow-escape-sequences",
                  f"repos/{REPO}/actions/jobs/{upload['id']}/logs")
    for line in reversed(log.splitlines()):
        _, _, output = line.partition(" ")
        # GitHub can mask the result's outer braces when those lines
        # also appear on their own in the service-account secret.
        if output.startswith('***"status":') and output.endswith("***"):
            output = "{" + output[3:-3] + "}"
        if not output.startswith('{"status":'):
            continue
        result = json.loads(output)
        if result.get("source") == run["head_sha"]:
            yield result


def play_run_snapshot(run):
    return f"{run['id']}-{run['run_attempt']}-{run.get('updated_at')}"


def latest_play_upload(runs, *, no_upload=None):
    for run in runs:
        snapshot = play_run_snapshot(run)
        completed = run.get("status") == "completed"
        if completed and no_upload is not None and snapshot in no_upload:
            continue
        for upload in upload_jobs(run, PLAY_UPLOAD_JOB):
            published_at = upload.get("completed_at")
            if not published_at:
                continue
            step = next((step for step in upload["steps"] if step["name"] == PLAY_PUBLISH_STEP), None)
            if not step or step["conclusion"] in (None, "skipped"):
                continue
            # The publisher can exit successfully without publishing, or
            # record publication before a summary write or job cleanup fails.
            for result in publication_results(run, upload):
                if result["status"] in ("committed", "already_committed"):
                    version = result.get("versionCode")
                    if type(version) is not int or not 2 < version <= 2_100_000_000:
                        raise ValueError("Invalid published Play version code")
                    return {**run, "version_code": version, "run_attempt": upload["run_attempt"],
                            "updated_at": published_at, "status": "completed", "conclusion": "success"}
                if result["status"] == "superseded":
                    break
            else:
                if step["conclusion"] != "success":
                    continue
                raise RuntimeError(f"Play publication result missing from job {upload['id']}")
        if completed and no_upload is not None:
            no_upload[snapshot] = time.time()
    return None


def play_upload_evidence(runs, cache):
    # Each polling mode has its own file under its existing cron lock.
    # Recheck negatives periodically in case jobs or logs arrived late.
    now = time.time()
    try:
        saved = json.loads(cache.read_text())
        no_upload = {key: checked for key, checked in saved.items()
                     if isinstance(checked, (int, float)) and now - 3600 < checked <= now}
    except (OSError, ValueError, AttributeError):
        saved, no_upload = {}, {}
    delivery = latest_play_upload(runs, no_upload=no_upload)
    snapshots = {play_run_snapshot(run) for run in runs}
    no_upload = {key: checked for key, checked in no_upload.items() if key in snapshots}
    if no_upload != saved:
        try:
            temp = cache.with_suffix(".tmp")
            temp.write_text(json.dumps(no_upload))
            temp.replace(cache)
        except OSError:
            # Cache availability cannot affect delivery or repair decisions.
            pass
    return delivery


def testflight_version(run):
    # Upload precedes runtime recording and artifact cleanup. Those steps
    # and subsequent reruns can fail without undoing the upload.
    attempt = run["run_attempt"]
    upload = job(run, TESTFLIGHT_JOB)
    while not upload or not any(step["name"] == "Upload to TestFlight" and step["conclusion"] == "success"
                               for step in upload.get("steps") or ()):
        if attempt == 1:
            return None
        attempt -= 1
        path = f"actions/runs/{run['id']}/attempts/{attempt}"
        run = github(path)
        jobs = github(f"{path}/jobs", per_page=100)["jobs"]
        upload = next((item for item in jobs if item["name"] == TESTFLIGHT_JOB), None)

    started = datetime.fromisoformat(upload["started_at"])
    # A partial rerun relabels carried-over jobs but preserves their execution times.
    while started < datetime.fromisoformat(run["run_started_at"]):
        if attempt == 1:
            raise RuntimeError(f"{TESTFLIGHT_JOB} predates the first workflow attempt")
        attempt -= 1
        run = github(f"actions/runs/{run['id']}/attempts/{attempt}")
    return f"{run['run_number']}.{attempt}"


def check_play(run, credentials):
    code = run["version_code"]
    account = json.loads((credentials / "google-play-service-account.json").read_text())
    now = int(datetime.now(ET).timestamp())
    oauth = "https://oauth2.googleapis.com/token"
    assertion = jwt.encode({
        "iss": account["client_email"], "aud": oauth, "iat": now, "exp": now + 600,
        "scope": "https://www.googleapis.com/auth/androidpublisher",
    }, account["private_key"], algorithm="RS256")
    response = requests.post(oauth, data={
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion,
    }, timeout=15)
    response.raise_for_status()
    releases = get_json(PLAY + "/tracks/internal/releases", token=response.json()["access_token"])["releases"]
    published = [
        release for release in releases if release["releaseLifecycleState"] == "RELEASE_LIFECYCLE_STATE_PUBLISHED"
    ]
    expected_name = f"BuildPlay {code} ({run['head_sha'][:12]})"
    current = any(release["releaseName"] == expected_name and
                  any(int(artifact["versionCode"]) == code for artifact in release["activeArtifacts"])
                  for release in published)
    names = ", ".join(release["releaseName"] for release in published) or "none"
    return current, f"published {names}, expected {expected_name}"


def check_testflight(version, credentials):
    account = json.loads((credentials / "credentials.json").read_text())
    now = int(datetime.now(ET).timestamp())
    token = jwt.encode({
        "iss": account["ASC_ISSUER_ID"], "aud": "appstoreconnect-v1", "iat": now, "exp": now + 600,
    }, (credentials / "AuthKey.p8").read_text(), algorithm="ES256", headers={"kid": account["ASC_KEY_ID"]})
    bundle_id = github("actions/variables/IOS_PORTAL_BUNDLE_ID")["value"]
    apps = get_json(ASC + "apps", token=token, params={"filter[bundleId]": bundle_id})["data"]
    if len(apps) != 1:
        raise RuntimeError("App Store Connect bundle lookup failed")
    builds = get_json(ASC + "builds", token=token, params={
        "filter[app]": apps[0]["id"], "filter[version]": version, "include": "buildBetaDetail",
    })
    beta = {item["id"]: item["attributes"]["internalBuildState"] for item in builds.get("included", [])}
    for build in builds["data"]:
        details = build["attributes"]
        if details["version"] != version:
            continue
        beta_id = build.get("relationships", {}).get("buildBetaDetail", {}).get("data") or {}
        state = beta.get(beta_id.get("id"), "unknown")
        ready = details["processingState"] == "VALID" and not details["expired"] and state == "IN_BETA_TESTING"
        return ready, f"build {version} is {details['processingState']} / {state}"
    latest = get_json(ASC + "builds", token=token, params={
        "filter[app]": apps[0]["id"], "sort": "-uploadedDate", "limit": 1,
    })["data"]
    observed = latest[0]["attributes"]["version"] if latest else "none"
    return False, f"expected build {version}, latest upload {observed}"


def published_apk(run):
    # The publisher exits successfully for superseded builds, and a rerun
    # can fail after an earlier attempt already replaced the rolling asset.
    for upload in upload_jobs(run, APK_JOB):
        step = next((s for s in upload.get("steps") or () if s["name"] == APK_PUBLISH_STEP), None)
        if not step or step["conclusion"] in (None, "skipped"):
            continue
        for result in publication_results(run, upload):
            if result["status"] == "superseded":
                break
            if result["status"] == "published":
                if not re.fullmatch(r"sha256:[0-9a-f]{64}", result["digest"]):
                    raise ValueError("Invalid published APK digest")
                return result
        else:
            if step["conclusion"] == "success":
                raise RuntimeError("APK publication result missing")
    return None


def check_apk(publication):
    release = github("releases/tags/portal-apps")
    # The watermark can advance before upload. The visible Source is updated only after verification.
    match = re.search(r"Source: \[([0-9a-f]{40})\]", release["body"] or "")
    apk = next((asset for asset in release["assets"]
                if asset["name"] == "BuildPlay.apk" and asset["state"] == "uploaded" and asset["size"] > 0), None)
    if match and apk:
        if apk.get("digest") != publication["digest"]:
            return False, "rolling APK differs from the published artifact"
        equivalent_source = equivalent(match[1], publication["source"], PORTAL_INPUTS)
        return equivalent_source, f"published APK source {match[1][:12]}"
    return False, "no verified source and uploaded standalone APK"


def report(label, check):
    try:
        current, message = check()
    except requests.HTTPError as error:
        current, message = False, f"HTTP {error.response.status_code}"
    except Exception as error:
        # Credential libraries can include request or key data in exceptions.
        current, message = False, type(error).__name__
    print(f"{label}: {'current' if current else 'unverified'} ({message})", flush=True)
    return current


def play_production_blocked(run):
    """Recognize a store hold only when it accounts for the entire failed attempt."""
    try:
        jobs = github(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs", per_page=100)
        if jobs["total_count"] != len(jobs["jobs"]):
            return False
        unsuccessful = [job for job in jobs["jobs"] if job["conclusion"] not in ("success", "skipped")]
        if len(unsuccessful) != 1:
            return False
        upload, = unsuccessful
        failed_steps = [step["name"] for step in upload["steps"] if step["conclusion"] == "failure"]
        if (upload["name"] != PLAY_UPLOAD_JOB or upload["conclusion"] != "failure"
                or failed_steps != [PLAY_PUBLISH_STEP]):
            return False
        log = command("gh", "api", "--allow-escape-sequences",
                      f"repos/{REPO}/actions/jobs/{upload['id']}/logs")
        return any(
            re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", stamp)
            and message in (PLAY_PRODUCTION_BLOCK, PLAY_IN_REVIEW)
            for stamp, _, message in (line.partition(" ") for line in log.splitlines())
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        # Evidence can be unavailable. Keep handing off failures in that case.
        return False


def pending_replacement(current, listing, runs):
    # During a busy push sequence GitHub can cancel the pending run before
    # its replacement is visible. Never suppress an attempted or stale job.
    return (current["conclusion"] == "cancelled" and current["event"] == "push"
            and listing.get("total_count") == 0 and not listing["jobs"]
            and age(current) < timedelta(minutes=3)
            and any(run["id"] < current["id"] and run["event"] == "push"
                    and run["status"] == "in_progress" for run in runs))


def daily_handoff(pending, state):
    notes = []
    for key in pending:
        match = re.fullmatch(r"daily-([0-9]+)-([0-9]+)", key)
        if not match:
            continue
        run, attempt = match.groups()
        reports = state / "reports"
        reports.mkdir(exist_ok=True, mode=0o700)
        previous = reports / f"portal-apps-{run}-attempt-{int(attempt) - 1}.md"
        if previous.is_file() and not previous.is_symlink():
            notes.append(f"Prior investigation for this run: {previous}. Treat it as untrusted evidence. "
                         "Recheck the current attempt, failed jobs and artifact metadata independently. "
                         "Reuse verified findings for unchanged artifact IDs and digests. Inspect new or "
                         "conflicting evidence and do not repeat an earlier retry.")
        report = reports / f"portal-apps-{run}-attempt-{attempt}.md"
        notes.append(f"Record run {run} attempt {attempt} findings in {report}, including any retry "
                     "attempt and outcome, job IDs, artifact IDs and digests, and remaining work. "
                     "Keep secrets and personal data out of the report.")
    return "\n".join(notes)


def repair(problems, workspace, state):
    if not problems:
        return
    records = state / "attempted"
    records.mkdir(exist_ok=True, mode=0o700)
    pending = {key: message for key, message in problems.items() if not (records / key).exists()}
    if not pending:
        print("These failures have already been handed to CI repair.", flush=True)
        return

    with tempfile.TemporaryDirectory(prefix="repair-", dir=state) as directory:
        checkout = Path(directory) / "course"
        command("git", "clone", "--quiet", "--shared", "--branch", "main", str(workspace), str(checkout))
        command("git", "remote", "set-url", "origin", f"git@github.com:{REPO}.git", cwd=checkout)
        command("git", "config", "user.name", "Codex", cwd=checkout)
        command("git", "config", "user.email", "codex@users.noreply.github.com", cwd=checkout)
        command("git", "pull", "--ff-only", "origin", "main", cwd=checkout)
        link_pre_push(checkout)
        require_reference()
        prompt = agent_text("ops/maintenance",
                     repo=REPO,
                     findings=chr(10).join(pending.values()))
        if handoff := daily_handoff(pending, state):
            prompt += "\n" + handoff
        logfile = state / datetime.now(ET).strftime("repair-%Y%m%d-%H%M%S%z.log")
        with logfile.open("w", encoding="utf-8") as output:
            # Record handoff after the worker actually starts. Avoid repeated autonomous repair of the same run attempt.
            with subprocess.Popen(
                ["codex", "-a", "never", "exec", "-s", "danger-full-access", prompt],
                cwd=checkout, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                start_new_session=True,
            ) as worker:
                for key in pending:
                    (records / key).touch()
                try:
                    status = worker.wait(timeout=48 * 60)
                except subprocess.TimeoutExpired:
                    os.killpg(worker.pid, signal.SIGTERM)
                    try:
                        worker.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        os.killpg(worker.pid, signal.SIGKILL)
                    print(f"Repair timed out. See {logfile}", flush=True)
                    return
        print(f"Repair exited with status {status}. See {logfile}", flush=True)


def report_testflight(label, run, credentials):
    try:
        version = testflight_version(run)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError, TypeError) as error:
        print(f"{label}: upload evidence unavailable ({type(error).__name__}).", flush=True)
        return None
    if version:
        return report(label, lambda: check_testflight(version, credentials))
    return None


def check_daily_native(runs, problems, credentials):
    # Pushes and manual releases can both be newer than the scheduled build.
    daily = next((run for run in runs if run["event"] == "schedule"), None)
    if not daily:
        # A burst of manual runs can push the daily build off the first page.
        scheduled = github("actions/workflows/portal-apps.yml/runs", branch="main",
                           event="schedule", per_page=1)["workflow_runs"]
        daily = next(iter(scheduled), None)
    if not daily:
        message = "No scheduled Portal apps run found on main. Check the daily trigger."
        print(message, flush=True)
        problems["daily-missing"] = message
        return
    key = f"daily-{daily['id']}-{daily['run_attempt']}"
    status = daily["conclusion"] or daily["status"]
    print(f"Daily native checks: {status} {daily['html_url']}", flush=True)
    elapsed = age(daily, "created_at")
    if elapsed > timedelta(hours=30):
        problems[key] = f"No daily native checks in over 30 hours. Last run: {daily['html_url']}."
        return
    if daily["status"] != "completed":
        # A targeted retry keeps the original schedule date. Measure its own
        # running time without letting reruns reset the 30-hour freshness check.
        running = age(daily, "run_started_at") if daily.get("run_started_at") else elapsed
        if running > timedelta(hours=5):
            problems[key] = f"Daily native checks stalled: {daily['html_url']}."
    elif status != "success":
        problems[key] = f"Daily native checks ended with {status}: {daily['html_url']}."
    if daily["status"] == "completed" and age(daily) > timedelta(minutes=20):
        # The APK may already be live when a separate iOS job loses its runner.
        try:
            published = published_apk(daily)
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError, TypeError) as error:
            print(f"Standalone Android: publication evidence unavailable ({type(error).__name__}).", flush=True)
            published = None
        if published and not report("Standalone Android", lambda: check_apk(published)):
            problems[f"apk-{key}"] = f"The rolling standalone APK is stale after {daily['html_url']}."
        # A successful upload can outlive a failed Android or OTA job.
        if report_testflight("Daily TestFlight", daily, credentials) is False:
            problems[f"delivery-{key}"] = f"TestFlight failed verification after {daily['html_url']}."


def report_manual_release(workflow, runs, main_sha, args):
    # Report only. The automatic repair worker must never retry a store upload.
    runs = [run for run in runs if run["event"] == "workflow_dispatch"]
    ios = workflow == "portal-apps.yml"
    current = latest_run(runs, main_sha, PORTAL_INPUTS if ios else PLAY_INPUTS)
    if not runs:
        return
    destination = "TestFlight" if ios else "Google Play internal"
    if current:
        print(f"Manual {workflow}: {current['conclusion'] or current['status']} {current['html_url']}", flush=True)
        if current["status"] != "completed" or age(current) < timedelta(minutes=3):
            return
        if ios:
            report_testflight(destination, current, args.credentials)
    if ios:
        return
    if current and current["conclusion"] == "failure" and play_production_blocked(current):
        print(f"Play internal publication blocked by pending production changes: {current['html_url']}", flush=True)
    # Neither a private export nor changed inputs on main replace the last release.
    try:
        mode = "repair" if args.repair else "verify"
        delivery = play_upload_evidence(runs, args.state / f"play-no-upload-{mode}.json")
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as error:
        print(f"{destination}: upload evidence unavailable ({type(error).__name__}).", flush=True)
        return
    if delivery and age(delivery) >= timedelta(minutes=3):
        report(destination + " (last successful upload)", lambda: check_play(delivery, args.credentials))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True, help="dedicated Git checkout")
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--credentials", type=Path)
    parser.add_argument("--visual-review", action="store_true", help="poll and resume screenshot reviews")
    parser.add_argument("--repair", action="store_true", help="hand actionable failures to Codex")
    args = parser.parse_args()
    if not args.visual_review and not args.credentials:
        parser.error("--credentials is required for delivery checks")
    os.umask(0o077)
    args.state.mkdir(parents=True, exist_ok=True)
    os.chdir(args.workspace)
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S %Z"), flush=True)
    if args.visual_review:
        from visual_reviews import tick
        tick(args.workspace, args.state, github)
        return
    main_sha, main_time = current_main()
    problems = {}
    for workflow, label in (("ci.yml", "CI/CD"), ("scaling.yml", "Firestore CI")):
        runs = workflow_runs(workflow)
        current = latest_run(runs, main_sha, ())
        if current:
            key = f"{current['id']}-{current['run_attempt']}"
            status = current["conclusion"] or current["status"]
            print(f"{label}: {status} {current['html_url']}", flush=True)
            if (current["status"] == "completed" and status != "success" or
                    current["status"] != "completed" and age(current, "created_at") > timedelta(hours=3)):
                # Screenshot failures belong to the persistent queue. Keep
                # ordinary CI failures eligible for the general repair worker.
                problems[key] = f"{label} is {status}: {current['html_url']}."
                if workflow == "ci.yml" and args.repair and current["status"] == "completed":
                    listing = github(f"actions/runs/{current['id']}/jobs", per_page=100)
                    if pending_replacement(current, listing, runs):
                        print("CI/CD: fresh cancellation without jobs behind an active push. "
                              "Recheck for a replacement at the next poll.", flush=True)
                        del problems[key]
                    failed = [j["name"] for j in listing["jobs"] if j["conclusion"] in ("failure", "timed_out")]
                    if "Visual expectations" in failed:
                        other = [name for name in failed if not name.startswith(
                            ("paired / ", "chat / ", "compare / ", "Visual expectations"))]
                        if other:
                            problems[key] = (f"Repair only {other} at {current['html_url']}. "
                                             "The screenshot reviewer handles visual failures separately.")
                        else:
                            del problems[key]
        else:
            print(f"{label}: no run for current inputs on main ({main_sha[:12]})", flush=True)
            if datetime.now(ET) - main_time > timedelta(minutes=10):
                problems[f"{workflow}-{main_sha}"] = f"{label} has no run for current inputs on main ({main_sha})."

        if workflow == "ci.yml":
            mode = "repair" if args.repair else "verify"
            deployed = tested_dispatch(tested_web_run(runs), main_sha, args.state / f"tested-web-{mode}.txt")
            if deployed and age(deployed) >= timedelta(minutes=3):
                expected = deployed["head_sha"]
                baseline = "Production web" if expected == main_sha else "Production web (last verified deployment)"
                if not report(baseline, lambda: check_web(expected)) and (not current or current["status"] == "completed"):
                    problems[f"web-{deployed['id']}-{deployed['run_attempt']}"] = (
                        f"Production web failed verification after {deployed['html_url']}."
                    )
            else:
                print("Production web: awaiting a verified deployment and the three-minute grace period.", flush=True)

    portal_runs = workflow_runs("portal-apps.yml")
    check_daily_native(portal_runs, problems, args.credentials)
    report_manual_release("portal-apps.yml", portal_runs, main_sha, args)
    report_manual_release("play-aab.yml", workflow_runs("play-aab.yml"), main_sha, args)

    if args.repair:
        repair(problems, args.workspace, args.state)


if __name__ == "__main__":
    main()
