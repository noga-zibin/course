"""Check one image per scenario and platform, including the actual image bounds."""
from pathlib import Path
import json
import sys
from PIL import Image

cases = json.loads(Path(__file__).with_name('cases.json').read_text())
keys = [key for group in cases.values() for key in group]
assert len(keys) == len(set(keys)) and keys
sizes = ['phone'] if sys.argv[1]=='phone' else ['phone','tablet','laptop']
failures = []
for size in sizes:
    for platform in ['web','ios','android']:
        folder = Path('evidence')/f'paired-{platform}-{size}'
        actual = set(folder.glob('*.png'))
        expected = {folder/f'{i:03}.png' for i in range(len(keys))}
        if actual != expected:
            failures.append(f'{folder.name}: missing or unexpected screenshots {sorted(p.name for p in actual ^ expected)}')
        if not (folder/'errors.json').exists() or json.loads((folder/'errors.json').read_text()):
            failures.append(f'{folder.name}: missing or failed UI actions')
        resolutions=set()
        for path in sorted(expected & actual):
            with Image.open(path) as image:
                image.load()
                resolutions.add(image.size)
        print(f'{folder.name} · {len(actual)} of {len(keys)} · {sorted(resolutions)}')
        if len(resolutions)!=1:
            failures.append(f'{folder.name}: unstable resolution')
        target={'phone':(1179,2556),'tablet':(1640,2360),'laptop':(2752,2064)}[size]
        if resolutions!={target}:
            failures.append(f'{folder.name}: expected {target}')
for message in failures:
    print(message)
if failures:
    sys.exit(1)
