"""A shared puzzle is a synthetic game, independent of owned match history."""
import base64
import subprocess
from unittest.mock import patch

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
