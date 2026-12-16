"""Apply reviewed carousel covers through the game metadata PATCH endpoint."""

import argparse
import hashlib
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]

RETRYABLE = {409, 429, 502, 503, 504}


class RequestFailed(Exception):
    def __init__(self, method, status):
        super().__init__(f"{method} failed with HTTP {status}")
        self.status = status


def request(base, path, *, payload=None, raw=False):
    # Catalog-provided image paths must resolve under the configured origin.
    if not path.startswith("/games/") and path != "/openapi.json":
        raise ValueError("Unexpected URL from game API")
    method = "GET" if payload is None else "PATCH"
    req = Request(
        base + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urlopen(req, timeout=40) as response:
            return response.read() if raw else json.load(response)
    except HTTPError as exc:
        # Validation error responses may include submitted content or credentials.
        raise RequestFailed(method, exc.code) from None


def image_for(entry):
    source = Path(entry["source"])
    if source.suffix == ".json":
        return json.loads(source.read_text())["images"][0]
    return {"caption": entry["caption"], "svg": source.read_text()}


def update_cover(base, entry, *, secret):
    path = "/games/" + entry["id"]
    image = image_for(entry)
    digest = hashlib.sha256(image["svg"].encode()).hexdigest()

    current = request(base, path)
    current_svg = request(base, current["cover_url"], raw=True)
    current_digest = hashlib.sha256(current_svg).hexdigest()
    if current_digest == digest:
        return "current"
    if current_digest != entry["previous_sha256"]:
        return "changed since review"
    if secret is None:
        return "ready"

    updated = request(base, path, payload={
        "game_addition_request_id_and_secret": secret,
        "cover": image,
    })
    if updated["version"] != current["version"] or updated["cover_url"] == current["cover_url"]:
        raise ValueError("Cover update did not retain the gameplay version and refresh the URL")
    published_svg = request(base, updated["cover_url"], raw=True)
    if hashlib.sha256(published_svg).hexdigest() != digest:
        raise ValueError("Published SVG differs from the reviewed cover")
    return "updated"


def publish(base, entries, *, secret):
    schema = request(base, "/openapi.json")
    properties = schema["paths"]["/games/{game_id}"]["patch"]["requestBody"]["content"]["application/json"]["schema"]["properties"]
    if "cover" not in properties:
        raise ValueError("Deploy the cover-only PATCH API before publishing the reviewed covers")

    counts = {}
    for entry in entries:
        name = entry["name"]
        for attempt in range(4):
            try:
                status = update_cover(base, entry, secret=secret)
                break
            except RequestFailed as exc:
                if exc.status == 404:
                    status = "unavailable"
                    break
                if exc.status not in RETRYABLE or attempt == 3:
                    status = str(exc)
                    break
            except (TimeoutError, URLError):
                if attempt == 3:
                    status = "unreachable"
                    break
            except ValueError as exc:
                status = str(exc)
                break
            time.sleep(2 ** attempt)
        counts[status] = counts.get(status, 0) + 1
        print(f"{status}  {name}", flush=True)
    print(json.dumps(counts, sort_keys=True))
    valid = {"updated", "current"} if secret else {"ready", "current"}
    return 0 if counts.keys() <= valid else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--base-url", default="https://buildplay.fun")
    parser.add_argument("--config", type=Path, help="Private deployment configuration for applying covers")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--game-id", action="append", help="Review or publish only these game IDs")
    args = parser.parse_args()
    address = urlsplit(args.base_url)
    if address.scheme != "https" and address.hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("a remote API requires HTTPS")
    secret = None
    if args.apply:
        if args.config is None:
            parser.error("--apply requires --config")
        secret = json.loads(args.config.read_text()).get("master_password")
        if not isinstance(secret, str) or not secret:
            parser.error("the private configuration must contain a master password")
    entries = json.loads(args.manifest.read_text())
    for entry in entries:
        entry["source"] = str(args.manifest.resolve().parent / entry["source"])
    if args.game_id:
        entries = [entry for entry in entries if entry["id"] in args.game_id]
        if len(entries) != len(set(args.game_id)):
            parser.error("game IDs must be in the review manifest")
    raise SystemExit(publish(args.base_url.rstrip("/"), entries, secret=secret))


if __name__ == "__main__":
    main()
