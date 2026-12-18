import gzip
import hashlib
import json
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from game_platform import offline_copy


def test_only_verified_offline_dictionaries_are_downloadable():
    app, db = FastAPI(), MagicMock()
    payload = offline_copy.pack({"fr": {"ui.action.save": "Enregistrer"}}, {})
    row = MagicMock()
    row.id = hashlib.sha256(payload).hexdigest()
    row.to_dict.return_value = {"public_copy": payload, "private": "absent"}
    invalid = MagicMock()
    invalid.id = "wrong-digest"
    invalid.to_dict.return_value = row.to_dict.return_value
    db.collection.return_value.stream.return_value = [row, invalid]
    offline_copy.install(app, db, "isolated")
    client = TestClient(app)
    response = client.get("/v2/offline-copy/" + row.id)
    assert json.loads(gzip.decompress(response.content)) == {
        "catalogs": {"fr": {"ui.action.save": "Enregistrer"}}, "copy": {}}
    assert "immutable" in response.headers["cache-control"]
    assert client.get("/v2/offline-copy/wrong-digest").status_code == 404
    db.collection.assert_called_once_with("isolated_offline_copy")

    # Publishing a new snapshot must not require a preceding server deployment.
    replacement = offline_copy.pack({"fr": {"ui.action.save": "Sauver"}}, {})
    change = MagicMock()
    change.type.name = "ADDED"
    change.document.id = hashlib.sha256(replacement).hexdigest()
    change.document.to_dict.return_value = {"public_copy": replacement}
    callback = db.collection.return_value.on_snapshot.call_args.args[0]
    callback([], [change], None)
    assert client.get("/v2/offline-copy/" + change.document.id).content == replacement
    assert client.get("/v2/offline-copy/" + row.id).content == payload
