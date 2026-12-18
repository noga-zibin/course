"""Integrity-pinned, public offline text for reproducible app builds."""
import gzip
import hashlib
import json

from fastapi import HTTPException, Response


def pack(catalogs, copy):
    data = json.dumps({"catalogs": catalogs, "copy": copy}, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":")).encode()
    return gzip.compress(data, mtime=0)


def publish(collection, catalogs, copy):
    data = pack(catalogs, copy)
    if len(data) > 950_000:
        raise ValueError("Offline text exceeds one document")
    digest = hashlib.sha256(data).hexdigest()
    ref = collection.document(digest)
    if not ref.get().exists:
        ref.create({"public_copy": data})
    if ref.get().to_dict()["public_copy"] != data:
        raise ValueError("Offline snapshot verification failed")
    return digest


def install(app, client, namespace):
    # Only explicitly published offline text belongs here. Never expose
    # arbitrary Firestore paths or perform a database read for an unknown URL.
    snapshots = {}
    collection = client.collection(namespace + "_offline_copy")

    def accept(row):
        blob = (row.to_dict() or {}).get("public_copy")
        if isinstance(blob, bytes) and hashlib.sha256(blob).hexdigest() == row.id:
            snapshots[row.id] = blob

    for row in collection.stream():
        accept(row)

    def refresh(documents, changes, read_time):
        for change in changes:
            if change.type.name == "ADDED":
                accept(change.document)

    @app.get("/v2/offline-copy/{digest}", include_in_schema=False)
    def download(digest: str):
        if digest not in snapshots:
            raise HTTPException(404)
        return Response(snapshots[digest], media_type="application/gzip",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})

    return collection.on_snapshot(refresh)
