"""Identify a dead XCTest connection during iOS link confirmation only."""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree


def interrupted(folder):
    try:
        failures = ElementTree.parse(folder/'junit.xml').findall('.//failure')
        if len(failures) != 1 or not (failures[0].text or '').startswith(
                'maestro.DeviceUnreachableException: Device became unreachable during '):
            return False
        commands, = folder.rglob('commands.json')
        events = json.loads(commands.read_text())
        # Require the exact completed prefix. No Open tap, game action,
        # screenshot, failed assertion or second attempt may be replayed.
        prefix = [(list(event['command']), event['metadata']['status']) for event in events]
        return (prefix == [
            (['defineVariablesCommand'], 'COMPLETED'),
            (['applyConfigurationCommand'], 'COMPLETED'),
            (['runFlowCommand'], 'COMPLETED'),
            (['assertConditionCommand'], 'COMPLETED'),
            (['openLinkCommand'], 'COMPLETED'),
            (['runFlowCommand'], 'RUNNING'),
            (['assertConditionCommand'], 'RUNNING'),
        ] and events[3]['command']['assertConditionCommand']['condition']['visible']['textRegex'] == '^Match menu$'
            and events[4]['command']['openLinkCommand']['link'] == '${LOCAL_ROUTE}'
            and 'Single-player matches' in events[6]['command']['assertConditionCommand']['condition']['visible']['textRegex'])
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError):
        return False


if __name__ == '__main__':
    sys.exit(0 if interrupted(Path(sys.argv[1])) else 1)
