"""Decode a single attachment for Codex in the agent environment."""
import base64
from contextlib import closing
import io
import json
import os
import sys

from PIL import Image, ImageOps
import pypdfium2 as pdfium


def convert(item):
    raw = base64.b64decode(item["data"], validate=True)
    mime = item["mime"]

    def image_input(image):
        image.thumbnail((1800, 1800))
        image = ImageOps.exif_transpose(image)
        background = Image.new("RGB", image.size, "white")
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.getchannel("A"))
        output = io.BytesIO()
        background.save(output, format="JPEG", quality=88)
        return {"type": "image", "url": "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")}

    try:
        if mime == "application/pdf":
            with closing(pdfium.PdfDocument(raw)) as document:
                result = []
                for index in range(min(len(document), 3)):
                    with closing(document[index]) as page:
                        if (longest := max(page.get_size())) <= 0:
                            continue
                        with closing(page.render(scale=min(3, 1800 / longest))) as bitmap:
                            result.append(image_input(bitmap.to_pil()))
                if len(document) > 3:
                    result.append({"type": "text", "text": "[Only the first three PDF pages were included.]"})
                return result or [{"type": "text", "text": "[The PDF contains no readable pages.]"}]
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 25_000_000:
                return [{"type": "text", "text": "[Image dimensions are too large. Ask for a smaller image.]"}]
            return [image_input(image)]
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError):
        return [{"type": "text", "text": "[Could not decode this attachment. Ask the player to resend it.]"}]


def main():
    # Load codecs before dropping privileges. Parse private input only afterwards.
    Image.init()
    if sys.platform == "linux":
        import pwd
        import resource
        if os.geteuid() == 0:
            nobody = pwd.getpwnam("nobody")
            os.setgroups([])
            os.setgid(nobody.pw_gid)
            os.setuid(nobody.pw_uid)
        for key, limit in ((resource.RLIMIT_AS, 768 * 1024 * 1024),
                           (resource.RLIMIT_CPU, 10), (resource.RLIMIT_CORE, 0)):
            hard = resource.getrlimit(key)[1]
            cap = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
            resource.setrlimit(key, (cap, cap))
    json.dump(convert(json.load(sys.stdin)), sys.stdout)


if __name__ == "__main__":
    main()
