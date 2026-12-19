"""Reassemble the captures reviewed in the first phone PDF by scenario key."""
import shutil
import sys
from pathlib import Path
from screens import PLATFORMS, inventory, cases

size = sys.argv[1]
keys, _ = inventory()
for platform in PLATFORMS:
    paths = {}
    for folder in [Path('original'), Path('recovery')]:
        names = cases(folder/'comparison-sheets/cases.json')
        base = folder/f'paired-{platform}-{size}'
        assert (base/'errors.json').read_text().strip() == '[]'
        for i, key in enumerate(names):
            paths[key] = base/f'{i:03}.png'
    out = Path('evidence')/base.name
    out.mkdir(parents=True)
    (out/'errors.json').write_text('[]')
    for i, key in enumerate(keys):
        shutil.copyfile(paths[key], out/f'{i:03}.png')
