"""Compare a whole layout with the reviewed web, iOS and Android frames."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import re
import sys
from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from visual_policy import action_advisory, advisory, slug
LAYOUTS = {
    "phone": ("iphone", "pixel-phone", 393, 852, 3, 326),
    "tablet": ("ipad", "pixel-tablet", 820, 1180, 2, 380),
    "laptop": ("wide", "pixel-wide", 1376, 1032, 2, 0),
}
PLATFORMS = ("web", "ios", "android")
# Check coverage by section so adding unrelated cases cannot hide a loss.
# Daily play now opens both streak states inline, with no dismissal steps.
MINIMUM_CASES = {
    "Chats and calls": 43, "Appearance": 5, "Navigation and games": 37,
    "Matches": 37, "Daily play": 20, "Rankings and record": 14,
    "Store": 17, "Account and privacy": 35, "Build and analytics": 24,
    "Public information": 6, "Settings and recovery": 26,
    "Recipient profiles": 3, "Walkthrough controls": 10,
}


def cases(path, *, check_coverage=False):
    groups = json.loads(path.read_text())
    if check_coverage:
        for section, minimum in MINIMUM_CASES.items():
            if len(groups.get(section, {})) < minimum:
                raise ValueError(f'Missing visual states in {section}, expected at least {minimum}')
    return [key for group in groups.values() for key in group]


def inventory():
    keys = cases(ROOT.parent / 'paired-visual/cases.json', check_coverage=True)
    flow = (ROOT.parent / 'chat-visual/flow.yaml').read_text()
    stages = re.findall(r'^- takeScreenshot: (\S+)$', flow, re.M)
    names = [slug(key) for key in keys] + ['chat-' + stage for stage in stages]
    if len(set(name.lower() for name in names)) != len(names) or len(stages) < 13:
        raise ValueError('Missing or colliding visual states')
    return keys, stages


def captures(size, folder, platforms=PLATFORMS):
    keys, stages = inventory()
    # Never label a numbered PNG using the order from a different build.
    if cases(folder/'comparison-sheets/cases.json') != keys:
        raise ValueError('Scenario inventory or capture order differs from this revision')
    ios, android, *_ = LAYOUTS[size]
    for platform in platforms:
        base = folder / f'paired-{platform}-{size}'
        actual = {p.name for p in base.glob('*.png')}
        expected = {f'{i:03}.png' for i in range(len(keys))}
        # A stopped emulator can leave just a debug frame. Report each
        # missing capture while retaining the other devices for inspection.
        if actual - expected - ({'debug.png'} if expected - actual else set()):
            raise ValueError(f'{base}: unexpected captures')
        for i, key in enumerate(keys):
            filename = f'{i:03}.png'
            yield platform, slug(key), base / filename if filename in actual else None
        chat = folder / {'web': f'chat-web/web-{ios}', 'ios': f'chat-{ios}', 'android': f'chat-{android}'}[platform]
        for stage in stages:
            matches = list(chat.rglob(stage+'.png'))
            if not matches:
                yield platform, 'chat-' + stage, None
                continue
            path, = matches
            if platform == 'ios' and size == 'laptop':
                rotated = folder / 'chat-landscape-ios' / path.name
                if rotated.exists():
                    path = rotated
            yield platform, 'chat-' + stage, path


def normalize(path, platform, size, name):
    _, _, width, height, scale, keyboard = LAYOUTS[size]
    if platform == 'web' and name == 'chat-02-keyboard':
        height -= keyboard
    with Image.open(path) as raw:
        tolerance = int(platform == 'ios' and name.startswith('chat-'))
        if abs(raw.width-width*scale)>tolerance or abs(raw.height-height*scale)>tolerance:
            raise ValueError(f'{path}: unexpected dimensions {raw.size}')
        rgb = raw if raw.mode == 'RGB' else raw.convert('RGB')
        image = rgb.resize((width, height), Image.Resampling.BOX)
    # The OS clock and radios change independently of app code.
    if platform != 'web':
        top = 24 if platform == 'android' else 40 if size == 'phone' else 20
        ImageDraw.Draw(image).rectangle((0, 0, width-1, top-1), fill='black')
    return image


# The simulator offers different QuickType completions for the same text.
# iPhone and landscape iPad can quote "reply" instead of "T" in the
# suggestion strip. In landscape, Undo also dims in this state. The draft,
# composer, keyboard boundary and all other controls remain in the full diff.
PREDICTIONS = {
    "phone": (24, 529, 377, 555),
    "tablet": (378, 861, 618, 889),
    "laptop": (24, 549, 968, 580),
}


def reviewed_predictions(before, after, size):
    box = PREDICTIONS[size]
    approved = set()
    for file in (ROOT/'ios-predictions'/size).glob('*.webp'):
        with Image.open(file) as crop:
            approved.add(crop.convert('RGB').tobytes())
    if all(frame.crop(box).tobytes() in approved for frame in (before, after)):
        # Compare against the exact reviewed variant without modifying
        # either the saved reference or the current capture in the report.
        before = before.copy()
        before.paste(after.crop(box), box)
    return before


def compare(before, after, platform):
    if before.size != after.size:
        return 'resized', None
    diff = ImageChops.difference(before, after)
    if platform == 'android' and diff.width == LAYOUTS['phone'][2]:
        # The Pixel 7 cutout pushes clock glyphs past the standard 24dp.
        ImageDraw.Draw(diff).rectangle((0, 0, diff.width-1, 33), fill='black')
    if platform == 'ios' and diff.width != LAYOUTS['phone'][2]:
        # The iPad prints the system date beside the overridden time.
        # Its glyphs extend two rows below the rest of the status icons.
        ImageDraw.Draw(diff).rectangle((72, 20, 176, 21), fill='black')
    # In a clean run none of the images needs a highlight mask.
    # Scan every channel once, with the same threshold used for the mask.
    threshold = 8
    if all(high <= threshold for _, high in diff.getextrema()):
        return None, None
    red, green, blue = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 255 if v>threshold else 0)
    pixels = mask.histogram()[255]
    return pixels, mask



def action_failures(size, folder, warnings, platforms):
    keys, _ = inventory()
    # An interrupted runner can leave usable PNGs but no completion record.
    # Report the failure while still comparing that device and all its siblings.
    failures = []
    for platform in platforms:
        base = folder / f'paired-{platform}-{size}'
        if not any(base.glob('*.png')):
            continue  # captures() reports every missing image
        try:
            errors = json.loads((base/'errors.json').read_text())
        except (OSError, ValueError):
            failures.append(f'{base.name}: missing or invalid errors.json')
        else:
            if not isinstance(errors, list):
                failures.append(f'{base.name}: invalid errors.json')
                continue
            for error in errors:
                reason = action_advisory(size, platform, error, keys)
                if reason:
                    warnings[f"{platform}/{slug(error['key'])}.webp"] = reason
                else:
                    failures.append(f'{base.name}: UI action failed, inspect errors.json')
    return failures


def gallery(size, output, seen, changes, failures, warnings, platforms):
    """Keep matching siblings beside a change, including unchanged platforms."""
    from html import escape
    rows = [f'<p role="alert">{escape(message)}</p>' for message in failures]
    for name in sorted({item.split('/', 1)[1] for item in changes.keys() | warnings.keys()}):
        rows.append(f'<h2>{escape(name)}</h2><div>')
        for platform in platforms:
            item = platform + '/' + name
            rows.append(f'<section><h3>{platform} · {changes.get(item, "unchanged")}</h3>')
            if item in warnings:
                rows.append(f'<p>Report only · {escape(warnings[item])}</p>')
            if item in seen:
                rows.append(f'<a href="current/{escape(item)}"><img loading="lazy" src="current/{escape(item)}"></a>')
            else:
                rows.append('Missing')
            for source in ('before', 'diff'):
                if (output/source/item).is_file():
                    rows.append(f'<p>{source}</p><a href="{source}/{escape(item)}"><img loading="lazy" src="{source}/{escape(item)}"></a>')
            rows.append('</section>')
        rows.append('</div>')
    (output/'index.html').write_text(f"""<!doctype html><meta charset="utf-8">
<title>BuildPlay · {size}</title>
<style>body{{font:16px system-ui;background:#111827;color:#e2e8f0;margin:3vw}}
div{{display:grid;grid-template-columns:repeat({len(platforms)},1fr);gap:16px}}
h2{{margin-top:48px}}img{{width:100%}}h3,p{{color:#7dd3fc}}</style>
<h1>BuildPlay · {size} · {len(changes)} changes</h1>
Current captures appear first. Open a picture at full resolution. Pink indicates changed pixels.
{''.join(rows)}""")


def run(size, folder, expected, output, *, web_only=False):
    platforms = ('web',) if web_only else PLATFORMS
    current = output / 'current'
    changes = {}
    seen = set()

    def check_frame(capture):
        platform, name, path = capture
        item = f'{platform}/{name}.webp'
        if path is None:
            # Keep all available siblings for diagnosis. A missing stage is
            # a capture failure even if its reference is missing too.
            return item, 'missing capture'
        image = normalize(path, platform, size, name)
        target = current/item
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target, lossless=True, method=1)
        reference = expected/item
        if not reference.exists():
            return item, 'added'
        # The current lossless WebP was just encoded from this run's PNG.
        # Byte equality proves the pixels match without decoding the
        # approved WebP. Any other encoding still needs the full comparison.
        if target.read_bytes() == reference.read_bytes():
            return item, None
        with Image.open(reference) as raw:
            before = raw.convert('RGB')
        if item == 'ios/chat-02-keyboard.webp' and before.size == image.size:
            before = reviewed_predictions(before, image, size)
        reason, mask = compare(before, image, platform)
        if mask is not None:
            delta = output / 'diff' / item
            delta.parent.mkdir(parents=True, exist_ok=True)
            Image.composite(Image.new('RGB', image.size, '#ff1463'),
                            image.point(lambda x: x//3), mask).save(delta, lossless=True, method=1)
        return item, reason

    # Each worker owns one unique output path. Only the collector updates
    # report state, in inventory order, and propagates any worker error.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for item, reason in pool.map(check_frame, captures(size, folder, platforms)):
            if reason != 'missing capture':
                seen.add(item)
            if reason is not None:
                changes[item] = reason
    reference_root = expected/'web' if web_only else expected
    for reference in reference_root.rglob('*.webp'):
        item = reference.relative_to(expected).as_posix()
        if item not in seen and item not in changes:
            changes[item] = 'removed'
    for item in changes:
        if (expected/item).exists():
            dest = output / 'before' / item
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((expected/item).read_bytes())
    warnings = {}
    for item, change in changes.items():
        platform, name = item.split('/')
        reason = advisory(size, platform, Path(name).stem)
        # A deleted or unreviewed baseline and invalid geometry are structural
        # failures even for report-only checkpoints.
        if reason and (isinstance(change, int) or change == 'missing capture'):
            warnings[item] = reason
    blocking = changes.keys() - warnings.keys()
    failures = action_failures(size, folder, warnings, platforms)
    for message in failures:
        print(message)
    gallery(size, output, seen, changes, failures, warnings, platforms)
    (output/'advisory.json').write_text(json.dumps(warnings, indent=2)+'\n')
    (output/'action-failures.json').write_text(json.dumps(failures, indent=2)+'\n')
    (output/'changes.json').write_text(json.dumps(changes, indent=2)+'\n')
    print(f'{size} · {len(seen)} checked · {len(changes)} changes')
    observed = sum(bool(advisory(size, p, Path(n).stem)) for p,n in
                   (item.split('/') for item in seen | changes.keys()))
    print(f'{len(seen | changes.keys()) - observed} blocking targets · {observed} report only')
    for item in sorted(blocking)[:15]:
        print(f'- Blocking `{item}` · {changes[item]}')
    for item, reason in warnings.items():
        print(f'::warning::Report only · {size}/{item} · {changes.get(item, "action failed")} · {reason}')
    if blocking or failures:
        print(f'Inspect visual-{size} before, current and diff. Compare all sizes and matching native captures before approving changes.')
        return 1
    return 0


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('size', choices=LAYOUTS)
    parser.add_argument('--web-only', action='store_true')
    args = parser.parse_args()
    sys.exit(run(args.size, Path('evidence'), ROOT/'approved'/args.size, Path('report'), web_only=args.web_only))
