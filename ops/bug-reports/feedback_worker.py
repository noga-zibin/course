#!/usr/bin/env python3
"""Dispatch feedback, persist structured decisions, deliver mail, and audit handling."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, wait
import fcntl
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid
import threading
import time
from typing import Any
import urllib.error
import urllib.parse

import feedback_agent as agent
import feedback_queue as queue
import review
from agent_content import REFERENCE
from build_policy import contains_question, proposal_bytes
from game_builder_codex import CodexSessionLost


NEW_YORK = ZoneInfo("America/New_York")
FEEDBACK_MESSAGE_LIMIT = 4000
BUILD_POLL_ACTIVITY_INTERVAL = 60
AUDIT_RUN_LIMIT = 5
AUDIT_EVENT_LIMIT = 64


def approval_requested_at(row):
    return row.get("approval_requested_at") or row["updated_at"]


def has_decision(row):
    decision = row.get("authorization") or {}
    requested = row.get("approval_requested_at")
    return bool(decision and (not requested or
        datetime.fromisoformat(decision["decided_at"]) >= datetime.fromisoformat(requested)))


def auto_approves(row):
    consistent, reporter = review.reporter_identity(row)
    return (row.get("automatic") is True and row.get("trusted_reporter") is True
            and consistent and reporter is not None and row["user"].get("is_guest") is False)


# The service holds feedback-serve.lock. Serialize just the check and write
# across its review threads, including retries of already prepared results.
approval_lock = threading.Lock()


def same_proposal(left, right):
    """Compare review questions, never grant authority from another report."""
    if left["id"] == right["id"] or has_decision(right):
        return False
    # Independent game edits and waiting builds each have a separate continuation.
    if any(row.get("game_approval") or row.get("resume_game") for row in (left, right)):
        return False
    if left.get("game_id") != right.get("game_id"):
        return False
    a, b = (row.get("platform_proposal") or {} for row in (left, right))
    if (a.get("kind"), a.get("major")) != (b.get("kind"), b.get("major")):
        return False

    def wording(row, proposal):
        question = row.get("approval_question", "").strip()
        summary = proposal.get("summary", "")
        text = summary if summary.startswith(question) else question + " " + summary
        return " ".join(text.casefold().split()).strip(" .?!")

    first, second = wording(left, a), wording(right, b)
    if not first or not second:
        return False
    if first == second:
        return bool(a) or (len(first.split()) >= 5 and left.get("text") == right.get("text"))
    if not (left.get("automatic") and right.get("automatic") and a.get("kind") == "bug"):
        return False
    # Old clients can describe a single public-read outage in different ways
    # depending on which resource failed first.
    def failure(text):
        if (re.search(r"\b(?:504s?|gateway timeouts?)\b", text)
                and re.search(r"\b(?:cover|covers|carousel|carousels|locales)\b", text)
                and re.search(r"\b(?:android|public reads?|public-read)\b", text)):
            return "public-read timeout"
        if ("script error" in text and ("0:0" in text or re.search(
                r"\b(?:no|without|missing)\b.{0,30}\b(?:stack|location)\b", text))):
            return "opaque script error"
        return None

    if family := failure(first):
        return family == failure(second)
    # Allow independently phrased descriptions of the same automatic failure.
    # Distinct error codes, source positions and routes must stay separate.
    def terms(text):
        return set(re.findall(r"/[\w./-]+|\d+(?::\d+)?|\w+", text)) - {
            "a", "an", "the", "and", "in", "to", "for", "of", "on", "with", "please",
            "investigate", "fix", "verify", "proposed", "expected", "behavior", "test"}

    x, y = terms(first), terms(second)
    if any(word[0].isdigit() or word.startswith("/") or word in {"no", "not", "never", "without"} for word in x ^ y):
        return False
    return len(x & y) >= 6 and len(x & y) >= 0.8 * len(x | y)


def submit_approval(api, row, change):
    feedback = change["feedback"]
    candidate = {**row, **feedback, "game_id": (feedback.get("game") or {}).get("id") or row.get("game_id")}
    with approval_lock:
        match = next((pending for page in api.pages(status="escalated") for pending in page
                      if same_proposal(candidate, pending)), None)
        if match:
            # Leave the original as the only decision and implementation path.
            # The duplicate's private evidence stays with its own reporter.
            reason = "This change is already awaiting review. We closed the duplicate request."
            change = {**change, "status": "handled", "changes_summary": reason,
                      "resolution": change["resolution"] + "\n\nDuplicate of pending proposal " + match["id"],
                      "feedback": {**feedback, "state": "closed", "approval_question": "",
                                   "score": 0, "rationale": reason,
                                   "message": reason if feedback["message"] else ""}}
        return api.request("/admin/bug-reports/" + row["id"] + "/status", method="POST", body=change)


def overdue_approvals(state, config, api, mail, owner, *, now=None):
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=3)
    for page in api.pages(status="escalated"):
        for row in page:
            requested = approval_requested_at(row)
            if has_decision(row) or datetime.fromisoformat(requested) > cutoff:
                continue
            identifier = review.report_id(row["id"])
            key = f"overdue-feedback-approval/{identifier}/{requested}"
            with queue.database(state) as db:
                if queue.cursor(db, key):
                    continue
            current = api.get(identifier, include_deleted=True)
            if (current["status"] != "escalated" or has_decision(current)
                    or approval_requested_at(current) != requested
                    or (current.get("platform_proposal") and auto_approves(current))):
                continue
            link = f"{config['api_base']}/portal#approvals={identifier}"
            mail.enqueue("Overdue feedback approval", {"to": [owner],
                "subject": "BuildPlay feedback awaiting approval for three days",
                "text": f"A feedback proposal has been awaiting approval for three days.\n\nReview it in BuildPlay: {link}"},
                key=key)
            with queue.database(state) as db:
                queue.checkpoint(db, key, True)


def send_approval_reminders(state, config):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from outbound_mail import OutboundMail, OWNER

    api = review.BugAPI(config)
    retry_loop("approval reminders", lambda: overdue_approvals(state, config, api, OutboundMail(), OWNER), pause=300)


def retry_loop(name, action, pause=5):
    while True:
        try:
            action()
        except Exception as exc:
            # Provider errors and malformed submissions can contain private contents.
            print(f"{name} failed ({type(exc).__name__}); retrying", flush=True)
        time.sleep(pause)


def cancel_report(state, identifier):
    with queue.database(state) as db:
        unfinished = db.execute("SELECT seq FROM jobs WHERE report=? AND finished IS NULL", (identifier,)).fetchall()
        for job in unfinished:
            queue.log_event(db, job["seq"], "cancelled by reporter")
        db.execute("UPDATE jobs SET finished=?,error=NULL WHERE report=? AND finished IS NULL",
                   (time.time(), identifier))


def schedule_report(state, row):
    if row["status"] == "deleted":
        cancel_report(state, row["id"])
        return
    if row["status"] == "handled":
        return
    resume_automatic = (row["status"] == "escalated" and not has_decision(row)
                        and row.get("platform_proposal") and auto_approves(row))
    if row["status"] == "escalated" and not has_decision(row) and not resume_automatic:
        return
    if row.get("feedback_run") and row.get("changed_by") == "bug-report-review" and not resume_automatic:
        return  # process() persists its next step before completing the current job.
    source = "reply" if row.get("changed_by") == "reporter" else "submission"
    version = row["updated_at"]
    with queue.database(state) as db:
        queue.enqueue(db, row["id"], "version:" + row["id"] + ":" + version, source, {"version": version})


def reconcile(state, api):
    for status in ("open", "handling", "escalated"):
        for page in api.pages(status=status):
            for row in page:
                if (not row.get("feedback_run") or row.get("changed_by") != "bug-report-review"
                        or (status == "escalated" and row.get("automatic") and row.get("platform_proposal")
                            and not has_decision(row))):
                    schedule_report(state, api.get(row["id"], include_deleted=True))


def arrivals(state, config):
    api = review.BugAPI(config)
    last_scan = 0
    with queue.database(state) as db:
        current = queue.cursor(db, "arrivals") or ""
    while True:
        result = api.request("/admin/report-arrivals?" + urllib.parse.urlencode({"cursor": current}))
        for identifier in result["ids"]:
            row = api.get(identifier, include_deleted=True)
            schedule_report(state, row)
        if result["reconcile"] or time.monotonic() - last_scan >= 300 or not last_scan:
            reconcile(state, api)
            last_scan = time.monotonic()
        current = result["cursor"]
        with queue.database(state) as db:
            queue.checkpoint(db, "arrivals", current)


class ReviewResultError(ValueError):
    """A validation failure with a fixed message safe for the activity log."""


class BuildRouteUnavailable(RuntimeError):
    """Build polling returned HTTP 404 after the short deployment retries."""


class BuildRequestTransportError(OSError):
    """A build request failed without a recorded HTTP response."""

    def __init__(self, *, timed_out):
        self.timed_out = timed_out


class ReportReadTransportError(OSError):
    """A report detail read failed without a recorded HTTP response."""

    def __init__(self, *, timed_out):
        self.timed_out = timed_out


CLOSURE_ASSESSMENT_ERROR = "Closure requires assessed changes"
CLOSURE_ASSESSMENT_INSTRUCTIONS = agent.agent_text("feedback/closure")
PUBLISHED_CLOSURE_ERROR = "A published fix requires live verification before closure"
REPORTER_MESSAGE_ERROR = "Reporter message is required"
REVISION_EFFECT_ERROR = "Tracked verification requires a behavior change"
GAME_EFFECT_ERROR = "Game verification requires a player behavior change"
INVESTIGATION_LIMIT = 11000
IMPLEMENTATION_COMMIT_ERROR = "Unexpected implementation commit"
REVIEW_EXPLANATION_ERROR = "Missing investigation or rationale"
REVISION_EFFECT_INSTRUCTIONS = (
    " Inspect the diff of the revision you propose to track. Set {effect_field} "
    "to player_behavior only when that diff changes the reported operation. "
    "Give distinct player_result_before and player_result_after for the same "
    "action, holding any separately published content constant. The worker appends "
    "these to the investigation. Separate expected results from observed checks. "
    "For build_or_verification_only or unconfirmed, clear commit and use pending "
    "with a reporter explanation if internal work remains. Use not_applicable "
    "when no revision applies. Leave both results empty without a commit."
)
BUILD_PREREQUISITE_TRACKING_INSTRUCTIONS = (
    "A source change that only restores the ability to Build or publish is a prerequisite. "
    "Record its revision and rollout check in the investigation. If no revision yet changes "
    "the requested behavior, leave commit empty and use pending while the prerequisite "
    "rollout, Build, publication, or live behavior checks remain. Keep those steps in the "
    "internal plan and correct any saved commit that points only to the prerequisite. "
    "If a check uses an intentionally private Build endpoint, public access is never "
    "a readiness criterion. Do not schedule another public probe of that endpoint. "
    "Identify the authorized internal workflow that can run the check and what it must "
    "demonstrate. Use the available handoff when appropriate. If no handoff is available, "
    "record the specific internal action needed in next_steps. Check the published "
    "behavior separately through the live website."
)
LIVE_RELEASE_EVIDENCE_INSTRUCTIONS = (
    "For release verification, check only the live BuildPlay website. This overrides older "
    "handoffs and client-specific release instructions. Skip TestFlight, native builds, app "
    "stores, device checks and CI polling. Check the web revision and applicable live behavior "
    "once per turn. The worker schedules another check in two hours if needed. Never wait "
    "or loop within a turn. Record what the website demonstrated. If the behavior is native-only, "
    "confirm that the deployed web revision contains the fix and state explicitly that native "
    "behavior was not tested. That completes release verification. Never claim native delivery "
    "or leave a review pending solely for a mobile release or device check. "
    "Use the same verification method and scope in the investigation, changes summary and "
    "reporter reply. Describe a browser test with a phone-sized viewport or emulated device "
    "as a browser test. Claim physical-device testing only when the evidence records it. "
    "Verify the preconditions that make the reported behavior observable. Exercise a case "
    "that would have failed before the fix and any distinct cases required by the report. "
    "If the live check lacks a prerequisite or misses a required case, record what the "
    "check established, what remains unverified, and how the next check will exercise it. "
    "Record website readback and separate harness runs as separate checks, even when the "
    "harness uses the exact code or assets served by the website. When a required behavior "
    "is observable on the website, exercise it through the live website before closing. "
    "If only readback and harness results are available, keep the live behavior check in "
    "the internal follow-up and describe the two results accurately in the reply. "
    "A merge, passing build, or check on another surface does not establish live behavior. "
)
FIX_REVISION_TRACKING_INSTRUCTIONS = (
    "For a Git-backed fix, use pending_verification while the worker is checking for a release "
    "that contains the fix or verifying the behavior after rollout. Record the next check. "
    "Use the commit field for the revision that changes the shipped behavior. "
    "Never use closed with a commit. Use verified only after live website checks "
    "confirm the reported behavior for that fix. "
    "For pending_verification, retain the fix's authorized implementation scope even when "
    "this follow-up only checks the release. A no_change result can carry a commit only "
    "in verified. Never change scope to bypass approval or claim verification prematurely. "
    "When a later "
    "revision only adds or repairs verification tooling, record it with the check results in "
    "the investigation and keep tracking the revision that shipped the behavior change. "
    "Before carrying forward a saved commit, including after a platform approval, inspect "
    "the revision to confirm it changed the shipped behavior for this report. Record in the "
    "investigation which operation would behave differently with that revision and why. "
    "For a revision that mixes production and test code, distinguish changes to the operation "
    "from changes that only let a test drive or observe it. A deployed test endpoint or "
    "browser marker alone cannot establish a fix for the interaction it measures. "
    "If an earlier "
    "review recorded a tooling-only revision as the fix, correct the tracking even when "
    "this review makes no source changes. Restore the actual fix revision when the evidence "
    "identifies it. If there is no Git-backed behavior change to track, clear the saved "
    "commit and keep the remaining live checks in the next internal action. "
    "For verification-only work on an existing release with no behavior change to track, "
    "leave the commit field empty even if verification tooling was committed. Record which "
    "live release was checked if known, and use no_change scope and pending while required "
    "checks remain. Record the next internal check. "
)
RELEASE_VERIFICATION_INSTRUCTIONS = (
    "Use the original request and the reporter's later corrections to identify the affected "
    "surfaces and acceptance criteria. At each follow-up, compare the saved diagnosis and "
    "check plan against the requested behavior before reusing them. If earlier work addressed "
    "a different symptom, record that work separately and keep an internal next step for the "
    "original behavior. If the affected element is unclear, use the available report evidence "
    "to identify it and ask a specific clarification only if that evidence is insufficient. "
    f"{LIVE_RELEASE_EVIDENCE_INSTRUCTIONS}"
    f"{FIX_REVISION_TRACKING_INSTRUCTIONS}"
    "For a live content or configuration change made outside Git, leave the commit field "
    "empty, including on follow-up, and verify the published content version directly. "
    "Use pending while internal verification remains, and record the live readback, the remaining "
    "behavior check, and the next internal action. Use closed with the observed live evidence "
    "after the required checks pass. If the fix also ships in a Git revision, track that revision "
    "and verify the live content or configuration separately. "
    "When a reporter reopens a published outcome to request a missing behavior check, start "
    "with the existing live release. For a publication outside Git, if the check is blocked and "
    "this turn makes no change, use no_change scope and pending with the next internal action. "
    "Start another implementation or Build when the reporter asks for a change or the evidence "
    "shows one is needed. "
    "When a scheduled follow-up follows an unpublished Build failure, review the saved "
    "failure and the original request and corrections. Identify what must change before "
    "another Build can succeed. Use the authorized Build workflow when there is an actionable "
    "recovery. If progress remains blocked internally, keep the outcome pending and record "
    "the next internal action. Carry forward publication and the required verification. "
    f"{BUILD_PREREQUISITE_TRACKING_INSTRUCTIONS} "
    "When choosing delegate_game, including after an interrupted Build, turn the requested "
    "game behavior into post-publication checks even if the reporter did not ask for testing. "
    "In next_steps, describe the setup, action and expected result for each check. "
    "Leave next_steps empty if publication alone satisfies the request. "
    "The worker will use a nonempty plan to schedule a separate "
    "verification review of the published release. In that review, use the existing live "
    "release and keep blocked checks pending with the next internal action. "
    "When the trigger includes build_publication, verify the recorded game ID and version "
    "before reporting live behavior. Keep the check pending if that release cannot be exercised. "
    "On a scheduled follow-up that stays pending with an empty commit, leave the reporter "
    "message empty when the update only records internal verification progress and the "
    "reporter has no action to take. "
    "When a qualifying release is available but the required verification environment is "
    "unavailable, record the missing access or equipment and what would make the check "
    "possible. For each blocked check, name the evidence that would show the environment "
    "is ready and the first internal action the next worker can take to look for that "
    "evidence with its current access. State what new signal should prompt another "
    "readiness check. If readiness is unchanged, carry forward the remaining behavior checks. "
    "If a fallback can exercise only part of the flow, record which criteria it can "
    "verify and which still require a qualifying environment. "
    "List the expected result for each remaining behavior check, including any behavior "
    "that the reporter expects the fix to preserve. Reuse recorded release and surface "
    "results while their evidence still applies. "
    "Use pending_user only when progress requires a specific action from the reporter. "
    "In the reply and next steps, identify the action, explain why it is necessary, and say "
    "what work can resume afterward. For verification, check that the reporter can access "
    "a release known to contain the fix. Use pending when internal repair or validation "
    "can continue through a worker follow-up. Record the internal owner, the next action "
    "and the evidence needed to confirm it succeeded."
)
AUDIT_EVIDENCE_INSTRUCTIONS = (
    "A 'fix still live' event records a two-hour website release check. Its eligible_at "
    "schedules the next check. Only a full review can verify behavior. When the same "
    "fix remains deployed, a full review is due within eight hours of the previous review. "
    "Measure the next scheduled wait from the lightweight check's created to its eligible_at. "
    "The worker schedules the earlier of two hours from the check and the saved full-review "
    "deadline. Report shorter waits as consistent with that cap. A due time alone does not "
    "establish the saved deadline or that the next attempt performed a full review. "
    "Compare the last visible lightweight check's scheduled eligibility with the snapshot due "
    "and with the next visible attempt or recorded finish. Describe schedule advances consistent "
    "with the two-hour cadence as possible rescheduling. Leave the count and outcome of unseen "
    "checks and the full-review timing unconfirmed when intervening events are missing. Do not "
    "treat time after the earlier eligibility as a dispatch delay or stall if the schedule may have changed. "
    "Use created for event chronology and use packet order for the distinct run IDs. "
    "For repeated starts on the same run, summarize the count, time span and range of "
    "observed dispatch delays. Identify gaps, outliers, missing timings, changes of "
    "scheduling reason, individual failures and retries separately. "
    "attempts, due, priority, finished and delivered are job values as of snapshot_at. "
    "A snapshot due later than a recorded start does not establish early dispatch. "
    "Use event-time eligibility evidence to assess ordering or calculate a dispatch delay. "
    "On each worker attempt started event, eligible_at is the due time observed at dispatch. "
    "Compare that event's created and eligible_at to measure its dispatch delay, even if "
    "the packet has no enqueue or scheduling event. On enqueue, retry or poll scheduling "
    "events, eligible_at is the due time set by that event. A later event may replace that "
    "schedule. Missing eligible_at means "
    "the event did not record a due time. Eligibility alone does not establish that a slot "
    "was available or which other jobs were eligible. "
    "If an enqueue and an attempt are visible, report the observed queue-to-attempt "
    "interval. For a scheduled follow-up, compare it with the applicable scheduling "
    "rule when the evidence supports that comparison. Check changes to the scheduling "
    "rule since enqueue before judging an older interval against current policy. "
    "Use event-time scheduling "
    "evidence to separate time waiting for eligibility from dispatch delay. The normal "
    "submission path makes new jobs eligible immediately. Use enqueue as the initial "
    "eligibility baseline only if the evidence supports immediate scheduling. "
    "Do not infer the order of other eligible jobs from this interval. "
    "If only an enqueue event is visible, report any difference between its eligibility "
    "and snapshot due. For unfinished jobs, report the visible age since enqueue and "
    "whether the snapshot due had passed. For a verification follow-up, compare any "
    "advance of the due time with the two-hour cadence of lightweight release checks. "
    "Those checks can reschedule the same job repeatedly without incrementing attempts. "
    "If the snapshot is consistent with that cadence, describe it as one possible "
    "explanation. Without the intervening events, the check count, schedule changes "
    "and live release readbacks remain unconfirmed. For finished jobs, compare finish with the "
    "original eligibility even when snapshot due matches it. Quantify any finish before "
    "original eligibility. The worker can retire a superseded follow-up before dispatch "
    "while preserving its due. Without a terminal event or other evidence, leave the "
    "finish path and any intervening schedule change unconfirmed. A snapshot due matching "
    "a current scheduling rule or migration can support a schedule explanation without "
    "establishing when or why the schedule changed. Leave dispatch timing unconfirmed. "
    "Leave the queue-to-attempt interval unconfirmed when enqueue is absent. Leave an "
    "attempt's dispatch delay unconfirmed when no event-time evidence establishes the "
    "schedule that applied to that attempt. Report creation cannot supply either baseline. "
    "The packet may show only part of a run's history. If finished is set but the packet "
    "has no terminal event, report that the worker job was finished by the snapshot and "
    "leave the terminal event type unconfirmed. Use finished as a job-state timestamp "
    "when comparing it with a saved report update. Explain the timing match and any "
    "remaining uncertainty without turning it into a terminal event. If a queued event "
    "and finished are the only bounds, report the enqueue-to-finish interval as such. "
    "For a scheduled follow-up, that interval can include time waiting for eligibility. "
    "A snapshot due consistent with the normal schedule does not establish when the "
    "job actually became eligible or started. Leave dispatch delay and execution time "
    "unconfirmed. Job completion alone "
    "does not establish a saved outcome or fulfillment of the request. A review started event records "
    "worker progress and does not establish that an agent launched. A worker attempt started "
    "event records entry into processing, including retries and build polls. Use a later "
    "attempt event on the same run as evidence that processing resumed, when present. "
    "An attempt with scheduled_by=build_running was scheduled by an earlier running Build "
    "response, even if its poll event is outside the packet or was not sampled. The field "
    "does not establish what the current attempt did or returned. "
    "An attempt with scheduled_by=retry was scheduled after a worker failure. If the "
    "failure event is absent, leave its time, cause and the time from failure to eligibility "
    "unconfirmed. Do not count each tagged start as a separate failure. "
    "For repeated attempt starts without a visible scheduling reason, report the "
    "observed interval and snapshot retry count. Leave the reason for re-entry unconfirmed. "
    "Neither the spacing of the starts nor the snapshot due identifies a build poll. "
    "A review completed event after a recorded failure establishes eventual recovery. "
    "If the packet lacks an intervening attempt event, report the failure-to-completion "
    "interval and leave the retry start time and intervening activity unconfirmed. "
    "When a failure and the next attempt for that run are both visible, report the "
    "elapsed time between those events. Call only the time after event-time eligibility "
    "a dispatch delay. Use a finished snapshot to bound the time from the last visible "
    "attempt to job finish only if the finish is at or after that attempt, without "
    "attributing the interval to agent execution. If an attempt postdates the recorded "
    "finish, flag the chronology conflict and report its event-time dispatch delay "
    "separately. Leave the cause and any later completion unconfirmed. "
    "Compare the snapshot retry count with the explicit failure events. When the count "
    "exceeds the visible failures, report the documented failures and resumptions, and "
    "leave the additional failures' timing, retry intervals and causes unconfirmed. If only "
    "the count is available, report the count with those same limits. Report creation time cannot "
    "substitute for enqueue, eligibility or dispatch time. "
    "An exception class without a diagnostic does not identify the failing operation or root cause. "
    "The worker can set delivered when completing a job with no separate delivery payload. "
    "Do not use that field as evidence of player receipt. A pending outcome can queue a "
    "separate follow-up before the parent review completes. Distinguish that planned "
    "check from a retry of the same run. Nearby events and a followup source do not establish "
    "a parent-child link between runs. Compare due with snapshot_at before judging an "
    "unfinished job late. The worker can advance due when polling a running build without "
    "incrementing attempts. A Build poll: running event records the first running response "
    "for that job. A Build poll: still running event records a later running response, "
    "sampled at most once a minute. Report the interval from each visible running poll "
    "to the first visible later attempt. "
    "The running response schedules the next check after ten seconds. Compare the observed "
    "interval with that schedule without using the snapshot due to calculate dispatch delay. "
    "If further attempts are visible, report their spacing and use their own scheduling "
    "evidence or other events to distinguish a scheduled poll from other processing. A review "
    "completed event establishes worker completion. Confirm the Build outcome or saved "
    "report disposition only when separate evidence establishes it. "
    "A saved Build readiness reply is evidence of reported publication. Check separately "
    "for evidence that the requested behavior was exercised and that the published game "
    "was checked live. For release verification, use the live website and assess the "
    "applicable behavior there. Flag affirmative device-testing claims that lack evidence "
    "of an actual device check. Browser viewport checks and test harness results establish "
    "only what was exercised in those environments. Missing mobile verification alone "
    "does not justify a revisit, and the two-hour follow-up interval is intentional. "
    "Distinguish website readback from an interactive live behavior check. A separate harness "
    "using the published artifacts still leaves the live interaction unverified. "
    "When the request requires a behavior check, assess whether a "
    "closure with missing check results left that work without an internal next step. "
    "Apply this check even when the reply discloses the missing results. Check for an "
    "existing follow-up covering the remaining work or a later verified outcome before "
    "recommending a revisit. "
    "If finished is set and the packet has no terminal event after the running poll, "
    "report the poll-to-finish interval even if a later attempt "
    "is visible. Leave the terminal disposition and Build outcome unconfirmed unless other "
    "events establish them. A missing terminal event alone does not justify a revisit. "
    "The attempts counter tracks recorded retry failures. Use "
    "explicit activity events to identify timeouts and polling when available. "
    "CodexSessionLost records a closed transport. Report a timeout only when the evidence "
    "identifies one. A bare URLError leaves the underlying cause unspecified. "
    "A report detail read transport failure identifies the failed read, with a timeout "
    "only when marked. The worker reads report details both before review and before "
    "saving, so this event alone does not establish whether an agent launched. "
    "A game delegated event records the persisted handoff. A Build request transport "
    "failure identifies the operation, with a timeout only when explicitly marked. "
    "Neither event establishes that the builder started or failed. "
    "If delegation is the only visible progress event and finished is set, report the "
    "handoff-to-finish interval. Leave Build execution time, intervening retry and poll "
    "activity, and any stall unconfirmed without separate evidence. "
    "The dispatcher runs up to two jobs and allows only one positive-priority "
    "job at a time, reserving capacity for priority-zero work. It also excludes jobs "
    "for reports already being processed. It selects among the remaining eligible jobs "
    "by priority and then enqueue sequence. With concurrent processing, later submissions "
    "can finish first. If the packet shows only enqueues and finishes for those jobs, "
    "report finish order and leave dispatch order unconfirmed. For an overdue "
    "positive-priority attempt, compare its eligibility and dispatch with any other "
    "positive-priority job's visible processing window. Quantify the overlap and say "
    "when it is consistent with the slot limit. Leave exclusive causation and the full "
    "eligible job order unconfirmed if activity is incomplete. "
    "Report the observed delay and explain when the packet leaves retry "
    "execution or a stall unconfirmed. Elapsed "
    "time between review started and review completed measures the overall review interval, "
    "so it cannot establish how long an agent ran or whether it timed out. If review started "
    "is the only visible progress event and finished is set, report the interval from that "
    "event to the recorded finish. Leave attempt timing, retry execution and any stall "
    "unconfirmed when their events are absent.\n"
    "A trusted report file is a report snapshot and can be shared by several runs. "
    "The top-level status and update time describe the current report. A reporter reply "
    "can reopen it while retaining the previous investigation and changes summary. "
    "When those fields repeat an earlier dated agent reply, credit that outcome to its "
    "own review window. Require later agent evidence before crediting a correction or "
    "new verification. "
    "Use the snapshot update time, dated turns and event times to attribute outcome "
    "details to each run. Compare a dated reply close to job finish separately from "
    "any later snapshot update. Explain how strongly the timing supports attribution "
    "for each. Use the state on the dated turn to identify the phase saved at that "
    "time. An investigating turn can be saved as live progress without advancing the "
    "report's updated_at. Compare its own timestamp with the queue events, even if "
    "only enqueue is visible. Credit the saved progress, and use attempt events to "
    "time dispatch. Check separately for a saved disposition or verified result. "
    "When the snapshot updated later in the same phase, attribute the later "
    "verification evidence to the report unless the packet links it to a run. "
    "For a follow-up, compare dated turns and the latest report update with any "
    "visible enqueue and attempt events and with the recorded job finish. A reply "
    "saved before enqueue cannot be the follow-up's reply. If enqueue is absent, use "
    "the first visible attempt or review start as a comparison point. Keep a reply "
    "predating the visible review window at report level unless other evidence ties it "
    "to the run. Earlier attempts may be outside the packet. "
    "If delegation is the only visible progress event, use the handoff as a comparison "
    "point for dated replies. Processing can begin before the handoff. Leave attribution "
    "of a reply predating the handoff unconfirmed unless separate evidence links it to the run. "
    "A report update just "
    "before finish can support attribution of an unchanged phase and updated "
    "verification details even when there is no new reply or visible terminal event. "
    "If the latest snapshot was saved after finish and no outcome is dated within "
    "the job's window, leave the follow-up's saved outcome unconfirmed even when "
    "the report shows later progress in the same phase. "
    "Absent a trusted report file for the run, limit the finding to its metadata. "
    "Say when an earlier run's outcome cannot be isolated. "
    "A review superseded event ends the worker job for an obsolete report version. "
    "It can occur before review preparation, during a Build poll or before saving "
    "a prepared outcome. An audit can also retire an undispatched follow-up when it "
    "queues a replacement for the same report, phase and fix. Supersession beside "
    "an audit completion for the same report is consistent with this path. Without "
    "the replacement enqueue, leave its schedule unconfirmed. If that enqueue is visible, "
    "compare its eligible_at with the predecessor's preserved due to assess carryover. "
    "Use the enqueue's created time to measure the replacement's scheduled wait. "
    "Matching schedules and nearby events do not prove the replacement relationship "
    "or that the original full-review deadline was kept. "
    "Attribute any separately observed progress to that run and "
    "leave the supersession path unconfirmed when the events do not identify it. "
    "Treat a later saved reply or closure as report-level evidence unless the packet "
    "ties it to the run. Use the role on dated turns to distinguish reporter corrections "
    "from the agent's own clarification of the original request. "
    "An unchanged pending verification phase can record progress without a new reply. "
    "Distinguish completion of the worker job from fulfillment of the original request. "
    "When the trusted snapshot retains a Git revision in pending verification, inspect its "
    "diff in the repository to check whether it changed the reported behavior, including "
    "when the revision was saved after the audited run finished. Report a later tracking "
    "defect at report level and require an attributable defective outcome before setting "
    "revisit for the earlier run. A change to "
    "shipped code can still serve only to make verification possible. Distinguish the tracked "
    "fix, verification tooling, and the published game or client checked. If the evidence "
    "shows incorrect tracking, check whether a later outcome fixed it or the pending internal "
    "next step explicitly covers correcting it. Leave the revision's role unconfirmed when "
    "the permitted evidence is insufficient. "
    "Check whether an outcome awaiting reporter input explains what information or action "
    "is still needed and why. A reply describing an internal blocker does not establish "
    "that the reporter can unblock it. Check whether the outcome names an internal next "
    "step and whether there is evidence that it happened. Treat repeated copies of the same "
    "reply in the saved investigation and next steps as one account of the work. "
    "Use revisit only for a completed outcome with a defect that still needs correction. "
    "Check whether a later dated outcome already corrected it. A later investigation "
    "update establishes renewed work, without establishing a corrected outcome. "
    "A queued or in-flight run already has work pending."
)


def checked_result(result, contactable, *, handled_reply=False, current_state=None, scheduled_followup=False):
    stage = result["state"]
    if stage == "acknowledged":
        if not handled_reply or result["scope"] != "no_change" or any(
                result[k] for k in ("commit", "changes_summary", "message", "next_steps")):
            raise ReviewResultError("Only an acknowledgment of a handled report can finish without action")
    elif stage not in agent.STATES:
        raise ReviewResultError("Unknown outcome")
    for field, limit in {"investigation": INVESTIGATION_LIMIT, "next_steps": 4500, "changes_summary": 2000,
                         "rationale": 2000, "message": FEEDBACK_MESSAGE_LIMIT, "commit": 40}.items():
        if not isinstance(result[field], str) or len(result[field]) > limit:
            raise ReviewResultError(f"Invalid result field {field}")
    if not result["investigation"].strip() or not result["rationale"].strip():
        raise ReviewResultError(REVIEW_EXPLANATION_ERROR)
    score = result["score"]
    if score is not None and (type(score) is not int or not 0 <= score <= 10):
        raise ReviewResultError("Invalid assessment")
    if stage in ("pending_user", "pending_owner", "pending", "pending_verification") and not result["next_steps"].strip():
        raise ReviewResultError("Pending outcomes require a next step")
    if stage in ("closed", "verified") and (score is None or not result["changes_summary"].strip()):
        raise ReviewResultError(CLOSURE_ASSESSMENT_ERROR)
    same_verification_phase = stage == current_state == "pending_verification"
    internal_verification_update = scheduled_followup and stage == current_state == "pending" and not result["commit"]
    message_optional = stage == "acknowledged" or same_verification_phase or internal_verification_update
    if contactable and not message_optional and not result["message"].strip():
        raise ReviewResultError(REPORTER_MESSAGE_ERROR)
    if stage == "pending_owner" and not 5 <= len(result["next_steps"].strip()) <= 500:
        raise ReviewResultError("Approval needs a concise proposal")
    if stage == "closed" and result["commit"]:
        raise ReviewResultError(PUBLISHED_CLOSURE_ERROR)
    if result["commit"] or stage in ("pending_verification", "verified"):
        if not re.fullmatch(r"[a-f0-9]{40}", result["commit"]):
            raise ReviewResultError("Expected a published commit")
    return result


def verify_authority(result, policy):
    if result["scope"] not in ("routine", "game_change", "substantial", "player_experience_concern", "no_change"):
        raise ReviewResultError("Unknown change scope")
    if result["scope"] == "no_change" and result["commit"] and result["state"] != "verified":
        raise ReviewResultError(IMPLEMENTATION_COMMIT_ERROR)
    approval_needed = (policy["authorization_declined"] or policy["authorization_pending"]
                       or (result["scope"] in ("player_experience_concern", "substantial")
                           and not (policy["explicitly_authorized"] or policy.get("preauthorized"))))
    if approval_needed and result["scope"] != "no_change" and (
            result["changes_summary"].strip() or result["commit"] or result["state"] in ("closed", "verified")):
        raise ReviewResultError("Implementation requires a trusted approver decision")


def finish_job(db, seq, delivery=None, *, event="review completed"):
    db.execute("UPDATE jobs SET finished=?, error=NULL, delivery=?, delivered=? WHERE seq=?",
               (time.time(), json.dumps(delivery) if delivery else None, None if delivery else time.time(), seq))
    queue.log_event(db, seq, event)


def finish(state, job, delivery=None, *, event="review completed"):
    with queue.database(state) as db:
        finish_job(db, job["seq"], delivery, event=event)


def requires_revision_effect(row):
    # A reporter reply reopens the report and resets its phase but keeps the saved fix.
    # A pending review can propose a previously discarded revision again.
    return row.get("feedback_state") in ("pending", "pending_verification") or bool(row.get("commit"))


def conversation_turn(repo, prompt, thread, row, job, api, live_updates, *, images=(), security_review=False,
                      allow_delegation=False):
    # Match a worker-generated rejection and add fixed guidance without passing job error text through.
    if job["error"] == f"review: ReviewResultError: {CLOSURE_ASSESSMENT_ERROR}":
        prompt += (" The worker rejected the previous closure because its score or changes_summary was missing. "
                   + CLOSURE_ASSESSMENT_INSTRUCTIONS)
    elif job["error"] == f"review: ReviewResultError: {PUBLISHED_CLOSURE_ERROR}":
        prompt += (
            " The worker rejected closed with a published commit. Recheck the diff against the "
            "requested behavior. Keep the full revision only for a behavior fix. For that fix, "
            "use verified only with live website evidence covering the reported behavior. "
            "Otherwise use pending_verification and record the missing evidence and next check. "
            "If the revision only enables Build or verification, record it in the investigation "
            "and restore the actual fix revision if known. Without a tracked fix, leave commit "
            "empty and use pending while internal work remains. " + CLOSURE_ASSESSMENT_INSTRUCTIONS
        )
    elif job["error"] == f"review: ReviewResultError: {REPORTER_MESSAGE_ERROR}":
        prompt += (
            " The worker rejected the previous result because it required a reporter message. "
            "Choose the outcome state supported by the evidence and include a concise message "
            "for the reporter when required, covering the result and any remaining work. "
            "Keep the internal next step when verification remains pending. "
            "The message may stay empty for a valid acknowledgment, an update staying in "
            "pending_verification, or a scheduled follow-up staying in pending with an empty commit."
        )
    elif job["error"] == f"review: ReviewResultError: {REVIEW_EXPLANATION_ERROR}":
        prompt += (
            " The worker rejected the previous result because investigation or rationale was blank. "
            "Fill both fields even when the phase is unchanged and no reporter message is needed. "
            "In investigation, record the evidence examined, the checks actually performed and "
            "any limits. In rationale, explain why that evidence supports the selected state."
        )
    elif job["error"] == f"review: ReviewResultError: {REVISION_EFFECT_ERROR}":
        prompt += (
            " The previous review retained a revision without distinct results for the "
            "reported operation. Recheck its diff. If it only enables verification, record "
            "it in the investigation and clear commit unless you identify the actual fix."
        )
    elif job["error"] == f"review: ReviewResultError: {GAME_EFFECT_ERROR}":
        prompt += (
            " The previous proposal result lacked distinct player results before and after the fix "
            "or requested a Build retry while tracking a fix. Recheck the diff. For tooling "
            "or an unconfirmed effect, clear commit, use pending and explain the transition "
            "in the reporter message. Request a Build retry only when ready."
        )
    elif job["error"] == f"review: ReviewResultError: {IMPLEMENTATION_COMMIT_ERROR}":
        prompt += (
            " The worker rejected a no_change result carrying a commit outside the verified state. "
            "Inspect the revision against the reported behavior. Record verification tooling in "
            "the investigation. If there is no Git-backed behavior fix to track and checks remain, "
            "use pending with an empty commit and an internal next check. If there is a published "
            "behavior fix with checks remaining, use pending_verification with that fix revision "
            "and the existing authorized implementation "
            "scope. Do not change scope to bypass approval or claim verification to pass validation."
        )
    prompt += "\n\n" + RELEASE_VERIFICATION_INSTRUCTIONS
    contract = agent.PLATFORM_PROPOSAL_REPORT if security_review else agent.REPORT
    if row.get("automatic") or not row.get("reporter_user_id"):
        prompt += (" There is no reporter reply channel. Do not use pending_user. "
                   "Use internal checks for outstanding work and record what remains unverified.")
        return agent.invoke(repo, prompt, contract, thread_file=thread, run=job["run"], images=images,
                            security_review=security_review)
    if allow_delegation and not security_review:
        contract = agent.TRUSTED_REPORT
        if requires_revision_effect(row):
            contract = agent.TRUSTED_VERIFICATION_REPORT
            prompt += REVISION_EFFECT_INSTRUCTIONS.format(effect_field="revision_effect")
        if job["source"] == "followup" and not job["error"]:
            prompt += "\n\n" + CLOSURE_ASSESSMENT_INSTRUCTIONS
    path = repo.parent / "public-analysis.txt"
    if live_updates:
        prompt += agent.agent_text("feedback/initial", path=path)
    endpoint = "/admin/bug-reports/" + row["id"] + "/events"
    identifier = review.report_id(row["id"])
    version = urllib.parse.urlencode({"version": row["updated_at"]})
    if job["source"] == "followup" or (job["source"] == "audit" and
                                      row.get("feedback_state") in {"pending", "pending_verification"}):
        version += "&verification=true"
    token = api.request(f"/admin/bug-reports/{identifier}/agent-model?{version}", method="POST")["token"]
    model_connection = (f"{api.local_origin}/internal/feedback-agent/{identifier}/v1", token)
    next_check = 0
    with ThreadPoolExecutor(max_workers=1) as pool:
        turn = pool.submit(agent.invoke, repo, prompt, contract, thread_file=thread,
                           run=job["run"], images=images, security_review=security_review,
                           model_connection=model_connection)
        while not turn.done():
            if time.monotonic() >= next_check:
                next_check = time.monotonic() + 5
                # Read just the current header. The arrival feed can reset during deployment.
                try:
                    current = api.request(endpoint + "?after=2147483647")
                except (OSError, RuntimeError):
                    current = None
                if current and current["state"] == "deleted":
                    agent.stop_review(job["run"])
                    live_updates = False
            wait([turn], timeout=1 if live_updates else 5)
            if not live_updates:
                continue
            try:
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
                    data = stream.read(5001) if stat.S_ISREG(os.fstat(stream.fileno()).st_mode) else b""
                text = data.decode().strip()
                if text and len(data) <= 5000 and len(text) <= 1200:
                    api.request(endpoint, method="POST", body={
                        "id": str(uuid.uuid5(uuid.UUID(job["run"]), "analysis")), "state": "investigating",
                        "at": datetime.now(NEW_YORK).isoformat(), "text": text,
                        "expected_updated_at": row["updated_at"]})
                live_updates = False
            except FileNotFoundError:
                pass
            except (OSError, UnicodeError, RuntimeError):
                live_updates = False
        return turn.result()


def attachment_evidence(api, row, turns, directory):
    messages = [{"id": "initial", "attachments": row.get("attachments", [])}, *turns]
    evidence = []
    images = []
    remaining = 3
    endpoint = "/admin/bug-reports/" + row["id"] + "/attachments/"
    for turn in reversed(messages):
        for index, _ in enumerate(turn.get("attachments", [])[:remaining]):
            item = api.request(endpoint + urllib.parse.quote(turn["id"], safe="") + "/" + str(index))
            source = {"message": turn["id"], "name": item["name"], "content": []}
            for content in item["contents"]:
                if content["type"] == "image":
                    path = directory / f"attached-image-{len(images) + 1}.jpg"
                    path.write_bytes(base64.b64decode(content["url"].split(",", 1)[1], validate=True))
                    images.append(path)
                    source["content"].append({"image_index": len(images)})
                else:
                    source["content"].append({"text": content["text"]})
            evidence.append(source)
            remaining -= 1
        if not remaining:
            break
    if row.get("screenshot"):
        prefix, encoded = row["screenshot"].split(",", 1)
        suffix = ".png" if prefix == "data:image/png;base64" else ".jpg"
        path = directory / ("original-screenshot" + suffix)
        path.write_bytes(base64.b64decode(encoded, validate=True))
        images.append(path)
        evidence.append({"message": "initial", "name": "Original screenshot", "content": [{"image_index": len(images)}]})
    return evidence, images


def verify_publication(repo, result, api):
    if result["commit"]:
        agent.git(repo, "fetch", "origin", "main")
        if not review.includes_revision({"repository_path": str(repo)}, result["commit"], "origin/main"):
            raise ReviewResultError("Commit not on main")
    if result["state"] == "verified":
        live = review.live_web_revision(api)
        if not live or not review.includes_revision({"repository_path": str(repo)}, result["commit"], live):
            observed = f"The live web revision was {live}." if live else "The live web revision was unavailable."
            result.update(state="pending_verification", message="The change is awaiting verification on the live website.", next_steps=(
                f"{observed} Read /static/app/version.json again and confirm its commit includes "
                f"{result['commit']}. Preserve the live behavior checks already recorded in the investigation."))


def disposition(message, *, state="closed", next_steps="", **details):
    closed = state == "closed"
    return dict(state=state, scope="no_change", message=message, analysis_summary="",
                investigation=message, rationale=message[:2000], next_steps=next_steps,
                score=0 if closed else None, changes_summary=message[:2000] if closed else "",
                commit="", reproduced=False, **details)


def record_revision_effect(result, effect, *, game=False):
    before = result.pop("player_result_before", "").strip()
    after = result.pop("player_result_after", "").strip()
    if not result["commit"]:
        return
    if (effect != "player_behavior" or not before or not after
            or before.casefold().split() == after.casefold().split()):
        raise ReviewResultError(GAME_EFFECT_ERROR if game else REVISION_EFFECT_ERROR)
    label = "Same published game before the revision" if game else "Before the revision"
    comparison = f"\n\n{label} — {before}\nAfter the revision — {after}"
    if not result["investigation"].endswith(comparison):
        if len(result["investigation"]) + len(comparison) > INVESTIGATION_LIMIT:
            raise ReviewResultError("Invalid result field investigation")
        result["investigation"] += comparison


def platform_review(state, config, job, row, api, policy, proposal, resume_game, *, delegated=False):
    # Never put the report, reporter identity, ledger, transcript or attachments
    # in this checkout. A reviewer only needs the small, independently validated file.
    data = proposal_bytes(proposal)
    automatic_approval = auto_approves(row)
    approved = (delegated or automatic_approval
                or bool(policy["explicitly_authorized"] and row.get("platform_proposal") == proposal))
    if proposal["major"] and not approved:
        message = "The proposed platform change is awaiting a decision from our review team."
        outcome = disposition(message, state="pending_owner", next_steps=proposal["summary"][:500],
                              platform_proposal=proposal, resume_game=resume_game)
        if row.get("feedback_state") == "pending_verification":
            outcome["message"] = "Live verification is still pending. " + message
            outcome["investigation"] = (
                "The requested live checks remain outstanding. A trusted reviewer needs to decide on "
                "the proposed platform work. After that decision, reassess how to exercise the "
                "remaining checks on the existing live release."
            )
        return outcome
    commit = row.get("commit") or ""
    if not re.fullmatch("[0-9a-f]{40}", commit):
        commit = ""
    tracking_verification = bool(commit and row.get("feedback_state") == "pending_verification")
    verifying_approved_proposal = (
        tracking_verification and policy["explicitly_authorized"] and row.get("platform_proposal") == proposal
    )
    verifying_with_standing_approval = tracking_verification and automatic_approval
    with agent.checkout(config, state) as repo:
        path = repo.parent / "proposal.txt"
        path.write_bytes(data)
        prompt = agent.agent_text("feedback/proposal", path=path, approved=approved, commit=commit,
                                  closure=CLOSURE_ASSESSMENT_INSTRUCTIONS)
        prompt += (" Report only the platform proposal outcome. Leave game_id empty and use the scope of the "
                   "platform work. The worker handles any applicable return to isolated Build.")
        prompt += "\n\n" + BUILD_PREREQUISITE_TRACKING_INSTRUCTIONS
        prompt += " Default ready_for_build_retry to false."
        prompt += "\n\n" + LIVE_RELEASE_EVIDENCE_INSTRUCTIONS
        prompt += "\n\n" + FIX_REVISION_TRACKING_INSTRUCTIONS
        if delegated:
            prompt += agent.agent_text("feedback/delegated")
        if verifying_approved_proposal or verifying_with_standing_approval:
            prompt += " Approval covers this proposal."
        if automatic_approval:
            prompt += (" Standing approval covers this exact validated proposal. If more work is needed outside"
                       " this scope, explain the remaining work without requesting approval.")
            if not resume_game:
                prompt += " Keep any published fix pending verification until its live checks pass."
        # The proposal schema uses same_game_effect even for standalone platform fixes.
        check_platform_effect = not resume_game and requires_revision_effect(row)
        if check_platform_effect:
            prompt += REVISION_EFFECT_INSTRUCTIONS.format(effect_field="same_game_effect")
            prompt += (
                " The proposal may describe a test capability needed to investigate a player report. "
                "Compare what the player sees or can do on the same published content. "
                "If the difference is which scenarios Build can run, where a test can click, "
                "what it can observe, or whether a candidate can pass a publication check, "
                "use build_or_verification_only even when the tooling itself is live. "
                "Unless the diff also changes the player's interaction, clear the tracked commit "
                "and record the remaining live check in pending. When moving from "
                "pending_verification to pending, fill the message field with a brief "
                "explanation for the reporter even on a scheduled follow-up. "
                "The internal next_steps field alone cannot explain a phase change."
            )
        elif not resume_game:
            prompt += " Set same_game_effect to not_applicable and leave both player_result fields empty."
        if resume_game:
            # Convey the handoff without exposing the report or the game plan.
            prompt += (" A game still needs to return to isolated Build after this platform work. "
                       "Classify same_game_effect for the proposed fix revision, holding the "
                       "published game constant. Use player_behavior only if you can identify "
                       "a player action or result changed by that diff in the investigation. "
                       "For a tracked commit, give distinct player_result_before and player_result_after "
                       "for the same action in the same published game, derived from the diff. "
                       "Describe what the player experiences, excluding what Build can test, record "
                       "or publish. Distinguish predicted effects from live observations. The worker "
                       "appends these fields to the investigation. Leave both empty without a commit. "
                       "Use build_or_verification_only for validation, publication support or "
                       "test observation alone. Use unconfirmed if unknown. Only player_behavior "
                       "can carry a commit, and a Build retry requires pending with no commit. "
                       "For commit tracking, the requested behavior is the wider game outcome, "
                       "even when the proposal changes production code. A deployed validator "
                       "or replay repair alone cannot establish game publication. If it only "
                       "unblocks Build, use pending with an empty commit. Carry the retry, publication "
                       "and live game checks forward in next_steps. Once the website contains the "
                       "prerequisite and only isolated Build can exercise it, set ready_for_build_retry "
                       "to true with pending and an empty commit. Record the rollout evidence and "
                       "the remaining checks. Do not wait for a public endpoint to appear. "
                       "This routes the scheduled follow-up to Build without "
                       "claiming verification. Leave false while platform work or rollout remains.")
            if tracking_verification and job["source"] == "audit":
                prompt += (" This audit can correct the inherited verification phase. Compare what "
                           "would change for a player using the same published game with and without "
                           "the saved revision. If only validation or test observation changes, "
                           "move to pending with an empty commit and explain the transition in "
                           "the reply. A next_steps note alone cannot trigger isolated Build. "
                           "Use ready_for_build_retry when the prerequisite is live and ready.")
        contactable = bool(row.get("reporter_user_id") and not row.get("automatic"))
        result = checked_result(conversation_turn(repo, prompt, None, row, job, api, False, security_review=True), contactable,
                                current_state=row.get("feedback_state"), scheduled_followup=job["source"] == "followup")
        if result.get("game_id") or result["scope"] == "game_change":
            raise ReviewResultError("Platform review cannot change a game")
        verify_authority(result, {**policy, "preauthorized": False, "explicitly_authorized": approved,
                                  "authorization_pending": policy["authorization_pending"] and not automatic_approval})
        effect = result.pop("same_game_effect", None)
        retry_requested = result.pop("ready_for_build_retry", False) is True
        if resume_game or check_platform_effect:
            record_revision_effect(result, effect, game=resume_game)
        else:
            result.pop("player_result_before", None)
            result.pop("player_result_after", None)
        if resume_game and retry_requested and (result["state"] != "pending" or result["commit"]):
            raise ReviewResultError(GAME_EFFECT_ERROR)
        if delegated and result["state"] == "pending_owner":
            raise ReviewResultError("Delegated platform review requested an owner decision")
        if result["state"] == "pending_owner":
            if (verifying_approved_proposal or verifying_with_standing_approval) and not result["commit"]:
                # Keep the inherited revision available for investigation without treating it as the fix.
                result.update(
                    state="pending", scope="no_change",
                    message="The remaining live checks are pending with our team.",
                    next_steps=(f"Confirm whether the previously tracked revision {commit} changed the "
                                "reported behavior before restoring release tracking. "
                                + result["next_steps"]),
                )
            elif verifying_approved_proposal and result["commit"] == commit:
                result.update(state="pending_verification", scope="substantial", message="",
                              changes_summary=result["changes_summary"] or row.get("changes_summary") or "")
        if automatic_approval and result["state"] == "pending_owner":
            published = result["commit"]
            if published:
                if published == commit and row.get("feedback_state") == "pending_verification":
                    result["changes_summary"] = result["changes_summary"] or row.get("changes_summary") or ""
                result.update(state="pending_verification", commit=published,
                              next_steps="Verify the published fix on the live website. "
                                         "Remaining work outside the approved proposal: " + result["next_steps"])
            else:
                result = {**disposition("Review found work outside the approved proposal."),
                          "investigation": result["investigation"], "rationale": result["rationale"],
                          "next_steps": result["next_steps"]}
        verify_publication(repo, result, api)
        if retry_requested and resume_game and not result["commit"]:
            result["retry_build"] = True
        result.update(platform_proposal=proposal, resume_game=resume_game)
        return result


def restricted_turn(state, config, job, row, api, policy, *, delegated=False, build_verification="", retry_build=False):
    if policy["authorization_declined"]:
        return disposition("The proposed change was declined. No changes were made.")
    if policy["authorization_pending"] and not auto_approves(row):
        return disposition("A trusted decision is still pending.", state="pending_owner",
                           next_steps=row.get("approval_question") or "Review the proposed change.")
    # A pending proposal normally returns to its reviewer. Only the scheduled
    # retry (including its polls) can exercise the prerequisite through Build.
    proposal = row.get("platform_proposal")
    retry_build = (retry_build and proposal and row.get("resume_game") and row.get("feedback_state") == "pending"
                   and (not proposal["major"] or delegated or auto_approves(row) or policy["explicitly_authorized"]))
    if not retry_build and row.get("platform_proposal") and row.get("feedback_state") in (
            "pending_owner", "pending", "pending_verification"):
        return platform_review(state, config, job, row, api, policy, row["platform_proposal"],
                               row.get("resume_game", False), delegated=delegated)
    approve_game = bool(policy["explicitly_authorized"] and row.get("game_approval"))
    try:
        reply = api.request("/admin/bug-reports/" + review.report_id(row["id"]) + "/build",
                            method="POST", body={"version": row["updated_at"], **({"delegate_game": True} if delegated else {}),
                                                 "approve_game": approve_game})
    except TimeoutError:
        raise BuildRequestTransportError(timed_out=True) from None
    except urllib.error.URLError as exc:
        raise BuildRequestTransportError(timed_out=isinstance(exc.reason, TimeoutError)) from None
    except RuntimeError as exc:
        # A rolling deploy can put the dispatcher ahead of the loopback server.
        # Leave the job queued. Never fall back to direct review.
        if str(exc) != "Bug-report API returned HTTP 404":
            raise
        if job["attempts"] >= 40:
            raise BuildRouteUnavailable() from None
        with queue.database(state) as db:
            eligible_at = time.time() + 30
            changed = db.execute(
                """UPDATE jobs SET due=?,retry_due=?,build_poll_due=NULL,attempts=attempts+1,error=?
                   WHERE seq=? AND finished IS NULL""",
                (eligible_at, eligible_at, "Build poll: HTTP 404", job["seq"]),
            )
            if changed.rowcount and job["error"] != "Build poll: HTTP 404":
                queue.log_event(db, job["seq"], "Build poll: HTTP 404, retry in 30s", eligible_at=eligible_at)
        return None
    stage = reply["stage"]
    if stage == "running":
        # Release the dispatch slot while the existing builder handles its lease.
        with queue.database(state) as db:
            eligible_at = time.time() + 10
            changed = db.execute("""UPDATE jobs SET due=?,build_poll_due=?,retry_due=NULL
                WHERE seq=? AND finished IS NULL""", (eligible_at, eligible_at, job["seq"]))
            if changed.rowcount:
                # Keep prolonged polling visible across batches without logging every response.
                last_poll = db.execute("""SELECT eligible_at, created FROM activity WHERE job=?
                    AND kind IN ('Build poll: running', 'Build poll: still running')
                    ORDER BY id DESC LIMIT 1""", (job["seq"],)).fetchone()
                if last_poll is None:
                    queue.log_event(db, job["seq"], "Build poll: running", eligible_at=eligible_at)
                else:
                    last_due = last_poll["eligible_at"]
                    if last_due is None:
                        last_due = last_poll["created"] + 10
                    if eligible_at - last_due >= BUILD_POLL_ACTIVITY_INTERVAL:
                        queue.log_event(db, job["seq"], "Build poll: still running", eligible_at=eligible_at)
        return None
    if stage == "superseded":
        finish(state, job, event="review superseded")
        return None
    if stage == "too_long":
        return disposition("You can continue in this conversation.", state="pending_user", too_long=False)
    if stage == "proposal":
        return platform_review(state, config, job, row, api, policy, reply["proposal"],
                               bool(delegated or reply.get("game_id") or reply.get("draft_name")), delegated=delegated)
    message = reply["message"]
    published_version = reply.get("published_game_version") if reply.get("version") == row["updated_at"] else None
    publication = None
    if type(published_version) is int and published_version > 0 and reply.get("game_id"):
        publication = {"game_id": reply["game_id"], "version": published_version}
        if stage == "failed":
            stage = "ready"
            message = "Build saved the game update before its final reply was interrupted."
    if stage == "approval":
        if delegated:
            raise ReviewResultError("Delegated game unexpectedly requested approval")
        if approve_game:
            # Keep the new decision scoped to Build's exact question. The request
            # flag alone cannot tell us which permissions Build actually applied.
            result = disposition(
                "Build paused again after an earlier approval. A reviewer needs to check "
                "whether this step needs separate approval or an internal fix.",
                state="pending_owner", next_steps=message, game_approval=True)
            result["investigation"] = (
                "Build requested approval again after the worker sent the approval flag. "
                "Compare the new request with the approved scope before deciding. If already "
                "covered, investigate the approval handoff and editing restrictions before retrying.")
            return result
        return disposition("A trusted reviewer needs to approve this game change.", state="pending_owner",
                           next_steps=message, game_approval=True)
    if delegated and stage in ("awaiting_reply", "failed"):
        # Persisted Build outcomes carry the report version. Access and
        # authority failures returned directly by the route do not.
        if stage == "failed" and reply.get("version") == row["updated_at"]:
            next_steps = ("Review the Build blocker and determine the internal repair "
                          "needed before trying publication and the requested checks again.")
            if build_verification:
                next_steps += "\n\nAfter publication, carry out the verification plan:\n" + build_verification
            return disposition(
                message, state="pending", links=reply.get("links", []),
                next_steps=next_steps,
            )
        if stage == "failed" or not contains_question(message):
            return disposition(message, links=reply.get("links", []))
    if stage in ("awaiting_reply", "failed"):
        return disposition(message, state="pending_user", next_steps=message, links=reply.get("links", []))
    if stage not in ("answered", "ready"):
        raise ReviewResultError("Unexpected Build result")
    if stage == "ready" and "published_game_version" in reply and publication is None:
        next_steps = "Review why Build finished without publishing a change."
        if build_verification:
            next_steps += "\n\nAfter publication, carry out the verification plan:\n" + build_verification
        return disposition("Build finished without publishing a game update.",
                           state="pending" if delegated else "pending_user",
                           next_steps=next_steps, links=reply.get("links", []))
    result: dict[str, Any] = disposition(message, links=reply.get("links", []))
    if stage == "ready":
        # Older Build results only report the stage.
        published = "Build reported publication complete."
        if publication:
            published = f"Build published game {publication['game_id']} version {publication['version']}."
            result["build_publication"] = publication
        verification = "This update has no results for the requested behavior or a live play check."
        suffix = f"\n\n{verification}"
        if len(message) + len(suffix) > FEEDBACK_MESSAGE_LIMIT:
            message = message[:FEEDBACK_MESSAGE_LIMIT - len(suffix) - 1].rstrip() + "…"
        result.update(message=message + suffix,
                      changes_summary=published,
                      investigation=f"{published} {verification}",
                      rationale=f"{published} {verification}")
        if build_verification:
            result.update(state="pending", score=None, next_steps=build_verification)
    return result


def investigate(state, config, job, row, evidence, api):
    policy = review.with_review_policy(config, row, review.authorizations(state, config))["_review_policy"]
    if row["status"] == "escalated" and row.get("approval_requested_at") and not has_decision(row):
        policy["explicitly_authorized"] = False
    manual = bool(policy["preauthorized"] and row.get("reporter_user_id") and not row.get("automatic"))
    eligible = manual and not policy.get("authorization_pending") and not policy.get("authorization_declined")
    direct = eligible and not row.get("platform_proposal") and not row.get("game_approval")
    verification_seq = None
    if (eligible and row.get("feedback_state") in ("pending", "pending_verification")
            and row.get("platform_proposal")
            and row.get("resume_game") and row.get("feedback_run") and job["source"] == "audit"):
        # An audit can also move a verification back to pending when it
        # identifies a prerequisite. Preserve the matching handoff across
        # that transition, but always reassess Build readiness.
        with queue.database(state) as db:
            scheduled = db.execute("""SELECT seq, input FROM jobs WHERE report=? AND event=?
                AND source='followup' AND finished IS NULL AND prepared IS NULL""",
                (row["id"], "follow:" + row["feedback_run"])).fetchone()
        if scheduled:
            handoff = json.loads(scheduled["input"])
            if row["feedback_state"] == "pending" or (
                    row.get("commit") and handoff.get("verification_commit") == row["commit"]):
                evidence = {**evidence, "version": handoff.get("version"), "delegated_by": handoff.get("delegated_by"),
                            "build_verification": handoff.get("build_verification", "")}
                if row["feedback_state"] == "pending_verification":
                    verification_seq = scheduled["seq"]
    # This is the worker's durable job input, never a client-supplied report field.
    delegated = bool(eligible and evidence.get("delegated_by") == row["reporter_user_id"]
                     and evidence.get("version") == row["updated_at"])
    retry_build = (evidence.get("retry_build") is True and job["source"] == "followup"
                   and evidence.get("version") == row["updated_at"])
    if delegated:
        result = restricted_turn(state, config, job, row, api, policy, delegated=True, retry_build=retry_build,
                                 build_verification=evidence.get("build_verification", ""))
    elif direct:
        result = trusted_turn(state, config, job, row, evidence, api, policy)
        if result["state"] == "delegate_game":
            build_verification = result["next_steps"]
            # Save before the first poll. Recovery and later polls must not invoke
            # the general agent again or silently authorize a different turn.
            with queue.database(state) as db:
                evidence = {**evidence, "version": row["updated_at"], "delegated_by": row["reporter_user_id"],
                            "build_verification": build_verification}
                changed = db.execute("UPDATE jobs SET input=? WHERE seq=? AND report=? AND finished IS NULL",
                                     (json.dumps(evidence), job["seq"], row["id"]))
                if not changed.rowcount:
                    return None
                queue.log_event(db, job["seq"], "game delegated")
            delegated = True
            result = restricted_turn(state, config, job, row, api, policy, delegated=True,
                                     build_verification=build_verification)
    else:
        result = restricted_turn(state, config, job, row, api, policy, retry_build=retry_build)
    if result is not None and row.get("too_long"):
        result["too_long"] = False
    if result is None:
        return None
    prepared = {"result": result, "expected": row["updated_at"], "status": row["status"], "trusted": direct}
    if delegated:
        prepared["delegated_by"] = row["reporter_user_id"]
        if verification_seq is not None and result["state"] == "pending":
            # Keep the exact predecessor across recovery after the status write.
            prepared["replaced_verification"] = verification_seq
        if evidence.get("build_verification"):
            prepared["build_verification"] = evidence["build_verification"]
    return prepared


def trusted_turn(state, config, job, row, evidence, api, policy):
    policy["authorization_required"] = policy["authorization_pending"] or policy["authorization_declined"]
    contactable = True
    # History is a file the agent can read in sections across compactions.
    turns = []
    total = row.get("turn_count", 0)
    while len(turns) < total:
        page = api.request("/admin/bug-reports/" + row["id"] + "/events?after=" + str(len(turns)))
        if not page["items"] or page["total"] != total:
            raise ReviewResultError("Conversation changed during review")
        turns.extend(page["items"])
    thread = None

    with queue.database(state) as db:
        history = [dict(r) for r in db.execute("""SELECT source,input,prepared,delivery,delivered FROM jobs
            WHERE report=? AND finished IS NOT NULL ORDER BY seq DESC LIMIT 20""", (row["id"],))]
    with agent.checkout(config, state) as repo:
        attachments, images = attachment_evidence(api, row, turns, repo.parent)
        evidence_file = repo.parent / "evidence.json"
        evidence_file.write_text(json.dumps({"report": row, "policy": policy, "trigger": evidence,
                                            "source": job["source"], "history_newest_first": history,
                                            "portal_conversation": turns, "attachments": attachments,
                                            "reporter_can_reply": contactable}))
        policy_path = REFERENCE / agent.POLICY
        prompt = agent.agent_text("feedback/trusted", report=row["id"], reporter=row.get("reporter_user_id"),
                                  policy=policy_path, evidence=evidence_file)
        initial_update = (contactable and row["status"] == "open"
                          and row.get("feedback_state") in (None, "investigating")
                          and not row.get("investigation_announced")
                          and job["source"] != "followup")
        response = conversation_turn(repo, prompt, thread, row, job, api, initial_update,
                                     images=images, allow_delegation=True)
        if response.get("state") == "delegate_game":
            if (response.get("scope") != "game_change" or response.get("commit")
                    or response.get("game_id") or response.get("changes_summary")):
                raise ReviewResultError("Delegate before selecting or modifying a game")
            next_steps = response.get("next_steps", "")
            if not isinstance(next_steps, str) or len(next_steps) > 4500:
                raise ReviewResultError("Invalid result field next_steps")
            return {"state": "delegate_game", "next_steps": next_steps.strip()}
        result = checked_result(
            response, contactable,
            handled_reply=job["source"] == "reply" and (row["status"] == "handled" or row.get("reply_to_handled", False)),
            current_state=row.get("feedback_state"),
            scheduled_followup=job["source"] == "followup",
        )
        if result.get("game_id") or result["scope"] == "game_change":
            raise ReviewResultError("Game changes require the isolated handoff")
        verify_authority(result, policy)
        if requires_revision_effect(row):
            record_revision_effect(result, result.pop("revision_effect", None))
        verify_publication(repo, result, api)
        return result


def read_report_for_review(api, identifier):
    try:
        return api.get(identifier, include_deleted=True)
    except TimeoutError:
        raise ReportReadTransportError(timed_out=True) from None
    except urllib.error.URLError as exc:
        raise ReportReadTransportError(timed_out=isinstance(exc.reason, TimeoutError)) from None


FULL_REVIEW_SECONDS = 8 * 60 * 60


def deployed_followup(config, api, job, row, evidence):
    # Only a scheduled, version-matched check of the same fix can use the
    # lightweight path. New input, retries and ongoing Build work take precedence.
    commit = evidence.get("verification_commit")
    if (job["source"] != "followup" or not evidence.get("verification_delay")
            or evidence.get("version") != row["updated_at"] or row.get("status") != "handling"
            or row.get("feedback_state") != "pending_verification"
            or not commit or commit != row.get("commit") or job["attempts"]
            or job["build_poll_due"] is not None or job["retry_due"] is not None
            or evidence.get("delegated_by") or evidence.get("build_publication")):
        return False
    live = review.live_web_revision(api)
    return bool(live and review.includes_revision(config, commit, live))


def process(state, config, job):
    with queue.database(state) as db:
        # Time each worker attempt, including failures before review preparation.
        # A schedule marker only applies to the due used at dispatch.
        scheduled_by = None
        if job["build_poll_due"] == job["due"]:
            scheduled_by = "build_running"
        elif job["retry_due"] == job["due"]:
            scheduled_by = "retry"
        queue.log_event(db, job["seq"], "worker attempt started", eligible_at=job["due"],
                        scheduled_by=scheduled_by)
    api = review.BugAPI(config)
    row = read_report_for_review(api, job["report"])
    if row.get("status") == "deleted":
        cancel_report(state, job["report"])
        return
    evidence = json.loads(job["input"])
    if job["source"] == "owner_reply":
        finish(state, job)
        return
    if (row.get("status") == "escalated" and not has_decision(row) and row.get("feedback_run") != job["run"]
            and not (row.get("platform_proposal") and auto_approves(row))):
        finish(state, job, event="awaiting approval")
        return
    saved = json.loads(job["prepared"]) if job["prepared"] else None
    if not saved and evidence.get("version", row["updated_at"]) != row["updated_at"]:
        finish(state, job, event="review superseded")
        return
    deployed = not saved and deployed_followup(config, api, job, row, evidence)
    now = time.time()
    deadline = evidence.get("full_review_due", 0)
    if deployed and now < deadline <= now + FULL_REVIEW_SECONDS:
        due = min(now + queue.FOLLOWUP_SECONDS, deadline)
        with queue.database(state) as db:
            changed = db.execute("""UPDATE jobs SET due=? WHERE seq=? AND due=?
                                    AND finished IS NULL AND prepared IS NULL""", (due, job["seq"], job["due"]))
            if changed.rowcount:
                queue.log_event(db, job["seq"], "fix still live", eligible_at=due)
        return
    with queue.database(state) as db:
        if not db.execute("SELECT 1 FROM activity WHERE job=? AND kind='review started'", (job["seq"],)).fetchone():
            queue.log_event(db, job["seq"], "review started")
    if not saved:
        if row.get("reporter_user_id") and not row.get("automatic") and row["status"] == "open" and not row.get("feedback_state"):
            api.request("/admin/bug-reports/" + row["id"] + "/investigation",
                        method="POST", body={"version": row["updated_at"]})
        saved = investigate(state, config, job, row, evidence, api)
        if saved is None:
            return
        # Anchor only after a full review that started with this fix live.
        # A later unrelated deployment does not invalidate its ancestry.
        if (deployed and saved["result"]["state"] == "pending_verification"
                and saved["result"]["commit"] == evidence["verification_commit"]):
            saved["full_review_due"] = time.time() + FULL_REVIEW_SECONDS
    result = saved["result"]
    unreachable = (result["state"] == "pending_user" and row.get("feedback_run") != job["run"]
                   and (row.get("automatic") or not row.get("reporter_user_id"))
                   and saved["expected"] == row["updated_at"])
    if unreachable:
        # Also repair a prepared result recovered after a worker restart.
        # A platform review may have cleared an inherited tooling revision.
        # Only the commit accepted by the player-effect check can be tracked.
        fix = result.get("commit")
        if not fix and not result.get("resume_game") and not result.get("platform_proposal"):
            fix = row.get("commit")
        result.update(state="pending_verification" if fix else "pending", commit=fix or "",
                      message="", score=None,
                      next_steps=("No reporter reply channel. Verify the published fix on the live website."
                                  if fix else "Review the available evidence internally without asking for a reply."))
        if fix and not result.get("changes_summary"):
            result["changes_summary"] = row.get("changes_summary") or ""
    if not job["prepared"] or unreachable:
        with queue.database(state) as db:
            db.execute("UPDATE jobs SET prepared=? WHERE seq=?", (json.dumps(saved), job["seq"]))
    stage = result["state"]
    if row.get("feedback_run") != job["run"]:
        current = read_report_for_review(api, job["report"])
        if current.get("status") == "deleted":
            cancel_report(state, job["report"])
            return
        if current["updated_at"] != saved["expected"]:
            # Use the arrivals key so a reply seen during review is queued only once.
            if current.get("changed_by") == "reporter":
                schedule_report(state, current)
            finish(state, job, event="review superseded")
            return
        if stage == "acknowledged" and row["status"] == "handled":
            # The incoming evidence and reviewed disposition are already in the job ledger.
            finish(state, job)
            return
        contactable = bool(current.get("reporter_user_id") and not current.get("automatic"))
        # Older prepared results may carry text even when there is no reporter reply path.
        message = result.get("message", result.get("email", "")) if contactable else ""
        analysis_summary = result.get("analysis_summary", "")[:2000] if contactable else ""
        notes = (f"Investigation\n{result['investigation']}\n\nNext steps\n{result['next_steps'] or 'None'}")
        change = {"expected_updated_at": saved["expected"], "expected_status": saved["status"],
                  "status": "handled" if stage == "acknowledged" else agent.STATES[stage], "resolution": notes, "changes_summary": result["changes_summary"],
                  "commit": result["commit"] or None, "rollout_verified": stage == "verified",
                  "feedback": {**{k: result[k] for k in ("game", "links", "game_approval", "platform_proposal",
                                                          "resume_game", "too_long") if k in result},
                               "run": job["run"], "state": stage, "message": message, "approval_question": result["next_steps"][:500] if stage == "pending_owner" else "",
                               "analysis_summary": analysis_summary, "reproduced": result.get("reproduced", False), "score": result["score"], "rationale": result["rationale"]}}
        if stage == "pending_owner":
            row = submit_approval(api, current, change)
        else:
            row = api.request("/admin/bug-reports/" + row["id"] + "/status", method="POST", body=change)
        if not isinstance(row, dict) or row.get("feedback_run") != job["run"]:
            raise RuntimeError("Report write was not confirmed")
    if stage == "pending_owner" and row.get("feedback_state") == "closed":
        stage = "closed"  # Includes crash recovery after a duplicate was saved.
    followup = {"version": row["updated_at"]}
    # A platform proposal can resume Build. A ready game awaiting verification
    # needs a trusted review of the live release instead of another Build poll.
    if result.get("resume_game"):
        if stage == "pending" and result.get("retry_build"):
            followup["retry_build"] = True
        if saved.get("delegated_by"):
            followup["delegated_by"] = saved["delegated_by"]
        if saved.get("build_verification"):
            followup["build_verification"] = saved["build_verification"]
    if stage in ("closed", "verified"):
        review.complete_authorization(state, config, row["id"])
        if stage == "verified" and result.get("resume_game"):
            with queue.database(state) as db:
                queue.enqueue(db, row["id"], "resume:" + job["run"], "followup",
                              followup)
    if stage in ("pending", "pending_verification"):
        delay = queue.FOLLOWUP_SECONDS
        priority = 5
        delay_key = "verification_delay" if stage == "pending_verification" else "pending_delay"
        publication = result.get("build_publication")
        if not publication and not saved.get("delegated_by"):
            publication = evidence.get("build_publication")
        if publication:
            followup["build_publication"] = publication
        with queue.database(state) as db:
            scheduled = None
            if stage == "pending_verification":
                followup["verification_commit"] = result["commit"]
                if saved.get("full_review_due"):
                    followup["full_review_due"] = saved["full_review_due"]
            if (job["source"] == "followup" and delay_key in evidence
                    and evidence.get("verification_commit") == followup.get("verification_commit")):
                priority = 10
            followup[delay_key] = delay
            if job["source"] == "audit" and saved.get("replaced_verification"):
                # A Build prerequisite starts a new phase. Retire the matching
                # verification without inheriting its deadline or priority.
                scheduled = db.execute("""SELECT seq, prepared FROM jobs
                    WHERE seq=? AND report=? AND source='followup' AND finished IS NULL
                        AND json_extract(input, '$.version')=?""",
                    (saved["replaced_verification"], row["id"], saved["expected"])).fetchone()
            elif job["source"] == "audit":
                # An audit changes the version even when it only repairs the handoff.
                # Carry over the live schedule for the same phase and fix.
                delay_path = "$." + delay_key
                scheduled = db.execute("""SELECT seq, due, priority, prepared, input FROM jobs
                    WHERE report=? AND source='followup'
                        AND finished IS NULL
                        AND json_extract(input, '$.version')=?
                        AND json_extract(input, '$.verification_commit') IS ?
                        AND json_type(input, ?)='integer'
                    ORDER BY due, seq LIMIT 1""",
                    (row["id"], saved["expected"], followup.get("verification_commit"),
                     delay_path)).fetchone()
                if scheduled:
                    scheduled_input = json.loads(scheduled["input"])
                    # An audit trigger contains findings only. Keep the release
                    # being checked unless the audit delegated a fresh Build.
                    if not saved.get("delegated_by"):
                        scheduled_publication = scheduled_input.get("build_publication")
                        if not publication and scheduled_publication:
                            followup["build_publication"] = scheduled_publication
                        if stage == "pending_verification" and "full_review_due" in scheduled_input:
                            followup.setdefault("full_review_due", scheduled_input["full_review_due"])
                    delay = min(queue.FOLLOWUP_SECONDS, max(0, scheduled["due"] - time.time()))
                    priority = scheduled["priority"]
            # Recovery of a prepared review can take most of the eight-hour
            # window. Keep the normal poll interval but honor its original deadline.
            if "full_review_due" in followup:
                delay = min(delay, max(0, followup["full_review_due"] - time.time()))
            queue.enqueue(db, row["id"], "follow:" + job["run"], "followup", followup,
                          delay=delay, priority=priority)
            if scheduled and not scheduled["prepared"] and saved["expected"] != followup["version"]:
                # The replacement owns this schedule. Retire the stale predecessor
                # in the same transaction so it never needs a dispatch slot.
                finish_job(db, scheduled["seq"], event="review superseded")
    finish(state, job)


def failed(state, job, phase, exc):
    error = phase + ": " + type(exc).__name__
    if isinstance(exc, ReviewResultError):
        error += ": " + str(exc)
    elif isinstance(exc, agent.ReviewCodexTimeout):
        error = f"{phase}: CodexTimeout ({exc.stage})"
    elif isinstance(exc, agent.ReviewTurnIncomplete):
        error += f" ({exc.reason})"
    elif isinstance(exc, BuildRouteUnavailable):
        error = "Build poll: HTTP 404, using capped backoff"
    elif isinstance(exc, BuildRequestTransportError):
        error = "Build request: transport timeout" if exc.timed_out else "Build request: transport error"
    elif isinstance(exc, ReportReadTransportError):
        error = "Report detail read: transport timeout" if exc.timed_out else "Report detail read: transport error"
    elif isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError):
        error += " (timeout)"
    elif isinstance(exc, RuntimeError) and str(exc).startswith("Bug-report API returned HTTP "):
        error += " " + str(exc).split()[-1]
    delay = min(1800, 15 * 2 ** min(job["attempts"], 7))
    with queue.database(state) as db:
        eligible_at = time.time() + delay
        changed = db.execute("""UPDATE jobs SET attempts=attempts+1,error=?,due=?,retry_due=?,build_poll_due=NULL
            WHERE seq=? AND finished IS NULL""", (error, eligible_at, eligible_at, job["seq"]))
        if not changed.rowcount:
            return
        queue.log_event(db, job["seq"], error, eligible_at=eligible_at)
    print(f"feedback {job['run']} {error}, retry in {delay}s", flush=True)


def dispatch(state, config):
    active = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            for identifier, (job, future) in list(active.items()):
                if future.done():
                    try:
                        future.result()
                    except Exception as exc:
                        failed(state, job, "review", exc)
                    del active[identifier]
            if len(active) < 2:
                with queue.database(state) as db:
                    # Reserve one slot for live arrivals when catching up on historical work.
                    limit = 0 if any(j["priority"] > 0 for j, _ in active.values()) else 10
                    sql = """SELECT * FROM jobs WHERE finished IS NULL AND due<=? AND priority<=?
                             AND report NOT IN (SELECT value FROM json_each(?))
                             ORDER BY priority,seq LIMIT 1"""
                    job = db.execute(sql, (time.time(), limit, json.dumps(list(active)))).fetchone()
                if job:
                    active[job["report"]] = job, pool.submit(process, state, config, job)
                    continue
            time.sleep(0.5)


def attach_audit_evidence(api, packet, directory):
    """Keep report IDs private and share only server-approved, batch-local snapshots."""
    snapshots = {}
    failures = 0
    for event in packet:
        identifier = event.pop("report")
        if identifier not in snapshots:
            snapshots[identifier] = None
            try:
                body = api.request("/admin/bug-reports/" + review.report_id(identifier) + "/audit")
            except (OSError, RuntimeError, ValueError):
                # A failed lookup must never fall back to unrestricted report detail.
                failures += 1
                continue
            if isinstance(body, dict) and isinstance(body.get("trusted_report"), dict):
                path = directory / f"trusted-{len(snapshots)}.json"
                path.write_text(json.dumps(body["trusted_report"]))
                path.chmod(0o400)
                snapshots[identifier] = path.name
        if snapshots[identifier]:
            event["trusted_report_file"] = snapshots[identifier]
    print(f"Audit evidence: {sum(bool(v) for v in snapshots.values())} trusted reports, "
          f"{failures} unavailable lookups", flush=True)


def schedule_audit_revisit(db, run, finding):
    # The review may have finished while the evaluator was reading the ledger.
    completed = db.execute("SELECT report, source FROM jobs WHERE run=? AND finished IS NOT NULL",
                           (run,)).fetchone()
    if not completed:
        return
    report = completed["report"]
    if completed["source"] == "audit":
        # Re-auditing an audit can replace the same verification every hour.
        # Use its own still-queued follow-up for a full review at the original
        # deadline. Never turn a Build poll, retry or prepared result into a review.
        changed = db.execute("""UPDATE jobs
            SET input=json_set(json_remove(input, '$.full_review_due'), '$.findings', ?)
            WHERE report=? AND event=? AND source='followup' AND due>?
              AND finished IS NULL AND prepared IS NULL AND attempts=0
              AND build_poll_due IS NULL AND retry_due IS NULL
              AND json_type(input, '$.verification_delay')='integer'
              AND json_type(input, '$.verification_commit')='text'
              AND NOT EXISTS (SELECT 1 FROM activity WHERE job=jobs.seq AND kind='worker attempt started')
            RETURNING seq, due""", (finding, report, "follow:" + run, time.time())).fetchone()
        if changed:
            queue.log_event(db, changed["seq"], "audit revisit scheduled", eligible_at=changed["due"])
            return
    queue.enqueue(db, report, "audit:" + run, "audit", {"findings": finding}, priority=5)


def evaluate(state, config):
    with queue.database(state) as db:
        after = queue.cursor(db, "audit") or 0
        end = db.execute("SELECT coalesce(max(id), 0) FROM activity").fetchone()[0]
    if end <= after:
        print("No new feedback activity", flush=True)
    # Bound the expensive part (distinct reviews and trusted snapshots) separately
    # from repeated activity on the same jobs. Never filter events out of a batch.
    batch_size = AUDIT_EVENT_LIMIT
    retry_through = after
    while after < end:
        if after >= retry_through:
            batch_size = AUDIT_EVENT_LIMIT
        with queue.database(state) as db:
            snapshot_at = time.time()
            rows = db.execute("""SELECT a.id AS event_id,a.kind,a.created,a.eligible_at,
                a.scheduled_by,j.run,j.report,
                j.source,j.attempts,j.finished,j.delivered,j.due,j.priority,? AS snapshot_at
                FROM activity a JOIN jobs j ON j.seq=a.job WHERE a.id>? AND a.id<=? ORDER BY a.id LIMIT ?""",
                (snapshot_at, after, end, batch_size))
            packet = []
            known = {}
            for row in rows:
                # Stop at the first unseen run past the limit. The cursor can
                # advance only through a contiguous prefix of the ledger.
                if row["run"] not in known and len(known) >= AUDIT_RUN_LIMIT:
                    break
                item = dict(row)
                packet.append(item)
                known[item["run"]] = item
            rows.close()
        with agent.checkout(config, state) as repo:
            path = repo.parent / "activity.json"
            attach_audit_evidence(review.BugAPI(config), packet, path.parent)
            path.write_text(json.dumps(packet))
            prompt = agent.agent_text("feedback/audit", path=path, count=len(known))
            try:
                result = agent.invoke(repo, "\n\n".join((
                    prompt, AUDIT_EVIDENCE_INSTRUCTIONS, "\n".join(known),
                )), agent.AUDIT)
            except CodexSessionLost:
                if len(packet) <= 1:
                    raise
                # A killed session leaves the audit cursor unchanged. Reduce
                # the evidence per session and checkpoint only validated results.
                retry_through = max(retry_through, packet[-1]["event_id"])
                batch_size = len(packet) // 2
                print(f"Audit session lost; retrying with up to {batch_size} events", flush=True)
                continue
        reviews = result["reviews"]
        if (not isinstance(result["findings"], str) or not result["findings"].strip() or
                not isinstance(result["changes"], str) or not isinstance(reviews, list)
                or any(not isinstance(r, dict) or not isinstance(r.get("finding"), str) or not r["finding"].strip()
                       or type(r.get("revisit")) is not bool for r in reviews)
                or [r.get("run") for r in reviews] != list(known)):
            raise ValueError("Audit did not cover each run in packet order")
        with queue.database(state) as db:
            for review_item in reviews:
                run = review_item["run"]
                if not review_item["revisit"]:
                    continue
                schedule_audit_revisit(db, run, review_item["finding"])
            db.execute("INSERT INTO audits VALUES(?,?)", (time.time(), json.dumps(result)))
            after = packet[-1]["event_id"]
            queue.checkpoint(db, "audit", after)
        print(f"Evaluated {len(packet)} feedback events", flush=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=review.DEFAULT_STATE)
    parser.add_argument("command", choices=["serve", "evaluate", "recover"])
    args = parser.parse_args()
    state = args.state_dir
    config = review.configuration(state)
    queue.initialize(state)
    if args.command == "recover":
        api = review.BugAPI(config)
        for identifier in json.load(sys.stdin):
            schedule_report(state, api.get(review.report_id(identifier), include_deleted=True))
        return
    with (state / ("feedback-" + args.command + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "evaluate":
            evaluate(state, config)
            return
        queue.release_daily_jobs(state)
        threading.Thread(target=send_approval_reminders, args=(state, config), daemon=True).start()
        tasks = [("arrivals", lambda: arrivals(state, config))]
        for name, action in tasks:
            threading.Thread(target=retry_loop, args=(name, action), daemon=True).start()
        dispatch(state, config)


if __name__ == "__main__":
    main()
