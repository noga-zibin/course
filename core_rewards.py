"""Core rewards: streaks, daily challenges, the reasoned token ledger,
leaderboards and the store v1 catalog.

Recreation note: this module rebuilds the core bundle design on top of the
platform that already exists on current main. Token movements were already
reasoned (see models.TokenMovement); this module adds the source dimension
and deterministic, idempotent entry ids, plus the reward rules that mint
and spend through that ledger.

Rules pinned by the design:
- Guests and staked matches never mint new tokens. Competitive stats,
  streaks and challenge progress still accrue for them; a guest who later
  verifies backfills the minting they missed.
- Winners are derived, never stored on the match: the seat named by
  state["winner"] (the MatchResultOut logic in schemas.py), falling back to
  the recorded outcome winner indices. Only finished matches with at least
  two human seats count competitively.
- Days are America/New_York calendar days. The rest of the repo is UTC
  only; reward days are the one place that uses the New York zone.
"""

import datetime as dt
import hashlib
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from game_platform.avatars import STORE_AVATARS
from game_platform.cosmetics import COSMETICS
from game_platform.models import Match, User

NEW_YORK = ZoneInfo("America/New_York")

WIN_REWARD_TOKENS = 5
CHALLENGE_REWARD_TOKENS = 5
DAILY_GRANT_TOKENS = 10
DAILY_GRANT_LIFETIME_CAP = 100
AVATAR_PRICE_TOKENS = 25


def lifetime_free_tokens_issued(user: User) -> int:
    if user.free_tokens_granted is not None:
        return user.free_tokens_granted
    # Legacy verified users already received more than the current lifetime cap.
    return 1000 if user.verified_login_bonus_granted else 0


def daily_login_grant_amount(user: User) -> int:
    """The amount available on an eligible day, before checking the last claim."""
    if not user.linked_accounts or any(link.kind == "review" for link in user.linked_accounts):
        return 0
    return max(0, min(DAILY_GRANT_TOKENS, DAILY_GRANT_LIFETIME_CAP - lifetime_free_tokens_issued(user)))


def day_ny(moment: dt.datetime) -> str:
    """The America/New_York calendar day containing [moment], as ISO text."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.timezone.utc)
    return moment.astimezone(NEW_YORK).date().isoformat()


def ledger_entry_id(user_id: str, reason: str, source: str) -> str:
    """The deterministic id of a ledger entry: sha256(user|reason|source).

    The same reward or purchase, replayed, produces the same id, and the
    insert-only ledger then refuses or absorbs the duplicate instead of
    paying twice.
    """
    return hashlib.sha256(f"{user_id}|{reason}|{source}".encode("utf-8")).hexdigest()


def winner_seat_indices(match: Match) -> tuple[int, ...]:
    """The winning seat indices of a finished match, derived from its state.

    Mirrors schemas.MatchResultOut: state["winner"] may name a player id,
    whose seat wins. The recorded outcome (built from the same logic result)
    is the fallback when the state names no winner.
    """
    state = match.state
    if isinstance(state, dict):
        winner = state.get("winner")
        if isinstance(winner, str):
            seat = match.seat_of_player_id(winner)
            if seat is not None:
                return (seat.player_index,)
        elif isinstance(winner, int) and not isinstance(winner, bool):
            return (winner,)
    outcome = match.outcome or {}
    indices = outcome.get("winner_indices")
    if outcome.get("kind") == "win" and isinstance(indices, list):
        return tuple(index for index in indices if isinstance(index, int))
    return ()


def is_competitive_finish(match: Match) -> bool:
    """Whether a match counts for competitive stats and rewards: finished,
    at least two human seats, and a derivable winner."""
    if match.status != "over" or match.end_reason != "finished":
        return False
    humans = [seat for seat in match.seats if seat.kind == "human" and seat.user_id]
    return len(humans) >= 2 and bool(winner_seat_indices(match))


def human_seat_users(match: Match) -> tuple[str, ...]:
    return tuple(
        seat.user_id for seat in match.seats
        if seat.kind == "human" and seat.user_id is not None
    )


@dataclass(frozen=True, kw_only=True)
class ChallengeDefinition:
    id: str
    name: str
    target: int
    reward: int = CHALLENGE_REWARD_TOKENS


CHALLENGES: tuple[ChallengeDefinition, ...] = (
    ChallengeDefinition(id="win-1", name="Win 1 game today", target=1),
    ChallengeDefinition(id="play-3-games", name="Play 3 different games today", target=3),
    ChallengeDefinition(id="keep-streak", name="Keep your streak: play on a second day in a row", target=1),
)
CHALLENGE_BY_ID = {challenge.id: challenge for challenge in CHALLENGES}


@dataclass(frozen=True, kw_only=True)
class StoreItem:
    id: str
    kind: str
    name: str
    price: int
    picture: str = ""


def _avatar_item_id(picture: str) -> str:
    stem = picture.rsplit("/", 1)[-1].removesuffix(".png")
    return f"avatar-{stem}"


_CAPYBARA = next(item for item in COSMETICS if item.id == "avatar-animal-capybara")

STORE_CATALOG: tuple[StoreItem, ...] = (
    *(
        StoreItem(
            id=_avatar_item_id(picture),
            kind="avatar",
            name="Avatar " + picture.rsplit("/", 1)[-1].removesuffix(".png").replace("-", " "),
            price=AVATAR_PRICE_TOKENS,
            picture=picture,
        )
        for picture in STORE_AVATARS
    ),
    StoreItem(id="frame-bronze", kind="frame", name="Bronze frame", price=20),
    StoreItem(id="frame-silver", kind="frame", name="Silver frame", price=50),
    StoreItem(id="frame-gold", kind="frame", name="Gold frame", price=100),
    StoreItem(id="frame-platinum", kind="frame", name="Platinum frame", price=150),
)
STORE_ITEM_BY_ID = {item.id: item for item in STORE_CATALOG}
# Pass rewards can include current shop cosmetics without changing the legacy catalog.
PASS_ITEM_BY_ID = {**STORE_ITEM_BY_ID, _CAPYBARA.id: StoreItem(
    id=_CAPYBARA.id, kind=_CAPYBARA.kind, name=_CAPYBARA.name,
    price=_CAPYBARA.price, picture=_CAPYBARA.picture)}


@dataclass(frozen=True, kw_only=True)
class PassTier:
    """One rung of the pass: a lifetime goal and what claiming it pays.

    Goals are lifetime, never seasonal, because every progress source here is
    already accrued: PlayerStats totals and the daily streak's best. A season
    with a reset would need weekly win accrual, which does not exist yet.
    Rewards are tokens at the low rungs and store cosmetics higher up; a skin
    rung would need a skin system first (none exists in this checkout).
    """

    id: str
    name: str
    goal: str  # "matches" | "wins" | "games" | "streak"
    target: int
    reward_tokens: int = 0
    reward_item_id: str = ""  # a PASS_ITEM_BY_ID id, granted free on claim


PASS_TIERS: tuple[PassTier, ...] = (
    PassTier(id="first-match", name="Finish your first multiplayer match", goal="matches", target=1, reward_tokens=5),
    PassTier(id="first-win", name="Win your first multiplayer match", goal="wins", target=1, reward_tokens=5),
    PassTier(id="three-games", name="Finish multiplayer matches in 3 different games", goal="games", target=3, reward_tokens=10),
    PassTier(id="five-wins", name="Win 5 multiplayer matches", goal="wins", target=5, reward_tokens=15),
    PassTier(id="three-day-streak", name="Reach a 3-day streak", goal="streak", target=3, reward_tokens=20),
    PassTier(id="ten-wins", name="Win 10 multiplayer matches", goal="wins", target=10, reward_item_id="frame-bronze"),
    PassTier(id="five-games", name="Finish multiplayer matches in 5 different games", goal="games", target=5, reward_tokens=25),
    PassTier(id="seven-day-streak", name="Reach a 7-day streak", goal="streak", target=7, reward_item_id="frame-silver"),
    PassTier(id="twenty-five-wins", name="Win 25 multiplayer matches", goal="wins", target=25, reward_item_id="frame-gold"),
    PassTier(id="ten-games", name="Finish multiplayer matches in 10 different games", goal="games", target=10, reward_item_id=_CAPYBARA.id),
    PassTier(id="fifty-wins", name="Win 50 multiplayer matches", goal="wins", target=50, reward_item_id="frame-platinum"),
)
PASS_TIER_BY_ID = {tier.id: tier for tier in PASS_TIERS}


def pass_reward_name(tier: PassTier) -> str:
    """What the player sees for a tier's reward, e.g. "+20 tokens" or "Gold frame"."""
    if tier.reward_item_id:
        item = PASS_ITEM_BY_ID.get(tier.reward_item_id)
        if item is not None:
            return item.name
    return f"+{tier.reward_tokens} tokens"


@dataclass(frozen=True, kw_only=True)
class PassTierState:
    id: str
    name: str
    target: int
    progress: int
    done: bool
    claimed: bool
    reward_tokens: int
    reward_item_id: str
    reward_name: str


def pass_tier_states(stats, *, streak_best: int) -> tuple[PassTierState, ...]:
    """Every pass tier with the caller's progress, from accrued stats only.

    [streak_best] is the daily streak's best (the streak the player sees on
    the home badge), not the competitive streak: a player who plays daily
    should see the streak rungs move even when they lose.
    """
    claimed = set(stats.claimed_pass_tiers)
    values = {
        "matches": stats.matches_played,
        "wins": stats.wins,
        "games": len(stats.played_game_ids),
        "streak": streak_best,
    }
    return tuple(
        PassTierState(
            id=tier.id,
            name=tier.name,
            target=tier.target,
            progress=min(values[tier.goal], tier.target),
            done=values[tier.goal] >= tier.target,
            claimed=tier.id in claimed,
            reward_tokens=tier.reward_tokens,
            reward_item_id=tier.reward_item_id,
            reward_name=pass_reward_name(tier),
        )
        for tier in PASS_TIERS
    )


def updated_streak(user: User, *, today: str) -> tuple[int, str | None, int]:
    """The streak fields after playing on New York day [today].

    Lazy update only: no cron. Playing again on the same day changes
    nothing; playing the day after the last play day extends the streak;
    any wider gap restarts it at 1.
    """
    if user.streak_last_play_day == today:
        return user.streak_count, user.streak_last_play_day, user.streak_best
    yesterday = (dt.date.fromisoformat(today) - dt.timedelta(days=1)).isoformat()
    count = user.streak_count + 1 if user.streak_last_play_day == yesterday else 1
    return count, today, max(user.streak_best, count)
