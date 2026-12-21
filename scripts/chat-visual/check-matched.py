"""Require each step of the real chat journey on the complete size matrix."""
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visual_policy import advisory
from PIL import Image
from video_controls import has_video_timeline

stages = re.findall(r'^- takeScreenshot: (\S+)$',Path(__file__).with_name('flow.yaml').read_text(),re.M)
assert len(set(stages)) == len(stages) >= 13
problems = []
root = Path('captures')
# Maestro can return a simulator's fixed portrait framebuffer even when
# XCTest is interacting with a landscape viewport. Require both the
# rotation and an actual control beyond the portrait width in the log.
log = '\n'.join(p.read_text(errors='replace') for p in (root/'chat-wide').rglob('maestro.log'))
wide_landscape = ('Set orientation LANDSCAPE_LEFT COMPLETED' in log and
    any(int(x)>1032 for x in re.findall(r'accessibilityText=Send,.*?bounds=\[(\d+),',log)))
for proof in (root/'chat-wide').rglob('xctest-layout.log'):
    if any(int(x)>1032 for x in re.findall(r'CHAT_LANDSCAPE_LEFT sendX=(\d+)',proof.read_text())):
        wide_landscape = True
for ios,android,width,height,keyboard in [
    ('iphone','pixel-phone',1179,2556,978),
    ('ipad','pixel-tablet',1640,2360,760),
    ('wide','pixel-wide',2752,2064,0),
]:
    for name in ['web/web-'+ios,ios,android]:
        path = root/('chat-'+name)
        count = 0
        expected = stages + ['06-video-controls'] if name == ios else stages
        size = {'iphone':'phone','ipad':'tablet','wide':'laptop'}[ios]
        platform = 'ios' if name==ios else 'android' if name==android else 'web'
        for stage in expected:
            reason = advisory(size, platform, 'chat-'+stage)
            def problem(message):
                if reason:
                    print(f'::warning::Report only · {message} · {reason}')
                else:
                    problems.append(message)
            shots = list(path.rglob(stage+'.png'))
            if len(shots)>1:
                problems.append(f'{name} {stage} · duplicate shots')
                continue
            if not shots:
                problem(f'{name} {stage} · {len(shots)} images')
                continue
            with Image.open(shots[0]) as image:
                image.load()
                if name=='wide' and image.size==(height,width) and wide_landscape:
                    image = image.transpose(Image.Transpose.ROTATE_90)
                    output = Path('oriented-wide')
                    output.mkdir(exist_ok=True)
                    image.save(output/shots[0].name)
                w,h = image.size
                # WebKit has no OS keyboard. Maestro rounds some Retina
                # screenshots down by a single pixel on the simulator.
                target = height-(keyboard if name.startswith('web') and stage=='02-keyboard' else 0)
                tolerance = 1 if name==ios else 0
                if abs(w-width)>tolerance or abs(h-target)>tolerance:
                    problems.append(f'{name} {stage} · unexpected size {w} × {h}')
                    continue
                hidden_timeline = stage == '06-video-controls' and not has_video_timeline(image)
                if stage=='07-audio-viewer' and name==android:
                    # The Android player is a dialog over the chat. Require
                    # its green seek bar in the center of the actual frame.
                    center=image.crop((w//3,h*2//5,2*w//3,h*3//5)).convert('RGB')
                    center.thumbnail((320,320),Image.Resampling.BOX)
                    green=sum(g>105 and g>r*1.15 and g>b*2 for r,g,b in center.getdata())
                    if green<150:
                        problem(f'{name} {stage} · audio playback bar missing')
                        continue
                if stage in ('05-photo-viewer', '06-video-viewer') or hidden_timeline:
                    # Both synthetic files have large red and blue bars. Native
                    # controls dim the frame while visible on Android.
                    colors = list(image.convert('RGB').resize((64,64)).getdata())
                    red = sum(r>75 and r>2*max(g,b) for r,g,b in colors)
                    blue = sum(b>75 and b>2*max(r,g) for r,g,b in colors)
                    if min(red,blue)<12:
                        problem(f'{name} {stage} · missing decoded color bars')
                        continue
                if hidden_timeline:
                    problem(f'{name} {stage} · video timeline missing')
                    continue
                count += 1
        print(f'{name} · {count} of {len(expected)} verified  ')
if problems:
    raise SystemExit('\n'.join(problems))
