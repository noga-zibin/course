import asyncio
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.datastructures import State

from game_platform.api import health
from game_platform.json_file_store import JsonFileStore
from game_platform.service import GamePlatform
from game_platform.tests.helpers import Api


def test_a_healthy_server_says_ok(api: Api) -> None:
    response = api.request("GET", "/health")
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["storage"]) == ("ok", "ok")
    assert body["uptime_seconds"] >= 0


def test_health_resolves_platform_on_loop_but_checks_storage_in_worker() -> None:
    errors = iter(["unavailable", None])

    class ProbePlatform(GamePlatform):
        def storage_error(self) -> str | None:
            with pytest.raises(RuntimeError, match="no running event loop"):
                asyncio.get_running_loop()
            return next(errors)

    probe = ProbePlatform()

    class ProbeState(State):
        @property
        def platform(self) -> GamePlatform:
            asyncio.get_running_loop()  # A worker handoff for this lookup would raise.
            return probe

    app = FastAPI()
    app.state = ProbeState()
    app.state.started_at = time.monotonic()
    app.get("/health")(health)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 503
        assert client.get("/health").status_code == 200


def test_a_server_that_cannot_save_its_data_is_unhealthy(tmp_path: Path) -> None:
    # The data file's "directory" is a file, so every write fails.
    (tmp_path / "not-a-directory").write_text("")
    store = JsonFileStore(tmp_path / "not-a-directory" / "data.json")
    api = Api(store=store)
    api.new_user("alice")
    store.flush()
    response = api.request("GET", "/health")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["storage"] in {
        "NotADirectoryError",
        "FileNotFoundError",
    }
    # Stop the writer thread, which would otherwise keep retrying after the test.
    store.close()
