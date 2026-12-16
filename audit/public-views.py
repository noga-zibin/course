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
    play_trace, publication_configurations,
)

ROOT = Path(__file__).resolve().parents[1]
def published_games():
    from urllib.parse import urlencode
    cursor = None
    while True:
        params = {'limit': 100}
        if cursor:
            params['cursor'] = cursor
        with urlopen('https://buildplay.fun/v2/games?' + urlencode(params), timeout=60) as response:
            page = json.load(response)
        yield from (row for row in page['items'] if row.get('all_state_public'))
        cursor = page.get('next_cursor')
        if not cursor:
            break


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
    if game['version'] != entry['version'] or not game.get('all_state_public'):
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


def generate_sessions(body):
    sessions = []
    for i, (mode, count, seat) in enumerate(publication_configurations(body)):
        observation = None
        failure = None
        for attempt in range(6):
            try:
                trace, observations = play_trace(
                    body, seed=903 + i + 1009 * attempt, mode=mode, human_seat=seat,
                    num_players=count, stop_after_human_move=seat is not None,
                    move_function='computerMove' if attempt == 0 else 'randomMove',
                    alternate_ui_moves=attempt > 0,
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
        items = sorted(published_games(), key=lambda row: row['id'])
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
