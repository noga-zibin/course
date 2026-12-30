import datetime as dt
import subprocess
from dataclasses import replace

import pytest

from game_platform.agent_import import MAX_BODY_BYTES, GameImport, GameSubmission, PackageSizeError, preflight_creation_size, prepare
from game_platform.i18n import LOCALE_CODES as LANGUAGES


def translations_for(body):
    """Translations of the payload's own texts, marked with the locale so a test can
    tell a supplied translation from a machine one."""
    from game_platform.game_tutorial import vocabulary
    from game_platform.game_text import extract_strings
    table = (body.get('declarative_ui') or {}).get('strings') or extract_strings(body.get('client_code', '')) or {}
    tutorial_vocab = vocabulary(body['tutorial']['html']) + [step['text'] for step in body['walkthrough']['steps'] if step.get('text')]
    out = {}
    for locale in LANGUAGES:
        if locale == 'en':
            continue
        mark = f'[{locale}] '
        out[locale] = {
            'display_name': mark + body['name'],
            'short_description': mark + body['description'],
            'game_logic_rules': mark + body['rules'],
            'game_ui_rules': mark + body['ui_instructions'],
            'tutorial_strings': {s: mark + s for s in tutorial_vocab},
            'client_strings': {k: mark + v for k, v in table.items()},
        }
    return out


def payload():
    """A complete import body, standalone: the hand-written example game, with its
    translations re-marked per locale so tests can tell a supplied translation
    from a machine one. No builder fixture is involved."""
    import json
    from pathlib import Path
    body = json.loads((Path(__file__).resolve().parent.parent / 'examples' / 'agent-game.json').read_text())
    from game_platform.declarative_ui import client_document
    body['client_code'] = client_document(body['declarative_ui'])
    from game_platform.declarative_ui import client_document
    body['client_code'] = client_document(body['declarative_ui'])
    body['translations'] = translations_for(body)
    return body


def assert_no_games(api):
    assert api.ok('GET', '/games') == []


def test_creation_size_preflight_counts_translations_and_generated_example_images(monkeypatch):
    from game_platform import agent_import

    body = GameSubmission.model_validate(payload())
    preflight_creation_size(body)
    monkeypatch.setattr(agent_import, 'MAX_PACKAGE_BYTES', 1000)
    with pytest.raises(PackageSizeError, match=r"exceed 1000 bytes .*translations: .*images: .*unit_tests:"):
        preflight_creation_size(body)


@pytest.mark.parametrize('route', ['/games', '/games/declarative'])
@pytest.mark.parametrize('field', ['alternative_names', 'category', 'popularity_score'])
def test_new_game_requires_catalog_metadata_and_aliases(api, route, field):
    body = payload()
    del body[field]
    response = api.local.post(route, json=body)
    assert response.status_code == 422
    assert ['body', field] in [error['loc'] for error in response.json()['detail']]


def test_authenticated_complete_import_is_published_and_translated(api):
    owner, other = api.new_user('Owner'), api.new_user('Other')
    body = payload()
    body['alternative_names'] = ['First to Three', 'Compte à trois']
    body['hidden_alternative_names'] = ['Former Counter']
    result = api.request('POST', '/games', as_user=owner, json=body)
    assert result.status_code == 201, result.text
    g = result.json()
    assert g['alternative_names'] == body['alternative_names']
    assert api.ok('GET', '/games?q=compte')[0]['id'] == g['id']
    assert api.ok('GET', '/games', params={'q': 'Former Counter'})[0]['id'] == g['id']
    assert 'hidden_alternative_names' not in g
    assert api.platform.find_game_by_id(g['id']).hidden_alternative_names == ('Former Counter',)
    assert 'owner_user_id' not in g
    assert g['version'] == 1 and g['published'] is True
    assert g['code'] == body['client_code']
    assert g['server_code'] == body['server_code']
    assert g['game_schemas'] == {k: body['unit_tests'][k + '_schema'] for k in ('state', 'move', 'view')}
    assert g['game_logic_rules'] == body['rules']
    assert g['game_ui_rules'] == body['ui_instructions']
    assert g['tutorial_html'] == body['tutorial']['html']
    assert sorted(g['translations']) == sorted(LANGUAGES)
    assert g['translations']['es']['display_name'] == '[es] ' + body['name']
    assert g['translations']['en']['display_name'] == body['name']
    # Published: anyone can read the game, and drafts no longer exist at all.
    assert api.request('GET', f"/games/{g['id']}").status_code == 200
    assert api.request('GET', '/game-drafts', as_user=owner).status_code == 404
    assert api.request('GET', f"/game-drafts/{g['id']}", as_user=owner).status_code == 404
    # The supplied translations are served: per-game strings and the portal bundle.
    strings = api.ok('GET', f"/games/{g['id']}/versions/1/strings", params={'lang': 'es'})
    assert strings['status'] == 'translated'
    assert strings['name'] == '[es] ' + body['name']
    assert strings['description'] == '[es] ' + body['description']
    assert strings['strings']['add'] == '[es] Add one'
    bundle = api.ok('GET', '/i18n/bundle/es')
    assert bundle['games'][g['id']]['name'] == '[es] ' + body['name']
    assert bundle['games'][g['id']]['status'] == 'translated'


def test_category_assignment_and_metadata_only_move_between_carousels(api):
    body = payload()
    root = '/v2/games/carousels'
    # New and Popular are computed rows: a game cannot be assigned to them.
    allowed = {row['id'] for row in api.ok('GET', root)} - {'new', 'popular'}
    category_schema = api.ok('GET', '/games/schema')['properties']['category']
    assert set(category_schema['enum']) == allowed

    for invalid in ('new', 'popular', 'unknown'):
        assert api.local.post('/games/declarative', json={**body, 'category': invalid}).status_code == 422

    for invalid in (-1, 100.1, '90', True, None):
        assert api.local.post('/games/declarative', json={**body, 'popularity_score': invalid}).status_code == 422

    api.platform._clock = lambda: dt.datetime(2026, 12, 2, tzinfo=dt.UTC)
    game = api.ok('POST', '/games/declarative', json={**body, 'category': 'race'})
    game_id = game['id']
    assert game['category'] == 'race'
    assert game['popularity_score'] == 50

    def category_ids(category):
        return [item['id'] for item in api.ok('GET', f'{root}/{category}')['items']]

    assert game_id in category_ids('race')
    assert game_id in category_ids('new')
    assert game_id not in category_ids('miscellaneous')

    path = f'/games/{game_id}'
    assert api.local.patch(path, json={'category': None}).status_code == 422
    updated = api.ok('PATCH', path, json={'category': 'word-puzzles', 'popularity_score': 92.5})
    assert updated['version'] == game['version']
    assert updated['popularity_score'] == 92.5
    assert api.ok('GET', path)['category'] == 'word-puzzles'
    assert game_id not in category_ids('race')
    assert game_id in category_ids('word-puzzles')


def test_match_display_can_be_changed_on_a_pinned_package(api):
    body = payload()
    display = {"compact_landscape": True, "hidden_labels": ["heading"]}
    game = api.ok('POST', '/games/declarative', json={**body, 'match_display': display})
    path = f"/games/{game['id']}"
    pinned = f"{path}/versions/{game['version']}"
    assert api.ok('GET', pinned)['match_display'] == display
    stored = api.platform._store.get_game(game['id'])
    api.platform._store.add_game_version(replace(stored, version=stored.version + 1))

    rejected = api.local.patch(path, json={'match_display': {'unsupported_option': True}})
    assert rejected.status_code == 422
    rejected = api.local.patch(path, json={'match_display': {'menu_action': True}})
    assert rejected.status_code == 422
    for selector in ({'game_version': True, 'label_id': 'heading'},
                     {'game_version': 2, 'label_id': 'invalid ID'},
                     {'game_version': 0, 'label_id': 'heading'}):
        rejected = api.local.patch(path, json={'match_display': {'pending_turn_label': selector}})
        assert rejected.status_code == 422
    for drag in ({'sources': []}, {'sources': ['']}, {'sources': ['tile'], 'destinations': ['.*']}):
        rejected = api.local.patch(path, json={'match_display': {'drag_selection': drag}})
        assert rejected.status_code == 422
    changed_display = {'controls_below_board': True, 'menu_action': 'advance',
                       'drag_selection': {'sources': ['pick_'], 'artwork': ['tile_'], 'destinations': ['land_']},
                       'pending_turn_label': {'game_version': game['version'] + 1, 'label_id': 'heading'}}
    updated = api.ok('PATCH', path, json={'match_display': changed_display})
    assert updated['version'] == game['version'] + 1
    loaded = api.ok('GET', pinned)
    assert loaded['match_display'] == changed_display
    assert api.ok('GET', f'{path}/match-display') == {
        'game_id': game['id'], 'match_display': updated['match_display'],
    }
    assert loaded['declarative_ui'] == game['declarative_ui']
    assert loaded['server_code'] == game['server_code']
    restored = api.ok('PATCH', path, json={'match_display': display})
    assert restored['match_display'] == display
    assert api.ok('GET', pinned)['match_display'] == display


def test_loopback_import_publishes_an_ownerless_game(api):
    body = {**payload(), 'game_code': 'count-to-three'}
    result = api.local.post('/games', json=body)
    assert result.status_code == 201, result.text
    g = result.json()
    assert g['game_code'] == 'count-to-three'
    collision = api.local.post('/games', json=body)
    assert collision.status_code == 409, collision.text
    assert 'already taken' in collision.text
    invalid = api.local.post('/games', json={**body, 'game_code': 'Count To Three'})
    assert invalid.status_code == 422, invalid.text
    assert 'owner_user_id' not in g
    assert g['version'] == 1 and g['published'] is True
    assert api.request('GET', f"/games/{g['id']}").status_code == 200
    # Account credentials alone cannot unpublish a platform game.
    owner = api.new_user('Owner')
    assert api.request('POST', f"/games/{g['id']}/unpublish", as_user=owner).status_code == 401


def test_patch_updates_the_game(api):
    owner = api.new_user('Owner')
    body = payload()
    first = api.ok('POST', '/games', as_user=owner, json=body)
    assert first['version'] == 1
    updated = payload()
    updated['description'] = 'Reach three by adding one, now with a twist.'
    updated['translations'] = translations_for(updated)
    second = api.ok('PATCH', f"/games/{first['id']}", as_user=owner, json=updated)
    assert second['id'] == first['id']
    assert second['version'] == 1
    assert second['description'] == updated['description']
    assert second['translations']['es']['short_description'] == '[es] ' + updated['description']
    assert api.ok('GET', f"/games/{first['id']}")['version'] == 1
    strings = api.ok('GET', f"/games/{first['id']}/versions/1/strings", params={'lang': 'es'})
    assert strings['description'] == '[es] ' + updated['description']


def test_resubmission_may_redesign_the_state_shape(api):
    """A resubmission carrying a new import package is gated on the NEW
    package's tests, not the stored one. Here the state field is renamed
    n -> m in the code, the schemas and the cases alike; the stored
    contract (additionalProperties: false, requires n) could never pass
    against the redesigned code."""
    owner = api.new_user('Owner')
    body = payload()
    first = api.ok('POST', '/games', as_user=owner, json=body)
    assert first['version'] == 1

    def rename(value):
        if isinstance(value, dict):
            return {('m' if key == 'n' else key): rename(item) for key, item in value.items()}
        if isinstance(value, list):
            return ['m' if item == 'n' else rename(item) for item in value]
        return value

    updated = payload()
    updated['server_code'] = (
        updated['server_code']
        .replace('{n:0}', '{m:0}')
        .replace('state.n', 'state.m')
        .replace('const n=', 'const m=')
        .replace('n>=3', 'm>=3')
        .replace('{n}', '{m}')
        .replace('{n:state.m}', '{m:state.m}')
    )
    updated['declarative_ui']['ui_code'] = updated['declarative_ui']['ui_code'].replace('.n', '.m')
    from game_platform.declarative_ui import client_document
    updated['client_code'] = client_document(updated['declarative_ui'])
    updated['unit_tests'] = rename(updated['unit_tests'])
    updated['translations'] = translations_for(updated)
    second = api.ok('PATCH', f"/games/{first['id']}", as_user=owner, json=updated)
    assert second['id'] == first['id'] and second['version'] == 2
    assert second['game_schemas']['state']['required'] == ['m']


def test_identical_resubmission_is_a_noop(api):
    owner = api.new_user('Owner')
    body = payload()
    first = api.ok('POST', '/games', as_user=owner, json=body)
    second = api.ok('PATCH', f"/games/{first['id']}", as_user=owner, json=body)
    assert second['id'] == first['id'] and second['version'] == 1
    assert api.ok('GET', '/games') != [] and len(api.ok('GET', '/games')) == 1


@pytest.mark.parametrize("path", ["/games", "/games/declarative"])
def test_external_submissions_are_rejected_even_with_a_fresh_secret(api, path):
    owner = api.new_user("Owner")
    legacy = "previously-valid-secret-0123456789"
    body = {**payload(), "game_addition_request_id_and_secret": legacy}
    for headers in ({}, {"X-User-Id": owner, "X-User-Password": api.passwords_by_user_id[owner]}):
        response = api.client.post(path, headers=headers, json=body)
        assert response.status_code == 401
    assert api.client.post(path, auth=("builder", legacy), json=payload()).status_code == 401
    assert api.local.post(path, json=body).status_code == 422
    assert_no_games(api)


def test_loopback_can_create_distinct_games_without_a_game_secret(api):
    first = api.ok('POST', '/games', json=payload())
    second = api.ok('POST', '/games', json=payload())
    assert second['id'] != first['id']
    assert len(api.ok('GET', '/games')) == 2


def test_irrelevant_account_headers_do_not_skip_upload_validation(api):
    owner = api.new_user('Owner')
    headers = {'X-User-Id': owner, 'X-User-Password': 'wrong', 'Content-Type': 'application/json'}
    response = api.local.post('/games', content=b'not json', headers=headers)
    assert response.status_code == 422
    assert_no_games(api)


def test_authenticated_malformed_body_is_rejected_by_validation(api):
    headers = {'Content-Type': 'application/json'}
    response = api.local.post('/games', content=b'not json', headers=headers)
    assert response.status_code == 422
    assert_no_games(api)


@pytest.mark.parametrize('field,value', [('owner_user_id', 'someone-else'), ('id', 'existing'),
    ('published', True), ('server_code', ''), ('allowed_player_counts', [1, 1]),
    ('client_code', 'x' * 200001), ('tutorial', None)])
def test_reject_invalid_or_spoofed_fields_without_writes(api, field, value):
    owner = api.new_user('Owner')
    body = payload(); body[field] = value
    assert api.request('POST', '/games', as_user=owner, json=body).status_code == 422
    assert_no_games(api)


def test_html_game_submissions_are_rejected(api):
    body = payload()
    del body['declarative_ui']
    body['client_code'] = '<html><body>Legacy game</body></html>'
    for endpoint in ('/games', '/games/declarative'):
        response = api.request('POST', endpoint, json=body)
        assert response.status_code == 422, response.text
    assert_no_games(api)


def test_declarative_submission_generates_client_code(api):
    body = payload()
    del body['client_code']
    response = api.request('POST', '/games', json=body)
    assert response.status_code == 201, response.text
    assert response.json()['renderer_type'] == 'declarative'


@pytest.mark.parametrize('mutation', ['missing_translations', 'missing_locale',
    'missing_client_string', 'missing_tutorial_string', 'extra_locale'])
def test_reject_missing_or_incomplete_translations(api, mutation):
    owner = api.new_user('Owner'); body = payload()
    if mutation == 'missing_translations':
        del body['translations']
    elif mutation == 'missing_locale':
        del body['translations']['es']
    elif mutation == 'missing_client_string':
        del body['translations']['es']['client_strings']['add']
    elif mutation == 'missing_tutorial_string':
        del body['translations']['es']['tutorial_strings']['How to play']
    elif mutation == 'extra_locale':
        body['translations']['en'] = body['translations']['es']
    assert api.request('POST', '/games', as_user=owner, json=body).status_code == 422
    assert_no_games(api)


def test_reject_translation_with_changed_placeholder(api):
    owner = api.new_user('Owner'); body = payload()
    body['rules'] = 'One player adds one each turn, starting at zero. End at {target}. No stakes, joining or leaving.'
    body['translations'] = translations_for(body)
    body['translations']['es']['game_logic_rules'] = 'Un jugador suma uno en cada turno.'
    assert api.request('POST', '/games', as_user=owner, json=body).status_code == 422
    assert_no_games(api)


def test_failed_verification_reports_how_to_reproduce_it_and_inserts_nothing(api):
    """A game whose server code fails verification is refused with a 422
    that says how to reproduce the failure (seed, ctx, exact arguments,
    result, time and memory), and nothing is inserted."""
    owner = api.new_user('Owner'); body = payload()
    # The counter game, but applyMove returns a turn naming a player who
    # is not in the match: the approved examples and the random walks both
    # fail, and the walks report the exact call that broke.
    body['server_code'] = (
        "const game={newMatch(ctx){return {state:{n:0},turn:[ctx.players[0].id]};},"
        "applyMove(state,id,move,ctx){if(move.add!==1)throw new InvalidMove('Add one');"
        "const n=state.n+1;return n>=3?{state:{n},turn:null,"
        "payouts:Object.fromEntries(ctx.players.filter(p=>p.kind==='human').map(p=>[p.id,ctx.pot]))}"
        ":{state:{n},turn:['ghost-player']};},"
        "viewFor(state,id,ctx){return {n:state.n};},"
        "computerMove(){return {add:1}},randomMove(){return {add:1}}};"
    )
    response = api.request('POST', '/games', as_user=owner, json=body)
    assert response.status_code == 422
    detail = response.json()['detail']
    assert 'Game verification failed' in detail
    assert 'seed' in detail and 'ctx:' in detail and 'arguments:' in detail
    assert 'took' in detail and 'memory' in detail
    assert 'ghost-player' in detail
    assert_no_games(api)


def test_reject_test_case_roster_outside_allowed_player_counts(api):
    """A unit test whose ctx roster is not one of the allowed player
    counts is rejected: a human plus a computer is two seats."""
    owner = api.new_user('Owner'); body = payload()
    case = body['unit_tests']['cases'][0]
    case['ctx']['players'].append(
        {"id": "u2", "kind": "computer", "max_loss": 0})
    response = api.request('POST', '/games', as_user=owner, json=body)
    assert response.status_code == 422
    assert 'roster' in response.json()['detail'].lower()
    assert_no_games(api)


def test_streaming_limit_and_media_types(api):
    owner = api.new_user('Owner')
    headers = {'X-User-Id': owner, 'X-User-Password': api.passwords_by_user_id[owner]}
    assert api.local.post('/games', content='{}', headers=headers).status_code == 415
    headers['Content-Type'] = 'application/json'
    assert api.local.post('/games', content=iter([b'x' * 450001] * 2), headers=headers).status_code == 413
    headers['Content-Encoding'] = 'gzip'
    assert api.local.post('/games', content='{}', headers=headers).status_code == 415
    assert_no_games(api)


@pytest.mark.parametrize('mutation', ['svg', 'remote_schema', 'wrong_example', 'broken_code', 'unicode_size'])
def test_reject_unsafe_artifacts(api, mutation):
    owner = api.new_user('Owner'); body = payload()
    if mutation == 'svg': body['images'][0]['svg'] = '<svg><script>alert(1)</script></svg>'
    if mutation == 'remote_schema': body['unit_tests']['state_schema'] = {'$ref': 'https://example.com/private'}
    if mutation == 'wrong_example': body['unit_tests']['cases'][0]['expected_state'] = {'n': 999}
    if mutation == 'broken_code': body['server_code'] = 'while(true){}'
    if mutation == 'unicode_size': body['client_code'] = 'é' * 100001
    assert api.request('POST', '/games', as_user=owner, json=body).status_code == 422
    assert_no_games(api)


def test_capacity_and_timeout_release_slots(api, monkeypatch):
    owner = api.new_user('Owner'); slots = api.client.app.state.import_slots
    slots.acquire(); slots.acquire()
    try:
        assert api.request('POST', '/games', as_user=owner, json=payload()).status_code == 429
    finally:
        slots.release(); slots.release()

    with api.client.app.state.game_validation_rate.authoring_slot:
        busy = api.request('POST', '/games', as_user=owner, json=payload())
        assert busy.status_code == 429
        assert busy.headers['Retry-After'] == '15'
        assert busy.headers['X-BuildPlay-Busy'] == '1'
        assert slots.acquire(blocking=False) and slots.acquire(blocking=False)
        slots.release(); slots.release()

    def timeout(*args, **kwargs): raise subprocess.TimeoutExpired('validator', 20)
    monkeypatch.setattr(subprocess, 'run', timeout)
    assert api.request('POST', '/games', as_user=owner, json=payload()).status_code == 422
    assert slots.acquire(blocking=False) and slots.acquire(blocking=False)
    slots.release(); slots.release()
    assert_no_games(api)


def test_imported_game_roundtrips_existing_file_storage(tmp_path):
    # An imported game (no draft involved) survives a file-storage round-trip.
    from game_platform.json_file_store import write_snapshot, read_snapshot
    from game_platform.service import GamePlatform
    from game_platform.store import InMemoryStore
    store = InMemoryStore(); platform = GamePlatform(store=store)
    owner = platform.create_user(display_name='Owner'); body = GameImport(**payload())
    game = platform.import_agent_game( name=body.name,
        description=body.description, rules=body.game_rules(),
        code=body.client_code, server_code=body.server_code,
        game_schemas=body.game_schemas(), import_package=prepare(body))
    assert game.published is True and game.version == 1
    path = tmp_path / 'data.json'; write_snapshot(path, store.snapshot())
    assert read_snapshot(path).game_versions[0] == game


def test_openapi_documents_complete_payload(api):
    schema = api.client.app.openapi()
    body = schema['paths']['/games']['post']['requestBody']
    payload_schema = body["content"]["application/json"]["schema"]
    required = payload_schema["required"]
    assert {'unit_tests', 'translations', 'walkthrough'} <= set(required)
    assert "security" not in schema["paths"]["/games"]["post"]
    assert "loopback" in schema["paths"]["/games"]["post"]["summary"]
    assert "game_addition_request_id_and_secret" not in payload_schema["properties"]
    assert api.ok('GET', '/games/schema')['additionalProperties'] is False
    # The old /agent/games path is gone: the import lives at POST /games now.
    assert api.client.post('/agent/games', json=payload()).status_code == 404


def test_malformed_json_and_server_error_do_not_echo_source(api, monkeypatch):
    owner = api.new_user('Owner')
    headers = {'X-User-Id': owner, 'X-User-Password': api.passwords_by_user_id[owner],
               'Content-Type': 'application/json'}
    result = api.local.post('/games', content='{"private-source":', headers=headers)
    assert result.status_code == 422 and 'private-source' not in result.text
    def fail(*args, **kwargs):
        return subprocess.CompletedProcess(args=[], returncode=1, stdout='', stderr='secret internal path')
    monkeypatch.setattr(subprocess, 'run', fail)
    result = api.request('POST', '/games', as_user=owner, json=payload())
    assert result.status_code == 422 and 'secret internal path' not in result.text
    assert_no_games(api)


def test_existing_games_untouched(api):
    owner = api.new_user('Owner')
    existing = api.new_game(owner=owner)
    before = api.ok('GET', f'/games/{existing}')
    imported = api.ok('POST', '/games', as_user=owner, json=payload())
    assert imported['id'] != existing
    assert api.ok('GET', f'/games/{existing}') == before


def test_import_and_update_do_not_store_credentials(api):
    import hashlib
    import json
    created = api.ok('POST', '/games', json=payload())
    path = f"/games/{created['id']}"
    updated = api.ok('PATCH', path, json={'name': 'Updated'})
    assert updated['name'] == 'Updated'
    package = api.platform.find_game_by_id(created['id']).import_package
    assert not {'game_addition_request_id_and_secret', 'game_addition_request_secret_hash'} & package.keys()
    assert api.local.patch('/games/no-such-game', json={'name': 'Test'}).status_code == 404
    assert api.local.patch(path, json={'game_id': 'wrong'}).status_code == 422


@pytest.mark.parametrize("plaintext", [True, False])
def test_legacy_game_credentials_have_no_authority_and_are_removed_on_update(api, plaintext):
    import hashlib
    secret = 'legacy-secret-0123456789'
    digest = hashlib.sha256(secret.encode()).hexdigest()
    first = api.ok('POST', '/games', json=payload())
    platform = api.platform
    game = platform.find_game_by_id(first['id'])
    legacy = {'game_addition_request_id_and_secret': secret} if plaintext else {'game_addition_request_secret_hash': digest}
    platform._store._game_versions[game.id][0] = replace(game, import_package={**game.import_package, **legacy})
    path = f"/games/{game.id}"
    assert api.client.patch(path, json={'game_addition_request_id_and_secret': secret, 'name': 'Rejected'}).status_code == 401
    assert api.client.delete(path, headers={'X-Game-Secret': secret}).status_code == 401
    assert api.client.post(path + '/unpublish', headers={'X-Game-Secret': secret}).status_code == 401
    updated = api.ok('PATCH', path, json={'description': 'Migrated on update.'})
    assert updated['id'] == game.id and updated['version'] == 1
    migrated = platform.find_game_by_id(game.id).import_package
    assert 'game_addition_request_id_and_secret' not in migrated
    assert 'game_addition_request_secret_hash' not in migrated


def test_workflow_limit_rejects_before_storage(api):
    owner = api.new_user('Owner'); body = payload()
    body['unit_tests']['extra_documentation'] = 'x' * 400000
    assert api.request('POST', '/games', as_user=owner, json=body).status_code == 422
    assert_no_games(api)


def test_upload_timeout_releases_capacity(api, monkeypatch):
    import asyncio
    import game_platform.agent_import as module
    owner = api.new_user('Owner')
    headers = {'X-User-Id': owner, 'X-User-Password': api.passwords_by_user_id[owner],
               'Content-Type': 'application/json'}
    monkeypatch.setattr(module, 'UPLOAD_TIMEOUT_SECONDS', 0.01)
    async def slow_stream(self):
        await asyncio.sleep(.05)
        yield b'{}'
    monkeypatch.setattr(module.Request, 'stream', slow_stream)
    assert api.local.post('/games', content='{}', headers=headers).status_code == 408
    slots = api.client.app.state.import_slots
    assert slots.acquire(blocking=False) and slots.acquire(blocking=False)
    slots.release(); slots.release()
