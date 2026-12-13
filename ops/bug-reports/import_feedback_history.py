"""Import confirmed pre-portal review activity without notifying reporters."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import uuid

import feedback_queue as queue
import review


def run(state):
    api = review.BugAPI(review.configuration(state))
    with queue.database(state) as db:
        rows = db.execute("""SELECT j.*, EXISTS(SELECT 1 FROM jobs f WHERE f.event='follow:' || j.run) AS followed
            FROM jobs j WHERE j.finished IS NOT NULL AND j.prepared IS NOT NULL ORDER BY j.finished""").fetchall()
    count = 0
    for job in rows:
        prepared = json.loads(job["prepared"])
        if "message" in prepared["result"] or not prepared.get("user"):
            continue
        key = "portal-import/" + job["run"]
        with queue.database(state) as db:
            if queue.cursor(db, key):
                continue
        try:
            row = api.get(job["report"])
        except RuntimeError as error:
            if not str(error).endswith("HTTP 404"):
                raise
            continue
        if row.get("automatic") or row.get("reporter_user_id") != prepared["user"]:
            continue
        request_path = "/admin/bug-reports/" + job["report"] + "/events"
        incoming = json.loads(job["input"])
        if job["source"] == "reply" and incoming.get("anchor") == job["report"]:
            # A former digest could reference multiple reports. Only its original thread owns the reply.
            text = re.split(r"(?im)^\s*(?:>|On .+wrote:\s*$|-----Original Message-----)",
                            incoming.get("text", ""), maxsplit=1)[0].strip()
            with queue.database(state) as db:
                arrival = db.execute("SELECT min(created) FROM activity WHERE job=? AND kind='queued'",
                                     (job["seq"],)).fetchone()[0]
            if text and arrival:
                api.request(request_path, method="POST", body={
                    "id": str(uuid.uuid5(uuid.NAMESPACE_URL, key + "/reply")), "role": "reporter",
                    "state": "open", "text": text[:4000], "historical": True,
                    "at": datetime.fromtimestamp(arrival, timezone.utc).isoformat()})
                count += 1
        delivery = json.loads(job["delivery"] or "{}")
        if delivery or job["followed"] or row.get("feedback_run") == job["run"]:
            message = delivery.get("text", "") if delivery.get("kind") == "reporter" and job["delivered"] else ""
            event = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, key)), "state": prepared["result"]["state"],
                     "text": message, "at": datetime.fromtimestamp(job["finished"], timezone.utc).isoformat(),
                     "historical": True}
            api.request(request_path, method="POST", body=event)
            count += 1
        with queue.database(state) as db:
            queue.checkpoint(db, key, True)
    print(f"Imported {count} historical feedback updates")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=review.DEFAULT_STATE)
    run(parser.parse_args().state_dir)
