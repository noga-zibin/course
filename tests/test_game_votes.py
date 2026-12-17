"""Game votes: 👍 / 👎 after a finished match, one per account and game, changeable,
with per-game totals kept up to date and an admin listing."""
from game_platform.tests.helpers import TEST_MASTER, local_client
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from game_platform.api import create_app

from game_platform.json_file_store import JsonFileStore
from game_platform.service import GAME_VOTE_MIN_SHOWN, GamePlatform
from game_platform.tests.helpers import Api, error


def finished_match(api: Api, game: str, owner: str, other: str) -> str:
    """A match of [game] between [owner] and [other] that ends normally."""
    match = api.new_match(owner=owner, game_id=game, joiners=[other], start=True)
    response = api.move(match, as_user=owner, next_turn=None, state={"done": True})
    assert response.status_code == 201, response.text
    assert api.ok("GET", f"/matches/{match}", as_user=owner)["end_reason"] == "finished"
    return match


def vote(api: Api, user: str, game: str, value: str, match: str | None = None, **extra):
    body = {"vote": value, **({"match_id": match} if match else {}), **extra}
    return api.request("PUT", f"/games/{game}/vote", as_user=user, json=body)


def totals(api: Api, game: str) -> tuple[int, int]:
    """(up, down) as the store keeps them."""
    store = api.client.app.state.platform._store
    t = store.get_game_vote(game, "")[1]
    return t.up, t.down


@pytest.fixture(params=["memory", "scalable"])
def api(request) -> Api:
    """Every test runs on the in-memory store and on what the server runs:
    ScalablePlatform on the Firestore store (here with a fake Firestore client)."""
    if request.param == "memory":
        return Api()
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.fake_firestore import query_store
    store = query_store()
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(store=store, clock=api.client.app.state.platform._clock)
    return api


@pytest.fixture
def setup(api: Api):
    owner, ann = api.new_user("owner"), api.new_user("ann")
    game = api.new_game(owner=owner)
    match = finished_match(api, game, owner, ann)
    return owner, ann, game, match


def test_vote_and_read_it_back(api: Api, setup) -> None:
    _, ann, game, match = setup
    response = vote(api, ann, game, "up", match)
    assert response.status_code == 200, response.text
    assert response.json() == {"game_id": game, "my_vote": "up", "my_comment": "", "ratings": None, "percent_up": None}
    assert api.ok("GET", f"/games/{game}/vote", as_user=ann)["my_vote"] == "up"
    # Someone who hasn't voted, or isn't logged in, sees no vote of their own.
    assert api.ok("GET", f"/games/{game}/vote", as_user=api.new_user("cat"))["my_vote"] is None
    assert api.ok("GET", f"/games/{game}/vote")["my_vote"] is None
    assert totals(api, game) == (1, 0)


def test_changing_a_vote_replaces_it_both_ways(api: Api, setup) -> None:
    owner, ann, game, match = setup
    assert vote(api, ann, game, "up", match).status_code == 200
    assert vote(api, owner, game, "up", match).status_code == 200
    assert totals(api, game) == (2, 0)
    # Changing needs no match: the saved vote already shows the player may vote.
    assert vote(api, ann, game, "down").json()["my_vote"] == "down"
    assert totals(api, game) == (1, 1)
    assert vote(api, ann, game, "up").json()["my_vote"] == "up"
    assert totals(api, game) == (2, 0)
    # Voting the same again changes nothing.
    vote(api, ann, game, "up")
    assert totals(api, game) == (2, 0)
    assert len(api.client.app.state.platform._store.list_game_votes(game)) == 2


def test_a_first_vote_needs_a_finished_match_of_that_game_that_you_played(api: Api, setup) -> None:
    owner, ann, game, match = setup
    cat = api.new_user("cat")
    other_game = api.new_game(owner=owner)
    ongoing = api.new_match(owner=owner, game_id=game, joiners=[cat], start=True)
    assert error(vote(api, cat, game, "up")) == (400, "finish a match of this game to rate it")
    assert error(vote(api, cat, game, "up", match)) == (400, "finish a match of this game to rate it")  # not hers
    assert error(vote(api, cat, game, "up", ongoing))[0] == 400  # not over yet
    assert error(vote(api, cat, game, "up", "no-such-match"))[0] == 400
    assert error(vote(api, ann, other_game, "up", match))[0] == 400  # another game's match
    assert totals(api, game) == (0, 0)
    finished = finished_match(api, game, owner, cat)
    assert vote(api, cat, game, "down", finished).status_code == 200


def test_a_match_that_was_left_does_not_count(api: Api) -> None:
    owner, ann = api.new_user("owner"), api.new_user("ann")
    game = api.new_game(owner=owner, allowed_player_counts=(2,), allows_leave_mid_match=True)
    match = api.new_match(owner=owner, game_id=game, joiners=[ann])  # full, so it starts
    assert api.request("POST", f"/matches/{match}/leave", as_user=ann).status_code == 200
    ended = api.ok("GET", f"/matches/{match}", as_user=owner)
    assert ended["status"] == "over" and ended["end_reason"] != "finished"
    assert error(vote(api, ann, game, "up", match)) == (400, "you can rate a game after a match of it finishes")


def test_guests_can_vote_and_a_game_with_five_votes_shows_its_rating(api: Api, setup) -> None:
    owner, ann, game, match = setup
    voters = [ann, owner]
    for name in ("cat", "dan", "eve"):
        guest = api.new_user(name)  # every test account is a guest
        voters.append(guest)
        finished_match(api, game, owner, guest)
    matches = {}
    for user in voters:
        listed = api.client.app.state.platform._store.list_matches_involving(user)
        matches[user] = next(m.id for m in listed if m.end_reason == "finished")
    for i, user in enumerate(voters[:GAME_VOTE_MIN_SHOWN - 1]):
        assert vote(api, user, game, "down" if i == 0 else "up", matches[user]).json()["ratings"] is None
    shown = vote(api, voters[-1], game, "up", matches[voters[-1]]).json()
    assert (shown["ratings"], shown["percent_up"]) == (5, 80)
    assert api.ok("GET", f"/games/{game}/vote")["percent_up"] == 80


def test_comments_go_with_a_thumbs_down_and_are_kept_hidden_after_a_thumbs_up(api: Api, setup) -> None:
    _, ann, game, match = setup
    sent = vote(api, ann, game, "down", match, comment="  Too slow on my phone  ").json()
    assert sent["my_comment"] == "Too slow on my phone"
    assert api.ok("GET", f"/admin/game-votes/{game}/comments")["comments"][0]["comment"] == "Too slow on my phone"
    # 👍 hides it from the list but keeps it; 👎 again (without a new comment) shows it again.
    assert vote(api, ann, game, "up").json()["my_comment"] == ""
    assert api.ok("GET", f"/admin/game-votes/{game}/comments")["comments"] == []
    assert vote(api, ann, game, "down").json()["my_comment"] == "Too slow on my phone"
    # An empty comment removes it.
    assert vote(api, ann, game, "down", comment="").json()["my_comment"] == ""
    assert error(vote(api, ann, game, "up", comment="Great"))[0] == 400
    assert error(vote(api, ann, game, "down", comment="x" * 501)) == (400, "the comment is too long: use at most 500 characters")
    assert vote(api, ann, game, "down", comment="x" * 500).status_code == 200


def test_wrong_votes_are_refused(api: Api, setup) -> None:
    _, ann, game, match = setup
    assert vote(api, ann, game, "meh", match).status_code == 422
    assert api.request("PUT", f"/games/{game}/vote", json={"vote": "up", "match_id": match}).status_code == 401
    assert vote(api, ann, "no-such-game", "up", match).status_code == 404


def test_admin_lists_games_with_five_votes_lowest_share_first_with_newest_comments_first(api: Api) -> None:
    owner = api.new_user("owner")
    liked, disliked, few = (api.new_game(owner=owner) for _ in range(3))
    players = [api.new_user(f"p{i}") for i in range(5)]
    for i, player in enumerate(players):
        for game, down in ((liked, i == 0), (disliked, i < 3)):
            vote(api, player, game, "down" if down else "up", finished_match(api, game, owner, player),
                 **({"comment": f"comment {i}"} if down else {}))
    vote(api, players[0], few, "down", finished_match(api, few, owner, players[0]))
    listing = api.ok("GET", "/admin/game-votes")
    assert [(row["game_id"], row["up"], row["down"], row["ratings"], row["percent_up"]) for row in listing["games"]] == [
        (disliked, 2, 3, 5, 40), (liked, 4, 1, 5, 80)]
    comments = api.ok("GET", f"/admin/game-votes/{disliked}/comments")["comments"]
    assert [c["comment"] for c in comments] == ["comment 2", "comment 1", "comment 0"]
    assert {c["player_name"] for c in comments} == {"p0", "p1", "p2"}


def test_the_admin_listings_need_admin_access() -> None:
    client = TestClient(create_app(master_password=TEST_MASTER))
    for path in ("/admin/game-votes", "/admin/game-votes/g/comments"):
        assert client.get(path).status_code == 401
        assert client.get(path, auth=("", "wrong")).status_code == 401
        assert local_client(client.app).get(path).status_code == 200, path
        assert path not in client.get("/openapi.json").json()["paths"]


def test_votes_survive_a_restart_of_the_file_store(tmp_path) -> None:
    path = tmp_path / "data.json"
    platform = GamePlatform(store=JsonFileStore(path))
    from game_platform.models import GameVote, GameVoteTotals
    now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
    platform._store.put_game_vote(
        GameVote(game_id="g", user_id="u", vote="down", match_id="m", comment="hm", created_at=now, updated_at=now),
        GameVoteTotals(game_id="g", up=0, down=1),
    )
    platform._store.flush() if hasattr(platform._store, "flush") else None
    del platform
    reloaded = GamePlatform(store=JsonFileStore(path))._store
    vote_, totals_ = reloaded.get_game_vote("g", "u")
    assert (vote_.vote, vote_.comment, totals_.down) == ("down", "hm", 1)


def test_changing_a_vote_reads_two_documents_besides_the_login_check() -> None:
    """The vote and the game's totals are read in one batch in the transaction; the
    caller, the game and (for a first vote) the finished match come from the read cache."""
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.fake_firestore import query_store
    store = query_store()
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(store=store, clock=api.client.app.state.platform._clock)
    owner, ann = api.new_user("owner"), api.new_user("ann")
    game = api.new_game(owner=owner)
    match = finished_match(api, game, owner, ann)
    assert vote(api, ann, game, "up", match).status_code == 200
    api.ok("GET", f"/games/{game}/vote", as_user=ann)  # warm the caches as a real session would
    before = store.client.reads
    api.request("GET", "/users/me", as_user=ann)
    login_check = store.client.reads - before  # what every authenticated request reads
    before = store.client.reads
    assert vote(api, ann, game, "down", comment="Too slow").status_code == 200
    assert store.client.reads - before - login_check <= 2, (store.client.reads - before, login_check)


def test_game_cards_get_ratings_for_a_page_of_games_in_one_request(api: Api) -> None:
    owner = api.new_user("owner")
    rated, few, unvoted = (api.new_game(owner=owner) for _ in range(3))
    for i in range(5):
        player = api.new_user(f"p{i}")
        vote(api, player, rated, "down" if i == 0 else "up", finished_match(api, rated, owner, player))
    vote(api, owner, few, "up", finished_match(api, few, owner, api.new_user("q")))
    response = api.ok("GET", f"/games/ratings?ids={rated},{few},{unvoted},no-such-game,{rated},")
    # Only games with at least 5 votes are listed; unknown ids and duplicates are fine.
    assert response == {"ratings": {rated: {"ratings": 5, "percent_up": 80}}}
    assert api.ok("GET", "/games/ratings") == {"ratings": {}}
    # No login needed, and "ratings" is not taken for a game id.
    assert api.request("GET", f"/games/ratings?ids={rated}").status_code == 200


def test_game_card_ratings_read_at_most_one_batch() -> None:
    """A page of 20 cards costs one batched read of their totals (cached after that)."""
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.fake_firestore import query_store
    store = query_store()
    api = Api(store=store)
    api.client.app.state.platform = ScalablePlatform(store=store, clock=api.client.app.state.platform._clock)
    owner = api.new_user("owner")
    games = [api.new_game(owner=owner) for _ in range(20)]
    ann = api.new_user("ann")
    vote(api, ann, games[0], "up", finished_match(api, games[0], owner, ann))
    calls = []
    original = store.client.get_all

    def counting_get_all(refs, *args, **kwargs):
        refs = list(refs)
        calls.append(len(refs))
        return original(refs, *args, **kwargs)
    store.client.get_all = counting_get_all
    try:
        api.ok("GET", "/games/ratings?ids=" + ",".join(games))
    finally:
        store.client.get_all = original
    assert len(calls) == 1, calls  # one batch (games whose totals are cached are not read again)



@pytest.mark.parametrize("both_voted", [False, True])
def test_merge_transfers_votes_comments_and_counts_only_one_player(api: Api, setup, both_voted):
    owner, ann, game, match = setup
    store = api.client.app.state.platform._store
    if hasattr(store, "raw_put"):
        store.raw_put(store.collection("meta").document("account_lookups"), {"ready": True})
    if both_voted:
        assert vote(api, owner, game, "up", match).status_code == 200
    assert vote(api, ann, game, "down", match, comment="Show the score").status_code == 200
    api.ok("POST", f"/users/{ann}/merge", as_user=ann,
           json={"into_user_id": owner, "into_password": api.passwords_by_user_id[owner]})
    current = api.ok("GET", f"/games/{game}/vote", as_user=owner)
    assert (current["my_vote"], current["my_comment"]) == ("down", "Show the score")
    assert not store.list_user_game_votes(ann)
    assert totals(api, game) == (0, 1)
    assert vote(api, owner, game, "up").status_code == 200
    assert totals(api, game) == (1, 0)
