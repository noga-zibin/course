"""Require each step of the real chat journey on the complete size matrix."""
from pathlib import Path
import re
from PIL import Image

stages = re.findall(r'^- takeScreenshot: (\S+)$',Path(__file__).with_name('flow.yaml').read_text(),re.M)
assert len(set(stages)) == len(stages) >= 13
problems = []
root = Path('captures')
for ios,android,width,height,keyboard in [
    ('iphone','pixel-phone',1179,2556,978),
    ('ipad','pixel-tablet',1640,2360,760),
    ('wide','pixel-wide',2752,2064,0),
]:
    for name in ['web/web-'+ios,ios,android]:
        path = root/('chat-'+name)
        count = 0
        for stage in stages:
            shots = list(path.rglob(stage+'.png'))
            if len(shots)!=1:
                problems.append(f'{name} {stage} · {len(shots)} images')
                continue
            with Image.open(shots[0]) as image:
                image.load()
                w,h = image.size
                # WebKit has no OS keyboard. Maestro rounds some Retina
                # screenshots down by a single pixel on the simulator.
                target = height-(keyboard if name.startswith('web') and stage=='02-keyboard' else 0)
                tolerance = 1 if name==ios else 0
                if abs(w-width)>tolerance or abs(h-target)>tolerance:
                    problems.append(f'{name} {stage} · unexpected size {w} × {h}')
                    continue
                count += 1
        print(f'{name} · {count} of {len(stages)} verified  ')
if problems:
    raise SystemExit('\n'.join(problems))
