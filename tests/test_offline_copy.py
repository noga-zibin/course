from email.message import Message
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from game_platform import offline_copy


def test_snapshot_download_survives_gateway_outage_and_still_checks_pin(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "tools/restore-copy.py"
    spec = importlib.util.spec_from_file_location("restore_copy", path)
    assert spec is not None and spec.loader is not None
    restore = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(restore)
    monkeypatch.setattr(restore, "ROOT", tmp_path)
    snapshot = b"verified snapshot"
    monkeypatch.setattr(restore, "DIGEST", hashlib.sha256(snapshot).hexdigest())
    response = MagicMock()
    response.__enter__.return_value.read.return_value = snapshot
    outage = HTTPError(restore.URL, 502, "Bad Gateway", Message(), None)
    download = Mock(side_effect=[outage] * 5 + [response])
    sleep = Mock()
    monkeypatch.setattr(restore.urllib.request, "urlopen", download)
    monkeypatch.setattr(restore.time, "sleep", sleep)
    assert restore.fetch() == snapshot
    assert restore.fetch() == snapshot
    assert download.call_count == 6
    assert sum(call.args[0] for call in sleep.call_args_list) == 31

    cache = tmp_path / ".offline-copy.gz"
    cache.write_bytes(b"corrupt cache")
    response.__enter__.return_value.read.return_value = b"wrong snapshot"
    download.side_effect = [response] * 4
    with pytest.raises(ValueError, match="digest mismatch"):
        restore.fetch()
    assert cache.read_bytes() == b"corrupt cache"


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
