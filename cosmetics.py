"""The cosmetics sold in the token store. Ids are saved on users, so an id is never
reused or renamed.

The profile pictures set aside for the store (STORE_AVATAR_IDS in avatars.py) are sold
here as "avatar" cosmetics. A user's own picture_url (from their provider or the random
assignment) is never replaced by a purchase: the bought avatar is shown instead while
it is worn."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from game_platform import avatars
from game_platform.avatars import STORE_AVATAR_IDS
from game_platform.models import User

CosmeticKind = Literal["frame", "name_color", "name_effect", "avatar", "background"]

AVATAR_PRICE = 20


@dataclass(frozen=True, kw_only=True)
class Cosmetic:
    id: str
    kind: CosmeticKind
    name: str
    price: int
    # The text color for name colors.
    color: str = ""
    # The picture for avatars.
    picture: str = ""
    rarity: str = ""
    available: bool = True


_MANIFEST = json.loads((Path(__file__).parent / "static/avatars/manifest.json").read_text())

_FRAMES = (
    Cosmetic(id="frame-bronze", kind="frame", name="Bronze frame", price=20, rarity="Common"),
    Cosmetic(id="frame-linen", kind="frame", name="Linen stitch", price=25, rarity="Common"),
    Cosmetic(id="frame-rope", kind="frame", name="Sailor’s knot", price=30, rarity="Common"),
    Cosmetic(id="frame-mint", kind="frame", name="Mint enamel", price=30, rarity="Common"),
    Cosmetic(id="frame-ink", kind="frame", name="Blueberry ink", price=35, rarity="Common"),
    Cosmetic(id="frame-silver", kind="frame", name="Silver frame", price=50, rarity="Uncommon"),
    Cosmetic(id="frame-blossom", kind="frame", name="Peach blossom", price=75, rarity="Uncommon"),
    Cosmetic(id="frame-bamboo", kind="frame", name="Bamboo grove", price=65, rarity="Uncommon"),
    Cosmetic(id="frame-tide", kind="frame", name="Ocean tide", price=75, rarity="Uncommon"),
    Cosmetic(id="frame-honey", kind="frame", name="Honeycomb", price=70, rarity="Uncommon"),
    Cosmetic(id="frame-gold", kind="frame", name="Gold frame", price=100, rarity="Rare"),
    Cosmetic(id="frame-frost", kind="frame", name="Snow day", price=125, rarity="Rare"),
    Cosmetic(id="frame-flame", kind="frame", name="Cozy flame", price=200, rarity="Legendary"),
    Cosmetic(id="frame-aurora", kind="frame", name="Aurora ribbon", price=200, rarity="Rare"),
    Cosmetic(id="frame-storm", kind="frame", name="Thundercloud", price=175, rarity="Rare"),
    Cosmetic(id="frame-platinum", kind="frame", name="Platinum frame", price=150, rarity="Rare"),
    Cosmetic(id="frame-orbit", kind="frame", name="Starry night", price=250, rarity="Legendary"),
    Cosmetic(id="frame-eclipse", kind="frame", name="Moon garden", price=300, rarity="Legendary"),
    Cosmetic(id="frame-phoenix", kind="frame", name="Sunbird wings", price=350, rarity="Legendary"),
    Cosmetic(id="frame-dragon", kind="frame", name="Jade dragon", price=400, rarity="Legendary"),
    Cosmetic(id="frame-crystal-bloom", kind="frame", name="Crystal bloom", price=200, rarity="Super Rare"),
    Cosmetic(id="frame-lunar-moth", kind="frame", name="Lunar moth", price=200, rarity="Super Rare"),
    Cosmetic(id="frame-koi-current", kind="frame", name="Koi current", price=200, rarity="Super Rare"),
    Cosmetic(id="frame-cloud-castle", kind="frame", name="Cloud castle", price=200, rarity="Super Rare"),
    Cosmetic(id="frame-enchanted-ivy", kind="frame", name="Enchanted ivy", price=200, rarity="Super Rare"),
)

_BACKGROUND_CATALOG = json.loads((Path(__file__).parent / "static/backgrounds/catalog.json").read_text())
_BACKGROUNDS = tuple(Cosmetic(id=item["id"], kind="background", name=item["name"],
    price=item["price"], picture="/static/backgrounds/" + item["file"], rarity=item["rarity"])
    for item in _BACKGROUND_CATALOG)


_NAME_COLORS = (
    Cosmetic(id="name-ember", kind="name_color", name="Ember name", price=30, color="#ff7a45", rarity="Common"),
    Cosmetic(id="name-aqua", kind="name_color", name="Aqua name", price=30, color="#4fd1c5", rarity="Common"),
    Cosmetic(id="name-violet", kind="name_color", name="Violet name", price=30, color="#b794f4", rarity="Common"),
)

_NAME_EFFECTS = (
    Cosmetic(id="effect-serif", kind="name_effect", name="Classic serif", price=25, rarity="Common"),
    Cosmetic(id="effect-rounded", kind="name_effect", name="Carbon bold", price=35, rarity="Common"),
    Cosmetic(id="effect-shadow", kind="name_effect", name="Obsidian relief", price=50, rarity="Uncommon"),
    Cosmetic(id="effect-signature", kind="name_effect", name="Signature", price=50, rarity="Uncommon"),
    Cosmetic(id="effect-typewriter", kind="name_effect", name="Typewriter", price=60, rarity="Uncommon"),
    Cosmetic(id="effect-spaced", kind="name_effect", name="Wide screen", price=60, rarity="Uncommon"),
    Cosmetic(id="effect-outline", kind="name_effect", name="Ice engraving", price=75, rarity="Uncommon"),
    Cosmetic(id="effect-glow", kind="name_effect", name="Soft glow", price=75, rarity="Rare"),
    Cosmetic(id="effect-neon", kind="name_effect", name="Neon glow", price=175, rarity="Rare"),
    Cosmetic(id="effect-sunset", kind="name_effect", name="Sunset chrome", price=125, rarity="Rare"),
    Cosmetic(id="effect-arcade", kind="name_effect", name="Phosphor", price=125, rarity="Rare"),
    Cosmetic(id="effect-electric", kind="name_effect", name="Chromatic split", price=150, rarity="Rare"),
    Cosmetic(id="effect-pulse", kind="name_effect", name="Prismatic foil", price=150, rarity="Legendary"),
    Cosmetic(id="effect-royal", kind="name_effect", name="Royal lettering", price=250, rarity="Legendary"),
    Cosmetic(id="effect-aurora", kind="name_effect", name="Aurora drift", price=300, rarity="Legendary"),
    Cosmetic(id="effect-inferno", kind="name_effect", name="Inferno script", price=300, rarity="Legendary"),
    Cosmetic(id="effect-cosmic", kind="name_effect", name="Hologram", price=350, rarity="Legendary"),
    Cosmetic(id="effect-moonstone", kind="name_effect", name="Moonstone", price=200, rarity="Super Rare"),
    Cosmetic(id="effect-opal", kind="name_effect", name="Opal ink", price=200, rarity="Super Rare"),
    Cosmetic(id="effect-rose-quartz", kind="name_effect", name="Rose quartz", price=200, rarity="Super Rare"),
    Cosmetic(id="effect-jade", kind="name_effect", name="Jade engraving", price=200, rarity="Super Rare"),
    Cosmetic(id="effect-frosted", kind="name_effect", name="Frosted glass", price=200, rarity="Super Rare"),
)

def _avatar_name(item: dict) -> str:
    return item["animal"].capitalize()


_LEGACY_AVATARS = tuple(
    Cosmetic(
        id=f"avatar-{item['id']}",
        kind="avatar",
        name=_avatar_name(item),
        price=AVATAR_PRICE,
        picture="/static/avatars/" + item["file"],
        available=False,
    )
    for item in _MANIFEST
    if item["id"] in STORE_AVATAR_IDS
)

_SHOP_AVATARS = json.loads((Path(__file__).parent / "static/avatars/shop/catalog.json").read_text())
_AVATARS = tuple(
    Cosmetic(id=item["id"], kind="avatar", name=item["name"], price=item["price"],
             picture="/static/avatars/shop/" + item["file"], rarity=item["rarity"])
    for item in _SHOP_AVATARS
)

# Retired ids still resolve for purchases already owned, worn or merged. Only the
# new collection is offered in the catalog; account pictures are never migrated.
COSMETICS = (*_BACKGROUNDS, *_FRAMES, *_NAME_COLORS, *_NAME_EFFECTS, *_AVATARS, *_LEGACY_AVATARS)

_BY_ID = {cosmetic.id: cosmetic for cosmetic in COSMETICS}


def catalog():
    shop = avatars.current.shop
    if shop is None:
        return COSMETICS
    return (*_BACKGROUNDS, *_FRAMES, *_NAME_COLORS, *_NAME_EFFECTS, *shop.values(), *_LEGACY_AVATARS)


def find_cosmetic(cosmetic_id: str) -> Cosmetic | None:
    shop = avatars.current.shop
    if shop is not None and cosmetic_id in shop:
        return shop[cosmetic_id]
    return _BY_ID.get(cosmetic_id)


def worn_cosmetic(user: User, kind: CosmeticKind) -> Cosmetic | None:
    """The cosmetic of [kind] that [user] is wearing, if any."""
    for cosmetic_id in user.equipped_cosmetic_ids:
        cosmetic = find_cosmetic(cosmetic_id)
        if cosmetic is not None and cosmetic.kind == kind:
            return cosmetic
    return None


def display_picture(user: User) -> str:
    """The picture other people see for [user]: the avatar they wear, else their own."""
    avatar = worn_cosmetic(user, "avatar")
    return avatar.picture if avatar is not None else user.picture_url


def public_appearance(user: User) -> dict[str, str]:
    """Only the currently worn look, shared by profiles and compact player rows."""
    return {
        "picture_url": display_picture(user),
        "frame": worn_frame_id(user),
        "name_color": worn_name_color(user),
        "name_effect": worn_name_effect(user),
        "background": worn_background(user),
    }


def merged_cosmetics(into: User, source: User) -> tuple[tuple[str, ...], tuple[str, ...], int]:
    """What the surviving account [into] holds once [source] is merged into it: the
    cosmetics it owns, the cosmetics it wears (its own wear wins for each kind), and the
    tokens refunded for a cosmetic both accounts bought, since the survivor can own it once."""
    owned = tuple(dict.fromkeys((*into.owned_cosmetic_ids, *source.owned_cosmetic_ids)))
    taken = {_kind_of(worn) for worn in into.equipped_cosmetic_ids}
    worn = tuple(dict.fromkeys((
        *into.equipped_cosmetic_ids,
        *(item for item in source.equipped_cosmetic_ids if _kind_of(item) not in taken),
    )))
    refund = sum(
        cosmetic.price
        for cosmetic_id in source.owned_cosmetic_ids
        if cosmetic_id in into.owned_cosmetic_ids
        and (cosmetic := find_cosmetic(cosmetic_id)) is not None
    )
    return owned, worn, refund


def _kind_of(cosmetic_id: str) -> str | None:
    cosmetic = find_cosmetic(cosmetic_id)
    return cosmetic.kind if cosmetic is not None else None


def worn_frame_id(user: User) -> str:
    frame = worn_cosmetic(user, "frame")
    return frame.id if frame is not None else ""


def worn_name_color(user: User) -> str:
    name_color = worn_cosmetic(user, "name_color")
    return name_color.color if name_color is not None else ""


def worn_name_effect(user: User) -> str:
    effect = worn_cosmetic(user, "name_effect")
    return effect.id if effect is not None else ""


def worn_background(user: User) -> str:
    background = worn_cosmetic(user, "background")
    return background.picture if background is not None else ""


SHOP_COLLECTIONS = tuple(json.loads((Path(__file__).parent / "frontends/portal/assets/shop-collections.json").read_text()))
