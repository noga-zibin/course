from pathlib import Path

from game_platform.json_file_store import JsonFileStore
from game_platform.tests.helpers import Api


def test_unpublish_hides_public_routes_and_all_user_libraries(api: Api):
    owner, other = api.new_user('owner'), api.new_user('other')
    game = api.new_game(owner=owner, allowed_player_counts=[1])
    assert api.request('POST', f'/games/{game}/unpublish').status_code == 401
    assert api.request('POST', f'/games/{game}/unpublish', as_user=other).status_code == 401
    api.ok('PUT', f'/users/me/saved-games/{game}', as_user=owner)
    before = api.ok('GET', f'/games/{game}')
    hidden = api.ok('POST', f'/games/{game}/unpublish', as_user=owner)
    assert not hidden['published']
    assert hidden['version'] == before['version']
    assert hidden['code'] == before['code']
    assert api.ok('GET', '/games') == []
    assert api.ok('GET', '/games', params={'owner_user_id':owner}) == []
    for caller in [None, other, owner]:
        assert api.request('GET', f'/games/{game}', as_user=caller).status_code == 404
        assert api.request('GET', f'/games/{game}/versions/1', as_user=caller).status_code == 404
    assert api.ok('GET', '/users/me/saved-games', as_user=owner) == []
    assert api.request('POST', '/matches', as_user=owner, json={'game_id':game}).status_code == 404
    # An account's login alone does not authorize game-content updates.
    assert api.client.patch(f'/games/{game}', headers={
        'X-User-Id': owner, 'X-User-Password': api.passwords_by_user_id[owner],
    }, json={'name':'private'}).status_code == 401
    # The helper supplies a direct loopback connection for fixture games;
    # an authenticated metadata-only patch republishes without replacing code.
    updated = api.request('PATCH', f'/games/{game}', as_user=owner, json={'name':'private'})
    assert updated.status_code == 200, updated.text
    assert updated.json()['name'] == 'private'
    assert updated.json()['version'] == before['version']
    assert updated.json()['code'] == before['code']
    assert updated.json()['published'] is True


def test_existing_matches_stay_public_and_participants_keep_playing_after_unpublish(api: Api):
    owner, a, b, outsider = [api.new_user(name) for name in ['owner','a','b','outsider']]
    game = api.new_game(owner=owner, allowed_player_counts=[2,3], allows_join_mid_match=True)
    match = api.new_match(owner=a, game_id=game, joiners=[b], start=True)
    api.ok('POST', f'/games/{game}/unpublish', as_user=owner)
    for caller in [None, outsider, owner]:
        assert api.request('GET', f'/matches/{match}', as_user=caller).status_code == 200
        assert api.request('GET', f'/matches/{match}/moves', as_user=caller).status_code == 200
        assert api.request('GET', f'/games/{game}/versions/1', as_user=caller).status_code == 404
        assert api.ok('GET', f'/matches/{match}/game', as_user=caller)['version'] == 1
    assert api.request('POST', f'/matches/{match}/join', as_user=outsider).status_code == 409
    for participant in [a,b]:
        assert api.ok('GET', f'/games/{game}/versions/1', as_user=participant)['published'] is False
        assert api.ok('GET', f'/matches/{match}', as_user=participant)['status'] == 'ongoing'
    assert api.move(match, as_user=a, next_turn=1, state={'turn':1}).status_code == 201
    assert api.move(match, as_user=b, next_turn=None, state={'done':True}).status_code == 201


def test_unpublish_then_resubmit_republishes_and_delete(api: Api):
    from game_platform.tests.test_agent_import import payload, translations_for

    owner = api.new_user('owner')
    body = payload()
    first = api.ok('POST', '/games', as_user=owner, json=body)
    assert first['published'] is True
    hidden = api.ok('POST', f"/games/{first['id']}/unpublish", as_user=owner)
    assert not hidden['published']
    assert api.ok('GET', '/games') == []
    updated = payload()
    updated['description'] = 'Reach three by adding one, republished.'
    updated['translations'] = translations_for(updated)
    second = api.ok('PATCH', f"/games/{first['id']}", as_user=owner, json=updated)
    assert second['id'] == first['id'] and second['version'] == first['version']
    assert second['published'] is True
    assert api.ok('GET', f"/games/{first['id']}") == second
    api.ok('POST', f"/games/{first['id']}/unpublish", as_user=owner)
    api.ok('DELETE', f"/games/{first['id']}", as_user=owner)
    assert api.request('GET', f"/games/{first['id']}").status_code == 404


def test_unpublish_survives_restart_without_exposing_source(tmp_path: Path):
    path = tmp_path/'data.json'
    store = JsonFileStore(path)
    api = Api(store=store)
    owner = api.new_user('owner')
    game = api.new_game(owner=owner)
    api.ok('POST', f'/games/{game}/unpublish', as_user=owner)
    store.close()
    restored = JsonFileStore(path)
    try:
        client = Api(store=restored)
        client.passwords_by_user_id = api.passwords_by_user_id
        assert client.ok('GET','/games') == []
        assert client.request('GET',f'/games/{game}').status_code == 404
        assert client.request('GET', f'/games/{game}', as_user=owner).status_code == 404
        hidden = restored.get_game(game)
        assert hidden.published is False
        assert hidden.code == '<div>amber</div>'
    finally:
        restored.close()
