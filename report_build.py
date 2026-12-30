"""Run a single report version through the existing leased, isolated Build queue."""
import datetime as dt
from dataclasses import replace
import json

from game_platform import achievements, core_rewards
import secrets
import time

from google.cloud.firestore_v1.base_query import FieldFilter

from game_platform import agent_attachments as media
from game_platform.game_builder_catalog import normalized
from game_platform.query_store import retry_transaction


LEASE_SECONDS = 480
LEASE_ALERT_GRACE = 60
QUEUE_ALERT_SECONDS = 3600


class BuildDeleted(Exception):
    """The conversation was deleted, superseded or claimed by another worker."""


def current(report, version):
    return (report and not report.get("tombstone") and report["status"] != "deleted"
            and report["updated_at"] == version)


class ReportBuild:
    """Only leases live in game_builds. Reports own all history and results."""

    def __init__(self, store):
        self.store = store

    def ref(self, identifier):
        # Keep the existing job key stable across rolling worker reloads.
        return self.store.ref("game_builds", json.dumps(["", identifier]))

    def backfill_creators(self, limit=50):
        """One resumable page of pre-attribution Build accounts per idle pass."""
        store = self.store
        checkpoint = store.ref("migration", "build_game_creators_v1")
        with store.atomic():
            state = store.raw_get(checkpoint) or {}
            if state.get("complete"):
                return True
            docs = store._query("users", after=state.get("after"), limit=limit)
            for doc in docs:
                data = doc.to_dict()
                if data.get("tombstone"):
                    continue
                user = store._decode("users", data, doc.reference)
                ids = user.created_game_ids
                if not ids:
                    continue
                # Older merges kept Build history only on the retired account.
                creator = store.get_user(user.replaced_by_user_id) if user.replaced_by_user_id else user
                if not creator or creator.deletion_started_at:
                    continue
                if creator.id != user.id:
                    combined = tuple(dict.fromkeys((*creator.created_game_ids, *ids)))
                    if combined != creator.created_game_ids:
                        store.put_user(replace(creator, created_game_ids=combined,
                                               badge_dates={**user.badge_dates, **creator.badge_dates}))
                for game_id in ids:
                    store.set_game_creator(game_id, creator.id, previous=user.id)
            complete = len(docs) < limit
            store.raw_put(checkpoint, {"complete": complete, "after": docs[-1].id if docs else None})
            return complete

    def due(self):
        query = self.store.collection("game_builds").where(
            filter=FieldFilter("lease_until", "<=", time.time())).order_by("lease_until")
        return (job for doc in query.limit(5).stream() if (job := doc.to_dict()).get("report_version"))

    def take_stalled_alerts(self):
        now = time.time()
        query = self.store.collection("game_builds").where(
            filter=FieldFilter("lease_until", "<=", now - LEASE_ALERT_GRACE))
        for doc in query.stream():
            candidate = doc.to_dict()
            if not self.is_stalled(candidate, now):
                continue
            with self.store.atomic():
                current = self.store.raw_get(doc.reference)
                if not current or not self.is_stalled(current, now):
                    continue
                current["stall_alerted"] = True
                self.store.raw_put(doc.reference, current)
            yield current["id"], current["stage"]

    @staticmethod
    def is_stalled(row, now):
        if (not row.get("report_version") or row.get("stall_alerted")
                or row.get("stage") in {"ready", "awaiting_reply", "answered", "failed"}):
            return False
        if row["stage"] == "queued" and not row.get("lease"):
            return row["updated_at"] <= now - QUEUE_ALERT_SECONDS
        return row["lease_until"] <= now - LEASE_ALERT_GRACE

    def claim(self, identifier):
        ref = self.ref(identifier)
        with self.store.atomic():
            row = self.store.raw_get(ref)
            now = time.time()
            if not row or not row.get("report_version") or row["lease_until"] > now:
                return None
            row = {**row, "lease": secrets.token_hex(16), "lease_until": now + LEASE_SECONDS}
            self.store.raw_put(ref, row)
            return row

    def trusted_reporter(self, report, settings):
        from game_platform.bug_reports import can_review_feedback
        identifier = report.get("reporter_user_id")
        if (settings is None or not identifier or report.get("automatic")
                or (report.get("authorization") or {}).get("decision") == "declined"
                or report.get("status") == "escalated"):
            return None
        user = self.store.get_user(identifier)
        return identifier if can_review_feedback(user, settings) and user.id == identifier else None

    def poll(self, identifier, version, *, approve_game=False, delegate_game=False, settings=None):
        header = self.store.ref("bug_reports", identifier)
        job = self.ref(identifier)
        with self.store.atomic():
            report = self.store.raw_get(header)
            if not current(report, version):
                return {"stage": "superseded"}
            delegated_by = self.trusted_reporter(report, settings) if delegate_game else None
            if delegate_game and not delegated_by:
                return {"stage": "failed", "message": "This request no longer has trusted game access."}
            result = self.store.raw_get(header.collection("body").document("build-result"))
            if result and result["version"] == version:
                if delegated_by and result.get("delegated_by") != delegated_by:
                    return {"stage": "failed", "message": "The request changed authority. Please submit it again."}
                return {k: v for k, v in result.items() if k != "delegated_by"}
            active = self.store.raw_get(job)
            if (delegated_by and active and active.get("report_version") == version
                    and active.get("delegated_by") != delegated_by):
                return {"stage": "failed", "message": "The request changed authority. Please submit it again."}
            if not active or active.get("report_version") != version:
                now = time.time()
                row = {"id": identifier, "report_version": version,
                       "turn": report.get("turn_count", 0),
                       "lease_until": now, "updated_at": now, "stage": "queued",
                       "game_id": report.get("game_id"), "title": report.get("game_name", ""),
                       "draft_name": report.get("draft_name"),
                       "read_only": bool(report.get("automatic") or not report.get("reporter_user_id"))}
                if delegated_by:
                    row["delegated_by"] = delegated_by
                if (approve_game and row["game_id"] and report.get("game_approval")
                        and report["status"] == "escalated"
                        and (report.get("authorization") or {}).get("decision") == "approved"):
                    row["approved_game_change"] = True
                self.store.raw_put(job, row)
            return {"stage": "running"}

    def usage_context(self, row, ledger):
        report = self.store.raw_get(self.store.ref("bug_reports", row["id"]))
        if not current(report, row["report_version"]):
            raise BuildDeleted()
        if report.get("reporter_user_id") and not report.get("automatic"):
            feature = "game_build" if report.get("build") else "feedback"
            return ledger.context(report["reporter_user_id"], feature, row["id"], "review")
        return None

    def messages(self, row):
        identifier = row["id"]
        report = self.store.get_bug_report(identifier)
        if not current(report, row["report_version"]):
            self.update(row, stage="superseded", message="")
            raise BuildDeleted()
        first = {"id": "initial", "role": "user", "text": report["text"],
                 "attachments": report.get("attachments", []),
                 "report": {key: report.get(key) for key in (
                     "automatic", "created_at", "diagnostics", "status", "changes_summary", "commit")}}
        # Account identity and balances are unnecessary even for a diagnostic.
        user = report.get("user") or {}
        first["report"]["user"] = {key: user[key] for key in ("locale", "is_guest") if key in user}
        if not report.get("diagnostics") and not report.get("screenshot"):
            first["report"] = {}
        if row.get("read_only"):
            first["report"]["reporter_can_reply"] = False
        if row.get("approved_game_change"):
            first["approved_game_change"] = report["approval_question"]
        if row.get("draft_name"):
            first["draft_name"] = row["draft_name"]
        if report.get("screenshot"):
            first["media"] = [{"name": "Report screenshot", "contents": [
                {"type": "image", "url": report["screenshot"]}]}]
        messages = [first]
        # Bound host memory and initial prompt size independently of conversation age.
        total = report.get("turn_count", 0)
        after = max(0, total - 32)
        if after:
            messages.append({"id": "gap", "role": "assistant", "attachments": [],
                             "text": f"[{after} earlier turns omitted. Never infer approval or new scope.]"})
        while after < total:
            page = self.store.feedback_events(identifier, after, None)
            if not page or not page["items"]:
                self.update(row, stage="superseded", message="")
                raise BuildDeleted()
            after += len(page["items"])
            for turn in page["items"]:
                messages.append({"id": turn["id"], "attachments": turn.get("attachments", []),
                                 "role": "user" if turn["role"] == "reporter" else "assistant",
                                 "text": turn.get("text") or turn["state"]})
        self.hydrate_attachments(identifier, messages)
        return messages

    def hydrate_attachments(self, id, messages):
        remaining = media.MAX_ATTACHMENTS
        for turn in reversed(messages):
            for index, _ in enumerate(turn["attachments"][:remaining]):
                file = self.store.feedback_attachment(id, turn["id"], index, None)
                if file is None:  # A reopened report can have expired attachments.
                    continue
                turn.setdefault("media", []).append({"name": file["name"], "contents": media.model_content(file)})
                remaining -= 1

    def stage(self, row):
        job = self.store._read_doc(self.ref(row["id"]))
        if not job or job.get("lease") != row["lease"]:
            raise BuildDeleted()
        return job["stage"]

    def publication_job(self, identifier, submission, *, settings=None):
        """Called inside the same transaction that will save the game and conversation."""
        job = self.store.raw_get(self.ref(identifier))
        report = self.store.raw_get(self.store.ref("bug_reports", identifier))
        target = submission.get("game_id")
        if (not job or not job.get("lease") or job.get("lease_until", 0) <= time.time()
                or job.get("stage") != "play_tests" or job.get("read_only", True)
                or not current(report, job["report_version"])
                or report.get("automatic") or not report.get("reporter_user_id")
                or report.get("game_id") != target or job.get("game_id") != target
                or job.get("submission_id") != submission["id"]
                or job.get("reviewed_hash") != submission["inputs_hash"]
                or job.get("reviewed_lease") != job["lease"]):
            raise ValueError("The reviewed submission no longer belongs to an active Build request.")
        if job.get("delegated_by") and self.trusted_reporter(report, settings) != job["delegated_by"]:
            raise ValueError("Trusted game access changed during review.")
        if target is None and (not report.get("draft_name")
                               or normalized(report["draft_name"]) != normalized(submission["game_name"])):
            raise ValueError("The new game does not match the Build conversation.")
        return job

    def update(self, row, *, stage, message=None, links=None, **changes):
        job = self.ref(row["id"])
        header = self.store.ref("bug_reports", row["id"])

        def update_owned_job():
            active = self.store.raw_get(job)
            if not active or active.get("lease") != row["lease"]:
                raise BuildDeleted()
            report = self.store.raw_get(header)
            if current(report, row["report_version"]):
                previous = active["stage"]
                if "reviewed_hash" in changes:
                    changes["reviewed_lease"] = active["lease"]
                # A new design has a draft name and no existing game. Editing
                # a catalog game never grants authorship to the requester.
                designing = stage == "designing" and changes.get("draft_name")
                publishing = stage == "ready" and changes.get("game_id") and report.get("draft_name")
                if (designing or publishing) and report.get("reporter_user_id") and not report.get("automatic"):
                    user = self.store.get_user(report["reporter_user_id"])
                    if user and not user.replaced_by_user_id and not user.deletion_started_at:
                        day = core_rewards.day_ny(dt.datetime.now(dt.timezone.utc))
                        user = achievements.award(user, day, "design")
                        if publishing:
                            self.store.set_game_creator(changes["game_id"], user.id)
                            ids = tuple(dict.fromkeys((*user.created_game_ids, changes["game_id"])))
                            user = achievements.award(replace(user, created_game_ids=ids), day, "publish")
                        self.store.put_user(user)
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
                    # Always check cancellation and ownership. A long match
                    # needs only a periodic renewal for an unchanged submission.
                    if (stage == previous == "play_tests" and active["lease_until"] > now + LEASE_SECONDS - 30
                            and all(active.get(k) == v for k, v in changes.items())):
                        return previous
                    self.store.raw_put(job, {**active, **changes, "stage": stage,
                                            "lease_until": now + LEASE_SECONDS, "updated_at": now})
                else:
                    result = {"stage": stage, "message": message[:4000], "version": row["report_version"],
                              "proposal": changes.get("proposal"), "links": links or [],
                              "game_id": report.get("game_id"), "draft_name": report.get("draft_name")}
                    if active.get("delegated_by"):
                        result["delegated_by"] = active["delegated_by"]
                    if "published_game_version" in active:
                        result["published_game_version"] = active["published_game_version"]
                    self.store.raw_put(header.collection("body").document("build-result"), result)
                    self.store.raw_put(job, None)
                return previous
            self.store.raw_put(job, None)

        previous = retry_transaction(self.store, update_owned_job)
        if previous is None:
            raise BuildDeleted()
        return previous
