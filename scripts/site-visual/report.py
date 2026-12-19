"""Link visible JSX sites to screenshots and separately tabulate executed JS."""
from collections import defaultdict
from pathlib import Path
import html
import json
import sys

root = Path(sys.argv[1])
sites, counters, seen = {}, {}, defaultdict(list)
for entry in (root/'inventory').glob('*.jsx.json'):
    sites.update(json.loads(entry.read_text()))
for entry in (root/'inventory').glob('*.coverage.json'):
    data = json.loads(entry.read_text())
    counters[data['path']] = data
for entry in root.glob('*/coverage-*.json'):
    for file, data in json.loads(entry.read_text()).items():
        if file not in counters:
            counters[file] = data
            continue
        target = counters[file]
        for kind in ['s','f','b']:
            for key,value in data[kind].items():
                if kind=='b':
                    target[kind][key]=list(map(max,zip(value,target[kind][key])))
                else:
                    target[kind][key]=max(value,target[kind][key])

files = defaultdict(lambda:dict(jsx=[],missing=[],unexecuted=[]))
gallery = []
for entry in sorted(root.glob('*/shots/*/*.json')):
    data = json.loads(entry.read_text())
    path = entry.with_suffix('.jpg').relative_to(root).as_posix()
    assert (root/path).is_file()
    for site in data['sites']:
        seen[site].append(path)
    title=html.escape(f"{data['project']} · {entry.parent.name}:{data['line']} · {data['title']}")
    gallery.append(f'<figure><a href="{path}"><img loading="lazy" src="{path}"></a><figcaption>{title}</figcaption></figure>')
for site,tag in sites.items():
    file=site.split(':')[0]
    files[file]['jsx'].append(site)
    if not seen[site]:
        files[file]['missing'].append(site+' '+tag)

counts=defaultdict(int)
for name,report in counters.items():
    file=name.split('/frontends/portal/')[-1]
    row=files[file]
    for kind in ('s','f','b'):
        values=[n for v in report[kind].values() for n in (v if kind=='b' else [v])]
        row[kind]=[sum(n>0 for n in values),len(values)]
        counts[kind]+=row[kind][0]
        counts[kind+'total']+=len(values)
    row['unexecuted']=sorted(set(report['statementMap'][key]['start']['line'] for key,hits in report['s'].items() if not hits))
    row['branches']=[(report['branchMap'][key]['loc']['start']['line'],k) for key,hits in report['b'].items() for k,v in enumerate(hits) if not v]
def fraction(n,total):
    return f'{n}/{total} ({100*n/total:.1f}%)' if total else '—'
visible=sum(bool(seen[k]) for k in sites)
summary=[f'{len(gallery)} screenshots', 'Visible JSX sites '+fraction(visible,len(sites))]
for kind,label in zip('sfb',['Statements','Functions','Branches']):
    summary.append(label+' '+fraction(counts[kind],counts[kind+'total']))
print(' · '.join(summary))
(root/'coverage.json').write_text(json.dumps(dict(summary=summary,files=files,seen=seen)))
(root/'index.html').write_text('''<!doctype html><meta charset=utf-8><title>BuildPlay visual audit</title>
<style>body{font:16px system-ui;background:#10141f;color:white;margin:24px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}
figure{margin:0;background:#202b42;padding:10px}img{width:100%;height:360px;object-fit:contain}
details{margin:6px}a{color:#99dffa}pre{white-space:pre-wrap}</style>
<h1>BuildPlay visual audit</h1><p>'''+' · '.join(summary)+'''</p>
<p>JSX counts mounted call sites with a visible descendant at capture. Execution counts are cumulative for instrumented Portal modules, including code that produced no UI. Neither measure proves that every state was seen. See <a href="coverage.json">coverage data</a>.</p>'''
+''.join('<details><summary>'+html.escape(file)+' · '+fraction(len(row['jsx'])-len(row['missing']),len(row['jsx']))+
' visible</summary><pre>'+html.escape('\n'.join(row['missing'])+'\nMissed statements on lines '+str(row['unexecuted']))+'</pre></details>' for file,row in sorted(files.items()))
+'<main>'+''.join(gallery)+'</main>')
assert gallery and sites and visible and counts['s'], 'Missing screenshot, JSX, or statement evidence'
