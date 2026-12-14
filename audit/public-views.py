"""Check the public state migration and prepare reusable authoring traces."""
import argparse
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import tempfile
import time
from urllib.request import urlopen

from game_platform.agent_import import GameImport
from game_platform.declarative_ui import verify_example_presentations
from game_platform.game_traces import RESOLUTIONS
from game_platform.public_game_state import verify_public_view
from game_platform.tools.game_ui_driver import (
    offered_events, play_trace, publication_configurations, scene_event,
)

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / 'games/public-view-migration.json'


def verify_fixture(path):
    package = json.loads(path.read_text())
    if not package.get('all_state_public'):
        return
    verify_public_view(package['server_code'])
    contract = package['unit_tests']
    if contract['view_schema'] != contract['state_schema']:
        raise ValueError('public view schema differs from the state schema')
    for case in contract['cases']:
        if case['view_of_mover'] != case['state'] or case['view_of_other'] != case['state']:
            raise ValueError(f"{case['name']}: before views must equal the rules state")
        if 'expected_state' in case and (
            case['expected_view_of_mover'] != case['expected_state']
            or case['expected_view_of_other'] != case['expected_state']
        ):
            raise ValueError(f"{case['name']}: after views must equal the rules state")
    verify_example_presentations(package['declarative_ui'], contract['cases'])


def build_candidate(entry):
    with urlopen(f"https://buildplay.fun/games/{entry['id']}/versions/{entry['version']}", timeout=60) as response:
        game = json.load(response)
    if hashlib.sha256(game['server_code'].encode()).hexdigest() != entry['server_code_sha256']:
        raise ValueError('reviewed runtime source changed')
    # CI can exercise the server and UI from the public pinned version. The
    # publisher converts the stored illustrated examples with the same tool.
    candidate = {
        'name': game['name'], 'all_state_public': True,
        'server_code': game['server_code'], 'declarative_ui': game['declarative_ui'],
        'unit_tests': {name + '_schema': schema for name, schema in game['game_schemas'].items()} | {'cases': []},
    }
    with tempfile.TemporaryDirectory() as directory:
        file = Path(directory) / 'public-game.json'
        file.write_text(json.dumps(candidate, ensure_ascii=False, indent=2))
        subprocess.run(['node', str(ROOT / 'tools/migrate_public_views.mjs'), str(file)], check=True)
        result = json.loads(file.read_text())
    return GameImport.model_construct(**result, allowed_player_counts=game['allowed_player_counts'])


def patchwork_event(ui, message, frame, move):
    """Use the offered advance action when no patch has been selected."""
    advance = {'type': 'tap', 'id': 'advance'}
    if advance in offered_events(frame['scene']):
        advanced = ui.reduce({'type': 'ui_event', 'event': advance, 'state_changed': message},
                             frame.get('local_state'))
        if advanced.get('make_move') == {'advance': True}:
            return advanced
    return scene_event(ui, message, frame, move)


def tap(ui, message, frame, identifier):
    event = {'type': 'tap', 'id': identifier}
    if event not in offered_events(frame['scene']):
        return None
    return ui.reduce({'type': 'ui_event', 'event': event, 'state_changed': message},
                     frame.get('local_state'))


def tap_path(ui, message, frame, move, steps):
    selected = frame
    for choices in steps:
        response = next((result for choice in choices if (result := tap(ui, message, selected, choice))), None)
        if response is None:
            break
        selected = response
        if response.get('make_move') == move:
            return response
    return scene_event(ui, message, frame, move)


def board_event(ui, message, frame, move):
    """Follow the source, destination or rotation controls on the board."""
    if isinstance(move, dict) and 'rotate' in move:
        steps = [(f"khet_piece_{move['rotate']}",), ('rotate_left' if move['dir'] < 0 else 'rotate_right',)]
    elif isinstance(move, dict) and 'from' in move and 'to' in move:
        source, destination = move['from'], move['to']
        steps = [(f'khet_piece_{source}', f'source_{source}', f'tile-{source}', f'cell-{source}'),
                 (f'khet_target_{destination}', f'to_{destination}', f'tile-{destination}', f'cell-{destination}')]
    else:
        return scene_event(ui, message, frame, move)
    return tap_path(ui, message, frame, move, steps)


def tak_event(ui, message, frame, move):
    if move['place'] >= 0:
        steps = [(f"t_{move['place']}",), (f"place_{move['piece']}",)]
    else:
        source = move['from']
        offset = (-5, 1, 5, -1)[move['dir']]
        steps = [(f'pc_{source}',)]
        for distance, amount in enumerate(move['drops'], 1):
            cell = source + offset * distance
            steps.extend([(f'pc_{cell}', f't_{cell}')] * amount)
        steps.append(('finish',))
    return tap_path(ui, message, frame, move, steps)


def battle_sheep_event(ui, message, frame, move):
    if 'place' in move:
        return tap_path(ui, message, frame, move, [(f"play_{move['place']}",)])
    option = next((option for option in ui.presentation_view(message)['options']
                   if option['from'] == move['from'] and option['direction'] == move['direction']), None)
    if option is None:
        return scene_event(ui, message, frame, move)
    steps = [(f"flock_{move['from']}",), *[('more',)] * (move['count'] - 1), (f"play_{option['to']}",)]
    return tap_path(ui, message, frame, move, steps)


def stack_duel_event(ui, message, frame, move):
    selected = frame
    for _ in range(4):
        if selected['local_state']['rot'] == move['rot']:
            return tap_path(ui, message, selected, move, [(f"col_{move['col']}",), ('drop',)])
        selected = tap(ui, message, selected, 'rotate')
        if selected is None:
            break
    return scene_event(ui, message, frame, move)


def caravan_event(ui, message, frame, move):
    if move['action'] == 'setup':
        return tap_path(ui, message, frame, move, [(f"cell-{move['cell']}",), ('confirm',)])
    selected = frame
    for color, cell in move['moves']:
        if selected['local_state']['color'] != color:
            selected = tap(ui, message, selected, f'col-{color}')
        if selected:
            selected = tap(ui, message, selected, f'cell-{cell}')
        if not selected:
            return scene_event(ui, message, frame, move)
    confirm = 'confirm' if move['moves'] else 'pass'
    return tap_path(ui, message, selected, move, [(confirm,)])


def yahtzee_event(ui, message, frame, move):
    if move['action'] == 'score':
        steps = [(f"score_{move['category']}",)]
    elif move['action'] == 'roll':
        holds = frame['local_state']['holds']
        steps = [(f'die_{index}',) for index, held in enumerate(move.get('dice', holds))
                 if held != holds[index]] + [('roll',)]
    else:
        return scene_event(ui, message, frame, move)
    return tap_path(ui, message, frame, move, steps)


def rumis_event(ui, message, frame, move):
    selected = tap(ui, message, frame, f"pc-{move['p']}")
    for _ in range(24):
        if selected is None:
            break
        if selected['local_state']['o'] == move['o']:
            for item in selected['scene']['targets']:
                if not item['id'].startswith('t-cell-'):
                    continue
                aimed = tap(ui, message, selected, item['id'])
                placed = tap(ui, message, aimed, 'confirm_place') if aimed else None
                if placed and placed.get('make_move') == move:
                    return placed
            break
        selected = tap(ui, message, selected, 'rotate_btn')
    return scene_event(ui, message, frame, move)


def generate_sessions(body):
    sessions = []
    find_event = {
        'Patchwork': patchwork_event, 'Khet': board_event, 'Petteia': board_event,
        'Tamerlane Chess': board_event, 'Three Kingdoms Chess': board_event,
        'Tak': tak_event, 'Battle Sheep': battle_sheep_event, 'Stack Duel': stack_duel_event,
        'Through the Desert': caravan_event, 'Yahtzee': yahtzee_event, 'Rumis': rumis_event,
    }.get(body.name, scene_event)
    for i, (mode, count, seat) in enumerate(publication_configurations(body)):
        observation = None
        failure = None
        for attempt in range(6):
            try:
                trace, observations = play_trace(
                    body, seed=903 + i + 1009 * attempt, mode=mode, human_seat=seat,
                    num_players=count, stop_after_human_move=seat is not None,
                    move_function='computerMove' if attempt == 0 else 'randomMove',
                    alternate_ui_moves=attempt > 0, find_event=find_event,
                )
            except ValueError as exc:
                failure = exc
                continue
            if seat is None:
                break
            observation = next((item for item in observations if item['player_index'] == seat), None)
            if observation is not None:
                break
        else:
            if failure:
                raise failure
            raise ValueError(f'no move for seat {seat} in a {count}-seat trace')
        sessions.append({
            'mode': mode, 'trace': trace, 'observation': observation,
            'config': {'num_players': count, 'human_player_index': seat,
                       'resolution': RESOLUTIONS[i % len(RESOLUTIONS)]['label'],
                       'orientation': 'horizontal' if i % 2 else 'vertical'},
        })
    return sessions


def _stop_game(*_):
    raise TimeoutError('game exceeded the individual audit budget')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['fixtures', 'live'])
    parser.add_argument('--shard', type=int, default=0)
    parser.add_argument('--shards', type=int, default=1)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--game', action='append')
    parser.add_argument('--game-timeout', type=int, default=0)
    parser.add_argument('--budget', type=int, default=0)
    args = parser.parse_args()
    if args.mode == 'fixtures':
        items = sorted((ROOT / 'games/declarative').glob('*.json'))
    else:
        items = [row for row in json.loads(REVIEW.read_text())['games'] if row['all_state_public']]
        args.output.mkdir(parents=True, exist_ok=True)
    if args.game:
        items = [item for item in items if (item.stem if isinstance(item, Path) else item['name']) in args.game]
    errors = []
    passed = 0
    selected = items[args.shard::args.shards]
    deadline = time.monotonic() + args.budget if args.budget else float('inf')
    if args.game_timeout:
        signal.signal(signal.SIGALRM, _stop_game)
    for item in selected:
        name = item.stem if isinstance(item, Path) else item['name']
        if time.monotonic() >= deadline:
            print('Shard exceeded its audit budget. Completed proofs will still be uploaded.', flush=True)
            break
        try:
            if args.game_timeout:
                signal.alarm(args.game_timeout)
            if args.mode == 'fixtures':
                verify_fixture(item)
            else:
                body = build_candidate(item)
                sessions = generate_sessions(body)
                report = {
                    'server_sha256': hashlib.sha256(body.server_code.encode()).hexdigest(),
                    'ui_sha256': hashlib.sha256(body.declarative_ui['ui_code'].encode()).hexdigest(),
                    'sessions': sessions,
                }
                (args.output / (item['id'] + '.json')).write_text(json.dumps(report, ensure_ascii=False))
            passed += 1
        except Exception as exc:
            errors.append(name)
            print(f'{name}: {type(exc).__name__}: {exc}', flush=True)
        finally:
            if args.game_timeout:
                signal.alarm(0)
    pending = len(selected) - passed - len(errors)
    print(f'{passed} passed, {len(errors)} failed, {pending} pending', flush=True)
    return passed != len(selected)


if __name__ == '__main__':
    raise SystemExit(main())
