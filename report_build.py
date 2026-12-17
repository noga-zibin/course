"""Run a single report version through the existing leased, isolated Build queue."""
import time

from game_platform import agent_attachments as media
from game_platform.build_policy import ConversationLimit
from game_platform.game_builder import BuildDeleted, Conversations, LEASE_SECONDS


def current(report, version):
    return (report and not report.get("tombstone") and report["status"] != "deleted"
            and report["updated_at"] == version)


class ReportBuild(Conversations):
    # An empty owner cannot be an authenticated account. Only a lease/pointer
    # lives in game_builds. Results follow report retention under its body.
    def poll(self, identifier, version, *, approve_game=False):
        header = self.store.ref("bug_reports", identifier)
        job = self.ref("", identifier)
        with self.store.atomic():
            report = self.store.raw_get(header)
            if not current(report, version):
                return {"stage": "superseded"}
            result = self.store.raw_get(header.collection("body").document("build-result"))
            if result and result["version"] == version:
                return result
            active = self.store.raw_get(job)
            if not active or active.get("report_version") != version:
                now = time.time()
                row = {"owner": "", "id": identifier, "request_id": version, "report_version": version,
                       "lease_until": now, "updated_at": now, "stage": "queued",
                       "game_id": report.get("game_id"), "title": report.get("game_name", ""),
                       "draft_name": report.get("draft_name"),
                       "read_only": bool(report.get("automatic") or not report.get("reporter_user_id"))}
                if (approve_game and row["game_id"] and report.get("game_approval")
                        and report["status"] == "escalated"
                        and (report.get("authorization") or {}).get("decision") == "approved"):
                    row["approved_game_change"] = True
                self.store.raw_put(job, row)
            return {"stage": "running"}

    def messages(self, owner, row, before=None):
        identifier = row["id"]
        report = self.store.get_bug_report(identifier)
        if not current(report, row["report_version"]):
            self.update(row, stage="superseded", message="")
            raise BuildDeleted()
        # Never silently drop the initial request or earlier corrections.
        if report.get("turn_count", 0) > 128:
            raise ConversationLimit()
        first = {"id": "initial", "role": "user", "text": report["text"],
                 "attachments": report.get("attachments", []),
                 "report": {key: report.get(key) for key in (
                     "automatic", "created_at", "diagnostics", "user", "status", "changes_summary", "commit")}}
        if not report.get("diagnostics") and not report.get("screenshot"):
            first["report"] = {}
        if row.get("approved_game_change"):
            first["approved_game_change"] = report["approval_question"]
        if row.get("draft_name"):
            first["draft_name"] = row["draft_name"]
        if report.get("screenshot"):
            first["media"] = [{"name": "Report screenshot", "contents": [
                {"type": "image", "url": report["screenshot"]}]}]
        messages = [first]
        while len(messages) <= report.get("turn_count", 0):
            page = self.store.feedback_events(identifier, len(messages) - 1, None)
            if not page or not page["items"]:
                self.update(row, stage="superseded", message="")
                raise BuildDeleted()
            for turn in page["items"]:
                messages.append({"id": turn["id"], "attachments": turn.get("attachments", []),
                                 "role": "user" if turn["role"] == "reporter" else "assistant",
                                 "text": turn.get("text") or turn["state"]})
        return {"messages": messages}

    def hydrate_attachments(self, owner, id, messages):
        remaining = media.MAX_ATTACHMENTS
        for turn in reversed(messages):
            for index, _ in enumerate(turn["attachments"][:remaining]):
                file = media.require_media(self.store.feedback_attachment(id, turn["id"], index, None))
                turn.setdefault("media", []).append({"name": file["name"], "contents": media.model_content(file)})
                remaining -= 1

    def update(self, row, *, stage, message=None, links=None, **changes):
        job = self.ref("", row["id"])
        header = self.store.ref("bug_reports", row["id"])
        with self.store.atomic():
            active = self.store.raw_get(job)
            if not active or active.get("lease") != row["lease"]:
                raise BuildDeleted()
            report = self.store.raw_get(header)
            if current(report, row["report_version"]):
                previous = active["stage"]
                if changes.get("game_id"):
                    if report.get("game_id") and report["game_id"] != changes["game_id"]:
                        raise BuildDeleted()
                    report.update(game_id=changes["game_id"], game_name=changes["title"], draft_name=None)
                elif changes.get("draft_name"):
                    report["draft_name"] = changes["draft_name"]
                if report.get("build_stage") != stage or changes.get("game_id") or changes.get("draft_name"):
                    report["build_stage"] = stage
                    self.store.raw_put(header, report)
                if message is None:
                    now = time.time()
                    self.store.raw_put(job, {**active, **changes, "stage": stage,
                                            "lease_until": now + LEASE_SECONDS, "updated_at": now})
                else:
                    result = {"stage": stage, "message": message[:4000], "version": row["report_version"],
                              "proposal": changes.get("proposal"), "links": links or [],
                              "game_id": report.get("game_id"), "draft_name": report.get("draft_name")}
                    self.store.raw_put(header.collection("body").document("build-result"), result)
                    self.store.raw_put(job, None)
                return previous
            self.store.raw_put(job, None)
        raise BuildDeleted()
