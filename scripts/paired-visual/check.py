"""Check one image per scenario and platform, including the actual image bounds."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visual_policy import action_advisory, advisory, slug
from notice import PRE_ACTION, action_visible, daily_reward_visible, equipped_item_visible, has_contrast, ios_rating_ready, picker_error, reactions_visible, stale_chat_frame, tablet_navigation_visible, toolbar_board_visible

cases = json.loads(Path(__file__).with_name('cases.json').read_text())
keys = [key for group in cases.values() for key in group]
assert len(keys) == len(set(keys)) and keys
sizes = ['phone'] if sys.argv[1]=='phone' else ['phone','tablet','laptop']
failures = []
out = Path('review')
out.mkdir(exist_ok=True)
(out/'cases.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2))
titles = [title for group in cases.values() for title in group.values()]
font = ImageFont.load_default(size=17)
images = {}


def check_target(size, platform, pool):
    images = {}
    failures = []
    folder = Path('evidence')/f'paired-{platform}-{size}'
    actual = set(folder.glob('*.png'))
    expected = {folder/f'{i:03}.png' for i in range(len(keys))}
    if actual != expected:
        failures.append(f'{folder.name}: missing or unexpected screenshots {sorted(p.name for p in actual ^ expected)}')
    records = folder/'errors.json'
    errors = json.loads(records.read_text()) if records.exists() else None
    if not isinstance(errors, list) or any(not action_advisory(size, platform, e, keys) for e in errors):
        failures.append(f'{folder.name}: missing or failed UI actions')

    def check_frame(path):
        failures = []
        with Image.open(path) as image:
            image.load()
            resolution = image.size
            if not has_contrast(image):
                failures.append(f'{folder.name}/{path.name}: empty screen')
            key = keys[int(path.stem)]
            if key in PRE_ACTION:
                previous = folder/f"{keys.index(PRE_ACTION[key]):03}.png"
                if previous.exists():
                    with Image.open(previous) as before:
                        if not action_visible(key, before, image):
                            message = f'{folder.name}/{path.name}: stale frame after {key}'
                            if advisory(size,platform,slug(key)):
                                print('::warning::Report only · '+message)
                            else:
                                failures.append(message)
            if (platform=='android' and size!='phone' and
                    key in ('platform-chat-games','platform-chat-games+Done','thread','group','thread+Emoji') and
                    not tablet_navigation_visible(image)):
                failures.append(f'{folder.name}/{path.name}: missing Android taskbar below composer')
            if platform=='ios' and not ios_rating_ready(key, image):
                failures.append(f'{folder.name}/{path.name}: rating controls not painted')
            if platform=='ios' and key=='shop+Manage equipped items' and not equipped_item_visible(image):
                failures.append(f'{folder.name}/{path.name}: equipped item not painted')
            if platform=='ios' and key=='toolbar' and not toolbar_board_visible(image):
                failures.append(f'{folder.name}/{path.name}: toolbar board not painted')
            if key=='ready' and not daily_reward_visible(image):
                failures.append(f'{folder.name}/{path.name}: daily reward controls not painted')
            if key=='platform-reactions' and not reactions_visible(image):
                failures.append(f'{folder.name}/{path.name}: expected three visible reactions')
            if key in ('platform-edge-counted', 'platform-edge-streak') and stale_chat_frame(key, image):
                failures.append(f'{folder.name}/{path.name}: missing welcome dialog')
            if key=='platform-chat-games' and not picker_error(image):
                failures.append(f'{folder.name}/{path.name}: game picker error is not visible')
            if keys[int(path.stem)].startswith('reader-'):
                body=(0,round(image.height*.16),image.width,round(image.height*.85))
                if not has_contrast(image, body):
                    failures.append(f'{folder.name}/{path.name}: empty reader document')
            image.thumbnail((224,284),Image.Resampling.BILINEAR)
            return int(path.stem), resolution, failures, image.convert('RGB')

    resolutions = set()
    for index, resolution, issues, thumbnail in pool.map(check_frame, sorted(expected & actual)):
        resolutions.add(resolution)
        failures.extend(issues)
        images[size, platform, index] = thumbnail
    print(f'{folder.name} · {len(actual)} of {len(keys)} · {sorted(resolutions)}', flush=True)
    if len(resolutions)!=1:
        failures.append(f'{folder.name}: unstable resolution')
    target={'phone':(1179,2556),'tablet':(1640,2360),'laptop':(2752,2064)}[size]
    if resolutions!={target}:
        failures.append(f'{folder.name}: expected {target}')
    return failures, images


# Divide the work by frame. Assigning whole devices to workers left
# cores idle while the last 2752 x 2064 captures decoded. Collect in
# inventory order and draw the sheets only on the main thread.
targets = [(size, platform) for size in sizes for platform in ('web', 'ios', 'android')]
with ThreadPoolExecutor(max_workers=4) as pool:
    for size, platform in targets:
        issues, thumbnails = check_target(size, platform, pool)
        failures.extend(issues)
        images.update(thumbnails)

# Same state across every target. Leave a visible red error if a device
# failed, even when other captures exist. Never substitute another runtime.
for start in range(0,len(keys),5):
    rows = min(5,len(keys)-start)
    sheet = Image.new('RGB',(len(sizes)*700,54+rows*320),'#eaeff1')
    draw = ImageDraw.Draw(sheet)
    for j,size in enumerate(sizes):
        for k,platform in enumerate(['Web','iOS','Android']):
            x = j*700+k*230+118
            draw.text((x,25),f'{size.title()} / {platform}',fill='#162237',font=font,anchor='mm')
            for i in range(start,start+rows):
                y = 54+(i-start)*320
                if k==0:
                    draw.text((j*700+8,y),f'{i:03}   {titles[i]}',fill='#075a51',font=font)
                frame = images.get((size,platform.lower(),i))
                if frame:
                    sheet.paste(frame,(x-frame.width//2,y+26))
                else:
                    draw.text((x,y+80),'MISSING',font=font,fill='#a40000',anchor='mm')
    sheet.save(out/f'{start:03}.jpg',quality=90)

for message in failures:
    print(message)
if failures:
    sys.exit(1)
