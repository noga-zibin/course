"""Private reply review. The notification contains a reference, never the reply."""
import hashlib
import json
import time

from fastapi import HTTPException

from game_platform.query_store import retry_transaction


def reference(owner, item):
    # Also works for history saved before the reporting UI shipped.
    data = json.dumps([owner, item.get("stamp"), item["text"]], ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def queue_reply(store, owner, key, category):
    ref = store.ref("personal_agents", owner)

    def save():
        row = store.raw_get(ref) or {}
        cases = row.setdefault("reply_reports", {})
        if key in cases:
            if cases[key]["state"] == "pending" and cases[key]["category"] != category:
                raise HTTPException(409, "This answer was already reported.")
            return cases[key]["state"] == "pending" and not cases[key].get("notified")
        reply = next((entry for entry in row.get("history", [])
                      if entry["role"] == "assistant" and reference(owner, entry) == key), None)
        if reply is None:
            raise HTTPException(404, "Reply no longer available")
        if len(cases) >= 16:
            raise HTTPException(429, "Too many pending reports")
        # Keep only this answer, even after the rolling transcript advances.
        cases[key] = {"state": "pending", "category": category, "text": reply["text"],
                      "created": int(time.time())}
        store.raw_put(ref, row)
        return True

    return retry_transaction(store, save)


def mark_notified(store, owner, key):
    ref = store.ref("personal_agents", owner)

    def mark():
        row = store.raw_get(ref) or {}
        case = row.get("reply_reports", {}).get(key)
        if case and case["state"] == "pending":
            case["notified"] = True
            store.raw_put(ref, row)

    retry_transaction(store, mark)


def review(store, owner, key, decision="read"):
    """Operator-only. No client route. Resolving a case removes its content."""
    if decision not in ("read", "dismissed", "escalated"):
        raise ValueError("Invalid decision")
    ref = store.ref("personal_agents", owner)

    def handle():
        row = store.raw_get(ref) or {}
        cases = row.get("reply_reports", {})
        case = cases.get(key)
        if case is None:
            raise LookupError("Report unavailable")
        if decision == "read" or case["state"] != "pending":
            return dict(case)
        cases[key] = {"state": decision, "closed": int(time.time())}
        # Keep only bounded deduplication receipts while the answer is visible.
        visible = {reference(owner, i) for i in row["history"] if i["role"] == "assistant"}
        row["reply_reports"] = {k: v for k, v in cases.items()
                                if k in visible or v["state"] == "pending"}
        store.raw_put(ref, row)
        return {"state": decision}

    return retry_transaction(store, handle)


if __name__ == "__main__":
    import getpass
    import sys
    from pathlib import Path
    from game_platform.account_deletion_worker import open_store
    from game_platform.config import load_config

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit("Private interactive terminal required")
    try:
        account = getpass.getpass("Reporting account: ")
        report = getpass.getpass("Report reference: ")
        client, db = open_store(load_config(Path("/opt/game-platform/config.json")))
        try:
            item = review(db, account, report)
            # Escape control sequences in untrusted model output.
            print(json.dumps(item, ensure_ascii=True))
            choice = input("dismissed / escalated / Enter to leave open: ").strip()
            if choice:
                review(db, account, report, choice)
        finally:
            client.close()
    except Exception:
        sys.exit("Review failed. Check reference and access.")
