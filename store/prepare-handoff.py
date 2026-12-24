"""Compile the local store assets into a portable inventory, without store credentials."""
import argparse
import csv
import hashlib
import json
import struct
from pathlib import Path

root = Path(__file__).resolve().parent


def field(platform, name, limit, *, bytes_limit=False):
    path = root / platform / 'en-US' / f'{name}.txt'
    value = path.read_text(encoding='utf-8').strip()
    size = len(value.encode('utf-8')) if bytes_limit else len(value)
    if not value or size > limit:
        raise ValueError(f'{path} length {size} outside 1..{limit}')
    return value


def asset(path):
    data = path.read_bytes()
    return dict(file=path.relative_to(root).as_posix(), bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest())


def png(path, expected, alpha=False, limit=8*1024*1024):
    data = path.read_bytes()
    width, height, bits, mode = struct.unpack('>IIBB', data[16:26])
    if (data[:8] != b'\x89PNG\r\n\x1a\n' or (width, height) != expected or bits != 8
            or mode != (6 if alpha else 2) or len(data) > limit):
        raise ValueError(f'{path} unexpected PNG format or size')
    return dict(**asset(path), width=width, height=height)


STEMS = ['01-build', '02-agent', '03-call', '04-checkers', '05-backgammon',
         '06-friends', '07-menu', '08-four']


def gallery(directory, expected):
    files = sorted((root / directory).glob('*.png'))
    if [path.stem for path in files] != STEMS:
        raise ValueError(f'Check gallery order in {directory}')
    return [png(path, expected) for path in files]


def public_video(path, size, bitrate):
    # Measurements apply to these exact cuts. Re-probe replacements before updating.
    video = asset(path)
    measurements = root / 'review/video-measurements.json'
    overrides = json.loads(measurements.read_text()) if measurements.is_file() else {}
    measured = overrides.get(path.name, {'sha256': MEASURED[path.name], 'videoKbps': bitrate})
    if video['sha256'] != measured['sha256']:
        raise ValueError(f'Re-probe changed video {path.name}')
    bitrate = measured['videoKbps']
    if type(bitrate) is not int or bitrate <= 0:
        raise ValueError(f'Invalid video bitrate for {path.name}')
    return dict(**video, width=size[0], height=size[1], seconds=20, fps=30,
                codec='H.264 High 4.0 progressive', videoKbps=bitrate,
                audio='AAC-LC stereo 48000 Hz, 256 kb/s target, about 250 kb/s measured')


MEASURED = {
    'ipad-preview.mp4': '65390df4b14a56f802de8d8c1f15c7482148586c397e3a4627bffcea77dd9e82',
    'iphone-preview.mp4': '343184294f4436b9bf323fd6c2a59f7d84cd71a3ff9c20d152ab19ab2b0b279a',
    'youtube.mp4': '9ec76352a8bb6c7fda2f774ab0fe8829ada6ad050c485f714c2b96cf263c8868',
}


def main():
    global root
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check inventory without changing files')
    parser.add_argument('--root', type=Path, help='VM reference store or a private staging folder')
    args = parser.parse_args()
    if args.root:
        root = args.root.resolve()
        if not args.check and root.is_relative_to(Path('/opt/game-platform/references')):
            parser.error('Regenerate in private staging and publish via the reference editor')
    owner = (root / 'review/OWNER-INPUTS.md').read_text(encoding='utf-8')
    result = json.loads(owner.split('```json\n', 1)[1].split('\n```', 1)[0])
    links = {key: result[key] for key in ('supportUrl', 'marketingUrl', 'privacyPolicyUrl',
                                         'deletionUrl', 'catalogUrl', 'communityRules', 'childSafety')}
    block = '\n'.join(f'- {key} = {value}' for key, value in links.items())
    for doc in ('MUSE.md', 'MEDIA.md', 'review/RELEASE.md', 'review/PRIVACY.md',
                'review/APPLE-PRIVACY.md'):
        if block not in (root / doc).read_text(encoding='utf-8'):
            raise ValueError(f'Update public URL map in {doc}')
    result.update(
        evidence='review/OWNER-INPUTS.md', aiSharing='review/PRIVACY.md',
        contactDiscovery={'optional': True, 'linkedToAccount': True,
                          'selection': 'Preselect available entries for matching only. Confirm before upload. Never preselect invitation recipients.',
                          'deletion': 'Chats → New chat → Delete imported contacts'},
        catalogRights=result.get('catalogRights', 'Unverified. See review/RIGHTS.md before submission.'),
        website=links['marketingUrl'], source='review/OWNER-INPUTS.md and platform en-US files',
        readiness='review/RELEASE.md', mediaInstructions='MEDIA.md',
        appCopyrightNotice='© ' + result['apple']['copyright'],
        reviewGuidesOnly=[asset(root/'review'/f'{name}-guide.mp4') for name in ('apple', 'play')])
    apple, play = root/'apple', root/'google-play'
    result['apple'].update(
        **links, name=field('apple', 'name', 30), subtitle=field('apple', 'subtitle', 30),
        keywords=field('apple', 'keywords', 100, bytes_limit=True),
        promotionalText=field('apple', 'promotional-text', 170),
        description=field('apple', 'description', 4000),
        iconReferenceOnly=png(apple/'icon-reference.png', (1024, 1024)),
        iPhone=gallery('apple/iphone', (1320, 2868)), iPad=gallery('apple/ipad', (2064, 2752)),
        optionalPreviews=[public_video(apple/'iphone-preview.mp4', (886, 1920), 10348),
                          public_video(apple/'ipad-preview.mp4', (1200, 1600), 10348)],
        appPrivacyDraft='review/APPLE-PRIVACY.md', reviewNotesDraft='review/apple-notes.txt')
    result['googlePlay'].update(
        **links, title=field('google-play', 'title', 30),
        shortDescription=field('google-play', 'short-description', 80),
        fullDescription=field('google-play', 'full-description', 4000),
        releaseNotes=field('google-play', 'release-notes', 500),
        releaseNotesScope='Only for a matching binary release',
        icon=png(play/'icon.png', (512, 512), True, 1024*1024),
        featureGraphic=png(play/'feature-graphic.png', (1024, 500)),
        phone=gallery('google-play/phone', (1080, 1920)),
        sevenInch=gallery('google-play/tablet-7', (1224, 2176)),
        tenInch=gallery('google-play/tablet-10', (1530, 2720)),
        optionalVideoSource=public_video(play/'youtube.mp4', (1080, 1920), 599),
        videoTitle=field('google-play', 'youtube-title', 100),
        videoDescription=field('google-play', 'youtube-description', 5000),
        videoCaptions='google-play/en-US/youtube-captions.srt',
        altText='google-play/en-US/alt-text.csv', dataSafetyWorksheet='review/PRIVACY.md',
        accessDraft='review/play-access.txt')
    if (result['apple']['name'] != result['googlePlay']['title']
            or result['apple']['subtitle'] != result['googlePlay']['shortDescription']):
        raise ValueError('Reconcile the approved common title and short line')
    with (play/'en-US/alt-text.csv').open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    if ([r['asset'] for r in rows] != ['icon', 'feature-graphic', *STEMS]
            or any(not 0 < len(r['alt_text']) <= 140 for r in rows)):
        raise ValueError('Check Play accessibility fields')
    for name, limit in [('apple-notes', 4000), ('play-access', 500)]:
        if not 0 < len((root/'review'/f'{name}.txt').read_text(encoding='utf-8').strip()) <= limit:
            raise ValueError(f'Check {name} length')
    result['publicTextFiles'] = [asset(f) for directory in (apple, play)
                                 for f in sorted((directory/'en-US').iterdir()) if f.is_file()]
    path = root/'handoff.json'
    output = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.check:
        if path.read_text(encoding='utf-8') != output:
            raise ValueError('Stale handoff.json. Reconcile authoritative inputs and regenerate.')
    else:
        path.write_text(output, encoding='utf-8')


if __name__ == '__main__':
    main()
