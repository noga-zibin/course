"""Permanent badges. Medal ownership and collection of a reward are separate."""
from dataclasses import replace

from game_platform import core_rewards

# New non-currency goals. A single event is recorded permanently, even if
# the friendship ends, a game is later removed or its rating changes.
EXTRA = (
    ("ten-matches", "Finish 10 multiplayer matches", "matches", 10),
    ("hundred-matches", "Finish 100 multiplayer matches", "matches", 100),
    ("world-tour", "Finish multiplayer matches in 25 different games", "games", 25),
    ("play-friend", "Finish a multiplayer match with a friend", "social", 1),
    ("invite", "Bring a player to BuildPlay with your invitation", "social", 1),
    ("design", "Start a new game design in Build", "creating", 1),
    ("publish", "Publish a new game through Build", "creating", 1),
    ("audience", "Have another player earn a ranking in a game you created. They need at least 5 rated matches.", "community", 1),
    ("applause", "Receive two likes on a game you created", "community", 1),
    ("wardrobe", "Unlock a cosmetic", "collecting", 1),
    ("collector", "Earn five other badges", "collecting", 5),
)


def award(user, day, *badges):
    dates = dict(user.badge_dates)
    for badge in sorted(badges):
        dates.setdefault(badge, day)
    return replace(user, badge_dates=dates) if dates != user.badge_dates else user


def collection(user, stats, tiers):
    badges = []
    for tier in tiers:
        goal = core_rewards.PASS_TIER_BY_ID[tier["id"]].goal
        if goal != "streak":
            badges.append({**tier, "category": goal})
    for identifier, name, category, target in EXTRA:
        progress = int(identifier in user.badge_dates)
        if category == "matches":
            progress = stats.matches_played
        elif category == "games":
            progress = len(stats.played_game_ids)
        elif identifier == "wardrobe":
            progress = int(bool(user.owned_cosmetic_ids or user.owned_store_item_ids))
        elif identifier == "collector":
            progress = sum(b["done"] for b in badges)
        badges.append(dict(id=identifier, name=name, category=category, target=target,
                            progress=min(progress, target), done=progress >= target,
                            claimed=False, reward_tokens=0, reward_name="", reward_item_id=""))
    for badge in badges:
        badge["earned_on"] = user.badge_dates.get(badge["id"]) or None
        if badge["id"] in user.badge_dates or badge["claimed"]:
            badge.update(done=True, progress=badge["target"])
    return badges


def match_awards(user, before, after, day, players):
    """Only date crossings we observed. Older achievements have no known date."""
    def earned(stats):
        tiers = [vars(t) for t in core_rewards.pass_tier_states(stats, streak_best=0)]
        return {b["id"] for b in collection(user, stats, tiers) if b["done"]}

    badges = earned(after) - earned(before)
    if user.friend_ids.intersection(players):
        badges.add("play-friend")
    return award(user, day, *badges)
