import json
from pathlib import Path
from dataclasses import replace
from game_platform.avatars import (
    STORE_AVATAR_IDS,
    USER_AVATARS,
    COMPUTER_AVATARS,
    computer_avatar,
)
from game_platform.service import GamePlatform
from game_platform.store import InMemoryStore


def test_original_avatar_paths_remain_distinct_and_resolvable():
    root = Path(__file__).resolve().parents[1]
    assert len(set(USER_AVATARS)) == 990
    assert len(STORE_AVATAR_IDS) == 10
    assert len(set(COMPUTER_AVATARS)) == 10
    original = json.loads((root / "static/avatars/manifest.json").read_text())
    assert all(item["pixels"] == 96 for item in original)
    assert {"/static/avatars/" + row["file"] for row in original if row["id"] not in STORE_AVATAR_IDS} == set(
        (*USER_AVATARS, *COMPUTER_AVATARS))


def test_store_avatars_are_never_assigned_at_random():
    manifest = json.loads((Path(__file__).resolve().parents[1] / "static/avatars/manifest.json").read_text())
    pictures = {item["id"]: "/static/avatars/" + item["file"] for item in manifest}
    store_pictures = {pictures[item_id] for item_id in STORE_AVATAR_IDS}
    assert len(store_pictures) == 10
    assert not store_pictures & set(USER_AVATARS)


def test_assignment_persists_and_provider_photo_is_replaced():
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    user = platform.create_user(display_name='Guest')
    assert user.picture_url in USER_AVATARS
    provider = platform.create_user(display_name='Provider', picture_url='https://example.com/photo.png')
    assert provider.picture_url in USER_AVATARS
    # A provider picture already stored on a record is the user's own: the
    # startup backfill no longer discards it (core bundle design fix).
    store.put_user(replace(provider, picture_url='https://example.com/photo.png'))
    GamePlatform(store=store)
    assert store.get_user(provider.id).picture_url == 'https://example.com/photo.png'
    store.put_user(provider)
    GamePlatform(store=store)
    assert store.get_user(user.id).picture_url == user.picture_url
    assert store.get_user(provider.id).picture_url == provider.picture_url
    store.put_user(replace(user, picture_url=''))
    GamePlatform(store=store)
    saved = store.get_user(user.id).picture_url
    assert saved in USER_AVATARS
    GamePlatform(store=store)
    assert store.get_user(user.id).picture_url == saved
    assert computer_avatar('computer-2') == computer_avatar('computer-2')


def test_existing_google_photo_is_preserved_at_startup():
    # Core bundle design fix: the startup backfill fills only missing
    # pictures; it never overwrites a provider picture or a catalog choice.
    store = InMemoryStore()
    platform = GamePlatform(store=store)
    user = platform.create_user(display_name='Existing Google user')
    store.put_user(replace(user, picture_url='https://lh3.googleusercontent.com/old-photo'))
    GamePlatform(store=store)
    assert store.get_user(user.id).picture_url == 'https://lh3.googleusercontent.com/old-photo'
    GamePlatform(store=store)
    assert store.get_user(user.id).picture_url == 'https://lh3.googleusercontent.com/old-photo'
