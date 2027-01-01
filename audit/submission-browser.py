"""Run a private candidate in a disposable CI server and return its browser report."""
import argparse
import base64
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = "https://buildplay.fun/game-test/browser-audit"
SEED = 271828
REPO = Path(__file__).resolve().parents[1]
QUEUE_PAGE = "/queue?limit=48"


class IncompleteBrowserRun(ValueError):
    reason: str

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def call(path, *, payload=None):
    provider = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=" + quote(BASE, safe="")
    with urlopen(Request(provider, headers={
        "Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"],
    }), timeout=15) as response:
        token = json.load(response)["value"]
    query = Request(BASE + path, method="PUT" if payload is not None else "GET",
                    data=json.dumps(payload).encode() if payload is not None else None,
                    headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(query, timeout=45) as response:
        return json.load(response) if response.status != 204 else None


def read_audit(path):
    """Retry catalog audit reads through a short production restart."""
    for delay in (2, 4, 8, 16):
        try:
            return call(path)
        except HTTPError as error:
            if error.code not in (502, 503, 504):
                raise
            print(f"Browser audit read returned HTTP {error.code}; retrying in {delay}s", flush=True)
            time.sleep(delay)
    return call(path)


def test_runs(suite):
    for spec in suite.get("specs", []):
        for test in spec["tests"]:
            yield from test["results"]
    for child in suite.get("suites", []):
        yield from test_runs(child)


def browser_report(candidate, *, vm=False):
    game = candidate["game"]
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work)
        catalog = directory / "candidate.json"
        catalog.write_text(json.dumps([game]), encoding="utf-8")
        report = directory / "report.json"
        # No OIDC or repository credential is inherited by the disposable server.
        env = {key: value for key, value in os.environ.items() if key in {
            "PATH", "HOME", "LANG", "TMPDIR", "CI", "PLAYWRIGHT_BROWSERS_PATH", "E2E_PYTHON",
            "XDG_CACHE_HOME", "XDG_CONFIG_HOME",
        }}
        env.update(E2E_GAME_CATALOG=str(catalog), CHAOS_ALL_ROSTERS="1", CHAOS_SEED=str(SEED),
                   CHAOS_EXTENDED_CASES="1",
                   CHAOS_REPORT=str(report), CHAOS_OUTPUT_DIR=str(directory / "results"))
        scenarios = candidate.get("pointer_scenarios", [])
        if scenarios:
            pointer_file = directory / "pointer.json"
            pointer_file.write_text(json.dumps(scenarios), encoding="utf-8")
            env.update(CHAOS_POINTER_FILE=str(pointer_file), E2E_MATCH_SEED=str(SEED))
        command = [str(REPO / "node_modules/.bin/playwright"),
                   "test", "-c", "playwright.chaos.config.ts"]
        if vm:
            env.update(CI="1", CHAOS_VM="1")
            command.append("--workers=1")
        with subprocess.Popen(command, cwd=REPO, env=env, start_new_session=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                process.wait(timeout=1140 if vm else 480)
            except subprocess.TimeoutExpired:
                # Playwright starts the disposable server in its own process group.
                # Let its interrupt handler tear down that server before killing the runner.
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                raise
        runs = []
        replays = []
        pointer_runs = []
        offline_startups = 0
        raw = json.loads(report.read_text())
        for suite in raw["suites"]:
            for result in test_runs(suite):
                pointer = next((item for item in result["attachments"] if item["name"] == "pointer-replay.json"), None)
                if pointer is not None:
                    run = json.loads(base64.b64decode(pointer["body"]) if "body" in pointer
                                     else Path(pointer["path"]).read_bytes())
                    if result["status"] != ("failed" if run["error"] is not None else "passed"):
                        raise IncompleteBrowserRun("pointer replay disagrees with the browser verdict")
                    pointer_runs.append(run)
                    continue
                attachment = next(a for a in result["attachments"] if a["name"] == "chaos-replay.json")
                replay = json.loads(base64.b64decode(attachment["body"]) if "body" in attachment
                                    else Path(attachment["path"]).read_bytes())
                failed = bool(replay["issues"])
                if (not replay["initialBoard"] and
                        any(issue["kind"] == "startup" for issue in replay["issues"]) and
                        all(issue["kind"] in {"startup", "startup-request", "alert"}
                            for issue in replay["issues"]) and
                        any(issue["kind"] == "alert" and issue["detail"].startswith("Offline")
                            for issue in replay["issues"])):
                    offline_startups += 1
                if replay["seed"] != SEED or result["status"] != ("failed" if failed else "passed"):
                    status = result["status"]
                    if status == "timedOut":
                        raise IncompleteBrowserRun("a Playwright replay timed out")
                    if status == "interrupted":
                        raise IncompleteBrowserRun("a Playwright replay was interrupted")
                    raise IncompleteBrowserRun("replay results did not agree with the browser report")
                runs.append({"project": replay["project"], "players": replay["players"],
                             "actions": len(replay["actions"]), "moves": replay["savedMoveCount"], "failed": failed})
                if failed and len(replays) < 4:
                    replays.append(replay)
        expected = (set() if scenarios else
                    {(project, count) for project in ("chromium", "mobile") for count in game["allowed_player_counts"]})
        if len(runs) != len(expected) or {(r["project"], r["players"]) for r in runs} != expected:
            raise IncompleteBrowserRun("the report is missing a roster or device")
        expected_pointer = {(project, index) for project in ("chromium", "mobile") for index in range(len(scenarios))}
        if (len(pointer_runs) != len(expected_pointer)
                or {(r["project"], r["scenario"]) for r in pointer_runs} != expected_pointer):
            raise IncompleteBrowserRun("the report is missing a pointer scenario or device")
        if offline_startups and offline_startups == sum(run["failed"] for run in runs):
            raise IncompleteBrowserRun("a Playwright run went offline before starting the board")
        return {"inputs_hash": candidate["inputs_hash"], "seed": SEED, "runs": runs, "replays": replays,
                "pointer_runs": pointer_runs}


def development_candidate(body):
    from game_platform.public_game_state import verify_public_view

    if body.all_state_public:
        verify_public_view(body.server_code)
    return {"inputs_hash": "0" * 64, "game": {
        "id": "development-candidate", "version": 1, "name": body.name, "description": body.description,
        "renderer_type": "declarative", "code": body.client_code, "declarative_ui": body.declarative_ui,
        "server_code": body.server_code, "game_schemas": body.game_schemas(),
        "public_rules_state": body.all_state_public,
        "match_display": body.match_display.to_storage() if body.match_display else None,
        "game_logic_rules": body.rules, "game_ui_rules": body.ui_instructions,
        "tutorial_html": body.tutorial["html"], "tutorial_text": body.tutorial["text"],
        "walkthrough": body.walkthrough.model_dump(),
        **body.model_dump(include={"interactive_tutorial"}, exclude_defaults=True),
        "translations": {lang: translation.model_dump() for lang, translation in body.translations.items()},
        **body.model_dump(include={"allowed_player_counts", "allows_leave_mid_match", "allows_join_mid_match", "all_state_public", "pass_and_play_handoff", "supported_match_kinds"}),
        "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00",
    }}


def smoke_candidate():
    from game_platform.agent_import import GameImport

    return development_candidate(GameImport.model_validate_json((REPO / "examples/agent-game.json").read_text()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["queue", "run", "smoke", "vm-candidate", "candidate"])
    parser.add_argument("--game-package", type=Path)
    parser.add_argument("--output", type=Path, default=Path('test-results/development-chaos.json'))
    parser.add_argument("--shards", type=int, choices=(1, 4), default=1)
    parser.add_argument("--shard", type=int, choices=range(4), default=0)
    parser.add_argument("--pointer-only", action="store_true")
    args = parser.parse_args()
    if args.shard >= args.shards:
        parser.error("shard index must be less than the shard count")
    if args.mode == 'candidate':
        if args.game_package is None:
            parser.error('candidate requires --game-package')
        from game_platform.agent_import import GameImport

        try:
            body = GameImport.model_validate_json(args.game_package.read_text())
        except ValueError:
            parser.error('The game package failed validation; check the artifact contract.')
        report = browser_report(development_candidate(body))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False), encoding='utf-8')
        print(f'Checked {len(report["runs"])} device/roster combinations; report: {args.output}')
        if any(run['failed'] for run in report['runs']):
            raise SystemExit(1)
        return
    if args.mode == "vm-candidate":
        candidate = json.loads(sys.stdin.buffer.read(2_000_001))
        report = json.dumps(browser_report(candidate, vm=True), ensure_ascii=False)
        if len(report.encode()) > 220_000:
            raise IncompleteBrowserRun("audit result exceeds the VM transport limit")
        print(report)
        return
    if args.mode == "queue":
        try:
            queued = read_audit(queue_page(args.pointer_only))["submissions"]
        except HTTPError as error:
            if args.pointer_only or error.code != 404:
                raise
            print("Browser audit endpoint is not deployed yet")
            queued = []
        print(f"Found {len(queued)} queued browser audits", flush=True)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"pending={'true' if queued else 'false'}\n")
            shards = 4 if len(queued) >= 4 else 1
            output.write(f"shards={json.dumps(list(range(shards)))}\n")
        return
    if args.mode == "smoke":
        candidate = smoke_candidate()
        report = browser_report(candidate, vm=True)
        if report["replays"]:
            raise SystemExit("The checked-in browser audit smoke candidate failed")
        print(f'Processed {len(report["runs"])} smoke browser runs')
        return
    drain_queue(args.shard, args.shards, pointer_only=args.pointer_only)


def queue_page(pointer_only):
    return QUEUE_PAGE + "&pointer_only=true" if pointer_only else QUEUE_PAGE


def drain_queue(shard, shards, *, pointer_only=False):
    failures = 0
    attempted = set()
    # Reuse the installed browser across several pages. Leave time for a
    # complete candidate and for workflow setup within the 35-minute job.
    deadline = time.monotonic() + 18 * 60
    idle_deadline = None
    while time.monotonic() < deadline:
        pending = read_audit(queue_page(pointer_only))["submissions"]
        if not pending:
            break
        queued = [job for job in pending if job not in attempted and int(job, 16) % shards == shard]
        if not queued:
            # A sibling can complete a candidate and expose another page for this shard.
            now = time.monotonic()
            idle_deadline = idle_deadline or now + 120
            if now >= idle_deadline or shards == 1:
                break
            time.sleep(max(0, min(20, idle_deadline - now, deadline - now)))
            continue
        idle_deadline = None
        for submission_id in queued:
            if time.monotonic() >= deadline:
                break
            attempted.add(submission_id)
            path = "/jobs/" + quote(submission_id, safe="")
            stage = "fetch candidate"
            try:
                candidate = read_audit(path)
                if candidate is None:
                    raise IncompleteBrowserRun("the audit candidate was empty")
                if pointer_only and not candidate.get("pointer_scenarios"):
                    continue
                stage = "run browser checks"
                report = browser_report(candidate)
                stage = "record result"
                call(path, payload=report)
                print(f'Recorded {len(report["runs"]) + len(report["pointer_runs"])} private browser runs', flush=True)
            except (OSError, ValueError, StopIteration, KeyError, subprocess.SubprocessError) as error:
                # Public workflow logs must never include a draft, report or test output.
                if isinstance(error, IncompleteBrowserRun):
                    reason = error.reason
                elif isinstance(error, HTTPError):
                    reason = f"HTTP {error.code}"
                else:
                    reason = type(error).__name__
                # The run-scoped tag lets the draft owner locate a retry
                # without exposing a submission identifier in public logs.
                run = os.environ.get("GITHUB_RUN_ID", "")
                tag = hashlib.sha256(f"{run}:{submission_id}".encode()).hexdigest()[:12]
                print(f"Browser audit could not {stage} ({reason}, job {tag})", flush=True)
                failures += 1
    if failures:
        raise SystemExit(f"{failures} browser audit jobs could not be completed and remain queued")


if __name__ == "__main__":
    main()
