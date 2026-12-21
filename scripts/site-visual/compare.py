"""Flag new and missing layouts without matching random account names or test IDs."""
from collections import defaultdict
import base64
import io
import html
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
    if len(sys.argv)>2:
        approved=Path(sys.argv[2])
        if not any(approved.glob('*.json')):
            raise ValueError('No comparison layouts in reference run')
    current=root/'candidate'
    current.mkdir(exist_ok=True)
    index={}
    grouped=defaultdict(list)
    representatives=defaultdict(list)
    refs=defaultdict(dict)
    for frame in frames:
        # Provider placeholders and empty frames before a board boots remain
        # in the full gallery. Never approve them as evidence of a rendered UI.
        if frame['near_blank']:
            continue
        path=Path(frame['image'])
        project=path.name.split('-')[0]
        key=(path.parent.name,project,frame['title'])
        group=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]
        with Image.open(root/path) as image:
            sample=image.convert('RGB')
            sample.thumbnail((112,112),Image.Resampling.LANCZOS)
            sample=sample.quantize(colors=64,dither=Image.Dither.NONE)
        rgb=sample.convert('RGB')
        # A named checkpoint can differ by just one mark or an error banner.
        # Keep its sample without letting it suppress any later ordinary layout.
        if any(close(rgb,other) for other in representatives[group]):
            if not frame.get('explicit') or any(
                rgb.size==other.size and ImageChops.difference(rgb,other).getbbox() is None
                for _,other in grouped[group]
            ):
                continue
        else:
            representatives[group].append(rgb)
        name=f'{group}_{len(grouped[group]):03}.png'
        encoded=io.BytesIO()
        sample.save(encoded,format='PNG',optimize=True)
        refs[path.parent.name][name]=base64.b64encode(encoded.getvalue()).decode('ascii')
        grouped[group].append((name,rgb))
        index[name]=frame
    for spec,images in refs.items():
        (current/(spec+'.json')).write_text(json.dumps(images,sort_keys=True,indent=1)+'\n')
    baseline=layouts(approved)
    changes=[]
    reviews=[]
    for group in sorted(set(grouped)|set(baseline)):
        before,after=baseline.get(group,[]),grouped.get(group,[])
        for kind,source,targets in [('added',after,before),('missing',before,after)]:
            for name,sample in source:
                if not any(close(sample,other) for _,other in targets):
                    def distance(other):
                        if sample.size!=other[1].size:
                            return float('inf')
                        return sum(ImageStat.Stat(ImageChops.difference(sample,other[1])).mean)
                    nearest=[n for n,_ in sorted(targets,key=distance)]
                    changes.append({'kind':kind,'name':name,'candidates':nearest})
                    # The same ID can refer to different ordinal frames. Always
                    # keep old and current references in separate directories.
                    old,new=(nearest[:1],[name]) if kind=='added' else ([name],nearest[:1])
                    def tile(path):
                        link=html.escape(path,quote=True)
                        return f'<a href="{link}"><img loading="lazy" src="{link}"></a>'
                    previous=tile('before/'+old[0]) if old else 'No previous layout'
                    actual=tile(index[new[0]]['image']) if new else 'No current layout'
                    title=html.escape(index[new[0]]['title']) if new else ''
                    reviews.append(f'<article><h2>{kind} · {name} · {title}</h2>'
                                   f'<section><div>{previous}</div><div>{actual}</div></section></article>')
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
    (root/'changes.html').write_text('''<!doctype html><meta charset="UTF-8">
        <title>Website changes</title><style>body{font:16px system-ui;color:white;background:#10141f}
        section{display:flex;gap:16px}div{width:48%}img{width:100%;height:60vh;object-fit:contain}
        h2{font-size:18px}</style><h1>Previous layout and nearest current screenshot</h1>
        <p>Review each change in context. The previous reference is a small sample.
        Click a current image for its full resolution. Compare other candidates in layouts.json.</p>'''
        +''.join(reviews))
    if changes:
        raise SystemExit(2)


if __name__=='__main__':
    compare(Path(sys.argv[1]))
