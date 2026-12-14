"""Go-specific coverage for repetition, scoring and dense board interaction."""
import json
from pathlib import Path

import pytest

from game_platform.agent_import import GameImport
from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_contract import verify_examples
from game_platform.game_logic import GameLogic, InvalidMoveError
from game_platform.tools.game_ui_driver import ui_message

pytestmark = pytest.mark.game_specific

PACKAGES = Path(__file__).resolve().parents[1] / 'games' / 'declarative'


@pytest.fixture(params=[9, 13, 19])
def go(request):
    size = request.param
    body = GameImport.model_validate(json.loads((PACKAGES / f'go_{size}.json').read_text()))
    return size, body, GameLogic(body.server_code, game_schemas=body.game_schemas())


def test_go_ko_capture_and_suicide(go):
    size, body, game = go
    ctx = body.unit_tests['cases'][0]['ctx']
    result = game.call('newMatch', ctx=ctx, seed=1)

    def play(cell):
        nonlocal result
        result = game.call('applyMove', result['state'], result['turn'][0],
                           {'action': 'place', 'cell': cell}, ctx=ctx, seed=1)

    # The white stone can be captured from the intersection above it, but immediate recapture recreates the board.
    c5, c6 = 4 * size + 2, 3 * size + 2
    for black, white in [(c5 - 1, c5), (c5 + 1, c6 - 1), (c5 + size, c6 + 1), (0, c6 - size)]:
        play(black)
        play(white)
    play(c6)
    assert result['state']['last']['captured'] == [c5]
    assert result['state']['captures'] == [1, 0]
    view = game.call('viewFor', result['state'], 'p1', ctx=ctx, seed=1)
    assert {'action': 'place', 'cell': c5} not in view['legal']
    with pytest.raises(InvalidMoveError):
        play(c5)
    play(2)
    play(1)
    play(c5)
    assert result['state']['last']['captured'] == [c6]

    # White cannot play into a surrounded corner without capturing.
    corner = size * (size - 1)
    play(corner - size)
    play(3)
    play(corner + 1)
    with pytest.raises(InvalidMoveError):
        play(corner)


def test_go_scoring_requires_agreement_on_the_same_marks(go):
    size, body, game = go
    cases = body.unit_tests['cases']
    results = verify_examples(body.server_code, body.unit_tests)
    assert all(result['passed'] for result in results), results
    marking = cases[3]
    assert len(marking['expected_state']['dead']) == 3
    final = cases[-1]
    state = final['state']
    pid = final['player_id']
    ctx = final['ctx']
    assert state['approved'] is True
    resume = game.call('applyMove', state, pid, {'action': 'resume'}, ctx=ctx, seed=1)
    assert resume['state']['phase'] == 'play' and resume['state']['passes'] == 0
    assert resume['state']['positions'] == state['positions']

    marked = game.call('applyMove', state, pid, {'action': 'mark', 'cell': size + 1}, ctx=ctx, seed=1)
    assert marked['turn'] == [pid]
    assert marked['state']['approved'] is False
    accepted = game.call('applyMove', marked['state'], pid, {'action': 'accept'}, ctx=ctx, seed=1)
    assert accepted['turn'] and accepted['turn'] != [pid]
    assert final['expected_view_of_mover']['scores'] == [4, 8.5]
    assert final['expected_payouts'] == {'p1': 7}


def test_go_scene_has_accessible_intersections_and_no_spectator_actions(go):
    size, body, game = go
    ctx = body.unit_tests['cases'][0]['ctx']
    initial = game.call('newMatch', ctx=ctx, seed=1)
    message = ui_message(game, initial, ctx, 0, 1)
    ui = DeclarativeLogic(body.declarative_ui)
    frame = ui.reduce(message)
    scene = frame['scene']
    assert len(scene['paths']) == 2 * size
    assert len(scene['targets']) == size ** 2
    assert len([piece for piece in scene['pieces'] if piece['type'] == 'star']) == (9 if size == 19 else 5)
    assert scene['targets'][0]['aria_label'] == f'Place at A{size}'
    assert scene['targets'][-1]['aria_label'] == f'Place at {"T" if size == 19 else "N" if size == 13 else "J"}1'
    assert body.declarative_ui['viewport']['camera_controls']

    def tap(ident, local=None):
        return ui.reduce({'type': 'ui_event', 'event': {'type': 'tap', 'id': ident},
                          'state_changed': message}, local)

    assert tap('action_place_cell_0')['make_move'] == {'action': 'place', 'cell': 0}
    resign = tap('resign')
    assert 'make_move' not in resign
    confirmation = ui.reduce(message, resign['local_state'])['scene']
    assert not confirmation['targets']
    assert [control['id'] for control in confirmation['controls']] == ['cancel', 'confirm_resign']
    assert tap('confirm_resign', resign['local_state'])['make_move'] == {'action': 'resign'}
    assert tap('cancel', resign['local_state'])['local_state']['confirm'] is None

    message['view'] = game.call('viewFor', initial['state'], None, ctx=ctx, seed=1)
    message.update(acting_for_player_index=None, my_player_index=None)
    spectator = ui.reduce(message)['scene']
    assert not spectator['targets'] and not spectator['controls']
