"""A shared puzzle is a synthetic game, independent of owned match history."""
import asyncio
import base64
import subprocess
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from unittest.mock import patch

import pytest

from game_platform import daily_puzzle, match_board_preview
from game_platform.tests.helpers import Api

RULES = """
const game = {
  newMatch(ctx) {return {state:{n:0}, turn:[ctx.players[0].id]};},
  randomMove() {return {step:1};},
  applyMove(s, id, move, ctx) {
    const state = {n:s.n+move.step};
    if (state.n === 9) return {state,turn:null,outcome:{kind:'win',winner_ids:[id]}};
    return {state, turn:[ctx.players[state.n % 2].id]};
  },
  viewFor(s, id) {return {at:s.n, for:id};}
};
"""


def test_concurrent_catalog_reads_share_one_simulation(api: Api):
    owner = api.new_user("Puzzle solver")
    game_id = api.create_game({"name": "Race", "allowed_player_counts": [2],
                               "code": "<div></div>", "server_code": RULES}, owner)["id"]
    game = api.platform.get_game(game_id)
    joined = threading.Event()

    class ObservedFuture(Future):
        def result(self, timeout=None):
            joined.set()
            return super().result(timeout)

    def simulate(*args, **kwargs):
        assert joined.wait(5)
        return subprocess.CompletedProcess(args, 0, stdout=b'{"path":"/puzzle/example/1/2026-01-01/0"}')

    with patch.object(daily_puzzle, "Future", ObservedFuture), \
            patch.object(daily_puzzle.subprocess, "run", side_effect=simulate) as worker, \
            ThreadPoolExecutor(2) as pool:
        reads = [pool.submit(daily_puzzle.puzzle_for, game, "2026-01-01") for _ in range(2)]
        first, second = (read.result() for read in reads)
        assert first and first == second == daily_puzzle.puzzle_for(game, "2026-01-01", 0)
        worker.assert_called_once()


def test_duplicate_timeout_does_not_replace_in_progress_work():
    key = ("daily-puzzle", "preview")

    def render():
        with pytest.raises(daily_puzzle.Busy):
            daily_puzzle.shared_result(key, lambda: pytest.fail("duplicate render"), timeout=0)
        return b"image"

    assert daily_puzzle.shared_result(key, render, timeout=1) == b"image"
    assert daily_puzzle.shared_result(key, lambda: b"next", timeout=1) == b"next"


def test_cold_card_waits_for_capacity_without_starting_extra_workers(api: Api, monkeypatch):
    owner = api.new_user("Puzzle solver")
    game_id = api.create_game({"name": "Race", "allowed_player_counts": [2],
                               "code": "<div></div>", "server_code": RULES}, owner)["id"]
    game = api.platform.get_game(game_id)
    waiting = threading.Event()

    class OccupiedSlot(threading.BoundedSemaphore):
        def acquire(self, blocking=True, timeout=None):
            if blocking:
                assert timeout == 2
                waiting.set()
            return super().acquire(blocking, timeout)

    slot = OccupiedSlot(1)
    slot.acquire(blocking=False)
    monkeypatch.setattr(daily_puzzle, "_slots", slot)
    with patch.object(daily_puzzle.subprocess, "run", return_value=subprocess.CompletedProcess(
            [], 0, stdout=b'null')) as worker, ThreadPoolExecutor(1) as pool:
        result = pool.submit(daily_puzzle.puzzle_for, game, "2026-01-02")
        try:
            assert waiting.wait(5)
            worker.assert_not_called()
        finally:
            slot.release()
        assert result.result(timeout=5) is None
        worker.assert_called_once()
    assert slot.acquire(blocking=False)


def test_cold_puzzle_boards_queue_once_per_key_and_cached_images_bypass_the_queue():
    async def check():
        queue = match_board_preview.PuzzlePreviewQueue()
        started = threading.Event()
        release = threading.Event()
        calls = []

        def draw(name):
            calls.append(name)
            if name == "first":
                started.set()
                assert release.wait(5)
            return name.encode()

        first = asyncio.create_task(queue.get(("test", "first"), lambda: draw("first")))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            second = asyncio.create_task(queue.get(("test", "second"), lambda: draw("second")))
            duplicate = asyncio.create_task(queue.get(("test", "second"), lambda: draw("duplicate")))
            await asyncio.sleep(0)
            assert calls == ["first"]
            with patch.dict(match_board_preview._images, {("test", "hot"): b"cached"}):
                assert await queue.get(("test", "hot"), lambda: draw("hot")) == b"cached"
            second.cancel()
            with pytest.raises(asyncio.CancelledError):
                await second
        finally:
            release.set()
        assert await first == b"first"
        assert await duplicate == b"second"
        assert calls == ["first", "second"]

    asyncio.run(check())


def test_preview_queue_bounds_distinct_work_and_releases_failed_turns():
    async def check():
        queue = match_board_preview.PuzzlePreviewQueue()
        await queue._turn.acquire()
        with patch.object(match_board_preview, "_PUZZLE_QUEUE_SECONDS", 0):
            with pytest.raises(match_board_preview.BoardPreviewUnavailable):
                await queue.get(("test", "expired"), lambda: pytest.fail("ran expired render"))
        requests = [asyncio.create_task(queue.get(("test", str(i)), lambda: b"ok")) for i in range(6)]
        try:
            await asyncio.sleep(0)
            with pytest.raises(match_board_preview.BoardPreviewUnavailable):
                await queue.get(("test", "excess"), lambda: b"overflow")
        finally:
            queue._turn.release()
        assert await asyncio.gather(*requests) == [b"ok"] * 6
        key = ("test", "retry")
        with pytest.raises(match_board_preview.BoardPreviewUnavailable):
            await queue.get(key, match_board_preview_failure)
        assert await queue.get(key, lambda: b"recovered") == b"recovered"

    def match_board_preview_failure():
        raise match_board_preview.BoardPreviewUnavailable

    asyncio.run(check())


def test_puzzle_history_and_share(api: Api):
    owner = api.new_user("Puzzle solver")
    other = api.new_user("Other player")
    game = api.create_game({"name": "Race", "allowed_player_counts": [2],
                            "code": "<div></div>", "server_code": RULES}, owner)["id"]
    today = "/daily-puzzles/today"
    lobby = api.new_match(owner=owner, game_id=game)
    assert api.ok("GET", today, as_user=owner) is None
    api.ok("POST", f"/matches/{lobby}/join", as_user=other)
    assert api.platform.puzzle_history(owner) == {game: 1}
    api.new_match(owner=owner, game_id=game, joiners=[other])
    assert api.platform.puzzle_history(owner) == {game: 2}
    assert api.platform.puzzle_history(other) == {game: 2}
    # A crashed simulation must neither take down the API nor poison the cache.
    with patch.object(daily_puzzle.subprocess, "run", side_effect=subprocess.CalledProcessError(-11, "worker")):
        assert api.client.get(today, params={"game_id": game}).status_code == 503
    card = api.ok("GET", today, as_user=owner)
    assert card == api.ok("GET", today, params={"game_id": game})
    assert 2 <= card["limit"] <= 4
    path = card["path"]
    position = api.ok("GET", path.replace("/puzzle/", "/daily-puzzles/"))
    assert position["view"]["at"] == 10 - 2 * card["limit"]
    assert len(position["replies"]) == card["limit"] - 1
    assert position["view"]["for"] == position["players"][position["seat"]]["id"]
    assert "state" not in card
    assert path + "/preview.jpg" in api.client.get(path).text
    jpeg = b"\xff\xd8puzzle\xff\xd9"
    with patch.object(match_board_preview, "render_scenes", return_value=[
        {"jpeg": base64.b64encode(jpeg).decode("ascii")},
    ]) as render:
        assert api.client.get(path + "/preview.jpg").content == jpeg
        assert api.client.head(path + "/preview.jpg").headers["cache-control"] == "no-store"
        render.assert_called_once()
    assert api.platform.puzzle_history(owner) == {game: 2}


def test_weighted_order_excludes_unplayed_games_and_is_stable():
    counts = {"frequent": 9, "rare": 1, "unplayed": 0}
    def draw(account):
        return list(daily_puzzle.weighted_order(counts, str(account), "2026-01-01"))
    assert sorted(draw(1)) == ["frequent", "rare"]
    assert draw(1) == draw(1)
    assert 850 < sum(draw(i)[0] == "frequent" for i in range(1000)) < 950


def test_editorial_archive_rotation_and_one_hint_per_decision(api: Api):
    owner = api.new_user("Editor")
    game = api.create_game({"name": "Practice", "allowed_player_counts": [2],
                            "code": "<div></div>", "server_code": RULES}, owner)["id"]
    params = {"game_id": game}
    today = "/daily-puzzles/today"
    archive = "/daily-puzzles/archive"
    requests = "/admin/puzzles/requests"
    position = api.ok("GET", today, params=params)
    endpoint = position["path"].replace("/puzzle/", "/daily-puzzles/")
    start = api.ok("GET", endpoint)
    assert "_line" not in start and "solution" not in start
    assert len(api.ok("GET", archive, params=params)["dates"]) == 30
    move = {"step": 1}
    for i in range(start["limit"]):
        assert api.ok("POST", endpoint + "/hint", json={"moves": [move] * i}) == {
            "index": start["index"] + 2 * i, "move": move}
    assert api.ok("POST", endpoint + "/hint", json={"moves": [{"step": 2}]}) is None
    assert api.ok("GET", requests)["items"] == []
    for _ in range(2):
        api.ok("POST", endpoint + "/play", json={"moves": [move]})
    jobs = api.ok("GET", requests)["items"]
    assert len(jobs) == 1 and jobs[0]["id"] == game and jobs[0]["batch"] == 1
    publish = f"/admin/puzzles/{game}/{start['version']}/"
    entries: list[dict] = [
        dict(title=f"Position {i}", solution=[move] * (start["limit"] * 2 - 1),
             puzzle=dict(start, state={**start["state"], "marker": i}, view={**start["view"], "marker": i}))
        for i in range(30)]
    assert api.client.post(publish+"1", json=entries).status_code == 401
    assert api.request("POST", publish+"1", json=entries[:29]).status_code == 400
    assert api.request("POST", publish+"1", json=[entries[0]] * 30).status_code == 400
    for _ in range(2):
        assert api.ok("POST", publish+"1", json=entries) == {"batch": 1, "count": 30}
    assert not api.ok("GET", requests)["items"]
    page = api.ok("GET", archive, params=params)
    cards = page["items"]
    assert len(cards) == len({c["date"] for c in cards}) == 30
    assert cards[0]["date"] < position["date"]
    assert api.request("POST", publish+"2", json=entries).status_code == 409
    for i, card in enumerate(cards):
        assert api.ok("GET", today, params=params)["path"] == card["path"]
        path = card["path"].replace("/puzzle/", "/daily-puzzles/")
        assert api.ok("GET", path)["view"]["marker"] == i
        assert api.ok("POST", path + "/hint", json={"moves":[]})["move"] == move
        assert not api.ok("GET", requests)["items"]
        api.ok("POST", path + "/play", json={"moves":[move]})
        api.ok("POST", path + "/play", json={"moves":[move]})
    assert api.ok("GET", requests)["items"][0]["batch"] == 2
    assert api.ok("GET", today, params=params) == position
    assert api.request("POST", publish+"2", json=entries).status_code == 409
    for entry in entries:
        entry["puzzle"]["view"]["marker"] += 30
        entry["puzzle"]["state"]["marker"] += 30
    api.ok("POST", publish+"2", json=entries)
    assert api.ok("GET", archive, params=params)["previous"] == 1
    assert api.ok("GET", archive, params={**params, "batch":"1"}) == page
    assert api.ok("GET", cards[0]["path"].replace("/puzzle/", "/daily-puzzles/"))["view"]["marker"] == 0
    assert not api.ok("GET", requests)["items"]
