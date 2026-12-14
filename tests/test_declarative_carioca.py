"""Carioca (declarative edition of the reference game): rules, computer, presentation."""
import copy
import json
import os
import math
import re
import time
from pathlib import Path

import pytest

from game_platform.agent_import import GameImport, prepare
from game_platform.declarative_ui import DeclarativeLogic, validate_response
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError
from game_platform.game_testing import test_server_code as run_random_walks
from game_platform.models import GameRules

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((ROOT / 'games/declarative/carioca.json').read_text())
BODY = GameImport.model_validate(PACKAGE)
NAMES = ['Ana', 'Bea', 'Cai', 'Dev', 'Eli']


def ctx(n=2, **updates):
    players = [{'id': f'p{i}', 'kind': 'human', 'display_name': NAMES[i], 'picture_url': '', 'max_loss': 0, 'active': True} for i in range(n)]
    return {'players': players, 'pot': 0, 'move_count': 0, **updates}


def logic():
    return GameLogic(BODY.server_code, game_schemas=BODY.game_schemas())


def st(**kw):
    s = {'round': 0, 'hands': [['7H', '7S', '7D', 'KS', 'KH', 'XX', '2C', '9D'], ['4C', '5C', '6C']], 'stock': ['3S', '4S', '5S'],
         'discard': ['QD'], 'melds': [], 'down': [False, False], 'just_down': False, 'taken': None, 'to_move': 0, 'phase': 'play',
         'totals': [0, 0], 'history': [], 'last': None, 'over': False, 'winners': None}
    s.update(copy.deepcopy(kw))
    return s


def play(game, state, seat, move, n=2):
    return game.call('applyMove', state, f'p{seat}', move, ctx=ctx(n), seed=1)


def view_of(state, seat, n=2):
    return logic().call('viewFor', state, f'p{seat}', ctx=ctx(n), seed=1)


def test_package_passes_the_full_import_validation():
    prepare(BODY)
    assert PACKAGE['name'] == 'Carioca' and PACKAGE['allowed_player_counts'] == [2, 3, 4, 5] and PACKAGE['all_state_public'] is False


def test_rules_are_the_sample_servers():
    # The sample is a local reference copy and isn't in the repository.
    sample = os.environ.get('CARIOCA_SAMPLE_DIR')
    path = Path(sample) / 'server.js' if sample else ROOT / 'frontends/local-game-samples/sample-games/carioca/server.js'
    if not path.exists():
        pytest.skip('the sample Carioca is not in this checkout')
    sample = path.read_text()
    assert sample[sample.index('const SUITS'):sample.index('const game = {')].rstrip() in PACKAGE['server_code']


def test_deal():
    s = logic().call('newMatch', ctx=ctx(3), seed=2)['state']
    assert [len(h) for h in s['hands']] == [11] * 3 and len(s['discard']) == 1 and len(s['stock']) == 108 - 34 and s['phase'] == 'draw'
    with pytest.raises((InvalidMoveError, GameLogicError)):
        logic().call('newMatch', ctx=ctx(1), seed=1)


def test_draw_take_and_discard():
    game = logic()
    s = play(game, st(phase='draw'), 0, {'draw': 'discard'})['state']
    assert 'QD' in s['hands'][0] and s['discard'] == [] and s['taken'] == 'QD'
    t = play(game, st(), 0, {'discard': '9D'})['state']
    assert t['to_move'] == 1 and t['phase'] == 'draw' and t['discard'][-1] == '9D'


def test_the_contract_must_be_exact_and_cards_are_added_on_a_later_turn():
    game = logic()
    with pytest.raises((InvalidMoveError, GameLogicError)):
        play(game, st(), 0, {'meld': [['7H', '7S', '7D']]})   # round 1 needs two trios
    s = play(game, st(), 0, {'meld': [['7H', '7S', '7D'], ['KS', 'KH', 'XX']]})['state']
    assert s['down'] == [True, False] and s['just_down'] and len(s['melds']) == 2 and s['melds'][0]['owner'] == 0
    with pytest.raises((InvalidMoveError, GameLogicError)):
        play(game, {**s, 'hands': [['7C', '2C'], ['4C']]}, 0, {'add': {'meld': 0, 'cards': ['7C']}})   # same turn
    later = {**s, 'just_down': False, 'hands': [['7C', '2C'], ['4C']]}
    added = play(game, later, 0, {'add': {'meld': 0, 'cards': ['7C']}})['state']
    assert added['melds'][0]['cards'] == ['7H', '7S', '7D', '7C']


def test_going_out_ends_the_round_and_scores_the_others():
    game = logic()
    s = st(hands=[['9D'], ['4C', 'KD', 'XX']], down=[True, False])
    after = play(game, s, 0, {'discard': '9D'})['state']
    assert after['round'] == 1 and after['totals'] == [0, 4 + 10 + 50] and after['history'][0]['out'] == 0


def test_the_lowest_total_wins_after_seven_rounds():
    game = logic()
    s = st(round=6, hands=[['9D'], ['4C', 'KD']], down=[True, False], totals=[30, 20])
    res = play(game, s, 0, {'discard': '9D'})
    assert res['turn'] is None and res['state']['winners'] == [0] and res['outcome'] == {'kind': 'win', 'winner_ids': ['p0']}


def test_refusals():
    game = logic()
    for state, seat, move in [(st(), 1, {'discard': '4C'}), (st(), 0, {'discard': 'AS'}), (st(), 0, {'draw': 'stock'}),
                              (st(), 0, {'meld': [['7H', '7S', 'KS'], ['KH', 'XX', '2C']]}), (st(), 0, {'add': {'meld': 0, 'cards': ['7C']}}),
                              (st(over=True, winners=[0]), 0, {'discard': '9D'})]:
        with pytest.raises((InvalidMoveError, GameLogicError)):
            play(game, state, seat, move)


def test_hands_and_stock_stay_hidden():
    view = view_of(st(), 1)
    assert view['my_hand'] == ['4C', '5C', '6C'] and view['hand_counts'] == [8, 3] and 'hands' not in view and 'stock' not in view


@pytest.mark.parametrize('count', [2, 5])
def test_seeded_random_walks_stay_legal(count):
    report = run_random_walks(BODY.server_code, game_schemas=BODY.game_schemas(),
                              rules=GameRules(allowed_player_counts=(count,), allows_leave_mid_match=False, allows_join_mid_match=False),
                              run_seed=11 + count, max_walks=3, budget_seconds=math.inf, max_moves_per_walk=6000, contract=BODY.unit_tests)
    assert report.passed, report.failures
    assert report.walks_completed == 3


def test_computer_games_end_and_the_computer_is_quick():
    game = logic()
    times = []
    for seed in range(2):
        c = ctx(3)
        result = game.call('newMatch', ctx=c, seed=seed)
        for step in range(10000):
            if result['turn'] is None:
                break
            pid = result['turn'][0]
            started = time.perf_counter()
            move = game.call('computerMove', result['state'], pid, ctx=c, seed=step)
            times.append(time.perf_counter() - started)
            result = game.call('applyMove', result['state'], pid, move, ctx=c, seed=step)
        assert result['turn'] is None
    # The platform itself stops any call past its 0.1 s limit; check the median here.
    assert sorted(times)[len(times) // 2] < 0.1 and max(times) < 1.0


# ---- presentation ------------------------------------------------------------
UI = DeclarativeLogic(PACKAGE['declarative_ui'])


def message(view, seat, n=2, status='ongoing'):
    return {'type': 'state_changed', 'state': view, 'view': view, 'status': status, 'move_count': 4, 'my_player_index': seat,
            'acting_for_player_index': seat if view['to_move'] == seat else None,
            'turn_of_player_indices': [view['to_move']] if status == 'ongoing' else None,
            'players': [{'player_index': i, 'player_id': f'p{i}', 'kind': 'human', 'name': NAMES[i]} for i in range(n)],
            'locale': 'en', 'direction': 'ltr', 'strings': {}}


def reduce(msg, local=None, event=None):
    payload = msg if event is None else {'type': 'ui_event', 'state_changed': msg, 'event': event}
    response = UI.reduce(payload, local)
    validate_response(PACKAGE['declarative_ui'], response)
    return response


def ids(response):
    return [t['id'] for t in response['scene']['targets']]


def labels(response):
    return {l['id']: l['text'] for l in response['scene']['labels']}


def tap(msg, response, ident):
    return reduce(msg, response['local_state'], {'type': 'tap', 'id': ident})


def test_draw_buttons_and_contract_label():
    v = view_of(st(phase='draw'), 0)
    r = reduce(message(v, 0))
    assert set(ids(r)) == {'draw_stock', 'draw_discard'} and labels(r)['contract'] == 'Round 1 of 7 · Contract: two trios'
    assert tap(message(v, 0), r, 'draw_stock')['make_move'] == {'draw': 'stock'}


def test_make_groups_by_hand_and_with_suggest():
    state = st()
    v = view_of(state, 0)
    msg = message(v, 0)
    r = reduce(msg)
    hand = state['hands'][0]
    for i in range(3):
        r = tap(msg, r, f'pick-{i}-{hand[i]}')
    r = tap(msg, r, 'make_group')
    for i in (3, 4, 5):
        r = tap(msg, r, f'pick-{i}-{hand[i]}')
    r = tap(msg, r, 'make_group')
    assert labels(r)['staged'] == 'Groups ready: 7♥ 7♠ 7♦ · K♠ K♥ ★'
    assert tap(msg, r, 'put_down')['make_move'] == {'meld': [['7H', '7S', '7D'], ['KS', 'KH', 'XX']]}
    first = reduce(msg)
    suggest = next(i for i in ids(first) if i.startswith('suggest'))
    staged = tap(msg, first, suggest)
    assert tap(msg, staged, 'put_down')['make_move'] == logic().call('computerMove', state, 'p0', ctx=ctx(), seed=1)


def test_add_to_the_table_swap_a_joker_and_discard():
    melds = [{'kind': 'trio', 'rank': '7', 'cards': ['7H', '7S', '7D'], 'owner': 1},
             {'kind': 'esc', 'suit': 'C', 'low': 3, 'cards': ['3C', 'XX', '5C', '6C'], 'owner': 1}]
    state = st(hands=[['7C', '4C', '9D'], ['2D']], down=[True, True], melds=melds)
    v = view_of(state, 0)
    msg = message(v, 0)
    r = reduce(msg)
    added = tap(msg, tap(msg, r, 'pick-0-7C'), 'meld-0')
    assert added['make_move'] == {'add': {'meld': 0, 'cards': ['7C']}}
    swapped = tap(msg, tap(msg, r, 'pick-1-4C'), 'meld-1')
    assert swapped['make_move'] == {'replace': {'meld': 1, 'card': '4C'}}
    assert tap(msg, tap(msg, r, 'pick-2-9D'), 'discard')['make_move'] == {'discard': '9D'}


def test_waiting_player_and_end_screen():
    waiting = reduce(message(view_of(st(), 1), 1))
    assert not ids(waiting) and labels(waiting)['status'] == 'Rose · Ana is playing.'
    over = st(over=True, phase='over', winners=[1], totals=[90, 40])
    end = reduce(message(view_of(over, 0), 0, status='over'))
    assert labels(end)['status'] == 'Gold · Bea wins with the lowest total.' and not ids(end)


def test_every_language_has_every_string_and_placeholder():
    source = PACKAGE['declarative_ui']['strings']
    for locale, translation in PACKAGE['translations'].items():
        strings = translation['client_strings']
        assert set(strings) == set(source), locale
        for key, text in source.items():
            assert set(re.findall(r'\{\w+\}', text)) == set(re.findall(r'\{\w+\}', strings[key])), (locale, key)
