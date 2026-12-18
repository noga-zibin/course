"""Find obsolete catalog entries from shipped source, excluding tests and dictionaries."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORTAL = ROOT / 'frontends/portal/src'
COPY = PORTAL / 'platform/ui-copy.json'


def usage():
    scripts = [path for path in PORTAL.rglob('*') if path.suffix in {'.ts', '.tsx', '.js'}]
    scripts += [*ROOT.glob('static/*.html'), *ROOT.glob('static/*.js'), *ROOT.glob('static/shared/*.js')]
    scripts += [PORTAL / 'platform/privacy-policy.json', ROOT / 'game_carousels.json',
                ROOT / 'static/avatars/shop/catalog.json', ROOT / 'static/backgrounds/catalog.json']
    interface = '\n'.join(p.read_text() for p in scripts).replace("\\'", "'").replace('\\"', '"')
    server = '\n'.join(p.read_text() for p in ROOT.glob('*.py'))
    keys = set(re.findall(r"""['"`]((?:ui|notify|status|end_reason|seat|error)\.[\w.-]+)['"`]""",
                          interface + '\n' + server))
    # The site composes page section keys, and Portal composes row titles.
    from game_platform.api import _PUBLIC_PAGES
    labels = {'privacy', 'report', 'delete', 'instructions'}
    labels.update(label for page in _PUBLIC_PAGES.values() for label in page)
    keys.update('ui.public.' + label for label in labels)
    keys.update(f'ui.error_page.{field}_{kind}' for field in ('title', 'message', 'label')
                for kind in ('not_found', 'denied', 'unavailable', 'error'))
    # Historical directed invites are still read and localized by the inbox.
    keys.add('notify.invite_request')
    keys.update('ui.games.category.' + row['id'] for row in json.loads((ROOT / 'game_carousels.json').read_text()))
    return keys, interface, server


def unused(catalog, copy):
    keys, interface, server = usage()
    # Exceptions match English templates, including f-strings and adjacent
    # literals. Starlette supplies these two messages outside the repository.
    messages = {'Not Found', 'Method Not Allowed'}
    for source in ROOT.glob('*.py'):
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                messages.add(node.value)
            if isinstance(node, ast.JoinedStr):
                messages.add(''.join(s.value if isinstance(s, ast.Constant) else '{}' for s in node.values))
    def normalized(value):
        return re.sub(r'\{\w+\}', '{}', value)
    patterns = {normalized(value) for value in messages}
    def used(key, value):
        if key in keys:
            return True
        if key.startswith('error.'):
            return normalized(value) in patterns or value in server
        return False
    def has_source(text):
        return ('>' + text + '<' in interface or
                any(q + text + q in interface for q in ("'", '"', "`")))
    return ({k for k, v in catalog.items() if not used(k, v)},
            {k for k in copy if not has_source(k)})
