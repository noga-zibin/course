"""Portable presentation reducers: JSON in, JSON out, in a bounded QuickJS VM.

The authoritative rules remain GameLogic. Presentation gets only the viewer's
state_changed message and local interaction state; it has no platform bindings.
The schema is also the public native-renderer contract.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import subprocess
from functools import lru_cache
from pathlib import Path

import quickjs
from fastapi import Request
from jsonschema import Draft202012Validator
from referencing import Registry

from game_platform import game_builder_javascript
from game_platform.request_limits import acquire_game_validation

SCHEMA_PATH = Path(__file__).with_name("schemas") / "declarative-ui.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
MAX_SPEC_BYTES = 350_000
MAX_MESSAGE_BYTES = 900_000
MAX_RESULT_BYTES = 256_000
TIME_LIMIT_SECONDS = 0.05
MEMORY_LIMIT_BYTES = 16 * 1024 * 1024
STACK_LIMIT_BYTES = 256 * 1024
EXAMPLE_IDS = ("tictactoe",)
EXAMPLE_DIRECTORY = Path(__file__).with_name("games") / "declarative"


@lru_cache(maxsize=len(EXAMPLE_IDS))
def _example_json(kind):
    return (EXAMPLE_DIRECTORY / (kind + ".json")).read_bytes()


@lru_cache(maxsize=1)
def _example_index():
    result = []
    for kind in EXAMPLE_IDS:
        body = json.loads(_example_json(kind))
        result.append({"id": kind, "name": body["name"], "description": body["description"],
                       "url": "/games/declarative/examples/" + kind})
    return {"examples": result}

_SPEC_VALIDATOR = Draft202012Validator(SCHEMA, registry=Registry())
_RESPONSE_VALIDATOR = Draft202012Validator(
    {"$ref": "#/$defs/response", "$defs": SCHEMA["$defs"]}, registry=Registry()
)
# Only the scene property can reuse a successful check. Other response fields
# (including animations) and constraints on their combinations can still change.
_RESPONSE_SCHEMA = SCHEMA["$defs"]["response"]
_REPEATED_SCENE_VALIDATOR = Draft202012Validator(
    {**_RESPONSE_SCHEMA, "$defs": SCHEMA["$defs"],
     "properties": {**_RESPONSE_SCHEMA["properties"], "scene": True}},
    registry=Registry(),
)
_MESSAGE_VALIDATOR = Draft202012Validator(
    {"$ref": "#/$defs/message", "$defs": SCHEMA["$defs"]}, registry=Registry()
)


class DeclarativeUIError(ValueError):
    """An invalid package, message, reducer or scene, safe to report to an author."""


class PlannerError(DeclarativeUIError):
    def __init__(self, cause):
        super().__init__("planUiEvents failed or exceeded its execution limits")
        self.reason = game_builder_javascript.planner_failure_reason(cause)


def _encoded(value, limit, label):
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > 64:
            raise DeclarativeUIError(f"{label} must be at most 64 levels deep")
        if isinstance(item, dict):
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise DeclarativeUIError(f"{label} must contain finite JSON values") from exc
    if len(encoded.encode("utf-8")) > limit:
        raise DeclarativeUIError(f"{label} exceeds {limit} UTF-8 bytes")
    return encoded


def _validate(validator, value, label):
    error = next(validator.iter_errors(value), None)
    if error:
        location = ".".join(map(str, error.absolute_path)) or "$"
        # Schema errors can include arbitrary author code or asset data. Report
        # the location and keyword rather than reflecting their contents.
        raise DeclarativeUIError(f"{label} at {location} violates {error.validator}")


def _unique(items, label):
    ids = [item["id"] for item in items]
    if len(set(ids)) != len(ids):
        raise DeclarativeUIError(f"{label} IDs must be unique")
    return set(ids)


def _asset_reference(name, assets):
    if name is not None and name not in assets:
        raise DeclarativeUIError("Unknown asset reference")


def validate_spec(spec):
    """Validate shape, topology, references and inline image data without I/O."""
    _encoded(spec, MAX_SPEC_BYTES, "Declarative package")
    _validate(_SPEC_VALIDATOR, spec, "Declarative package")
    boards = spec["boards"]
    _unique(boards, "Board")
    assets = spec.get("assets", {})
    for asset in assets.values():
        uri, media_type = asset["uri"], asset["media_type"]
        prefix = "data:" + media_type + ";base64,"
        if not uri.startswith(prefix):
            raise DeclarativeUIError("Inline asset URI must match its media_type")
        try:
            data = base64.b64decode(uri[len(prefix):], validate=True)
        except (binascii.Error, ValueError) as exc:
            raise DeclarativeUIError("Inline asset must be valid base64") from exc
        if len(data) > 120_000:
            raise DeclarativeUIError("Each inline asset must be at most 120000 bytes")
        if media_type == "image/png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DeclarativeUIError("PNG asset has an invalid signature")
        if media_type == "image/jpeg" and not data.startswith(b"\xff\xd8\xff"):
            raise DeclarativeUIError("JPEG asset has an invalid signature")
        if media_type == "image/svg+xml":
            import re
            import xml.etree.ElementTree as ET
            from game_platform.game_artifacts import validate_image
            try:
                svg = data.decode("utf-8")
                validate_image({"caption": "Declarative asset", "svg": svg})
                if re.search(r"<\?(?!xml\s)|url\(\s*(?!#[\w-]+\s*\))", svg, re.I):
                    raise ValueError("SVG processing instructions or external resources")
                for element in ET.fromstring(svg).iter():
                    if element.tag.startswith("{") and not element.tag.startswith("{http://www.w3.org/2000/svg}"):
                        raise ValueError("Foreign SVG namespace")
                    if any(key.split("}")[-1].lower().startswith("on") for key in element.attrib):
                        raise ValueError("SVG event handlers")
            except Exception as exc:
                raise DeclarativeUIError("SVG asset must use the platform's inert SVG subset") from exc
    for board in boards:
        _asset_reference(board.get("background_asset"), assets)
        cells = _unique(board.get("cells", []), "Cell")
        if board["kind"] in ("hex", "graph", "track") and not cells:
            raise DeclarativeUIError("Hex, graph and track boards require nonempty cells")
        if board["kind"] == "grid" and board["rows"] * board["columns"] > 2048:
            raise DeclarativeUIError("A grid may have at most 2048 cells")
        for link in board.get("links", []):
            if link["from"] not in cells or link["to"] not in cells:
                raise DeclarativeUIError("Board links must reference existing explicit cells")
    for piece_type in spec["piece_types"].values():
        _asset_reference(piece_type.get("asset"), assets)
        _asset_reference(piece_type.get("back_asset"), assets)
    return spec


def validate_response(spec, response):
    _validate_response(spec, response, previous_scene=None)
    return response


def _validate_response(spec, response, *, previous_scene):
    _encoded(response, MAX_RESULT_BYTES, "Reducer response")
    # Action searches often try many events on the same board. Compare exact
    # JSON so caller mutations and Python's True == 1 cannot mask a change.
    scene_json = None
    if isinstance(response, dict) and "scene" in response:
        scene_json = json.dumps(response["scene"], ensure_ascii=False, separators=(",", ":")).encode()
    repeated = previous_scene is not None and scene_json == previous_scene
    validator = _REPEATED_SCENE_VALIDATOR if repeated else _RESPONSE_VALIDATOR
    _validate(validator, response, "Reducer response")
    scene = response["scene"]
    ids = set()
    for kind in ("pieces", "targets", "labels", "controls", "paths"):
        group = _unique(scene.get(kind, []), kind.capitalize())
        if group & ids:
            raise DeclarativeUIError("Scene IDs must be unique across all element kinds")
        ids.update(group)
    boards = {board["id"]: board for board in spec["boards"]}
    assets = spec.get("assets", {})
    targets = {target["id"]: target for target in scene.get("targets", [])}
    # Target previews are ghost cells on the target's own board.
    previews = [{"board": target["board"], "position": cell["position"]}
                for target in scene.get("targets", []) for cell in target.get("preview", [])]
    for target in scene.get("targets", []):
        for cell in target.get("preview", []):
            _asset_reference(cell.get("asset"), assets)
    for item in [*scene.get("pieces", []), *scene.get("targets", []), *previews]:
        board = boards.get(item["board"])
        if board is None:
            raise DeclarativeUIError("Scene references an unknown board")
        position = item["position"]
        if "cell" in position:
            cell = position["cell"]
            if board.get("cells"):
                exists = any(other["id"] == cell for other in board["cells"])
            elif board["kind"] == "grid":
                exists = cell.isascii() and cell.isdigit() and str(int(cell)) == cell and int(cell) < board["rows"] * board["columns"]
            else:
                exists = False
            if not exists:
                raise DeclarativeUIError("Scene references an unknown board cell")
    pieces = {piece["id"]: piece for piece in scene.get("pieces", [])}
    for piece in pieces.values():
        if piece["type"] not in spec["piece_types"]:
            raise DeclarativeUIError("Scene references an unknown piece type")
        _asset_reference(piece.get("asset"), assets)
        for target in piece.get("move_targets", []):
            if target not in targets:
                raise DeclarativeUIError("Piece move_targets must reference scene targets")
    secondary_sources = set()
    for piece in pieces.values():
        if "move_source_pieces" not in piece:
            continue
        if (piece.get("parent") or piece.get("hidden") or piece.get("opacity") == 0
                or not piece.get("move_targets")):
            raise DeclarativeUIError("Secondary move sources require a visible movable root piece")
        for member_id in piece["move_source_pieces"]:
            member = pieces.get(member_id)
            if (not member or member["board"] != piece["board"] or member.get("parent")
                    or member.get("hidden") or member.get("opacity") == 0
                    or spec["piece_types"][member["type"]]["shape"] == "group"
                    or member.get("actions") != [] or member.get("move_targets")
                    or member_id in secondary_sources):
                raise DeclarativeUIError(
                    "Secondary move source pieces must be distinct visible passive pieces on the same board")
            secondary_sources.add(member_id)
    for target in scene.get("targets", []):
        _asset_reference(target.get("asset"), assets)
    for control in scene.get("controls", []):
        if control["kind"] == "choice" and not control.get("options"):
            raise DeclarativeUIError("Choice controls require nonempty options")
        if "min" in control and "max" in control and control["min"] > control["max"]:
            raise DeclarativeUIError("Control min must not exceed max")
    validate_piece_composition(spec, scene)
    validate_auto_advance(scene, response.get("auto_advance"))
    if "timeline" in response:
        validate_timeline(spec, scene, response["timeline"])
    validate_move_animations(spec, scene, response.get("last_move_animations"))
    validate_scene_animations(spec, scene, response.get("animations", []))
    return scene_json


def validate_auto_advance(scene, auto):
    """A timer may only ever tap a button the scene already offers as
    presentation-only, so auto-play cannot reach a move, a form field or a
    clock gate the player has not passed. The schema bounds the shape; this
    checks the reference it cannot express. Timing caps belong to the host.
    """
    if auto is None:
        return None
    control = next((item for item in scene.get("controls", [])
                    if item["id"] == auto["event_id"]), None)
    if (control is None or control["kind"] != "button"
            or control.get("local_only") is not True or control.get("disabled")
            or "clock_deadline_ms" in control):
        raise DeclarativeUIError(
            "auto_advance must name an enabled local_only button of the scene")
    return auto


def validate_piece_composition(spec, scene):
    pieces = {p["id"]: p for p in scene.get("pieces", [])}
    for piece in pieces.values():
        shape = spec["piece_types"][piece["type"]]["shape"]
        if shape == "card_pile" and "count" not in piece:
            raise DeclarativeUIError("Card piles require a count")
        hand = piece.get("hand")
        if hand and (hand["index"] >= hand["count"] or "parent" in piece):
            raise DeclarativeUIError("Hand slot must be within its hand on the board")
        current = piece
        depth = 0
        while "parent" in current:
            parent = pieces.get(current["parent"])
            if not parent or parent["board"] != current["board"] or "cell" in current["position"]:
                raise DeclarativeUIError("Children require a same-board parent and local x/y")
            depth += 1
            if depth > 8:
                raise DeclarativeUIError("Cyclic or too deeply nested piece group")
            current = parent


def visible_pieces(scene):
    """Composition has already checked every parent chain."""
    pieces = {p["id"]: p for p in scene.get("pieces", [])}
    def visible(piece):
        while not piece.get("hidden"):
            if "parent" not in piece:
                return True
            piece = pieces[piece["parent"]]
        return False
    return {key: piece for key, piece in pieces.items() if visible(piece)}


def validate_timeline(spec, scene, timeline):
    pieces = visible_pieces(scene)
    boards = {b["id"]: b for b in spec["boards"]}
    duration = count = 0
    last = {}
    for step in timeline["steps"]:
        ids = set()
        length = 0
        for clip in step:
            id_ = clip["piece_id"]
            if id_ in ids or (id_ in pieces) == bool(clip.get("exit")):
                raise DeclarativeUIError("Invalid timeline target or repeated target within a step")
            ids.add(id_)
            count += 1
            length = max(length, clip.get("delay_ms", 0) +
                         clip.get("duration_ms", spec.get("motion", {}).get("move_ms", 1440)))
            for pose in (clip.get("from", {}), clip.get("to", {})):
                if "position" not in pose:
                    continue
                board_id = pose.get("board") or pieces.get(id_, {}).get("board")
                board = boards.get(board_id)
                if not board:
                    raise DeclarativeUIError("Exit positions require an explicit board")
                if pieces.get(id_, {}).get("parent") and ("cell" in pose["position"] or "board" in pose):
                    raise DeclarativeUIError("Child animations use local x/y")
                if "cell" in pose["position"]:
                    validate_scene_animations(spec, {"pieces": [{"id": id_, "board": board_id}]},
                                              [{"piece_id": id_, "from": pose}])
            last[id_] = clip
        duration += length
    if count > 128 or duration > 30_000:
        raise DeclarativeUIError("Timeline exceeds 128 clips or 30000ms")
    if any("to" in clip and not clip.get("exit") for clip in last.values()):
        raise DeclarativeUIError("The last clip for a remaining piece must end at its scene pose")


def validate_scene_animations(spec, scene, animations):
    """Validate explicit per-response animation references after schema validation."""
    boards = {board["id"]: board for board in spec["boards"]}
    pieces = visible_pieces(scene)
    seen = set()
    for animation in animations:
        piece_id = animation["piece_id"]
        if piece_id not in pieces or piece_id in seen:
            raise DeclarativeUIError("Scene animation must reference a unique visible final scene piece")
        seen.add(piece_id)
        start = animation["from"]
        if "position" not in start:
            continue
        if "parent" in pieces[piece_id] and ("board" in start or "cell" in start["position"]):
            raise DeclarativeUIError("Child animations use local x/y")
        board = boards.get(start.get("board", pieces[piece_id]["board"]))
        if board is None:
            raise DeclarativeUIError("Scene animation references an unknown board")
        at = start["position"]
        if "cell" not in at:
            continue
        cell = at["cell"]
        if board.get("cells"):
            exists = any(other["id"] == cell for other in board["cells"])
        elif board["kind"] == "grid":
            exists = (cell.isascii() and cell.isdigit() and str(int(cell)) == cell
                      and int(cell) < board["rows"] * board["columns"])
        else:
            exists = False
        if not exists:
            raise DeclarativeUIError("Scene animation references an unknown board cell")


def validate_move_animations(spec, scene, animations):
    """Check references, sequential continuity and final positions after schema validation."""
    if animations is None:
        return
    boards = {board["id"]: board for board in spec["boards"]}
    pieces = visible_pieces(scene)

    def point(item):
        board = boards.get(item["board"])
        if board is None:
            raise DeclarativeUIError("Move animation references an unknown board")
        at = item["position"]
        if "cell" in at:
            cell = at["cell"]
            if board.get("cells"):
                at = next((other for other in board["cells"] if other["id"] == cell), None)
                if at is None:
                    raise DeclarativeUIError("Move animation references an unknown cell")
            elif (board["kind"] == "grid" and cell.isascii() and cell.isdigit()
                  and str(int(cell)) == cell and int(cell) < board["rows"] * board["columns"]):
                index = int(cell)
                at = {"x": (index % board["columns"] + .5) * board["width"] / board["columns"],
                      "y": (index // board["columns"] + .5) * board["height"] / board["rows"]}
            else:
                raise DeclarativeUIError("Move animation references an unknown cell")
        x, y = at["x"] + board.get("x", 0), at["y"] + board.get("y", 0)
        if hand := item.get("hand"):
            columns = hand.get("columns", hand["count"])
            row, column = divmod(hand["index"], columns)
            size = min(columns, hand["count"] - row * columns)
            x += (column - (size - 1) / 2) * hand["spacing"]
            y += row * hand.get("row_spacing", 0)
        return x, y

    def same(first, second):
        return all(abs(a - b) < .000001 for a, b in zip(first, second))

    ends = {}
    duration = 0
    for animation in animations:
        piece_id = animation["piece_id"]
        if piece_id not in pieces:
            raise DeclarativeUIError("Move animation must reference a visible final scene piece")
        if "parent" in pieces[piece_id]:
            raise DeclarativeUIError("Use local timeline clips to animate group members")
        duration += animation.get("duration_ms", spec.get("motion", {}).get("move_ms", 1440))
        if duration > 30000:
            raise DeclarativeUIError("Move animations must finish within 30000ms")
        points = [point(item) for item in animation["path"]]
        if piece_id in ends and not same(ends[piece_id], points[0]):
            raise DeclarativeUIError("Successive paths for a piece must join")
        ends[piece_id] = points[-1]
    for piece_id, end in ends.items():
        if not same(end, point(pieces[piece_id])):
            raise DeclarativeUIError("Move animations must end at the final scene position")


class DeclarativeLogic:
    """Stateless presentation VM; local state crosses the boundary only as JSON."""

    def __init__(self, spec, *, draft_diagnostics=False):
        validate_spec(spec)
        self._draft_diagnostics = draft_diagnostics
        # Detach caller mutations so validation and execution use the same source.
        self.spec = json.loads(_encoded(spec, MAX_SPEC_BYTES, "Declarative package"))
        self._validated_scene = None

    @staticmethod
    def _context():
        context = quickjs.Context()
        context.set_memory_limit(MEMORY_LIMIT_BYTES)
        context.set_time_limit(TIME_LIMIT_SECONDS)
        context.set_max_stack_size(STACK_LIMIT_BYTES)
        return context

    def presentation_view(self, message):
        """Inspect derived public presentation data in the bounded authoring VM."""
        source = self.spec["ui_code"]
        state = message.get("view", message.get("state"))
        if "gameUI.presentView" not in source:
            return state
        players = [
            {"id": player["player_id"], "display_name": player.get("name", ""),
             "kind": player["kind"], "picture_url": player.get("picture_url", ""),
             "active": player.get("active", True)}
            for player in message.get("players", [])
        ]
        seat = message.get("my_player_index")
        viewer = players[seat]["id"] if seat is not None else None
        args = [state, viewer, {"players": players, "move_count": message.get("move_count", 0),
                               "pot": message.get("token_pot", 0)}]
        context = self._context()
        try:
            context.eval("Math.random = function(){throw new Error('randomness is unavailable in presentation')}; Date = undefined;")
            context.eval(source)
            result = context.eval("JSON.stringify(gameUI.presentView(..." +
                                  _encoded(args, MAX_MESSAGE_BYTES, "Presentation arguments") + "))")
            return json.loads(result)
        except (quickjs.JSException, TypeError, ValueError) as exc:
            raise DeclarativeUIError("Public presentation view could not be inspected") from exc

    def plan_events(self, move, message, local_state):
        """Get an untrusted gesture hint. The reducer never receives the goal."""
        source = self.spec["ui_code"]
        if "planUiEvents" not in source:
            return None
        args = _encoded([move, message, local_state], MAX_MESSAGE_BYTES + 2 * MAX_RESULT_BYTES,
                        "UI planning input")
        try:
            raw = game_builder_javascript.plan_events(
                source, args, TIME_LIMIT_SECONDS, MEMORY_LIMIT_BYTES, STACK_LIMIT_BYTES,
            )
            if not isinstance(raw, str) or len(raw.encode("utf-8")) > 8192:
                raise DeclarativeUIError("planUiEvents must return null or up to 8192 UTF-8 bytes of events")
            path = json.loads(raw)
        except (quickjs.JSException, ValueError, TypeError, RecursionError, OSError, subprocess.SubprocessError) as exc:
            if isinstance(exc, DeclarativeUIError):
                raise
            raise PlannerError(exc) from exc
        if path is None:
            return None
        if not isinstance(path, list) or not 1 <= len(path) <= 16 or not all(isinstance(e, dict) for e in path):
            raise DeclarativeUIError("planUiEvents must return null or 1–16 UI events")
        _encoded(path, 8192, "Planned events")
        return path

    def reduce(self, message, local_state=None):
        message_json = _encoded(message, MAX_MESSAGE_BYTES, "Reducer message")
        _validate(_MESSAGE_VALIDATOR, message, "Reducer message")
        local_json = _encoded(local_state, MAX_RESULT_BYTES, "Local state")
        context = self._context()
        try:
            context.eval("Math.random = function(){throw new Error('randomness is unavailable in presentation')}; Date = undefined;")
            context.eval(self.spec["ui_code"])
            result = context.eval(
                "(() => {const message=JSON.parse(" + json.dumps(message_json) + ");"
                "const result=gameUI.reduce(message,JSON.parse(" + json.dumps(local_json) + "));"
                "if(message.type==='state_changed'&&typeof gameUI.getLastMoveAnimations==='function'){"
                "const animations=gameUI.getLastMoveAnimations(message.view||message.state,result.scene);"
                "if(animations!==undefined)result.last_move_animations=animations;}"
                "return JSON.stringify(result);})()"
            )
            if not isinstance(result, str):
                raise DeclarativeUIError(
                    f"Reducer returned no JSON for {message['type']}. Check for undefined, a missing return, "
                    "or a newline after return. Return {scene, local_state} from reduce itself on every path, "
                    "including selection and ignored events. Add make_move only on submit."
                )
            size = len(result.encode("utf-8"))
            if size > MAX_RESULT_BYTES:
                raise DeclarativeUIError(
                    f"Reducer response for {message['type']} is {size} UTF-8 bytes (limit {MAX_RESULT_BYTES}). "
                    "Keep only selection IDs in local_state. Do not copy the input, legal moves or prior frames. "
                    "Render each object once and reuse it across choices."
                )
            response = json.loads(result)
        except (quickjs.JSException, ValueError, TypeError, RecursionError) as exc:
            if isinstance(exc, DeclarativeUIError):
                raise
            if self._draft_diagnostics and isinstance(exc, quickjs.JSException):
                # Only isolated authoring against synthetic states opts in.
                raise DeclarativeUIError(
                    f"Draft reducer failed for {message['type']}: {str(exc)[:600]}"
                ) from exc
            raise DeclarativeUIError("Presentation reducer failed or exceeded its time/memory limit") from exc
        scene_json = _validate_response(self.spec, response, previous_scene=self._validated_scene)
        if "make_move" in response:
            state = message if message["type"] == "state_changed" else message.get("state_changed", {})
            if (message["type"] != "ui_event" or state.get("acting_for_player_index") is None
                    or state.get("status") != "ongoing" or state.get("replay") is not None):
                raise DeclarativeUIError("Only a current player UI event may emit make_move")
        self._validated_scene = scene_json
        return response


def client_document(spec):
    """Compatibility document using the same React Native web game renderer."""
    return _client_document(spec, asset_query="")


def _client_document(spec, *, asset_query):
    def data(value):
        # Recorded test payloads canonicalize object-key order. Keep the generated
        # host byte-identical after a stored submission is loaded again.
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("<", "\\u003c")
    return (
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<style>html,body,#root{height:100%;margin:0}body{background:#10141f}#root{display:flex}</style><div id="root"></div>'
        '<script type="application/json" id="i18n-strings">' + data(spec.get("strings", {})) + '</script>'
        '<script type="application/json" id="declarative-spec">' + data(spec) + '</script>'
        '<script src="/static/app/compat.js"></script>'
    )


# Exact historical templates are retained only to verify recorded import hashes.
# They are never selected by the player application or emitted for new games.
def _legacy_client_document(spec, *, asset_query):
    def data(value):
        # Recorded test payloads canonicalize object-key order. Keep the generated
        # host byte-identical after a stored submission is loaded again.
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("<", "\\u003c")
    return (
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<link rel="stylesheet" href="/static/declarative-ui.css' + asset_query + '"><div id="declarative-game"></div>'
        '<script type="application/json" id="i18n-strings">' + data(spec.get("strings", {})) + '</script>'
        '<script type="application/json" id="declarative-spec">' + data(spec) + '</script>'
        '<script src="/static/declarative-ui.js' + asset_query + '"></script><script>'
        'const host=DeclarativeUI.mount(document.getElementById("declarative-game"),'
        'JSON.parse(document.getElementById("declarative-spec").textContent),'
        '{onMove:move=>parent.postMessage({type:"make_move",move},"*"),'
        'onReady:()=>parent.postMessage({type:"game_ready"},"*")});'
        'addEventListener("message",event=>{if(event.source===parent&&event.data?.type==="state_changed")host.send(event.data)});'
        '</script>'
    )


def accepted_platform_host(spec, code):
    """Exact current/legacy trusted templates, preserving recorded payload hashes.

    New submissions without client_code use the current versioned asset URLs.
    Stored submissions keep their known versioned or original unversioned host
    byte-for-byte so recorded publication evidence and pinned code remain valid.
    """
    return code in (
        client_document(spec),
        _legacy_client_document(spec, asset_query="?v=22"),
        _legacy_client_document(spec, asset_query="?v=21"),
        _legacy_client_document(spec, asset_query="?v=20"),
        _legacy_client_document(spec, asset_query="?v=19"),
        _legacy_client_document(spec, asset_query="?v=18"),
        _legacy_client_document(spec, asset_query="?v=17"),
        _legacy_client_document(spec, asset_query="?v=16"),
        _legacy_client_document(spec, asset_query="?v=15"),
        _legacy_client_document(spec, asset_query="?v=14"),
        _legacy_client_document(spec, asset_query="?v=13"),
        _legacy_client_document(spec, asset_query="?v=12"),
        _legacy_client_document(spec, asset_query="?v=11"),
        _legacy_client_document(spec, asset_query="?v=10"),
        _legacy_client_document(spec, asset_query="?v=9"),
        _legacy_client_document(spec, asset_query="?v=8"),
        _legacy_client_document(spec, asset_query="?v=7"),
        _legacy_client_document(spec, asset_query="?v=6"),
        _legacy_client_document(spec, asset_query="?v=5"),
        _legacy_client_document(spec, asset_query="?v=4"),
        _legacy_client_document(spec, asset_query="?v=3"),
        _legacy_client_document(spec, asset_query="?v=2"),
        _legacy_client_document(spec, asset_query=""),
    )


def embedded_spec(code):
    """Recognize only an exact generated host, never arbitrary HTML with a marker."""
    import re
    match = re.search(r'<script type="application/json" id="declarative-spec">(.*?)</script>', code, re.S)
    if match:
        try:
            spec = json.loads(match.group(1))
            if accepted_platform_host(spec, code):
                return spec
        except (ValueError, TypeError, AttributeError):
            pass
    return None


def localization_errors(spec, server_code):
    from game_platform.game_text import server_text_problems
    return server_text_problems(spec.get("strings", {}), server_code)


def verify_example_presentations(spec, cases):
    """Render the verified views for mover and other/spectator before and after."""
    logic = DeclarativeLogic(spec)
    for case in cases:
        roster = case["ctx"]["players"]
        players = [
            {"player_index": i, "player_id": player["id"], "kind": player["kind"],
             "name": player.get("display_name", ""), "active": player.get("active", True),
             "picture_url": player.get("picture_url", "")}
            for i, player in enumerate(roster)
        ]
        for after in (False, True):
            prefix = "expected_" if after else ""
            turn = case.get("expected_turn") if after else [case["player_id"]]
            indices = None if turn is None else [i for i, player in enumerate(roster) if player["id"] in turn]
            for suffix, viewer in (("mover", case["player_id"]), ("other", case.get("other_player_id"))):
                view = case[prefix + "view_of_" + suffix]
                seat = next((i for i, player in enumerate(roster) if player["id"] == viewer), None)
                message = {"type": "state_changed", "state": view, "view": view, "players": players, "turn_of_player_indices": indices,
                           "status": "over" if turn is None else "ongoing", "end_reason": "finished" if turn is None else None,
                           "move_count": case["ctx"].get("move_count", 0) + int(after), "my_player_index": seat,
                           "acting_for_player_index": seat if indices and seat in indices else None,
                           "token_pot": case["ctx"].get("pot", 0), "strings": spec.get("strings", {})}
                first = logic.reduce(message)
                if first != logic.reduce(message):
                    raise DeclarativeUIError("Presentation reducer must be deterministic")


async def _read_json(request):
    from fastapi import HTTPException
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
        raise HTTPException(415, "Use application/json")
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise HTTPException(415, "Compressed request bodies are not supported")
    raw_length = request.headers.get("content-length")
    if raw_length is not None:
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise HTTPException(400, "Invalid Content-Length") from exc
        if length < 0:
            raise HTTPException(400, "Invalid Content-Length")
        if length > MAX_MESSAGE_BYTES:
            raise HTTPException(413, "Request exceeds 900000 bytes")
    data = bytearray()
    try:
        async with asyncio.timeout(15):
            async for chunk in request.stream():
                if len(data) + len(chunk) > MAX_MESSAGE_BYTES:
                    raise HTTPException(413, "Request exceeds 900000 bytes")
                data.extend(chunk)
    except TimeoutError as exc:
        raise HTTPException(408, "Upload exceeded the 15 second limit") from exc
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise HTTPException(422, "Request must contain valid JSON") from exc


def make_router(caller_dependency):
    from fastapi import APIRouter, Depends, HTTPException, Request
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool
    router = APIRouter()

    @router.get("/games/declarative/schema")
    def schema(caller=Depends(caller_dependency)):
        return SCHEMA

    @router.get("/games/declarative/examples")
    def examples(caller=Depends(caller_dependency)):
        return _example_index()

    @router.get("/games/declarative/examples/{kind}")
    def example(kind: str, caller=Depends(caller_dependency)):
        if kind not in EXAMPLE_IDS:
            raise HTTPException(404, "Unknown declarative example")
        return Response(_example_json(kind), media_type="application/json")

    @router.post("/games/declarative/validate")
    async def validate(request: Request, caller=Depends(caller_dependency)):
        with acquire_game_validation(request, public_probe=True):
            body = await _read_json(request)
            if not isinstance(body, dict) or set(body) - {"declarative_ui", "message", "local_state"} or not {"declarative_ui", "message"} <= set(body):
                raise HTTPException(422, "Expected declarative_ui, message and optional local_state")
            try:
                logic = await run_in_threadpool(DeclarativeLogic, body["declarative_ui"])
                return await run_in_threadpool(logic.reduce, body["message"], body.get("local_state"))
            except DeclarativeUIError as exc:
                raise HTTPException(422, str(exc)) from exc

    @router.post("/games/declarative/client")
    async def client(request: Request, caller=Depends(caller_dependency)):
        body = await _read_json(request)
        try:
            validate_spec(body)
            return {"client_code": client_document(body)}
        except DeclarativeUIError as exc:
            raise HTTPException(422, str(exc)) from exc

    return router
