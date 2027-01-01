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

SCHEMAS = {"state": True, "move": {"const": {"step": 1}}, "view": True}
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
                               "code": "<div></div>", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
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
                               "code": "<div></div>", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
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
                            "code": "<div></div>", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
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


def test_boolean_is_not_a_numeric_puzzle_move(api: Api):
    owner = api.new_user("Solver")
    game = api.create_game({"name": "Practice", "allowed_player_counts": [2],
                            "code": "<div></div>", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
    card = api.ok("GET", "/daily-puzzles/today", params={"game_id": game})
    endpoint = card["path"].replace("/puzzle/", "/daily-puzzles/")
    wrong = {"moves": [{"step": True}]}
    assert api.ok("POST", endpoint + "/hint", json=wrong) is None
    assert api.request("POST", endpoint + "/play", json=wrong).status_code == 400
    assert api.ok("GET", "/admin/puzzles/requests")["items"] == []
    assert api.ok("POST", endpoint + "/hint", json={"moves": [{"step": 1}]})["move"] == {"step": 1}


def _edition(start: dict) -> list[dict]:
    return [
        dict(title=f"Position {i}", solution=[{"step": 1}] * (start["limit"] * 2 - 1),
             puzzle=dict(start, state={**start["state"], "marker": i}, view={**start["view"], "marker": i}))
        for i in range(30)]


def test_new_game_links_and_personalized_puzzles_before_carousel_refresh():
    from game_platform.tests.test_carousel_cache import setup_catalog

    store, api, owner, _, _, jobs = setup_catalog()
    try:
        snapshot = store.game_catalog()
        game = api.create_game({"name": "Practice", "allowed_player_counts": [2],
                                "code": "fixture", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
        api.new_match(owner=owner, game_id=game, joiners=[api.new_user("Opponent")])
        assert api.platform.puzzle_history(owner) == {game: 1}
        assert game not in snapshot.games
        assert store.game_catalog() is snapshot
        links = ("/game/practice", "/tournament/practice")
        sitemap = api.client.get("/sitemap.xml").text
        for link in links:
            assert link + "</loc>" in sitemap
            assert api.client.get(link).status_code == 200
        assert "/game/practice" in api.client.get("/game-index").text
        today = "/daily-puzzles/today"
        card = api.ok("GET", today, params={"game_id": game})
        assert card and api.ok("GET", today, as_user=owner) == card
        assert api.client.get(card["path"]).status_code == 200
        endpoint = card["path"].replace("/puzzle/", "/daily-puzzles/")
        start = api.ok("GET", endpoint)
        edition = f"/admin/puzzles/{game}/{start['version']}/1"
        api.ok("POST", edition, json=_edition(start))
        published = api.ok("GET", today, params={"game_id": game})
        assert published and published != card
        assert published["path"] + "</loc>" in api.client.get("/sitemap.xml").text
        assert api.ok("GET", today, as_user=owner) == published
        assert api.client.get(published["path"]).status_code == 200

        # Playing the generated fallback while an old edition awaits review
        # must not allow a refill to replace the restored, unplayed cards.
        book = store.get_analytics("puzzle_books", game)
        assert book
        book.pop("proof")
        store.put_analytics("puzzle_books", game, book)
        assert api.ok("GET", today, as_user=owner) == card
        api.ok("POST", endpoint + "/play", json={"moves": [{"step": 1}]})
        requests = "/admin/puzzles/requests"
        assert api.ok("GET", requests)["items"][0]["batch"] == 2
        assert api.ok("POST", edition, params={"review": "true"}, json=[])["count"] == 30
        assert not api.ok("GET", requests)["items"]
        assert api.ok("GET", today, as_user=owner) == published
        assert api.client.get(published["path"]).status_code == 200
        assert store.game_catalog() is snapshot

        api.platform.unpublish_game(game_id=game)
        sitemap = api.client.get("/sitemap.xml").text
        assert published["path"] not in sitemap
        for link in links:
            assert link not in sitemap
            assert api.client.get(link).status_code == 404
        assert "/game/practice" not in api.client.get("/game-index").text
        assert api.client.get(card["path"]).status_code == 404
        assert api.client.get(published["path"]).status_code == 404
        assert api.ok("GET", today, as_user=owner) is None
        assert not jobs
    finally:
        api.client.close()
        store.close()


def test_deleted_game_no_longer_advertises_its_published_puzzles(api: Api):
    owner = api.new_user("Editor")
    game = api.create_game({"name": "Practice", "allowed_player_counts": [2],
                            "code": "<div></div>", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
    params = {"game_id": game}
    today, archive = "/daily-puzzles/today", "/daily-puzzles/archive"
    card = api.ok("GET", today, params=params)
    start = api.ok("GET", card["path"].replace("/puzzle/", "/daily-puzzles/"))
    api.ok("POST", f"/admin/puzzles/{game}/{start['version']}/1", json=_edition(start))
    api.new_match(owner=owner, game_id=game, joiners=[api.new_user("Opponent")])
    published = api.ok("GET", archive, params=params)["items"][0]
    assert api.ok("GET", today, params=params) == published
    assert api.ok("GET", today, as_user=owner) == published
    assert api.client.get(published["path"]).status_code == 200

    api.platform.delete_game(game_id=game)
    assert api.client.get(published["path"]).status_code == 404
    assert api.ok("GET", today, params=params) is None
    assert api.ok("GET", today, as_user=owner) is None
    assert api.request("GET", archive, params=params).status_code == 404


def test_editorial_archive_rotation_and_one_hint_per_decision(api: Api):
    owner = api.new_user("Editor")
    game = api.create_game({"name": "Practice", "allowed_player_counts": [2],
                            "code": "<div></div>", "server_code": RULES, "game_schemas": SCHEMAS}, owner)["id"]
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
    entries = _edition(start)
    assert api.client.post(publish+"1", json=entries).status_code == 401
    assert api.ok("POST", endpoint+"/solve", json={"moves": entries[0]["solution"]})
    assert not api.ok("POST", endpoint+"/solve", json={"moves": [move]})
    # A well-shaped edition with an impossible win must not be published.
    impossible = dict(entries[0], puzzle=dict(entries[0]["puzzle"], state={"n": -10}))
    assert api.request("POST", publish+"1", json=[impossible, *entries[1:]]).status_code == 400
    assert api.request("POST", publish+"1", json=entries[:29]).status_code == 400
    assert api.request("POST", publish+"1", json=[entries[0]] * 30).status_code == 400
    for _ in range(2):
        assert api.ok("POST", publish+"1", json=entries) == {"batch": 1, "count": 30}
    assert not api.ok("GET", requests)["items"]
    page = api.ok("GET", archive, params=params)
    cards = page["items"]
    assert len(cards) == len({c["date"] for c in cards}) == 30
    with patch.object(daily_puzzle, "puzzle_for", side_effect=AssertionError("unexpected simulation")):
        sitemap = api.client.get("/sitemap.xml").text
    assert all(sitemap.count(card["path"] + "</loc>") == 1 for card in cards)
    share = api.client.get(cards[0]["path"] + "?utm_source=example")
    assert f'<link rel="canonical" href="https://buildplay.fun{cards[0]["path"]}">' in share.text
    assert "<title>Practice · Position 0 · Daily Puzzle on BuildPlay</title>" in share.text
    assert cards[0]["date"] < position["date"]
    # The old storage format contained only a cooperative line. Neither
    # the archive nor the direct share can bypass the proof requirement.
    store = api.platform._store
    book = store.get_analytics("puzzle_books", game)
    assert book
    book.pop("proof")
    store.put_analytics("puzzle_books", game, book)
    # The archive must also be restored by review so it remains readable after rollover.
    store.put_analytics("puzzle_positions", f"{game}/archive/1", {"cards": cards})
    key = f"{game}/3"
    row = store.get_analytics("puzzle_positions", key)
    assert row
    row.pop("proof")
    store.put_analytics("puzzle_positions", key, row)
    assert not api.ok("GET", archive, params=params)["items"]
    assert "/puzzle/" not in api.client.get("/sitemap.xml").text
    assert api.request("GET", cards[0]["path"].replace("/puzzle/", "/daily-puzzles/")).status_code == 404
    assert api.ok("POST", publish+"1", params={"review":"true"}, json=[])["count"] == 30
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
    with patch.object(daily_puzzle, "puzzle_for", return_value=None):
        assert api.ok("GET", today, params=params) == cards[0]
        assert api.ok("GET", today, params={**params, "on_date": cards[0]["date"]}) is None
    with patch.object(daily_puzzle, "puzzle_for", side_effect=daily_puzzle.Busy):
        assert api.ok("GET", today, params=params) == cards[0]
        assert api.request("GET", today, params={**params, "on_date": cards[0]["date"]}).status_code == 503
    assert api.request("POST", publish+"2", json=entries).status_code == 409
    for entry in entries:
        entry["puzzle"]["view"]["marker"] += 30
        entry["puzzle"]["state"]["marker"] += 30
    api.ok("POST", publish+"2", json=entries)
    sitemap = api.client.get("/sitemap.xml").text
    assert sitemap.count("/puzzle/") == 60
    assert cards[0]["path"] + "</loc>" in sitemap
    assert api.ok("GET", archive, params=params)["previous"] == 1
    assert api.ok("GET", archive, params={**params, "batch":"1"}) == page
    store.put_analytics("puzzle_positions", f"{game}/archive/1", {"cards": cards})
    assert api.ok("GET", archive, params=params)["previous"] is None
    assert cards[0]["path"] + "</loc>" not in api.client.get("/sitemap.xml").text
    assert api.ok("GET", cards[0]["path"].replace("/puzzle/", "/daily-puzzles/"))["view"]["marker"] == 0
    assert not api.ok("GET", requests)["items"]


def test_replay_only_puzzle_accepts_a_faster_solo_finish(api: Api):
    # The generator sees only unit steps, but the open move schema lets the
    # solver jump straight to the goal without giving anyone a reply.
    game = api.create_game({"name": "Practice", "allowed_player_counts": [1], "code": "fixture",
                            "server_code": RULES.replace("state.n % 2", "0")}, api.new_user("Solver"))["id"]
    card = api.ok("GET", "/daily-puzzles/today", params={"game_id": game})
    assert card["limit"] >= 2
    endpoint = card["path"].replace("/puzzle/", "/daily-puzzles/")
    start = api.ok("GET", endpoint)
    finish = {"step": 9 - start["state"]["n"]}
    assert api.ok("POST", endpoint + "/solve", json={"moves": [finish]})
    assert not api.ok("POST", endpoint + "/solve", json={"moves": [{"step": 1}]})
    assert not api.ok("POST", endpoint + "/solve", json={"moves": [finish, finish]})


def test_forced_win_covers_every_reply_with_branch_specific_moves():
    from game_platform import puzzle_proof
    from game_platform.game_logic import GameLogic

    # A bot always passes (0). The 41st defense refutes the tempting
    # opening. On the safe opening every response needs a different answer.
    rules = """
    const game = {
      randomMove(){ return 0; },
      applyMove(s, id, m) {
        if (s.step === 0) {
          if (m > 1 || (m === 1 && !s.safe)) throw new InvalidMove("bad opening");
          return {state:{step:1, bait:m===0, legal_moves:[0]},turn:["b"]};
        }
        if (s.step === 1)
          return {state:{step:2, answer:m, blocked:s.bait && m===40},turn:["a"]};
        const winner = !s.blocked && m === s.answer ? "a" : "b";
        return {state:{step:3},turn:null,outcome:{kind:"win",winner_ids:[winner]}};
      }
    };
    """
    schema = {"type":"integer", "minimum":0, "maximum":40}
    logic = GameLogic(rules, game_schemas=dict(SCHEMAS, move=schema))
    puzzle = dict(players=[dict(id=i, kind="human", active=True) for i in ("a", "b")],
                  state={"step":0}, index=0, turn=["a"], seat=0, limit=2, seed=1, vary=True)
    assert puzzle_proof.prove(logic, schema, puzzle, [0, 0, 0]) is None
    puzzle["state"] = {"step":0, "safe":True}
    proof = puzzle_proof.prove(logic, schema, puzzle, [0, 0, 0])
    assert proof and proof["_line"] == [1, 0, 0]
    assert puzzle_proof.prove(logic, schema, puzzle, [1, 0, 0], [0, 0, 0]) is None
    assert puzzle_proof.prove(logic, schema, puzzle, [1, 0, 0], [1, 40, 40])
    assert not puzzle_proof.prove(logic, schema, puzzle, [1, 0, 0], [1, 40, 0])
    assert not puzzle_proof.prove(logic, True, puzzle, [1, 0, 0])


def test_custom_goal_must_be_forced_before_the_last_decision_expires():
    from game_platform import puzzle_proof
    from game_platform.game_logic import GameLogic

    rules = """
    const game = {
      applyMove(s, actor, m) {
        return {state:{n:s.n+1, blocked:s.blocked || (s.n===1 && m===1 && !s.safe), safe:s.safe},
                turn:[actor==='a'?'b':'a']};
      },
      puzzleGoal(s, me, data, ctx) {return me==='a' && !s.blocked && ctx.move_count===data.target;}
    };
    """
    schema = {"enum": [0, 1]}
    logic = GameLogic(rules, game_schemas=dict(SCHEMAS, move=schema))
    puzzle: dict = dict(players=[dict(id=i, kind="human", active=True) for i in ("a", "b")],
                  state={"n": 0, "safe": False}, index=0, turn=["a"], seat=0, limit=2, seed=1,
                  vary=True, goal={"data": {"target": 3}})
    line = [0, 0, 0]
    assert not puzzle_proof.prove(logic, schema, puzzle, line, line)
    puzzle["state"]["safe"] = True
    assert puzzle_proof.prove(logic, schema, puzzle, line, [1, 1, 1])
    for target in (0, 2, 4):
        puzzle["goal"]["data"]["target"] = target
        assert not puzzle_proof.prove(logic, schema, puzzle, line, line)


def test_editorial_goal_keeps_room_for_the_reply_that_reaches_it():
    from game_platform import puzzle_proof
    from game_platform.game_logic import GameLogic

    # Both defenses take two solver decisions. The preferred one ends
    # on the solver's turn (a,b,b,a), the other on a reply (a,b,a,b).
    rules = """
    const game = {
      applyMove(s, actor, m) {
        const next = s.n === 1 && m === 0 ? 'b' : actor === 'a' ? 'b' : 'a';
        return {state:{n:s.n+1}, turn:[next]};
      },
      puzzleGoal(s) {return s.n === 4;}
    };
    """
    schema = {"enum": [0, 1]}
    logic = GameLogic(rules, game_schemas=dict(SCHEMAS, move=schema))
    puzzle = dict(players=[dict(id=i, kind="human", active=True) for i in ("a", "b")],
                  state={"n": 0}, index=0, turn=["a"], seat=0, limit=3, seed=1,
                  vary=False, goal={"data": {}})
    proof = puzzle_proof.prove(logic, schema, puzzle, [0, 0, 0, 0, 0])
    assert proof and proof["limit"] == 3
    assert proof["_line"] == [0, 1, 0, 0]
    assert puzzle_proof.prove(logic, schema, {**puzzle, **proof}, proof["_line"], proof["_line"])
    assert not puzzle_proof.prove(logic, schema, dict(puzzle, limit=2), proof["_line"])


def test_editorial_goal_prefers_two_decisions_over_one_and_a_spare():
    from game_platform import puzzle_proof
    from game_platform.game_logic import GameLogic

    # Both defenses need a budget of two. The longer a,b,b,b branch
    # reaches the goal on a reply but only asks the solver to move once.
    rules = """
    const game = {
      applyMove(s, actor, m) {
        const delay = s.n === 1 ? m === 1 : s.delay;
        return {state:{n:s.n+1, delay}, turn:[s.n === 1 && !delay ? 'a' : 'b']};
      },
      puzzleGoal(s) {return s.n === (s.delay ? 4 : 3);}
    };
    """
    schema = {"enum": [0, 1]}
    logic = GameLogic(rules, game_schemas=dict(SCHEMAS, move=schema))
    puzzle = dict(players=[dict(id=i, kind="human", active=True) for i in ("a", "b")],
                  state={"n": 0, "delay": False}, index=0, turn=["a"], seat=0, limit=2, seed=1,
                  vary=False, goal={"data": {}})
    line = [0, 0, 0]
    proof = puzzle_proof.prove(logic, schema, puzzle, line)
    assert proof and proof["limit"] == 2 and proof["_line"] == line
    assert proof["replies"] == {"1": {"actor": "b", "move": 0}}
