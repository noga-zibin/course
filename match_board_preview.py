"""Social preview images rendered from the public view of a saved match."""

import asyncio
import base64
import logging
import subprocess
import threading
from collections import OrderedDict
from collections.abc import Callable

from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_builder_preview import render_scenes
from game_platform.models import Match
from game_platform.resource_events import limit_hit
from game_platform.service import GamePlatform

SIZE = (1200, 630)
_MAX_BYTES = 512 * 1024
_CACHE_SIZE = 64
_PUZZLE_QUEUE_SECONDS = 24
_images: OrderedDict[tuple[str, str], bytes] = OrderedDict()
_cache_lock = threading.Lock()
_render_slot = threading.Lock()
logger = logging.getLogger(__name__)


class BoardPreviewUnavailable(Exception):
    """The image can be retried later."""


class PuzzlePreviewQueue:
    """Per API event loop, serialize cold puzzle boards without tying up request threads."""

    def __init__(self):
        self._turn = asyncio.Lock()
        self._pending: dict[tuple[str, str], asyncio.Task[bytes | None]] = {}
        self._followers = 0

    async def get(self, key: tuple[str, str], render: Callable[[], bytes | None]) -> bytes | None:
        if (image := _cached_image(key)) is not None:
            return image
        task = self._pending.get(key)
        if task is not None:
            if self._followers >= 6:
                raise BoardPreviewUnavailable
            self._followers += 1
            try:
                return await asyncio.shield(task)
            finally:
                self._followers -= 1
        if len(self._pending) >= 6:
            raise BoardPreviewUnavailable
        task = asyncio.create_task(self._render(key, render))
        self._pending[key] = task
        # One disconnect must not cancel another reader's shared render.
        return await asyncio.shield(task)

    async def _render(self, key: tuple[str, str], render: Callable[[], bytes | None]) -> bytes | None:
        try:
            # A cold board typically takes six seconds on the audit slice.
            # Bound queue time separately from the renderer's own deadline.
            try:
                await asyncio.wait_for(self._turn.acquire(), timeout=_PUZZLE_QUEUE_SECONDS)
            except TimeoutError as error:
                raise BoardPreviewUnavailable from error
            try:
                return await asyncio.to_thread(render)
            finally:
                self._turn.release()
        finally:
            del self._pending[key]


def _cached_image(key: tuple[str, str]) -> bytes | None:
    with _cache_lock:
        image = _images.get(key)
        if image is not None:
            _images.move_to_end(key)
        return image


def board_image(platform: GamePlatform, match: Match, revision: str,
                background_pressure: Callable[[], tuple[str, int] | None]) -> bytes | None:
    game = platform.get_game_version(match.game_id, match.game_version)
    spec = (game.import_package or {}).get("declarative_ui")
    if not isinstance(spec, dict):
        return None
    return render_board(spec, (match.id, revision), lambda: platform.spectator_board_message(match),
                        background_pressure)


def render_board(spec: dict, key: tuple[str, str], message_for: Callable[[], dict | None],
                 background_pressure: Callable[[], tuple[str, int] | None]) -> bytes | None:
    if (image := _cached_image(key)) is not None:
        return image
    # Crawler bursts must not launch unbounded Chromium processes or occupy
    # request threads waiting for a render slot.
    if not _render_slot.acquire(blocking=False):
        raise BoardPreviewUnavailable
    try:
        if (image := _cached_image(key)) is not None:
            return image
        if background_pressure() is not None:
            limit_hit("match_preview_pressure")
            raise BoardPreviewUnavailable
        message = message_for()
        if message is None:
            return None
        message["strings"] = spec.get("strings", {})
        scene = DeclarativeLogic(spec).reduce(message)["scene"]
        frame = {"type": "state_changed", "status": message["status"],
                 "acting_for_player_index": message.get("acting_for_player_index"), "view": scene}
        picture, = render_scenes(spec, [frame], (SIZE,), runtime_seconds=12)
        image = base64.b64decode(picture["jpeg"], validate=True)
        if len(image) > _MAX_BYTES or not (image.startswith(b"\xff\xd8") and image.endswith(b"\xff\xd9")):
            raise ValueError("Invalid board preview JPEG")
        with _cache_lock:
            _images[key] = image
            if len(_images) > _CACHE_SIZE:
                _images.popitem(last=False)
        return image
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        logger.warning("Match board preview unavailable (%s)", type(error).__name__)
        raise BoardPreviewUnavailable from error
    finally:
        _render_slot.release()
