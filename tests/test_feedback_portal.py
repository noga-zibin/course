"""Account-scoped feedback sessions, approvals, and transactional inbox updates."""
import base64
from dataclasses import replace
from io import BytesIO
import uuid
from datetime import datetime, timezone

from PIL import Image

from game_platform.tests.test_bug_report_quotas import verified_user
from game_platform.tests.test_bug_reports import api, payload, store


def test_manual_reports_create_no_email_and_trust_is_private(api):
    verified = verified_user(api, "Reporter", "email")
    for identity, automatic in ((None, False), (api.new_user("Guest"), False),
                                (verified, True), (verified, False)):
        result = api.request("POST", "/bug-reports", as_user=identity,
                             json={**payload(), "automatic": automatic})
        assert result.status_code == 201
    identifier = result.json()["id"]
    path = "/admin/bug-reports/" + identifier
    pending = "/admin/report-mail/receipt"
    assert api.local.get(pending, headers={"X-Automation-Name": "codex-reviewer"}).status_code == 404
    trust = f"/admin/report-trust/{verified}?trusted=true"
    assert api.client.put(trust).status_code == 401
    assert api.local.put(trust, headers={"X-Automation-Name": "codex-reviewer"}).json() == {"trusted": True}
    assert api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()["trusted_reporter"] is True
    assert not api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json().get("mail_stage")

def test_audit_rechecks_reporter_trust_and_only_returns_manual_text(api):
    headers = {"X-Automation-Name": "codex-reviewer"}
    reporter = verified_user(api, "Reviewer", "email")
    trust = f"/admin/report-trust/{reporter}"
    form = payload(diagnostics={"trusted_reporter": True, "private": "omitted"})
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=form).json()["id"]
    path = f"/admin/bug-reports/{identifier}/audit"
    assert api.client.get(path).status_code == 401
    assert api.local.get(path, headers=headers).json() is None
    assert api.local.put(trust + "?trusted=true", headers=headers).is_success
    thread = f"/me/feedback/{identifier}"
    reply = {"id": str(uuid.uuid4()), "text": "Correction from the reporter"}
    assert api.request("POST", thread + "/messages", as_user=reporter, json=reply).is_success
    evidence = api.local.get(path, headers=headers).json()["trusted_report"]
    assert evidence["text"] == form["text"]
    assert evidence["timeline"][0]["text"] == reply["text"]
    assert not {"id", "user", "reporter_user_id", "attachments", "screenshot", "diagnostics"} & evidence.keys()
    automatic = api.request("POST", "/bug-reports", as_user=reporter,
                            json=payload(automatic=True)).json()["id"]
    assert api.local.get(f"/admin/bug-reports/{automatic}/audit", headers=headers).json() is None
    assert api.local.put(trust + "?trusted=false", headers=headers).is_success
    assert api.local.get(path, headers=headers).json() is None
    assert api.local.put(trust + "?trusted=true", headers=headers).is_success
    assert api.request("DELETE", thread, as_user=reporter).is_success
    assert api.local.get(path, headers=headers).json() is None


def test_audit_recognizes_verified_owner_but_excludes_guest_reports(api):
    from game_platform.config import BugReportConfig
    owner = verified_user(api, "Owner", "google")
    guest = api.new_user("Guest")
    api.client.app.state.bug_report_config = BugReportConfig(feedback_owner_id=owner)
    headers = {"X-Automation-Name": "codex-reviewer"}
    assert api.local.put(f"/admin/report-trust/{guest}?trusted=true", headers=headers).is_success
    for reporter in (owner, guest):
        identifier = api.request("POST", "/bug-reports", as_user=reporter, json=payload()).json()["id"]
        response = api.local.get(f"/admin/bug-reports/{identifier}/audit", headers=headers)
        assert response.is_success
        if reporter == owner:
            assert response.json()["trusted_report"]["text"] == payload()["text"]
        else:
            assert response.json() is None


def test_private_thread_replies_transitions_and_notification(api):
    reporter = api.new_user("Reporter")
    other = api.new_user("Other")
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=payload()).json()["id"]
    path = "/me/feedback/" + identifier
    assert api.request("GET", "/me/feedback", as_user=reporter).json()["items"][0]["id"] == identifier
    assert api.request("GET", "/me/feedback", as_user=other).json()["items"] == []
    assert api.request("GET", path, as_user=other).status_code == 404
    assert api.request("GET", path + "/events", as_user=other).status_code == 404
    assert api.client.get(path).status_code == 401
    start = "/admin/bug-reports/" + identifier + "/investigation"
    initial = api.request("GET", path, as_user=reporter).json()
    assert initial["state"] == "open"
    for _ in range(2):
        assert api.local.post(start, headers={"X-Automation-Name": "codex-reviewer"}, json={"version": initial["updated_at"]}).is_success
    assert api.request("GET", "/me/feedback", as_user=reporter).json()["items"][0]["state"] == "investigating"
    assert api.request("GET", path + "/events", as_user=reporter).json() == {
        "items": [], "total": 0, "state": "investigating"}
    reply = {"id": str(uuid.uuid4()), "text": "It happens after reopening the menu."}
    assert api.request("POST", path + "/messages", as_user=other, json=reply).status_code == 404
    for _ in range(2):
        assert api.request("POST", path + "/messages", as_user=reporter, json=reply).is_success
    assert api.local.post(start, headers={"X-Automation-Name": "codex-reviewer"}, json={"version": initial["updated_at"]}).status_code == 409
    assert api.request("GET", path, as_user=reporter).json()["state"] == "open"
    row = api.local.get("/admin/bug-reports/" + identifier, headers={"X-Automation-Name": "codex-reviewer"}).json()
    result = api.local.post("/admin/bug-reports/" + identifier + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json={
        "status": "handling", "resolution": "Private engineering notes.", "expected_status": row["status"],
        "expected_updated_at": row["updated_at"], "feedback": {"run": str(uuid.uuid4()), "state": "pending",
        "score": 2, "rationale": "Private assessment.", "message": "We reproduced the menu issue.",
        "reproduced": True}})
    assert result.is_success, result.text
    events = api.request("GET", path + "/events", as_user=reporter).json()
    assert events["total"] == 2
    assert [e["text"] for e in events["items"]] == [reply["text"], "We reproduced the menu issue."]
    assert "Private" not in str(events)
    assert api.request("GET", path, as_user=reporter).json()["screenshot"] == payload()["screenshot"]
    inbox = api.platform._store.get_user(reporter).notifications
    assert [n.url for n in inbox if n.event == "feedback"] == ["/portal#feedback=" + identifier]
    assert not any(n.event == "feedback" for n in api.platform._store.get_user(other).notifications)
    assert api.request("GET", "/me/feedback-approvals", as_user=reporter).status_code == 403


def test_feedback_attachments_are_private_and_available_to_the_reviewer(api):
    reporter = api.new_user("Reporter")
    other = api.new_user("Other")
    screenshot = BytesIO()
    Image.new("RGB", (90, 45), "orange").save(screenshot, format="PNG")
    image = {"name": "board.png", "mime": "image/png", "data": base64.b64encode(screenshot.getvalue()).decode()}
    form = {**payload(screenshot=None), "attachments": [image]}
    sent = api.request("POST", "/bug-reports", as_user=reporter, json=form)
    assert sent.status_code == 201
    identifier = sent.json()["id"]
    path = "/me/feedback/" + identifier
    message = {"id": str(uuid.uuid4()), "text": "What is in this screenshot?", "attachments": [image]}
    for _ in range(2):
        assert api.request("POST", path + "/messages", as_user=reporter, json=message).is_success
    items = api.request("GET", path + "/events", as_user=reporter).json()["items"]
    assert len(items) == 1 and items[0]["attachments"] == [{"name": "board.png", "mime": "image/png"}]
    for key in ("initial", message["id"]):
        attachment = f"/attachments/{key}/0"
        assert api.request("GET", path + attachment, as_user=reporter).content == screenshot.getvalue()
        assert api.request("GET", path + attachment, as_user=other).status_code == 404
        result = api.local.get("/admin/bug-reports/" + identifier + attachment, headers={"X-Automation-Name": "codex-reviewer"}).json()
        assert result["contents"][0]["url"].startswith("data:image/jpeg;base64,")


def test_background_feedback_checks_are_silent_until_the_phase_changes(api):
    reporter = api.new_user("Reporter")
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=payload()).json()["id"]
    admin = "/admin/bug-reports/" + identifier
    events = "/me/feedback/" + identifier + "/events"
    attention = "/users/me/attention"
    commit = "a" * 40

    def investigate():
        row = api.local.get(admin, headers={"X-Automation-Name": "codex-reviewer"}).json()
        response = api.local.post(admin + "/events", headers={"X-Automation-Name": "codex-reviewer"}, json={
            "id": str(uuid.uuid4()), "state": "investigating", "text": "Checking the reported behavior.",
            "at": datetime.now(timezone.utc).isoformat(), "expected_updated_at": row["updated_at"],
        })
        assert response.is_success, response.text

    def review(state, status, message, *, revision=None):
        row = api.local.get(admin, headers={"X-Automation-Name": "codex-reviewer"}).json()
        run = str(uuid.uuid4())
        response = api.local.post(admin + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json={
            "status": status, "resolution": "Private notes for " + run,
            "expected_status": row["status"], "expected_updated_at": row["updated_at"],
            "commit": revision, "rollout_verified": state == "verified",
            "feedback": {"run": run, "state": state, "message": message, "score": 4,
                         "rationale": "Private assessment"},
        })
        assert response.is_success, response.text
        assert response.json()["feedback_run"] == run
        assert response.json()["resolution"] == "Private notes for " + run

    investigate()
    investigate()
    review("pending", "handling", "More investigation.")
    review("pending_verification", "handling", "Fixed and awaiting verification.", revision=commit)
    investigate()
    review("pending_verification", "handling", "The app release is still pending.", revision=commit)
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 0
    review("pending_user", "open", "Please confirm the fix on your device.", revision=commit)
    summary = api.request("GET", "/me/feedback", as_user=reporter).json()["items"][0]
    assert summary["state"] == "pending_user" and summary["verification_requested"] is True
    assert "commit" not in summary and "release_commit" not in summary
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 0
    inbox = api.request("GET", "/users/me/notifications", as_user=reporter).json()["items"]
    assert inbox[0]["title"] == "Fix ready to verify"
    assert inbox[0]["url"] == "/portal#feedback=" + identifier
    review("pending_user", "open", "Which browser did you use?")
    summary = api.request("GET", "/me/feedback", as_user=reporter).json()["items"][0]
    assert summary["state"] == "pending_user" and summary["verification_requested"] is False
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 1
    inbox = api.request("GET", "/users/me/notifications", as_user=reporter).json()["items"]
    assert inbox[0]["title"] == "Reply requested"
    assert inbox[0]["url"] == "/portal#feedback=" + identifier
    api.ok("POST", f"/users/me/notifications/{inbox[0]['id']}/clear", as_user=reporter)
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 0
    assert api.ok("GET", "/me/feedback", as_user=reporter)["items"][0]["state"] == "pending_user"
    review("verified", "handled", "The fix is live in production.", revision=commit)
    assert api.ok("GET", attention, as_user=reporter)["feedback"] == 0

    result = api.request("GET", events, as_user=reporter).json()
    assert result["state"] == "verified"
    assert [item["state"] for item in result["items"]] == [
        "investigating", "pending_verification", "pending_user", "pending_user", "verified"]
    notifications = api.platform._store.get_user(reporter).notifications
    assert len([entry for entry in notifications if entry.event == "feedback"]) == 5


def test_trusted_reviewer_decides_the_current_proposal(api):
    from game_platform.config import BugReportConfig
    owner = verified_user(api, "Owner", "google")
    reporter = verified_user(api, "Player", "email")
    reviewer = verified_user(api, "Trusted reviewer", "email")
    trust = f"/admin/report-trust/{reviewer}"
    assert api.local.put(trust + "?trusted=true", headers={"X-Automation-Name": "codex-reviewer"}).is_success
    api.client.app.state.bug_report_config = BugReportConfig(feedback_owner_id=owner,
                                                             feedback_approval_thread=uuid.uuid4())
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=payload()).json()["id"]
    path = "/admin/bug-reports/" + identifier
    row = api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()
    result = api.local.post(path + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json={"status": "escalated", "resolution": "Needs a decision.",
        "expected_updated_at": row["updated_at"], "expected_status": row["status"],
        "feedback": {"run": str(uuid.uuid4()), "state": "pending_owner", "score": 4, "rationale": "Product change",
                     "approval_question": "Change the menu for all players?", "message": "Waiting for a decision."}})
    assert result.is_success, result.text
    # Login changes after submission should be visible only to reviewers.
    user = api.platform._store.get_user(reporter)
    google = replace(user.linked_accounts[0], kind="google", identifier="private-subject",
                     provider_profile={"email": "player@example.test", "email_verified": True,
                                       "display_name": "Provider name", "private": "omit"})
    api.platform._store.put_user(replace(user, display_name="Current player", linked_accounts=(*user.linked_accounts, google)))
    proposals = "/me/feedback-approvals"
    item = api.request("GET", proposals, as_user=owner).json()["items"][0]
    assert item["proposal"] == "Change the menu for all players?"
    requester = item["requester"]
    assert requester["id"] == reporter and requester["display_name"] == "Current player"
    assert requester["logins"] == [{"kind": "email", "emails": [f"{reporter}@example.test"]},
                                    {"kind": "google", "emails": ["player@example.test"], "display_name": "Provider name"}]
    assert "password" not in requester
    assert "requester" not in api.ok("GET", "/me/feedback/" + identifier, as_user=reporter)
    assert api.ok("GET", proposals + "/" + identifier, as_user=reviewer)["requester"] == requester
    assert api.request("GET", "/me/feedback", as_user=owner).json()["trusted"] is True
    choice = {"decision": "approved", "version": item["updated_at"]}
    assert api.request("POST", proposals + "/" + identifier, as_user=reporter, json=choice).status_code == 403
    detail = proposals + "/" + identifier
    attention = "/users/me/attention"
    assert "approvals" not in api.ok("GET", attention, as_user=reporter)
    assert api.ok("GET", attention, as_user=reviewer)["approvals"] == 1
    for suffix in ("", "/events", "/attachments/initial/0"):
        assert api.request("GET", detail + suffix, as_user=reporter).status_code == 403
    assert api.request("GET", "/me/feedback/" + identifier, as_user=reviewer).status_code == 404
    assert api.ok("GET", detail, as_user=reviewer)["screenshot"] == payload()["screenshot"]
    assert api.ok("GET", detail + "/events", as_user=reviewer)["items"][0]["text"] == "Waiting for a decision."
    assert api.request("POST", detail, as_user=reviewer, json={**choice, "version": "stale"}).status_code == 409
    assert api.request("POST", detail, as_user=reviewer, json=choice).is_success
    assert api.local.get(path + "/audit", headers={"X-Automation-Name": "codex-reviewer"}).json() is None
    assert api.local.get(path, headers={"X-Automation-Name": "codex-reviewer"}).json()["authorization"]["recorded_by"] == "portal-approver:" + reviewer
    assert api.request("POST", detail, as_user=owner, json=choice).status_code == 409
    assert api.request("GET", detail + "/events", as_user=reviewer).status_code == 404
    assert api.ok("GET", proposals, as_user=owner)["items"] == []
    assert api.ok("GET", attention, as_user=reviewer)["approvals"] == 0
    assert api.local.put(trust + "?trusted=false", headers={"X-Automation-Name": "codex-reviewer"}).is_success
    assert api.request("GET", proposals, as_user=reviewer).status_code == 403


def test_delete_stops_writes_and_preserves_private_evidence(api):
    reporter, other = api.new_user("Reporter"), api.new_user("Other")
    body = payload()
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=body).json()["id"]
    path = "/me/feedback/" + identifier
    admin = "/admin/bug-reports/" + identifier
    status = {"status": "handling", "resolution": "Review started"}
    assert api.local.post(admin + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json=status).is_success
    assert api.client.delete(path).status_code == 401
    assert api.request("DELETE", path, as_user=other).status_code == 404
    for _ in range(2):
        assert api.request("DELETE", path, as_user=reporter).json() == {"state": "deleted"}
    assert api.request("GET", "/me/feedback", as_user=reporter).json()["items"] == []
    assert api.request("GET", path, as_user=reporter).status_code == 404
    assert api.request("GET", path + "/events", as_user=reporter).status_code == 404
    assert api.request("POST", path + "/messages", as_user=reporter,
                       json={"id":str(uuid.uuid4()),"text":"Late reply"}).status_code == 404
    assert api.local.post(admin + "/status", headers={"X-Automation-Name": "codex-reviewer"}, json=status).status_code == 409
    record = api.local.get(admin, headers={"X-Automation-Name": "codex-reviewer"}).json()
    assert record["status"] == record["workflow_stage"] == "deleted" and record["text"] == body["text"]
    turns = api.local.get(admin + "/events", headers={"X-Automation-Name": "codex-reviewer"}).json()["items"]
    assert [event["state"] for event in turns] == ["handling", "deleted"]
    assert all(n.read_at for n in api.platform._store.get_user(reporter).notifications if n.event == "feedback")


def test_old_context_limit_allows_replies_and_a_fresh_request(api):
    reporter = api.new_user("Reporter")
    body = {"build": True, "text": "Help"}
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=body).json()["id"]
    row = api.platform._store.get_bug_report(identifier)
    status = api.local.post("/admin/bug-reports/" + identifier + "/status",
        headers={"X-Automation-Name": "codex-reviewer"}, json={
            "status": "handled", "expected_status": "open", "expected_updated_at": row["updated_at"],
            "resolution": "Context limit reached",
            "feedback": {"run": str(uuid.uuid4()), "state": "closed", "score": 0, "rationale": "Limit",
                         "too_long": True, "message": "This conversation is too long."}})
    assert status.is_success
    path = "/me/feedback/" + identifier
    assert not api.ok("GET", path, as_user=reporter)["too_long"]
    assert not api.ok("GET", path + "/events", as_user=reporter)["too_long"]
    assert api.request("POST", path + "/messages", as_user=reporter,
                       json={"id": str(uuid.uuid4()), "text": "Another"}).is_success
    assert api.request("POST", "/bug-reports", as_user=reporter, json=body).json()["id"] != identifier


def test_previous_limit_stays_reopened_when_trust_changes(api):
    headers = {"X-Automation-Name": "codex-reviewer"}
    reporter = verified_user(api, "Reviewer", "email")
    trust = f"/admin/report-trust/{reporter}"
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=payload()).json()["id"]
    row = api.platform._store.get_bug_report(identifier)
    path = "/me/feedback/" + identifier
    assert api.local.post("/admin/bug-reports/" + identifier + "/status", headers=headers, json={
        "status": "handled", "expected_status": "open", "expected_updated_at": row["updated_at"],
        "resolution": "Old limit", "feedback": {"run": str(uuid.uuid4()), "state": "closed",
            "score": 0, "rationale": "Limit", "too_long": True, "message": "Old limit"}}).is_success
    reply = {"id": str(uuid.uuid4()), "text": "Continue here"}
    assert api.local.put(trust + "?trusted=true", headers=headers).is_success
    assert not api.ok("GET", path, as_user=reporter)["too_long"]
    assert not api.ok("GET", path + "/events", as_user=reporter)["too_long"]
    assert api.local.put(trust + "?trusted=false", headers=headers).is_success
    assert api.request("POST", path + "/messages", as_user=reporter, json=reply).is_success
    assert not api.platform._store.get_bug_report(identifier)["too_long"]
    assert api.ok("GET", path + "/events", as_user=reporter)["total"] == 2
