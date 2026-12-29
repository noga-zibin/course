"""Public app presentation from Firestore. No code, URLs or permissions come from these documents."""
import logging

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from game_platform import i18n
from game_platform.game_catalog import game_categories, COMPUTED_CATEGORIES
from game_platform.game_codes import GAME_CODE_PATTERN, MAX_GAME_CODE_LENGTH
from game_platform.match_timing import MatchTiming

logger = logging.getLogger(__name__)
MENU = ("games", "build", "matches", "chats", "calls", "daily-seed", "streak", "leaderboard",
        "record", "notifications", "store", "account", "approvals")
BASE = {row.id: row.title for row in game_categories()}
PlayMode = Literal["randomOpponent", "communityMatch", "tournament"]
GameCode = Annotated[str, Field(pattern=GAME_CODE_PATTERN, max_length=MAX_GAME_CODE_LENGTH)]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    title: str = Field(min_length=1, max_length=96)
    titles: dict[str, str] = {}
    sources: list[str] = Field(default_factory=list, max_length=32)
    visible: bool = True

    @model_validator(mode="after")
    def check_sources(self):
        if not set(self.sources or [self.id]) <= BASE.keys() or len(set(self.sources)) != len(self.sources):
            raise ValueError("Use distinct source categories")
        if any(code not in i18n.LOCALE_CODES or not 1 <= len(text) <= 96
               for code, text in self.titles.items()):
            raise ValueError("Invalid category title")
        return self

    def public(self):
        item = {"id": self.id, "title": self.title}
        if self.titles:
            item["titles"] = self.titles
        if self.sources or self.title != BASE.get(self.id):
            item["custom"] = True
        return item


class Portal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    menu: list[str] = list(MENU)
    hidden: list[str] = []
    newStoreItems: list[Annotated[str, Field(pattern=r"^[a-z0-9-]{1,100}$")]] = Field(
        default_factory=list, max_length=512)
    showSearch: bool = True
    showWelcome: bool = True
    showProposal: bool = True
    showFavorites: bool = True
    showRecent: bool = True
    playModes: dict[PlayMode, bool] = Field(default_factory=dict)
    gamePlayModes: dict[GameCode, dict[PlayMode, bool]] = Field(default_factory=dict)
    carouselPageSize: int = Field(default=10, ge=4, le=40)
    categories: list[Row] = Field(default_factory=lambda: [Row(id=k, title=v) for k, v in BASE.items()],
                                  min_length=1, max_length=64)

    @field_validator("menu", "hidden")
    @classmethod
    def known_items(cls, items):
        if len(set(items)) != len(items) or not set(items) <= set(MENU):
            raise ValueError("Unknown or repeated menu item")
        return items

    @model_validator(mode="after")
    def check(self):
        if len({row.id for row in self.categories}) != len(self.categories) or not any(
                row.visible for row in self.categories):
            raise ValueError("Use unique categories with at least one visible")
        return self

    def settings(self):
        values = self.model_dump(exclude={"categories"})
        values["rollingRows"] = [row.id for row in self.categories
                                 if set(row.sources or [row.id]).intersection(COMPUTED_CATEGORIES)]
        return values


class TournamentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    entry_tokens: int = Field(default=300, ge=0, le=1_000_000)
    gift_card_usd: int = Field(default=20, ge=1, le=2000)
    regular_name: str | None = Field(default=None, min_length=1, max_length=80)
    gift_card_name: str | None = Field(default=None, min_length=1, max_length=80)
    timing: MatchTiming = Field(default_factory=MatchTiming)
    facebook_promotions: dict[GameCode, Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]] = Field(
        default_factory=dict, max_length=64)


portal = Portal()
tournaments = TournamentSettings()


def sources_for(category):
    # Stable editorial source IDs remain accessible for saved links and old apps.
    return next((tuple(row.sources) for row in portal.categories if row.id == category and row.sources),
                (category,))


class Content:
    def __init__(self, client, namespace):
        self.collection = client.collection(namespace + "_app_content")
        self.images = client.collection(namespace + "_avatar_png")
        self.versions = {}
        self.watch = None

    def load(self):
        for doc in self.collection.stream():
            self.apply(doc)

    def apply(self, doc, store=None):
        global portal, tournaments
        if doc.id in self.versions and self.versions[doc.id] == doc.update_time:
            return
        data = doc.to_dict()
        if doc.id == "portal":
            portal = Portal.model_validate(data)
        elif doc.id == "tournaments":
            tournaments = TournamentSettings.model_validate(data)
        elif doc.id == "avatars":
            from game_platform import avatars
            avatars.configure(data["items"], self.images)
        elif doc.id.startswith("locale-") and doc.id[7:] in i18n.LOCALE_CODES:
            code = doc.id[7:]
            i18n.set_catalog(code, data["messages"], data["copy"])
            if store is not None:
                from game_platform.api import _catalog_payload
                _catalog_payload.cache_clear()
                store._public_game_payloads.drop_where(
                    lambda key: key[0] == "i18n-bundle" and (code == "en" or key[1] == code))
        else:
            return
        self.versions[doc.id] = doc.update_time

    def follow(self, store):
        def changed(documents, changes, read_time):
            for doc in documents:
                try:
                    self.apply(doc, store)
                except Exception:
                    # Do not dump document values (or the invalid strings) into logs.
                    logger.error("Invalid app content for %s, retaining previous version", doc.id)
        self.watch = self.collection.on_snapshot(changed)

    def close(self):
        if self.watch is not None:
            self.watch.unsubscribe()
