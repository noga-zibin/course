"""Daily Seed: the seeded daily challenge (pure logic; see service.py for
the platform integration and PROD_ARCHITECTURE.md in the feature workspace
for why it is shaped this way).

Every day (America/New_York) the site features one game and one uint32
seed. A challenge match is an ordinary local "computer" match whose
practiceSeed is the day's seed, played under a match id the server reserved
for the player's one ranked attempt. These helpers hold everything that
does not need the store or the clock: ranking, prize splitting, streak
arithmetic, and reading a result out of a finished match record.
"""

import datetime as dt
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from game_platform.models import DailySeedResult

# The day boundary: midnight in the site's home timezone.
TIMEZONE = "America/New_York"

# Site-funded daily prize pool, split over the top three ranks.
PRIZE_POOL_TOKENS = 60
PRIZE_BY_PLACE = (30, 20, 10)

# A game may not be the day's challenge again within this many days.
ROTATION_EXCLUSION_DAYS = 14

_RESULT_ORDER = {"win": 0, "draw": 1, "loss": 2}


def day_of(moment: dt.datetime) -> dt.date:
    """The challenge day a tz-aware instant belongs to."""
    from zoneinfo import ZoneInfo

    return moment.astimezone(ZoneInfo(TIMEZONE)).date()


def reset_at(day: str) -> str:
    from zoneinfo import ZoneInfo

    tomorrow = dt.date.fromisoformat(day) + dt.timedelta(days=1)
    return dt.datetime.combine(tomorrow, dt.time(), ZoneInfo(TIMEZONE)).isoformat()


def day_string(day: dt.date) -> str:
    return day.isoformat()


@dataclass(frozen=True)
class RankedEntry:
    """One leaderboard row: a result plus its shared rank and prize."""

    result: DailySeedResult
    rank: int
    prize_tokens: int


def _sort_key(result: DailySeedResult) -> tuple:
    # Result first (win < draw < loss), then the game's own margin (higher
    # is better; a missing margin sorts below any recorded one), then
    # fewest moves. Recorded-at breaks remaining ties for display order
    # only — it never splits a shared rank (see _same_rank).
    return (
        _RESULT_ORDER[result.kind],
        result.margin is None,
        -(result.margin or 0),
        result.moves,
        result.recorded_at,
    )


def _same_rank(a: DailySeedResult, b: DailySeedResult) -> bool:
    """True when two results tie on every ranking criterion (result,
    margin, moves) and so share a rank and split their places' prizes."""
    return (a.kind, a.margin, a.moves) == (b.kind, b.margin, b.moves)


def rank_results(
    results: Iterable[DailySeedResult], *, prizes: bool
) -> list[RankedEntry]:
    """Order [results] into leaderboard rows with shared (competition)
    ranks. When [prizes] is true, the 30/20/10 place prizes are computed:
    a group tied at a rank splits the combined shares of the places it
    occupies (integer division; any indivisible remainder stays in the
    pool, unpaid)."""
    ordered = sorted(results, key=_sort_key)
    entries: list[RankedEntry] = []
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and _same_rank(ordered[index], ordered[end]):
            end += 1
        rank = index + 1
        prize = 0
        if prizes:
            places = range(rank, rank + (end - index))
            combined = sum(
                PRIZE_BY_PLACE[place - 1]
                for place in places
                if place - 1 < len(PRIZE_BY_PLACE)
            )
            prize = combined // (end - index)
        for result in ordered[index:end]:
            entries.append(RankedEntry(result=result, rank=rank, prize_tokens=prize))
        index = end
    return entries


def next_streak(
    *, current: int, best: int, last_day: str | None, day: str, yesterday: str
) -> tuple[int, int]:
    """The (current, best) streak after a verified ranked attempt on [day].

    Same day again: unchanged. The day after [last_day]: one longer.
    Anything else (a gap, or a first-ever attempt): back to 1."""
    if last_day == day:
        return current, best
    new_current = current + 1 if last_day == yesterday else 1
    return new_current, max(best, new_current)


# --- Reading a result out of a finished match record ---------------------

_MARGIN_LIST_KEYS = ("scores", "points", "victory_points", "vp", "score")
_MARGIN_PLAYER_KEYS = ("score", "points", "victory_points", "vp")


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def extract_margin(
    state: Any, *, seat_index: int, player_id: str
) -> float | None:
    """The game's own score for one seat, read from a final logic state.

    Declarative games keep scores in a handful of shapes; this checks, in
    order: a top-level per-seat list under a score-like key, a top-level
    mapping keyed by player id or seat index, and a per-seat list of player
    objects carrying a score-like field. Returns None when the state
    exposes nothing score-like — the leaderboard then ranks on result and
    moves alone."""
    if not isinstance(state, Mapping):
        return None
    for key in _MARGIN_LIST_KEYS:
        value = state.get(key)
        number = _margin_from(value, seat_index=seat_index, player_id=player_id)
        if number is not None:
            return number
    players = state.get("players")
    if isinstance(players, Sequence) and not isinstance(players, (str, bytes)):
        if 0 <= seat_index < len(players) and isinstance(players[seat_index], Mapping):
            for key in _MARGIN_PLAYER_KEYS:
                number = _numeric(players[seat_index].get(key))
                if number is not None:
                    return number
    return None


def _margin_from(value: Any, *, seat_index: int, player_id: str) -> float | None:
    if isinstance(value, Mapping):
        for key in (player_id, str(seat_index), seat_index):
            number = _numeric(value.get(key))  # type: ignore[arg-type]
            if number is not None:
                return number
        return None
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        if 0 <= seat_index < len(value):
            return _numeric(value[seat_index])
    return None


def result_kind(
    outcome: Mapping[str, Any] | None,
    *,
    seat_index: int,
    margins: Sequence[float | None],
) -> str:
    """The ranked result ("win" / "draw" / "loss") for one seat, from a
    finished match's recorded outcome and every seat's margin.

    "win" outcomes name their winners. "finished" (score games that end
    without a declared winner) is settled on margins: strictly highest is
    a win, tied highest a draw, anything lower a loss; with no margins at
    all it counts as a draw. A resigned computer match records
    {"kind": "loss"}, which is the human's loss."""
    if not outcome:
        return "loss"
    kind = outcome.get("kind")
    if kind == "win":
        winners = outcome.get("winner_indices") or ()
        return "win" if seat_index in winners else "loss"
    if kind == "draw":
        return "draw"
    if kind == "finished":
        own = margins[seat_index] if seat_index < len(margins) else None
        if own is None:
            return "draw"
        others = [m for i, m in enumerate(margins) if i != seat_index and m is not None]
        if not others:
            return "draw"
        if own > max(others):
            return "win"
        if own == max(others):
            return "draw"
        return "loss"
    # "loss" and anything unrecognized: the seat did not win.
    return "loss"
