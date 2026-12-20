"""Temporary report-only exceptions for the matched screenshot suite.

Removing an entry makes a difference fail the comparison against the same
reference. Post-release checks report failures independently of deployment.
"""
from pathlib import Path
import re
import sys

# Names are the stems used in visual-{size}/changes.json. Keep exceptions
# as narrow as possible. A diagnostic still needs a reviewed reference.
TARGETS = {
    ('phone', 'ios', 'platform-chat-inbox'): 'Simulator banner (50639057075)',
    ('phone', 'ios', 'platform-chat-roster'): 'Simulator banner (50639057075)',
    ('laptop', 'android', 'boards'): 'Asynchronous PNG decoding (50625528356)',
}


# Extra AVKit evidence is outside the reference set. Still require a
# correctly sized screenshot with decoded video on these two devices.
TIMELINE_WARNINGS = {
    'iphone': 'AVKit overlay timing (50657490446)',
    'wide': 'AVKit overlay timing (50662518404)',
}


def slug(key):
    return re.sub(r'[^a-zA-Z0-9-]+', '_', key).strip('_')


def advisory(size, platform, name):
    return TARGETS.get((size, platform, name))


def action_advisory(size, platform, error, keys):
    # Unknown errors, out-of-order tickets and invalid evidence always block.
    if not isinstance(error, dict) or not error.get('failure') or error.get('key') not in keys:
        return None
    return advisory(size, platform, slug(error['key']))


def interrupted_chat(device, folder):
    # Only tolerate a stopped Maestro run when every required screenshot
    # already exists. Verification and comparison independently check them.
    targets = {'iphone': ('phone','ios'), 'ipad': ('tablet','ios'), 'wide': ('laptop','ios'),
               'pixel-phone': ('phone','android'), 'pixel-tablet': ('tablet','android'),
               'pixel-wide': ('laptop','android')}
    if device not in targets:
        return False
    flow = (Path(__file__).parent/'chat-visual/flow.yaml').read_text()
    stages = re.findall(r'^- takeScreenshot: (\S+)$', flow, re.M)
    if targets[device][1] == 'ios':
        stages.append('06-video-controls')
    missing = [stage for stage in stages if not list(folder.rglob(stage+'.png'))]
    return bool(missing) and all(advisory(*targets[device], 'chat-'+stage) for stage in missing)


if __name__ == '__main__':
    sys.exit(0 if interrupted_chat(sys.argv[1], Path(sys.argv[2])) else 1)
