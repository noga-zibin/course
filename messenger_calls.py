"""Ephemeral WebRTC rendezvous on the active API process."""
import base64
import hashlib
import hmac
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Literal, TypedDict

from fastapi import HTTPException
from pydantic import BaseModel, Field

from game_platform.resource_events import rejection


MAX_ACTIVE_CALLS = 128
MAX_CALLS_PER_USER = 3
MAX_SIGNAL_BYTES = 512 * 1024
MAX_TOTAL_SIGNAL_BYTES = 32 * 1024 * 1024
TURN_SECRET_PATH = Path("/etc/buildplay/turn-secret")


SignalKind = Literal["offer", "answer", "candidate"]


class _SignalEvent(TypedDict):
    seq: int
    peer: str
    kind: SignalKind
    data: str


class _PollResult(TypedDict):
    peers: list[str]
    events: list[_SignalEvent]


class _Peer(TypedDict):
    events: list[_SignalEvent]
    seq: int
    seen: float
    bytes: int


class Signal(BaseModel):
    peer: str = Field(max_length=128)
    kind: SignalKind
    data: str = Field(max_length=65536)


class CallGame(BaseModel):
    game_id: str
    nonce: uuid.UUID
    target_player_count: int | None = Field(default=None, ge=2)


class HistoryCall(BaseModel):
    room: str = Field(pattern=r"^[a-f0-9]{64}$")
    id: uuid.UUID


class CallHistory(BaseModel):
    calls: list[HistoryCall] = Field(max_length=24)
    mark_seen: bool = False


def invitation_ref(store, room_id, call_id):
    return store.ref("messenger_receipts", json.dumps([room_id, call_id]))


def missed(invite, now):
    return invite.get("ended") or invite["expires"] <= now


def clear_missed(store, ref, invite, caller, now):
    if invite and caller in invite.get("pending_for", ()) and missed(invite, now):
        store.raw_put(ref, dict(invite, pending_for=without_recipient(invite, caller)))


def missed_count(store, owner):
    # Only invitations still awaiting a response or review are indexed.
    # Timeouts need no scheduled write when the caller disconnects.
    now = time.time()
    total = 0
    after = None
    while True:
        rows = store._query("messenger_receipts", [("pending_for", "array_contains", owner)],
                            limit=100, after=after)
        for row in rows:
            invite = row.to_dict()
            if missed(invite, now):
                total += 1
        if len(rows) < 100 or total >= 100:
            return total
        after = rows[-1].id


def without_recipient(invite, caller):
    return [uid for uid in invite.get("pending_for", ()) if uid != caller]


def ice_servers():
    servers = [{"urls": ["stun:stun.l.google.com:19302"]}]
    try:
        secret = TURN_SECRET_PATH.read_bytes().strip()
    except FileNotFoundError:
        return servers
    # TURN over UDP or TCP can expose its username on the network. Use a
    # per-join random value to keep the player ID out of that exchange.
    username = f"{int(time.time()) + 3600}:{uuid.uuid4().hex}"
    credential = base64.b64encode(hmac.digest(secret, username.encode(), hashlib.sha1)).decode()
    return [*servers, {"urls": ["stun:buildplay.fun:3478"]}, {"urls": ["turn:buildplay.fun:3478?transport=udp", "turn:buildplay.fun:3478?transport=tcp"],
                       "username": username, "credential": credential}]


def install(app):
    from game_platform.api import Platform, CallerId, _match_out
    from game_platform.messenger import chat_allowed, deliver, ensure_store, restricted_pairs, room_for, thread
    from game_platform.query_store import retry_transaction
    from game_platform import live_updates

    def update_invitation(store, ref, invite):
        store.raw_put(ref, invite)
        for uid in (invite["sender"], *invite.get("recipients", [])):
            live_updates.changed(store, ("user", uid), "calls")

    lock = threading.RLock()
    calls: dict[tuple[str, str], dict[str, _Peer]] = {}

    def invitation_for(platform, room_id, call_id):
        store = platform._store
        ref = invitation_ref(store, room_id, call_id)
        return ref, store.raw_get(ref)

    def close_interval(invite, end_ms):
        start_ms = invite.get("connected_at_ms")
        if start_ms is None:
            return invite
        duration = invite.get("duration_ms", 0) + max(0, end_ms - start_ms)
        return dict(invite, duration_ms=duration, connected_at_ms=None)

    def finish_interval(platform, room_id, call_id, end_ms):
        store = platform._store

        def record():
            ref, invite = invitation_for(platform, room_id, call_id)
            if invite and invite.get("connected_at_ms") is not None:
                update_invitation(store, ref, close_interval(invite, end_ms))

        retry_transaction(store, record)

    def expire_peers(platform, key: tuple[str, str], now: float) -> None:
        peers = calls.get(key, {})
        expired = sorted((peer["seen"], member) for member, peer in peers.items() if peer["seen"] < now - 45)
        for seen, member in expired:
            if len(peers) == 2:
                # With no hangup signal, count through the last heartbeat.
                finish_interval(platform, *key, int((time.time() - (now - seen)) * 1000))
            del peers[member]
        if not peers:
            calls.pop(key, None)

    def unavailable(platform, user, other):
        return user.has_block_with(other) or not chat_allowed(restricted_pairs(platform, (user, other)))

    def accept(platform, room_id, call_id, caller, members):
        store = platform._store

        def record():
            ref, invite = invitation_for(platform, room_id, call_id)
            if (not invite or invite.get("ended") or caller in invite.get("declined", ())
                    or invite["expires"] < time.time() and not members):
                raise HTTPException(410, "Call ended")
            user = platform._require_user(caller)
            participants = members | {invite["sender"]}
            if any(unavailable(platform, user, platform._resolve_replaced(platform._require_user(i))) for i in participants):
                raise HTTPException(403, "Call unavailable")
            if "answered_by" in invite:
                update = {}
                if caller in invite["recipients"] and caller not in invite["answered_by"]:
                    update["answered_by"] = [*invite["answered_by"], caller]
                    update["pending_for"] = without_recipient(invite, caller)
                if len(members) == 1 and caller not in members:
                    update["connected_at_ms"] = time.time_ns() // 1_000_000
                if update:
                    update_invitation(store, ref, dict(invite, **update))

        retry_transaction(store, record)

    def active(
        platform: Platform, room_id: str, call_id: str, caller: str, join: bool = False,
    ) -> dict[str, _Peer]:
        room_for(platform, caller, room_id)
        now = time.monotonic()
        for key in list(calls):
            expire_peers(platform, key, now)
        key = (room_id, call_id)
        if join:
            if caller not in calls.get(key, {}) and (
                (key not in calls and len(calls) >= MAX_ACTIVE_CALLS)
                or sum(caller in peers for peers in calls.values()) >= MAX_CALLS_PER_USER
            ):
                rule = "active_calls" if key not in calls and len(calls) >= MAX_ACTIVE_CALLS else "account_calls"
                raise rejection(rule, 429, "Call capacity reached")
            accept(platform, room_id, call_id, caller, set(calls.get(key, {})))
            calls.setdefault(key, {}).setdefault(caller, {"events": [], "seq": 0, "seen": now, "bytes": 0})
        peers = calls.get(key, {})
        if caller not in peers:
            raise HTTPException(410, "Call ended")
        user = platform._require_user(caller)
        if any(unavailable(platform, user, platform._resolve_replaced(platform._require_user(i))) for i in peers):
            if len(peers) == 2:
                finish_interval(platform, *key, time.time_ns() // 1_000_000)
            del peers[caller]
            raise HTTPException(403, "Call ended")
        peers[caller]["seen"] = now
        return peers

    prefix = "/messenger/rooms/{room_id}/calls/{call_id}"

    @app.post("/messenger/call-history")
    def call_history(body: CallHistory, platform: Platform, caller_id: CallerId):
        store = ensure_store(platform)
        keys = [(entry.room, str(entry.id)) for entry in body.calls]
        refs = [invitation_ref(store, *key) for key in keys]
        now = time.time()

        def details(invite, connected):
            if not invite or "answered_by" not in invite:
                return {"outcome": "unknown"}
            outgoing = caller_id == invite["sender"]
            if not outgoing and caller_id not in invite["recipients"]:
                return {"outcome": "unknown"}
            answered = invite["answered_by"]
            accepted = bool(answered) if outgoing else caller_id in answered
            if accepted:
                return {"outcome": "answered", "duration_ms": invite.get("duration_ms"),
                        "connected": connected}
            if missed(invite, now) or caller_id in invite.get("declined", ()):
                return {"outcome": "unanswered", "duration_ms": 0}
            return {"outcome": "ringing"}

        with lock:
            for key in keys:
                expire_peers(platform, key, time.monotonic())
            connected = [len(calls.get(key, ())) >= 2 for key in keys]

        def history():
            results = []
            for ref, invite, active in zip(refs, store._get_all(refs), connected):
                result = details(invite, active)
                results.append(result)
                if body.mark_seen:
                    clear_missed(store, ref, invite, caller_id, now)
            return {"calls": results}

        return retry_transaction(store, history)

    @app.get(prefix + "/invitation")
    def invitation(room_id: str, call_id: str, platform: Platform, caller_id: CallerId):
        with lock:
            room = room_for(platform, caller_id, room_id)
            _, invite = invitation_for(platform, room_id, call_id)
            ringing = bool(invite and not invite.get("ended") and invite["expires"] > time.time()
                           and caller_id not in invite.get("declined", ())
                           and caller_id not in calls.get((room_id, call_id), {}))
            if ringing:
                ringing = not unavailable(platform, platform._require_user(caller_id), platform._require_user(invite["sender"]))
            return {"ringing": ringing, "members": room["members"]}

    @app.post(prefix + "/decline")
    def decline(room_id: str, call_id: str, platform: Platform, caller_id: CallerId):
        with lock:
            room = room_for(platform, caller_id, room_id)
            store = platform._store

            def mark_declined():
                ref, invite = invitation_for(platform, room_id, call_id)
                if not invite or caller_id == invite["sender"]:
                    raise HTTPException(404, "Call unavailable")
                declined = set(invite.get("declined", ())) | {caller_id}
                ended = set(room["members"]) <= declined | {invite["sender"]}
                if ended:
                    invite = close_interval(invite, time.time_ns() // 1_000_000)
                update_invitation(store, ref, dict(invite, declined=sorted(declined), ended=ended or invite.get("ended", False),
                                        pending_for=without_recipient(invite, caller_id)))
                return ended

            if retry_transaction(store, mark_declined):
                calls.pop((room_id, call_id), None)
            return {"declined": True}

    @app.post(prefix + "/join")
    def join(room_id: str, call_id: str, platform: Platform, caller_id: CallerId):
        with lock:
            peers = active(platform, room_id, call_id, caller_id, True)
            return {"peers": list(peers), "iceServers": ice_servers()}

    @app.post(prefix + "/matches")
    def play(room_id: str, call_id: str, body: CallGame, platform: Platform, caller_id: CallerId):
        with lock:
            players = list(active(platform, room_id, call_id, caller_id))
        store = platform._store
        match_id = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([room_id, call_id, caller_id, str(body.nonce)])))

        def create():
            previous = store.get_match(match_id)
            if previous:
                if previous.owner_user_id != caller_id or previous.game_id != body.game_id:
                    raise HTTPException(409, "Game request already used")
                return previous
            if len(players) < 2:
                raise HTTPException(409, "Wait for another player to join the call")
            users = []
            for user_id in players:
                user = platform._opponent_account(user_id)
                if user is None or user.id != user_id:
                    raise HTTPException(403, "Call unavailable")
                users.append(user)
            if any(user.has_block_with(other) for user in users for other in users):
                raise HTTPException(403, "Call unavailable")
            counts = platform._get_live_game(body.game_id).rules.allowed_player_counts
            target = body.target_player_count or min((n for n in counts if n >= len(players)), default=0)
            if target < len(players):
                raise HTTPException(409, "Choose a game with enough seats for everyone on the call")
            match = platform.create_match(caller_id=caller_id, game_id=body.game_id,
                                          client_match_id=match_id, target_player_count=target)
            for uid in players:
                if uid != caller_id:
                    match = platform._join(match, caller_id=uid, added_by_owner=True)
            deliver(platform, thread(platform, players), caller_id, "match", match.invite_code, body.nonce, match=match)
            return match

        match = retry_transaction(store, create)
        return _match_out(platform, match, caller_id=caller_id)

    @app.get(prefix)
    def poll(room_id: str, call_id: str, platform: Platform, caller_id: CallerId, after: int = 0):
        with lock:
            peers = active(platform, room_id, call_id, caller_id)
            mine = peers[caller_id]
            mine["events"] = [e for e in mine["events"] if e["seq"] > after]
            mine["bytes"] = sum(len(event["data"].encode()) for event in mine["events"])
            page: _PollResult = {"peers": list(peers), "events": mine["events"]}
            return page

    @app.post(prefix)
    def signal(room_id: str, call_id: str, body: Signal, platform: Platform, caller_id: CallerId):
        with lock:
            peers = active(platform, room_id, call_id, caller_id)
            peer = peers.get(body.peer)
            if not peer or body.peer == caller_id:
                raise HTTPException(409, "Participant left")
            size = len(body.data.encode())
            if (len(peer["events"]) >= 160 or peer["bytes"] + size > MAX_SIGNAL_BYTES
                    or sum(p["bytes"] for call in calls.values() for p in call.values()) + size > MAX_TOTAL_SIGNAL_BYTES):
                rule = ("signal_count" if len(peer["events"]) >= 160 else
                        "signal_peer_bytes" if peer["bytes"] + size > MAX_SIGNAL_BYTES else "signal_total_bytes")
                raise rejection(rule, 429, "Too many pending signals")
            peer["bytes"] += size
            peer["seq"] += 1
            peer["events"].append({"seq": peer["seq"], "peer": caller_id, "kind": body.kind, "data": body.data})
        return {"sent": True}

    @app.delete(prefix)
    def leave(room_id: str, call_id: str, platform: Platform, caller_id: CallerId):
        with lock:
            room_for(platform, caller_id, room_id)
            key = (room_id, call_id)
            expire_peers(platform, key, time.monotonic())
            peers = calls.get(key, {})
            if len(peers) == 2 and caller_id in peers:
                finish_interval(platform, *key, time.time_ns() // 1_000_000)
            if set(peers) <= {caller_id}:
                store = platform._store

                def mark_ended():
                    ref, invite = invitation_for(platform, room_id, call_id)
                    if invite and caller_id == invite["sender"] and not invite.get("ended"):
                        update_invitation(store, ref, dict(invite, ended=True))

                retry_transaction(store, mark_ended)
            peers.pop(caller_id, None)
            if not peers:
                calls.pop(key, None)
        return {"left": True}
