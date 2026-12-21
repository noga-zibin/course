"""Public carousel reads stay available through refreshes and publication bursts."""

import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch

import pytest

from game_platform.game_catalog import GameCatalog, game_categories
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def setup_catalog():
    store = query_store('carousel-cache')
    api = Api(store=store)
    owner = api.new_user('catalog reader')
    template = store.get_game(api.new_game(owner=owner))
    # Keep the game outside the rolling "new" row so only cache time changes.
    api.platform._clock = lambda: template.created_at + dt.timedelta(days=8)
    clock = [0.0]
    jobs = []
    store._game_catalog_cache.clear()
    store._game_catalog_cache._clock = lambda: clock[0]
    store._game_catalog_cache._submit = jobs.append
    return store, api, owner, template, clock, jobs


@pytest.mark.parametrize("expire_weekly", [False, True])
def test_carousel_cache_is_shared_and_keeps_serving_during_background_refresh(expire_weekly):
    store, api, owner, game, clock, jobs = setup_catalog()
    try:
        # The weekly-player query has its own one-second read cache.
        # Control its clock and scheduler independently so runner load
        # cannot race the assertion on the catalog refresh below.
        read_time = [store._cache._clock()]
        reads = []
        store._cache._clock = lambda: read_time[0]
        store._cache._submit = reads.append
        # A normal edit may both rewrite and remove stored code chunks.
        # Neither operation changes public catalog visibility.
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9"><rect width="16" height="9" fill="blue"/></svg>'
        initial_package = {**game.import_package, "images": [{"caption": "Cover", "svg": svg}]}
        store.put_game_version(replace(game, code=game.code + ' ' * 200_000, import_package=initial_package))
        path = '/v2/games/carousels/miscellaneous'
        before = api.ok('GET', path)
        assert before['items'][0]['name'] == game.name
        cover_url = before['items'][0]['cover_url']
        assert cover_url.startswith(f'/games/{game.id}/versions/{game.version}/cover?v=')
        assert api.client.get(cover_url).text == svg
        assert 'images' not in store.game_catalog().games[game.id].import_package
        with patch.object(store, '_run_query', wraps=store._run_query) as query:
            # Account and language headers cannot cause another catalog load.
            assert api.ok('GET', path, as_user=owner) == before
            assert api.client.get(path, headers={'Accept-Language':'es'}).json() == before
            new_svg = svg.replace('blue', 'red')
            package = {**initial_package, "images": [{"caption": "Cover", "svg": new_svg}]}
            store.put_game_version(replace(game, name='Updated catalog title', import_package=package))
            assert api.ok('GET', path) == before
            clock[0] = 179
            assert api.ok('GET', path) == before
            assert not jobs
            query.assert_not_called()

            clock[0] = 181
            if expire_weekly:
                read_time[0] += 2
            assert api.ok('GET', path) == before
            assert len(jobs) == 1
            loading, release = threading.Event(), threading.Event()
            run_query = store._run_query

            def blocked_refresh(*args, **kwargs):
                loading.set()
                assert release.wait(5)
                return run_query(*args, **kwargs)

            with patch.object(store, '_run_query', side_effect=blocked_refresh):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    refresh = pool.submit(jobs.pop())
                    assert loading.wait(5)
                    try:
                        # The refresh is waiting on Firestore, but cached API
                        # requests and other category pages still complete.
                        assert api.ok('GET', path) == before
                        assert api.ok('GET', '/v2/games/carousels/new')['items'] == []
                        assert not jobs
                    finally:
                        release.set()
                    refresh.result(timeout=5)
            refreshed = api.ok('GET', path)['items'][0]
            assert refreshed['name'] == 'Updated catalog title'
            assert refreshed['version'] == game.version
            assert refreshed['cover_url'] != cover_url
            assert api.client.get(refreshed['cover_url']).text == new_svg
            assert [call.args[0] for call in query.call_args_list] == ['games']
            # The same cache also schedules individual document reads.
            # Execute all scheduled work and count the actual queries.
            for refresh_read in reads:
                refresh_read()
            expected = ['games', 'weekly_players'] if expire_weekly else ['games']
            assert [call.args[0] for call in query.call_args_list] == expected
    finally:
        api.client.close()
        store.close()


def test_failed_carousel_refresh_retains_the_last_response_and_retries_later():
    store, api, _, game, clock, jobs = setup_catalog()
    try:
        path = '/v2/games/carousels/miscellaneous'
        before = api.ok('GET', path)
        store.put_game_version(replace(game, name='Recovered catalog title'))
        clock[0] = 181
        assert api.ok('GET', path) == before
        assert len(jobs) == 1
        with patch.object(store, '_run_query', side_effect=RuntimeError('Firestore unavailable')):
            jobs.pop()()
        assert api.ok('GET', path) == before
        assert not jobs
        clock[0] = 362
        assert api.ok('GET', path) == before
        assert len(jobs) == 1
        jobs.pop()()
        assert api.ok('GET', path)['items'][0]['name'] == 'Recovered catalog title'
    finally:
        api.client.close()
        store.close()


def remove_game(store, game_id, action):
    if action == 'unpublish':
        store.set_game_published(game_id, False)
    elif action == 'delete':
        store.delete_game(game_id)
    elif action == 'tombstone':
        store._delete('games', game_id)
    else:
        with store.atomic():
            store.raw_put(store.ref('games', game_id), None)


@pytest.mark.parametrize('action', ['unpublish', 'delete', 'tombstone', 'hard_delete'])
@pytest.mark.parametrize('recent', [False, True])
def test_visibility_removals_patch_lists_without_reloading_or_delaying_refresh(action, recent):
    store, api, _, kept, clock, jobs = setup_catalog()
    try:
        category = next(row for row in game_categories() if row.id == "board")
        hidden = replace(kept, id='remove-this-game', name='Remove this game',
                         category=category.id if not recent else None,
                         created_at=api.platform._clock() - dt.timedelta(hours=1)
                         if recent else kept.created_at)
        store.put_game_version(hidden)
        original = store.game_catalog()
        path = '/v2/games/carousels/' + ('new' if recent else category.id)
        assert hidden.id in {item['id'] for item in api.ok('GET', path)['items']}
        clock[0] = 179
        with patch.object(store, '_run_query', wraps=store._run_query) as query:
            remove_game(store, hidden.id, action)
            catalog = store.game_catalog()
            assert hidden.id not in catalog.games
            assert kept.id in catalog.games
            assert hidden.id in original.games  # Existing readers' snapshots are immutable.
            for row in catalog.rows:
                page = api.ok('GET', '/v2/games/carousels/' + row)
                assert hidden.id not in {item['id'] for item in page['items']}
            assert not jobs
            clock[0] = 181
            assert api.ok('GET', path)['items'] == []
            assert len(jobs) == 1  # Deletion did not restart the three-minute timer.
            query.assert_not_called()
        jobs.pop()()
        assert hidden.id not in store.game_catalog().games
    finally:
        api.client.close()
        store.close()


@pytest.mark.parametrize('action', ['unpublish', 'delete'])
def test_inflight_catalog_refresh_cannot_restore_a_removed_game(action):
    store, api, _, game, clock, jobs = setup_catalog()
    try:
        path = '/v2/games/carousels/miscellaneous'
        assert api.ok('GET', path)['items']
        clock[0] = 181
        assert api.ok('GET', path)['items']
        loading, release = threading.Event(), threading.Event()
        build = GameCatalog.build

        def paused_build(games):
            snapshot = build(games)
            loading.set()
            assert release.wait(5)
            return snapshot

        with patch.object(GameCatalog, 'build', side_effect=paused_build):
            with ThreadPoolExecutor(max_workers=1) as pool:
                refresh = pool.submit(jobs.pop())
                assert loading.wait(5)
                try:
                    with patch.object(store, '_run_query', wraps=store._run_query) as query:
                        remove_game(store, game.id, action)
                        assert game.id not in store.builder_games()
                        assert api.ok('GET', path)['items'] == []
                        query.assert_not_called()
                finally:
                    release.set()
                refresh.result(timeout=5)
        with patch.object(store, '_run_query', wraps=store._run_query) as query:
            assert game.id not in store.builder_games()
            assert api.ok('GET', path)['items'] == []
            query.assert_not_called()
        assert not jobs
    finally:
        api.client.close()
        store.close()
