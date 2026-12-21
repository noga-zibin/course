"""A worker needs only the public key. Recovery excludes login challenges."""
import sqlite3

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa

from game_platform import outbound_mail
from game_platform.ops import backup_queues
from game_platform.tests.fake_firestore import FakeClient


def test_recovery_round_trip_and_tampering(tmp_path):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ref = FakeClient().collection("recovery").document("mail")
    path = tmp_path / "mail.db"
    box = outbound_mail.Outbox(path)
    body = {"to": ["player@example.org"], "subject": "Notice", "text": "keep this notice"}
    box.enqueue("notice", body, "notice")
    box.enqueue("Login code", {**body, "text": "temporary credential"}, "temporary", ttl=60)
    assert backup_queues.archive(ref, "mail", path, private.public_key()) == "verified"
    manifest = ref.get().to_dict()
    key = private.decrypt(manifest["wrapped"], backup_queues.WRAP)
    data = backup_queues.recover(ref, "mail", manifest, key)
    assert b"temporary credential" not in data
    with sqlite3.connect(":memory:") as db:
        db.deserialize(data)
        assert db.execute("SELECT reason FROM messages").fetchall() == [("notice",)]
    assert backup_queues.archive(ref, "mail", path, private.public_key()) == "unchanged"
    with pytest.raises(InvalidTag):
        backup_queues.recover(ref, "feedback", manifest, key)
    chunk = ref.collection("chunks").document("0-0")
    chunk.set({"data": b"altered"})
    with pytest.raises(InvalidTag):
        backup_queues.recover(ref, "mail", manifest, key)
    # A release must write and verify a fresh snapshot even on unchanged data.
    assert backup_queues.archive(ref, "mail", path, private.public_key(), force=True) == "verified"
    fresh = ref.get().to_dict()
    assert fresh["slot"] != manifest["slot"]
    new_key = private.decrypt(fresh["wrapped"], backup_queues.WRAP)
    assert backup_queues.recover(ref, "mail", fresh, new_key) == data


def test_backup_refuses_to_replace_another_vms_queues(monkeypatch, tmp_path):
    collection = FakeClient().collection("recovery")
    backup_queues.check_owner(collection, b"first")
    backup_queues.check_owner(collection, b"first")
    with pytest.raises(RuntimeError, match="Another VM"):
        backup_queues.check_owner(collection, b"second")
    path = tmp_path / "empty"
    path.touch()
    monkeypatch.setattr(backup_queues, "SOURCES", {"mail": path})
    collection.document("mail").set({"checksum": b"previous"})
    with pytest.raises(ValueError, match="verified snapshots"):
        backup_queues.check_owner(collection, b"second", claim=True)
    backup_queues.check_owner(collection, b"first")
