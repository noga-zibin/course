"""Rolling calendar totals and shared ordering for the player leaderboards."""

import datetime as dt
from collections.abc import Iterable
from dataclasses import replace

from game_platform import core_rewards, engagement
from game_platform.models import Match, PeriodStats, PlayerStats, TokenMovement


def period_start(period: str, today: dt.date) -> str:
    if period == "weekly":
        return engagement.week_of(today)
    if period == "monthly":
        return today.replace(day=1).isoformat()
    return ""


def accrue(stats: PlayerStats, when: dt.datetime, *, wins: int = 0, draws: int = 0,
           losses: int = 0, tokens: int = 0) -> PlayerStats:
    """Update just the two calendar buckets. Lifetime totals are maintained separately."""
    day = when.astimezone(dt.timezone.utc).date()

    def add(period: str, previous: PeriodStats | None) -> PeriodStats:
        start = period_start(period, day)
        # Backfill can visit events out of order. Keep only the most recent bucket.
        if previous and previous.start > start:
            return previous
        row = previous if previous and previous.start == start else PeriodStats(start=start)
        return PeriodStats(start=start, wins=row.wins + wins, draws=row.draws + draws,
                           losses=row.losses + losses, tokens_earned=row.tokens_earned + tokens)

    return replace(stats, weekly=add("weekly", stats.weekly), monthly=add("monthly", stats.monthly))


def score(stats: PlayerStats, period: str) -> PeriodStats | None:
    if period == "weekly":
        return stats.weekly
    if period == "monthly":
        return stats.monthly
    return PeriodStats(start="", wins=stats.wins, draws=stats.draws, losses=stats.losses,
                       tokens_earned=stats.tokens_earned)


def order(stats: PlayerStats, period: str, metric: str) -> str | None:
    """One sortable Firestore field per board. The date prefix isolates the current period."""
    row = score(stats, period)
    if row is None:
        return None
    if metric == "tokens":
        if not row.tokens_earned:
            return None
        values = (row.tokens_earned,)
    else:
        if not (row.wins or row.draws or row.losses):
            return None
        values = (row.wins, row.draws)
    descending = ":".join(f"{10**20 - 1 - value:020d}" for value in values)
    return f"{row.start}:{descending}:{stats.user_id}"


def ranked(players: Iterable[PlayerStats], period: str, start: str, metric: str,
           after: str = "") -> list[PlayerStats]:
    rows = [(key, player) for player in players
            if (key := order(player, period, metric)) and key.startswith(start + ":") and key > after]
    return [player for _, player in sorted(rows, key=lambda item: item[0])]


def competitive(match: Match) -> bool:
    return (not match.community_match and match.effective_match_kind == "multiplayer" and match.status == "over"
            and match.end_reason == "finished" and not match.vacant_random_seats
            and len(set(core_rewards.human_seat_users(match))) >= 2)


def backfill(matches: Iterable[tuple[Match, dict | None]], movements: Iterable[TokenMovement]) -> dict[str, PlayerStats]:
    """Rebuild current periods from retained finishes and the rewards counted by PlayerStats."""
    players: dict[str, PlayerStats] = {}

    def add(user_id, when, **amounts):
        players[user_id] = accrue(players.get(user_id) or PlayerStats(user_id=user_id), when, **amounts)

    for match, completion in matches:
        if competitive(match):
            # Hiding a result or starting a rematch changes updated_at. Prefer
            # the original completion event when the match has one.
            finished = dt.datetime.fromisoformat(completion["occurred_at"]) if completion else match.updated_at
            winners = core_rewards.winner_seat_indices(match)
            for seat in match.seats:
                if seat.kind == "human" and seat.user_id:
                    won = seat.player_index in winners
                    add(seat.user_id, finished, wins=int(won), draws=int(not winners),
                        losses=int(bool(winners) and not won))
    for movement in movements:
        # A deferred wallet payout at verification also uses match_win,
        # but only a direct match award increments PlayerStats.
        if (movement.reason == "pass_reward"
                or movement.reason == "match_win" and movement.source.startswith("match:")
                or movement.reason == "challenge_reward" and movement.source.startswith("challenge:")):
            add(movement.user_id, movement.created_at, tokens=movement.amount)
    return players
