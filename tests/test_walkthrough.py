"""Guided walkthroughs: import-model shape, translation coverage, publish
replay validation, and serving. The fixture game is the hand-written counter
example (add one until three); its only legal move is {"add": 1}."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from game_platform.agent_import import GameImport, prepare
from game_platform.game_walkthrough import replay_walkthrough
from game_platform.i18n import LOCALE_CODES as LANGUAGES
from game_platform.service import InvalidRequestError

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
GAMES = Path(__file__).resolve().parent.parent / 'games' / 'declarative'

WALKTHROUGH = {
    'steps': [
        {'text': 'This is the counter. It starts at zero.', 'move': None},
        {'text': 'Add one: the counter goes to 1.', 'move': {'add': 1}},
        {'text': 'Add another: the counter goes to 2.', 'move': {'add': 1}},
        {'text': 'One more reaches 3 and wins.', 'move': {'add': 1}},
    ]
}


def translations_for(body):
    """Marked translations covering the payload's strings, the tutorial
    vocabulary and any walkthrough blurbs (which share that vocabulary)."""
    from game_platform.game_tutorial import vocabulary
    from game_platform.game_text import extract_strings
    table = (body.get('declarative_ui') or {}).get('strings') or extract_strings(body.get('client_code', '')) or {}
    tutorial_vocab = vocabulary(body['tutorial']['html'])
    for step in (body.get('walkthrough') or {}).get('steps', []):
        if step.get('text') and step['text'] not in tutorial_vocab:
            tutorial_vocab.append(step['text'])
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


def payload(walkthrough=WALKTHROUGH):
    body = json.loads((EXAMPLES / 'agent-game.json').read_text())
    from game_platform.declarative_ui import client_document
    body['client_code'] = client_document(body['declarative_ui'])
    body.pop('walkthrough', None)
    if walkthrough is not None:
        body['walkthrough'] = walkthrough
    body['translations'] = translations_for(body)
    return body


# --- Phase 1: the import model accepts a well-formed walkthrough only. ---

def test_import_model_accepts_a_walkthrough():
    body = GameImport.model_validate(payload())
    assert body.walkthrough is not None
    assert [step.text for step in body.walkthrough.steps] == [s['text'] for s in WALKTHROUGH['steps']]
    assert body.walkthrough.steps[0].move is None
    assert body.walkthrough.steps[1].move == {'add': 1}


def test_import_model_requires_a_walkthrough():
    with pytest.raises(ValidationError, match='walkthrough'):
        GameImport.model_validate(payload(walkthrough=None))


@pytest.mark.parametrize('walkthrough', [
    {'steps': [{'text': 'Only narration.'}]},
    {'steps': [{'text': '  ', 'move': {}}]},
    {'steps': []},                                                   # no steps
    {'steps': [{'move': None}]},                                    # step without a blurb
    {'steps': [{'text': '', 'move': None}]},                         # empty blurb
    {'steps': [{'text': 'Hi', 'move': None, 'extra': 1}]},           # unknown step field
    {'steps': [{'text': 'Hi', 'move': None}], 'extra': 1},           # unknown walkthrough field
    {'steps': [{'text': 'Hi', 'move': {}}] * 4097},                  # too many steps
    {'steps': [{'text': 'Hi', 'move': 'add'}]},                      # move is not an object
    {'steps': 'not-a-list'},
])
def test_import_model_rejects_malformed_walkthroughs(walkthrough):
    body = payload(walkthrough=None)
    body['walkthrough'] = walkthrough
    with pytest.raises(ValidationError):
        GameImport.model_validate(body)


def test_translations_must_cover_walkthrough_blurbs():
    body = payload()
    # Drop one blurb from the Spanish tutorial strings: coverage is exact,
    # so validation must refuse the package before anything is stored.
    del body['translations']['es']['tutorial_strings'][WALKTHROUGH['steps'][1]['text']]
    with pytest.raises(InvalidRequestError, match='Translation for es is incomplete'):
        prepare(GameImport.model_validate(body))


def test_import_with_walkthrough_is_published_and_served(api):
    owner = api.new_user('Owner')
    body = payload()
    result = api.request('POST', '/games', as_user=owner, json=body)
    assert result.status_code == 201, result.text
    g = result.json()
    assert g['walkthrough'] == WALKTHROUGH
    # Blurbs are served translated through tutorial_strings, like the tutorial.
    assert g['translations']['es']['tutorial_strings'][WALKTHROUGH['steps'][0]['text']] == \
        '[es] ' + WALKTHROUGH['steps'][0]['text']
    assert g['translations']['en']['tutorial_strings'][WALKTHROUGH['steps'][0]['text']] == \
        WALKTHROUGH['steps'][0]['text']
    fetched = api.ok('GET', f"/games/{g['id']}")
    assert fetched['walkthrough'] == WALKTHROUGH


@pytest.mark.parametrize('route', ['/games', '/games/declarative'])
def test_import_without_walkthrough_is_rejected(api, route):
    owner = api.new_user('Owner')
    result = api.request('POST', route, as_user=owner, json=payload(walkthrough=None))
    assert result.status_code == 422
    assert 'walkthrough' in result.text


# --- Phase 2: the publish replay against the game's own server code. ---

def counter():
    body = json.loads((EXAMPLES / 'agent-game.json').read_text())
    schemas = {k: body['unit_tests'][k + '_schema'] for k in ('state', 'move', 'view')}
    return body['server_code'], schemas


def test_replay_accepts_a_legal_script():
    server_code, schemas = counter()
    assert replay_walkthrough(server_code, schemas, WALKTHROUGH, [1]) == []


def test_walkthrough_seeds_and_move_counts_match_the_portal(monkeypatch):
    from game_platform import game_walkthrough

    calls = []

    class RecordingLogic:
        def __init__(self, *args, **kwargs):
            pass

        def call(self, name, *args, ctx, seed):
            calls.append((name, ctx['move_count'], seed))
            return {'state': {}, 'turn': None if name == 'applyMove' and ctx['move_count'] == 2 else [ctx['players'][0]['id']]}

    monkeypatch.setattr(game_walkthrough, 'GameLogic', RecordingLogic)
    script = {'seed': 2**32 - 1, 'vary_seed': True, 'steps': [
        {'text': 'Opening.'}, {'text': 'First move.', 'move': {}},
        {'text': 'Pause here.'}, {'text': 'Second move.', 'move': {}},
        {'text': 'Third move wins.', 'move': {}},
    ]}
    assert replay_walkthrough('', {}, script, [1]) == []
    assert calls == [
        ('newMatch', 0, 2**32 - 1), ('viewFor', 0, 2**32 - 1),
        ('applyMove', 0, 0), ('viewFor', 1, 2**32 - 1),
        ('applyMove', 1, 1), ('viewFor', 2, 2**32 - 1),
        ('applyMove', 2, 2), ('viewFor', 3, 2**32 - 1),
    ]


def test_replay_rejects_an_illegal_move_and_names_the_step():
    server_code, schemas = counter()
    broken = {'steps': [
        {'text': 'Start.', 'move': None},
        {'text': 'Add two at once.', 'move': {'add': 2}},
    ]}
    problems = replay_walkthrough(server_code, schemas, broken, [1])
    assert len(problems) == 1
    assert 'step 2' in problems[0] and 'rejected' in problems[0]


def test_replay_rejects_a_move_scripted_after_the_game_ends():
    server_code, schemas = counter()
    broken = {'steps': [
        {'text': 'One.', 'move': {'add': 1}},
        {'text': 'Two.', 'move': {'add': 1}},
        {'text': 'Three wins.', 'move': {'add': 1}},
        {'text': 'Four is impossible.', 'move': {'add': 1}},
    ]}
    problems = replay_walkthrough(server_code, schemas, broken, [1])
    assert len(problems) == 1
    assert 'step 4' in problems[0] and 'already over' in problems[0]


def test_replay_follows_the_turn_to_the_other_seat():
    body = json.loads((GAMES / 'tictactoe.json').read_text())
    schemas = {k: body['unit_tests'][k + '_schema'] for k in ('state', 'move', 'view')}
    legal = {'steps': [
        {'text': 'X takes the center.', 'move': {'cell': 4}},
        {'text': 'O answers in a corner.', 'move': {'cell': 0}},
        {'text': 'X builds on the center.', 'move': {'cell': 1}},
        {'move': {'cell': 3}},
        {'text': 'The bottom middle completes the column.', 'move': {'cell': 7}},
    ]}
    assert replay_walkthrough(body['server_code'], schemas, legal, [2]) == []
    # The same cell twice in a row is legal as a first move and illegal as
    # the second step: legality is judged at each step's own position.
    out_of_order = {'steps': [
        {'text': 'X takes the center.', 'move': {'cell': 4}},
        {'text': 'O tries the same cell.', 'move': {'cell': 4}},
    ]}
    problems = replay_walkthrough(body['server_code'], schemas, out_of_order, [2])
    assert len(problems) == 1
    assert 'step 2' in problems[0]


def test_prepare_rejects_a_broken_walkthrough():
    broken = {'steps': [
        {'text': 'Add two at once.', 'move': {'add': 2}},
    ]}
    with pytest.raises(InvalidRequestError, match='Walkthrough validation failed'):
        prepare(GameImport.model_validate(payload(walkthrough=broken)))


# --- Phase 3: the update path. A walkthrough can be PATCHed onto a game
# that was published without one, and it survives unrelated edits. ---

def _create(api, owner, body):
    result = api.request('POST', '/games', as_user=owner, json=body)
    assert result.status_code == 201, result.text
    return result.json()


def _patch(api, owner, game_id, **fields):
    return api.request('PATCH', f'/games/{game_id}', as_user=owner,
                       json=fields)


def test_patch_adds_a_walkthrough_to_an_existing_game(api):
    owner = api.new_user('Owner')
    body = payload()
    model = GameImport.model_validate(body)
    package = prepare(model)
    del package['walkthrough']
    for locale, translation in translations_for(payload(walkthrough=None)).items():
        package['translations'][locale] = translation
    legacy = api.platform.import_agent_game(
        name=model.name, description=model.description, rules=model.game_rules(),
        code=model.client_code, server_code=model.server_code, game_schemas=model.game_schemas(),
        import_package=package)
    game = api.ok('GET', f'/games/{legacy.id}')
    assert 'walkthrough' not in game
    result = _patch(api, owner, game['id'],
                    walkthrough=WALKTHROUGH, translations=payload()['translations'])
    assert result.status_code == 200, result.text
    assert result.json()['walkthrough'] == WALKTHROUGH
    fetched = api.ok('GET', f"/games/{game['id']}")
    assert fetched['walkthrough'] == WALKTHROUGH


def test_patch_walkthrough_and_translations_together(api):
    # The demo shape: a new script whose blurbs arrive with their translations.
    second = {'steps': [
        {'text': 'Watch the counter climb.', 'move': {'add': 1}},
        {'text': 'Once more, to two.', 'move': {'add': 1}},
        {'text': 'Add one to reach the target and finish.', 'move': {'add': 1}},
    ]}
    owner = api.new_user('Owner')
    body = payload()
    game = _create(api, owner, body)
    covered = payload(walkthrough=None)
    covered['walkthrough'] = second
    result = _patch(api, owner, game['id'],
                    walkthrough=second, translations=translations_for(covered))
    assert result.status_code == 200, result.text
    fetched = api.ok('GET', f"/games/{game['id']}")
    assert fetched['walkthrough'] == second
    assert fetched['translations']['es']['tutorial_strings']['Watch the counter climb.'] == \
        '[es] Watch the counter climb.'


def test_patch_unrelated_field_keeps_the_walkthrough(api):
    owner = api.new_user('Owner')
    body = payload()
    game = _create(api, owner, body)
    assert game['walkthrough'] == WALKTHROUGH
    result = _patch(api, owner, game['id'],
                    description='An updated description.')
    assert result.status_code == 200, result.text
    assert result.json()['description'] == 'An updated description.'
    assert result.json()['walkthrough'] == WALKTHROUGH
    fetched = api.ok('GET', f"/games/{game['id']}")
    assert fetched['walkthrough'] == WALKTHROUGH


def test_patch_rejects_an_illegal_walkthrough_and_names_the_step(api):
    owner = api.new_user('Owner')
    body = payload()
    game = _create(api, owner, body)
    broken = {'steps': [
        {'text': 'Add two at once.', 'move': {'add': 2}},
    ]}
    covered = payload(walkthrough=None)
    covered['walkthrough'] = broken
    result = _patch(api, owner, game['id'],
                    walkthrough=broken, translations=translations_for(covered))
    assert result.status_code == 422, result.text
    assert 'step 1' in result.text
    fetched = api.ok('GET', f"/games/{game['id']}")
    assert fetched['walkthrough'] == WALKTHROUGH


@pytest.mark.parametrize(('steps', 'error'), [
    (WALKTHROUGH['steps'][:-1], 'end the match'),
    ([WALKTHROUGH['steps'][0], {'move': {'add': 1}}, *WALKTHROUGH['steps'][2:]], 'first three'),
    ([*WALKTHROUGH['steps'], {'text': 'Afterword'}], 'finishing move'),
])
def test_replay_requires_an_explained_opening_and_terminal_move(steps, error):
    code, schemas = counter()
    assert error in replay_walkthrough(code, schemas, {'steps': steps}, [1])[0]


def test_walkthrough_must_choose_a_supported_player_count():
    code, schemas = counter()
    assert 'seat counts' in replay_walkthrough(code, schemas, {**WALKTHROUGH, 'player_count': 2}, [1])[0]


def test_independent_tutorial_boards_and_exercises(api):
    body = payload()
    owner = api.new_user('Owner')
    game = _create(api, owner, body)
    path = f"/games/{game['id']}"
    exercise = {'text': 'Increase the count by one.', 'view': {'n': 1},
                'answer': {'add': 1}, 'events': [{'type': 'tap', 'id': 'add'}]}
    lesson = {'declarative_ui': body['declarative_ui'], 'examples': [2, 1],
              'steps': [{'text': 'Start at one.', 'view': {'n': 1}}, exercise]}

    def update(value):
        return api.request('PATCH', path, as_user=owner, json={'interactive_tutorial': value})

    assert update({'examples': [4]}).status_code == 422
    assert update({'examples': [1, 3]}).status_code == 200
    assert api.ok('GET', path)['interactive_tutorial'] == {'examples': [1, 3]}
    response = update(lesson)
    assert response.status_code == 200, response.text
    assert response.json()['version'] == game['version']
    assert update({**lesson, 'steps': [{**exercise, 'answer': {'add': 2}}]}).status_code == 422
    current = api.ok('GET', path)
    assert current['interactive_tutorial'] == lesson
    assert current['walkthrough'] == game['walkthrough']
