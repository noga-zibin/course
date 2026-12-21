"""Emit deployment errors to the same Cloud Logging stream as the API."""
import json
from pathlib import Path
import sys


def report_failure(project, rule):
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/logging.write"])
    payload = {"logName": f"projects/{project}/logs/game_platform", "resource": {"type": "global"},
               "entries": [{"severity": "ERROR", "jsonPayload": {"event": "resource_limit",
                            "rule": rule, "occurrences": 1}}]}
    AuthorizedSession(credentials).post("https://logging.googleapis.com/v2/entries:write",
                                        json=payload, timeout=10).raise_for_status()


if __name__ == "__main__":
    project = sys.argv[2] if len(sys.argv) > 2 else json.loads(
        Path("/opt/game-platform/config.json").read_text())["firestore"]["project_id"]
    report_failure(project, sys.argv[1])
