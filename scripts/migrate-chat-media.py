"""Copy the legacy chat directory into a new Firestore collection before cutover.

Run with the service's Python and config. Default mode only verifies. The import
writes no live receipt or usage document. Once the new service is active, only
use verify or retire. Do not re-import a file expired by quota cleanup.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

CHUNK = 640 * 1024


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def migrate(client, namespace, root, *, apply=False, retire=False):
    media = client.collection(namespace + "_chat_media")
    base = root / namespace
    verified = []
    for directory in base.iterdir():
        if directory.is_symlink() or not directory.is_dir() or not re.fullmatch("[0-9a-f]{64}", directory.name):
            raise ValueError("Unexpected legacy directory")
        files = sorted(directory.iterdir(), key=lambda f: f.lstat().st_mtime_ns)
        if not files:
            continue
        account = client.collection(namespace + "_users").document(directory.name)
        owner = json.loads(account.get(field_paths=["json"]).to_dict()["json"])["id"]
        if key(owner) != directory.name:
            raise ValueError("Invalid owner")
        receipts = client.collection(namespace + "_messenger_receipts")
        query = receipts.where(filter=FieldFilter("owner", "==", owner)).select(["attachment_digest"])
        digests = {doc.to_dict().get("attachment_digest") for doc in query.stream()}
        ref = media.document(key("index/" + owner))
        for path in files:
            if path.name.startswith(".upload-"):
                raise ValueError("Wait for active uploads to finish")
            if (path.is_symlink() or not path.is_file() or path.name not in digests
                    or not 0 < path.stat().st_size <= 32 * 1024 * 1024):
                raise ValueError("Unverified file or missing receipt")
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != path.name:
                raise ValueError("Invalid media digest")
            parts = [media.document(key(f"data/{owner}/{digest}/{i}"))
                     for i in range((len(data) + CHUNK - 1) // CHUNK)]
            if apply:
                @firestore.transactional
                def copy(tx):
                    current = account.get(transaction=tx, field_paths=["json"]).to_dict()
                    fence = client.collection(namespace + "_account_deletion_fences").document(directory.name)
                    if not current or json.loads(current["json"]).get("deletion_started_at") or fence.get(transaction=tx).exists:
                        raise ValueError("Account deletion in progress")
                    row = ref.get(transaction=tx).to_dict() or {"owner": owner, "files": []}
                    if row["owner"] != owner or "stage" in row:
                        raise ValueError("Unexpected media inventory")
                    if any(item["digest"] == digest for item in row["files"]):
                        return
                    # This is a one-time copy of the pre-cutover inventory. Refuse
                    # to import into an account already using the new writer.
                    usage = client.collection(namespace + "_storage_usage").document(directory.name)
                    stats = usage.get(transaction=tx).to_dict() or {}
                    if "media_bytes" in stats:
                        raise ValueError("Writer already switched")
                    size = sum(item["size"] for item in row["files"]) + len(data)
                    charged = sum(stats.get(k, 0) for k in ("chat", "saves", "reports"))
                    if len(row["files"]) >= 4096 or size + charged > 500_000_000 or len(parts) > 8:
                        raise ValueError("Manual migration required for oversized legacy files")
                    for i, part in enumerate(parts):
                        tx.create(part, {"owner": owner, "data": data[i * CHUNK:(i + 1) * CHUNK]})
                    row["files"].append({"digest": digest, "size": len(data)})
                    tx.set(ref, row)
                copy(client.transaction())
            remote = ref.get().to_dict() or {}
            if (remote.get("owner") != owner or
                    {"digest": digest, "size": len(data)} not in remote.get("files", [])):
                raise ValueError("Cloud inventory mismatch")
            for i, part in enumerate(parts):
                if part.get().to_dict() != {"owner": owner, "data": data[i * CHUNK:(i + 1) * CHUNK]}:
                    raise ValueError("Cloud data mismatch")
            verified.append((path, len(data)))
    if retire:
        for path, _ in verified:
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != path.name:
                raise ValueError("Source changed during verification")
            path.unlink()
    return {"verified": len(verified), "bytes": sum(n for _, n in verified),
            "retired": len(verified) if retire else 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=Path("/var/lib/buildplay-chat-media"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--retire-after-cutover", action="store_true")
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text())["firestore"]
    if not cfg["enabled"] or not cfg["namespace"] or not cfg["project_id"]:
        raise ValueError("Missing Firestore configuration")
    db = firestore.Client(project=cfg["project_id"], database=cfg["database"])
    print(json.dumps(migrate(db, cfg["namespace"], args.root, apply=args.apply, retire=args.retire_after_cutover)))
