"""CI integration check using the just-built Portal and browser-shard Chromium."""
import base64
import io
import json
from subprocess import run
from unittest.mock import patch

from PIL import Image

from game_platform import game_builder_materials as materials, game_builder_preview as preview

draft = json.loads((preview.ROOT / "games/declarative/tictactoe.json").read_text())
cover = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9">'
         '<rect width="16" height="9" fill="#ff5500"/></svg>')
sample = materials.complete(draft, materials.rehearse(draft), ["Goal", "One", "Two", "Three", "Win"],
                            cover_svg=cover)
scenes = sample["_review_scenes"]
command = ["node", str(preview.ROOT / "game_builder_preview.cjs"), str(preview.ROOT / "static/app")]
# Deliberately break the source after rehearsal. Preview must render the prepared
# scenes using only the fixed adapter, without invoking the authored code.
spec = {**draft["declarative_ui"], "ui_code": "throw new Error('unexpected code execution')"}
def run_with_diagnostics(*args, **kwargs):
    return run(*args, **{**kwargs, "stderr": None})


with patch.object(preview, "preview_command", return_value=command), patch.object(
        preview.subprocess, "run", run_with_diagnostics):
    report, inputs = preview.review_input(spec, cover, scenes)
sizes = [[390, 844], [844, 390], [820, 1180], [1180, 820]]
expected = [("catalog cover", [256, 144])]
expected.extend((sample, size) for sample in scenes for size in sizes)
assert [(item["sample"], item["size"]) for item in report] == expected, report
shots = {}
for item, attachment in zip(report, inputs, strict=True):
    picture = Image.open(io.BytesIO(base64.b64decode(attachment["url"].split(",")[1])))
    assert list(picture.size) == item["size"]
    if item["sample"] == "catalog cover":
        assert picture.getpixel((128, 72))[0] > 240
    else:
        assert picture.getcolors(maxcolors=50) is None, item
    if item["sample"] in {"opening", "finish"}:
        shots[item["sample"], tuple(item["size"])] = picture.tobytes()
for size in sizes:
    assert shots["opening", tuple(size)] != shots["finish", tuple(size)]
