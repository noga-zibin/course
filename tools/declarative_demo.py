"""Serve the ordinary portal with thirty-five games in a disposable local store.

Every game is added through the normal HTTP submission endpoint, including all
validation. This takes a few minutes. No existing data file, production
configuration, cloud database or external translator is opened.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.machinery
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from game_platform.api import create_app
from game_platform.service import GamePlatform
from game_platform.store import InMemoryStore

KINDS = ('tictactoe','connect4','reversi','nim','mancala','gomoku','hex','domineering','memory','pig',
         'battleship','checkers','chess',
         'four_player_chess','quoridor','crazy_eights','go_fish','hearts','spades','guess_who',
         'mau_mau','dos','kisolo','thirty_one','gobblet','chutes_ladders',
         'six_mens_morris','connect6','ataxx','whist','scopa',
         'sim','paper_soccer','hackenbush','cartographers','dots_boxes','catan','oware','quarto','codenames','pentago','onitama','trivial_pursuit','love_letter','mastermind','scattergories','chinese_checkers','abalone','havannah')
DEMO_KINDS = (*KINDS, 'backgammon', 'twistfive', 'lanterntrails', 'crownfields', 'flipside', 'stitchtime', 'walledmeadows', 'carioca', 'threethirteen', 'castlerows', 'escape_circuit', 'crosswind_cove', 'cablecar_couriers', 'lantern_quay', 'beacon_blackout', 'tidepool_atlas', 'pendulum_foundry', 'go_9', 'go_13', 'go_19', 'scrabble')


@contextmanager
def _validation_import_path():
    project_root = Path(__file__).resolve().parents[1]
    spec = importlib.machinery.PathFinder.find_spec('game_platform', sys.path)
    if spec is not None and spec.origin and Path(spec.origin).resolve().parent == project_root:
        yield
        return
    with tempfile.TemporaryDirectory(prefix='declarative-demo-import-') as directory:
        package = Path(directory) / 'game_platform'
        package.mkdir()
        (package / '__init__.py').write_text(
            f'__path__ = [{json.dumps(str(project_root))}]\n', encoding='utf-8')
        previous = os.environ.get('PYTHONPATH')
        try:
            os.environ['PYTHONPATH'] = str(directory) + (
                os.pathsep + previous if previous else '')
            yield
        finally:
            if previous is None:
                os.environ.pop('PYTHONPATH', None)
            else:
                os.environ['PYTHONPATH'] = previous


def make_demo_app(*, report_path: Path | None = None):
    platform = GamePlatform(store=InMemoryStore(), computer_move_delay_seconds=0)
    app = create_app(platform, debug_tools=True, master_password=secrets.token_urlsafe(32))
    report = {'environment':'disposable loopback in-memory store', 'submission_endpoint':'POST /games/declarative', 'games':[]}
    with _validation_import_path():
        with TestClient(app) as client:
            for kind in DEMO_KINDS:
                package=json.loads((Path(__file__).resolve().parents[1]/'games'/'declarative'/(kind+'.json')).read_text())
                source={key:value for key,value in package.items() if key!='game_addition_request_id_and_secret'}
                source_hash=hashlib.sha256(json.dumps(source,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                package['game_addition_request_id_and_secret']=secrets.token_urlsafe(32)
                response=client.post('/games/declarative',json=package)
                if response.status_code != 201:
                    raise RuntimeError(f'{kind} submission failed ({response.status_code}): {response.text[:6000]}')
                game=response.json()
                report['games'].append({'kind':kind,'id':game['id'],'version':game['version'],'submission_status':201,'package_sha256_without_secret':source_hash})
                print(f'Validated and submitted {kind}',flush=True)
    if report_path:
        report_path.write_text(json.dumps(report,indent=2)+'\n')
    return app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8134)
    parser.add_argument('--report',type=Path,help='Write non-secret submission evidence JSON')
    args=parser.parse_args()
    app=make_demo_app(report_path=args.report)
    print(f'Open http://127.0.0.1:{args.port}/portal and create a guest account to play.',flush=True)
    uvicorn.run(app,host='127.0.0.1',port=args.port,log_level='warning')


if __name__=='__main__':main()
