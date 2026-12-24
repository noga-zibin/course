"""Cosmetic avatars: independent of seeded gameplay randomness."""
import hashlib
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from game_platform.read_cache import ReadCache
import json
import secrets
from pathlib import Path

_CATALOG = json.loads((Path(__file__).parent / "static/avatars/manifest.json").read_text())

# Profile pictures kept back for the token store: they are never handed out at random,
# and the store is the only way to get them (see cosmetics.py).
STORE_AVATAR_IDS = (
    "puppy-natural-classic-happy",
    "bird-ocean-party-hat-happy",
    "cat-lilac-flower-happy",
    "bunny-sage-bow-tie-happy",
    "fox-apricot-head-bow-happy",
    "bear-natural-classic-open",
    "panda-ocean-party-hat-open",
    "frog-lilac-flower-open",
    "penguin-sage-bow-tie-open",
    "otter-apricot-head-bow-open",
)
USER_AVATARS = tuple(
    "/static/avatars/" + item["file"]
    for item in _CATALOG
    if item["kind"] == "user" and item["id"] not in STORE_AVATAR_IDS
)
STORE_AVATARS = tuple(
    "/static/avatars/" + item["file"]
    for item in _CATALOG
    if item["id"] in STORE_AVATAR_IDS
)
COMPUTER_AVATARS = tuple("/static/avatars/" + item["file"] for item in _CATALOG if item["kind"] == "computer")

def random_user_avatar() -> str:
    return secrets.choice(current.users)

def computer_avatar(identity: str) -> str:
    index = sum(ord(char) for char in identity)
    return current.computers[index % len(current.computers)]


def user_avatar(picture_url: str) -> str:
    """Only free images are assignable during signup."""
    if picture_url in current.users:
        return picture_url
    return random_user_avatar()


def picture_name(picture_url: str) -> str:
    file = picture_url.removeprefix("/static/avatars/")
    image = current.images.get(file)
    if image and image.name.strip():
        return image.name.strip()
    return Path(file).stem.replace("-", " ").capitalize()


# Saved pictures are stable paths, including after a new PNG replaces an old one.
# Retired items stay resolvable. Only enabled, non-store pictures can be assigned.
class Image(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,94}$")
    kind: Literal["computer", "user", "shop"]
    file: str = Field(pattern=r"^(users|computers|shop)/([a-z0-9-]+/)?[a-z0-9-]+\.png$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=32, le=3_000_000)
    enabled: bool = True
    name: str = Field(default="", max_length=80)
    animal: str = ""
    rarity: Literal["", "Common", "Uncommon", "Rare", "Super Rare", "Legendary"] = ""
    price: int = Field(default=0, le=1_000_000, ge=0)


@dataclass(frozen=True)
class Catalog:
    users: tuple
    computers: tuple
    images: dict
    blobs: object = None
    shop: dict | None = None


current = Catalog(USER_AVATARS, COMPUTER_AVATARS, {})
_cache = ReadCache(max_bytes=48 * 1024**2, refresh_seconds=float("inf"))


def configure(items, blobs):
    from game_platform.cosmetics import Cosmetic, _AVATARS
    global current
    old = current
    files, ids, free, bots, shop = {}, set(), [], [], {}
    known = {row["id"]: row["file"] for row in _CATALOG}
    known.update({item.id: item.picture.removeprefix("/static/avatars/") for item in _AVATARS})
    known.update({entry.id: entry.file for entry in old.images.values()})
    folders = {"user": "users/", "computer": "computers/", "shop": "shop/"}
    for raw in items:
        row = Image.model_validate(raw)
        if (row.file in files or row.id in ids or not row.file.startswith(folders[row.kind])
                or known.get(row.id, row.file) != row.file):
            raise ValueError("Avatar IDs, folders and paths must be stable and unique")
        files[row.file] = row
        ids.add(row.id)
        url = "/static/avatars/" + row.file
        if row.kind == "shop":
            if (not row.id.startswith("avatar-") or row.id.removeprefix("avatar-") in STORE_AVATAR_IDS
                    or not row.name.strip() or not row.rarity or not row.price):
                raise ValueError("Incomplete shop item")
            shop[row.id] = Cosmetic(id=row.id, kind="avatar", name=row.name, picture=url,
                                    price=row.price, rarity=row.rarity, available=row.enabled)
        elif row.enabled and row.id not in STORE_AVATAR_IDS:
            (free if row.kind == "user" else bots).append(url)
    if not free or not bots or not known.keys() <= ids:
        raise ValueError("Keep saved IDs and at least one user and computer image")
    current = Catalog(tuple(free), tuple(bots), files, blobs, shop)


def read_png(catalog, row):
    # This path only accepts an entry from the validated manifest. Never look
    # up arbitrary client-provided keys. Hashes are immutable across updates.
    def load():
        parts = []
        for index in range((row.size + 749_999) // 750_000):
            data = catalog.blobs.document(f"{row.sha256}-{index}").get().to_dict()
            parts.append(data["png"])
        raw = b"".join(parts)
        if len(raw) != row.size or hashlib.sha256(raw).hexdigest() != row.sha256 or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid avatar content")
        return raw
    return _cache.get_or_fetch(row.sha256, load)


LOCAL_PATHS = frozenset((*USER_AVATARS, *STORE_AVATARS, *COMPUTER_AVATARS, *(
    "/static/avatars/shop/" + item["file"] for item in
    json.loads((Path(__file__).parent / "static/avatars/shop/catalog.json").read_text())
)))
