"""Account-scoped feedback sessions, approvals, and transactional inbox updates."""
import uuid

from game_platform.tests.test_bug_report_quotas import verified_user
from game_platform.tests.test_bug_reports import AUTH, api, payload, store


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
    assert api.client.get(pending, auth=AUTH).status_code == 404
    trust = f"/admin/report-trust/{verified}?trusted=true"
    assert api.client.put(trust).status_code == 401
    assert api.client.put(trust, auth=AUTH).json() == {"trusted": True}
    assert api.client.get(path, auth=AUTH).json()["trusted_reporter"] is True
    assert not api.client.get(path, auth=AUTH).json().get("mail_stage")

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
        assert api.client.post(start, auth=AUTH, json={"version": initial["updated_at"]}).is_success
    assert api.request("GET", "/me/feedback", as_user=reporter).json()["items"][0]["state"] == "investigating"
    assert api.request("GET", path + "/events", as_user=reporter).json() == {
        "items": [], "total": 0, "state": "investigating"}
    reply = {"id": str(uuid.uuid4()), "text": "It happens after reopening the menu."}
    assert api.request("POST", path + "/messages", as_user=other, json=reply).status_code == 404
    for _ in range(2):
        assert api.request("POST", path + "/messages", as_user=reporter, json=reply).is_success
    assert api.client.post(start, auth=AUTH, json={"version": initial["updated_at"]}).status_code == 409
    assert api.request("GET", path, as_user=reporter).json()["state"] == "open"
    row = api.client.get("/admin/bug-reports/" + identifier, auth=AUTH).json()
    result = api.client.post("/admin/bug-reports/" + identifier + "/status", auth=AUTH, json={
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


def test_only_google_linked_owner_decides_the_current_proposal(api):
    from game_platform.config import BugReportConfig
    owner = verified_user(api, "Owner", "google")
    reporter = api.new_user("Player")
    api.client.app.state.bug_report_config = BugReportConfig(feedback_owner_id=owner,
                                                             feedback_approval_thread=uuid.uuid4())
    identifier = api.request("POST", "/bug-reports", as_user=reporter, json=payload()).json()["id"]
    path = "/admin/bug-reports/" + identifier
    row = api.client.get(path, auth=AUTH).json()
    result = api.client.post(path + "/status", auth=AUTH, json={"status": "escalated", "resolution": "Needs a decision.",
        "expected_updated_at": row["updated_at"], "expected_status": row["status"],
        "feedback": {"run": str(uuid.uuid4()), "state": "pending_owner", "score": 4, "rationale": "Product change",
                     "approval_question": "Change the menu for all players?", "message": "Waiting for a decision."}})
    assert result.is_success, result.text
    proposals = "/me/feedback-approvals"
    item = api.request("GET", proposals, as_user=owner).json()["items"][0]
    assert item["proposal"] == "Change the menu for all players?"
    assert api.request("GET", "/me/feedback", as_user=owner).json()["trusted"] is True
    choice = {"decision": "approved", "version": item["updated_at"]}
    assert api.request("POST", proposals + "/" + identifier, as_user=reporter, json=choice).status_code == 403
    assert api.request("POST", proposals + "/" + identifier, as_user=owner, json=choice).is_success
    assert api.request("POST", proposals + "/" + identifier, as_user=owner, json=choice).status_code == 409
    assert api.request("GET", proposals, as_user=owner).json()["items"] == []
