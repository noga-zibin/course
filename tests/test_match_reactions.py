"""In-match reactions: a player sends one character emote, the other
players' match poll picks it up for a few seconds, and nothing is stored in
match history. The emotes are the site's puppy character in different
expressions; the server only carries the emote id."""

import datetime as dt
from dataclasses import replace

from game_platform.service import REACTION_TTL_SECONDS
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api, error

UTC = dt.timezone.utc
START = dt.datetime(2026, 12, 11, 14, 0, tzinfo=UTC)


def _pin_clock(api: Api, moment: dt.datetime = START) -> list[dt.datetime]:
    """Freeze the platform clock: the Api fixture's FakeClock advances a
    minute per reading, which would expire a 10-second reaction at once."""
    now = [moment]
    api.platform._clock = lambda: now[0]
    return now


def _multiplayer_match(api: Api, *, start: bool = False) -> tuple[str, str, str]:
    alice, bob = api.new_user("alice"), api.new_user("bob")
    match_id = api.new_match(
        owner=alice, game_id=api.new_game(owner=alice), joiners=[bob], start=start
    )
    return match_id, alice, bob


def _react(api: Api, match_id: str, *, as_user: str, emote: str):
    return api.request(
        "POST", f"/matches/{match_id}/reactions", as_user=as_user, json={"emote": emote}
    )


def _reactions(api: Api, match_id: str, *, as_user: str) -> list[dict]:
    return api.ok("GET", f"/matches/{match_id}", as_user=as_user)["recent_reactions"]


def test_reaction_travels_to_the_other_player(api: Api) -> None:
    _pin_clock(api)
    match_id, alice, bob = _multiplayer_match(api)

    sent = _react(api, match_id, as_user=alice, emote="laugh")
    assert sent.status_code == 201, sent.text
    body = sent.json()
    assert body["sender_user_id"] == alice
    assert body["sender_name"] == "alice"
    assert body["emote"] == "laugh"

    # The other player sees it in the match poll; so does the sender.
    seen_by_bob = _reactions(api, match_id, as_user=bob)
    assert [row["emote"] for row in seen_by_bob] == ["laugh"]
    assert seen_by_bob[0]["sender_name"] == "alice"
    assert [row["emote"] for row in _reactions(api, match_id, as_user=alice)] == ["laugh"]


def test_animal_reaction_stays_in_chat_after_board_overlay_expires() -> None:
    api = Api(store=query_store("animal_reaction"))
    now = _pin_clock(api)
    match_id, alice, bob = _multiplayer_match(api)
    room = api.ok("POST", "/messenger/rooms", as_user=alice, json={"members": [bob]})
    sent = _react(api, match_id, as_user=alice, emote="🐼")
    assert sent.status_code == 201, sent.text
    assert [row["emote"] for row in _reactions(api, match_id, as_user=bob)] == ["🐼"]
    now[0] += dt.timedelta(seconds=REACTION_TTL_SECONDS + 1)
    assert _reactions(api, match_id, as_user=bob) == []
    for player in (alice, bob):
        items = api.ok("GET", "/messenger/rooms/" + room["id"], as_user=player)["items"]
        assert [(i["sender"], i["text"]) for i in items if i["kind"] == "text"] == [(alice, "🐼")]


def test_reaction_needs_a_valid_emote(api: Api) -> None:
    _pin_clock(api)
    match_id, alice, _bob = _multiplayer_match(api)
    assert error(_react(api, match_id, as_user=alice, emote="dance"))[0] == 400
    assert error(_react(api, match_id, as_user=alice, emote="👍"))[0] == 400
    assert error(_react(api, match_id, as_user=alice, emote=""))[0] == 400
    assert _reactions(api, match_id, as_user=alice) == []


def test_spectators_cannot_react(api: Api) -> None:
    _pin_clock(api)
    match_id, _alice, _bob = _multiplayer_match(api)
    carol = api.new_user("carol")
    assert error(_react(api, match_id, as_user=carol, emote="cheer"))[0] == 403
    assert _reactions(api, match_id, as_user=carol) == []


def test_reaction_cooldown_is_per_player(api: Api) -> None:
    now = _pin_clock(api)
    match_id, alice, bob = _multiplayer_match(api)

    assert _react(api, match_id, as_user=alice, emote="laugh").status_code == 201
    assert error(_react(api, match_id, as_user=alice, emote="cheer"))[0] == 429
    # The other player is not cooled down by alice's send.
    assert _react(api, match_id, as_user=bob, emote="wow").status_code == 201

    now[0] += dt.timedelta(seconds=4)
    assert _react(api, match_id, as_user=alice, emote="love").status_code == 201


def test_reactions_expire_and_are_not_history(api: Api) -> None:
    now = _pin_clock(api)
    match_id, alice, bob = _multiplayer_match(api)

    assert _react(api, match_id, as_user=alice, emote="love").status_code == 201
    assert [row["emote"] for row in _reactions(api, match_id, as_user=bob)] == ["love"]

    now[0] += dt.timedelta(seconds=REACTION_TTL_SECONDS + 1)
    assert _reactions(api, match_id, as_user=bob) == []
    # Expiry leaves the match itself untouched: no moves, no history.
    assert api.ok("GET", f"/matches/{match_id}", as_user=bob)["move_count"] == 0


def test_no_reactions_in_computer_matches(api: Api) -> None:
    _pin_clock(api)
    alice = api.new_user("alice")
    match_id = api.new_match(
        owner=alice, game_id=api.new_game(owner=alice), num_computer_opponents=1
    )
    assert error(_react(api, match_id, as_user=alice, emote="cool"))[0] == 409


def test_no_reactions_after_the_match_ends(api: Api) -> None:
    _pin_clock(api)
    match_id, alice, _bob = _multiplayer_match(api)
    match = api.platform._store.get_match(match_id)
    api.platform._store.put_match(replace(match, status="over"))
    assert error(_react(api, match_id, as_user=alice, emote="gg"))[0] == 409
