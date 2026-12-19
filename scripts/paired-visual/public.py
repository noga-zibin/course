"""Capture the anonymous reader documents once so every device sees the same content."""
import json
from pathlib import Path
from fastapi.testclient import TestClient
from game_platform.api import create_app

client = TestClient(create_app())
docs = {}
for page in ['support','terms','child-safety','game-index','delete-account','privacy']:
    response = client.get('/'+page+'?lang=en',headers={'Accept':'text/html'})
    response.raise_for_status()
    assert '<main' in response.text or '<h1' in response.text
    docs[page] = response.text
Path('frontends/portal/reader.json').write_text(json.dumps(docs))
