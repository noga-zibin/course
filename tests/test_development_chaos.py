"""Private submission credentials never reach the disposable browser candidate."""
import json
from pathlib import Path
import runpy
import sys

import pytest

from game_platform.agent_import import GameImport


def test_development_chaos_candidate_excludes_submission_credential():
    repo = Path(__file__).resolve().parents[1]
    payload = json.loads((repo / 'examples/agent-game.json').read_text())
    credential = 'private-development-credential-never-in-browser'
    body = GameImport.model_validate(payload)
    builder = runpy.run_path(str(repo / 'audit/submission-browser.py'))['development_candidate']

    candidate = builder(body)

    assert credential not in json.dumps(candidate)
    assert 'game_addition_request_id_and_secret' not in candidate['game']
    assert candidate['game']['server_code'] == body.server_code
    assert candidate['game']['declarative_ui'] == body.declarative_ui
    assert candidate['game']['walkthrough'] == body.walkthrough.model_dump()
    assert candidate['game']['allowed_player_counts'] == body.allowed_player_counts


def test_invalid_development_package_does_not_print_private_payload(tmp_path, monkeypatch, capsys):
    repo = Path(__file__).resolve().parents[1]
    payload = json.loads((repo / 'examples/agent-game.json').read_text())
    credential = 'private-invalid-development-package-credential'
    payload['game_addition_request_id_and_secret'] = credential
    payload['allowed_player_counts'] = 'invalid'
    path = tmp_path / 'private-game.json'
    path.write_text(json.dumps(payload))
    monkeypatch.setattr(sys, 'argv', ['submission-browser.py', 'candidate', '--game-package', str(path)])
    entry = runpy.run_path(str(repo / 'audit/submission-browser.py'))['main']

    with pytest.raises(SystemExit) as error:
        entry()

    assert error.value.code == 2
    output = capsys.readouterr()
    assert 'failed validation' in output.err
    assert credential not in output.err + output.out


@pytest.mark.parametrize('lesson', [
    None,
    {'examples': [1]},
    {'examples': [1], 'translations': {'es': {'Select': 'Elige'}},
     'declarative_ui': {'strings': {'prompt': 'Select'}},
     'steps': [{'text': 'Select', 'view': {'id': 'left'}, 'answer': {'pick': 'left'},
                'events': [{'type': 'tap', 'id': 'left'}]}]},
])
def test_disposable_catalog_preserves_interactive_lesson(lesson):
    from game_platform.e2e.catalog import catalog_game
    from game_platform.schemas import GameOut

    repo = Path(__file__).resolve().parents[1]
    payload = json.loads((repo / 'examples/agent-game.json').read_text())
    payload['interactive_tutorial'] = lesson
    builder = runpy.run_path(str(repo / 'audit/submission-browser.py'))['development_candidate']
    row = builder(GameImport.model_validate(payload))['game']

    assert row.get('interactive_tutorial') == lesson
    assert GameOut.of(catalog_game(row)).interactive_tutorial == lesson
    if lesson is None:
        assert 'interactive_tutorial' not in row


def test_disposable_catalog_preserves_verified_views_and_board_settings():
    from game_platform.e2e.catalog import catalog_game
    from game_platform.schemas import GameOut

    repo = Path(__file__).resolve().parents[1]
    payload = json.loads((repo / 'examples/agent-game.json').read_text())
    payload['match_display'] = {'controls_below_board': True}
    builder = runpy.run_path(str(repo / 'audit/submission-browser.py'))['development_candidate']
    row = builder(GameImport.model_validate(payload))['game']
    row.update(all_state_public=True, public_rules_state=True, server_code='const game = {};')

    response = GameOut.of(catalog_game(row))
    assert response.public_rules_state
    assert response.match_display == payload['match_display']
    assert response.walkthrough == row['walkthrough']

    # A legacy public declaration on its own cannot skip the game's projection.
    del row['public_rules_state']
    assert not catalog_game(row).public_rules_state
    assert not catalog_game({**row, 'all_state_public': False, 'public_rules_state': True}).public_rules_state
