"""Verified Firestore recovery snapshots of the two private SQLite service queues."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import zlib

from google.cloud import firestore

FORMAT = "sqlite-zlib-v1"
SOURCES = {"mail": Path("/var/lib/buildplay-mail/outbox.sqlite3"),
           "feedback": Path.home() / ".local/share/buildplay-bug-reports/feedback.sqlite3"}
CHUNK = 512 * 1024
MAX = 64 * 1024 * 1024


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


def archive(ref, name, path, *, force=False):
    raw = snapshot(name, path)
    previous = ref.get().to_dict() or {}
    checksum = hashlib.sha256(raw).digest()
    if (not force and previous.get("format") == FORMAT and previous.get("queue") == name
            and previous.get("checksum") == checksum):
        return "unchanged"
    slot = 1 - previous.get("slot", 1)
    packed = zlib.compress(raw, 3)
    count = (len(packed) + CHUNK - 1) // CHUNK
    body = ref.collection("chunks")
    sizes = dict(previous.get("sizes", {}))
    for i in range(count):
        body.document(f"{slot}-{i}").set({"data": packed[i * CHUNK:(i + 1) * CHUNK]})
    for i in range(count, sizes.get(str(slot), count)):
        body.document(f"{slot}-{i}").delete()
    sizes[str(slot)] = count
    metadata = {"format": FORMAT, "queue": name, "slot": slot, "sizes": sizes,
                "checksum": checksum, "updated": int(time.time())}
    # Never switch the active snapshot until a complete readback succeeds.
    if recover(ref, name, metadata) != raw:
        raise ValueError("Queue backup verification failed")
    ref.set(metadata)
    return "verified"


def recover(ref, name, metadata):
    if metadata.get("format") != FORMAT or metadata.get("queue") != name:
        raise ValueError("Unexpected queue snapshot format or name")
    slot = metadata["slot"]
    count = metadata["sizes"][str(slot)]
    if slot not in (0, 1) or not 0 < count <= MAX // CHUNK + 1:
        raise ValueError("Invalid recovery manifest")
    body = ref.collection("chunks")
    decoder = zlib.decompressobj()
    raw = bytearray()
    for i in range(count):
        part = body.document(f"{slot}-{i}").get().to_dict()["data"]
        if not 0 < len(part) <= CHUNK:
            raise ValueError("Invalid queue chunk length")
        raw.extend(decoder.decompress(part, MAX + 1 - len(raw)))
        if len(raw) > MAX or decoder.unused_data:
            raise ValueError("Oversized or trailing queue data")
    if not decoder.eof or hashlib.sha256(raw).digest() != metadata["checksum"]:
        raise ValueError("Queue checksum mismatch")
    return bytes(raw)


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
        failed = False
        for name, path in SOURCES.items():
            try:
                print(name, archive(collection.document(name), name, path,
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
    parser.add_argument("action", choices=["backup", "flush", "claim", "verify", "restore"])
    parser.add_argument("--project", required=True)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "restore" and not args.output:
        parser.error("An empty recovery directory is required")
    try:
        client = firestore.Client(project=args.project)
        collection = client.collection(args.namespace + "_queue_recovery")
        if args.action in ("backup", "flush", "claim"):
            return backup(collection, args)
    except Exception:
        # The installed worker runs under python -I outside the application.
        subprocess.run([sys.executable, "-I", Path(__file__).with_name("report_resource.py"),
                        "queue_backup_failed", args.project], check=True)
        raise
    if args.action == "restore":
        args.output.mkdir(mode=0o700)
    for name, path in SOURCES.items():
        ref = collection.document(name)
        metadata = ref.get().to_dict()
        data = recover(ref, name, metadata)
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
