import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException
from starlette.responses import Response

from game_platform import request_limits as limits
from game_platform.api import create_app
from game_platform.observability import Monitor


def test_refill_bounded_keys_and_subnet(monkeypatch):
    now = [0.]
    monkeypatch.setattr(limits.Buckets, "clock", staticmethod(lambda: now[0]))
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
    monkeypatch.setattr(Monitor, "background_cpu_pressure", lambda self: True)
    monkeypatch.setattr(limits.Buckets, "clock", staticmethod(lambda: 0.))
    # Exercise validation and token charges even if the runner stalls after
    # admission. The separate timeout test covers expiration of queued work.
    monkeypatch.setattr(limits, "MAX_WAIT", 30.)
    with TestClient(create_app(resource_limits=True)) as client:
        assert client.post("/users", content=b"x" * 2_100_000).status_code == 413
        assert client.get("/batch", params={"requests": '["/static/app/entry.json"]'}).json()[0]["status"] == 400
        items = '["/static/app/entry.json"' + ',"/static/app/entry.json"' * 49 + ']'
        assert client.get("/batch", params={"requests": items}).status_code == 200
        rejected = client.get("/batch", params={"requests": items})
        assert rejected.status_code == 429 and rejected.headers["retry-after"] == "1"


def test_signup_has_separate_budget():
    with TestClient(create_app(resource_limits=True)) as client:
        for _ in range(10):
            assert client.post("/users", content=b"{").status_code == 422
        assert client.post("/users", content=b"{").status_code == 429
        assert client.get("/storage/capabilities").status_code == 200


@pytest.mark.parametrize(("pressured", "visitor_budget", "shared_remaining"), [(False, 390, 194), (True, 90, 54)])
def test_visitor_bursts_still_share_a_network_cap(monkeypatch, pressured, visitor_budget, shared_remaining):
    monkeypatch.setattr(Monitor, "background_cpu_pressure", lambda self: pressured)
    monkeypatch.setattr(limits.Buckets, "clock", staticmethod(lambda: 0.))
    # An oversized envelope consumes admission budget without dispatching any work.
    with TestClient(create_app(resource_limits=True)) as client:
        def send(visitor):
            return client.post("/matches", headers={"X-Visitor-Id": visitor, "Content-Length": "3000000"}).status_code
        assert all(send("a") == 413 for _ in range(visitor_budget))
        assert send("a") == 429
        assert all(send("b") == 413 for _ in range(shared_remaining))
        assert send("c") == 429


@pytest.mark.parametrize(("networks", "capacity", "reserve"), [(1, 240, 40), (5, 900, 150)])
def test_cover_bursts_leave_room_for_static_files(monkeypatch, networks: int, capacity: int, reserve: int):
    monkeypatch.setattr(limits.Buckets, "clock", staticmethod(lambda: 0.))
    middleware = limits.RequestLimits(Response(), trusted=lambda request: False)
    clients = [TestClient(middleware, client=(f"192.0.2.{index + 1}", 50000)) for index in range(networks)]
    cover = "/games/example/versions/1/cover"
    script = "/static/shared/device-storage.js?v=1"

    for index in range(capacity - reserve):
        assert clients[index % networks].get(cover).status_code == 200
    for client in clients:
        assert client.head(cover).status_code == 429

    for index in range(reserve):
        assert clients[index % networks].get(script).status_code == 200
    for client in clients:
        assert client.get(script).status_code == 429


def test_globally_throttled_cover_does_not_spend_network_asset_budget(monkeypatch):
    monkeypatch.setattr(limits.Buckets, "clock", staticmethod(lambda: 0.))
    host = "192.0.2.1"
    middleware = limits.RequestLimits(Response(), trusted=lambda request: False)
    middleware.buckets.entries["assets"] = (0., limits.ASSET_GLOBAL_RESERVE)
    middleware.buckets.entries[("assets", host)] = (0., limits.ASSET_NETWORK_RESERVE + 1)
    client = TestClient(middleware, client=(host, 50000))
    assert client.get("/games/example/versions/1/cover").status_code == 429
    for _ in range(limits.ASSET_NETWORK_RESERVE + 1):
        assert client.get("/static/shared/device-storage.js").status_code == 200
    assert client.get("/static/shared/device-storage.js").status_code == 429


def test_admission_samples_link_only_previously_verified_accounts(monkeypatch):
    samples = []
    monkeypatch.setattr(limits, "limit_hit", lambda rule, **fields: samples.append((rule, fields)))
    app = create_app(resource_limits=True)
    # Isolate the admission middleware. This endpoint models the hint written
    # by successful application authentication.
    from starlette.responses import JSONResponse

    @app.get("/admission-test")
    async def record_verified_identity(request: limits.Request):
        request.scope["buildplay.identity"]["user"] = ("verified-account", True)
        return JSONResponse({})

    headers = {"X-User-Id": "claimed-account", "X-User-Password": "fixture-password"}
    with TestClient(app) as client:
        assert client.get("/admission-test", headers=headers).status_code == 200
        monkeypatch.setattr(limits, "MAX_WAITING_PER_CLASS", 0)
        verified = client.get("/admission-test", headers=headers)
        anonymous = client.get("/admission-test", headers={**headers, "X-User-Password": "wrong"})
    assert verified.status_code == anonymous.status_code == 429
    (verified_rule, account), (guest_rule, guest) = samples
    assert verified_rule == guest_rule == "admission_queue"
    assert account["user_id"] == "verified-account"
    assert account["request_id"] == verified.headers["x-request-id"]
    assert account["waiting_for_identity"] == 0
    assert guest["guest_tag"] and "user_id" not in guest
    assert guest["request_id"] == anonymous.headers["x-request-id"]



def test_gameplay_can_use_reserved_slots_after_background_burst():
    async def check():
        queue = limits.Admission()

        def unexpected_wait(rule):
            raise AssertionError(rule)

        tickets = []
        for index in range(80):
            if index < 40:
                owner = ("user", "player" if index < 28 else f"linked-{index}")
            else:
                owner = ("client", f"guest-{index}")
            kind = "batch" if index < 8 else ""
            tickets.append(await queue.acquire(owner, index >= 40, kind, unexpected_wait))

        waits = []
        ordinary = asyncio.create_task(queue.acquire(("user", "next"), False, "", waits.append))
        await asyncio.sleep(0)
        assert not ordinary.done()
        assert waits == ["active_requests"]
        for index in range(16):
            owner = ("user", "player" if index < 4 else f"live-{index}")
            tickets.append(await queue.acquire(owner, index >= 8, "", unexpected_wait, gameplay=True))

        assert queue.running == 96 and queue.guests == 48
        assert queue.counts["batch"] == 8
        ordinary.cancel()
        await asyncio.gather(ordinary, return_exceptions=True)
        assert not any(queue.waiting)
        for ticket in tickets:
            queue.release(ticket)
        assert not queue.counts and queue.running == 0

    asyncio.run(check())


def test_verified_gameplay_retains_tokens_during_background_burst(monkeypatch):
    monkeypatch.setattr(limits.Buckets, "clock", staticmethod(lambda: 0.))

    async def record_identity(scope, receive, send):
        scope["buildplay.identity"]["user"] = ("verified", True)
        await Response()(scope, receive, send)

    app = limits.RequestLimits(record_identity, trusted=lambda request: False)
    headers = {"X-User-Id": "account", "X-User-Password": "fixture"}
    client = TestClient(app)
    assert client.get("/admission-test", headers=headers).status_code == 200
    for _ in range(390):
        assert client.get("/admission-test", headers=headers).status_code == 200
    assert client.get("/admission-test", headers=headers).status_code == 429
    for _ in range(10):
        assert client.post("/matches/test/moves", headers=headers).status_code == 200
    denied = client.post("/matches/test/moves", headers=headers)
    assert denied.status_code == 429 and denied.headers["X-BuildPlay-Busy"] == "1"


def test_gameplay_pressure_pauses_background_work_without_spending_its_budget(monkeypatch):
    now = 100.
    monkeypatch.setattr(limits.time, "monotonic", lambda: now)
    rate = limits.GameValidationRate(lambda: {"process_cpu_percent": 0, "machine_cpu_percent": 0},
                                     lambda: False)
    queue = limits.Admission(rate.note_gameplay_pressure)

    async def check():
        tickets = [await queue.acquire(("user", index), False, "", gameplay=True) for index in range(8)]
        for ticket in tickets:
            queue.release(ticket)

    asyncio.run(check())
    with pytest.raises(HTTPException) as rejected:
        rate.check()
    assert rejected.value.status_code == 503
    assert rejected.value.headers is not None
    assert rejected.value.headers["Retry-After"] == "30"
    now += 30
    for _ in range(3):
        rate.check()


def test_prolonged_gameplay_receipt_is_checked_and_alerted_once(monkeypatch):
    now = 100.
    monkeypatch.setattr(limits.time, "monotonic", lambda: now)
    monkeypatch.setattr(limits, "MAX_WAITING_PER_CLASS", 0)
    monitor = Monitor()
    alerts = []
    monkeypatch.setattr(monitor, "note_gameplay_retry_wait", lambda *fields: alerts.append(fields))
    client = TestClient(limits.RequestLimits(Response(), trusted=lambda request: False, monitor=monitor))
    visitor = {"X-Visitor-Id": "player", "X-Portal-Platform": "ios"}
    refusal = client.post("/matches/example/moves", headers=visitor)
    receipt = refusal.headers["X-BuildPlay-Retry-Receipt"]
    retry = {"X-BuildPlay-Gameplay-Retry": f"{receipt}:2:6000"}
    assert refusal.status_code == 429

    now += 4
    assert client.post("/client-errors", headers={**visitor, **retry}).status_code == 429
    now += 2
    assert client.post("/client-errors", headers={**retry, "X-Visitor-Id": "different"}).status_code == 429
    assert alerts == []
    assert client.post("/client-errors", headers={**visitor, **retry}).status_code == 202
    assert client.post("/client-errors", headers={**visitor, **retry}).status_code == 429
    assert client.post("/matches/example/moves", headers={**visitor, **retry}).status_code == 429
    assert alerts == [(receipt, "match_move", "ios", 2, 6000)]
