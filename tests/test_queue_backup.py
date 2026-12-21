"""Queue snapshots exclude login challenges and recover directly from Firestore."""
import sqlite3
import zlib

import pytest

from game_platform import outbound_mail
from game_platform.ops import backup_queues
from game_platform.tests.fake_firestore import FakeClient


def test_recovery_round_trip_and_tampering(tmp_path):
    ref = FakeClient().collection("recovery").document("mail")
    path = tmp_path / "mail.db"
    box = outbound_mail.Outbox(path)
    body = {"to": ["player@example.org"], "subject": "Notice", "text": "keep this notice"}
    box.enqueue("notice", body, "notice")
    box.enqueue("Login code", {**body, "text": "temporary credential"}, "temporary", ttl=60)
    assert backup_queues.archive(ref, "mail", path) == "verified"
    manifest = ref.get().to_dict()
    assert set(manifest) == {"format", "queue", "checksum", "slot", "sizes", "updated"}
    data = backup_queues.recover(ref, "mail", manifest)
    assert b"temporary credential" not in data
    with sqlite3.connect(":memory:") as db:
        db.deserialize(data)
        assert db.execute("SELECT reason FROM messages").fetchall() == [("notice",)]
    assert backup_queues.archive(ref, "mail", path) == "unchanged"
    with pytest.raises(ValueError, match="name"):
        backup_queues.recover(ref, "feedback", manifest)
    chunk = ref.collection("chunks").document("0-0")
    assert zlib.decompress(chunk.get().to_dict()["data"]) == data
    chunk.set({"data": zlib.compress(b"altered")})
    with pytest.raises(ValueError, match="checksum"):
        backup_queues.recover(ref, "mail", manifest)
    # A release must write and verify a fresh snapshot even on unchanged data.
    assert backup_queues.archive(ref, "mail", path, force=True) == "verified"
    fresh = ref.get().to_dict()
    assert fresh["slot"] != manifest["slot"]
    assert backup_queues.recover(ref, "mail", fresh) == data

    # A previous-format snapshot must be replaced even if the queue is idle.
    ref.set({k: v for k, v in fresh.items() if k != "format"})
    assert backup_queues.archive(ref, "mail", path) == "verified"
    assert backup_queues.recover(ref, "mail", ref.get().to_dict()) == data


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
