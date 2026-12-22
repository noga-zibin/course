"""Compile the local store assets into a portable inventory, without store credentials."""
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


def gallery(directory, expected, minimum, maximum):
    files = sorted((root / directory).glob('*.png'))
    if not minimum <= len(files) <= maximum:
        raise ValueError(f'Check image count in {directory}')
    return [png(path, expected) for path in files]


def main():
    apple = root / 'apple'
    play = root / 'google-play'
    app_copyright = '2026 Yoav Zibin'
    result = {
        'status': 'Draft refresh. Read MUSE.md first. Apple authorization remains conditional. Do not submit Play changes.',
        'locale': 'en-US',
        'appCopyrightNotice': '© ' + app_copyright,
        'aiSharing': {
            'provider': 'OpenAI',
            'builder': 'Ask before first send. Choices follow the account across devices. Withdraw under Account for future messages.',
            'personalAgent': 'Separate consent covers requests, recent history, notes, activity, relevant chats, friends and match views. Confirm web searches separately. Withdraw in Account.',
            'manualFeedback': 'Separate report consent. Verify remembered choices and withdrawal. Screenshots can be removed.',
            'automaticReports': 'Ask at the first reportable error. Remember permission or refusal across devices for the account. Turning off in Account clears queued automatic reports.',
        },
        'reviewGuidesOnly': [asset(root / 'review' / f'{store}-guide.mp4') for store in ('apple', 'play')],
        'contactDiscovery': {
            'appleDataType': 'Contacts',
            'playDataType': 'Contacts',
            'purpose': 'App functionality',
            'optional': True,
            'linkedToAccount': True,
            'selection': 'Preselect all available contacts for matching. Allow changes and require confirmation before upload. Invitations remain individual.',
            'deletion': 'Chats → New chat → Delete imported contacts',
            'verification': 'Review signed builds and processor disclosures against review/PRIVACY.md before attesting.',
        },
        'privacyPolicyUrl': 'https://buildplay.fun/privacy',
        'website': 'https://buildplay.fun/',
        'distribution': {
            'scope': 'All eligible countries and territories on both stores',
            'eligibilityReview': 'Check each store separately. Exclude territories with unresolved licensing, regulatory, game content, token or other requirements until cleared.',
        },
        'catalogRights': {
            'policy': 'Keep the full catalog subject to rights review. Use distinct public titles and keep former names as hidden search aliases.',
            'futureGames': 'Require original artwork, code and written instructions.',
            'complaints': 'Investigate rights complaints promptly and disable affected games when necessary.',
            'releaseCheck': 'Individual clearances remain unverified. Withhold games with unresolved rights concerns from store distribution.',
        },
        'launchPricing': {
            'appleDownload': 'Free',
            'googlePlayDownload': 'Free',
            'newSubscriptionsOrPaidFeatures': False,
            'tokenMechanics': 'Keep existing virtual stakes and rewards. BuildPlay tokens have no monetary value. You cannot buy them with money or exchange them for money, physical prizes or anything else of real-world value. Verify store eligibility separately.',
        },
        'positioning': 'Social gaming platform with AI creation',
        'campaign': 'Build. Play. Fun.',
        'communityRules': 'https://buildplay.fun/terms',
        'childSafety': 'https://buildplay.fun/child-safety',
        'apple': {
            'bundleId': 'fun.buildplay.sample',
            'versionString': '2.0.0',
            'releaseType': 'AFTER_APPROVAL',
            'releaseInstructions': 'Muse may submit iOS 2.0.0 once all release checks pass. Stop and escalate any unresolved issue to the publisher before submitting. Release automatically after Apple approval without a scheduled date.',
            'name': field('apple', 'name', 30),
            'subtitle': field('apple', 'subtitle', 30),
            'keywords': field('apple', 'keywords', 100, bytes_limit=True),
            'promotionalText': field('apple', 'promotional-text', 170),
            'description': field('apple', 'description', 4000),
            'supportUrl': 'https://buildplay.fun/support',
            'copyright': app_copyright,
            'targetAgeRating': '18+',
            'ratingInstructions': 'Complete the full questionnaire. Use the higher rating override where needed and available. Verify regional ratings.',
            'category': 'Games',
            'subcategories': ['Board', 'Strategy'],
            'iconReferenceOnly': png(apple/'icon-reference.png', (1024, 1024)),
            'iPhone': gallery('apple/iphone', (1320, 2868), 1, 10),
            'iPad': gallery('apple/ipad', (2064, 2752), 1, 10),
            'optionalPreviews': [asset(apple / f'{device}-preview.mp4') for device in ('iphone','ipad')],
            'posterSeconds': {'iphone': 1.5, 'ipad': 0.5},
            'catalogUrl': 'https://buildplay.fun/game-index',
            'appPrivacyDraft': 'review/APPLE-PRIVACY.md',
            'privateReviewContactInstructionsPath': '/home/yoav_zibin/.config/buildplay/apple-review-contact.json',
            'reviewNotesDraft': 'review/apple-notes.txt',
        },
        'googlePlay': {
            'packageName': 'fun.buildplay',
            'title': field('google-play', 'title', 30),
            'shortDescription': field('google-play', 'short-description', 80),
            'fullDescription': field('google-play', 'full-description', 4000),
            'releaseNotes': field('google-play', 'release-notes', 500),
            'suggestedContactEmail': 'admin@buildplay.fun',
            'deletionUrl': 'https://buildplay.fun/delete-account',
            'targetAgeGroups': ['18 and over'],
            'restrictMinorAccess': True,
            'type': 'Game',
            'category': 'Board',
            'icon': png(play/'icon.png', (512, 512), True, 1024*1024),
            'featureGraphic': png(play/'feature-graphic.png', (1024, 500)),
            'phone': gallery('google-play/phone', (1080, 1920), 3, 8),
            'sevenInch': gallery('google-play/tablet-7', (1224, 2176), 4, 8),
            'tenInch': gallery('google-play/tablet-10', (1530, 2720), 4, 8),
            'optionalVideoSource': asset(play/'youtube.mp4'),
            'videoUrl': None,
            'videoInstructions': 'New cut awaiting approval. Preserve the previous private URL and upload.',
            'videoTitle': field('google-play', 'youtube-title', 100),
            'videoDescription': field('google-play', 'youtube-description', 5000),
            'videoCaptions': 'google-play/en-US/youtube-captions.srt',
            'altText': 'google-play/en-US/alt-text.csv',
            'dataSafetyWorksheet': 'review/PRIVACY.md',
            'accessDraft': 'review/play-access.txt',
        },
    }
    (root / 'handoff.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
