"""Link visible JSX sites to screenshots and separately tabulate executed JS."""
from collections import defaultdict
from pathlib import Path
import html
import json
import sys
from PIL import Image, ImageDraw, ImageStat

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
indices = {}
controls = defaultdict(list)
frames = defaultdict(list)
review = []
first_hits = defaultdict(dict)
sheets = root/'sheets'
sheets.mkdir(exist_ok=True)
for entry in sorted(root.glob('*/shots/*/*.json')):
    data = json.loads(entry.read_text())
    path = entry.with_suffix('.jpg').relative_to(root).as_posix()
    assert (root/path).is_file()
    for filename,ids in data.get('firstHits',{}).items():
        for key in ids:
            first_hits[filename].setdefault(key,path)
    for control in data.get('labels',[]):
        controls[control].append(path)
    for site in data['sites']:
        seen[site].append(path)
    frames[entry.parent.name+'-'+data['project']].append((data,path))
    title=html.escape(f"{data['width']}×{data['height']} · {data['project']} · {entry.parent.name}:{data['line']} · {data['title']}")
    indices[path]=len(gallery)
    gallery.append(f'<figure><a href="{path}"><img loading="lazy" src="{path}"></a><figcaption>{title}</figcaption></figure>')
# Index every captured frame, including transient and failed states. Keep
# original resolution in the gallery and group the review sheets by journey.
for group,images in sorted(frames.items()):
    mobile=group.endswith(('-mobile','-iphone'))
    width,height,cols,rows=(168,344,9,4) if mobile else (310,188,5,7)
    count=cols*rows
    for start in range(0,len(images),count):
        sheet=Image.new('RGB',(cols*width,rows*(height+17)),'#283044')
        draw=ImageDraw.Draw(sheet)
        slug=f'{group}-{start//count+1:02}'
        for index,(data,path) in enumerate(images[start:start+count]):
            with Image.open(root/path) as image:
                image.thumbnail((width-3,height),Image.Resampling.LANCZOS)
                x,y=index%cols*width,index//cols*(height+17)
                sheet.paste(image,(x,y+16))
                draw.text((x+1,y+1),f"{index+1} L{data['line']}",fill='white',font_size=12)
                deviation=max(ImageStat.Stat(image).stddev)
                review.append(dict(sheet=slug,cell=index+1,image=path,line=data['line'],title=data['title'],explicit=data.get('explicit',False),
                                   width=data['width'],height=data['height'],overflow=data.get('overflow',[]),near_blank=deviation<3))
        sheet.crop((0,0,sheet.width,y+height+17)).save(sheets/(slug+'.jpg'),quality=89)
(root/'controls.json').write_text(json.dumps(controls))
(root/'frames.json').write_text(json.dumps(review))
for site,tag in sites.items():
    file=site.split(':')[0]
    files[file]['jsx'].append(site)
    if not seen[site]:
        files[file]['missing'].append(site+' '+tag)

counts=defaultdict(int)
for name,report in counters.items():
    file=name.split('/frontends/portal/')[-1]
    row=files[file]
    linked={}
    for key,image in first_hits[name].items():
        kind=key[0]
        idx=key[1:].split('.')[0]
        if kind=='s':
            loc=report['statementMap'][idx]
        elif kind=='f':
            loc=report['fnMap'][idx]['loc']
        else:
            loc=report['branchMap'][idx]['loc']
        # Navigation may discard the final pagehide callback. Positive
        # hits seen on earlier screenshots belong in the execution total.
        if kind=='b':
            arm=int(key.split('.')[1])
            report[kind][idx][arm]=max(1,report[kind][idx][arm])
        else:
            report[kind][idx]=max(1,report[kind][idx])
        linked[key]=[loc['start']['line'],image]
        counts['linked'+kind]+=1
    row['atCapture']=linked
    for kind in ('s','f','b'):
        values=[n for v in report[kind].values() for n in (v if kind=='b' else [v])]
        row[kind]=[sum(n>0 for n in values),len(values)]
        counts[kind]+=row[kind][0]
        counts[kind+'total']+=len(values)
    row['unexecuted']=sorted(set(report['statementMap'][key]['start']['line'] for key,hits in report['s'].items() if not hits))
    row['branches']=[(report['branchMap'][key]['loc']['start']['line'],k) for key,hits in report['b'].items() for k,v in enumerate(hits) if not v]
# Keep application files outside Metro's web dependency graph visible.
# Native implementations, type definitions, unused files and modules replaced
# by .web variants cannot legitimately count toward instrumented coverage.
omitted = defaultdict(list)
portal=Path('frontends/portal')
for source in sorted((portal/'src').rglob('*')):
    if source.suffix not in ('.ts','.tsx','.js','.jsx'):
        continue
    name=source.relative_to(portal).as_posix()
    if name in files:
        continue
    reason='Other sources outside the measured web bundle'
    if source.name.endswith('.d.ts'):
        reason='Type declarations'
    elif any(platform in source.name for platform in ['.native.','.ios.','.android.']):
        reason='Native sources'
    elif list(source.parent.glob(source.stem+'.web.*')):
        reason='Replaced by a web implementation'
    omitted[reason].append(name)

def fraction(n,total):
    return f'{n}/{total} ({100*n/total:.1f}%)' if total else '—'
visible=sum(bool(seen[k]) for k in sites)
summary=[f'{len(gallery)} screenshots', 'Visible JSX sites '+fraction(visible,len(sites))]
for kind,label in zip('sfb',['Statements','Functions','Branches']):
    summary.append(label+' '+fraction(counts[kind],counts[kind+'total']))
for kind,label in zip('sfb',['Statements','Functions','Branches']):
    summary.append(label+' reached by a screenshot '+fraction(counts['linked'+kind],counts[kind+'total']))
print(' · '.join(summary))
(root/'coverage.json').write_text(json.dumps(dict(summary=summary,files=files,seen=seen,omitted=omitted)))
# The offline gallery can jump straight to a JSX site or control without
# running a server, opening the full coverage file or reading a sheet number.
links={site+' '+sites[site]:[indices[path] for path in paths]
       for site,paths in seen.items() if paths}
links.update({'Control · '+label:[indices[path] for path in paths]
              for label,paths in controls.items()})
for flag in ('near_blank','overflow'):
    links['Review · '+flag]=[indices[item['image']] for item in review if item[flag]]
links_json=json.dumps(links,separators=(',',':')).replace('<',r'\u003c')
(root/'index.html').write_text('''<!doctype html><meta charset=utf-8><title>BuildPlay visual audit</title>
<style>body{font:16px system-ui;background:#10141f;color:white;margin:24px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}
figure{margin:0;background:#202b42;padding:10px}img{width:100%;height:360px;object-fit:contain}
details{margin:6px}input{font:inherit;padding:6px;max-width:90%}
nav{position:sticky;top:0;background:#10141f;padding:12px 0;display:flex;flex-wrap:wrap;gap:10px}
summary{cursor:pointer}figure[hidden]{display:none}a{color:#99dffa}pre{white-space:pre-wrap}</style>
<h1>BuildPlay visual audit</h1><p>'''+' · '.join(summary)+'''</p>
<p>JSX counts mounted call sites with a visible descendant at capture. Execution counts are cumulative for instrumented web modules, including code that produced no UI. Neither measure proves that every state was seen. The <a href="coverage.json">coverage file</a> also maps each recorded statement, function or branch to a screenshot taken after it ran.</p><details><summary>Show missing UI and code by source file</summary>'''
+''.join(f'<details><summary>{label} ({len(paths)})</summary><pre>'+html.escape('\n'.join(paths))+'</pre></details>' for label,paths in omitted.items())
+''.join('<details><summary>'+html.escape(file)+' · '+fraction(len(row['jsx'])-len(row['missing']),len(row['jsx']))+
' visible</summary><pre>'+html.escape('\n'.join(row['missing'])+'\nMissed statements on lines '+str(row['unexecuted']))+'</pre></details>' for file,row in sorted(files.items()))
+'''</details><p><a href="controls.json">Control labels and their screenshots</a> · <a href="frames.json">Frame index and possible overflow</a></p>
<nav><label>Test, viewport or path <input type="search" id="filter"></label>
<label>UI source or control <input id="site" type="search" list="options" size="40"></label>
<datalist id="options"></datalist><output id="count"></output></nav>
<script type="application/json" id="links">'''+links_json+'''</script>
<script>
document.addEventListener('DOMContentLoaded',()=>{
 const lookup=JSON.parse(document.querySelector('#links').textContent)
 const names=Object.keys(lookup).sort()
 const options=document.querySelector('#options')
 for(const name of names)options.append(new Option(name,name))
 const filter=document.querySelector('#filter'), site=document.querySelector('#site')
 const cards=Array.from(document.querySelectorAll('figure'))
 const captions=cards.map(card=>(card.textContent+' '+card.querySelector('a').getAttribute('href')).toLowerCase())
 function update(){
   const query=filter.value.toLowerCase(),key=site.value
   const hits=key?new Set(Object.hasOwn(lookup,key)?lookup[key]:
     names.filter(n=>n.toLowerCase().includes(key.toLowerCase())).flatMap(n=>lookup[n])):null
   let shown=0
   cards.forEach((card,i)=>{
     card.hidden=!(captions[i].includes(query)&&(!hits||hits.has(i)))
     if(!card.hidden)shown++
   })
   document.querySelector('#count').textContent=shown+' of '+cards.length
 }
 filter.oninput=site.oninput=update
 update()
})
</script><main>'''+''.join(gallery)+'</main>')
assert gallery and sites and visible and counts['s'], 'Missing screenshot, JSX, or statement evidence'
