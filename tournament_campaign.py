"""Verified Facebook tournament visits, one free entry, and private reporting."""

import unicodedata
from dataclasses import replace
from typing import TypedDict

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from game_platform import app_content
from game_platform.models import TournamentCampaignVisit


class PromotionGroup(TypedDict):
    facebook_group: str
    verified_accounts: int
    registrations: int
    free_entries: int


class FacebookVisit(BaseModel):
    facebook_group: str = Field(min_length=1, max_length=120, strict=True)

    @field_validator("facebook_group")
    @classmethod
    def group_name(cls, value: str) -> str:
        if any(unicodedata.category(char) in {"Cc", "Cf"} for char in value):
            raise ValueError("Invalid Facebook group name")
        name = " ".join(unicodedata.normalize("NFC", value).split())
        if not name:
            raise ValueError("Enter the Facebook group name")
        return name


def promoted_edition(code):
    return app_content.tournaments.facebook_promotions.get(code)


def record_visit(user, row, group, now):
    if row["id"] in user.tournament_campaign_visits:
        return user
    visit = TournamentCampaignVisit(game_code=row["code"], facebook_group=group, verified_at=now)
    game_id = row["game_id"]
    return replace(
        user, tournament_campaign_visits={**user.tournament_campaign_visits, row["id"]: visit},
        saved_game_ids=user.saved_game_ids if game_id in user.saved_game_ids else (*user.saved_game_ids, game_id),
        updated_at=now,
    )


def free_entry(user, row):
    return (user is not None and row.get("tier", "gift_card") == "gift_card"
            and row["id"] in user.tournament_campaign_visits
            and not any(visit.waiver_used_at for visit in user.tournament_campaign_visits.values()))


def record_registration(user, edition, now, *, waived):
    visit = user.tournament_campaign_visits.get(edition)
    if visit is None:
        return user
    return replace(user, tournament_campaign_visits={
        **user.tournament_campaign_visits,
        edition: replace(visit, registered_at=visit.registered_at or now,
                         waiver_used_at=now if waived else visit.waiver_used_at),
    })


def merge_visits(target, source):
    merged = target.copy()
    for edition, visit in source.items():
        current = merged.get(edition)
        if current is None:
            merged[edition] = visit
            continue
        first = visit if visit.verified_at < current.verified_at else current
        merged[edition] = replace(
            first,
            registered_at=min(filter(None, (current.registered_at, visit.registered_at)), default=None),
            waiver_used_at=min(filter(None, (current.waiver_used_at, visit.waiver_used_at)), default=None),
        )
    return merged


def report(store, edition):
    row = store.raw_get(store.ref("tournaments", edition))
    if row is None:
        raise HTTPException(404, "Tournament not found")
    groups: dict[str, PromotionGroup] = {}
    for visit in store.tournament_campaign_visits(edition):
        group = groups.setdefault(visit.facebook_group.casefold(), {
            "facebook_group": visit.facebook_group, "verified_accounts": 0,
            "registrations": 0, "free_entries": 0,
        })
        group["verified_accounts"] += 1
        group["registrations"] += visit.registered_at is not None
        group["free_entries"] += visit.waiver_used_at is not None
    return {"edition": edition, "game_code": row["code"],
            "groups": sorted(groups.values(), key=lambda group: group["facebook_group"].casefold())}
