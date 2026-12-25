"""Render rehearsed scenes for visual review without exposing the host to the author."""
import base64
import hashlib
import json
import logging
from pathlib import Path
import secrets
import subprocess

from game_platform.declarative_ui import client_document

ROOT = Path(__file__).resolve().parent
DEPOT = Path("/opt/buildplay-game-audit")
GAMEPLAY_VIEWPORTS = (
    (390, 844), (844, 390),  # iPhone 14
    (820, 1180), (1180, 820),  # iPad
)
MAX_RETAINED_JPEG_BYTES = 256 * 1024
logger = logging.getLogger(__name__)


def preview_command(runtime_seconds=45):
    # Use the audit installation's browser, with this server slot's actual web bundle.
    app = (ROOT / "static/app").resolve(strict=True)
    script = ROOT / "game_builder_preview.cjs"
    return [
        "/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--collect",
        "--unit=buildplay-preview-" + secrets.token_hex(12), "--slice=buildplay-audits.slice",
        "--property=Type=exec", "--property=DynamicUser=yes",
        "--property=PrivateIPC=yes", "--property=MemorySwapMax=0",
        "--property=PrivateNetwork=yes", "--property=PrivateDevices=yes",
        "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
        "--property=ProtectKernelTunables=yes", "--property=ProtectKernelModules=yes",
        "--property=ProtectControlGroups=yes", "--property=NoNewPrivileges=yes",
        "--property=TemporaryFileSystem=/opt/game-platform:ro "
        "/run/preview-work:size=256M,nr_inodes=4096,mode=1777 /dev/shm:size=64M,mode=1777",
        f"--property=BindReadOnlyPaths={app}:/run/preview/app {script}:/run/preview/render.cjs",
        "--property=InaccessiblePaths=/tmp /var/tmp -/run/lock -/dev/mqueue -/run/credentials -/run/user -/run/systemd/private "
        "-/run/dbus/system_bus_socket -/run/docker.sock -/etc/game-platform",
        f"--property=RuntimeMaxSec={runtime_seconds}", "--property=MemoryMax=768M", "--property=TasksMax=96",
        "--property=Nice=15", "--property=IOSchedulingClass=idle",
        "--setenv=TMPDIR=/run/preview-work", "--setenv=HOME=/run/preview-work",
        "--setenv=XDG_CACHE_HOME=/run/preview-work/cache", "--setenv=XDG_CONFIG_HOME=/run/preview-work/config",
        "--setenv=NODE_PATH=" + str(DEPOT / "current/game_platform/node_modules"),
        "--setenv=PLAYWRIGHT_BROWSERS_PATH=" + str(DEPOT / "browsers"),
        "/usr/bin/node", "/run/preview/render.cjs", "/run/preview/app",
    ]


def grid_warnings(spec, pieces, targets):
    warnings = []
    for board in spec.get("boards", []):
        if board["kind"] != "grid":
            continue
        for kind, objects in (("pieces", pieces), ("targets", targets)):
            points = {(p["position"]["x"], p["position"]["y"]) for p in objects
                      if p.get("board") == board["id"] and "x" in p.get("position", {})
                      and not p.get("parent") and not p.get("hand")}
            if len(points) < 3:
                continue
            xs, ys = zip(*points)
            width, height = board["width"] / board["columns"], board["height"] / board["rows"]
            if max(xs) - min(xs) < width and max(ys) - min(ys) < height:
                warnings.append(f'{len(points)} distinct {kind} positions on {board["id"]} fit inside '
                                f'one cell. Check for indices used as x,y instead of board-relative centers.')
    return warnings[:4]


def review_input(spec, cover, snapshots, *, viewport=None):
    sizes = (viewport,) if viewport is not None else GAMEPLAY_VIEWPORTS
    report = [{"sample": "catalog cover", "size": [256, 144]}]
    for label, message in snapshots.items():
        scene = message["view"]
        pieces = [p for p in scene.get("pieces", []) if not p.get("hidden")]
        controls = scene.get("controls", [])
        warnings = grid_warnings(spec, pieces, scene.get("targets", []))
        for width, height in sizes:
            report.append({"sample": label, "size": [width, height], "pieces": len(pieces),
                           "actionable_pieces": sum(bool(p.get("actions")) for p in pieces),
                           "destinations": len(scene.get("targets", [])), "controls": len(controls),
                           "first_controls": [str(c.get("label", ""))[:60] for c in controls[:4]]})
            if warnings:
                report[-1]["geometry_warnings"] = warnings
    try:
        pictures = render_scenes(spec, list(snapshots.values()), sizes, cover=cover)
        inputs = []
        for description, picture in zip(report, pictures, strict=True):
            inputs.append({"type": "image", "url": "data:image/jpeg;base64," + picture["jpeg"]})
            if "smallest_svg_button_px" in picture:
                description["smallest_svg_button_px"] = picture["smallest_svg_button_px"]
        logger.info("Rendered %d builder previews", len(inputs))
        return report, inputs
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        # A missing browser must not discard otherwise usable rules and presentation.
        logger.warning("Builder preview unavailable (%s)", type(error).__name__)
        return report, []


def render_scenes(spec, scenes, sizes, *, cover=None, runtime_seconds=45):
    # Bind only precomputed scenes to a fixed reducer. Authored JS and rules state
    # stay outside the browser.
    static = {**spec, "ui_code": "const gameUI = {reduce(input) {return {scene:input.view}}};"}
    payload = json.dumps({"document": client_document(static), "cover": cover,
                          "scenes": scenes, "sizes": sizes}).encode()
    if len(payload) > 4_000_000:
        raise ValueError("Preview too large")
    result = subprocess.run(preview_command(runtime_seconds), input=payload, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=runtime_seconds + 5, check=True)
    return json.loads(result.stdout)


def revision_previews(spec, cover, snapshots):
    messages = {label: item["message"] for label, item in snapshots.items()}
    report, images = review_input(spec, cover, messages, viewport=GAMEPLAY_VIEWPORTS[0])
    frames = []
    # The renderer also captures the cover. Retain only positions from the walkthrough.
    for description, image in zip(report[1:], images[1:]):
        label = description["sample"]
        encoded = image["url"].removeprefix("data:image/jpeg;base64,")
        if len(encoded) > 4 * ((MAX_RETAINED_JPEG_BYTES + 2) // 3):
            continue
        try:
            jpeg = base64.b64decode(encoded, validate=True)
        except ValueError:
            continue
        if (len(jpeg) > MAX_RETAINED_JPEG_BYTES or not jpeg.startswith(b"\xff\xd8")
                or not jpeg.endswith(b"\xff\xd9")):
            continue
        message = messages[label]
        scene = json.dumps(message["view"], sort_keys=True, separators=(",", ":"))
        frames.append({"label": label, "viewport": description["size"], "seed": snapshots[label]["seed"],
                       "ply": message["move_count"], "seat": message["my_player_index"],
                       "scene_sha256": hashlib.sha256(scene.encode()).hexdigest(), "jpeg_base64": encoded})
    saved = {frame["label"] for frame in frames}
    missing = [label for label in snapshots if label not in saved]
    status = "unavailable"
    if frames:
        status = "partial" if missing else "complete"
    return {"source": "static_walkthrough_renderer", "status": status, "frames": frames, "missing": missing}
