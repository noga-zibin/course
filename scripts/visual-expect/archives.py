"""Fetch the newest evidence after an Actions job rerun, including retained siblings."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

API = 'repos/yoav-zibin/course/actions'


def newest(artifacts, name):
    # Artifact IDs are allocated out of order. In 50533481390 the partial
    # first phone report had a larger ID than the complete second report.
    records = [a for a in artifacts if a['name'] == name]
    if not records:
        raise ValueError(f'Missing artifact {name}')
    record = max(records, key=lambda a: a['created_at'])
    if record['expired']:
        raise ValueError(f'Latest artifact {name} expired')
    return int(record['id'])


def fetch(run, names, folder):
    pages = subprocess.check_output([
        'gh', 'api', '--paginate', '--slurp', f'{API}/runs/{int(run)}/artifacts?per_page=100',
    ])
    records = [a for page in json.loads(pages) for a in page['artifacts']]
    for name in names:
        if name == 'chat-landscape-ios' and not any(a['name'] == name for a in records):
            continue  # Some iPads already return landscape images.
        artifact = newest(records, name)
        print(f'{run} / {name} / {artifact}', flush=True)
        target = Path(folder) / name
        target.mkdir(parents=True, exist_ok=False)
        with tempfile.TemporaryFile() as archive:
            subprocess.run(['gh', 'api', f'{API}/artifacts/{artifact}/zip'], stdout=archive, check=True)
            with ZipFile(archive) as files:
                files.extractall(target)


if __name__ == '__main__':
    if len(sys.argv) == 3:
        fetch(sys.argv[1], ['visual-phone', 'visual-tablet', 'visual-laptop'], sys.argv[2])
    else:
        paired, chat, size = sys.argv[1:]
        ios, android = {'phone': ('iphone','pixel-phone'), 'tablet': ('ipad','pixel-tablet'),
                        'laptop': ('wide','pixel-wide')}[size]
        fetch(paired, ['comparison-sheets'] + [f'paired-{p}-{size}' for p in ('web','ios','android')], 'evidence')
        fetch(chat, ['chat-web', 'chat-'+ios, 'chat-'+android] +
              (['chat-landscape-ios'] if size == 'laptop' else []), 'evidence')
