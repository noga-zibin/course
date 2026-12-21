import asyncio

from fastapi.testclient import TestClient

from game_platform import request_limits as limits
from game_platform.api import create_app


def test_refill_bounded_keys_and_subnet(monkeypatch):
    now = [0.]
    monkeypatch.setattr(limits, "time", type("Clock", (), {"monotonic": lambda: now[0]}))
    monkeypatch.setattr(limits, "MAX_KEYS", 2)
    b = limits.Buckets()
    assert b.take("alice", 15, 50, 50)
    assert not b.take("alice", 15, 50)
    now[0] += 1
    assert b.take("alice", 15, 50, 15)
    assert not b.take("alice", 15, 50)
    for i in range(10):
        assert b.take(i, 15, 50)
    assert len(b.entries) == 2
    assert limits.network("2001:db8::2") == limits.network("2001:db8::1")


def test_priority_timeout_and_cancellation(monkeypatch):
    monkeypatch.setattr(limits, "MAX_ACTIVE", 1)
    monkeypatch.setattr(limits, "MAX_WAIT", .1)

    async def check():
        queue = limits.Admission()
        first = await queue.acquire(("a",), True, "")
        guest = asyncio.create_task(queue.acquire(("b",), True, ""))
        signed = asyncio.create_task(queue.acquire(("c",), False, ""))
        await asyncio.sleep(0)
        queue.release(first)
        winner = await signed
        assert winner and not guest.done()
        guest.cancel()
        await asyncio.gather(guest, return_exceptions=True)
        assert await queue.acquire(("d",), True, "") is None
        queue.release(winner)
        assert not any(queue.waiting) and not queue.counts and queue.running == 0

    asyncio.run(check())


def test_public_limits_and_batch_cost(monkeypatch):
    monkeypatch.setattr(limits, "time", type("Clock", (), {"monotonic": lambda: 0.}))
    with TestClient(create_app(resource_limits=True)) as client:
        assert client.post("/users", content=b"x" * 2_100_000).status_code == 413
        assert client.get("/batch", params={"requests": '["/static/app/entry.json"]'}).json()[0]["status"] == 400
        items = '["/games"' + ',"/games"' * 49 + ']'
        rejected = client.get("/batch", params={"requests": items})
        assert rejected.status_code == 429 and rejected.headers["retry-after"] == "1"


def test_signup_has_separate_budget():
    with TestClient(create_app(resource_limits=True)) as client:
        for _ in range(10):
            assert client.post("/users", content=b"{").status_code == 422
        assert client.post("/users", content=b"{").status_code == 429
        assert client.get("/storage/capabilities").status_code == 200


def test_visitor_bursts_still_share_a_network_cap(monkeypatch):
    monkeypatch.setattr(limits, "time", type("Clock", (), {"monotonic": lambda: 0.}))
    # An oversized envelope consumes admission budget without dispatching any work.
    with TestClient(create_app(resource_limits=True)) as client:
        def send(visitor):
            return client.post("/matches", headers={"X-Visitor-Id": visitor, "Content-Length": "3000000"}).status_code
        assert all(send("a") == 413 for _ in range(50))
        assert send("a") == 429
        assert all(send("b") == 413 for _ in range(30))
        assert send("c") == 429
