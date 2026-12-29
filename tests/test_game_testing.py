"""Phase 5 of the v2 Game API: random-walk testing of server code.

The tester plays whole matches with a game's own move generators and
reports failures the author can reproduce from a
seed. Publishing is gated on it: a submission whose server code fails is
refused and inserts nothing, and a game update that breaks the code is refused. The
seeds of failing walks are stored on the game and replayed first next
time, as regression seeds.
"""

import pytest
from types import SimpleNamespace

import game_platform.game_testing as game_testing
from game_platform.tests.helpers import run_unrestricted_server_code as _test_server_code
from game_platform.models import GameRules
from game_platform.tests.helpers import Api, TEST_GAME_SCHEMAS

RULES = GameRules(
    allowed_player_counts=(2, 3),
    allows_leave_mid_match=True,
    allows_join_mid_match=True,
)


def run_game_tests(server_code, **kwargs):
    return _test_server_code(
        server_code, game_schemas=TEST_GAME_SCHEMAS, **kwargs
    )


GOOD_GAME = """
const SPLIT = (ctx) => {
  const humans = ctx.players.filter(p => p.kind === "human");
  const share = Math.floor(ctx.pot / humans.length);
  const payouts = {};
  humans.forEach((p, i) => {
    payouts[p.id] = share + (i < ctx.pot - share * humans.length ? 1 : 0);
  });
  return payouts;
};
const game = {
  newMatch(ctx) { return {state: {count: 0}, turn: [ctx.players[0].id]}; },
  applyMove(state, playerId, move, ctx) {
    if (typeof move !== "object" || move === null || move.add !== 1)
      throw new InvalidMove("send {add: 1}");
    const count = state.count + 1;
    const over = count >= 10;
    const ids = ctx.players.map(p => p.id);
    const result = {
      state: {count: count},
      turn: over ? null : [ids[(ids.indexOf(playerId) + 1) % ids.length]],
    };
    if (over) result.payouts = SPLIT(ctx);
    return result;
  },
  computerMove(state, playerId, ctx) { return {add: 1}; },
  randomMove(state, playerId, ctx) { return {add: 1}; },
  viewFor(state, playerId, ctx) { return {count: state.count}; },
  playerJoined(state, playerId, ctx) { return {state: state, turn: [playerId]}; },
  playerLeft(state, playerId, ctx) {
    const rest = ctx.players.filter(p => p.id !== playerId);
    return {state: state, turn: rest.length ? [rest[0].id] : null, payout: 0};
  },
};
"""

CRASH_GAME = GOOD_GAME.replace(
    "const count = state.count + 1;",
    'throw new Error("kaboom");',
)

ILLEGAL_GENERATOR_GAME = GOOD_GAME.replace(
    "computerMove(state, playerId, ctx) { return {add: 1}; },",
    "computerMove(state, playerId, ctx) { return {add: 5}; },",
).replace(
    "randomMove(state, playerId, ctx) { return {add: 1}; },",
    "randomMove(state, playerId, ctx) { return {add: 5}; },",
)

BAD_PAYOUT_GAME = GOOD_GAME.replace(
    "const over = count >= 10;", "const over = count >= 1;"
).replace(
    "if (over) result.payouts = SPLIT(ctx);",
    "if (over) result.payouts = {[playerId]: ctx.pot + 1};",
)

NONDETERMINISTIC_GAME = GOOD_GAME.replace(
    "const count = state.count + 1;",
    "gameCalls += 1;\n    const count = state.count + gameCalls;",
).replace(
    "const game = {",
    "let gameCalls = 0;\nconst game = {",
    1,
)

MULTI_TURN_OPENING_GAME = GOOD_GAME.replace(
    "newMatch(ctx) { return {state: {count: 0}, turn: [ctx.players[0].id]}; },",
    "newMatch(ctx) { return {state: {count: 0}, turn: ctx.players.map(p => p.id)}; },",
)

MULTI_TURN_MOVE_GAME = GOOD_GAME.replace(
    "turn: over ? null : [ids[(ids.indexOf(playerId) + 1) % ids.length]],",
    "turn: over ? null : ids,",
)

# The tester itself.


def test_a_correct_game_passes(monkeypatch):
    # Exercise a fixed number of genuine walks without requiring a particular
    # machine throughput. Only this module's scheduling clock is controlled;
    # QuickJS still enforces its real per-call limits. Deadline handling has
    # dedicated tests below.
    monkeypatch.setattr(game_testing, "time", SimpleNamespace(monotonic=lambda: 0.0))
    report = run_game_tests(
        GOOD_GAME, rules=RULES, run_seed=7, budget_seconds=10.0, max_walks=128
    )
    assert report.passed
    assert report.failures == ()
    assert report.failed_seeds == ()
    assert report.walks_completed == 128
    assert report.moves_made > 0
    assert not report.too_slow


def test_multi_player_turns_pass_the_walks():
    # The singleton-turn rule is scoped to the single-player modes
    # (pass-and-play, against the computer), enforced on the test page
    # and in the server's replay of steps 3–4 — not in the walks, which
    # also serve simultaneous multiplayer games.
    rules = GameRules(
        allowed_player_counts=(2,),
        allows_leave_mid_match=False,
        allows_join_mid_match=False,
    )
    for game in (MULTI_TURN_OPENING_GAME, MULTI_TURN_MOVE_GAME):
        report = run_game_tests(game, rules=rules, run_seed=7)
        assert report.passed, report.failures
        assert report.walks_completed > 0
        assert report.moves_made > 0


def test_a_crashing_apply_move_fails_with_a_usable_report():
    report = run_game_tests(CRASH_GAME, rules=RULES, run_seed=7)
    assert not report.passed
    (failure,) = report.failures
    assert failure.function == "applyMove"
    assert "kaboom" in failure.message
    # The exact arguments of the failing call, so the bug reproduces.
    assert failure.state == {"count": 0}
    assert failure.move == {"add": 1}
    assert failure.player_id is not None
    assert failure.seed in report.failed_seeds
    # Reproduction detail: the ctx, the exact arguments, what the call
    # cost against its limits.
    assert failure.ctx is not None
    assert failure.ctx["players"] and failure.ctx["pot"] >= 0
    assert failure.arguments is not None
    assert failure.arguments[0] == {"count": 0}
    assert failure.duration_ms >= 0
    assert failure.memory_used_bytes > 0
    assert failure.time_limit_seconds == 0.1
    assert failure.memory_limit_bytes == 64 * 1024 * 1024


def test_a_failure_report_names_the_call_cost_and_replays():
    from game_platform.game_testing import format_failure, format_report
    report = run_game_tests(CRASH_GAME, rules=RULES, run_seed=7)
    assert not report.passed
    (failure,) = report.failures
    text = format_failure(failure)
    assert f"seed {failure.seed}" in text
    assert "ctx:" in text and "arguments:" in text
    assert "took" in text and "memory" in text
    assert "last moves" in text or "move" in text
    assert "walks" in format_report(report)


def test_a_generated_move_the_game_itself_rejects_fails():
    report = run_game_tests(ILLEGAL_GENERATOR_GAME, rules=RULES, run_seed=7)
    assert not report.passed
    assert report.failures
    assert all(f.function == "applyMove" for f in report.failures)
    assert all("rejected" in f.message for f in report.failures)


def test_payouts_that_do_not_sum_to_the_pot_fail():
    report = run_game_tests(BAD_PAYOUT_GAME, rules=RULES, run_seed=7)
    assert not report.passed
    assert report.failures
    assert all(f.function == "applyMove" for f in report.failures)
    assert all(
        "payouts" in f.message or "paid tokens" in f.message
        for f in report.failures
    )


def test_a_non_deterministic_game_fails():
    report = run_game_tests(
        NONDETERMINISTIC_GAME,
        rules=GameRules(
            allowed_player_counts=(2,),
            allows_leave_mid_match=False,
            allows_join_mid_match=False,
        ),
        run_seed=7,
    )
    assert not report.passed
    (failure,) = report.failures
    assert failure.function == "applyMove"
    assert "non-deterministic" in failure.message


def test_non_determinism_after_the_first_move_is_detected():
    code = GOOD_GAME.replace(
        "const count = state.count + 1;",
        "const count = state.count + 1 + (state.count >= 2 ? calls++ : 0);",
    ).replace("const game = {", "let calls = 0;\nconst game = {", 1)
    rules = GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False,
                      allows_join_mid_match=False)
    report = run_game_tests(code, rules=rules, run_seed=7)
    assert not report.passed
    assert any(f.function == "applyMove" and "non-deterministic" in f.message
               for f in report.failures)


def test_non_deterministic_views_are_detected():
    code = GOOD_GAME.replace(
        "viewFor(state, playerId, ctx) { return {count: state.count}; },",
        "viewFor(state, playerId, ctx) { return {count: calls++}; },",
    ).replace("const game = {", "let calls = 0;\nconst game = {", 1)
    report = run_game_tests(code, rules=RULES, run_seed=7)
    assert not report.passed
    assert any(f.function == "viewFor" and "non-deterministic" in f.message
               for f in report.failures)


def test_no_walk_completed_within_the_budget_is_reported_too_slow(monkeypatch):
    clock_values = iter((0.0, 0.3))
    monkeypatch.setattr(game_testing.time, "monotonic", lambda: next(clock_values))
    report = run_game_tests(
        GOOD_GAME, rules=RULES, run_seed=7, budget_seconds=0.3
    )
    assert not report.passed
    # Either the budget ran out before any walk finished, or a single move broke
    # the per-call time limit first (which is what happens on a fast machine).
    assert report.too_slow or any("time limit" in f.message for f in report.failures)


@pytest.mark.parametrize("wall,cpu,passed", [(90, 45, True), (119, 60, False), (120, 45, False)])
def test_build_walk_has_separate_cpu_and_elapsed_limits(monkeypatch, wall, cpu, passed):
    elapsed = [0]
    used = [0]
    monkeypatch.setattr(game_testing.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(game_testing.time, "process_time", lambda: used[0])
    original = game_testing._Walk.run

    def delayed(walk, moves):
        elapsed[0], used[0] = wall, cpu
        return original(walk, moves)

    monkeypatch.setattr(game_testing._Walk, "run", delayed)
    report = run_game_tests(GOOD_GAME, rules=RULES, run_seed=7, budget_seconds=8,
                            build_regressions=[], first_walk_budget_seconds=60)
    assert report.passed is passed
    assert report.too_slow is not passed
    assert report.walks_completed == int(passed)


@pytest.mark.parametrize("wall_per_move,cpu_per_move,invalid_saved_move,expected_seeds", [
    (0.5, 0.25, False, [7, 7, 8, 8, 9, 9]),
    (1, 0.25, False, [7, 7, 8, 8]),
    (0.5, 1, False, [7, 7]),
    (0.5, 0.25, True, [7]),
])
def test_build_replays_are_exact_and_bounded_before_fresh_walks(
    monkeypatch, wall_per_move, cpu_per_move, invalid_saved_move, expected_seeds,
):
    clock = SimpleNamespace(wall=0, cpu=0)
    monkeypatch.setattr(game_testing, "time", SimpleNamespace(
        monotonic=lambda: clock.wall, process_time=lambda: clock.cpu,
    ))
    paths = [{"seed": seed, "moves": [{"player_id": "human-1", "move": {"add": 2}}]}
             for seed in (7, 8, 9)]
    code = GOOD_GAME.replace("count >= 10", "count >= 30")
    if invalid_saved_move:
        code = code.replace("return {count: state.count};",
                            "return {count: state.count, legal_moves: [{add: 2}]};")
    else:
        code = code.replace("move.add !== 1", "(move.add !== 1 && move.add !== 2)")

    recorded = []
    original_step = game_testing._Walk._step
    original_run = game_testing._Walk.run

    def step(walk, state, turn):
        clock.wall += wall_per_move
        clock.cpu += cpu_per_move
        return original_step(walk, state, turn)

    def run(walk, max_moves):
        completed = original_run(walk, max_moves)
        recorded.append((walk._seed, walk.actions, walk.move_count))
        return completed

    monkeypatch.setattr(game_testing._Walk, "_step", step)
    monkeypatch.setattr(game_testing._Walk, "run", run)
    rules = GameRules(allowed_player_counts=(2,), allows_leave_mid_match=False, allows_join_mid_match=False)
    report = run_game_tests(code, rules=rules, run_seed=7, public_rules_state=False,
                            budget_seconds=24, first_walk_budget_seconds=60,
                            build_regressions=paths, max_walks=1)
    assert report.walks_completed == 1 and report.moves_made == 30
    assert [seed for seed, _, _ in recorded[:-1]] == expected_seeds
    if invalid_saved_move:
        assert not report.passed
        assert report.failures[0].function == "applyMove"
        assert "offered regression" in report.failures[0].message
    else:
        assert recorded[0][1][0]["move"] == {"add": 2}
        assert recorded[1][1][0]["move"] == {"add": 1}
        if len(expected_seeds) == 6:
            assert report.passed
            assert all(count == 30 for _, _, count in recorded)
        else:
            assert not report.passed
            assert report.failures[0].message == "Repair replay exceeded its time budget"


@pytest.mark.parametrize('first_budget,reported_budget', [(None, 8), (30, 30), (2, 8)])
def test_slow_first_walk_reports_its_effective_allowance(monkeypatch, first_budget, reported_budget):
    now = [0.0]
    monkeypatch.setattr(game_testing.time, 'monotonic', lambda: now[0])

    class Walk:
        def __init__(self, logic, **options):
            self.deadline = options['deadline']
            self.failures = []
            self.move_count = 12
            self.states_seen = {'board'}
            self.terminal_states = set()

        def run(self, max_moves):
            now[0] = self.deadline
            return False

    monkeypatch.setattr(game_testing, '_Walk', Walk)
    report = run_game_tests(GOOD_GAME, rules=RULES, run_seed=7, budget_seconds=8,
                            first_walk_budget_seconds=first_budget)
    assert not report.passed and report.too_slow
    assert report.walks_completed == 0
    assert f'{reported_budget}-second test budget' in report.failures[0].message


@pytest.mark.parametrize('walk_duration,expected_deadlines', [
    (12, [30]), (2, [30, 8, 8, 8]),
])
def test_long_first_walk_allowance_does_not_extend_the_normal_deadline(monkeypatch, walk_duration, expected_deadlines):
    now = [0.0]
    deadlines = []
    monkeypatch.setattr(game_testing.time, 'monotonic', lambda: now[0])

    class Walk:
        def __init__(self, logic, **options):
            deadlines.append(options['deadline'])
            self.failures = []
            self.move_count = 200
            self.states_seen = {'board'}
            self.terminal_states = {'finished'}

        def run(self, max_moves):
            assert max_moves == 1000
            now[0] += walk_duration
            return True

    monkeypatch.setattr(game_testing, '_Walk', Walk)
    report = run_game_tests(GOOD_GAME, rules=RULES, run_seed=7, budget_seconds=8,
                            first_walk_budget_seconds=30)
    assert report.passed and not report.too_slow
    assert deadlines == expected_deadlines
    assert report.walks_completed == len(expected_deadlines)
    assert report.moves_made == len(expected_deadlines) * 200


def test_failed_seeds_are_replayed_first():
    report = run_game_tests(
        CRASH_GAME, rules=RULES, run_seed=7, regression_seeds=(424242,)
    )
    assert not report.passed
    assert report.failed_seeds[0] == 424242
    assert report.failures[0].seed == 424242


# The HTTP endpoint and the publish gate.


def test_updating_a_game_to_broken_server_code_is_refused(api: Api):
    owner = api.new_user("owner")
    game = api.create_game(
        {"name": "Direct", "allowed_player_counts": [2],
         "code": "<div></div>", "server_code": GOOD_GAME},
        owner,
    )
    from game_platform.service import InvalidRequestError
    original = api.platform._store.get_game(game['id'])
    with pytest.raises(InvalidRequestError, match="failed its tests"):
        api.platform.import_agent_game(
             existing_game_id=original.id, name=original.name,
            description=original.description, rules=original.rules,
            code=original.code, server_code=CRASH_GAME,
            game_schemas=original.game_schemas, import_package=original.import_package,
        )
    # The published version is unchanged.
    assert api.ok("GET", f"/games/{game['id']}")["version"] == 1
