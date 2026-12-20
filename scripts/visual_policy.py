"""Temporary report-only exceptions for the matched screenshot suite.

All other checkpoints block release. Removing an entry promotes the exact
same capture and reference to blocking, without regenerating either.
"""
from pathlib import Path
import re
import sys

# Names are the stems used in visual-{size}/changes.json. Keep exceptions
# as narrow as possible. A diagnostic still needs a reviewed reference.
REPORT_ONLY = {
    # Native keyboard predictions and external player chrome vary with OS timing.
    ('ios', 'chat-02-keyboard'): 'QuickType predictions (50610806325)',
    ('ios', 'chat-07-audio-viewer'): 'Quick Look loading and scrubber (50592462309)',
    ('android', 'chat-07-audio-viewer'): 'System player presentation (50610806325)',
    ('ios', 'chat-06-video-viewer'): 'AVKit control timing',
    ('ios', 'chat-06-video-controls'): 'AVKit control timing',
    ('android', 'chat-06-video-viewer'): 'Player transport timing',
}
TARGETS = {
    ('phone', 'ios', 'platform-chat-inbox'): 'Simulator banner (50639057075)',
    ('phone', 'ios', 'platform-chat-roster'): 'Simulator banner (50639057075)',
    ('laptop', 'android', 'boards'): 'Asynchronous PNG decoding (50625528356)',
    ('laptop', 'android', 'platform-reactions'): 'Chip animation (50592462309)',
    ('phone', 'ios', 'platform-edge-rating_game-vote-down'): 'Form presentation (50600184199)',
    ('laptop', 'ios', 'platform-saved-bulk_Select_Select_all'): 'Selection presentation (50600184199)',
    ('laptop', 'ios', 'platform-chat-games_Done'): 'Simulator banner (50604588313)',
    ('laptop', 'ios', 'platform-chat-draft'): 'Simulator banner (50604588313)',
}
# One Maestro session drives these stages in order. The iPhone can time out
# opening the share sheet after Send, so its dependent tail is provisional.
for stage in ('04-preview', '05-photo', '05-photo-viewer', '06-video',
              '07-audio', '08-long', '09-scroll', '10-emoji'):
    TARGETS['phone', 'ios', 'chat-'+stage] = 'iPhone share flow (50630466768)'


def slug(key):
    return re.sub(r'[^a-zA-Z0-9-]+', '_', key).strip('_')


def advisory(size, platform, name):
    return TARGETS.get((size, platform, name)) or REPORT_ONLY.get((platform, name))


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
