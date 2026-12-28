"""Process-local wakeups. The HTTP API remains authoritative for every view."""
import asyncio
import contextlib
import secrets
import threading
import time
from collections import OrderedDict, defaultdict

from fastapi import HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field


class Subscription(BaseModel):
    match_id: str | None = Field(None, min_length=1, max_length=256)


class LiveUpdates:
    def __init__(self):
        self.lock = threading.Lock()
        self.tickets = OrderedDict()
        self.listeners = defaultdict(set)
        self.connections = 0
        self.watching = {}
        self.watchers = defaultdict(set)

    def _forget(self, viewer, player):
        self.watchers[player].discard(viewer)
        if not self.watchers[player]:
            del self.watchers[player]

    def watch_presence(self, viewer, players):
        # One bounded working set across all of a user's open tabs. Only the
        # normal presence API can add watchers and resolve who's online.
        with self.lock:
            if ("user", viewer) not in self.listeners:
                return
            watched = self.watching.setdefault(viewer, OrderedDict())
            for player in players:
                watched[player] = time.monotonic()
                watched.move_to_end(player)
                self.watchers[player].add(viewer)
                if len(watched) > 200:
                    self._forget(viewer, watched.popitem(last=False)[0])

    def presence_viewers(self, player):
        with self.lock:
            cutoff = time.monotonic() - 40
            return [uid for uid in self.watchers.get(player, ())
                    if self.watching[uid][player] > cutoff][:100]

    def issue(self, topics):
        # The authenticated HTTP request establishes the entire scope. Never
        # put credentials in a URL, or accept an account ID from a socket.
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = time.monotonic()
            while self.tickets and (len(self.tickets) >= 4096 or next(iter(self.tickets.values()))[0] <= now):
                self.tickets.popitem(last=False)
            self.tickets[token] = now + 30, topics
        return token

    def publish(self, changes):
        with self.lock:
            for topic, event in changes:
                for notify in self.listeners.get(topic, ()):
                    notify(event)

    async def connect(self, socket: WebSocket):
        with self.lock:
            full = self.connections >= 8192
            if not full:
                self.connections += 1
        if full:
            await socket.close()
            return
        try:
            await socket.accept()
            message = await asyncio.wait_for(socket.receive(), 5)
            token = message.get("text", "")
            with self.lock:
                expires, topics = self.tickets.pop(token, (0, ()))
            if not topics or expires <= time.monotonic():
                await socket.close(code=1008)
                return
            await self._serve(socket, topics)
        except (WebSocketDisconnect, OSError):
            pass
        except asyncio.TimeoutError:
            await socket.close(code=1008)
        finally:
            with self.lock:
                self.connections -= 1

    async def _serve(self, socket, topics):
        loop = asyncio.get_running_loop()
        wake = asyncio.Event()
        pending = set()

        def notify(event):
            # Called with the hub lock held, often from the worker thread.
            # One outstanding wakeup even for a slow or suspended client.
            if not pending:
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(wake.set)
            pending.add(event)

        with self.lock:
            for topic in topics:
                self.listeners[topic].add(notify)
        receiver = asyncio.create_task(socket.receive())
        try:
            await socket.send_text("ready")
            # Reauthenticate periodically. No inbound commands after the ticket.
            until = loop.time() + 1800
            receiver.add_done_callback(lambda _: wake.set())
            while loop.time() < until:
                try:
                    await asyncio.wait_for(wake.wait(), 5)
                except asyncio.TimeoutError:
                    pass
                if receiver.done():
                    if receiver.result()["type"] != "websocket.disconnect":
                        await socket.close(code=1008)
                    return
                wake.clear()
                with self.lock:
                    frame = ",".join(sorted(pending)) or "ping"
                    pending.clear()
                await asyncio.wait_for(socket.send_text(frame), 5)
            await socket.close(code=1000)
        finally:
            with self.lock:
                for topic in topics:
                    self.listeners[topic].discard(notify)
                    if not self.listeners[topic]:
                        del self.listeners[topic]
                        if topic[0] == "user":
                            for player in self.watching.pop(topic[1], ()):
                                self._forget(topic[1], player)
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)


def changed(store, topic, event):
    hub = getattr(store, "live_updates", None)
    if hub is None:
        return
    change = (topic, event)
    uow = getattr(getattr(store, "_local", None), "uow", None)
    if uow is None:
        hub.publish([change])
    else:
        # QueryStore publishes this set only after commit and cache write-through.
        uow.setdefault("live_changes", set()).add(change)


def feedback_changed(store, row, previous=None):
    if user_id := row.get("reporter_user_id"):
        changed(store, ("user", user_id), "build")
    if any(item and item.get("status") == "escalated" for item in (previous, row)):
        changed(store, ("review",), "approvals")


def install(app):
    from game_platform.api import OptionalCallerId, Platform
    from game_platform.bug_reports import can_review_feedback

    store = app.state.platform._store
    # The file server wraps InMemoryStore in both JsonFileStore and
    # TimedStore. The innermost store emits board and feedback changes,
    # while request handlers publish on the outer store.
    hub = LiveUpdates()
    while store is not None:
        store.live_updates = hub
        store = vars(store).get("_inner")

    @app.post("/v2/live-ticket")
    def ticket(body: Subscription, request: Request, response: Response, platform: Platform,
               caller_id: OptionalCallerId):
        topics = []
        if caller_id:
            topics.append(("user", caller_id))
            if can_review_feedback(platform._store.get_user(caller_id), request.app.state.bug_report_config):
                topics.append(("review",))
        if body.match_id:
            # Public boards may be watched anonymously. No board data, IDs,
            # message bodies or player-specific projections travel on this channel.
            platform.get_match(body.match_id, caller_id=caller_id, attribute_recruitment=False)
            topics.append(("match", body.match_id))
        if not topics or (not caller_id and "x-user-id" in request.headers):
            raise HTTPException(401, "Sign in or open a public match")
        response.headers["Cache-Control"] = "no-store"
        return {"token": hub.issue(topics)}

    app.websocket("/v2/live")(hub.connect)
