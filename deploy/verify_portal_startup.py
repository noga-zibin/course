"""Verify Portal startup over HTTP through the same routes used by browsers."""

import argparse
from html.parser import HTMLParser
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

# This synthetic code exercises the match HTML route without opening a match.
MATCH_SHELL = "/match/buildplaydeploymentsmokecheck"
STATIC_SCRIPT = re.compile(r"/static/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_.-]+\.js(?:\?[A-Za-z0-9_.=&%-]+)?")
JAVASCRIPT_TYPES = {
    "application/javascript", "text/javascript", "application/ecmascript", "text/ecmascript",
}


class ScriptSources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            src = dict(attrs).get("src")
            if src is not None:
                self.urls.append(src)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify_startup(origin, revision):
    opener = build_opener(NoRedirect())

    def read(path, media_types):
        request = Request(origin + path, headers={"Cache-Control": "no-cache"})
        try:
            with opener.open(request, timeout=15) as response:
                media_type = response.headers.get_content_type()
                if response.status != 200 or media_type not in media_types:
                    raise ValueError(f"{path} returned HTTP {response.status} with {media_type}")
                body = response.read()
        except OSError as error:
            raise ValueError(f"{path} could not be loaded ({error})") from error
        if not body.strip():
            raise ValueError(f"{path} returned an empty response")
        return body

    def manifest(name):
        return json.loads(read("/static/app/" + name + ".json", {"application/json"}))

    if manifest("version")["commit"] != revision:
        raise ValueError("The public web build does not match the expected revision")
    page = ScriptSources()
    page.feed(read(MATCH_SHELL, {"text/html"}).decode())
    page.close()
    entry = manifest("entry")
    current = entry["scripts"]
    if not current or not set(current).issubset(page.urls):
        raise ValueError("The match page is missing current Portal entry scripts")
    retained = manifest("previous-entry")["scripts"]
    scripts = dict.fromkeys(page.urls + retained)
    for url in scripts:
        if not STATIC_SCRIPT.fullmatch(url):
            raise ValueError("The Portal referenced an unexpected script URL")
        read(url, JAVASCRIPT_TYPES)
    for url in dict.fromkeys(current + retained + entry.get("chunks", [])):
        if not STATIC_SCRIPT.fullmatch(url) or "?" in url:
            raise ValueError("The Portal referenced an unexpected bundle URL")
        try:
            with opener.open(origin + url + ".map", timeout=15):
                raise ValueError(f"A Portal source map is publicly served at {url}.map")
        except HTTPError as error:
            if error.code not in {403, 404}:
                raise ValueError(f"Unexpected HTTP {error.code} while checking Portal source-map privacy") from error
    if manifest("version")["commit"] != revision:
        raise ValueError("The public web build changed during startup verification")
    return len(scripts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("--retry", action="store_true", help="Retry briefly before rollback")
    args = parser.parse_args()
    attempts = 3 if args.retry else 1
    for attempt in range(attempts):
        try:
            count = verify_startup("https://buildplay.fun", args.revision)
        except (ValueError, OSError, KeyError, TypeError) as error:
            failure = f"Portal startup verification failed: {error}"
            if attempt == attempts - 1:
                raise SystemExit(failure) from None
            print(failure, flush=True)
            time.sleep(3)
        else:
            print(f"Verified {count} current and retained Portal startup scripts through the public match route.")
            break
