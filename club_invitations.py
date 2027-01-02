"""Private club setup with email-only delivery of a single-use owner credential."""

import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field

from game_platform import clubs
from game_platform.club_play import DAY, require
from game_platform.outbound_mail import addresses
from game_platform.senders import SenderError
from game_platform.review_accounts import DOMAIN
from game_platform.schemas import AuthResponse


class Game(clubs.Fields):
    game: str = Field(min_length=1, max_length=128)
    rules: str = Field(min_length=1, max_length=500)


class AddGame(Game):
    notice: str | None = Field(default=None, max_length=500)


class Prepare(clubs.Create):
    email: str = Field(max_length=254, pattern=r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
    organizer: str = Field(min_length=1, max_length=24)
    notice: str = Field(max_length=500)
    games: list[Game] = Field(min_length=1, max_length=16)


class Message(clubs.Fields):
    subject: str = Field(min_length=1, max_length=150, pattern=r"^[^\r\n]+$")
    text: str = Field(min_length=1, max_length=4000)


class Claim(clubs.Fields):
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


def new_organizer(platform, email):
    # Reject undeliverable recipient syntax before reserving the slug or issuing a key.
    try:
        addresses({"to": [email]})
    except ValueError:
        raise HTTPException(422, "Invalid organizer email address.") from None
    # Never let a forwarded club invitation grant access to an existing identity.
    require(not email.endswith(DOMAIN) and email not in platform._trusted_reporter_contacts
            and not platform._find_by_linked_account("club_email", email),
            "This invitation requires a new organizer account.")


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def prepare(platform, body):
    store = platform._store
    email = body.email.lower()
    new_organizer(platform, email)
    require(body.privacy == "private" and not body.publish, "Private clubs only.", 422)
    club = clubs.new_club(store, body)
    now = int(platform.now().timestamp())
    club.update(notice=body.notice, activity={}, prepared=now,
                reservation=dict(email=email, organizer=body.organizer, digest="", expires=None))
    for game in body.games:
        clubs.manage_game(platform, club, clubs.Action(action="game", **game.model_dump()))
    clubs.save(store, club)
    return {"id": body.slug}


def issue(platform, slug, key):
    club = clubs.lookup(platform._store, slug)
    item = club.get("reservation")
    require(item and not item["digest"] and not club["members"], "No unsent invitation.")
    new_organizer(platform, item["email"])
    now = int(platform.now().timestamp())
    item.update(digest=digest(key), expires=now + 7 * DAY)
    clubs.track(club, "issued", now)
    clubs.save(platform._store, club)
    return item["email"]


def reserved(platform, slug, key):
    club = clubs.lookup(platform._store, slug)
    item = club.get("reservation")
    # Legacy reservations held an operator-visible preview key. Only email
    # dispatch records "issued" in the same transaction as the owner digest.
    require(item and "issued" in club.get("activity", {}) and not club["members"]
            and secrets.compare_digest(item["digest"], digest(key)),
            "Invitation unavailable. If already accepted, open My clubs.", 404)
    require(item["expires"] > platform.now().timestamp(), "Invitation expired. Ask for a new invitation.", 410)
    return club


def preview(platform, slug, key):
    club = reserved(platform, slug, key)
    clubs.track(club, "preview", int(platform.now().timestamp()))
    clubs.save(platform._store, club)
    email = club["reservation"]["email"]
    return dict(recipient=email[:1] + "…@" + email.rsplit("@", 1)[1],
                profile=club["profile"], games=list(club["games"].values()), notice=club["notice"],
                expires=club["reservation"]["expires"])


def claim(platform, slug, key):
    club = reserved(platform, slug, key)
    item = club["reservation"]
    email = item["email"]
    new_organizer(platform, email)
    user, _ = platform.login_with_linked_account(kind="club_email", identifier=email, email=email,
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
    # Results stay in tables until the next club job or dashboard visit.
    # Count them without advancing competitions or writing standings on GET.
    active, completed = 0, club["finished"]
    for match_id in club["tables"]:
        match = platform._store.get_match(match_id)
        if match is not None:
            if match.status == "over":
                completed += 1
            else:
                active += 1
    return dict(id=slug, profile=club["profile"], notice=club["notice"], prepared=club.get("prepared"), expires=club.get("reservation", {}).get("expires"),
                actions=club.get("activity", {}), members=len(club["members"]), games=list(club["games"].values()),
                active_tables=active, completed=completed, events=len(club["events"]))


def make_router(platform_dep, admin_dep, site_origin):
    router = APIRouter()

    @router.post("/admin/club-invitations", dependencies=[Depends(admin_dep)])
    def create(body: Prepare, response: Response, platform=Depends(platform_dep)):
        response.headers["Cache-Control"] = "no-store"
        return clubs.atomic(platform, lambda: prepare(platform, body))

    @router.get("/admin/club-invitations/{slug}", dependencies=[Depends(admin_dep)])
    def activity(slug: str, platform=Depends(platform_dep)):
        return clubs.atomic(platform, lambda: report(platform, slug))

    @router.post("/admin/club-invitations/{slug}/games", dependencies=[Depends(admin_dep)])
    def add_game(slug: str, body: AddGame, platform=Depends(platform_dep)):
        """Extend a prepared club without replacing its invitation or signing in as the owner."""
        def operation():
            club = clubs.lookup(platform._store, slug)
            item = club.get("reservation")
            require(item and not club["members"], "No outstanding invitation.")
            now = int(platform.now().timestamp())
            if item["digest"]:
                # Only a dispatched owner link can still be claimed. Legacy preview keys cannot.
                require("issued" in club.get("activity", {}), "No outstanding invitation.")
                require(item["expires"] > now, "Invitation expired. Ask for a new invitation.", 410)
            previous = len(club["games"])
            clubs.manage_game(platform, club, clubs.Action(action="game", game=body.game, rules=body.rules))
            require(len(club["games"]) > previous, "Game already included.")
            if body.notice is not None:
                club["notice"] = body.notice
            clubs.track(club, "game_added", now)
            clubs.save(platform._store, club)
            return {"id": slug}
        return clubs.atomic(platform, operation)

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

    @router.post("/admin/club-invitations/{slug}/send", dependencies=[Depends(admin_dep)])
    def send(slug: str, body: Message, request: Request, platform=Depends(platform_dep)):
        sender = request.app.state.email_sender
        require(hasattr(sender, "enqueue"), "Email delivery is unavailable.", 503)
        require(body.text.count("{owner_link}") == 1, "Include one owner link.", 422)
        # Issue only on dispatch. Never return the bearer secret to the operator.
        # Fail closed on ambiguous delivery rather than sending a second credential.
        key = secrets.token_urlsafe(32)
        address = clubs.atomic(platform, lambda: issue(platform, slug, key))
        link = f"{site_origin(request)}/clubs/{slug}#claim={key}"
        try:
            sender.enqueue(address, body.subject, body.text.replace("{owner_link}", link),
                           "Sign-in link", ttl=900, dedupe="club-owner/" + slug)
        except SenderError as error:
            raise HTTPException(502, "Check delivery status before revoking this invitation.") from error
        return {"queued": True}

    @router.post("/api/clubs/{slug}/preview")
    def open_preview(slug: str, body: Claim, response: Response, platform=Depends(platform_dep)):
        response.headers["Cache-Control"] = "no-store"
        return clubs.atomic(platform, lambda: preview(platform, slug, body.key))

    @router.post("/api/clubs/{slug}/claim")
    def accept(slug: str, body: Claim, response: Response, platform=Depends(platform_dep)):
        response.headers["Cache-Control"] = "no-store"
        return clubs.atomic(platform, lambda: claim(platform, slug, body.key))

    return router
