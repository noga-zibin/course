"""Private messenger endpoints. Durable operations share the game store's unit of work."""
import hashlib
import json
import secrets
import time
import uuid
from itertools import combinations
import datetime as dt
from dataclasses import replace
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field

from game_platform import live_updates, messenger_feed as feed, messenger_inbox as previews, portal_analytics
from game_platform import tournament
from game_platform.cosmetics import public_appearance
from game_platform.models import UserNotification
from game_platform.push import PushMessage, private_chat_alert
from game_platform.query_store import key, retry_transaction
from game_platform.schemas import CurrentMatchOut


class Conversation(BaseModel):
    members: list[str] = Field(default_factory=list, max_length=7)
    member_codes: list[str] = Field(default_factory=list, max_length=7)
    title: str = Field(default="", max_length=80)


class ChatConsent(BaseModel):
    peer: str = Field(min_length=1, max_length=128)
    allowed: bool


class GroupName(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    expected_title: str | None = Field(default=None, max_length=80)


class Message(BaseModel):
    nonce: uuid.UUID
    kind: Literal["text", "match", "audio", "video"] = "text"
    text: str = Field(default="", max_length=2000)


class Receipt(BaseModel):
    room: str = Field(max_length=128)
    sender: str = Field(max_length=128)
    id: uuid.UUID


class Acknowledgement(BaseModel):
    state: Literal["delivered", "read"]
    messages: list[Receipt] = Field(max_length=100)


class PushAcknowledgement(Receipt):
    recipient: str = Field(max_length=128)
    proof: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")


class PresenceQuery(BaseModel):
    players: list[Annotated[str, Field(max_length=128)]] = Field(max_length=100)
    match_id: str | None = Field(default=None, max_length=128)


class GuestBlock(BaseModel):
    enabled: bool


def message_ref(store, room, sender, nonce):
    return store.ref("messenger_receipts", json.dumps([room, sender, str(nonce)]))


def clear_notification_badges(store, caller, entries):
    """Clear just the alerts in the inbox snapshot, without sending read receipts."""
    from game_platform.messenger_calls import clear_missed, invitation_ref

    messages, calls = [], []
    for entry in entries:
        if entry.read_at is not None:
            continue
        fields = parse_qs(urlsplit(entry.url).fragment)
        if not all(key in fields for key in ("chat", "sender", "message")):
            continue
        room, sender, nonce = (fields[key][0] for key in ("chat", "sender", "message"))
        if entry.event in ("audio", "video"):
            calls.append(invitation_ref(store, room, nonce))
        else:
            messages.append((message_ref(store, room, sender, nonce), room, nonce))

    if not messages and not calls:
        return
    # One bounded batch for the private inbox, including grouped messages.
    store._get_all([ref for ref, _, _ in messages] + calls)
    now = time.time()
    for ref in calls:
        clear_missed(store, ref, store.raw_get(ref), caller, now)
    for ref, room, nonce in messages:
        receipt = store.raw_get(ref)
        if (not receipt or caller not in receipt.get("recipients", ())
                or caller in receipt.get("read_by", ()) or caller in receipt.get("cleared_by", ())):
            continue
        previews.read(store, caller, room, nonce, receipt.get("counts_unread", False))
        store.raw_put(ref, dict(receipt, cleared_by=[*receipt.get("cleared_by", ()), caller]))


def acknowledge(store, caller, room, sender, nonce, state, *, proof=None):
    ref = message_ref(store, room, sender, nonce)
    receipt = store.raw_get(ref)
    if not receipt:
        return
    recipients = receipt.get("recipients", ())
    if caller not in recipients:
        # A signed, accountless push receipt remains tied to its original
        # recipient. Only an authenticated account can use its merge history.
        user = store.get_user(caller) if proof is None else None
        caller = next((uid for uid in recipients if user and uid in user.replaced_user_ids), None)
        if caller is None:
            return
    if proof is not None and not secrets.compare_digest(
            receipt.get("push_proofs", {}).get(caller, ""), hashlib.sha256(proof.encode()).hexdigest()):
        return
    if state == "read" and caller not in receipt.get("read_by", ()):
        if caller not in receipt.get("cleared_by", ()):
            previews.read(store, caller, room, str(nonce), receipt.get("counts_unread", False))
        receipt = dict(receipt, read_by=[*receipt.get("read_by", ()), caller])
        store.raw_put(ref, receipt)
    if receipt.get("state") in ("read", state):
        return
    stream = f"thread/{sender}/{room}"
    head = feed.ref(store, stream)
    page = store.raw_get(head)
    if not page:
        return
    target = head if page["page"] == receipt["page"] else feed.ref(store, stream, receipt["page"])
    if target != head:
        page = store.raw_get(target)
    if not page:
        return
    rows = [dict(row, status=state) if row["id"] == str(nonce) and row["sender"] == sender else row for row in page["items"]]
    store.raw_put(target, dict(page, items=rows))
    store.raw_put(ref, dict(receipt, state=state))
    previews.sender_status(store, sender, room, str(nonce), state)
    feed.append(store, f"status/{sender}/{room}", {"id": str(nonce), "status": state})


class CachedMatches(BaseModel):
    versions: dict[str, dt.datetime | None] = Field(max_length=50)


class Contacts(BaseModel):
    identifiers: list[str] = Field(max_length=100)


class AddressBookContact(BaseModel):
    name: str = Field(max_length=2000)
    identifiers: list[Annotated[str, Field(min_length=1, max_length=254)]] = Field(min_length=1, max_length=1000)


class AddressBookImport(BaseModel):
    contacts: list[AddressBookContact] = Field(min_length=1, max_length=25)


def contact_matches(platform, owner, identifiers):
    found = {}
    for value in set(identifiers):
        value = value.strip().lower()
        if len(value) > 254:
            continue
        user = platform._find_by_linked_account("email" if "@" in value else "phone", value)
        if not user and "@" in value and getattr(platform._store, "scalable", False):
            ref = platform._store.ref("messenger_discovery", "email/" + value)
            verified = platform._store.raw_get(ref)
            if verified:
                user = platform._opponent_account(verified["owner"])
                if user and not any(a.kind == "google" and a.identifier == verified["subject"] for a in user.linked_accounts):
                    user = None
        if (user and not user.deletion_started_at and user.id != owner.id
                and (owner.is_tester or not user.is_tester) and not owner.has_block_with(user)):
            found[value] = {"id": user.id, "name": user.display_name, "identifier": value, **public_appearance(user)}
    return list(found.values())


def contact_receipt(store, owner_id, peer_id):
    return store.ref("contact_notices", json.dumps([owner_id, peer_id]))


def contact_key(owner_id, identifier):
    # Compare a current verified login without copying the address into the receipt.
    return key(json.dumps([owner_id, identifier.strip().lower()]))


def check_address_book_page(platform, caller_id, after):
    store = ensure_store(platform)
    with platform._lock:
        owner = platform._require_user(caller_id)
        docs = store._query("address_book", [("owner", "==", owner.id)], after=after, limit=26)
        contacts = [{key: doc.to_dict()[key] for key in ("name", "identifiers")} for doc in docs[:25]]
        hits = contact_matches(platform, owner, (i for row in contacts for i in row["identifiers"]))
        notifications = []
        matched = {}
        for hit in hits:
            matched.setdefault(hit["id"], set()).add(contact_key(owner.id, hit["identifier"]))
        for friend in {hit["id"]: hit for hit in hits}.values():
            receipt = contact_receipt(store, owner.id, friend["id"])
            previous = store.raw_get(receipt)
            # A contact can match several logins across separate pages. The
            # existing clear-contacts path deletes these records with the book.
            keys = matched[friend["id"]] | set((previous or {}).get("matches", ()))
            updated = {"owner": owner.id, "matches": sorted(keys)}
            if previous != updated:
                store.raw_put(receipt, updated)
            if previous:
                continue
            notifications.append(UserNotification(
                id=platform._new_notification_id(), event="contact_on_buildplay",
                title="A contact is on BuildPlay", body=friend["name"],
                url="/portal#friend=" + friend["id"], created_at=platform._clock(),
            ))
        if notifications:
            store.put_user(replace(owner, notifications=(*notifications, *owner.notifications)[:100]))
        return {"contacts": contacts, "matches": hits, "next": docs[24].id if len(docs) > 25 else None}


def update_google_contact(platform, uid, subject, email):
    store = platform._store
    email = email.strip().lower()
    with platform._lock:
        subject_ref = store.ref("messenger_discovery", "subject/" + subject)
        previous = store.raw_get(subject_ref) or {}
        if previous.get("email") == email and previous.get("owner") == uid:
            return
        if previous.get("email"):
            old_ref = store.ref("messenger_discovery", "email/" + previous["email"])
            if (store.raw_get(old_ref) or {}).get("subject") == subject:
                store.raw_put(old_ref, None)
        store.raw_put(subject_ref, {"owner": uid, "email": email} if email else None)
        if email:
            store.raw_put(store.ref("messenger_discovery", "email/" + email), {"owner": uid, "subject": subject})


def room_access(platform, caller, room_id):
    store = platform._store
    stored = store.raw_get(store.ref("messenger_rooms", room_id))
    if not stored:
        raise HTTPException(404, "Conversation unavailable")
    if stored.get("prize"):
        recipient_id = next((uid for uid in stored["members"] if uid != tournament.PRIZE_SENDER), None)
        recipient = platform._opponent_account(recipient_id) if recipient_id else None
        if recipient is None or recipient.id != caller:
            raise HTTPException(404, "Conversation unavailable")
        if recipient.id == recipient_id:
            return feed.public_room(stored), stored, []
        room = dict(stored, members={
            recipient.id: recipient.display_name,
            tournament.PRIZE_SENDER: stored["members"][tournament.PRIZE_SENDER],
        })
        return feed.public_room(room), stored, [recipient_id]
    members = {}
    former = []
    for uid, name in stored["members"].items():
        user = platform._opponent_account(uid)
        if user is None:
            continue
        if user.id == uid or user.id not in members:
            members[user.id] = name if user.id == uid else user.display_name
        if user.id == caller and uid != caller:
            former.append(uid)
    if caller not in members:
        raise HTTPException(404, "Conversation unavailable")
    return feed.public_room(dict(stored, members=members)), stored, former


def room_for(platform, caller, room_id):
    room, _, _ = room_access(platform, caller, room_id)
    return room


def room_history(store, caller, room_id, stored, former, *, after=None, before=None, include_latest_match=False):
    stream = f"thread/{caller}/{room_id}"
    archived = [f"thread/{uid}/{room_id}" for uid in former if caller not in stored["members"]]
    return feed.read_with_history(store, stream, archived, after, before, include_latest_match=include_latest_match)


def ensure_store(platform):
    if not getattr(platform._store, "scalable", False):
        raise HTTPException(503, "Messaging requires query storage")
    return platform._store


def participants(platform, room):
    return [user for uid in room["members"] if (user := platform._opponent_account(uid)) is not None]


def verified_contact_values(store, peer):
    for link in peer.linked_accounts:
        if link.kind in ("email", "phone"):
            value = link.identifier
        elif link.kind == "google":
            # Only the verified Google discovery email is eligible. A profile
            # email may be unverified or may have changed since the import.
            verified = store.raw_get(store.ref("messenger_discovery", "subject/" + link.identifier))
            value = verified and verified.get("email")
        else:
            continue
        if value:
            yield value.strip().lower()


def upgrade_contact_receipt(platform, owner, peer, receipt, values):
    # Old notices recorded only the owner. Recheck the saved book against
    # current logins without requiring either person to import again.
    store = platform._store
    docs = store._query("address_book", [("owner", "==", owner.id)], limit=26,
                        after=receipt.get("after"))
    candidates = set(values).intersection(
        value for doc in docs[:25] for value in doc.to_dict()["identifiers"]
    )
    matches = [contact_key(owner.id, hit["identifier"])
               for hit in contact_matches(platform, owner, candidates) if hit["id"] == peer.id]
    updated = {"owner": owner.id}
    if not matches and len(docs) > 25:
        updated["after"] = docs[24].id
    else:
        updated["matches"] = sorted(matches)
    store.raw_put(contact_receipt(store, owner.id, peer.id), updated)
    return updated


def restricted_pairs(platform, users):
    """Only random pairs without a verified match in either saved book need consent."""
    pairs = [(a, b) for a, b in combinations(users, 2) if a.has_random_history(b)]
    directions = [(owner, peer) for a, b in pairs for owner, peer in ((a, b), (b, a))
                  if not owner.has_block_with(peer) and any(
                      link.kind in ("phone", "email", "google") for link in peer.linked_accounts)]
    if not directions:
        return pairs
    store = ensure_store(platform)
    # One batch for the room. Upgrade at most one old page per poll.
    connected = set()
    with store.atomic():
        receipts = store._get_all([contact_receipt(store, a.id, b.id) for a, b in directions])
        upgraded = False
        for (owner, peer), receipt in zip(directions, receipts):
            pair = frozenset((owner.id, peer.id))
            if pair in connected or not receipt or receipt["owner"] != owner.id:
                continue
            values = list(verified_contact_values(store, peer))
            if "matches" not in receipt and not upgraded:
                receipt = upgrade_contact_receipt(platform, owner, peer, receipt, values)
                upgraded = True
            if any(contact_key(owner.id, value) in receipt.get("matches", ()) for value in values):
                connected.add(pair)
    return [(a, b) for a, b in pairs if frozenset((a.id, b.id)) not in connected]


def chat_allowed(pairs):
    return all(a.has_mutual_chat_consent(b) for a, b in pairs)


def require_chat(platform, users):
    if not chat_allowed(restricted_pairs(platform, users)):
        raise HTTPException(403, "Conversation unavailable")


def chat_permissions(platform, room, caller):
    users = participants(platform, room)
    viewer = next((user for user in users if user.id == caller), None)
    if not viewer:
        raise HTTPException(403, "Conversation unavailable")
    pairs = restricted_pairs(platform, users)
    # Only disclose the caller's own choices, never another pair's choices.
    peers = {}
    for a, b in pairs:
        if caller in (a.id, b.id):
            peer = b if a.id == caller else a
            peers[peer.id] = peer.id in viewer.chat_consent_ids
    result = {"allowed": chat_allowed(pairs), "peers": peers}
    blocked = sorted(user.id for user in users if viewer.has_individual_block(user))
    if blocked:
        result["blocked_by_you"] = blocked
    return result


def thread(platform, members, title=""):
    store = platform._store
    ids = sorted(set(members))
    room_id = hashlib.sha256(json.dumps(ids).encode()).hexdigest()
    ref = store.ref("messenger_rooms", room_id)
    room = store.raw_get(ref)
    if room:
        return feed.public_room(room)
    users = [platform._resolve_replaced(platform._require_user(i)) for i in ids]
    if title:
        require_chat(platform, users)
    room = {"id": room_id, "title": title, "members": {u.id: u.display_name for u in users}}
    store.raw_put(ref, room)
    return room


def deliver(platform, room, sender, kind, text, nonce, *, notify=True, attachment=None, match=None, match_event="invited", preset_reaction=False):
    store = platform._store
    previous = message_ref(store, room["id"], sender, nonce)
    if store.raw_get(previous):
        return
    users = [u for i in room["members"] if (u := platform._store.get_user(i)) and not u.deletion_started_at]
    author = next(u for u in users if u.id == sender)
    if len(users) == 2 and any(author.has_block_with(u) for u in users):
        raise HTTPException(403, "Conversation unavailable")
    # Only server-generated match cards and validated in-match reactions
    # can pass while consent is pending. Client-supplied text never can.
    if match is None and not preset_reaction:
        require_chat(platform, [platform._resolve_replaced(u) for u in users])
    event = {"id": str(nonce), "room": room, "sender": sender, "kind": kind, "text": text}
    if match is not None:
        game = store.get_game_version_without_code(match.game_id, match.game_version)
        event.update(match_event=match_event, match_id=match.id)
        if game is not None:
            event["game_name"] = game.name
    if attachment:
        event["attachment"] = attachment
    push_proofs = {}
    recipients = []
    sender_page = None
    pushes = []
    counts_unread = notify and kind not in ("audio", "video")
    for user in users:
        if author.has_block_with(user):
            continue
        preview = previews.incoming(store, user.id, room["id"], sender, nonce, counts_unread and user.id != sender)
        feed.append(store, f"inbox/{user.id}", event)
        page = feed.append(
            store, f"thread/{user.id}/{room['id']}", event,
            preceding_streams=(f"thread/{uid}/{room['id']}" for uid in user.replaced_user_ids),
        )
        if user.id == sender:
            sender_page = page
            continue
        recipients.append(user.id)
        if not notify or preview["muted"]:
            continue
        title = author.display_name[:80]
        if len(room["members"]) > 2:
            title += " · " + (room["title"] or "Group chat")
        body = text[:180] + ("…" if len(text) > 180 else "") if kind == "text" else {"audio": "Incoming audio call · Tap to respond", "video": "Incoming video call · Tap to respond", "match": "Game invitation",
                    "photo": "Photo", "movie": "Video", "file": "File attachment"}[kind]
        entry = UserNotification(id=platform._new_notification_id(), event=kind, title=title,
                                 body=body, url=f"/portal#chat={room['id']}&sender={sender}&message={nonce}", created_at=platform._clock())
        if kind in ("audio", "video"):
            entry = replace(entry, url=entry.url + "&call=" + kind)
        store.put_user(replace(user, notifications=(entry, *user.notifications)[:100]))
        if user.notifications_enabled:
            subscriptions = store.list_push_subscriptions(user_id=user.id)
            # A closed browser can confirm display without loading an account.
            proof = ""
            if any(sub.delivery != "expo" for sub in subscriptions):
                proof = secrets.token_urlsafe(32)
                push_proofs[user.id] = hashlib.sha256(proof.encode()).hexdigest()
            # Keep the signed-in inbox intact. Redact before writing to the outbox.
            push_title, push_body = (entry.title, entry.body) if user.message_previews_enabled else private_chat_alert(user, kind)
            pushes.extend(PushMessage(subscription=sub, title=push_title, body=push_body,
                          url=entry.url, tag=f"chat-{entry.id}", notification_id=entry.id,
                          delivery_proof=proof if sub.delivery != "expo" else "")
                          for sub in subscriptions)
    store.raw_put(previous, {"sent": True, "owner": sender, "page": sender_page, "recipients": recipients, "push_proofs": push_proofs, "counts_unread": counts_unread})
    if kind in ("audio", "video"):
        from game_platform.messenger_calls import invitation_ref
        ref = invitation_ref(store, room["id"], str(nonce))
        store.raw_put(ref, {"sender": sender, "owner": sender, "expires": int(time.time()) + 180,
                            "recipients": recipients, "answered_by": [], "pending_for": recipients})
    if notify:
        portal_analytics.after_commit(store, kind if kind in ("audio", "video") else "chat")
    if pushes:
        from game_platform.scaling_service import OutboxNotifier
        if isinstance(platform._push_notifier, OutboxNotifier):
            platform._push_notifier.enqueue(pushes)
        else:
            store._local.uow["after"].append(lambda: platform._push_notifier.enqueue(pushes))


def record_roster_match(platform, match, sender, event):
    if (not getattr(platform._store, "scalable", False) or not match.invite_code
            or not 2 <= len(match.active_human_user_ids) <= 8):
        return
    users = [platform._opponent_account(i) for i in match.active_human_user_ids]
    if any(u is None for u in users):
        return
    ids = {u.id for u in users}
    if len(ids) < 2 or sender not in ids or any(u.has_block_with(other) for u in users for other in users):
        return
    room = thread(platform, ids)
    nonce = uuid.uuid5(uuid.NAMESPACE_URL, f"buildplay/match/{match.id}/{room['id']}")
    deliver(platform, room, sender, "match", match.invite_code, nonce, notify=False, match=match, match_event=event)


def player_activity(platform, caller_id, user_id):
    store = platform._store

    def read():
        viewer = platform._opponent_account(caller_id)
        player = platform._opponent_account(user_id)
        if not viewer or not player:
            return None, None, None
        blocked = viewer.has_individual_block(player)
        if viewer.has_block_with(player):
            return None, None, blocked
        row = store.raw_get(store.ref("messenger_discovery", "presence/" + player.id))
        if not row or row["seen"] <= int(time.time()) - portal_analytics.LIVE_SECONDS:
            return False, None, blocked
        match_id = row.get("match_id")
        match = store.get_match(match_id) if match_id else None
        if (not match or match.status != "ongoing"
                or not platform.can_access_club_match(match, viewer.id)
                or not set(match.active_human_user_ids).intersection((player.id, *player.replaced_user_ids))):
            return True, None, blocked
        game = store.get_game_version_without_code(match.game_id, match.game_version)
        current = CurrentMatchOut(id=match.id, game_name=game.name) if game else None
        return True, current, blocked

    return retry_transaction(store, read)


def install(app):
    from game_platform.api import CallerId, Platform

    @app.post("/messenger/presence")
    def presence(body: PresenceQuery, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        ids = list(dict.fromkeys([caller_id, *body.players]))
        refs = [store.ref("messenger_discovery", "presence/" + uid) for uid in ids]

        def heartbeat():
            now = int(time.time())
            rows = store._get_all(refs)
            live = [uid for uid, row in zip(ids[1:], rows[1:])
                    if row and row["seen"] > now - portal_analytics.LIVE_SECONDS]
            online = [caller_id]
            if live:
                store._get_all([store.ref("users", uid) for uid in [caller_id, *live]])
                viewer = platform._opponent_account(caller_id)
                if viewer:
                    for uid in live:
                        player = platform._opponent_account(uid)
                        if player and player.id == uid and not viewer.has_block_with(player):
                            online.append(uid)

            previous = rows[0] or {}
            seen = previous.get("seen", 0)
            match_id = body.match_id
            if seen <= now - 20 or match_id != previous.get("match_id"):
                entry = {"owner": caller_id, "seen": now}
                if match_id:
                    entry["match_id"] = match_id
                store.raw_put(refs[0], entry)
                if seen <= now - portal_analytics.LIVE_SECONDS or match_id != previous.get("match_id"):
                    watchers = store.live_updates.presence_viewers(caller_id)
                    if watchers:
                        # Check blocks at delivery, including changes since the last heartbeat.
                        store._get_all([store.ref("users", uid) for uid in [caller_id, *watchers]])
                        player = platform._opponent_account(caller_id)
                        for uid in watchers:
                            viewer = platform._opponent_account(uid)
                            if player and viewer and viewer.id == uid and not viewer.has_block_with(player):
                                live_updates.changed(store, ("user", uid), "presence")
                seen = now
            portal_analytics.after_commit(store, "live", seen=seen)
            return {"online": online}

        result = retry_transaction(store, heartbeat)
        store.live_updates.watch_presence(caller_id, ids[1:])
        return result

    @app.post("/messenger/push-delivered")
    def push_delivered(body: PushAcknowledgement, platform: Platform):
        store = ensure_store(platform)
        with platform._lock:
            acknowledge(store, body.recipient, body.room, body.sender, body.id, "delivered", proof=body.proof)
        return {"ok": True}

    @app.post("/messenger/acknowledge")
    def acknowledge_messages(body: Acknowledgement, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        def apply_receipts():
            for msg in body.messages:
                acknowledge(store, caller_id, msg.room, msg.sender, msg.id, body.state)

        retry_transaction(store, apply_receipts)
        return {"ok": True}

    @app.put("/messenger/rooms/{room_id}/mute")
    def mute_room(room_id: str, muted: bool, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        with platform._lock:
            room_for(platform, caller_id, room_id)
            state = previews.load(store, caller_id, room_id)
            if state["muted"] != muted:
                state["muted"] = muted
                previews.save(store, state)
            return previews.public(state)

    @app.put("/messenger/rooms/{room_id}/consent")
    def consent(room_id: str, body: ChatConsent, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)

        def update():
            room = room_for(platform, caller_id, room_id)
            user = platform._require_user(caller_id)
            target = next((u for u in participants(platform, room) if u.id == body.peer), None)
            if not target or not restricted_pairs(platform, (user, target)) or (body.allowed and user.has_block_with(target)):
                raise HTTPException(403, "Conversation unavailable")
            ids = user.chat_consent_ids - {target.id, *target.replaced_user_ids}
            if body.allowed:
                ids |= {target.id}
            if ids != user.chat_consent_ids:
                store.put_user(replace(user, chat_consent_ids=ids))
                for uid in (user.id, target.id):
                    live_updates.changed(store, ("user", uid), "chat")
            return chat_permissions(platform, room, caller_id)

        return retry_transaction(store, update)

    @app.get("/messenger/rooms/{room_id}/info")
    def room_info(room_id: str, platform: Platform, caller_id: CallerId):
        ensure_store(platform)
        return room_for(platform, caller_id, room_id)

    @app.get("/messenger/rooms/{room_id}/latest-match")
    def room_latest_match(room_id: str, platform: Platform, caller_id: CallerId, before: int | None = None):
        store = ensure_store(platform)
        room, stored, former = room_access(platform, caller_id, room_id)
        if len(room["members"]) <= 2:
            return {"match_id": None, "before": None}
        # The caller's thread only contains cards they were allowed to receive.
        # Older threads without the match pointer can be read one page at a time.
        page = room_history(store, caller_id, room_id, stored, former, before=before, include_latest_match=True)
        return {"match_id": page["latest_match"], "before": None if page["latest_match"] else page["older"]}

    @app.patch("/messenger/rooms/{room_id}/info")
    def rename_group(room_id: str, body: GroupName, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        title = body.title.strip()
        if not title:
            raise HTTPException(400, "Enter a group name")

        def rename():
            room, stored, _ = room_access(platform, caller_id, room_id)
            if len(room["members"]) < 3:
                raise HTTPException(400, "Only group chats can be renamed")
            require_chat(platform, participants(platform, room))
            if room.get("title") == title:
                return previews.public(previews.load(store, caller_id, room_id))
            if body.expected_title is not None and body.expected_title != (room.get("title") or ""):
                raise HTTPException(409, "The group name changed. Reopen conversation options and try again.")
            store.raw_put(store.ref("messenger_rooms", room_id), dict(stored, title=title))
            for member in room["members"]:
                if store.get_user(member):
                    previews.save(store, dict(previews.load(store, member, room_id), title=title))
            return previews.public(previews.load(store, caller_id, room_id))

        return retry_transaction(store, rename)

    @app.post("/messenger/rooms")
    def create_room(body: Conversation, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)

        def create_or_open():
            ids = {platform._resolve_replaced(platform._require_user(i)).id for i in body.members}
            for code in body.member_codes:
                ids.add(platform.friend_by_code(caller_id, code).id)
            ids.add(caller_id)
            if len(ids) > 8:
                raise HTTPException(400, "Choose up to seven other players")
            if len(ids) < 2:
                raise HTTPException(400, "Choose another player")
            owner = platform._require_user(caller_id)
            if any(owner.has_block_with(platform._require_user(uid)) for uid in ids - {caller_id}):
                raise HTTPException(403, "Conversation unavailable")
            return thread(platform, ids, body.title.strip() if len(ids) > 2 else "")

        return retry_transaction(store, create_or_open)

    @app.get("/messenger/inbox")
    def inbox(platform: Platform, caller_id: CallerId, after: int | None = None, before: int | None = None,
              summary_after: int | None = None, summary_rooms: str = ""):
        store = ensure_store(platform)
        if summary_after is None:
            return feed.read(store, f"inbox/{caller_id}", after, before)
        requested = summary_rooms.split(",") if summary_rooms else []
        if len(requested) > 24 or any(len(room) != 64 or not all(c in "0123456789abcdef" for c in room) for room in requested):
            raise HTTPException(400, "Invalid room selection")
        def read_page():
            page = feed.read(store, f"inbox/{caller_id}", after, before)
            page["summaries"] = previews.summaries(store, caller_id, page, summary_after, requested)
            return page

        return retry_transaction(store, read_page)

    @app.get("/messenger/rooms/{room_id}")
    def messages(room_id: str, platform: Platform, caller_id: CallerId, response: Response,
                 after: int | None = None, before: int | None = None, status_after: int | None = None):
        store = ensure_store(platform)
        room, stored, former = room_access(platform, caller_id, room_id)
        receipts = None
        if before is None and (after is None or status_after is not None):
            receipts = feed.read(store, f"status/{caller_id}/{room_id}", status_after)
        page = room_history(store, caller_id, room_id, stored, former, after=after, before=before)
        if stored.get("prize"):
            response.headers["Cache-Control"] = "private, no-store"
            if page["items"]:
                code, amount = tournament.reveal(platform, stored["prize"], caller_id)
                claim_url = f"https://www.amazon.com/g/{tournament.canonical_claim_code(code)}?t=SvL"
                message = f"You won a ${amount} Amazon.com Gift Card. Claim code: {code}\nRedeem on Amazon: {claim_url}"
                page["items"] = [dict(item, text=message)
                                 if item["sender"] == tournament.PRIZE_SENDER else item
                                 for item in page["items"]]
        if receipts is not None:
            page["receipts"] = receipts
        if before is None:
            page["communication"] = ({"allowed": False, "peers": {}}
                                     if stored.get("prize") else chat_permissions(platform, room, caller_id))
        if status_after is None:
            page["room"] = room
        return page

    @app.post("/messenger/rooms/{room_id}")
    def send(room_id: str, body: Message, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)

        def send_once():
            room = room_for(platform, caller_id, room_id)
            if room.get("prize"):
                raise HTTPException(403, "This conversation is read only")
            text = body.text.strip()
            if body.kind == "text" and not text:
                raise HTTPException(400, "Write a message")
            match = None
            if body.kind == "match":
                match = platform._get_match(text)
                if match.effective_match_kind != "multiplayer" or caller_id not in {match.owner_user_id, *match.human_user_ids}:
                    raise HTTPException(403, "Choose one of your multiplayer matches")
                match = platform._ensure_match_invite(match)
                text = match.invite_code
            deliver(platform, room, caller_id, body.kind, text, body.nonce, match=match)

        retry_transaction(store, send_once)
        return {"sent": True}

    @app.get("/messenger/people")
    def people(platform: Platform, caller_id: CallerId):
        platform._backfill_previous_opponents(caller_id)
        user = platform._require_user(caller_id)
        people = {}
        for uid in user.blocked_user_ids | user.previous_opponent_ids | user.friend_ids:
            person = platform._opponent_account(uid)
            if (not person or (person.is_tester and not user.is_tester)
                    or person.id == caller_id or person.id in people):
                continue
            aliases = {person.id, *person.replaced_user_ids}
            people[person.id] = {
                "id": person.id, "name": person.display_name, **public_appearance(person),
                "user_code": platform.ensure_user_code(person).user_code,
                "is_friend": bool(user.friend_ids & aliases), "blocked": user.has_individual_block(person),
            }
        return sorted(people.values(), key=lambda row: (not row["is_friend"], row["name"].casefold(), row["id"]))

    @app.get("/messenger/guest-block")
    def guest_block(platform: Platform, caller_id: CallerId):
        user = platform.get_user(caller_id)
        return {"enabled": user.block_guests, "offered": user.guest_block_prompt_seen}

    @app.put("/messenger/guest-block")
    def set_guest_block(body: GuestBlock, platform: Platform, caller_id: CallerId):
        with platform._lock:
            user = platform._require_user(caller_id)
            if user.block_guests != body.enabled:
                platform._store.put_user(replace(
                    user, block_guests=body.enabled,
                    guest_block_prompt_seen=user.guest_block_prompt_seen or body.enabled,
                ))
        return {"enabled": body.enabled}

    @app.put("/messenger/blocks/{user_id}")
    def block(user_id: str, platform: Platform, caller_id: CallerId, blocked: bool = True):
        def update():
            user = platform._require_user(caller_id)
            target = platform._resolve_replaced(platform._require_user(user_id))
            if target.id == caller_id:
                raise HTTPException(400, "Choose another player")
            aliases = {target.id, *target.replaced_user_ids}
            ids = user.blocked_user_ids - aliases
            if blocked:
                ids |= {target.id}
            offer = False
            if (blocked and user.blocked_user_ids.isdisjoint(aliases) and not target.linked_accounts
                    and not user.block_guests and not user.guest_block_prompt_seen):
                offer = any(
                    guest.id != target.id and not guest.linked_accounts
                    for uid in user.blocked_user_ids
                    if (guest := platform._opponent_account(uid)) is not None
                )
            if ids != user.blocked_user_ids:
                platform._store.put_user(replace(
                    user, blocked_user_ids=ids, chat_consent_ids=user.chat_consent_ids - aliases,
                    guest_block_prompt_seen=user.guest_block_prompt_seen or offer,
                ))
                store = platform._store
                for uid in (user.id, target.id):
                    live_updates.changed(store, ("user", uid), "chat")
            return {"blocked": blocked, "offer_guest_block": offer}

        if getattr(platform._store, "scalable", False):
            return retry_transaction(platform._store, update)
        with platform._lock:
            return update()

    @app.post("/messenger/contacts")
    def discover(body: Contacts, platform: Platform, caller_id: CallerId):
        return contact_matches(platform, platform._require_user(caller_id), body.identifiers)

    @app.put("/messenger/contacts")
    def save_contacts(body: AddressBookImport, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        with platform._lock:
            owner = platform._require_user(caller_id)
            for contact in body.contacts:
                identifiers = list(dict.fromkeys(i.strip().lower() for i in contact.identifiers if i.strip()))
                if identifiers:
                    identity = json.dumps([owner.id, contact.name, sorted(identifiers)])
                    store.raw_put(store.ref("address_book", identity),
                                  {"owner": owner.id, "name": contact.name, "identifiers": identifiers})
        return {"saved": True}

    @app.delete("/messenger/contacts")
    def delete_contacts(platform: Platform, caller_id: CallerId):
        # Bound each transaction. Retrying after a lost response is safe.
        store = ensure_store(platform)
        with platform._lock:
            owner = platform._require_user(caller_id)
            pages = [store._query(kind, [("owner", "==", owner.id)], limit=101)
                     for kind in ("address_book", "contact_notices")]
            for page in pages:
                for doc in page[:100]:
                    store.raw_put(doc.reference, None)
            return {"more": any(len(page) > 100 for page in pages)}

    @app.post("/messenger/contacts/refresh")
    def refresh_contacts(platform: Platform, caller_id: CallerId, after: str | None = None):
        if after is not None and (len(after) != 64 or any(c not in "0123456789abcdef" for c in after)):
            raise HTTPException(400, "Invalid contact cursor")
        return check_address_book_page(platform, caller_id, after)

    @app.post("/messenger/match-changes")
    def compare_cached(body: CachedMatches, platform: Platform, caller_id: CallerId):
        """Upgrade a pre-journal cache without fetching the account's full history."""
        from game_platform.api import _match_summary_out
        store = ensure_store(platform)
        items, removed = [], []
        with platform._lock:
            refs = [store.ref("matches", mid) for mid in body.versions]
            for mid, ref, raw in zip(body.versions, refs, store._get_all(refs)):
                if not raw or caller_id not in raw.get("visible_to", []):
                    removed.append(mid)
                    continue
                record = store._decode("matches", raw, ref, detail=False)
                if not record or not platform.can_access_club_match(record, caller_id):
                    removed.append(mid)
                elif record.updated_at != body.versions[mid]:
                    items.append(_match_summary_out(platform, record))
        return {"items": items, "removed": removed}

    @app.get("/messenger/match-changes")
    def changes(platform: Platform, caller_id: CallerId, after: int | None = None):
        from game_platform.api import _match_summary_out
        store = ensure_store(platform)
        result = feed.read(store, f"matches/{caller_id}", after)
        if after is None:
            return {"latest": result["latest"]}
        changes = {}
        for row in result["items"]:
            changes[row["id"]] = row["removed"]
        matches = []
        removed = []
        for mid, deleted in changes.items():
            record = None if deleted else store._get("matches", mid, detail=False)
            if (record and caller_id in {record.owner_user_id, *record.human_user_ids}
                    and caller_id not in record.hidden_for_user_ids and platform.can_access_club_match(record, caller_id)):
                matches.append(_match_summary_out(platform, record))
            else:
                removed.append(mid)
        return {"items": matches, "removed": removed, "more": result["more"],
                "cursor": result["items"][-1]["stamp"] if result["items"] else after}

    from game_platform.messenger_calls import install as install_calls
    install_calls(app)
    from game_platform.messenger_media import install as install_media
    install_media(app)
