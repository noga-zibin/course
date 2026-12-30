"""The stale-while-revalidate read cache in front of Firestore."""

import pytest
from dataclasses import dataclass

from game_platform.read_cache import ReadCache, default_max_bytes, estimate_size
from game_platform.scaling_service import LOGIC_CACHE_LIMIT


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_cache(**kwargs):
    clock = Clock()
    jobs = []
    cache = ReadCache(clock=clock, submit=jobs.append, **kwargs)
    return cache, clock, jobs


def drain(jobs):
    while jobs:
        jobs.pop(0)()


def test_logic_cache_limit_is_2000():
    assert LOGIC_CACHE_LIMIT == 2000


def test_default_budget_is_positive():
    assert default_max_bytes() > 0


@pytest.mark.parametrize("value, expected", [
    (None, 16), (True, 16), (123, 16), (1.5, 16),
    ("é🧩", 66), (b"\xff\x00", 66),
    ({}, 64), ([], 64), ((), 64),
    ({12: [None, "é"]}, 275),
    (object(), 64), (set(), 64),
])
def test_size_estimates_keep_existing_cache_budget_units(value, expected):
    assert estimate_size(value) == expected


def test_size_estimates_preserve_subclasses_and_dataclass_fields():
    class Number(int):
        pass

    class Label(str):
        def __str__(self):
            return "alias"

    class Mapping(dict):
        pass

    class Sequence(tuple):
        pass

    @dataclass(frozen=True, slots=True)
    class Payload:
        payload: dict
        label: str = "漢"

    assert estimate_size(Number(4)) == 16
    assert estimate_size(Label("é")) == 65
    assert estimate_size({Label("é"): None}) == 149
    assert estimate_size(Mapping({Label("é"): Sequence((Number(4),))})) == 213
    assert estimate_size(Payload(payload={"é": (1, None)})) == 494
    assert estimate_size(Payload) == 64


def test_size_counts_repeated_references_and_preserves_exact_eviction_boundary():
    shared = {"leaf": b"xx"}
    value = [shared, shared]
    assert estimate_size(value) == 460
    cache, _, _ = make_cache(max_bytes=460)
    cache.put("fits", value)
    assert cache._total_bytes == 460
    assert "fits" in cache._entries
    cache.put("replacement", None)
    assert cache._total_bytes == 16
    assert "fits" not in cache._entries


def test_miss_fetches_once_then_serves_from_cache():
    cache, clock, jobs = make_cache()
    calls = []
    fetch = lambda: calls.append(1) or {"v": len(calls)}
    assert cache.get_or_fetch("k", fetch) == {"v": 1}
    assert cache.get_or_fetch("k", fetch) == {"v": 1}
    assert len(calls) == 1
    assert jobs == []


def test_game_reads_keep_a_longer_refresh_window_than_other_reads():
    from game_platform.query_store import _read_refresh_seconds

    cache, clock, jobs = make_cache(refresh_seconds_for_key=_read_refresh_seconds)
    version = ("doc", "prod_game_versions/version")
    visibility = ("doc", "prod_games/current")
    for key in (version, visibility):
        cache.put(key, "old")
    clock.now = 2
    assert cache.get_or_fetch(version, lambda: "new") == "old"
    assert not jobs
    assert cache.get_or_fetch(visibility, lambda: "new") == "old"
    assert len(jobs) == 1
    drain(jobs)
    clock.now = 181
    assert cache.get_or_fetch(version, lambda: "new") == "old"
    assert len(jobs) == 1
    drain(jobs)
    assert cache.get_or_fetch(version, lambda: "unexpected") == "new"


@pytest.mark.parametrize("batched", [False, True])
def test_cold_fetch_cannot_restore_an_invalidated_payload(batched):
    cache, _, _ = make_cache()

    def fetch():
        cache.clear()
        return "before deletion"

    if batched:
        assert cache.get_or_fetch_many(["bundle"], lambda keys: {"bundle": fetch()}) == {
            "bundle": "before deletion",
        }
    else:
        assert cache.get_or_fetch("bundle", fetch) == "before deletion"
    assert cache.get_or_fetch("bundle", lambda: "after deletion") == "after deletion"


def test_stale_hit_serves_old_value_and_refreshes_in_background():
    cache, clock, jobs = make_cache()
    source = [{"v": 1}]
    fetch = lambda: {"v": source[0]["v"]}
    assert cache.get_or_fetch("k", fetch) == {"v": 1}
    source[0]["v"] = 2
    clock.now += 0.5  # still fresh: no refresh scheduled
    assert cache.get_or_fetch("k", fetch) == {"v": 1}
    assert jobs == []
    clock.now += 1.0  # stale: served immediately, one refresh scheduled
    assert cache.get_or_fetch("k", fetch) == {"v": 1}
    assert len(jobs) == 1
    assert cache.get_or_fetch("k", fetch) == {"v": 1}  # no second refresh
    assert len(jobs) == 1
    drain(jobs)
    assert cache.get_or_fetch("k", fetch) == {"v": 2}


def test_failed_refresh_keeps_serving_the_stale_value():
    cache, clock, jobs = make_cache()
    assert cache.get_or_fetch("k", lambda: {"v": 1}) == {"v": 1}
    clock.now += 2.0

    def boom():
        raise RuntimeError("firestore unavailable")

    assert cache.get_or_fetch("k", boom) == {"v": 1}
    drain(jobs)  # the failed refresh must not raise or evict
    assert cache.get_or_fetch("k", lambda: {"v": 3}) == {"v": 1}
    assert jobs == []  # retries are throttled to one per refresh window
    clock.now += 1.5
    assert cache.get_or_fetch("k", lambda: {"v": 3}) == {"v": 1}
    drain(jobs)
    assert cache.get_or_fetch("k", lambda: {"v": 3}) == {"v": 3}


def test_refresh_does_not_regress_a_write_through():
    cache, clock, jobs = make_cache()
    assert cache.get_or_fetch("k", lambda: {"v": 1}) == {"v": 1}
    clock.now += 2.0

    def fetch():
        cache.put("k", {"v": 3})  # a local write commits mid-refresh
        return {"v": 2}  # the refresh's older read must not overwrite it

    assert cache.get_or_fetch("k", fetch) == {"v": 1}
    drain(jobs)
    assert cache.get_or_fetch("k", lambda: {"v": 9}) == {"v": 3}


@pytest.mark.parametrize("batched", [False, True])
@pytest.mark.parametrize("invalidation", ["drop", "clear"])
def test_refresh_cannot_restore_an_invalidated_entry(batched, invalidation):
    cache, clock, jobs = make_cache()
    cache.put("k", {"v": 1})
    clock.now += 2.0

    def fetch():
        # A write invalidates the old snapshot while its refresh is in flight.
        if invalidation == "clear":
            cache.clear()
        else:
            cache.drop_where(lambda key: key == "k")
        return {"v": 2}

    if batched:
        assert cache.get_or_fetch_many(["k"], lambda keys: {"k": fetch()}) == {"k": {"v": 1}}
    else:
        assert cache.get_or_fetch("k", fetch) == {"v": 1}
    drain(jobs)
    # The invalidated snapshot must stay absent so this read loads current data.
    assert cache.get_or_fetch("k", lambda: {"v": 3}) == {"v": 3}


def test_put_writes_through():
    cache, clock, jobs = make_cache()
    assert cache.get_or_fetch("k", lambda: {"v": 1}) == {"v": 1}
    cache.put("k", {"v": 2})
    assert cache.get_or_fetch("k", lambda: {"v": 3}) == {"v": 2}


def test_update_does_not_fill_a_cold_cache_or_extend_freshness():
    cache, clock, jobs = make_cache()
    assert not cache.update_if_present("k", lambda value: pytest.fail("cold update"))
    cache.put("k", {"ids": ["a", "b"]})
    clock.now = 0.9
    assert cache.update_if_present("k", lambda value: {"ids": value["ids"][1:]})
    assert cache.get_or_fetch("k", lambda: pytest.fail("unexpected reload")) == {"ids": ["b"]}
    clock.now = 1.1
    assert cache.get_or_fetch("k", lambda: {"ids": ["b", "c"]}) == {"ids": ["b"]}
    assert len(jobs) == 1
    drain(jobs)
    assert cache.get_or_fetch("k", lambda: pytest.fail("unexpected reload")) == {"ids": ["b", "c"]}


@pytest.mark.parametrize("batched", [False, True])
def test_refresh_cannot_restore_values_removed_by_an_update(batched):
    cache, clock, jobs = make_cache()
    cache.put("k", {"ids": ["a", "b"]})
    clock.now = 2

    def fetch():
        cache.update_if_present("k", lambda value: {"ids": value["ids"][1:]})
        return {"ids": ["a", "b"]}

    if batched:
        cache.get_or_fetch_many(["k"], lambda keys: {"k": fetch()})
    else:
        cache.get_or_fetch("k", fetch)
    drain(jobs)
    assert cache.get_or_fetch("k", lambda: pytest.fail("unexpected reload")) == {"ids": ["b"]}
    assert jobs == []


def test_update_retries_against_a_concurrent_write():
    cache, _, _ = make_cache()
    cache.put("k", {"ids": ["a", "b"]})
    seen = []

    def remove(value):
        seen.append(value)
        if len(seen) == 1:
            cache.put("k", {"ids": ["a", "b", "c"]})
        return {"ids": [item for item in value["ids"] if item != "a"]}

    assert cache.update_if_present("k", remove)
    assert len(seen) == 2
    assert cache.get_or_fetch("k", lambda: pytest.fail("unexpected reload")) == {"ids": ["b", "c"]}


def test_lru_eviction_by_bytes():
    cache, clock, jobs = make_cache(max_bytes=estimate_size({"s": "x" * 100}) * 2)
    calls = {"a": 0, "b": 0, "c": 0}

    def fetch(name):
        return lambda: calls.__setitem__(name, calls[name] + 1) or {"s": name * 100}

    cache.get_or_fetch("a", fetch("a"))
    cache.get_or_fetch("b", fetch("b"))
    cache.get_or_fetch("a", fetch("a"))  # a is now most recently used
    cache.get_or_fetch("c", fetch("c"))  # evicts b, the least recently used
    cache.get_or_fetch("a", fetch("a"))
    cache.get_or_fetch("c", fetch("c"))
    cache.get_or_fetch("b", fetch("b"))  # b was evicted: fetched again
    assert calls == {"a": 1, "b": 2, "c": 1}


def test_oversized_value_is_never_cached():
    cache, clock, jobs = make_cache(max_bytes=10)
    calls = []
    fetch = lambda: calls.append(1) or {"s": "x" * 1000}
    cache.get_or_fetch("big", fetch)
    cache.get_or_fetch("big", fetch)
    assert len(calls) == 2


def test_large_dataclass_payload_counts_toward_the_memory_budget():
    @dataclass(frozen=True)
    class Record:
        payload: dict

    cache, _, _ = make_cache(max_bytes=1024)
    calls = []
    record = Record({'nested': ['x' * 4096]})
    fetch = lambda: calls.append(1) or record
    assert cache.get_or_fetch('record', fetch) == record
    assert cache.get_or_fetch('record', fetch) == record
    assert len(calls) == 2


def test_clear_drops_everything():
    cache, clock, jobs = make_cache()
    cache.put("a", {"v": 1})
    cache.clear()
    calls = []
    assert cache.get_or_fetch("a", lambda: calls.append(1) or {"v": 2}) == {"v": 2}
    assert calls == [1]


def test_drop_where_removes_only_matching_keys():
    cache, clock, jobs = make_cache()
    cache.put(("query", "games", (), 10, None), [("g1", {"v": 1})])
    cache.put(("query", "users", (), 10, None), [("u1", {"v": 1})])
    cache.put(("doc", "games/g1"), {"v": 1})
    cache.drop_where(lambda k: k[0] == "query" and k[1] == "games")
    calls = []
    fetch = lambda: calls.append(1) or [("g2", {"v": 2})]
    assert cache.get_or_fetch(("query", "games", (), 10, None), fetch) == [
        ("g2", {"v": 2})
    ]
    assert calls == [1]
    assert cache.get_or_fetch(("query", "users", (), 10, None), fetch) == [
        ("u1", {"v": 1})
    ]
    assert cache.get_or_fetch(("doc", "games/g1"), lambda: {"v": 9}) == {"v": 1}


def test_many_fetches_missing_in_one_batch_and_refreshes_stale():
    cache, clock, jobs = make_cache()
    cache.put("a", {"v": 1})
    clock.now += 2.0  # a is stale now
    cache.put("b", {"v": 1})  # b is fresh
    batches = []

    def fetch_many(keys):
        batches.append(list(keys))
        return {key: {"v": 2} for key in keys}

    result = cache.get_or_fetch_many(["a", "b", "c"], fetch_many)
    assert result == {"a": {"v": 1}, "b": {"v": 1}, "c": {"v": 2}}
    assert batches == [["c"]]  # only the miss was fetched synchronously
    assert len(jobs) == 1  # one batched background refresh for the stale key
    drain(jobs)
    assert batches == [["c"], ["a"]]
    assert cache.get_or_fetch("a", lambda: {"v": 9}) == {"v": 2}


def test_served_values_are_copies():
    cache, clock, jobs = make_cache()
    value = cache.get_or_fetch("k", lambda: {"nested": {"v": 1}})
    value["nested"]["v"] = 99  # mutating the served copy must not corrupt
    assert cache.get_or_fetch("k", lambda: {"nested": {"v": 2}}) == {
        "nested": {"v": 1}
    }


def test_stale_backlog_has_a_shared_bound_and_recovers(monkeypatch):
    from game_platform import read_cache
    monkeypatch.setattr(read_cache, "_MAX_REFRESH_KEYS", 2)
    cache, clock, jobs = make_cache()
    for key in "abc":
        cache.put(key, "old")
    clock.now += 2
    fetch = lambda keys: {key: "new" for key in keys}
    cache.get_or_fetch_many("abc", fetch)
    assert len(cache._inflight) == 2
    assert cache.get_or_fetch("c", lambda: "new") == "old"
    assert len(jobs) == 1
    drain(jobs)
    cache.get_or_fetch("c", lambda: "new")
    assert len(jobs) == 1


def test_background_batches_keep_serving_the_complete_snapshot(monkeypatch):
    from game_platform.read_cache import paced_rows, refreshing

    cache, clock, jobs = make_cache(refresh_seconds=180)
    waits = []

    def wait(delay):
        waits.append(delay)
        assert cache.get_or_fetch("catalog", lambda: []) == ["old"]
        return False

    monkeypatch.setattr(cache._stop, "wait", wait)
    assert cache.get_or_fetch("cold", lambda: list(paced_rows(range(822)))) == list(range(822))
    assert not waits
    cache.put("catalog", ["old"])
    clock.now = 181
    assert cache.get_or_fetch("catalog", lambda: list(paced_rows(range(822)))) == ["old"]
    drain(jobs)
    assert not refreshing()
    assert len(waits) == 12 and sum(waits) == pytest.approx(45)
    assert cache.get_or_fetch("catalog", lambda: []) == list(range(822))


def test_many_refresh_skips_replaced_keys_between_bounded_batches(monkeypatch):
    cache, clock, jobs = make_cache()
    batches, waits = [], []
    for key in range(75):
        cache.put(key, "old")
    clock.now = 2

    def pause(delay):
        waits.append(delay)
        cache.put(33, "newer")
        return False

    def refresh(keys):
        batches.append(keys)
        return dict.fromkeys(keys, "fresh")

    monkeypatch.setattr(cache._stop, "wait", pause)
    assert cache.get_or_fetch_many(range(75), refresh) == dict.fromkeys(range(75), "old")
    drain(jobs)
    assert list(map(len, batches)) == [32, 31, 11]
    assert waits == [0.02, 0.02]
    assert cache.get_or_fetch_many(range(75), refresh) == {**dict.fromkeys(range(75), "fresh"), 33: "newer"}
