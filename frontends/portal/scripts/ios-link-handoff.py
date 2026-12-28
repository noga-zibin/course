"""Identify a dead XCTest connection during iOS link confirmation only."""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree


UNREACHABLE = 'maestro.DeviceUnreachableException: Device became unreachable during '


def interrupted(folder):
    try:
        failures = ElementTree.parse(folder/'junit.xml').findall('.//failure')
        if len(failures) != 1:
            return False
        failure = failures[0].text or ''
        commands, = folder.rglob('commands.json')
        events = json.loads(commands.read_text())
        # Require the exact completed prefix. No Open tap, game action,
        # screenshot or second attempt may be replayed.
        prefix = [(list(event['command']), event['metadata']['status']) for event in events]
        if len(prefix) != 7 or prefix[:5] != [
            (['defineVariablesCommand'], 'COMPLETED'),
            (['applyConfigurationCommand'], 'COMPLETED'),
            (['runFlowCommand'], 'COMPLETED'),
            (['assertConditionCommand'], 'COMPLETED'),
            (['openLinkCommand'], 'COMPLETED'),
        ]:
            return False
        if (events[3]['command']['assertConditionCommand']['condition']['visible']['textRegex'] != '^Match menu$'
                or events[4]['command']['openLinkCommand']['link'] != '${LOCAL_ROUTE}'
                or 'Single-player matches' not in events[6]['command']['assertConditionCommand']['condition']['visible']['textRegex']):
            return False
        if failure.startswith(UNREACHABLE):
            return prefix[5:] == [(['runFlowCommand'], 'RUNNING'), (['assertConditionCommand'], 'RUNNING')]
        if failure != 'Unknown error' or prefix[5:] != [(['runFlowCommand'], 'FAILED'), (['assertConditionCommand'], 'FAILED')]:
            return False
        # Maestro can finalize the two commands and omit the cause from JUnit
        # when XCTest dies during the system prompt snapshot (52256067438).
        log = (commands.parent/'logs'/'maestro.log').read_text(errors='replace')
        return UNREACHABLE in log and 'Transport unreachable while processing ' in log
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError):
        return False


if __name__ == '__main__':
    sys.exit(0 if interrupted(Path(sys.argv[1])) else 1)
