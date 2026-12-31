"""Firestore index configuration for one isolated query-store namespace.

Generate with ``python -m game_platform.scaling_indexes --namespace scaling_v1``.
Deploy the resulting Firebase index file to the named test database before use.
Single-field indexing is opt-in: state, source, messages and credentials are never
indexed. These declarations are also an inventory of supported query shapes.
"""

import argparse
import itertools
import json

from game_platform.query_store import COLLECTIONS


def index_config(namespace):
    if not namespace or not namespace.replace("_", "").replace("-", "").isalnum():
        raise ValueError("invalid namespace")
    queries = {
        "experiment_events": [(["user_id", "experiment_id", "kind"], None)],
        "games": [
            (["deleted", "published"], None),
            (["deleted", "published"], "search_tokens"),
        ],
        "matches": [
            (["game_id", "game_version"], None),
            (["game_id", "game_version"], "participants"),
        ],
        "invites": [(["created_by_user_id", "match_id"], None)],
        "game_test_traces": [
            (["kind", "submission_id"], None),
            (["kind", "status", "submission_id"], None),
        ],
        "game_version_errors": [(["game_id", "game_version"], None)],
        "users": [(["invited_by_user_id", "replaced_by_user_id"], None)],
    }
    for count in (1, 2):
        for fields in itertools.combinations(["status", "game_id"], count):
            queries["matches"].append((list(fields), "visible_to"))
    singles = {
        "chat_media": {"owner": "order"},
        "storage_candidates": {"owner": "order"},
        "messenger_events": {"owner": "order", "muted": "order"},
        "messenger_receipts": {"owner": "order", "pending_for": "array"},
        "translations": {"locale": "order"},
        "libraries": {"user_id": "order"},
        "experiment_assignments": {"user_id": "order"},
        "experiment_events": {"user_id": "order"},
        "games": {"deleted": "order", "published": "order"},
        "matches": {
            "list_date": "order",
            "owner_user_id": "order",
            "participants": "array",
            "historical_participants": "array",
            "visible_to": "array",
        },
        "push_subscriptions": {"user_id": "order"},
        "invites": {
            "created_by_user_id": "order",
            "match_id": "order",
            "participants": "array",
        },
        "users": {
            "invited_by_user_id": "order",
            "replaced_by_user_id": "order",
            "tournament_campaign_editions": "array",
        },
        # Equality filters, newest first by document name (merged single-field indexes).
        "feedback": {
            "id": "order",  # an admin changing one feedback's status finds it by id
            "kind": "order",
            "target_type": "order",
            "target_id": "order",
            "status": "order",
            "reporter_user_id": "order",
        },
        "feedback_targets": {"problem": "desc"},
        "game_server_bugs": {"examined": "order", "match_id": "order"},
        "game_test_traces": {"kind": "order", "submission_id": "order"},
        "personal_agents": {"due": "order"},
        "game_builds": {"lease_until": "order"},
        "bug_reports": {"status": "order", "reporter_user_id": "order", "mail_stage": "order"},
        "jobs": {"due_at": "order", "match_id": "order"},
        "failed_jobs": {"match_id": "order"},
        "outbox": {"due_at": "order", "user_id": "order", "match_id": "order"},
        "push_receipts": {"due_at": "order", "user_id": "order"},
        "requests": {"match_id": "order", "user_id": "order"},
        "matchmaking": {"match_id": "order", "user_id": "order"},
        "token_ledger": {"user_id": "order", "schema_version": "order", "created_at": "order"},
        "token_ledger_pending": {"due_at": "order", "created_at": "order"},
        "player_stats": {
            f"{period}_{metric}_order": "order"
            for period in ("all", "monthly", "weekly") for metric in ("tokens", "wins")
        },
        "account_deletions": {"due_at": "order"},
        "cleanup": {"path": "order"},
    }
    overrides = []
    for kind in sorted(COLLECTIONS):
        group = namespace + "_" + kind
        overrides.append({"collectionGroup": group, "fieldPath": "*", "indexes": []})
        for field, mode in singles.get(kind, {}).items():
            index = {"queryScope": "COLLECTION"}
            index.update(
                {"arrayConfig": "CONTAINS"}
                if mode == "array"
                else {"order": "DESCENDING" if mode == "desc" else "ASCENDING"}
            )
            overrides.append(
                {"collectionGroup": group, "fieldPath": field, "indexes": [index]}
            )
        if kind in ("requests", "verifications", "verification_limits"):
            overrides.append(
                {
                    "collectionGroup": group,
                    "fieldPath": "expires_at",
                    "ttl": True,
                    "indexes": [],
                }
            )
    for group in ("body", "moves", "entries", "unique_users", "variants", "config", "evidence",
                  "match_ids", "library_game_ids", "invite_ids", "referred_user_ids"):
        overrides.append({"collectionGroup": group, "fieldPath": "*", "indexes": []})
    overrides.append(
        {"collectionGroup": "referral_nodes", "fieldPath": "*", "indexes": []}
    )
    for field in ("ready", "processed", "parent_id", "total_invites", "search_tokens"):
        index = {"queryScope": "COLLECTION"}
        index.update(
            {"arrayConfig": "CONTAINS"}
            if field == "search_tokens"
            else {"order": "DESCENDING" if field == "total_invites" else "ASCENDING"}
        )
        overrides.append(
            {
                "collectionGroup": "referral_nodes",
                "fieldPath": field,
                "indexes": [index],
            }
        )
    indexes = []
    for kind, shapes in queries.items():
        for fields, array in shapes:
            definition = [
                {"fieldPath": name, "order": "ASCENDING"} for name in sorted(fields)
            ]
            if array:
                definition.insert(0, {"fieldPath": array, "arrayConfig": "CONTAINS"})
            indexes.append(
                {
                    "collectionGroup": namespace + "_" + kind,
                    "queryScope": "COLLECTION",
                    "fields": definition,
                }
            )
    indexes.append({
        "collectionGroup": namespace + "_tournaments",
        "queryScope": "COLLECTION",
        "fields": [
            {"fieldPath": "code", "order": "ASCENDING"},
            {"fieldPath": "status", "order": "ASCENDING"},
            {"fieldPath": "start", "order": "DESCENDING"},
        ],
    })
    return {"indexes": indexes, "fieldOverrides": overrides}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", required=True)
    args = parser.parse_args()
    print(json.dumps(index_config(args.namespace), indent=2))
