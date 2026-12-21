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
