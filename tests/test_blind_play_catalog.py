"""Shared blind playtest catalog checks using only synthetic transport responses."""
from hashlib import sha256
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


def digest(raw):
    return sha256(raw).hexdigest()


@pytest.fixture
def capture(tmp_path):
    cover = "<svg>☀</svg>".encode()
    (tmp_path / "cover.svg").write_bytes(cover)
    return {
        "id": "fixture", "version": 3, "updated_at": UPDATED, "published": True, "deleted": False,
        "renderer_type": "declarative", "code": "private fixture", "client_code": "private fixture",
        "cover_url": f"/games/fixture/versions/3/cover?v={digest(cover)}",
        "declarative_ui": {"strings": {"title": "雪"}},
    }


@pytest.fixture
def offline(tmp_path, transport, monkeypatch, capsys):
    output = tmp_path / "catalog.json"

    def invoke(raw, *, options=None, error=None):
        (tmp_path / "body.json").write_bytes(raw)
        if options is None:
            options = ["--capture", str(tmp_path), "--capture-sha256", digest(raw)]
        monkeypatch.setattr(catalog.sys, "argv", ["catalog", "fixture", "3", str(output), *options])
        if error is None:
            catalog.main()
        else:
            with pytest.raises(SystemExit) as stop:
                catalog.main()
            assert stop.value.code == error
        transport.assert_not_called()
        catalog.build_opener.assert_not_called()
        result = capsys.readouterr()
        if error is not None:
            assert not result.out and "private fixture" not in result.err and digest(raw) not in result.err
            assert not output.exists()
        else:
            assert not result.err
            return output, result.out

    return invoke


@pytest.mark.parametrize("timestamp", [UPDATED, "2026-12-01T00:00:00.123456Z"])
def test_offline_capture_preserves_field_order_and_binds_raw_bytes(capture, offline, timestamp):
    capture["updated_at"] = timestamp
    raw = (json.dumps(capture, indent=2) + "\n").encode()
    output, stdout = offline(raw)
    cover = (output.parent / "cover.svg").read_bytes()
    del capture["client_code"]
    capture["snapshot_source_sha256"] = digest(raw)
    capture["images"] = [{"caption": "Game cover", "svg": cover.decode()}]
    expected = json.dumps([capture], ensure_ascii=False, separators=(",", ":")).encode()
    assert output.read_bytes() == expected
    assert not output.stat().st_mode & 0o077
    expectations = {
        "game_id": "fixture", "base_version": 3, "base_updated_at": timestamp,
        "public_sha256": digest(raw), "cover_sha256": digest(cover), "catalog_sha256": digest(expected),
    }
    assert stdout == json.dumps(expectations, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


@pytest.mark.parametrize("change", [
    {"id": "other"}, {"version": True}, {"version": 3.0}, {"version": 4}, {"renderer_type": "html"},
    {"published": 1}, {"published": False}, {"deleted": 0}, {"deleted": True},
    {"updated_at": None}, {"updated_at": "2026-12-01T00:00:00"}, {"updated_at": "2026-02-30T00:00:00Z"},
    {"code": "other"}, {"code": "", "client_code": ""}, {"code": 1, "client_code": 1},
    {"images": []}, {"staged_inputs_hash": INPUTS}, {"snapshot_source_sha256": INPUTS},
    {"cover_url": "/games/fixture/versions/3/cover?v=other"},
])
def test_offline_capture_rejects_wrong_or_injected_fields(capture, offline, change):
    offline(json.dumps({**capture, **change}).encode(), error=1)


@pytest.mark.parametrize("field", ["client_code", "code", "published", "deleted", "updated_at", "cover_url"])
def test_offline_capture_requires_public_fields(capture, offline, field):
    del capture[field]
    offline(json.dumps(capture).encode(), error=1)


@pytest.mark.parametrize("bad", [
    b'{"nested":1,"nested":1}', b"NaN", b"Infinity", b"-Infinity", b"1e999", b'"\\ud800"', b'"\xff"',
])
def test_offline_capture_rejects_ambiguous_json_even_with_matching_digest(capture, offline, bad):
    raw = json.dumps(capture).encode()
    offline(raw[:-1] + b',"extra":' + bad + b'}', error=1)


def test_offline_capture_rejects_snapshot_shape_and_wrong_digest(capture, offline, tmp_path):
    offline(json.dumps([capture]).encode(), error=1)
    raw = json.dumps(capture).encode()
    offline(raw + b"\n", options=["--capture", str(tmp_path), "--capture-sha256", digest(raw)], error=1)


@pytest.mark.parametrize("conflict", [
    ["--snapshot", "snapshot"], ["--submission-id", SUBMISSION, "--inputs-hash", INPUTS],
    ["--base-version", "2"], ["--base-updated-at", UPDATED], ["--inputs-hash", ""],
    ["--capture", "second"], ["--capture-sha256", INPUTS],
])
def test_offline_capture_rejects_other_sources_and_duplicate_options(capture, offline, tmp_path, conflict):
    raw = json.dumps(capture).encode()
    offline(raw, options=["--capture", str(tmp_path), "--capture-sha256", digest(raw), *conflict], error=2)


@pytest.mark.parametrize("options", [
    ["--capture", "dir"], ["--capture-sha256", INPUTS], ["--capture", "dir", "--capture-sha256", "bad"],
])
def test_incomplete_capture_options_never_fall_back_to_network(capture, offline, options):
    offline(json.dumps(capture).encode(), options=options, error=2)


def test_offline_capture_rejects_changed_or_undecodable_cover(capture, offline, tmp_path):
    cover = tmp_path / "cover.svg"
    cover.write_bytes(b"<svg>changed</svg>")
    offline(json.dumps(capture).encode(), error=1)
    cover.write_bytes(b"<svg>\xff</svg>")
    capture["cover_url"] = f"/games/fixture/versions/3/cover?v={digest(cover.read_bytes())}"
    offline(json.dumps(capture).encode(), error=1)


def test_offline_capture_limits_body_cover_and_encoded_output(capture, offline, monkeypatch, tmp_path):
    raw = json.dumps(capture).encode()
    monkeypatch.setattr(catalog, "MAX_BYTES", len(raw))
    offline(raw + b" ", error=1)
    offline(raw, error=1)  # Source digest and image push the compact catalog over this limit.
    monkeypatch.setattr(catalog, "MAX_BYTES", 2_000_000)
    monkeypatch.setattr(catalog, "MAX_COVER_BYTES", (tmp_path / "cover.svg").stat().st_size - 1)
    offline(raw, error=1)


def test_capture_never_replaces_a_catalog_or_emits_a_receipt_on_write_failure(
        capture, tmp_path, monkeypatch, transport, capsys):
    raw = json.dumps(capture).encode()
    (tmp_path / "body.json").write_bytes(raw)
    output = tmp_path / "catalog.json"
    output.write_bytes(b"previous")
    monkeypatch.setattr(catalog.sys, "argv", [
        "catalog", "fixture", "3", str(output), "--capture", str(tmp_path), "--capture-sha256", digest(raw),
    ])
    with pytest.raises(SystemExit) as stop:
        catalog.main()
    assert stop.value.code == 1
    assert output.read_bytes() == b"previous"
    assert not capsys.readouterr().out
    transport.assert_not_called()


def test_snapshot_cli_keeps_existing_output_without_capture_receipt(capture, tmp_path, monkeypatch, capsys, transport):
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_bytes(json.dumps([capture]).encode())
    output = tmp_path / "catalog.json"
    monkeypatch.setattr(catalog.sys, "argv", ["catalog", "fixture", "3", str(output), "--snapshot", str(snapshot)])
    catalog.main()
    del capture["client_code"]
    assert json.loads(output.read_bytes()) == [{**capture, "snapshot_source_sha256": digest(snapshot.read_bytes())}]
    assert not capsys.readouterr().out
    transport.assert_not_called()
