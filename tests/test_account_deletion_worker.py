"""The hourly entrypoint drains durable batches without spawning app workers."""

from game_platform.tests.helpers import TEST_MASTER, local_client
import configparser
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from game_platform import account_deletion_worker as worker


def install_passes(monkeypatch, results, calls):
    def run(platform, **kwargs):
        calls.append(kwargs)
        return next(results)
    monkeypatch.setitem(sys.modules, "game_platform.account_deletion",
                        SimpleNamespace(run_due_account_deletions=run))


def test_sweep_continues_large_accounts_with_remaining_step_budget(monkeypatch):
    calls = []
    install_passes(monkeypatch, iter([
        {"claimed": 1, "completed": 0, "processed": 1000, "more_work_may_remain": True},
        {"claimed": 0, "completed": 1, "processed": 250, "more_work_may_remain": False},
    ]), calls)
    result = worker.sweep(object(), limit=25, max_steps=1250, max_seconds=60, clock=lambda: 0)
    assert result == {"claimed": 1, "completed": 1, "processed": 1250,
                      "passes": 2, "more_work_may_remain": False}
    assert [call["max_steps"] for call in calls] == [1000, 250]


def test_sweep_stops_at_runtime_deadline_and_retains_remaining_work(monkeypatch):
    calls = []
    install_passes(monkeypatch, iter([
        {"claimed": 1, "completed": 0, "processed": 3, "more_work_may_remain": True},
    ]), calls)
    times = iter([0, 0, 61])
    result = worker.sweep(object(), limit=25, max_steps=2000, max_seconds=60,
                          clock=lambda: next(times))
    assert len(calls) == 1 and result["more_work_may_remain"]


def test_sweep_does_not_spin_when_another_worker_holds_the_lease(monkeypatch):
    calls = []
    install_passes(monkeypatch, iter([
        {"claimed": 0, "completed": 0, "processed": 0, "more_work_may_remain": True},
    ]), calls)
    result = worker.sweep(object(), limit=25, max_steps=2000, max_seconds=60, clock=lambda: 0)
    assert result["passes"] == 1 and result["more_work_may_remain"]


def test_check_config_checks_api_without_opening_firestore(monkeypatch, capsys):
    config = object()
    calls = []
    monkeypatch.setattr(worker, "load_config", lambda _: config)
    monkeypatch.setattr(worker, "open_store", lambda _: pytest.fail("opened Firestore"))
    monkeypatch.setattr(worker, "maintenance_request", lambda *args: (
        calls.append(args) or {"storage": "ok"}))
    assert worker.main(["--config", "unused.json", "--check-config"]) == 0
    assert calls == [(config,)]
    assert '"storage": "ok"' in capsys.readouterr().out


def test_maintenance_routes_share_the_serving_store_and_require_automation_auth(monkeypatch):
    from fastapi.testclient import TestClient
    from game_platform.api import create_app
    from game_platform.tests.fake_firestore import query_store
    from game_platform.tests.helpers import Api

    with_store = query_store("maintenance_routes")
    monkeypatch.setattr(with_store, "health", lambda: None)
    from dataclasses import replace
    import datetime as dt

    api = Api(store=with_store)
    platform = api.platform
    owner = api.new_user("Backfill owner")
    game = api.new_game(owner=owner)
    assigned = api.new_match(owner=owner, game_id=game)
    missing = api.new_match(owner=owner, game_id=game, num_computer_opponents=1)
    original = with_store.get_invite(with_store.get_match(assigned).invite_code)
    with_store.put_invite(replace(original, expires_at=original.created_at + dt.timedelta(days=7)))
    computer = with_store.get_match(missing)
    with_store.delete_invite(computer.invite_code)
    with_store.put_match(replace(computer, invite_code=None))
    client = TestClient(create_app(platform, debug_tools=False, master_password=TEST_MASTER))
    calls = []
    monkeypatch.setattr(worker, "sweep", lambda platform, **kw: (
        calls.append((platform._store, kw)) or {"processed": 1}))
    try:
        assert client.post("/admin/maintenance/account-deletions").status_code == 401
        assert client.post("/admin/maintenance/match-codes").status_code == 401
        assert calls == []
        assert local_client(client.app).get("/admin/maintenance").json()["storage"] == "ok"
        response = local_client(client.app).post("/admin/maintenance/account-deletions?max_steps=10")
        assert response.json() == {"processed": 1}
        response = local_client(client.app).post("/admin/maintenance/match-codes")
        assert response.json() == {"checked": 2, "next_cursor": None}
        persisted = with_store.get_match(missing)
        assert persisted.cloud_revision == computer.cloud_revision
        assert persisted.seats == computer.seats
        assert with_store.get_invite(persisted.invite_code).match_id == missing
        assert with_store.get_invite(original.token) == replace(original, expires_at=None)
        local_client(client.app).post("/admin/maintenance/match-codes").raise_for_status()
        assert with_store.get_match(missing).invite_code == persisted.invite_code
        assert calls == [
            (with_store, {"limit": 25, "max_steps": 10, "max_seconds": 1800}),
        ]
    finally:
        with_store.close()


def test_maintenance_removes_only_github_profile_location():
    from game_platform.api import create_app
    from game_platform.tests.fake_firestore import query_store
    from game_platform.tests.helpers import Api

    store = query_store("github_location_cleanup")
    try:
        api = Api(store=store)
        user_id = api.new_user("Location cleanup")
        ref = store.ref("users", user_id)
        row = store.raw_get(ref)
        payload = json.loads(row["json"])
        payload["linked_accounts"] = [
            {"kind": "github", "identifier": "example", "linked_at": payload["created_at"],
             "provider_profile": {"location": "Example City", "bio": "Example"}},
        ]
        store.raw_put(ref, {**row, "json": json.dumps(payload)})
        app = create_app(api.platform, debug_tools=False, master_password=TEST_MASTER)
        client = local_client(app)
        assert store.get_user(user_id).linked_accounts[0].provider_profile == {"bio": "Example"}
        response = client.post("/admin/maintenance/github-profile-locations")
        assert response.json() == {"checked": 1, "updated": 1, "next_cursor": None}
        scrubbed = store.raw_get(ref)
        payload["linked_accounts"][0]["provider_profile"].pop("location")
        assert json.loads(scrubbed["json"]) == payload
        assert {k: v for k, v in scrubbed.items() if k != "json"} == {k: v for k, v in row.items() if k != "json"}
        assert client.post("/admin/maintenance/github-profile-locations").json()["updated"] == 0
    finally:
        store.close()


def test_maintenance_platform_does_not_scan_catalog_or_start_gameplay_workers(monkeypatch):
    from game_platform import service
    from game_platform.scaling_service import ScalablePlatform
    from game_platform.tests.fake_firestore import query_store

    def no_catalog(_):
        raise AssertionError("Maintenance enumerated the game catalog")
    monkeypatch.setattr(service, "_iter_all_game_versions", no_catalog)
    store = query_store("deletion_worker_startup")
    try:
        platform = ScalablePlatform(store=store, check_game_schemas=False)
        assert platform._worker is None
        platform.close_workers()
    finally:
        store.close()


@pytest.mark.parametrize("firestore", [
    SimpleNamespace(enabled=False),
    SimpleNamespace(enabled=True, database="(default)", allow_default_database_query=False),
])
def test_worker_refuses_snapshot_or_unacknowledged_default_database(firestore):
    with pytest.raises(ValueError):
        worker.open_store(SimpleNamespace(firestore=firestore))


def test_worker_error_does_not_print_private_configuration(monkeypatch, caplog, capsys):
    def broken(_):
        raise ValueError("private-account-password-do-not-log")
    monkeypatch.setattr(worker, "load_config", broken)
    assert worker.main(["--config", "unused.json"]) == 1
    assert "private-account-password-do-not-log" not in caplog.text
    assert "ValueError" in caplog.text
    assert not capsys.readouterr().out


def test_timer_survives_reboot_and_finishes_before_next_hour():
    folder = Path(__file__).resolve().parents[1] / "deploy"
    # systemd permits repeated Environment= directives.
    timer, service = configparser.ConfigParser(), configparser.ConfigParser(strict=False)
    timer.read(folder / "game-platform-account-deletions.timer")
    service.read(folder / "game-platform-account-deletions.service")
    assert timer["Timer"]["OnCalendar"] == "hourly"
    assert timer["Timer"].getboolean("Persistent")
    assert timer["Timer"]["Unit"] == "game-platform-account-deletions.service"
    assert service["Service"]["Type"] == "oneshot"
    assert "game_platform.account_deletion_worker" in service["Service"]["ExecStart"]
    assert "--config /opt/game-platform/config.json" in service["Service"]["ExecStart"]
    assert service["Service"]["TimeoutStartSec"] == "35min"
