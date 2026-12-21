import hashlib
import uuid

import pytest
from fastapi import HTTPException

from game_platform import agent_attachments, agent_scratch, chat_media, messenger_feed, storage_quota as quota
from game_platform.messenger_media import owner_directory
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def test_scratch_counts_utf8_and_replacements(tmp_path):
    path = tmp_path / "one"
    agent_scratch.write(path, "éé", 4)
    with pytest.raises(ValueError):
        agent_scratch.write(tmp_path / "two", "a", 4)
    agent_scratch.write(path, "a", 4)
    agent_scratch.write(tmp_path / "two", "abc", 4)
    assert path.read_text() == "a"


def test_quota_failure_rolls_back_and_does_not_reclaim(monkeypatch, tmp_path):
    monkeypatch.setenv("BUILDPLAY_CHAT_MEDIA_DIR", str(tmp_path))
    store = query_store()
    directory = owner_directory(store, "a")
    directory.mkdir(parents=True)
    original = directory / ("a" * 64)
    original.write_bytes(b"abc")
    with pytest.raises(HTTPException) as exc, store.atomic():
        quota.adjust(store, "a", reports=quota.SOFT, media_bytes=3)
        quota.adjust(store, "a", saves=quota.HARD)
    assert exc.value.status_code == 413
    assert original.exists() and store.raw_get(store.ref("storage_usage", "a")) is None


def test_oldest_first_deduplication_and_disk_reserve(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDPLAY_CHAT_MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(quota, "SOFT", 15000)
    monkeypatch.setattr(quota, "HARD", 25000)
    store = query_store("quota_upload")
    api = Api(store=store)
    alice, bob = [api.new_user(name) for name in ("Alice", "Bob")]
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    headers = {"X-User-Id": alice, "X-User-Password": api.passwords_by_user_id[alice]}

    def upload(payload):
        path = f"/messenger/rooms/{room['id']}/attachments/{uuid.uuid4()}?filename=test.txt"
        return api.client.put(path, headers=headers, content=payload).status_code

    first, second = b"a" * 8000, b"b" * 8000
    directory = owner_directory(store, alice)
    assert upload(first) == upload(first) == 200
    assert store.raw_get(store.ref("storage_usage", alice))["media_bytes"] == 8000
    assert upload(second) == 200
    assert not directory.exists()
    with pytest.raises(HTTPException) as exc:
        chat_media.read(store, alice, hashlib.sha256(first).hexdigest())
    assert exc.value.status_code == 404
    assert chat_media.read(store, alice, hashlib.sha256(second).hexdigest())[0] == second
    assert store.raw_get(chat_media.part_ref(store, alice, hashlib.sha256(first).hexdigest(), 0)) is None
    assert upload(b"x" * 25001) == 413
    monkeypatch.setattr(quota, "RESERVE", 10**20)
    assert upload(b"x") == 507
    assert not directory.exists()


def test_closed_media_reclaimed_active_evidence_kept(monkeypatch):
    monkeypatch.setattr(quota, "SOFT", 8)
    store = query_store()
    files = [{"data": "YWJj", "mime": "text/plain", "name": "note.txt"}]
    with store.atomic():
        for identifier, status in [("one", "open"), ("two", "handled")]:
            ref = store.ref("bug_reports", identifier)
            store.raw_put(ref, {"reporter_user_id": "a", "status": status, "id": identifier, "created_at": "today"})
            quota.report(store, "a", identifier, "initial", files, 0)
            agent_attachments.put_media(store, ref.collection("body"), "initial", files)
    quota.cleanup(store, "a")
    assert store.raw_get(store.ref("storage_usage", "a"))["reports"] == 4
    assert agent_attachments.get_media(store, store.ref("bug_reports", "one").collection("body"), "initial", 0)
    assert not agent_attachments.get_media(store, store.ref("bug_reports", "two").collection("body"), "initial", 0)


def test_trim_private_pages_keeps_other_copy_and_old_cursors_safe(monkeypatch):
    store = query_store()
    monkeypatch.setattr(messenger_feed, "PAGE", 2)
    for i in range(3):
        with store.atomic():
            for owner in ("a", "b"):
                messenger_feed.append(store, f"thread/{owner}/room", {"id": i, "sender": "a", "kind": "text"})
    assert not store.raw_get(store.ref("storage_usage", "b"))
    monkeypatch.setattr(quota, "SOFT", 1)
    quota.cleanup(store, "a")
    assert messenger_feed.read(store, "thread/a/room")["older"] is None
    assert not messenger_feed.read(store, "thread/a/room", before=1)["items"]
    assert [i["id"] for i in messenger_feed.read(store, "thread/a/room", after=0)["items"]] == [2]
    assert len(messenger_feed.read(store, "thread/b/room", before=1)["items"]) == 2


def test_finished_save_compaction_preserves_state_and_revision(monkeypatch):
    from game_platform.single_player import decode_save
    import json
    store = query_store()
    monkeypatch.setattr(quota, "SOFT", 100)
    snapshot = {"moves": [{"board": [0] * 100}] * 20}
    original = json.dumps({"single_player_state": snapshot})
    ref = store.ref("matches", "finished")
    with store.atomic():
        store.raw_put(ref, {"json": original, "status": "over", "revision": 2, "charged": len(original),
                            "owner_user_id": "a", "match_kind": "pass_and_play"})
        quota.adjust(store, "a", saves=len(original))
        quota.queue_item(store, "a", "finished", {"match": "finished"})
    saved = store.raw_get(ref)
    assert saved["revision"] == 2 and saved["charged"] < len(original)
    assert store.raw_get(store.ref("storage_usage", "a"))["saves"] == saved["charged"]
    assert decode_save(json.loads(saved["json"])["single_player_state_compressed"]) == snapshot


def test_multibatch_media_restart_rollback_and_checksums(monkeypatch):
    store = query_store("media_restart")
    monkeypatch.setattr(chat_media, "CHUNK", 10)
    data = bytes(range(215))
    digest = hashlib.sha256(data).hexdigest()
    def fail(_):
        raise ValueError("final receipt failed")

    with pytest.raises(ValueError, match="final receipt"):
        chat_media.publish(store, "a", data, fail)
    assert chat_media.inventory(store, "a") == {"owner": "a", "files": []}
    assert store.raw_get(store.ref("storage_usage", "a")) is None
    assert not [d for d in store.client.docs.values() if "data" in d]
    chat_media.publish(store, "a", data, lambda _: None)
    cold = query_store(store.namespace, store.client)
    assert chat_media.read(cold, "a", digest)[0] == data
    assert chat_media.read(cold, "a", digest, 76, 175)[0] == data[76:175]
    assert chat_media.read(cold, "a", digest, -15)[0] == data[-15:]
    monkeypatch.setattr(quota, "MAX_FILES", 1)
    with pytest.raises(HTTPException) as exc:
        chat_media.publish(cold, "a", b"new", lambda _: None)
    assert exc.value.status_code == 413
    cold.raw_put(chat_media.part_ref(cold, "a", digest, 0), {"owner": "a", "data": b"1234567890"})
    with pytest.raises(HTTPException) as exc:
        chat_media.read(cold, "a", digest)
    assert exc.value.status_code == 503


def test_legacy_media_charged_on_first_chat_write(monkeypatch):
    store = query_store()
    store.raw_put(chat_media.index_ref(store, "a"), {"owner": "a", "files": [{"digest": "a" * 64, "size": 9}]})
    store.raw_put(store.ref("storage_usage", "a"), {"disk": 9})
    monkeypatch.setattr(quota, "HARD", 10)
    with store.atomic():
        quota.adjust(store, "a", chat=1)
    assert store.raw_get(store.ref("storage_usage", "a")) == {"chat": 1, "media_bytes": 9}
    with pytest.raises(HTTPException), store.atomic():
        quota.adjust(store, "a", chat=1)
