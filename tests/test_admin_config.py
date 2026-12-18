"""Production-style configuration leaves browser administration disabled."""

from game_platform.tests.helpers import local_client
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from game_platform import main


@pytest.mark.parametrize("settings", [{}, {"admin_google_emails": []}])
def test_old_pending_file_cannot_restore_browser_access(tmp_path, settings):
    pending = tmp_path / "admin-access.pending.json"
    pending.write_text(json.dumps({"admin_google_emails": ["former@example.test"]}))
    pending.chmod(0o600)
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "data_file": {"path": str(tmp_path / "data.json")},
        "auth": {"google": {"client_id": "fixture-client"}},
        "master_password": "fixture-master",
        **settings,
    }))
    # Leave pytest's root handlers and level intact. Enabling server logging
    # here also enables HTTPX's client-side URL logs in later redaction tests.
    with (
        patch("sys.argv", ["server", "--config", str(path)]),
        patch.object(main.observability, "setup_logging"),
        patch.object(main.uvicorn, "run") as run,
    ):
        main.main()
    app = run.call_args.args[0]
    assert not app.state.admin_google_emails
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    for endpoint in ("/auth/admin-login", "/auth/admin-session", "/static/admin-login.html",
                     "/static/admin-login.js", "/stats", "/static/stats.html", "/console", "/feedback"):
        assert client.get(endpoint).status_code == 404, endpoint
    with patch("game_platform.admin_auth.verify_google_admin_token") as verify:
        assert client.post("/auth/admin-session", json={"id_token": "fixture"}).status_code == 404
        verify.assert_not_called()
    assert local_client(client.app).get("/admin/stats").status_code == 200
    assert client.get("/auth/config").status_code == 200
