"""CI integration check using the just-built Portal and browser-shard Chromium."""
import base64
import io
import json
import re
from subprocess import run
from unittest.mock import patch

from PIL import Image

from game_platform import game_builder_materials as materials, game_builder_preview as preview
from game_platform.declarative_ui import client_document
from game_platform.tests.helpers import Api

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


def check_match_board_preview():
    api = Api()
    alice, bob = api.new_user("Alice"), api.new_user("Bob")
    game = api.create_game({**draft, "client_code": client_document(draft["declarative_ui"])}, alice)
    match_id = api.new_match(owner=alice, game_id=game["id"], joiners=[bob])
    store = api.platform._store
    match = store.get_match(match_id)
    assert match is not None and match.invite_code is not None
    code = match.invite_code
    path = f"/match/{code}"
    invite = store.get_invite(code)

    def image_from_link():
        html = api.client.get(path)
        assert html.status_code == 200
        image_tag = re.search(r'og:image" content="([^"]+)', html.text)
        assert image_tag is not None
        image_url = image_tag[1]
        response = api.client.get(image_url, headers={"User-Agent": "facebookexternalhit/1.1"})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "image/jpeg"
        image = Image.open(io.BytesIO(response.content)).convert("RGB")
        assert image.size == (1200, 630)
        return image_url, image

    with patch.object(preview, "preview_command", return_value=command), patch.object(
            preview.subprocess, "run", run_with_diagnostics):
        opening_url, opening = image_from_link()
        for cell in (0, 3, 1, 4, 2):
            match = store.get_match(match_id)
            assert match is not None and match.turn_of_player_indices
            seat = next(iter(match.turn_of_player_indices))
            api.ok("POST", f"/matches/{match_id}/moves", as_user=match.seats[seat].user_id,
                   json={"move": {"cell": cell}})
        match = store.get_match(match_id)
        assert match is not None and match.status == "over"
        final_url, final = image_from_link()
    assert opening_url != final_url
    assert opening.tobytes() != final.tobytes()
    # The winning board has both the lime X and pink O from the game's renderer.
    pixels = final.tobytes()
    colors = set(zip(pixels[::3], pixels[1::3], pixels[2::3], strict=True))
    assert any(g > 200 and r < 200 and b < 150 for r, g, b in colors)
    assert any(r > 225 and g < 185 and b > 170 for r, g, b in colors)
    assert store.get_invite(code) == invite


check_match_board_preview()
