"""Private club setup. Preview links cannot authenticate or grant membership."""

import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field

from game_platform import clubs
from game_platform.club_play import DAY, require
from game_platform.magic_links import MagicLinkError
from game_platform.review_accounts import DOMAIN
from game_platform.schemas import AuthResponse


class Game(clubs.Fields):
    game: str = Field(min_length=1, max_length=128)
    rules: str = Field(min_length=1, max_length=500)


class Prepare(clubs.Create):
    email: str = Field(max_length=254, pattern=r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
    organizer: str = Field(min_length=1, max_length=24)
    notice: str = Field(max_length=500)
    games: list[Game] = Field(min_length=1, max_length=16)


class Preview(clubs.Fields):
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Claim(Preview):
    token: str = Field(min_length=1, max_length=1500, pattern=r"^[a-zA-Z0-9_.-]+$")


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def prepare(platform, body):
    store = platform._store
    email = body.email.lower()
    require(not email.endswith(DOMAIN), "Use an organizer address.", 422)
    require(body.privacy == "private" and not body.publish, "Private clubs only.", 422)
    club = clubs.new_club(store, body)
    key = secrets.token_urlsafe(32)
    now = int(platform.now().timestamp())
    club.update(notice=body.notice, activity={}, prepared=now,
                reservation=dict(email=email, organizer=body.organizer, digest=digest(key), expires=now + 30 * DAY))
    for game in body.games:
        clubs.manage_game(platform, club, clubs.Action(action="game", **game.model_dump()))
    clubs.save(store, club)
    return {"id": body.slug, "key": key, "expires": club["reservation"]["expires"]}


def reserved(platform, slug, key):
    club = clubs.lookup(platform._store, slug)
    item = club.get("reservation")
    require(item and not club["members"] and secrets.compare_digest(item["digest"], digest(key)),
            "Invitation unavailable. If already accepted, open My clubs.", 404)
    require(item["expires"] > platform.now().timestamp(), "Invitation expired. Ask for a new invitation.", 410)
    return club


def preview(platform, slug, key, event):
    club = reserved(platform, slug, key)
    clubs.track(club, event, int(platform.now().timestamp()))
    clubs.save(platform._store, club)
    return dict(profile=club["profile"], games=list(club["games"].values()), notice=club["notice"])


def claim(platform, slug, key, email):
    club = reserved(platform, slug, key)
    item = club["reservation"]
    require(item["email"] == email, "Wrong sign-in link.", 403)
    user, _ = platform.login_with_linked_account(kind="email", identifier=email, email=email,
                                                  display_name=item["organizer"])
    now = int(platform.now().timestamp())
    clubs.add(platform._store, club, user, "owner", now)
    club["author"] = clubs.member_id(club, user)
    del club["reservation"]
    clubs.track(club, "claimed", now)
    clubs.save(platform._store, club)
    return AuthResponse.of(user)


def report(platform, slug):
    club = clubs.lookup(platform._store, slug)
    return dict(id=slug, prepared=club.get("prepared"), expires=club.get("reservation", {}).get("expires"),
                actions=club.get("activity", {}), members=len(club["members"]), games=list(club["games"].values()),
                active_tables=len(club["tables"]), completed=club["finished"], events=len(club["events"]))


def make_router(platform_dep, admin_dep, send_link):
    router = APIRouter()

    @router.post("/admin/club-invitations", dependencies=[Depends(admin_dep)])
    def create(body: Prepare, response: Response, platform=Depends(platform_dep)):
        response.headers["Cache-Control"] = "no-store"
        return clubs.atomic(platform, lambda: prepare(platform, body))

    @router.get("/admin/club-invitations/{slug}", dependencies=[Depends(admin_dep)])
    def activity(slug: str, platform=Depends(platform_dep)):
        return report(platform, slug)

    @router.post("/admin/club-invitations/{slug}/revoke", dependencies=[Depends(admin_dep)])
    def revoke(slug: str, platform=Depends(platform_dep)):
        def operation():
            club = clubs.lookup(platform._store, slug)
            require("reservation" in club, "No outstanding invitation.")
            del club["reservation"]
            clubs.track(club, "revoked", int(platform.now().timestamp()))
            clubs.save(platform._store, club)
            return {"id": slug}
        return clubs.atomic(platform, operation)

    @router.post("/api/clubs/{slug}/preview")
    def open_preview(slug: str, body: Preview, response: Response, platform=Depends(platform_dep)):
        response.headers["Cache-Control"] = "private, no-store"
        return clubs.atomic(platform, lambda: preview(platform, slug, body.key, "preview"))

    @router.post("/api/clubs/{slug}/request-access")
    def request_access(slug: str, body: Preview, request: Request, platform=Depends(platform_dep)):
        item = reserved(platform, slug, body.key)["reservation"]
        send_link(request, item["email"], slug, body.key)
        clubs.atomic(platform, lambda: preview(platform, slug, body.key, "sign_in_requested"))
        return {"sent": True}

    @router.post("/api/clubs/{slug}/claim")
    def accept(slug: str, body: Claim, request: Request, response: Response, platform=Depends(platform_dep)):
        response.headers["Cache-Control"] = "no-store"
        item = reserved(platform, slug, body.key)["reservation"]
        try:
            email = request.app.state.magic_link_store.consume(
                body.token, caller_id="club:" + item["digest"], require_bound=True)
        except MagicLinkError as error:
            raise HTTPException(400, "This sign-in link is invalid or expired. Request another.") from error
        return clubs.atomic(platform, lambda: claim(platform, slug, body.key, email))

    return router
