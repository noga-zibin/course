"""Encrypted Firestore recovery snapshots of the two private SQLite service queues.

Use the service user's read-only SQLite access for backup. Provision the recovery
key separately as a project operator. Never give the backup worker that key.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import zlib

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from google.cloud import firestore

KEY = "buildplay-recovery-queues-v1"
PUBLIC = Path("/usr/local/lib/buildplay/queues-public.pem")
SOURCES = {"mail": Path("/var/lib/buildplay-mail/outbox.sqlite3"),
           "feedback": Path.home() / ".local/share/buildplay-bug-reports/feedback.sqlite3"}
CHUNK = 512 * 1024
MAX = 64 * 1024 * 1024
WRAP = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def provision(project, target):
    if target.exists():
        raise FileExistsError("Public key already installed")
    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    subprocess.run(["gcloud", "secrets", "create", KEY, "--replication-policy=automatic",
                    "--data-file=-", "--project", project, "--quiet"], input=pem, check=True)
    saved = recovery_key(project)
    if saved.public_key().public_numbers() != private.public_key().public_numbers():
        raise ValueError("Recovery key verification failed")
    with target.open("xb") as out:
        out.write(saved.public_key().public_bytes(serialization.Encoding.PEM,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo))


def recovery_key(project):
    result = subprocess.run(["gcloud", "secrets", "versions", "access", "1", "--secret", KEY,
                             "--project", project, "--quiet"], capture_output=True, check=True)
    return serialization.load_pem_private_key(result.stdout, password=None)


def snapshot(name, path):
    if path.is_symlink() or path.stat().st_size > MAX:
        raise ValueError("Unsafe or oversized queue")
    source = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    db = sqlite3.connect(":memory:")
    try:
        source.backup(db, pages=128, sleep=.1)
        if name == "mail":
            # Never archive login challenges or unsent authentication links.
            db.execute("DELETE FROM attempts WHERE mail IN (SELECT id FROM messages WHERE expires IS NOT NULL)")
            db.execute("DELETE FROM messages WHERE expires IS NOT NULL")
            db.commit()
        db.execute("VACUUM")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Queue integrity check failed")
        data = db.serialize()
        if len(data) > MAX:
            raise ValueError("Snapshot byte limit reached")
        return data
    finally:
        source.close()
        db.close()


def archive(ref, name, path, public, *, force=False):
    raw = snapshot(name, path)
    previous = ref.get().to_dict() or {}
    checksum = hashlib.sha256(raw).digest()
    if not force and previous.get("checksum") == checksum:
        return "unchanged"
    slot = 1 - previous.get("slot", 1)
    key, nonce = AESGCM.generate_key(bit_length=256), os.urandom(12)
    cipher = AESGCM(key).encrypt(nonce, zlib.compress(raw, 3), name.encode())
    count = (len(cipher) + CHUNK - 1) // CHUNK
    body = ref.collection("chunks")
    sizes = dict(previous.get("sizes", {}))
    for i in range(count):
        body.document(f"{slot}-{i}").set({"data": cipher[i * CHUNK:(i + 1) * CHUNK]})
    for i in range(count, sizes.get(str(slot), count)):
        body.document(f"{slot}-{i}").delete()
    sizes[str(slot)] = count
    metadata = {"slot": slot, "sizes": sizes, "checksum": checksum, "nonce": nonce,
                "wrapped": public.encrypt(key, WRAP), "updated": int(time.time())}
    # Never switch the active snapshot until a complete readback succeeds.
    if recover(ref, name, metadata, key) != raw:
        raise ValueError("Queue backup verification failed")
    ref.set(metadata)
    return "verified"


def recover(ref, name, metadata, key):
    slot = metadata["slot"]
    count = metadata["sizes"][str(slot)]
    if slot not in (0, 1) or not 0 < count <= MAX // CHUNK + 1:
        raise ValueError("Invalid recovery manifest")
    body = ref.collection("chunks")
    data = b"".join(body.document(f"{slot}-{i}").get().to_dict()["data"] for i in range(count))
    packed = AESGCM(key).decrypt(metadata["nonce"], data, name.encode())
    raw = zlib.decompress(packed)
    if hashlib.sha256(raw).digest() != metadata["checksum"]:
        raise ValueError("Queue checksum mismatch")
    return raw


def report_failure(project):
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/logging.write"])
    payload = {"logName": f"projects/{project}/logs/game_platform", "resource": {"type": "global"},
               "entries": [{"severity": "ERROR", "jsonPayload": {"event": "resource_limit",
                            "rule": "queue_backup_failed", "occurrences": 1}}]}
    AuthorizedSession(credentials).post("https://logging.googleapis.com/v2/entries:write",
                                        json=payload, timeout=10).raise_for_status()


def check_owner(collection, machine, *, claim=False):
    owner = collection.document("writer")
    state = owner.get()
    if not state.exists:
        owner.create({"machine": machine})
    elif state.to_dict()["machine"] != machine:
        if not claim:
            raise RuntimeError("Another VM owns these queues")
        # Both timers and all producers/consumers must be stopped during transfer.
        for name, path in SOURCES.items():
            if path.is_symlink() or path.stat().st_size > MAX:
                raise ValueError("Unsafe or oversized queue")
            checksum = collection.document(name).get().to_dict()["checksum"]
            if hashlib.sha256(path.read_bytes()).digest() != checksum:
                raise ValueError("Install both verified snapshots before transferring ownership")
        owner.update({"machine": machine}, option=firestore.LastUpdateOption(state.update_time))


def backup(collection, args):
    # Serialize the minute timer and release flush across both manifests.
    lock = os.open(SOURCES["feedback"].parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        machine = hashlib.sha256(Path("/etc/machine-id").read_bytes()).hexdigest()
        check_owner(collection, machine, claim=args.action == "claim")
        if args.action == "claim":
            return
        public = serialization.load_pem_public_key(args.public.read_bytes())
        failed = False
        for name, path in SOURCES.items():
            try:
                print(name, archive(collection.document(name), name, path, public,
                                    force=args.action == "flush"))
            except Exception as exc:
                failed = True
                print(name, type(exc).__name__, file=sys.stderr)
        if failed:
            raise RuntimeError("Queue snapshot failed")
    finally:
        os.close(lock)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["provision", "backup", "flush", "claim", "verify", "restore"])
    parser.add_argument("--project", required=True)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--public", type=Path, default=PUBLIC)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "provision":
        return provision(args.project, args.public)
    if args.action == "restore" and not args.output:
        parser.error("An empty recovery directory is required")
    try:
        client = firestore.Client(project=args.project)
        collection = client.collection(args.namespace + "_queue_recovery")
        if args.action in ("backup", "flush", "claim"):
            return backup(collection, args)
    except Exception:
        report_failure(args.project)
        raise
    private = recovery_key(args.project)
    if args.action == "restore":
        args.output.mkdir(mode=0o700)
    for name, path in SOURCES.items():
        ref = collection.document(name)
        metadata = ref.get().to_dict()
        data = recover(ref, name, metadata, private.decrypt(metadata["wrapped"], WRAP))
        with sqlite3.connect(":memory:") as db:
            db.deserialize(data)
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("Recovery integrity check failed")
        if args.action == "restore":
            with (args.output / path.name).open("xb") as out:
                out.write(data)
        print(name, "recovery verified")


if __name__ == "__main__":
    main()
