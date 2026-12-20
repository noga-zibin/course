"""Author-only draft diagnostics. No publication, approval or test evidence flows through these tools."""
from copy import deepcopy
import json
import threading
import time

from game_platform import game_builder_mechanics as mechanics, game_builder_sandbox as sandbox
from game_platform.game_builder_codex import ToolImage
from game_platform.game_builder_preview import review_input
from game_platform.game_builder_team import digest


def tools(tool):
    string = {"type": "string"}
    integer = {"type": "integer"}
    return [
        tool("search_core", "Find literal text in pinned tracked core source, first match per file. "
             "Set filenames=true to find paths instead. Page using next_offset.",
             {"query": string, "filenames": {"type": "boolean"}, "offset": integer},
             optional=("filenames", "offset")),
        tool("run_draft_code", "Run Python 3 (Pillow) or Node.js CommonJS with variable draft, also draft.json. "
             "List private text filenames to copy into scratch/. Print up to 64 KiB. Optional save_as writes "
             "stdout to private scratch. Use stage_fields=true to inspect the current structured repair or "
             "review inputs as draft. No network or host access. Filesystem changes vanish.",
             {"runtime": {"type": "string", "enum": ["python", "node"]}, "source": string,
              "files": {"type": "array", "items": string, "maxItems": 16}, "save_as": string,
              "stage_fields": {"type": "boolean"}}, optional=("files", "save_as", "stage_fields")),
        tool("inspect_asset", "Preview original SVG text, resize a base64 PNG/JPEG/WebP or extract up to 12 "
             "pages of base64 PDF text. Supply source or one private scratch filename.",
             {"format": {"type": "string", "enum": ["svg", "image", "pdf"]},
              "source": string, "filename": string}, optional=("source", "filename")),
        tool("inspect_draft", "Read JSON Pointer path (empty=root), optional literal search or keys/count. "
             "Returns draft revision. Set stage_fields=true for read-only structured repair or review inputs. "
             "Use run_draft_code for JSON projections, grouping, filtering and sorting.",
             {"path": string, "operation": {"type": "string", "enum": ["read", "keys", "count"]},
              "find": string, "offset": integer, "stage_fields": {"type": "boolean"}},
             optional=("path", "operation", "find", "offset", "stage_fields")),
        tool("patch_draft", "Preview or apply one exact unique text substitution at a JSON Pointer, or undo "
             "the last applied change. Use revision from inspect_draft. Changes affect the private draft only. "
             "In structured stages return corresponding edits in the required response as well.",
             {"operation": {"type": "string", "enum": ["preview", "apply", "undo"]}, "revision": string,
              "path": string, "find": string, "replace": string}, optional=("path", "find", "replace")),
        tool("simulate_draft", "Explore the saved synthetic game using a JS generator body (8192 bytes). "
             "let r=start; r=yield {move:r.moves[0]}; return r; or yield {bot:'randomMove'} or "
             "yield {view_for:0}. Observations have state,turn,view,moves,player,seat,players,outcome,ply. "
             "For 1-32 seeds return null to continue to the next seed, 200 steps total. Optional screenshot=true "
             "renders the final position for zero-based seat (default 0) with one seed. No official evidence.",
             {"players": integer, "seed": integer, "script": string, "seeds": integer,
              "screenshot": {"type": "boolean"}, "seat": integer, "width": integer, "height": integer},
             optional=("seeds", "screenshot", "seat", "width", "height")),
    ]


def pointer(value, path):
    if not isinstance(path, str) or len(path) > 512 or (path and not path.startswith("/")):
        raise ValueError("Use a JSON Pointer beginning with /.")
    for part in path.split("/")[1:]:
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdecimal() and int(key) < len(value):
            value = value[int(key)]
        else:
            raise ValueError("Draft path not found.")
    return value


class Diagnostics:
    def __init__(self):
        self.undo = None
        self.remaining = {"search_core": 40, "run_draft_code": 40, "inspect_asset": 12,
                          "simulate_draft": 32, "inspect_draft": 100, "patch_draft": 60, "screens": 6}
        self.lock = threading.Lock()

    def charge(self, name):
        with self.lock:
            if not self.remaining[name]:
                raise ValueError("Request diagnostic limit reached for " + name)
            self.remaining[name] -= 1

    def search(self, core, args):
        self.charge("search_core")
        return core.search(args["query"], filenames=args.get("filenames", False), offset=args.get("offset", 0))

    def inspect(self, draft, args):
        value = pointer(draft, args.get("path", ""))
        operation = args.get("operation", "read")
        if operation == "keys":
            value = list(value.keys()) if isinstance(value, dict) else len(value)
        elif operation == "count":
            value = len(value)
        elif operation != "read":
            raise ValueError("Unknown inspection.")
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        offset = args.get("offset", 0)
        if type(offset) is not int or offset < 0:
            raise ValueError("Use a nonnegative offset.")
        info = {"revision": digest(draft), "bytes": len(text.encode())}
        if "find" in args:
            at = text.find(args["find"], offset)
            info["match"] = at
            if at < 0:
                return info
            offset = max(0, at - 300)
        return {**info, "text": text[offset:offset+4000],
                "next_offset": offset + 4000 if offset + 4000 < len(text) else None}

    def patch(self, draft, saved, args, allowed, validate):
        if digest(draft) != args["revision"]:
            raise ValueError("Stale revision. Inspect the current draft.")
        action = args["operation"]
        if action == "undo":
            if not self.undo or self.undo[0] != args["revision"]:
                raise ValueError("No matching edit to undo.")
            _, previous = self.undo
            self.undo = None
            return {"undone": True}, previous
        path, find, replacement = args["path"], args["find"], args["replace"]
        text = pointer(draft, path)
        if (action not in ("preview", "apply") or not isinstance(text, str) or not isinstance(find, str)
                or not find or not isinstance(replacement, str) or len(replacement.encode()) > 65536):
            raise ValueError("Use an exact nonempty text match and a replacement up to 64 KiB.")
        at = text.find(find)
        if at < 0 or text.find(find, at + 1) >= 0:
            raise ValueError("Select exactly one occurrence, adding context as needed.")
        field = path.split("/")[1]
        if field not in allowed:
            raise ValueError("This field cannot be edited.")
        fields = {field: deepcopy(draft[field])}
        parent, _, key = path.rpartition("/")
        container = pointer(fields, parent)
        key = key.replace("~1", "/").replace("~0", "~")
        container[int(key) if isinstance(container, list) else key] = text.replace(find, replacement, 1)
        updated = {**saved, **fields}
        validate(updated)
        revision = digest({**draft, **fields})
        info = {"removed": find[:1200], "added": replacement[:1200], "line": text.count("\n", 0, at) + 1,
                "applied": action == "apply"}
        if action == "apply":
            self.undo = (revision, deepcopy(saved))
            return {**info, "revision": revision}, updated
        return info, None

    def compute(self, args, fields):
        self.charge("run_draft_code")
        if args["runtime"] not in ("python", "node"):
            raise ValueError("Choose python or node.")
        return sandbox.run(args["runtime"], args["source"], fields, {})

    def execute(self, name, args, draft, scratch):
        if name == "inspect_draft":
            return self.inspect(draft, args)
        if name == "simulate_draft":
            return self.simulate(draft, args)
        if name == "inspect_asset":
            mode = args["format"]
            if mode not in ("svg", "pdf", "image") or ("source" in args) == ("filename" in args):
                raise ValueError("Supply a format and either source or filename.")
            source = args["source"] if "source" in args else scratch(args["filename"])
            result = sandbox.run(mode, source, {}, {})
            if "png" in result:
                return ToolImage({"preview": mode}, "data:image/png;base64," + result["png"])
            return result
        if name != "run_draft_code" or args["runtime"] not in ("python", "node"):
            raise ValueError("Choose python or node.")
        names = args.get("files", [])
        if not isinstance(names, list) or len(names) > 16:
            raise ValueError("Select up to 16 private scratch files.")
        files = {key: scratch(key) for key in names}
        result = sandbox.run(args["runtime"], args["source"], draft, files)
        if "output" in result and "save_as" in args:
            return scratch(args["save_as"], result["output"])
        return result

    def simulate(self, draft, args):
        screenshot = args.get("screenshot", False)
        width, height = args.get("width", 360), args.get("height", 540)
        seat = args.get("seat", 0)
        if screenshot:
            if (args.get("seeds", 1) != 1 or type(seat) is not int or not 0 <= seat < args["players"]
                    or any(type(n) is not int or not 240 <= n <= 1024 for n in (width, height))):
                raise ValueError("Use one seed, a valid seat and viewport dimensions 240–1024.")
            self.charge("screens")
        start = time.monotonic()
        result = mechanics.explore_position(draft, players=args["players"], seed=args["seed"], script=args["script"],
                                           seeds=args.get("seeds", 1), ui=bool(screenshot),
                                           capture_seat=seat if screenshot else None)
        result["elapsed_ms"] = round(1000 * (time.monotonic() - start))
        message = result.pop("capture", None)
        if message:
            report, images = review_input(draft["declarative_ui"],
                '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="9"/>',
                {"position": message}, viewport=(width, height))
            if len(images) < 2:
                return {**result, "error": "Position preview unavailable."}
            return ToolImage({**result, "preview": report[-1]}, images[-1]["url"])
        return result
