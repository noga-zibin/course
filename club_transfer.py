"""One-time split of pre-existing memberships, with proof of both logins."""

import hashlib
import secrets
from dataclasses import replace

from pydantic import BaseModel, Field

from game_platform import clubs
from game_platform.club_play import require
from game_platform.query_store import MOVE_ADAPTER


class Transfer(BaseModel):
    source: str = Field(min_length=1, max_length=128)
    proof: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


def begin(platform, user):
    store = platform._store
    require(user.account_type == "regular" and clubs.mine(store, user), "No memberships to move.")
    proof = secrets.token_urlsafe(32)
    index = store.get_analytics("club_accounts", user.id) or {"entries": {}}
    index["transfer"] = {"digest": hashlib.sha256(proof.encode()).hexdigest(),
                         "expires": int(platform.now().timestamp()) + 600}
    store.put_analytics("club_accounts", user.id, index)
    return {"source": user.id, "proof": proof}


def finish(platform, target, body):
    store = platform._store
    index = store.get_analytics("club_accounts", body.source) or {}
    ticket = index.get("transfer", {})
    require(target.account_type == "club" and ticket.get("expires", 0) > platform.now().timestamp()
            and secrets.compare_digest(ticket["digest"], hashlib.sha256(body.proof.encode()).hexdigest()),
            "Transfer expired. Start again from the BuildPlay menu.", 403)
    source = platform.get_user(body.source)
    target = platform.get_user(target.id)
    require(source.account_type == "regular" and source.id == body.source, "Account changed.")
    require(not any(u.deletion_requested_at or u.deletion_scheduled_at or u.is_tester for u in (source, target)),
            "Cannot transfer memberships for this account.")
    own = store.get_analytics("club_accounts", target.id) or {"entries": {}}
    changed = {}
    for uid in (source.id, *source.replaced_user_ids):
        for slug, entry in (store.get_analytics("club_accounts", uid) or {}).get("entries", {}).items():
            require(slug not in own["entries"], "Already a member. Choose a different Clubs account.")
            club = clubs.lookup(store, slug)
            row = club["members"].get(entry["member"])
            require(row and row["uid"] == uid, "Membership changed.")
            row.update(uid=target.id, account_type="club")
            own["entries"][slug] = entry
            changed[slug] = club
    require(changed and len(own["entries"]) <= 40 and sum(e["owner"] for e in own["entries"].values()) <= 8,
            "Check your memberships and club limits.")
    # Only the finite set of old memberships can take this path. Re-read the
    # boards under the same lock and preserve game logic IDs and member IDs.
    matches = [m for m in store.list_matches_involving(source.id) if m.club_id in changed]
    require(all(not m.seat_of(target.id) for m in matches), "Already seated in a shared game.")
    require(len(matches) <= 96 and sum(len(m.moves) for m in matches) <= 250,
            "Contact support to move a large club history.")
    for match in matches:
        _move_seat(platform, match, source.id, target.id)
    for club in changed.values():
        clubs.save(store, club)
        if club["events"] and getattr(store, "scalable", False):
            clubs.play.queue(platform, club["id"], platform.now())
    store.put_analytics("club_accounts", target.id, own)
    for uid in (source.id, *source.replaced_user_ids):
        store.put_analytics("club_accounts", uid, {"entries": {}})
    return {"moved": len(changed)}


def _move_seat(platform, match, source, target):
    store = platform._store
    scalable = getattr(store, "scalable", False)
    moves = []
    for i, move in enumerate(match.moves):
        if move.made_by_user_id == source:
            move = replace(move, made_by_user_id=target)
            if scalable:
                ref = store.ref("matches", match.id).collection("moves").document(f"{i:012}")
                store.raw_put(ref, {"json": MOVE_ADAPTER.dump_json(move).decode()})
        moves.append(move)

    def moved(uid):
        return target if uid == source else uid

    updated = replace(match, owner_user_id=moved(match.owner_user_id),
                      seats=tuple(replace(s, user_id=moved(s.user_id)) for s in match.seats),
                      timeouts=tuple(replace(t, user_id=moved(t.user_id)) for t in match.timeouts),
                      hidden_for_user_ids=frozenset(map(moved, match.hidden_for_user_ids)),
                      moves=match.moves if scalable else tuple(moves), pending_leave=None)
    store.put_match(updated)
    if match.invite_code:
        invite = store.get_invite(match.invite_code)
        if invite and invite.match_id == match.id and invite.created_by_user_id == source:
            store.put_invite(replace(invite, created_by_user_id=target))
    if scalable:
        # A later regular-account purge must not delete the transferred board.
        ref = store.ref("matches", match.id)
        data = store.raw_get(ref)
        data["historical_participants"] = sorted(set(map(moved, data["historical_participants"])))
        store.raw_put(ref, data)
        platform._schedule_match(updated)
