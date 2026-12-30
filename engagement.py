"""Daily missions, streaks and per-game leaderboard rules.

Pure functions over the small JSON state kept on a user, so every storage mode
saves it with the account and the rules can be tested without a server. Days are
UTC calendar days, the same boundary as the daily login reward.

Players are expected to play asynchronously, so no mission needs anyone else to
be online, and a missed day can be covered by a streak freeze or bought back.
"""

import datetime as dt

# Mission id, target and token reward. Only games against other people pay, and
# only to verified accounts: single-player matches run on the player's device and
# have no token authority (docs/match-kinds.md).
DAILY_GAME_TARGET = 2
MISSIONS = (
    ("moves", 5, 0),
    ("games", DAILY_GAME_TARGET, 0),
    ("computer_finish", 1, 0),
    ("people_finish", 1, 1),
    ("challenge_finish", 1, 0),
)
# Extra for finishing every mission in a day, to accounts whose games against
# people were paid.
ALL_MISSIONS_BONUS = 2
WEEKLY_FRIEND_TARGET = 3
WEEKLY_FRIEND_REWARD = 30
FREEZE_PRICE = 10          # one day's login reward
REVIVE_PRICE = 30          # three days' worth
MAX_FREEZES = 2
FREEZE_EVERY_DAYS = 7      # a free freeze for each week of streak
REVIVE_WINDOW_DAYS = 3     # after the first missed day
# A short multiplayer finish cannot be traded for rewards between accounts.
MIN_MOVES_FOR_WIN = 4

# Leaderboards: a player appears once their placement matches are done.
PLACEMENT_MATCHES = 5
LEADERBOARD_STORED = 200
LEADERBOARD_SHOWN = 20

# Popular games: ranked by how many different accounts played in the last week.
POPULAR_DAYS = 7
POPULAR_LIMIT = 10
# Bounds one game's document; a game this busy is at the top regardless.
POPULAR_PLAYERS_PER_DAY = 1000


def _day(value: str) -> dt.date:
    return dt.date.fromisoformat(value)


def week_of(day: dt.date) -> str:
    return (day - dt.timedelta(days=day.weekday())).isoformat()


def roll(state: dict | None, today: dt.date) -> dict:
    """The state as it stands on [today]: progress reset on a new day, missed days
    covered by freezes or the streak set aside as revivable."""
    state = dict(state or {})
    for key, default in (("streak", 0), ("best", 0), ("freezes", 0), ("lost", 0),
                         ("last_day", None), ("lost_day", None)):
        state.setdefault(key, default)
    monday = week_of(today)
    if state.get("week") != monday:
        state.update(week=monday, points=0, seconds=0, weekly_friends=[], social_paid=False, social_reward=0)
    elif state.get("social_paid") and "social_reward" not in state:
        # Older records only saved the paid flag. Show the amount actually earned.
        state["social_reward"] = 5
    if state.get("day") != today.isoformat():
        state.update(day=today.isoformat(), progress={}, eligible_progress={}, done=[], paid=[], bonus=False, played=[])
    elif "computer_win" in state["progress"] or "people_win" in state["progress"]:
        # A recorded computer win also completed the match. A multiplayer win
        # earned its historical weekly point and tokens, but is no longer a mission.
        progress = dict(state["progress"])
        if progress.pop("computer_win", 0):
            progress["computer_finish"] = 1
        progress.pop("people_win", None)
        state["progress"] = progress
        state["done"] = [name for name, target, _ in MISSIONS if progress.get(name, 0) >= target]
        state["eligible_progress"] = {name: amount for name, amount in state.get("eligible_progress", {}).items()
                                      if name != "people_win"}
        state["paid"] = [mission for mission in state.get("paid", []) if mission != "people_win"]
    # A second lapse can occur while the first one is still revivable.
    losses = dict(state.get("other_losses", {}))
    if state["lost"] and state["lost_day"]:
        losses[state["lost_day"]] = state["lost"]
    yesterday = today - dt.timedelta(days=1)
    if state["streak"] and state["last_day"] and _day(state["last_day"]) < yesterday:
        last = _day(state["last_day"])
        missed = (yesterday - last).days
        if state["freezes"] >= missed:
            state["freezes"] -= missed
            state["last_day"] = yesterday.isoformat()
        else:
            losses[(last + dt.timedelta(days=1)).isoformat()] = state["streak"]
            state["streak"] = 0
    losses = {day: size for day, size in losses.items()
              if (today - _day(day)).days <= REVIVE_WINDOW_DAYS}
    best_day = max(losses, key=lambda day: (losses[day], day), default=None)
    state.update(lost=losses.pop(best_day) if best_day else 0, lost_day=best_day,
                 other_losses=losses)
    return state


def record(state: dict | None, today: dt.date, events: dict[str, int],
           pays: bool = True, seconds: int = 0, *, friend_ids: frozenset[str] = frozenset()) -> tuple[dict, int]:
    """Add mission progress. Returns the new state and the tokens newly earned.
    [pays] says whether this activity may earn tokens. Each mission finished is one
    weekly point, remembered with [seconds], the time since midnight, so that
    equal points rank the player who finishes earlier in the day first.

    A day joins the streak once any mission is complete and the player has made a
    move that day: a win that lands while they are away does not count by itself.
    """
    state = roll(state, today)
    progress, done = dict(state["progress"]), list(state["done"])
    paid = list(state.get("paid", []))
    eligible = dict(state.get("eligible_progress", {}))
    earned = 0
    # Only verified multiplayer moves can advance the separate weekly challenge.
    if pays and events.get("moves") and friend_ids and not state.get("social_paid"):
        friends = sorted(friend_ids.union(state.get("weekly_friends", [])))[:WEEKLY_FRIEND_TARGET]
        state["weekly_friends"] = friends
        if len(friends) == WEEKLY_FRIEND_TARGET:
            state.update(social_paid=True, social_reward=WEEKLY_FRIEND_REWARD)
            earned += WEEKLY_FRIEND_REWARD
    for mission, target, reward in MISSIONS:
        amount = events.get(mission, 0)
        if amount <= 0:
            continue
        if reward and pays and mission not in paid:
            eligible[mission] = min(target, eligible.get(mission, 0) + amount)
            if eligible[mission] == target:
                earned += reward
                paid.append(mission)
        if mission in done:
            continue
        progress[mission] = min(target, progress.get(mission, 0) + amount)
        if progress[mission] >= target:
            done.append(mission)
            state["points"] += 1
            state["seconds"] += seconds
    state.update(progress=progress, eligible_progress=eligible, done=done, paid=paid)
    # The last mission to finish may be one that never pays, so the bonus looks at
    # how the paying ones were earned, not at this activity.
    if (not state.get("bonus") and len(done) == len(MISSIONS)
            and all(mission in paid for mission, _, reward in MISSIONS if reward)):
        earned += ALL_MISSIONS_BONUS
        state["bonus"] = True
    moved = progress.get("moves", 0) > 0
    if done and moved and state["last_day"] != today.isoformat():
        state["streak"] += 1
        state["last_day"] = today.isoformat()
        state["activity"] = sorted(set(state.get("activity", [])) | {today.isoformat()})[-7:]
        state["best"] = max(state["best"], state["streak"])
        if state["streak"] % FREEZE_EVERY_DAYS == 0:
            state["freezes"] = min(MAX_FREEZES, state["freezes"] + 1)
    return state, earned


def revivable(state: dict) -> bool:
    return bool(state["lost"])


def revive(state: dict | None, today: dt.date) -> dict:
    """Restore the lost streak, keeping any days earned since. Raises ValueError."""
    state = roll(state, today)
    if not revivable(state):
        raise ValueError("there is no streak to revive")
    state["streak"] += state["lost"]
    state["best"] = max(state["best"], state["streak"])
    if state["last_day"] != today.isoformat():
        state["last_day"] = (today - dt.timedelta(days=1)).isoformat()
    state.update(lost=0, lost_day=None, other_losses={})
    return state


def add_freeze(state: dict | None, today: dt.date) -> dict:
    state = roll(state, today)
    if state["freezes"] >= MAX_FREEZES:
        raise ValueError("you already hold the most streak freezes")
    state["freezes"] += 1
    return state


def view(state: dict | None, today: dt.date) -> dict:
    """What the player sees; reading never changes the stored state."""
    state = roll(state, today)
    until = None
    if state["lost"]:
        until = (_day(state["lost_day"]) + dt.timedelta(days=REVIVE_WINDOW_DAYS)).isoformat()
    return {
        "day": today.isoformat(),
        "played_game_ids": list(state.get("played", [])),
        "activity": state.get("activity", []),
        "streak": state["streak"],
        "best_streak": state["best"],
        "counted_today": state["last_day"] == today.isoformat(),
        "freezes": state["freezes"],
        "max_freezes": MAX_FREEZES,
        "freeze_price": FREEZE_PRICE,
        "lost_streak": state["lost"],
        "revive_until": until,
        "revive_price": REVIVE_PRICE,
        "weekly_social": {
            "target": WEEKLY_FRIEND_TARGET, "reward": state.get("social_reward") or WEEKLY_FRIEND_REWARD,
            "progress": len(state.get("weekly_friends", [])), "paid": bool(state.get("social_paid")),
        },
        "bonus": {"reward": ALL_MISSIONS_BONUS, "done": len(state["done"]) == len(MISSIONS),
                  "paid": bool(state.get("bonus"))},
        "missions": [{
            "id": mission, "target": target, "reward": reward,
            "progress": state["progress"].get(mission, 0), "done": mission in state["done"],
        } for mission, target, reward in MISSIONS],
    }


def merge(first: dict | None, second: dict | None, today: dt.date) -> dict:
    """Combine current-day activity and current-week standings on account merge."""
    if not first or not second:
        return dict(first or second or {})
    a, b = roll(first, today), roll(second, today)
    keep, other = sorted((a, b), key=lambda state: (state["streak"], state["last_day"] or ""), reverse=True)
    merged = dict(keep)
    merged["activity"] = sorted(set(a.get("activity", [])) | set(b.get("activity", [])))[-7:]
    merged["best"] = max(a["best"], b["best"])
    merged["freezes"] = max(a["freezes"], b["freezes"])
    merged["paid"] = sorted(set(a.get("paid", ())) | set(b.get("paid", ())))
    merged["bonus"] = bool(a.get("bonus") or b.get("bonus"))
    merged["played"] = sorted(set(a.get("played", ())) | set(b.get("played", ())))
    merged["social_paid"] = bool(a.get("social_paid") or b.get("social_paid"))
    merged["social_reward"] = max(a.get("social_reward", 0), b.get("social_reward", 0))
    merged["weekly_friends"] = sorted(set(a.get("weekly_friends", ())) |
                                      set(b.get("weekly_friends", ())))[:WEEKLY_FRIEND_TARGET]
    for key in ("progress", "eligible_progress"):
        merged[key] = {name: min(target, a.get(key, {}).get(name, 0) + b.get(key, {}).get(name, 0))
                       for name, target, _ in MISSIONS}
    # The same game played on both accounts counts once.
    merged["progress"]["games"] = min(DAILY_GAME_TARGET, len(merged["played"]))
    merged["done"] = [name for name, target, _ in MISSIONS if merged["progress"][name] >= target]
    merged["points"] = a["points"] + b["points"] - len(a["done"]) - len(b["done"]) + len(merged["done"])
    merged["seconds"] = a["seconds"] + b["seconds"]
    losses = {}
    for state in (a, b):
        for day, size in {**state.get("other_losses", {}), state.get("lost_day"): state["lost"]}.items():
            if day and size:
                losses[day] = max(losses.get(day, 0), size)
    merged.update(lost=0, lost_day=None, other_losses=losses)
    if merged["done"] and merged["progress"]["moves"] and merged["last_day"] != today.isoformat():
        merged["streak"] += 1
        merged["last_day"] = today.isoformat()
        merged["activity"] = sorted(set(merged["activity"]) | {today.isoformat()})[-7:]
        merged["best"] = max(merged["best"], merged["streak"])
        if merged["streak"] % FREEZE_EVERY_DAYS == 0 and other["last_day"] != today.isoformat():
            merged["freezes"] = min(MAX_FREEZES, merged["freezes"] + 1)
    return roll(merged, today)


def reindex_merged_player(store, source, survivor, today: dt.date) -> None:
    """Replace the absorbed player's board rows in the same operation as the merge."""
    for game in source.game_rated_counts:
        board = [row for row in store.get_leaderboard(game) if row["user_id"] != source.id]
        store.put_leaderboard(game, ranked(board, survivor.id, survivor.game_ratings.get(game, 1500),
                                           survivor.game_rated_counts[game]))
    weekly = roll(survivor.daily, today)
    if weekly["points"]:
        key = "weekly:" + weekly["week"]
        board = [row for row in store.get_leaderboard(key) if row["user_id"] != source.id]
        store.put_leaderboard(key, ranked_week(board, survivor.id, weekly["points"], weekly["seconds"]))


def ranked(entries: list[dict], user_id: str, rating: int, matches: int) -> list[dict]:
    """A leaderboard with [user_id]'s new rating in place, best first. Ties go to
    whoever has played more rated matches."""
    rows = [row for row in entries if row["user_id"] != user_id]
    if matches >= PLACEMENT_MATCHES:
        rows.append({"user_id": user_id, "rating": rating, "matches": matches})
    rows.sort(key=lambda row: (-row["rating"], -row["matches"], row["user_id"]))
    return rows[:LEADERBOARD_STORED]


def add_player(days: dict | None, today: dt.date, player: str) -> dict | None:
    """A game's last week of players with [player] added today, or None when that
    changes nothing. Older days are dropped."""
    oldest = (today - dt.timedelta(days=POPULAR_DAYS - 1)).isoformat()
    kept = {day: list(players) for day, players in (days or {}).items() if day >= oldest}
    players = kept.setdefault(today.isoformat(), [])
    if player in players or len(players) >= POPULAR_PLAYERS_PER_DAY:
        return None
    players.append(player)
    return kept


def popular_ranking(games: dict[str, dict], today: dt.date) -> list[str]:
    """Game ids by distinct players in the last week, most first."""
    oldest = (today - dt.timedelta(days=POPULAR_DAYS - 1)).isoformat()
    counts = {}
    for game_id, days in games.items():
        players = {player for day, names in days.items() if day >= oldest for player in names}
        if players:
            counts[game_id] = len(players)
    return sorted(counts, key=lambda game_id: (-counts[game_id], game_id))


def weekly_order(row: dict) -> tuple:
    """Most points first, then the smaller total of completion times."""
    return (-row["points"], row["seconds"], row["user_id"])


def ranked_week(entries: list[dict], user_id: str, points: int, seconds: int) -> list[dict]:
    rows = [row for row in entries if row["user_id"] != user_id]
    rows.append({"user_id": user_id, "points": points, "seconds": seconds})
    rows.sort(key=weekly_order)
    return rows[:LEADERBOARD_STORED]
