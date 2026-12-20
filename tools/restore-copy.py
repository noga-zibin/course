"""Materialize the immutable public translation snapshot used by CI and offline builds."""
import gzip
import hashlib
import json
from pathlib import Path
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DIGEST = "c436f69bff274855546e2f6e7d0f89324a0a25ea943a2e05fca9632133199c0f"
URL = "https://buildplay.fun/v2/offline-copy/" + DIGEST


def fetch():
    cache = ROOT / ".offline-copy.gz"
    if cache.exists() and hashlib.sha256(data := cache.read_bytes()).hexdigest() == DIGEST:
        return data
    for attempt in range(4):
        try:
            with urllib.request.urlopen(URL, timeout=25) as response:
                data = response.read(1_000_000)
            if hashlib.sha256(data).hexdigest() != DIGEST:
                raise ValueError("Offline copy digest mismatch")
            cache.write_bytes(data)
            return data
        except (OSError, ValueError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def restore():
    snapshot = json.loads(gzip.decompress(fetch()))
    def write(path, obj):
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bundled_messages = {}
    for code in ("es", "fr", "de", "pt", "ar", "zh", "hi"):
        bundled_messages[code] = snapshot["catalogs"][code]
        write(ROOT / "locales" / (code + ".json"), bundled_messages[code])
    write(ROOT / "frontends/portal/src/platform/ui-copy.json", snapshot["copy"])
    write(ROOT / "frontends/portal/src/platform/ui-messages.json", bundled_messages)


if __name__ == "__main__":
    restore()
