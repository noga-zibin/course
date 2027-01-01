"""Shared blind playtest catalog checks using only synthetic transport responses."""
from http.client import HTTPMessage
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from game_platform import game_traces as traces

SPEC = importlib.util.spec_from_file_location(
    "blind_play_catalog", Path(__file__).parents[1] / "audit/blind-play-catalog.py"
)
assert SPEC is not None and SPEC.loader is not None
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)

SUBMISSION = "a" * 32
INPUTS = "b" * 64
UPDATED = "2026-12-01T00:00:00+00:00"
URL = f"http://127.0.0.1:8003/game-test/submission?submission_id={SUBMISSION}&require_current_public_base=true"


@pytest.fixture
def transport(monkeypatch):
    opener = Mock()
    monkeypatch.setattr(catalog, "build_opener", Mock(return_value=opener))
    return opener.open


class Response(BytesIO):
    headers: HTTPMessage


def response(payload, *confirmations):
    stream = Response(json.dumps(payload).encode())
    stream.headers = HTTPMessage()
    for value in confirmations:
        stream.headers["x-buildplay-current-public-base"] = value
    return stream


def staged():
    package = {"submission_id": SUBMISSION, "body": {"game_id": "fixture"}, "created_at": UPDATED}
    binding = {
        "format": traces.DEFERRED_EDIT_PROJECTION_FORMAT, "inputs_hash": INPUTS, "game_id": "fixture",
        "base_version": 2, "base_updated_at": UPDATED,
    }
    package["projection"] = {**binding, "sha256": traces.deferred_edit_projection_hash(package, binding)}
    return package


def test_staged_edit_defaults_to_one_direct_verified_read(transport):
    package = staged()
    transport.return_value = response(package, "verified")
    assert catalog.read_staged_edit("fixture", SUBMISSION, INPUTS) == (package["body"], UPDATED)
    transport.assert_called_once_with(URL, timeout=30)
    handlers = catalog.build_opener.call_args.args
    assert any(isinstance(h, catalog.ProxyHandler) and h.proxies == {} for h in handlers)
    assert any(isinstance(h, catalog.PinnedOrigin) for h in handlers)


@pytest.mark.parametrize("values", [
    (), ("unverified",), ("verified", "verified"), ("verified", "unverified"), ("verified, verified",),
])
def test_missing_or_ambiguous_confirmation_rejects_even_a_valid_projection(transport, values):
    transport.return_value = response(staged(), *values)
    with pytest.raises(ValueError, match="current public base"):
        catalog.read_staged_edit("fixture", SUBMISSION, INPUTS)
    transport.assert_called_once_with(URL, timeout=30)


def test_stale_base_refusal_never_retries_a_historical_read(transport):
    transport.side_effect = HTTPError(URL, 409, "Conflict", HTTPMessage(), None)
    with pytest.raises(HTTPError):
        catalog.read_staged_edit("fixture", SUBMISSION, INPUTS)
    transport.assert_called_once_with(URL, timeout=30)


@pytest.mark.parametrize("pins", [
    {"base_version": 3}, {"base_updated_at": "2026-12-02T00:00:00+00:00"}, {},
])
def test_confirmation_still_requires_valid_projection_and_base_pins(transport, pins):
    package = staged()
    if not pins:
        package["body"]["description"] = "changed after projection"
    transport.return_value = response(package, "verified")
    with pytest.raises(ValueError, match="staged projection"):
        catalog.read_staged_edit("fixture", SUBMISSION, INPUTS, **pins)
    transport.assert_called_once_with(URL, timeout=30)


def test_release_and_snapshot_do_not_require_authoring_confirmation(transport, tmp_path):
    game = {"id": "fixture", "version": 3, "published": True, "deleted": False}
    transport.return_value = response(game)
    assert catalog.public_game("fixture", 3) == game
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps([game]))
    assert catalog.saved_game(snapshot, "fixture", 3)["id"] == "fixture"
    transport.assert_called_once_with("https://buildplay.fun/games/fixture/versions/3", timeout=30)
