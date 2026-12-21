import datetime as dt
from types import SimpleNamespace
from dataclasses import replace
from unittest.mock import Mock, patch
import threading
import json
import gzip
from concurrent.futures import ThreadPoolExecutor

from game_platform import i18n
from game_platform.api import preload_language_bundles, preload_legacy_catalog
from game_platform.service import GamePlatform
from game_platform.tests.fake_firestore import query_store
from game_platform.tests.helpers import Api


def test_catalog_api_does_not_open_transactions_or_load_game_code():
    store = query_store()
    api = Api(store=store)
    owner = api.new_user('catalog owner')
    game_id = api.new_game(owner=owner)
    hidden = api.new_game(owner=owner)
    api.ok('POST', f'/games/{hidden}/unpublish', as_user=owner)
    store.clear_cache()
    store.client.read_paths.clear()
    with patch.object(store.client, 'transaction', side_effect=AssertionError('catalog transaction')):
        rows = api.ok('GET', '/games', params={'q': 'AMBER', 'owner_user_id': owner})
        assert [row['id'] for row in rows] == [game_id]
        assert 'code' not in rows[0] and 'server_code' not in rows[0]
    assert not any('/body/' in path for path in store.client.read_paths)


def test_public_bundle_cache_reuses_etag_and_drops_unpublished_game():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user("bundle owner")
        game_id = api.new_game(owner=owner)
        path = "/i18n/bundle/en"
        first = api.request("GET", path)
        assert game_id in first.json()["games"]
        headers = {"If-None-Match": first.headers["etag"]}
        with patch.object(api.platform, "translation_bundle", side_effect=AssertionError("rerendered warm bundle")):
            assert api.client.get(path, headers=headers).status_code == 304
        api.ok("POST", f"/games/{game_id}/unpublish", as_user=owner)
        updated = api.client.get(path, headers=headers)
        assert updated.status_code == 200
        assert game_id not in updated.json()["games"]
    finally:
        store.close()


def test_startup_preloads_all_public_bundles_without_calling_translator():
    store = query_store()
    api = Api(store=store)
    translator = Mock()
    api.platform._translation._translator = translator
    try:
        owner = api.new_user("Bundle owner")
        game_id = api.new_game(owner=owner)
        store.clear_cache()
        with patch.object(store, "list_games_without_code", wraps=store.list_games_without_code) as scan:
            assert preload_language_bundles(api.platform) == len(i18n.LOCALE_CODES)
            scan.assert_called_once_with()
        assert not translator.method_calls

        scheduled = []
        with (
            patch.object(store._public_game_payloads, "_submit", side_effect=scheduled.append),
            patch.object(api.platform, "translation_bundle", side_effect=AssertionError("cold bundle")),
        ):
            for code in i18n.LOCALE_CODES:
                path = f"/i18n/bundle/{code}"
                response = api.client.get(path)
                assert response.status_code == 200
                assert game_id in response.json()["games"]
                assert api.client.get(path, headers={
                    "If-None-Match": response.headers["etag"],
                }).status_code == 304
        assert scheduled
        assert not translator.method_calls

        # Neither the next live read nor the next preload can reuse the
        # earlier batch's snapshot after a visibility change.
        api.ok("POST", f"/games/{game_id}/unpublish", as_user=owner)
        assert game_id not in api.platform.translation_bundle("en", request_translation=False).games
        render = api.platform.startup_bundle_renderer()
        assert game_id not in render("es").games
    finally:
        store.close()


def test_preloaded_bundle_serves_the_cached_gzip_and_negotiates_the_etag():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user("Bundle owner")
        api.new_game(owner=owner)
        preload_language_bundles(api.platform)
        path = "/i18n/bundle/ar"
        with (
            patch("game_platform.public_payload.gzip.compress", side_effect=AssertionError("recompressed")),
            patch.object(api.platform, "translation_bundle", side_effect=AssertionError("rerendered")),
        ):
            with api.client.stream("GET", path, headers={"Accept-Encoding": "gzip"}) as first:
                coded = b"".join(first.iter_raw())
                etag = first.headers["etag"]
                assert first.headers["content-encoding"] == "gzip"
                assert "accept-encoding" in first.headers["vary"].lower()
            identity = api.client.get(path, headers={"Accept-Encoding": "gzip;q=0, identity"})
            assert gzip.decompress(coded) == identity.content
            assert identity.headers["etag"] != etag
            assert api.client.get(path, headers={"Accept-Encoding": "gzip",
                                                 "If-None-Match": etag}).status_code == 304
            assert api.client.get(path, headers={"Accept-Encoding": "identity",
                                                 "If-None-Match": etag}).status_code == 200
    finally:
        store.close()


def test_public_game_payload_is_invalidated_when_the_game_is_unpublished():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user("Game owner")
        game_id = api.new_game(owner=owner)
        path = f"/games/{game_id}"
        first = api.client.get(path)
        assert first.status_code == 200
        with patch.object(api.platform, "get_game", side_effect=AssertionError("rebuilt public game")):
            assert api.client.get(path, headers={"If-None-Match": first.headers["etag"]}).status_code == 304
        api.ok("POST", f"/games/{game_id}/unpublish", as_user=owner)
        assert api.client.get(path, headers={"If-None-Match": first.headers["etag"]}).status_code == 404
    finally:
        store.close()


def test_catalog_list_reuses_rendered_payload_and_reflects_committed_writes():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user("catalog owner")
        first_id = api.new_game(owner=owner)
        first = api.request("GET", "/games", params={"q": "AMBER"})
        assert [row["id"] for row in first.json()] == [first_id]
        with patch.object(api.platform, "list_games", side_effect=AssertionError("rerendered catalog")):
            assert api.request("GET", "/games", params={"q": "amber "}).content == first.content
        second_id = api.new_game(owner=owner)
        api.ok("POST", f"/games/{first_id}/unpublish", as_user=owner)
        assert [row["id"] for row in api.ok("GET", "/games")] == [second_id]
    finally:
        store.close()


def test_preloaded_legacy_catalog_preserves_full_response_and_visibility():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user("Catalog owner")
        first = api.new_game(owner=owner)
        second = api.new_game(owner=owner)
        baseline = api.request("GET", "/games")
        catalog = api.platform.game_catalog()
        store.clear_cache()
        preload_legacy_catalog(api.platform, catalog)
        with patch.object(store, "list_games_without_code", side_effect=AssertionError("cold catalog read")):
            response = api.request("GET", "/games")
            assert response.content == baseline.content
            assert response.headers["etag"] == baseline.headers["etag"]
        api.ok("POST", f"/games/{first}/unpublish", as_user=owner)
        assert [row["id"] for row in api.ok("GET", "/games")] == [second]
    finally:
        store.close()


def test_modern_game_metadata_does_not_decode_the_full_import_package_twice():
    store = query_store()
    api = Api(store=store)
    owner = api.new_user('metadata owner')
    game_id = api.new_game(owner=owner)
    game = replace(store.get_game(game_id), import_package={'images': []})
    store.put_game_version(game)
    raw = store.raw_get(store.ref('games', game_id))['json']
    with patch('game_platform.query_store.json.loads', wraps=json.loads) as loads:
        metadata = store.get_game_without_code(game_id)
    assert metadata.import_package == {'images': []}
    assert not any(call.args and call.args[0] == raw for call in loads.call_args_list)


def test_legacy_game_metadata_still_converts_import_artifacts():
    store = query_store()
    api = Api(store=store)
    owner = api.new_user('legacy metadata owner')
    game_id = api.new_game(owner=owner)
    ref = store.ref('games', game_id)
    raw = store.raw_get(ref)
    record = json.loads(raw['json'])
    record['import_package'] = None  # An old record predates imported declarative packages.
    record['builder_workflow'] = {'artifacts': {'logic': {'value': {'text': 'Legacy rules'}}}}
    store.raw_put(ref, {**raw, 'json': json.dumps(record)})
    assert store.get_game_without_code(game_id).import_package['rules_text'] == 'Legacy rules'


def test_recent_games_summary_uses_metadata_and_keeps_visibility_and_order():
    store = query_store()
    api = Api(store=store)
    owner = api.new_user('recent owner')
    first, hidden, last = [api.new_game(owner=owner) for _ in range(3)]
    api.ok('POST', f'/games/{hidden}/unpublish', as_user=owner)
    store.put_user(replace(store.get_user(owner), recent_game_ids=(last, hidden, first)))
    store.clear_cache()
    store.client.read_paths.clear()
    with patch.object(store.client, 'transaction', side_effect=AssertionError('recent games transaction')):
        games = api.platform.list_recent_games(caller_id=owner, include_code=False)
    assert [game.id for game in games] == [last, first]
    assert not any('/body/' in path for path in store.client.read_paths)
    rows = api.ok('GET', '/users/me/recent-games', as_user=owner)
    assert [row['id'] for row in rows] == [last, first]
    assert all('code' not in row and 'server_code' not in row for row in rows)


def test_recent_game_pages_recover_match_history_and_keep_new_plays_past_the_legacy_cap():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user('recent owner')
        opponent = api.new_user('other account')
        older = api.new_game(owner=owner, allowed_player_counts=[2])
        played = api.new_match(owner=owner, game_id=older, joiners=[opponent])
        lobby = api.new_game(owner=owner)
        api.new_match(owner=owner, game_id=lobby)
        head = tuple(f'current-{i}' for i in range(8))
        template = store.get_game(older)
        for game_id in (*head, 'new-play'):
            store.add_game_version(replace(template, id=game_id))
        store.put_user(replace(store.get_user(owner), recent_game_ids=head))
        path = '/v2/users/me/recent-games'
        from google.api_core.exceptions import Aborted
        from game_platform.tests.fake_firestore import Transaction

        commit = Transaction._commit
        attempts = 0

        def contested_commit(transaction):
            nonlocal attempts
            if store.ref("users", owner).path in transaction._staged:
                attempts += 1
                if attempts == 1:
                    raise Aborted("concurrent account update")
            return commit(transaction)

        with patch.object(Transaction, "_commit", contested_commit):
            first = api.ok('GET', path, as_user=owner, params={'limit': 8})
        assert attempts == 2
        assert [game['id'] for game in first['items']] == list(head)
        assert api.request('GET', path, as_user=opponent, params={'cursor': first['next_cursor']}).status_code == 400
        tail = api.ok('GET', path, as_user=owner, params={'cursor': first['next_cursor']})
        assert [game['id'] for game in tail['items']] == [older]
        assert tail['next_cursor'] is None
        store.delete_match(played)
        api.ok('POST', '/users/me/recent-games/new-play', as_user=owner)
        all_games = api.ok('GET', path, as_user=owner, params={'limit': 100})
        assert [game['id'] for game in all_games['items']] == ['new-play', *head, older]
    finally:
        api.client.close()
        store.close()


def test_translation_bundle_batches_only_the_game_tables_not_already_cached():
    platform = object.__new__(GamePlatform)
    prefetch = Mock()
    platform._store = SimpleNamespace(scalable=True, prefetch_game_versions=prefetch)
    platform._bundle_tables = {('known', 1): ({},)}
    platform._bundle_source_lock = threading.Lock()
    games = [SimpleNamespace(id=key, version=1, code='', name=key, description='', import_package=None)
             for key in ['known', 'new']]
    platform._bundle_published_games = lambda: games

    def table(game):
        platform._bundle_tables[(game.id, game.version)] = ({},)
        return {}

    platform._bundle_table = table
    platform._translate_for_bundle = lambda texts, code: SimpleNamespace(texts={}, status='source')
    assert len(platform.translation_bundle('en').games) == 2
    prefetch.assert_called_once_with([('new', 1)])
    prefetch.reset_mock()
    platform.translation_bundle('en')
    prefetch.assert_not_called()


def test_concurrent_locales_share_one_cold_bundle_source_load():
    platform = object.__new__(GamePlatform)
    loading = threading.Event()
    release = threading.Event()
    second_waiting = threading.Event()

    class ObservedLock:
        def __init__(self):
            self.lock = threading.Lock()

        def __enter__(self):
            if self.lock.locked():
                second_waiting.set()
            self.lock.acquire()

        def __exit__(self, *_):
            self.lock.release()

    def fetch(_):
        loading.set()
        assert release.wait(5)

    prefetch = Mock(side_effect=fetch)
    platform._store = SimpleNamespace(scalable=True, prefetch_game_versions=prefetch)
    platform._bundle_source_lock = ObservedLock()
    platform._bundle_tables = {}
    platform._bundle_published_games = lambda: [SimpleNamespace(
        id='one', version=1, code='', name='One', description='', import_package=None)]

    def table(game):
        platform._bundle_tables[(game.id, game.version)] = ({},)
        return {}

    platform._bundle_table = table
    platform._translate_for_bundle = lambda texts, code: SimpleNamespace(texts={}, status='source')
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(platform.translation_bundle, 'en')
        assert loading.wait(5)
        second = pool.submit(platform.translation_bundle, 'es')
        try:
            assert second_waiting.wait(5)
        finally:
            release.set()
        assert set(first.result().games) == set(second.result().games) == {'one'}
    prefetch.assert_called_once_with([('one', 1)])


def test_game_id_lookups_do_not_load_other_games_code():
    store = query_store()
    api = Api(store=store)
    owner = api.new_user('import owner')
    game_id = api.new_game(owner=owner)
    other = api.new_game(owner=owner)
    original = store.get_game(game_id)
    store.clear_cache()
    store.client.read_paths.clear()
    with patch.object(store, 'list_games', side_effect=AssertionError('scanned all game code')):
        assert api.platform.find_game_by_id(game_id).code == original.code
        assert api.platform.find_game_by_id('missing') is None
        assert api.platform.find_game_by_id('') is None
    assert not any(store.ref('games', other).path + '/body/' in p for p in store.client.read_paths)
    store.delete_game(game_id)
    assert api.platform.find_game_by_id(game_id) is None


def test_translation_bundle_reuses_cached_tables_with_game_scoped_translations():
    platform = object.__new__(GamePlatform)
    prefetch = Mock()
    platform._store = SimpleNamespace(scalable=True, prefetch_game_versions=prefetch)
    platform._bundle_source_lock = threading.Lock()
    platform._bundle_tables = {("one", 1): ({"add": "Add one"},)}
    game = SimpleNamespace(id="one", version=1, code="", name="One", description="A game",
        import_package={"translations": {"es": {
            "display_name": "Uno", "short_description": "Un juego", "client_strings": {"add": "Añadir uno"},
        }}})
    platform._bundle_published_games = lambda: [game]
    platform._translate_for_bundle = Mock(return_value=SimpleNamespace(texts={}, status="source"))

    bundle = platform.translation_bundle("es")

    assert bundle.status == "translated"
    assert bundle.games["one"].name == "Uno"
    assert bundle.games["one"].description == "Un juego"
    assert bundle.games["one"].strings == {"add": "Añadir uno"}
    # Game translations are read from metadata alongside the cached table. They
    # require neither another source read nor lookup of globally shared texts.
    prefetch.assert_not_called()
    platform._translate_for_bundle.assert_called_once_with([], "es")


def test_carousel_pages_share_catalog_reads_and_patch_visibility_changes():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user('carousel owner')
        template = store.get_game(api.new_game(owner=owner))
        api.platform._clock = lambda: template.created_at + dt.timedelta(days=7)
        featured = ('board-high', 'board-medium', 'board-low')
        # The fixture has more than one page of playable titles, with an HTML
        # game and a retired game between them in storage order.
        extra = tuple(f'carousel-{i:02}' for i in range(22))
        for game_id, score in reversed(tuple(zip(featured, (100, 42.5, 0)))):
            store.add_game_version(replace(template, id=game_id, name=game_id,
                                           category='board', popularity_score=score))
        for game_id in (*extra, 'retired'):
            store.add_game_version(replace(template, id=game_id, name=game_id))
        store.add_game_version(replace(template, id='html', name='HTML', import_package=None))
        store.set_game_published('retired', False)
        account = store.get_user(owner)
        store.put_user(replace(
            account, recent_games_backfilled=True,
            recent_game_ids=('retired', *extra[:10], 'html', *extra[10:]),
        ))
        store.clear_cache()
        root = '/v2/games/carousels'
        with patch.object(store, '_run_query', wraps=store._run_query) as query:
            sections = api.ok('GET', root)
            assert sections[0] == {'id': 'popular', 'title': 'Popular Games', 'has_games': False}
            assert sections[1] == {'id': 'new', 'title': 'New Games', 'has_games': False}
            assert sections[2] == {'id': 'board', 'title': 'Classical Board Games', 'has_games': True}
            assert sections[-1]['title'] == 'Miscellaneous'
            board = api.ok('GET', f'{root}/board')
            assert [game['id'] for game in board['items']] == list(featured)
            first = api.ok('GET', f'{root}/miscellaneous')
            assert len(first['items']) == 20 and first['next_cursor']
            tail = api.ok('GET', f'{root}/miscellaneous', params={'cursor': first['next_cursor']})
            assert len(tail['items']) == 3 and tail['next_cursor'] is None
            listed = {g['id'] for g in first['items'] + tail['items']}
            assert set(extra) <= listed and listed.isdisjoint({'retired', 'html', *featured})
            assert api.request('GET', f'{root}/board',
                               params={'cursor': first['next_cursor']}).status_code == 400
            assert api.request('GET', f'{root}/unknown').status_code == 404

            recent = '/v2/users/me/recent-games'
            first = api.ok('GET', recent, as_user=owner)
            assert [game['id'] for game in first['items']] == list(extra[:20])
            tail = api.ok('GET', recent, as_user=owner, params={'cursor': first['next_cursor']})
            assert [game['id'] for game in tail['items']] == list(extra[20:])
            assert tail['next_cursor'] is None
            assert sum(call.args[0] == 'games' for call in query.call_args_list) == 1

            store.set_game_published(featured[0], False)
            board = api.ok('GET', f'{root}/board')
            assert [game['id'] for game in board['items']] == list(featured[1:])
            assert sum(call.args[0] == 'games' for call in query.call_args_list) == 1
    finally:
        api.client.close()
        store.close()


def test_new_games_pages_by_creation_date_and_returns_games_to_regular_categories():
    store = query_store()
    api = Api(store=store)
    try:
        owner = api.new_user('new games owner')
        template = store.get_game(api.new_game(owner=owner))
        now = template.created_at + dt.timedelta(days=7)
        featured = 'recent-unassigned'
        next_newest = [f'recent-{i}' for i in range(4)]
        for game_id, age in (
            (featured, dt.timedelta(hours=1)),
            *((game_id, dt.timedelta(hours=i)) for i, game_id in enumerate(next_newest, 2)),
            ('expiring', dt.timedelta(days=7, seconds=-1)),
            ('edited-today', dt.timedelta(days=7)),
            ('future', dt.timedelta(seconds=-1)),
            ('unpublished', dt.timedelta(hours=2)),
            ('deleted', dt.timedelta(hours=2)),
            ('html', dt.timedelta(hours=2)),
        ):
            store.add_game_version(replace(
                template, id=game_id, name=game_id, created_at=now - age, updated_at=now,
                import_package=None if game_id == 'html' else template.import_package,
                category='board' if game_id == featured else None,
                home_category_while_new=False if game_id == featured else None,
            ))
        store.set_game_published('unpublished', False)
        store.delete_game('deleted')
        api.platform._clock = lambda: now
        root = '/v2/games/carousels'
        path = f'{root}/new'
        with patch.object(store, '_run_query', wraps=store._run_query) as query:
            first = api.ok('GET', path, params={'limit': 1})
            assert [game['id'] for game in first['items']] == [featured]
            second = api.ok('GET', path, params={'cursor': first['next_cursor']})
            assert [game['id'] for game in second['items']] == next_newest
            assert second['next_cursor'] is None
            assert api.ok('GET', f'{root}/board')['items'] == []
            miscellaneous = {game['id'] for game in api.ok('GET', f'{root}/miscellaneous')['items']}
            assert 'expiring' in miscellaneous
            assert miscellaneous.isdisjoint(next_newest)

            now += dt.timedelta(days=7, seconds=2)
            assert api.ok('GET', path) == {'items': [], 'next_cursor': None}
            assert [game['id'] for game in api.ok('GET', f'{root}/board')['items']] == [featured]
            miscellaneous = {game['id'] for game in api.ok('GET', f'{root}/miscellaneous')['items']}
            assert set(next_newest) <= miscellaneous
            assert sum(call.args[0] == 'games' for call in query.call_args_list) == 1
    finally:
        api.client.close()
        store.close()


def test_startup_consumes_each_game_batch_before_loading_more_code():
    platform = object.__new__(GamePlatform)
    platform._bundle_source_lock = threading.Lock()
    platform._bundle_tables = {}
    games = [SimpleNamespace(id=str(i), version=1, code="") for i in range(75)]
    platform._bundle_published_games = lambda: games
    pending = set()

    def prefetch(versions):
        assert not pending
        assert 0 < len(versions) <= 32
        pending.update(versions)

    def table(game):
        pending.remove((game.id, game.version))
        return {}

    platform._store = SimpleNamespace(scalable=True, prefetch_game_versions=prefetch)
    platform._bundle_table = table
    assert platform._bundle_sources() == (games, {game.id: {} for game in games})
    assert not pending
