"""Clubs have a separate web entry point. All membership decisions are server-side."""

import datetime as dt
import html
import json
import re
import secrets
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from game_platform import club_play as play
from game_platform.club_play import require
from game_platform.public_pages import metadata
from game_platform.query_store import retry_transaction

ASSETS = Path(__file__).parent / "static" / "clubs"
SLUG = r"[a-z0-9][a-z0-9-]{1,46}[a-z0-9]"
MANAGERS = ("owner", "admin")
DIRECTORS = (*MANAGERS, "director")


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Fields):
    name: str = Field(min_length=2, max_length=70)
    description: str = Field(default="", max_length=600)
    privacy: Literal["private", "approval", "public"] = "private"
    group: str = Field(default="", max_length=500)
    color: Literal["pine", "blue", "wine", "plum"] = "pine"
    publish: bool = False


class Create(Profile):
    slug: str = Field(pattern="^" + SLUG + "$")


class Action(Fields):
    action: Literal["join", "approve", "remove", "role", "leave", "transfer", "rotate",
                    "profile", "notice", "game", "drop", "offer", "find", "accept", "cancel_table",
                    "event", "register", "withdraw", "start", "cancel", "stop_repeat", "chat", "clear"]
    target: str = Field(default="", max_length=64)
    text: str = Field(default="", max_length=500)
    invite: str = Field(default="", max_length=64)
    role: Literal["admin", "member", "director"] = "member"
    profile: Profile | None = None
    game: str = Field(default="", max_length=128)
    variant: str = Field(default="", max_length=70)
    rules: str = Field(default="", max_length=500)
    clock: Literal[0, 60, 3600, 86400, 259200] = 86400
    size: int = Field(default=2, ge=2, le=12)
    format: Literal["round", "knockout", "league"] = "round"
    divisions: int = Field(default=1, ge=1, le=4)
    start: int = 0
    repeat: Literal["once", "weekly", "monthly"] = "once"
    zone: str = Field(default="UTC", max_length=64)


def profile(body):
    if body.group:
        try:
            parsed = urlparse(body.group)
            require(parsed.scheme == "https" and parsed.hostname and not parsed.username,
                    "Use a full https group link.", 422)
        except ValueError:
            raise HTTPException(422, "Invalid link.") from None
    return body.model_dump(include=set(Profile.model_fields))


def lookup(store, slug):
    require(re.fullmatch(SLUG, slug), "Club not found.", 404)
    row = store.get_analytics("clubs", slug)
    require(row, "Club not found.", 404)
    club = json.loads(row["data"])
    # Retire the old profile field on the next save without changing the pinned notice.
    club["profile"].pop("meeting", None)
    return club


def save(store, club):
    # Store the bounded active season as one unindexed payload. Each completed
    # season has its own immutable document and never contains account IDs.
    data = json.dumps(club, separators=(",", ":"), ensure_ascii=False)
    require(len(data.encode()) < 940000, "Club storage full. Close unused tables.")
    store.put_analytics("clubs", club["id"], {"data": data})


def atomic(platform, operation):
    if getattr(platform._store, "scalable", False):
        return retry_transaction(platform._store, operation)
    with platform._lock:
        return operation()


def advance_job(platform, slug):
    club = lookup(platform._store, slug)
    play.advance(platform, club, int(platform.now().timestamp()))
    save(platform._store, club)


def mine(store, user):
    entries = {}
    for uid in [user.id, *user.replaced_user_ids]:
        entries.update((store.get_analytics("club_accounts", uid) or {}).get("entries", {}))
    return entries


def member_id(club, user):
    if user and user.account_type == "club":
        accounts = {user.id, *user.replaced_user_ids}
        return next((i for i, data in club["members"].items() if data["uid"] in accounts), "")
    return ""


def add(store, club, user, role, now):
    require(user.account_type == "club", "Club account required.", 403)
    require(len(club["members"]) < 200, "The club is full.")
    entries = mine(store, user)
    require(len(entries) < 40, "Club membership limit reached.")
    if role == "owner":
        require(sum(e["owner"] for e in entries.values()) < 8, "You already own eight clubs.")
    member = play.key()
    club["members"][member] = dict(uid=user.id, account_type="club", name=user.display_name, joined=now, role=role, played=0)
    own = store.get_analytics("club_accounts", user.id) or {"entries": {}}
    own["entries"][club["id"]] = {"member": member, "owner": role == "owner"}
    store.put_analytics("club_accounts", user.id, own)


def remove(club, member):
    club["members"].pop(member, None)
    club["chat"] = [m for m in club["chat"] if m["author"] != member]
    if club.get("author") == member:
        club.update(notice="", author="")
    for event in club["events"].values():
        if event["status"] == "open" and member in event["entrants"]:
            event["entrants"].remove(member)
    club["offers"] = {k: o for k, o in club["offers"].items()
                      if member not in [*o["players"], o["target"]]}
    for stats in club["stats"].values():
        stats.pop(member, None)


def forget_account(store, uid):
    account = store.get_analytics("club_accounts", uid)
    if not account or not account["entries"]:
        return False
    slug, entry = account["entries"].popitem()
    club = lookup(store, slug)
    member = entry["member"]
    if club["members"].get(member, {}).get("role") == "owner":
        roles = ("admin", "director", "member")
        others = [m for m in club["members"].values() if m["role"] in roles]
        if others:
            successor = min(others, key=lambda m: roles.index(m["role"]))
            successor["role"] = "owner"
            index = store.get_analytics("club_accounts", successor["uid"])
            index["entries"][slug]["owner"] = True
            store.put_analytics("club_accounts", successor["uid"], index)
        else:
            club["profile"].update(privacy="private", publish=False, group="", description="")
            club["secret"] = play.key()
            club["events"].clear()
    remove(club, member)
    save(store, club)
    store.put_analytics("club_accounts", uid, account)
    return True


def new_club(store, body):
    require(not store.get_analytics("clubs", body.slug), "That club address is taken.")
    return dict(id=body.slug, profile=profile(body), secret=secrets.token_urlsafe(24), members={},
                chat=[], notice="", games={}, stats={}, tables={}, offers={}, events={}, latest="",
                finished=0)


def create(platform, user, body):
    store = platform._store
    club = new_club(store, body)
    add(store, club, platform.get_user(user.id), "owner", int(platform.now().timestamp()))
    save(store, club)
    return {"id": body.slug}


def manage_member(store, club, member, role, body):
    target = member if body.action == "leave" else body.target
    row = club["members"].get(target)
    require(row and row["role"] != "owner", "Transfer ownership before leaving.")
    if body.action != "leave":
        require(role == "owner" or (role == "admin" and row["role"] in ("pending", "member")
                                    and body.action in ("approve", "remove")), "Owner or admin required.", 403)
    if body.action == "approve":
        require(row["role"] == "pending", "Already approved.")
        row["role"] = "member"
    elif body.action in ("role", "transfer"):
        require(row["role"] != "pending", "Approve this member first.")
        if body.action == "role":
            row["role"] = body.role
            return
        for i in (member, target):
            entry = club["members"][i]
            entry["role"] = "owner" if i == target else "admin"
            index = store.get_analytics("club_accounts", entry["uid"])
            index["entries"][club["id"]]["owner"] = i == target
            store.put_analytics("club_accounts", entry["uid"], index)
    else:
        remove(club, target)
        account = store.get_analytics("club_accounts", row["uid"])
        account["entries"].pop(club["id"], None)
        store.put_analytics("club_accounts", row["uid"], account)
        if body.action == "remove" and club["profile"]["privacy"] == "private":
            club["secret"] = secrets.token_urlsafe(24)


def manage_game(platform, club, body):
    if body.action == "drop":
        # The Manage button sends its row ID as target, game forms use game.
        game_id = body.game or body.target
        require(not any(e["game"]["id"] == game_id for e in club["events"].values()),
                "This game has an active competition.")
        club["games"].pop(game_id, None)
        club["offers"] = {i: o for i, o in club["offers"].items() if o["game"]["id"] != game_id}
        return
    game = platform._game_for_match_start(body.game, "multiplayer")
    sizes = [s for s in game.rules.allowed_player_counts if 2 <= s <= 12]
    require(sizes, "This game does not support club tables.")
    require(len(club["games"]) < 16 or game.id in club["games"], "Choose up to 16 club games.")
    club["games"][game.id] = dict(id=game.id, name=body.variant or game.name, original=game.name,
                                  code=game.game_code, version=game.version, sizes=sizes, rules=body.rules)


def manage_event(platform, club, member, role, body, now):
    if body.action not in ("register", "withdraw"):
        require(role in DIRECTORS, "Director required.", 403)
    if body.action == "event":
        require(len(club["events"]) < 8, "Eight competitions are already open.")
        game = club["games"].get(body.game)
        require(game and 2 in game["sizes"], "Competitions require a two-player game.")
        require(1 <= len(body.text) <= 80 and now < body.start <= now + 366 * play.DAY,
                "Choose a name and a future start within a year.", 422)
        try:
            zone = ZoneInfo(body.zone)
        except (ValueError, ZoneInfoNotFoundError):
            raise HTTPException(422, "Invalid time zone.") from None
        event = dict(id=play.key(), name=body.text, game=game, format=body.format, start=body.start,
                     divisions=body.divisions if body.format == "league" else 1, clock=body.clock,
                     repeat=body.repeat, zone=body.zone, day=dt.datetime.fromtimestamp(body.start, zone).day,
                     entrants=[], groups=[], status="open")
        club["events"][event["id"]] = event
        return event["id"]
    event = club["events"].get(body.target)
    require(event, "Competition has ended.")
    if body.action == "cancel" and event["status"] == "playing":
        # Never delete a board or declare a winner just because a host closes
        # an event. Existing games remain private, independent club matches.
        for table in club["tables"].values():
            if table["event"] == event["id"]:
                table["event"] = ""
        event.update(status="cancelled", repeat="once")
        play.archive(platform, club, event, now)
        return
    if body.action == "stop_repeat":
        event["repeat"] = "once"
        return
    require(event["status"] == "open" and now < event["start"], "Registration is closed.")
    entries = event["entrants"]
    if body.action == "register":
        require(len(entries) < 32 and member not in entries, "Already entered or full.")
        entries.append(member)
    elif body.action == "withdraw":
        require(member in entries, "You are not registered.")
        entries.remove(member)
    elif body.action == "cancel":
        del club["events"][body.target]
    elif body.action == "start":
        require(len(entries) > 1, "At least two players are needed.")
        play.begin(event, club)


def track(club, action, now):
    # Bounded counters only. Never record chats, names, credentials or request bodies.
    if "activity" in club:
        entry = club["activity"].setdefault(action, {"count": 0, "first": now})
        entry.update(count=entry["count"] + 1, last=now)


def change(platform, user, slug, body):
    store = platform._store
    club = lookup(store, slug)
    user = platform.get_user(user.id)
    now = int(platform.now().timestamp())
    member = member_id(club, user)
    role = club["members"].get(member, {}).get("role")
    action = body.action
    result = {"id": slug}
    club["offers"] = {i: o for i, o in club["offers"].items() if o["expires"] > now}
    if action == "join":
        require(not role, "You already joined this club.")
        mode = club["profile"]["privacy"]
        require(mode != "private" or body.invite == club["secret"], "Ask for a fresh invitation.", 403)
        add(store, club, user, "pending" if mode == "approval" else "member", now)
    elif action == "leave":
        require(member, "Membership required.", 403)
        manage_member(store, club, member, role, body)
    else:
        require(role and role != "pending", "Membership required.", 403)
        if action in ("approve", "remove", "role", "transfer"):
            manage_member(store, club, member, role, body)
        elif action in ("profile", "notice", "rotate", "game", "drop", "clear"):
            require(role in MANAGERS, "Admin required.", 403)
            if action == "profile":
                require(body.profile, "Profile required.", 422)
                if body.profile.privacy != club["profile"]["privacy"]:
                    club["secret"] = secrets.token_urlsafe(24)
                club["profile"] = profile(body.profile)
            elif action == "rotate":
                club["secret"] = secrets.token_urlsafe(24)
            elif action == "notice":
                club.update(notice=body.text, author=member)
            elif action == "clear":
                club["chat"] = []
            else:
                manage_game(platform, club, body)
        elif action == "chat":
            require(body.text and len(body.text) <= 200, "Use 1–200 characters.", 422)
            require(not any(m["author"] == member and m["at"] > now - 10 for m in club["chat"]),
                    "Please wait before posting again.", 429)
            club["chat"] = [*club["chat"][-9:], dict(text=body.text, author=member, at=now)]
        elif action in ("offer", "find", "cancel_table", "accept"):
            result.update(play.offer(platform, club, member, body, now))
        else:
            created = manage_event(platform, club, member, role, body, now)
            if created:
                result["event_id"] = created
            if action in ("start", "event"):
                play.advance(platform, club, now)
    track(club, action, now)
    save(store, club)
    return result


def standings(club, game=""):
    scores = {}
    for gid, stats in club["stats"].items():
        if game and gid != game:
            continue
        for i, stat in stats.items():
            if i not in club["members"]:
                continue
            row = scores.setdefault(i, dict(name=club["members"][i]["name"], wins=0, losses=0, draws=0))
            for field in ("wins", "losses", "draws"):
                row[field] += stat[field]
            if game:
                row["elo"] = stat["elo"]
    for row in scores.values():
        row["points"] = row["wins"] * 3 + row["draws"]
    return sorted(scores.values(), key=lambda r: (-r.get("elo", 0), -r["points"], -r["wins"], r["name"]))


def dashboard(platform, user, slug, invite):
    store = platform._store
    club = lookup(store, slug)
    member = member_id(club, user)
    role = club["members"].get(member, {}).get("role")
    p = club["profile"]
    require(role or p["privacy"] != "private" or invite == club["secret"], "Ask the organizer for an invite.", 404)
    if not role or role == "pending":
        return dict(id=slug, role=role, profile={k: p[k] for k in ("name", "description", "privacy", "color")})
    now = int(platform.now().timestamp())
    if not getattr(store, "scalable", False) and (club["events"] or club["tables"]):
        play.advance(platform, club, now)
        save(store, club)
    members = {i: {k: v for k, v in m.items() if k not in ("uid", "days") and (role in MANAGERS or k != "played")}
               for i, m in club["members"].items() if m["role"] != "pending" or role in MANAGERS}
    blocked = {i for i, m in club["members"].items() if m["uid"] in user.blocked_user_ids}
    tables = []
    for mid, table in club["tables"].items():
        if member not in table["players"]:
            continue
        match = store.get_match(mid)
        if match and match.status != "over":
            tables.append(dict(table, id=mid, turn=any(match.seats[i].user_id == user.id
                                               for i in match.turn_of_player_indices or ()),
                               deadline=match.turn_deadline))
    daily = club["members"][member].get("days", {})
    week = {field: sum(d[field] for day, d in daily.items() if int(day) > now // play.DAY - 7)
            for field in ("played", "wins", "draws")}
    return dict(id=slug, profile=p, member=member, role=role, members=members, notice=club["notice"],
                invite=club["secret"] if role in MANAGERS else None, games=club["games"],
                offers=[o for o in club["offers"].values() if o["expires"] > now and o["host"] not in blocked
                        and (not o["target"] or member in (o["target"], o["host"]))],
                chat=[m for m in club["chat"] if m["author"] not in blocked],
                tables=tables, events=list(club["events"].values()), latest=club["latest"],
                rankings={"all": standings(club), **{gid: standings(club, gid) for gid in club["games"]}},
                week=week,
                analytics=dict(completed=club["finished"], active=len(club["tables"]),
                               last_week=sum(m["played"] >= now-play.WEEK for m in members.values()))
                if role in MANAGERS else None)


def make_router(platform_dep, user_dep, optional_dep, site_origin):
    from game_platform.club_transfer import Transfer
    router = APIRouter()
    shell_headers = {"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}

    @router.api_route("/clubs", methods=["GET", "HEAD"])
    def landing(request: Request):
        head = metadata(site_origin(request) + "/clubs", "BuildPlay Clubs",
                        "Create a club for your group, play private games and organize leagues and tournaments.")
        shell = (ASSETS / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(shell.replace("<title>BuildPlay Clubs</title>", head, 1), headers=shell_headers)

    @router.get("/clubs/{slug}")
    def shell():
        return FileResponse(ASSETS / "index.html", headers={**shell_headers, "X-Robots-Tag": "noindex"})

    @router.get("/clubs/{slug}/standings")
    def embed(slug: str, platform=Depends(platform_dep)):
        club = lookup(platform._store, slug)
        require(club["profile"]["publish"], "Standings are private.", 404)
        name = html.escape(club["profile"]["name"])
        rows = "".join(f'<tr><td>{rank}</td><td>{html.escape(row["name"])}</td>'
                       f'<td>{row["wins"]}</td><td>{row["points"]}</td></tr>'
                       for rank, row in enumerate(standings(club), 1))
        return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>{name} standings</title><link rel="stylesheet" href="/static/clubs/clubs.css?v=1">
            <body class="embed"><h2>{name}</h2><table><thead><tr><th>#</th><th>Member</th>
            <th>Wins</th><th>Points</th></tr></thead><tbody>{rows}</tbody></table></body></html>""",
            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                     "Content-Security-Policy": "default-src 'none'; style-src 'self'; base-uri 'none'"})

    @router.get("/me/legacy-clubs")
    def legacy_clubs(user=Depends(user_dep), platform=Depends(platform_dep)):
        return {"available": bool(mine(platform._store, user))}

    @router.post("/me/legacy-clubs")
    def start_transfer(user=Depends(user_dep), platform=Depends(platform_dep)):
        from game_platform import club_transfer
        return atomic(platform, lambda: club_transfer.begin(platform, user))

    @router.post("/api/clubs/auth/transfer")
    def accept_transfer(body: Transfer, user=Depends(user_dep), platform=Depends(platform_dep)):
        from game_platform import club_transfer
        return atomic(platform, lambda: club_transfer.finish(platform, user, body))

    @router.get("/api/clubs")
    def home(user=Depends(user_dep), platform=Depends(platform_dep)):
        rows = []
        for slug in mine(platform._store, user):
            club = lookup(platform._store, slug)
            role = club["members"].get(member_id(club, user), {}).get("role")
            if role:
                rows.append(dict(id=slug, name=club["profile"]["name"], role=role))
        return {"name": user.display_name, "clubs": rows}

    @router.post("/api/clubs")
    def new(body: Create, platform=Depends(platform_dep), user=Depends(user_dep)):
        return atomic(platform, lambda: create(platform, user, body))

    @router.get("/api/clubs/{slug}")
    def read(slug: str, response: Response, platform=Depends(platform_dep), uid=Depends(optional_dep),
             x_club_invite: str = Header(default="", max_length=64)):
        response.headers["Cache-Control"] = "private, no-store"
        user = platform.get_user(uid) if uid else None
        return atomic(platform, lambda: dashboard(platform, user, slug, x_club_invite))

    @router.post("/api/clubs/{slug}")
    def update(slug: str, body: Action, platform=Depends(platform_dep), user=Depends(user_dep)):
        return atomic(platform, lambda: change(platform, user, slug, body))

    @router.get("/api/clubs/{slug}/season/{season}")
    def season(slug: str, season: str, user=Depends(user_dep), platform=Depends(platform_dep)):
        club = lookup(platform._store, slug)
        require(club["members"].get(member_id(club, user), {}).get("role") in DIRECTORS + ("member",),
                "Membership required.", 403)
        item = platform._store.get_analytics("club_seasons", season)
        require(item and item["club"] == slug, "Season not found.", 404)
        return item

    return router
