"""Operator-only, one player request in a fresh local BuildPlay instance. See docs/build-once.md."""
import argparse
import datetime
from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import pwd
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
START = time.monotonic()
OUTPUT_LOCK = threading.Lock()


def note(event, **fields):
    with OUTPUT_LOCK:
        print(json.dumps(dict(seconds=round(time.monotonic()-START, 1), event=event, **fields)), flush=True)


PREFIX = "(buildplay-store "


def encode(value):
    if isinstance(value, datetime.datetime):
        return {"$datetime": value.isoformat()}
    raise TypeError(type(value))


def decode(value):
    if value.keys() == {"$datetime"}:
        return datetime.datetime.fromisoformat(value["$datetime"])
    return value


def snapshot(path, store):
    # Only operator fixtures. This file includes the synthetic account and its private game.
    payload = json.dumps(store.client.docs, default=encode)
    if len(payload.encode()) > 64 * 1024 * 1024:
        raise ValueError("Local snapshot exceeds 64 MiB")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        stream.write(PREFIX + json.dumps(payload) + ")\n")
    os.replace(stream.name, path)


def reopen(path):
    from game_platform.tests.fake_firestore import FakeClient, query_store
    text = path.read_text().strip()
    if not text.startswith(PREFIX) or not text.endswith(")"):
        raise ValueError("Expected a BuildPlay S-expression store")
    client = FakeClient()
    client.docs = json.loads(json.loads(text[len(PREFIX):-1]), object_hook=decode)
    return query_store("build_once", client)


def check_tools(agent, sandbox, cli):
    """Manual readiness check with synthetic data. This never starts an agent."""
    from game_platform.game_builder_diagnostics import Diagnostics
    lab = Diagnostics()
    draft = json.loads((ROOT / 'examples/agent-game.json').read_text())
    core = agent.core_repository.refresh()
    assert lab.search(core, {"query": "class CoreSnapshot"})["matches"]
    code = """import os, socket, resource
from pathlib import Path
assert draft['allowed_player_counts'] == [1]
assert Path('scratch/example').read_text() == 'input'
assert set(os.environ) <= {'HOME', 'TMPDIR', 'LANG', 'PATH', 'PWD'}
assert not any(Path(p).exists() for p in ('/proc', '/home', '/etc/passwd', '/opt', '/sys', '/run'))
assert resource.getrlimit(resource.RLIMIT_FSIZE)[1] <= 8388608
stat = os.statvfs('.')
assert stat.f_files <= 512 and stat.f_blocks * stat.f_frsize <= 32 * 1024**2
assert os.statvfs('/usr/bin/node').f_flag & os.ST_RDONLY
try:
    pid = os.fork()
except PermissionError:
    pass
else:
    if not pid:
        os._exit(1)
    raise AssertionError('Unexpected fork')
for operation in (socket.socket, lambda: socket.socket(socket.AF_UNIX), lambda: open('/outside', 'w')):
    try:
        operation()
    except OSError:
        continue
    raise AssertionError('Missing isolation')
Path('disposable').write_text('temporary')
print('isolated')"""
    assert sandbox.run('python', code, draft, {'example': 'input'}) == {'output': 'isolated\n'}
    node = """const fs=require('fs');
if(fs.existsSync('disposable') || fs.readdirSync('scratch').length) throw Error('state retained');
console.log(draft.allowed_player_counts[0]);"""
    assert sandbox.run('node', node, draft, {}) == {'output': '1\n'}
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle r="4"/></svg>'
    png = sandbox.run('svg', svg, {}, {})['png']
    assert sandbox.run('image', png, {}, {})['png']
    pdf = sandbox.run('python', """from PIL import Image
import io,base64
buf=io.BytesIO()
Image.new('RGB',(12,12)).save(buf,format='PDF')
print(base64.b64encode(buf.getvalue()).decode())""", {}, {})['output']
    assert 'output' in sandbox.run('pdf', pdf.strip(), {}, {})
    result = lab.simulate(draft, {"players": 1, "seed": 2, "script": "return start.ply;", "screenshot": True})
    assert isinstance(result, cli.ToolImage), str(result)[:400]
    assert cli.content_items(result)[1]['type'] == 'inputImage'
    try:
        sandbox.run('node', "process.stdout.write('a'.repeat(70000))", {}, {})
    except ValueError as error:
        assert 'output limit' in str(error)
    else:
        raise AssertionError('Missing stdout limit')
    start = time.monotonic()
    assert 'error' in sandbox.run('python', 'import time; time.sleep(25)', {}, {})
    elapsed = time.monotonic() - start
    assert 11 <= elapsed < 16, 'Expected systemd to enforce the service deadline'
    note('tools_ready', timeout_seconds=round(elapsed, 1))


def check_seed(game, seed):
    """Extra offline validation of the exact game reopened from the synthetic store."""
    from game_platform.game_checks import FIRST_WALK_BUDGET_SECONDS
    from game_platform.game_testing import test_server_code

    contract = game.import_package["unit_tests"]
    report = test_server_code(
        game.server_code, rules=game.rules, contract=contract, public_rules_state=game.all_state_public,
        game_schemas={key: contract[key + "_schema"] for key in ("state", "view", "move")},
        regression_seeds=(seed,), build_regressions=[], budget_seconds=24,
        first_walk_budget_seconds=FIRST_WALK_BUDGET_SECONDS, max_walks=1)
    note("seed_check", seed=seed, passed=report.passed, walks=report.walks_completed,
         moves=report.moves_made, states=report.states_visited)
    if not report.passed or report.walks_completed != 1:
        raise AssertionError(f"Seed {seed} did not finish cleanly: {str(report.failures)[:400]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prompt', help="One short, synthetic player request")
    parser.add_argument('--trusted-handoff', action='store_true',
                        help='Simulate the worker handoff for a synthetic trusted manual request')
    parser.add_argument('--check-tools', action='store_true', help='Check sandbox and rendering before authoring')
    parser.add_argument('--single-session', action='store_true',
                        help='Also require a single uninterrupted lead author session')
    parser.add_argument('--store', type=Path, help='Save in a new private .sexp file outside the checkout')
    repair = parser.add_mutually_exclusive_group()
    repair.add_argument('--revise-rules', action='store_true',
                        help='Require a trusted change to the example rules, server, move schema and UI')
    repair.add_argument('--repair-fixture', action='store_true',
                        help='Check a description typo fix on the bundled generic example')
    repair.add_argument('--repair-server-fixture', nargs=2, metavar=('CORRECT', 'BROKEN'),
                        help='Seed one server typo in the synthetic example and require exact restoration')
    parser.add_argument('--verify-seed', type=int, help='Replay a specific random walk after local publication')
    parser.add_argument('--players', type=int, help='Require this supported seat count')
    parser.add_argument('--app', type=Path, default=Path('/opt/game-platform/game_platform/static/app'))
    args = parser.parse_args()
    if args.verify_seed is not None and not 0 <= args.verify_seed < 2**32:
        parser.error("--verify-seed requires an unsigned 32-bit integer")
    if args.revise_rules and not args.trusted_handoff:
        parser.error("--revise-rules needs --trusted-handoff")
    args.revision = args.revise_rules or args.repair_fixture or bool(args.repair_server_fixture)
    if args.store:
        args.store = args.store.absolute()
        if args.store.suffix != '.sexp' or args.store.resolve().is_relative_to(ROOT):
            parser.error("Use a new .sexp file outside the checkout")
    if not os.getuid():
        parser.error("Run as the Codex login owner. Only sandbox management uses sudo.")
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory(prefix='build-once-') as tmp:
        work = Path(tmp)
        args.store = args.store or work/'local.sexp'
        with args.store.open('x') as stream:
            stream.write(PREFIX + '"{}")\n')
        (work/'game_platform').symlink_to(ROOT)
        sys.path.insert(0, tmp)
        os.environ['PYTHONPATH'] = tmp
        os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
        os.chdir(tmp)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            run(work, sock, args)


def run(work, sock, args):
    from game_platform import game_builder as builder, game_builder_codex as cli, game_builder_preview as preview
    from game_platform.api import create_app
    from game_platform.game_catalog import GameCatalog
    from game_platform.game_builder_source import CoreRepository, CoreSnapshot
    from game_platform.report_build import ReportBuild
    from game_platform.scaling_service import ScalablePlatform

    # No production config, database client, webhook, dispatcher or admin password.
    db = reopen(args.store)
    db.seed_game_catalog(GameCatalog({}, {}))
    platform = ScalablePlatform(store=db, computer_move_delay_seconds=0)
    user = platform.create_user(display_name='Local builder')
    port = sock.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'

    def local_only(event, args):
        if event == 'socket.connect' and args[1] != ('127.0.0.1', port):
            raise PermissionError('Only the local fixture listener is available')
    sys.addaudithook(local_only)
    app = create_app(platform, debug_tools=False, automation_port=port)
    server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False, log_config=None,
                                           lifespan='off', ws='none'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(.05)
    if not server.started:
        raise RuntimeError('Loopback server failed to start')
    account = pwd.getpwuid(os.getuid())
    agent = builder.BuildAgent(account.pw_name, origin)
    # Expose the same read-only Git tools, pinning the local tracked tree.
    def git(*args):
        return subprocess.check_output(['git', '-C', str(ROOT), *args], text=True).strip()
    repo = CoreRepository(Path(git('rev-parse','--absolute-git-dir')))
    commit = git('rev-parse','HEAD')
    agent.core_repository = SimpleNamespace(refresh=lambda: CoreSnapshot(repo, commit))

    # Run the same transient system units as production, with no elevation for the web server.
    def privileged(target, *args, **kwargs):
        if target[:2] != ['/usr/bin/systemctl', 'stop']:
            raise ValueError('unexpected management request')
        stats = subprocess.run(
            ['/usr/bin/systemctl', 'show', target[2], '-p', 'MemoryPeak', '-p', 'TasksCurrent'],
            capture_output=True, text=True)
        if not stats.returncode:
            note('sandbox', **dict(line.split('=', 1) for line in stats.stdout.splitlines() if '=' in line))
        return subprocess.run(['sudo', '-n', *target], *args, **kwargs)
    cli.subprocess = SimpleNamespace(**{**vars(subprocess), "run": privileged})
    command = cli.command
    units = []
    creation_units = []
    def isolated(unit, **kwargs):
        units.append(unit)
        if kwargs.get("creation"):
            creation_units.append(unit)
        args_cli = command(unit, **kwargs)
        runtime = next(arg for arg in args_cli if arg.startswith("RuntimeMaxSec="))
        assert runtime == f"RuntimeMaxSec={cli.CREATION_SECONDS + 60 if kwargs.get('creation') else 2700}"
        note('session', unit=unit, creation=bool(kwargs.get("creation")), runtime=runtime,
             paired=bool(kwargs.get("paired_specialist")))
        return ['sudo','-n', *args_cli]
    cli.command = isolated
    models = []
    request = cli.Session.request
    def measured_request(session, identifier, method, params):
        result = request(session, identifier, method, params)
        if method == "thread/start":
            assert params["allowProviderModelFallback"] is False
            assert result["model"] == params["model"] == cli.MODEL
            models.append(result["model"])
            note("model", name=result["model"], fallback=False)
        return result
    cli.Session.request = measured_request
    (work/'static').mkdir()
    (work/'static/app').symlink_to(args.app.resolve(strict=True))
    (work/'game_builder_preview.cjs').write_bytes((ROOT/'game_builder_preview.cjs').read_bytes())
    # The public renderer is bind-mounted as a file for a different dynamic UID.
    (work/'game_builder_preview.cjs').chmod(0o644)
    preview.ROOT = work
    from game_platform import game_builder_sandbox as sandbox
    original_command = sandbox.command
    sandbox.command = lambda: ['sudo', '-n', *original_command()]
    original_preview = preview.preview_command
    preview.preview_command = lambda: ['sudo','-n', *original_preview()]

    def render_process(cmd, **kwargs):
        kwargs['stderr'] = subprocess.PIPE
        try:
            return subprocess.run(cmd, **kwargs)
        except subprocess.CalledProcessError as error:
            note('preview_error', detail=error.stderr.decode(errors='replace')[:600])
            raise
    preview.subprocess = SimpleNamespace(**{**vars(subprocess), 'run': render_process})
    if args.check_tools:
        check_tools(agent, sandbox, cli)

    # Collect bounded operational measurements, never authentication or game packages.
    peak, fraction, previews, events = 0, 0, 0, 0
    compactions = 0
    check = cli.is_compaction
    def usage(method, params):
        nonlocal peak, fraction, compactions
        if method == 'thread/tokenUsage/updated':
            used = params['tokenUsage']
            size = used['last']['totalTokens']
            peak = max(peak, size)
            if limit := used.get('modelContextWindow'):
                fraction = max(fraction, size / limit)
        if method == 'thread/compacted':
            compactions += 1
        return check(method, params)
    cli.is_compaction = usage
    corrections = interruptions = tester_interruptions = 0
    author_indices = []
    deadlines = set()
    specialists = []
    decisions = []
    coverage = set()
    def trace(row, action, **fields):
        nonlocal corrections, interruptions, tester_interruptions
        if action == "author_session":
            assert fields["session"] == len(author_indices) + 1
            author_indices.append(len(units))
        if action == "specialist":
            specialists.append(fields["role"])
        if action == "review_decision":
            decisions.append(fields["approved"])
        if action == "mechanics_passed":
            coverage.add(fields["ui"])
        corrections += action == 'stage_rejected'
        interruptions += action == 'session_interrupted'
        tester_interruptions += action == 'tester_interrupted'
        note(action, peak=peak, **fields)
    builder.trace_build = trace
    from game_platform import ui_authoring
    select_policy = ui_authoring._long_retry_policy
    def measured_policy(*a):
        policy = select_policy(*a)
        note("retry_search", found=policy is not None)
        return policy
    ui_authoring._long_retry_policy = measured_policy
    def render(*a):
        nonlocal previews
        report, images = preview.review_input(*a)
        previews += len(images)
        note('render', frames=len(images))
        return report, images
    builder.review_input = render
    operations = set()
    scenarios = set()
    reviewed = {}
    call = agent.game_api
    def game_api(path, **kwargs):
        nonlocal events
        assert agent.origin == origin
        assert path.startswith('/game-test/') or path == '/games/schema'
        if path == '/game-test/publish':
            assert decisions and decisions[-1] and kwargs['body'] == reviewed
            if not args.revision:
                assert coverage == {False, True}
        if path not in operations:
            note('api', path=path if path.startswith('/game-test/') else 'other')
        try:
            result = call(path, **kwargs)
        except builder.BuildError as exc:
            if path in {'/game-test/submissions', '/game-test/server-check', '/game-test/publish'}:
                note('validation_failed', detail=str(exc)[:600])
            raise
        operations.add(path)
        if path == '/game-test/server-check':
            note('server_check', passed=result['passed'], walks=result.get('walks_completed'),
                 moves=result.get('moves_made'), states=result.get('states_visited'))
            if not result['passed']:
                failures = {k: v.get('details') for k, v in result.get('checks', {}).items() if not v.get('passed')}
                note('server_failure', detail=str(failures)[:600])
        if path == '/game-test/play':
            assert result['status'] != 'published'
            if result.get('suggestion_failure'):
                note('guided_play_stalled', detail=str(result['suggestion_failure'])[:500])
            if result['status'] == 'review':
                if args.revision:
                    stored = db.get_game(original.id)
                    assert stored.description == seeded.description and stored.server_code == seeded.server_code
                else:
                    assert not any(k.startswith('build_once_games/') for k in db.client.docs)
                reviewed.update({k: result[k] for k in ('submission_id', 'inputs_hash')})
                note('awaiting_review', completed=len(result['completed']))
            events += len(kwargs['body'].get('events', []))
            if 'scenario' in result and result['scenario'] not in scenarios:
                scenarios.add(result['scenario'])
                note('scenario', index=result['scenario'], total=result['scenario_count'], events=events)
            if result['status'] == 'restart_required' and kwargs['body'].get('events'):
                note('restart_needed', scenario=result['scenario'], revision=result['revision'],
                     goal=result['goal']['type'], moves=result['move_count'])
        return result
    agent.game_api = game_api
    dynamic_tools = set()
    prepare_candidate = agent.prepare_candidate
    def measured_candidate(arguments, target, platform, **options):
        try:
            return prepare_candidate(arguments, target, platform, **options)
        except builder.BuildError as exc:
            note('candidate_error', fields=sorted(arguments["package"]), detail=str(exc)[:600])
            raise
    agent.prepare_candidate = measured_candidate
    original_respond = agent.respond
    def respond(*a, **options):
        # Catalog selection runs before the creation clock starts. All following
        # sessions, including specialists and resumed leads, share its deadline.
        if author_indices and not args.revision:
            deadline = options["creation_deadline"]
            assert 0 < deadline - time.monotonic() <= cli.CREATION_SECONDS
            deadlines.add(deadline)
        call_tool = options.get('call_tool')
        if call_tool:
            def measured_tool(name, arguments):
                started = time.monotonic()
                result = call_tool(name, arguments)
                if name in {"run_draft_code", "inspect_asset", "simulate_draft", "inspect_draft",
                            "patch_draft", "search_core"}:
                    mode = arguments.get("runtime", arguments.get("format"))
                    note("diagnostic_result", tool=name,
                         mode=mode if mode in ("python", "node", "image", "svg", "pdf") else None,
                         ok=not (isinstance(result, dict) and "error" in result),
                         image=isinstance(result, cli.ToolImage),
                         elapsed_ms=round((time.monotonic()-started)*1000))
                if name in {'test_game_draft', 'test_game', 'make_game_materials'} and 'error' in result:
                    note('tool_diagnostic', name=name, detail=result['error'][:500])
                if name not in dynamic_tools and not (isinstance(result, dict) and 'error' in result):
                    dynamic_tools.add(name)
                    note('tool', name=name)
                return result
            options['call_tool'] = measured_tool
        advance = options.get('advance')
        if advance:
            def measure(raw):
                result = advance(raw)
                if isinstance(result, tuple):
                    if result[0].startswith("The edit is still unpublished"):
                        note('edit_diagnostic', detail=result[0][:600])
                    if result[0].startswith(("Test failure.", "Correct only this failing case")):
                        note('case_diagnostic', detail=result[0][:600])
                    for marker in ('The worker reported: ', 'unable to use your stage output: '):
                        if marker in result[0]:
                            note('correction', detail=result[0].partition(marker)[2][:400])
                return result
            options['advance'] = measure
        raw = original_respond(*a, **options)
        if "findings" in options.get("schema", {}).get("properties", {}):
            verdict = json.loads(raw)
            note("independent_review", area=verdict["repair"], findings=str(verdict["findings"])[:800],
                 approved=verdict.get("approved", False), evidence=len(verdict["evidence"]),
                 invalid_fixtures=verdict.get("invalid_fixtures", []),
                 invalid_paths=verdict.get("invalid_paths", []),
                 wrong_expectations=verdict.get("wrong_expectations", []),
                 additional_tests=verdict["additional_tests"][:500])
        return raw
    agent.respond = respond
    note('local', port=port, commit=commit, store=type(db.client).__name__)
    req = Request(origin+'/bug-reports', data=json.dumps({'text':args.prompt,'build':True}).encode(),
                  headers={'Content-Type':'application/json','X-User-Id':user.id,'X-User-Password':user.password})
    with build_opener(ProxyHandler({})).open(req, timeout=10) as response:
        identifier = json.load(response)['id']
    # Run from an actual file boundary, including the report created by the HTTP request.
    snapshot(args.store, db)
    db = reopen(args.store)
    db.seed_game_catalog(GameCatalog({}, {}))
    platform = ScalablePlatform(store=db, computer_move_delay_seconds=0)
    app.state.platform = platform
    if args.revision:
        from game_platform.agent_import import GameSubmission, publish_new_game, verify_submission
        fixture = GameSubmission.model_validate_json((ROOT / 'examples/agent-game.json').read_text())
        if args.repair_server_fixture:
            correct, broken = args.repair_server_fixture
            if not correct or correct == broken or fixture.server_code.count(correct) != 1:
                raise ValueError('Change one unique server fragment in the example.')
            # Simulate a legacy defect only in the synthetic store. The replacement
            # has to pass the real server, play, review and publication checks.
            seeded = fixture.model_copy(update={'server_code': fixture.server_code.replace(correct, broken)})
            original = publish_new_game(platform, seeded, package=verify_submission(fixture))
        else:
            seeded = fixture if args.revise_rules else fixture.model_copy(update={'description': fixture.description[0] + fixture.description})
            original = publish_new_game(platform, seeded)
        note('seeded_example', players=fixture.allowed_player_counts)
    jobs = ReportBuild(db)
    version = db.get_bug_report(identifier)['updated_at']
    if args.trusted_handoff:
        db.put_user(replace(db.get_user(user.id), trusted_reporter=True))
    assert jobs.poll(identifier, version, delegate_game=args.trusted_handoff,
                     settings=app.state.bug_report_config)['stage'] == 'running'
    job = jobs.claim(identifier)
    assert job.get('delegated_by') == (user.id if args.trusted_handoff else None)
    note('admission', delegated=args.trusted_handoff)
    try:
        builder.run_turn(agent, platform, jobs, job)
        result = jobs.poll(identifier, version)
        note('result', stage=result['stage'], sessions=len(units), peak_tokens=peak,
             interruptions=interruptions, tester_interruptions=tester_interruptions, corrections=corrections,
             compactions=compactions, max_context_percent=round(100*fraction, 2) if fraction else None, previews=previews, play_events=events)
        if result['stage'] != 'ready':
            # Operator-provided test fixtures only. Never run this against a real report.
            if result['stage'] == 'proposal':
                from game_platform.build_policy import proposal_bytes
                note('synthetic_proposal', untrusted=json.loads(proposal_bytes(result['proposal'])))
            note('diagnostic', detail=result.get('message','')[:600])
            raise SystemExit(1)
        snapshot(args.store, db)
        saved = reopen(args.store)
        game = saved.get_game(result['game_id'])
        assert saved.get_bug_report(identifier)['game_id'] == game.id
        assert len([k for k in saved.client.docs if k.startswith('build_once_games/') and k.count('/') == 1]) == 1
        seats = list(game.rules.allowed_player_counts)
        note('published_locally', players=seats, walkthrough=bool(game.import_package.get('walkthrough')))
        assert game.import_package['walkthrough'] and game.import_package['declarative_ui']
        assert {'/game-test/submissions','/game-test/server-check','/game-test/play'} <= operations
        assert 'read_contract' in dynamic_tools, "Agent did not read the authoring contract"
        assert events and peak > 0
        if args.revision:
            assert game.id == original.id and game.name == fixture.name
            assert 'read_current_game' in dynamic_tools
        if args.revise_rules:
            assert game.server_code != fixture.server_code
            assert game.import_package['rules_text'] != fixture.rules
            assert game.import_package['unit_tests']['move_schema'] != fixture.unit_tests['move_schema']
            assert game.import_package['declarative_ui'] != fixture.declarative_ui
        elif args.revision:
            assert game.description == fixture.description
            assert game.server_code == fixture.server_code and game.rules == fixture.game_rules()
            assert game.import_package['unit_tests'] == fixture.unit_tests
            assert game.import_package['declarative_ui'] == fixture.declarative_ui
            for locale, text in fixture.translations.items():
                assert game.import_package['translations'][locale] == text.model_dump()
        else:
            assert previews and coverage == {False, True} and 'tests' in specialists
        assert 1 <= len(author_indices) <= builder.AUTHOR_PLAY_SESSIONS and author_indices[0] == 1
        assert len(set(units)) == len(units) == 1 + len(author_indices) + len(specialists)
        assert creation_units == ([] if args.revision else [units[i] for i in author_indices])
        assert len(deadlines) == (0 if args.revision else 1)
        assert len(models) == len(units)
        assert len(specialists) <= builder.MAX_SPECIALISTS and "review" in specialists
        assert decisions and decisions[-1] and len(decisions) <= builder.MAX_REVIEWS
        assert "/game-test/publish" in operations
        assert args.players is None or args.players in seats
        if args.verify_seed is not None:
            check_seed(game, args.verify_seed)
        resumed = len(author_indices) > 1 or bool(interruptions)
        note('authoring', sessions=len(author_indices), resumed=resumed, interruptions=interruptions)
        if args.single_session:
            assert not resumed, "Expected one uninterrupted author session"
        note('passed', resumed=resumed)
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == '__main__':
    main()
