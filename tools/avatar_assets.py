"""Upload an avatar PNG to Firestore, verify the bytes, then publish the metadata."""
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path

CHUNK = 750_000


def png(data):
    if len(data) > 4 * CHUNK or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("Expected PNG, maximum 3 MB")
    width, height = struct.unpack(">II", data[16:24])
    if not (width == height and 32 <= width <= 2048 and data[-8:-4] == b"IEND"):
        raise ValueError("Expected square PNG, 32–2048 pixels")
    return hashlib.sha256(data).hexdigest()


def save_files(db, namespace, files):
    blobs = db.collection(namespace + "_avatar_png")
    chunks = {}
    for digest, data in files.items():
        for n, offset in enumerate(range(0, len(data), CHUNK)):
            chunks[f"{digest}-{n}"] = data[offset:offset + CHUNK]
    # Write immutable blobs first. A failed upload never publishes dangling links.
    for start in range(0, len(chunks), 32):
        refs = [blobs.document(key) for key in list(chunks)[start:start + 32]]
        existing = {row.id for row in db.get_all(refs, field_paths=["size"]) if row.exists}
        batch, size = db.batch(), 0
        for ref in refs:
            if ref.id in existing:
                continue
            data = chunks[ref.id]
            if size + len(data) > 4_000_000:
                batch.commit()
                batch, size = db.batch(), 0
            batch.create(ref, {"png": data, "size": len(data)})
            size += len(data)
        if size:
            batch.commit()
        verified = {r.id for r in db.get_all(refs) if r.exists and r.to_dict()["png"] == chunks[r.id]}
        if verified != {r.id for r in refs}:
            raise RuntimeError("Avatar data verification failed")


def upload(db, namespace, records):
    collection = db.collection(namespace + "_app_content")
    ref = collection.document("avatars")
    snapshot = ref.get()
    items = (snapshot.to_dict() or {}).get("items", [])
    by_id = {row["id"]: row for row in items}
    files = {}
    for spec, data in records:
        digest = png(data)
        if spec.get("sha256", digest) != digest:
            raise ValueError("Asset hash mismatch")
        files[digest] = data
        existing = by_id.get(spec["id"])
        if existing:
            if existing["kind"] != spec["kind"]:
                raise ValueError("Cannot change an avatar's kind")
            existing.update(sha256=digest, size=len(data))
        else:
            if any(r["file"] == spec["file"] for r in items):
                raise ValueError("Avatar filename already assigned")
            row = dict(spec, sha256=digest, size=len(data), enabled=True)
            by_id[spec["id"]] = row
            items.append(row)
    # Run the exact server-side inventory checks before writing any bytes.
    from game_platform import avatars
    avatars.configure(items, db.collection(namespace + "_avatar_png"))
    save_files(db, namespace, files)
    if not snapshot.exists:
        ref.create({"items": items})
    elif snapshot.to_dict()["items"] != items:
        ref.update({"items": items}, option=db.write_option(last_update_time=snapshot.update_time))
    if ref.get().to_dict()["items"] != items:
        raise RuntimeError("Avatar index verification failed")
    print(f"Verified {len(files)} PNGs, {sum(map(len, files.values()))} bytes, {len(items)} catalog records")


if __name__ == "__main__":
    import sys
    from google.cloud import firestore

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--kind", choices=("user", "computer", "shop"), required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--name")
    parser.add_argument("--price", type=int)
    parser.add_argument("--rarity", default="Common", choices=("Common", "Uncommon", "Rare", "Super Rare", "Legendary"))
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,94}", args.id):
        parser.error("Use a stable lower-case ID")
    folder = {"user": "users", "computer": "computers", "shop": "shop"}[args.kind]
    record = dict(kind=args.kind, id=args.id, file=f"{folder}/{args.id}.png")
    if args.kind == "shop":
        if not (args.id.startswith("avatar-") and args.name and args.name.strip() and len(args.name) <= 80
                and args.price and 0 < args.price <= 1000000):
            parser.error("Shop items need an avatar- ID, --name and --price")
        record.update(name=args.name, rarity=args.rarity, price=args.price)
    settings = json.loads(args.config.read_text())["firestore"]
    client = firestore.Client(project=settings["project_id"], database=settings["database"])
    upload(client, settings["namespace"], [(record, args.image.read_bytes())])
