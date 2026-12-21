import json
from pathlib import Path
import runpy

import pytest

interrupted = runpy.run_path(str(Path(__file__).parents[1] /
    'frontends/portal/scripts/ios-link-handoff.py'))['interrupted']


@pytest.mark.parametrize('operation', ['deviceInfo', 'viewHierarchy'])
def test_ios_reconnects_only_during_unfinished_link_handoff(tmp_path, operation):
    report = tmp_path / 'junit.xml'
    report.write_text('<testsuite><testcase><failure>maestro.DeviceUnreachableException: '
                      f'Device became unreachable during {operation}</failure></testcase></testsuite>')

    def event(command, data=None, status='COMPLETED'):
        return {'command': {command: data or {}}, 'metadata': {'status': status}}

    events = [
        event('defineVariablesCommand'), event('applyConfigurationCommand'), event('runFlowCommand'),
        event('assertConditionCommand', {'condition': {'visible': {'textRegex': '^Match menu$'}}}),
        event('openLinkCommand', {'link': '${LOCAL_ROUTE}'}),
        event('runFlowCommand', status='RUNNING'),
        event('assertConditionCommand', {'condition': {'visible': {
            'textRegex': '^(Open in BuildPlay|Single-player matches)$'}}}, 'RUNNING'),
    ]
    commands = tmp_path / 'commands.json'
    assert not interrupted(tmp_path)
    commands.write_text(json.dumps(events))
    assert interrupted(tmp_path)
    for other in [events[:-1], events + [event('tapOnElementCommand')],
                  events[:-1] + [event('assertConditionCommand', status='FAILED')],
                  events[:4] + [event('openLinkCommand', status='RUNNING')] + events[5:]]:
        commands.write_text(json.dumps(other))
        assert not interrupted(tmp_path)
    commands.write_text(json.dumps(events))
    report.write_text('<testsuite><testcase><failure>Assertion failed</failure></testcase></testsuite>')
    assert not interrupted(tmp_path)
