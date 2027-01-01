"""Materialize the immutable public translation snapshot used by CI and offline builds."""
import gzip
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DIGEST = "1943f8b36427d19531293ec28951a9cc70b6232f709a14897063b4320b409d3d"
URL = "https://buildplay.fun/v2/offline-copy/" + DIGEST
DOWNLOAD_TIMEOUT = 25
DOWNLOAD_BUDGET = 4 * DOWNLOAD_TIMEOUT + 1 + 2 + 4


def fetch():
    cache = ROOT / ".offline-copy.gz"
    if cache.exists() and hashlib.sha256(data := cache.read_bytes()).hexdigest() == DIGEST:
        return data
    # Fast gateway errors can exhaust four tries in seven seconds across
    # every CI shard. Allow a longer recovery window only for transient HTTP
    # failures, keeping slow downloads within the original timeout budget.
    deadline = time.monotonic() + DOWNLOAD_BUDGET
    delays = (1, 2, 4, 8, 16, 32)
    for attempt in range(len(delays) + 1):
        try:
            timeout = max(1, min(DOWNLOAD_TIMEOUT, deadline - time.monotonic()))
            with urllib.request.urlopen(URL, timeout=timeout) as response:
                data = response.read(1_000_000)
            if hashlib.sha256(data).hexdigest() != DIGEST:
                raise ValueError("Offline copy digest mismatch")
            cache.write_bytes(data)
            return data
        except (OSError, ValueError) as exc:
            transient = isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 500, 502, 503, 504)
            if attempt >= (len(delays) if transient else 3) or time.monotonic() + delays[attempt] >= deadline:
                raise
            time.sleep(delays[attempt])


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

    # Use the same pinned translations on the first offline login without
    # making every visitor download the entire game and site vocabulary.
    ui = ROOT / "frontends/portal/src/ui"
    login = "\n".join((ui / name).read_text() for name in (
        "AccountDialog.tsx", "GoogleLogin.web.tsx", "SafariLogin.tsx", "PrivacyDialog.tsx",
        "pageLabels.ts", "components.tsx", "bugControl.ts",
    ))
    copy = {text: value for text, value in snapshot["copy"].items() if text in login}
    messages = {
        code: {key: value for key, value in catalog.items()
               if key in login or key.startswith("ui.auth.")}
        for code, catalog in bundled_messages.items()
    }
    write(ROOT / "frontends/portal/src/platform/login-copy.json", {"copy": copy, "messages": messages})


if __name__ == "__main__":
    restore()
