"""Private games, club Elo and bounded, restartable competition rounds."""

import calendar
import datetime as dt
import secrets
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from game_platform.core_rewards import winner_seat_indices
from game_platform.models import Match, Seat
from game_platform.service import NotFoundError

DAY = 86400
WEEK = 7 * DAY
MAX_TABLES = 96


def key():
    return secrets.token_hex(8)


def require(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


def queue(platform, slug, due):
    """One coalescing job per club. A completed match may bring the job forward."""
    store = platform._store
    ref = store.ref("jobs", "club:" + slug)
    previous = store.raw_get(ref)
    if previous and not previous.get("lease") and previous["due_at"] <= due:
        return
    store.raw_put(ref, {"kind": "club", "club_id": slug, "due_at": due, "lease": None, "attempts": 0})
    store._local.uow["after"].append(
        lambda: platform._wake_after(max(.1, (due - platform.now()).total_seconds())))


def order(scores):
    return sorted(scores, key=lambda i: (-scores[i]["points"], -scores[i]["wins"], scores[i]["seed"]))


def rating(club, game, member):
    return club["stats"].get(game, {}).get(member, {}).get("elo", 1200)


def approved_game(platform, game):
    store = platform._store
    current = getattr(store, "get_game_without_code", store.get_game)(game["id"])
    if not current or current.deleted or not current.published:
        return None
    return store.get_game_version(game["id"], game["version"])


def roster(platform, club, players):
    users = []
    for member in players:
        row = club["members"].get(member)
        if not row:
            return None
        try:
            user = platform.get_user(row["uid"])
        except NotFoundError:
            return None
        if user.account_type != "club":
            return None
        if any(other.id == user.id or user.has_block_with(other) for other in users):
            return None
        users.append(user)
    return users


def start_table(platform, club, spec, players, event=""):
    """Seats are filled before the first save. No open, publicly joinable lobby."""
    users = roster(platform, club, players)
    game = approved_game(platform, spec["game"])
    if not users or not game or len(users) not in game.rules.allowed_player_counts:
        return None
    now = platform.now()
    match_id = platform._new_id()
    match = Match(
        id=match_id, game_id=game.id, game_version=game.version, club_id=club["id"],
        owner_user_id=users[0].id, match_kind="multiplayer", target_player_count=len(users),
        seats=tuple(Seat(player_index=i, kind="human", user_id=user.id,
                         logic_player_id=f"{match_id}:seat:{i}") for i, user in enumerate(users)),
        status="waiting_for_players", state=None, turn_of_player_indices=None, end_reason=None,
        moves=(), hidden_for_user_ids=frozenset(), created_at=now, updated_at=now,
        turn_seconds=spec["clock"] or None, seed=platform._new_seed(), seed_version=3,
    )
    match = platform._begin_match(platform._assign_match_invite(match), game)
    if event:
        platform._notify_match_event("notify.tournament_started", match=match,
                                     recipient_ids=match.human_user_ids, tag_suffix="club")
    else:
        # Only the last joiner is already looking at the new board.
        platform._notify_match_event("notify.player_joined", match=match,
                                     recipient_ids=[u.id for u in users[:-1]], actor_id=users[-1].id,
                                     actor_name=users[-1].display_name, tag_suffix="club")
    club["tables"][match.id] = dict(game=spec["game"], players=players, event=event,
                                    clock=spec["clock"], code=match.invite_code, started=int(now.timestamp()))
    return match.id


def offer(platform, club, member, body, now):
    offers = club["offers"]
    # A withdrawn or private offer is absent from this member's available tables.
    # Keep it indistinguishable from an unknown ID, separate from seating conflicts.
    if body.action == "cancel_table":
        offer = offers.get(body.target)
        require(offer and member in [*offer["players"], offer["target"]], "Table unavailable.", 404)
        if member != offer["host"] and member in offer["players"]:
            offer["players"].remove(member)
        else:
            del offers[body.target]
        return {}
    if body.action == "accept":
        offer = offers.get(body.target)
        require(offer and offer["target"] in ("", member) and member not in offer["players"],
                "Table unavailable.", 404)
    else:
        game = club["games"].get(body.game)
        require(game and body.size in game["sizes"], "Choose a supported game and table size.")
        target = body.target
        require(not target or (body.size == 2 and target != member and target in club["members"]),
                "Choose another member for a two-player challenge.")
        offer = None
        if target:
            require(club["members"][target]["role"] != "pending" and roster(platform, club, [member, target]),
                    "This member is unavailable.")
        if body.action == "find":
            candidates = [o for o in offers.values() if o["game"] == game and o["clock"] == body.clock
                          and o["size"] == body.size and not o["target"] and member not in o["players"]]
            candidates.sort(key=lambda o: abs(rating(club, body.game, o["host"]) - rating(club, body.game, member)))
            offer = next((o for o in candidates if roster(platform, club, o["players"] + [member])), None)
        if not offer:
            require(len(offers) < 100 and sum(member == o["host"] for o in offers.values()) < 5,
                    "Close an existing table first.")
            require(not any(member == o["host"] and game == o["game"] and o["target"] == target
                            and o["size"] == body.size and o["clock"] == body.clock for o in offers.values()),
                    "You already have this table open.")
            offer = dict(id=key(), host=member, target=target, players=[member], clock=body.clock,
                         size=body.size, game=game, expires=now + (900 if body.clock == 60 else WEEK))
            offers[offer["id"]] = offer
            return {"offer_id": offer["id"]}
    players = offer["players"] + [member]
    require(roster(platform, club, players), "These players cannot be seated together.")
    if len(players) < offer["size"]:
        offer["players"] = players
        return {"offer_id": offer["id"]}
    require(len(club["tables"]) < MAX_TABLES, "All tables are occupied.")
    match_id = start_table(platform, club, offer, players)
    require(match_id, "Unable to start this table.")
    del offers[offer["id"]]
    return {"match_id": match_id}


def next_date(event, now):
    zone = ZoneInfo(event["zone"])
    start = dt.datetime.fromtimestamp(event["start"], zone)
    while start.timestamp() <= max(now, event["start"]):
        if event["repeat"] == "weekly":
            start += dt.timedelta(days=7)
        else:
            year, month = start.year + (start.month == 12), start.month % 12 + 1
            start = start.replace(year=year, month=month,
                                  day=min(event["day"], calendar.monthrange(year, month)[1]))
    return int(start.timestamp())


def pair_round(group, knockout):
    """Circle method fixes the first seat and rotates the others, including a bye."""
    seats = group["seats"]
    if group["round"]:
        # Keep a compact, ordered result log. Never copy live board state or
        # private match codes into either the club or its season archives.
        group.setdefault("history", []).append({
            "round": group["round"],
            "pairs": [{k: v for k, v in pair.items() if k != "match"} for pair in group["pairs"]],
        })
    if knockout and group["round"]:
        seats = [p["winner"] for p in group["pairs"] if p.get("winner")]
    if len(seats) < 2 or (not knockout and group["round"] >= len(seats) - 1):
        group["done"] = True
        # The final pairings remain in "pairs" for the results view.
        if group.get("history"):
            group["history"].pop()
        group["champion"] = (seats[0] if seats else "") if knockout else order(group["scores"])[0]
        return
    if knockout and len(seats) % 2:
        seats = seats + [""]
    pairs = []
    for i in range(len(seats) // 2):
        a, b = seats[i], seats[-1-i]
        if (i + group["round"]) % 2:
            a, b = b, a
        pair: dict = {"players": [a, b]}
        if not (a and b):
            pair.update(winner=a or b, result="bye")
        pairs.append(pair)
    group.update(pairs=pairs, round=group["round"] + 1,
                 seats=seats if knockout else [seats[0], seats[-1], *seats[1:-1]])


def begin(event, club):
    entrants = [i for i in event["entrants"] if i in club["members"]]
    entrants.sort(key=lambda i: -rating(club, event["game"]["id"], i))
    if len(entrants) < 2:
        event["status"] = "cancelled"
        return
    count = min(event["divisions"], len(entrants) // 2)
    event.update(status="playing", groups=[])
    for n in range(count):
        seats = entrants[n * len(entrants) // count:(n+1) * len(entrants) // count]
        scores = {i: dict(points=0, wins=0, seed=j) for j, i in enumerate(seats)}
        if event["format"] == "knockout":
            # Give the highest seeds first-round byes to reach a power of two.
            seats.extend([""] * ((1 << (len(seats)-1).bit_length()) - len(seats)))
        elif len(seats) % 2:
            seats.append("")
        group = dict(round=0, seats=seats, scores=scores, done=False)
        pair_round(group, event["format"] == "knockout")
        event["groups"].append(group)


def finish_pair(event, group, pair, winner):
    if event["format"] == "knockout" and not winner:
        if not pair.get("replay"):
            pair.pop("match", None)
            pair.update(players=pair["players"][::-1], replay=True)
            return
        winner = min(pair["players"], key=lambda i: group["scores"][i]["seed"])
        pair["tiebreak"] = True
    for i in pair["players"]:
        score = group["scores"][i]
        score["points"] += (3 if winner == i else 0) if winner else 1
        score["wins"] += int(winner == i)
    pair.update(winner=winner, result="win" if winner else "draw")


def record(club, table, match, finished_at):
    players = table["players"]
    winner = ""
    game = table["game"]["id"]
    if match:
        # Explicit outcomes include forfeits and shared wins. Older games may
        # report the winning seat only in their final state.
        indices = match.outcome.get("winner_indices", ()) if match.outcome else winner_seat_indices(match)
        winners = {players[index] for index in indices}
        if len(winners) == 1:
            winner, = winners
        stats = club["stats"].setdefault(game, {})
        for i in players:
            stats.setdefault(i, dict(wins=0, losses=0, draws=0, elo=1200))
        expected = 1 / (1 + 10 ** ((stats[players[1]]["elo"] - stats[players[0]]["elo"]) / 400))
        for i in players:
            stat = stats[i]
            stat["wins" if i in winners else "losses" if winners else "draws"] += 1
            if len(players) == 2:
                points = float(winner == i) if winner else .5
                stat["elo"] += round(24 * (points - (expected if i == players[0] else 1 - expected)))
            if i in club["members"]:
                m = club["members"][i]
                m["played"] = max(m["played"], finished_at)
                day = finished_at // DAY
                if day <= m["played"] // DAY - 7:
                    continue
                # Daily totals keep the seven-day digest accurate even if a busy
                # club plays hundreds of games between two visits.
                days = {d: totals for d, totals in m.get("days", {}).items() if int(d) > m["played"] // DAY - 7}
                totals = days.setdefault(str(day), {"played": 0, "wins": 0, "draws": 0})
                totals["played"] += 1
                totals["wins"] += int(i in winners)
                totals["draws"] += int(not winners)
                m["days"] = days
        club["finished"] += 1

    event = club["events"].get(table["event"])
    if event:
        for group in event["groups"]:
            for pair in group["pairs"]:
                if pair.get("match") == table["id"]:
                    finish_pair(event, group, pair, winner)
                    return


def archive(platform, club, event, now):
    del club["events"][event["id"]]
    event["ended"] = now
    event["previous"] = club["latest"]
    platform._store.put_analytics("club_seasons", event["id"], {**event, "club": club["id"]})
    club["latest"] = event["id"]
    if event["repeat"] != "once":
        new = dict(event, id=key(), start=next_date(event, now), status="open", entrants=[], groups=[])
        new.pop("ended")
        new.pop("previous")
        club["events"][new["id"]] = new


def advance(platform, club, now):
    """Consume only server outcomes. Limit new boards per transaction and resume via job."""
    for mid, table in list(club["tables"].items()):
        match = platform._store.get_match(mid)
        if match and not getattr(platform._store, "scalable", False):
            match = platform._enforce_clock(match)
        if match and match.status != "over":
            continue
        # A dashboard visit or delayed job can process an older result.
        # Hiding a finished board updates the match but not its completion event.
        finished_at = now
        if match:
            completion = platform._store.get_analytics("funnel_events", "completed:" + mid)
            finished = dt.datetime.fromisoformat(completion["occurred_at"]) if completion else match.updated_at
            finished_at = int(finished.timestamp())
        record(club, dict(table, id=mid), match, finished_at)
        del club["tables"][mid]
    budget = 3
    due = []
    for event in list(club["events"].values()):
        if event["status"] == "open":
            if event["start"] > now:
                continue
            begin(event, club)
        for group in event["groups"]:
            knockout = event["format"] == "knockout"
            if not group["done"] and all("result" in pair for pair in group["pairs"]):
                pair_round(group, knockout)
            if group["done"]:
                continue
            for pair in group["pairs"]:
                if "result" in pair or pair.get("match"):
                    continue
                if not budget or len(club["tables"]) >= MAX_TABLES:
                    if not budget:
                        due.append(now + 1)
                    continue
                # Old participants need to split their login first. The
                # transfer requeues this event without forfeiting their seat.
                if any(i in club["members"] and club["members"][i].get("account_type") != "club"
                       for i in pair["players"]):
                    continue
                budget -= 1
                mid = start_table(platform, club, event, pair["players"], event["id"])
                if mid:
                    pair["match"] = mid
                else:
                    remaining = [i for i in pair["players"] if i in club["members"]]
                    if len(remaining) == 1:
                        finish_pair(event, group, pair, remaining[0])
                        pair["result"] = "forfeit"
                    else:
                        pair.update(result="void", winner="")
                    due.append(now + 1)
        if all(group["done"] for group in event["groups"]):
            if event["status"] != "cancelled":
                event["status"] = "complete"
            archive(platform, club, event, now)
    due.extend(e["start"] for e in club["events"].values() if e["status"] == "open")
    if club["tables"]:
        due.append(now + 6 * 3600)  # Recovery for deletions and unobserved completions.
    if due and getattr(platform._store, "scalable", False):
        queue(platform, club["id"], dt.datetime.fromtimestamp(min(due), dt.timezone.utc))
