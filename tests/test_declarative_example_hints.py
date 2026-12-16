"""Example affordances describe actual legal next actions, not piece styling."""
import json
from pathlib import Path

import pytest

from game_platform.agent_import import GameImport
from game_platform.declarative_ui import DeclarativeLogic
from game_platform.tests.game_cases import game_cases
from game_platform.tools.declarative_demo import DEMO_KINDS

EXAMPLES=Path(__file__).resolve().parents[1]/'games'/'declarative'


def inputs(kind):
    body=GameImport.model_validate(json.loads((EXAMPLES/(kind+'.json')).read_text()))
    case=body.unit_tests['cases'][0]
    view=case['view_of_mover']
    ctx = case['ctx']
    seat = next(i for i, player in enumerate(ctx['players']) if player['id'] == case['player_id'])
    players = [
        {'player_id': player['id'], 'player_index': index, 'kind': player['kind'],
         'name': player.get('display_name', '')}
        for index, player in enumerate(ctx['players'])
    ]
    message={'type':'state_changed','state':view,'view':view,'status':'ongoing',
             'players':players,'turn_of_player_indices':[seat],
             'acting_for_player_index':seat,'my_player_index':seat,'move_count':ctx['move_count']}
    return DeclarativeLogic(body.declarative_ui),message


@pytest.mark.parametrize('kind', game_cases(DEMO_KINDS))
def test_examples_declare_only_real_piece_actions(kind):
    logic,message=inputs(kind)
    scene=logic.reduce(message)['scene']
    for piece in scene['pieces']:
        assert 'actions' in piece
        # No example rule asks the player to rotate or resize a placed piece.
        assert not {'rotate','scale'}.intersection(piece['actions'])
        assert piece['actions']==[]

@pytest.mark.parametrize('kind', game_cases(DEMO_KINDS))
@pytest.mark.parametrize('mode', ['spectator','replay','over'])
def test_examples_remove_action_hints_outside_live_turn(kind,mode):
    logic,message=inputs(kind)
    if mode=='spectator':message.update(acting_for_player_index=None,my_player_index=None)
    if mode=='replay':message['replay']={'index':0,'total':2}
    if mode=='over':message['status']='over'
    scene=logic.reduce(message)['scene']
    assert not scene['targets']
    assert not scene['controls']
    assert all(piece['actions']==[]for piece in scene['pieces'])
