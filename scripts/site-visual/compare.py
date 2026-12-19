"""Flag new and missing layouts without matching random account names or test IDs."""
from collections import defaultdict
import base64
import io
from pathlib import Path
import hashlib
import json
import sys

from PIL import Image, ImageChops, ImageStat


def close(a,b):
    if a.size!=b.size:
        return False
    # Compare low-frequency layout and colors. Small text, spinners and
    # moving clocks should not require the same ordering or identical pixels.
    delta=ImageChops.difference(a,b)
    if max(ImageStat.Stat(delta).mean)>6:
        return False
    high=delta.convert('L').point(lambda x: 255 if x>35 else 0)
    return high.histogram()[255] <= a.width*a.height*.025


def layouts(directory):
    result=defaultdict(list)
    for path in sorted(directory.glob('*.json')):
        for name,data in json.loads(path.read_text()).items():
            with Image.open(io.BytesIO(base64.b64decode(data))) as image:
                result[name.split('_')[0]].append((name,image.convert('RGB')))
    return result


def compare(root):
    frames=json.loads((root/'frames.json').read_text())
    approved=Path(__file__).parent/'approved'
    current=root/'candidate'
    current.mkdir(exist_ok=True)
    index={}
    grouped=defaultdict(list)
    refs=defaultdict(dict)
    for frame in frames:
        path=Path(frame['image'])
        project=path.name.split('-')[0]
        key=(path.parent.name,project,frame['title'])
        group=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]
        with Image.open(root/path) as image:
            sample=image.convert('RGB')
            sample.thumbnail((112,112),Image.Resampling.LANCZOS)
        if any(close(sample,other) for _,other in grouped[group]):
            continue
        name=f'{group}_{len(grouped[group]):03}.png'
        encoded=io.BytesIO()
        sample.save(encoded,format='PNG',optimize=True)
        refs[path.parent.name][name]=base64.b64encode(encoded.getvalue()).decode('ascii')
        grouped[group].append((name,sample))
        index[name]=frame
    for spec,images in refs.items():
        (current/(spec+'.json')).write_text(json.dumps(images,sort_keys=True,indent=1)+'\n')
    baseline=layouts(approved)
    changes=[]
    for group in sorted(set(grouped)|set(baseline)):
        before,after=baseline[group],grouped[group]
        for kind,source,targets in [('added',after,before),('missing',before,after)]:
            for name,sample in source:
                if not any(close(sample,other) for _,other in targets):
                    changes.append({'kind':kind,'name':name,'candidates':[n for n,_ in targets]})
    (root/'layouts.json').write_text(json.dumps(dict(index=index,changes=changes)))
    print(f'{len(index)} website layouts. {len(changes)} candidates for visual review.')
    if not baseline:
        print('No approved website layouts yet. Review the gallery before establishing a reference.')
        return
    # Retain the previous thumbnails for direct comparison in the review artifact.
    before_dir=root/'before'
    before_dir.mkdir(exist_ok=True)
    for group in {change['name'].split('_')[0] for change in changes}:
        for name,image in baseline[group]:
            image.save(before_dir/name)
    if changes:
        raise SystemExit(2)


if __name__=='__main__':
    compare(Path(sys.argv[1]))
