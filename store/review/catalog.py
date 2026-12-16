"""Regenerate the public games handout from BuildPlay summaries only."""
import html
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

rows = {}
cursor = None
seen = set()
while True:
    query = {'limit': 100}
    if cursor:
        query['cursor'] = cursor
    with urllib.request.urlopen('https://buildplay.fun/v2/games?' + urllib.parse.urlencode(query), timeout=30) as response:
        data = json.load(response)
    for game in data['items']:
        if game['published'] and not game['deleted']:
            rows[game['id']] = game
    cursor = data.get('next_cursor')
    if not cursor:
        break
    if cursor in seen:
        raise ValueError('Repeated cursor')
    seen.add(cursor)
    time.sleep(.4)

document = ['''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>BuildPlay game index</title>
<style>body{max-width:56rem;margin:2rem auto;padding:0 1rem;background:#10141f;color:white;font:17px/1.5 system-ui}a{color:#c6f432}article{border-top:1px solid #384057;padding:1em 0}small{color:#bbc6d4}p{margin:.4em 0}</style>
<h1>BuildPlay game index</h1>''',f'<p>{len(rows)} published games. Select a title to open it in BuildPlay.</p>']
for row in sorted(rows.values(), key=lambda item: item['name'].casefold()):
    link = 'https://buildplay.fun/game/' + urllib.parse.quote(row['id'], safe='')
    counts = ', '.join(map(str, row['allowed_player_counts']))
    document.append(f'<article><strong><a href="{link}">{html.escape(row["name"])}</a></strong>'
                    f'<p>{html.escape(row["description"] or "")}</p>'
                    f'<small>Players · {counts} &nbsp; Version {int(row["version"])}</small></article>')
document.append('</html>')
Path(__file__).with_name('games.html').write_text('\n'.join(document), encoding='utf-8')
print(len(rows), 'games')
