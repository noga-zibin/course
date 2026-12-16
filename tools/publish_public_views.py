"""Publish a reviewed shared-state version using recorded CI playthroughs.

The contract is read from the pinned game metadata. All writes use the normal
authoring endpoints and PATCH. The master password and Firestore access token
are read locally and are excluded from reports.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from game_platform.agent_import import GameImport
from game_platform.firestore_logging import log_firestore_attempt
from game_platform.game_traces import inputs_hash
from game_platform.public_game_state import uses_public_rules_state
from game_platform.tools.game_ui_driver import request, save_private

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://buildplay.fun'

PROJECT = 'project-c9ca4f0b-4e47-43ff-847'


def digest(source):
    return hashlib.sha256(source.encode()).hexdigest()


def current_metadata(game_id, token):
    path = f'projects/{PROJECT}/databases/(default)/documents/production_v3_games/{digest(game_id)}'
    query = Request('https://firestore.googleapis.com/v1/' + path,
                    headers={'Authorization': 'Bearer ' + token})
    log_firestore_attempt('GetDocument', document_name=path)
    with urlopen(query, timeout=45) as response:
        return json.loads(json.load(response)['fields']['json']['stringValue'])


def compact_chess_diagrams(contract):
    """Inherit the uniform font in the illustrated Los Alamos Chess boards."""
    root = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 420">'
    font = ' font-family="sans-serif"'
    for case in contract['cases']:
        for image in case['images']:
            svg = image['svg']
            if not svg.startswith(root):
                continue
            tags = re.findall(r'<text\s[^>]*>', svg)
            if tags and all(font in tag for tag in tags):
                svg = re.sub(r'<text\s[^>]*>', lambda tag: tag.group().replace(font, ''), svg)
                image['svg'] = root[:-1] + font + '>' + svg[len(root):]


def build_payload(game, metadata, credential):
    if metadata['id'] != game['id'] or metadata['version'] != game['version']:
        raise ValueError('the game version changed while reading its approved examples')
    package = metadata['import_package']
    translations = package['translations']
    language = package.get('language') or next(
        (locale for locale, item in translations.items()
         if item.get('display_name') == game['name'] and item.get('game_logic_rules') == package['rules_text']),
        'en',
    )
    fields = {key: game[key] for key in (
        'name', 'description', 'alternative_names',
        'allowed_player_counts', 'allows_leave_mid_match', 'allows_join_mid_match',
        'server_code', 'declarative_ui',
    )}
    fields['hidden_alternative_names'] = metadata.get('hidden_alternative_names', [])
    if metadata.get('category') is not None:
        fields['category'] = metadata['category']
    fields.update(all_state_public=True, game_id=game['id'], language=language,
                  rules=package['rules_text'], ui_instructions=package['ui_text'],
                  tutorial=package['tutorial'], walkthrough=package['walkthrough'], images=package['images'],
                  translations={locale: item for locale, item in translations.items() if locale != language},
                  unit_tests=package['unit_tests'])
    # The converter works only on game source and approved examples.
    with tempfile.TemporaryDirectory() as directory:
        file = Path(directory) / 'game.json'
        file.write_text(json.dumps(fields, ensure_ascii=False, indent=2))
        subprocess.run(['node', str(ROOT / 'tools/migrate_public_views.mjs'), str(file)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        fields = json.loads(file.read_text())
    if fields['name'] == 'Los Alamos Chess':
        compact_chess_diagrams(fields['unit_tests'])
    fields['game_addition_request_id_and_secret'] = credential
    return GameImport.model_validate(fields)


def check_candidate(body, proof):
    if digest(body.server_code) != proof['server_sha256']:
        raise ValueError('candidate rules differ from the tested rules')
    if digest(body.declarative_ui['ui_code']) != proof['ui_sha256']:
        raise ValueError('candidate presentation differs from the tested presentation')


def publish(entry, proof, credential, token, state, state_file, *, submit_only=False):
    path = '/games/' + entry['id']
    game = request(BASE, path)
    if not game['all_state_public']:
        raise ValueError('correct the reviewed public flag first')
    if uses_public_rules_state(game['all_state_public'], game['server_code']):
        if (digest(game['server_code']) != proof['server_sha256']
                or digest(game['declarative_ui']['ui_code']) != proof['ui_sha256']):
            raise ValueError('a different public version has since been published')
        return f'already published v{game["version"]}'
    if digest(game['server_code']) != entry['server_code_sha256']:
        raise ValueError('current rules have changed since the visibility review')
    body = build_payload(game, current_metadata(entry['id'], token), credential)
    check_candidate(body, proof)
    payload = body.model_dump()
    source = inputs_hash(payload)
    progress = state.setdefault(entry['id'], {})
    if progress.get('inputs_hash') != source:
        progress.clear()
        progress.update(inputs_hash=source, sessions=[])
    if 'submission_id' not in progress:
        result = request(BASE, '/game-test/submissions', {
            'secret': credential, 'game_name': body.name, 'body': payload,
        })
        progress['submission_id'] = result['submission_id']
        save_private(state_file, state)
    if submit_only:
        return 'submission accepted'
    common = {'secret': credential, 'submission_id': progress['submission_id']}
    if not progress.get('server_checked'):
        result = request(BASE, '/game-test/server-check', common)
        if not result.get('passed') and not result.get('checks'):
            time.sleep(3)
            result = request(BASE, '/game-test/server-check', common)
        if not result.get('passed'):
            failed = ', '.join(key for key, check in (result.get('checks') or {}).items() if not check['passed'])
            raise ValueError(result.get('error') or f'server checks failed ({failed})')
        progress['server_checked'] = True
        save_private(state_file, state)
    for index, session in enumerate(proof['sessions']):
        if index in progress['sessions']:
            continue
        record = {**common, 'mode': session['mode'], 'config': session['config'],
                  'session_id': f'public-state-{progress["submission_id"]}-{index}'}
        verified = request(BASE, '/game-test/verify-match', {**record, **session['trace']})
        if not verified.get('verified'):
            raise ValueError('recorded playthrough was rejected')
        if session['observation'] is not None:
            request(BASE, '/game-test/moves', {**record, **session['observation']})
        progress['sessions'].append(index)
        save_private(state_file, state)
    status = request(BASE, '/game-test/status?' + urlencode(common))
    if not status.get('complete'):
        raise ValueError('authoring flow incomplete: ' + '; '.join(status.get('gaps', [])))
    rechecked = request(BASE, path)
    if rechecked['version'] != game['version'] or rechecked['updated_at'] != game['updated_at']:
        raise ValueError('another edit changed the tested game during submission')
    updated = request(BASE, path, {
        'game_addition_request_id_and_secret': credential,
        'server_code': body.server_code, 'declarative_ui': body.declarative_ui,
        'unit_tests': body.unit_tests,
    }, method='PATCH')
    check_candidate(GameImport.model_construct(**updated), proof)
    if not updated['all_state_public']:
        raise ValueError('published version lost the verified visibility flag')
    return f'published v{updated["version"]}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--traces', type=Path, required=True)
    parser.add_argument('--secret-file', type=Path, required=True)
    parser.add_argument('--state-file', type=Path, required=True)
    parser.add_argument('--game', action='append')
    parser.add_argument('--submit-only', action='store_true')
    args = parser.parse_args()
    credential = args.secret_file.read_text().strip()
    if not credential:
        parser.error('the secret file is empty')
    env = {**os.environ, 'DD_TRACE_ENABLED': 'false', 'DD_REMOTE_CONFIGURATION_ENABLED': 'false'}
    state = json.loads(args.state_file.read_text()) if args.state_file.exists() else {}
    rows = json.loads(args.manifest.read_text())['games']
    entries = [
        row for row in rows if row['all_state_public'] and
        (not args.game or row['name'] in args.game or row['id'] in args.game)
    ]
    failed = False
    token = None
    token_time = 0.0
    for entry in entries:
        trace = args.traces / (entry['id'] + '.json')
        if not trace.is_file():
            if args.game:
                print(f'{entry["name"]}: no CI proof yet', flush=True)
                failed = True
            continue
        try:
            if token is None or time.monotonic() - token_time > 2700:
                token = subprocess.run(['gcloud', 'auth', 'print-access-token', '--quiet'],
                                       capture_output=True, check=True, text=True, env=env).stdout.strip()
                token_time = time.monotonic()
            result = publish(entry, json.loads(trace.read_text()), credential, token, state,
                             args.state_file, submit_only=args.submit_only)
            print(f'{entry["name"]}: {result}', flush=True)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            # A Pydantic error can reflect input data, so keep these diagnostics
            # short and scrub the secret the same way as the HTTP helper.
            message = str(exc).replace(credential, '[private secret]')
            print(f'{entry["name"]}: {message[:600]}', flush=True)
            failed = True
    return failed


if __name__ == '__main__':
    raise SystemExit(main())
