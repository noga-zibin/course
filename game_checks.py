"""Named verification checks run on every game import: extend CHECKS without
changing the import endpoint. (Formerly builder_checks; the AI generation and
review prompts that used to live here are gone with the Builder.)"""
from game_platform.game_contract import probe_leaving, probe_move_agreement, verify_examples
from game_platform.game_testing import test_server_code


FIRST_WALK_BUDGET_SECONDS = 60


def examples(code, server, spec, rules):
    results = verify_examples(server, spec['tests'], public_rules_state=spec.get('public_rules_state', False))
    return {'passed': all(item['passed'] for item in results), 'details': results}


def settlement_probes(code, server, spec, rules):
    try:
        failures = probe_leaving(server, spec['tests'],
                                 allowed_player_counts=rules.allowed_player_counts,
                                 allows_leave_mid_match=rules.allows_leave_mid_match,
                                 supported_match_kinds=getattr(rules, 'supported_match_kinds', None))
    except Exception as exc:  # a probe crash is a failed check, never a crashed build
        failures = [f'settlement probes could not run: {exc}']
    return {'passed': not failures, 'details': failures}


def move_agreement(code, server, spec, rules):
    try:
        failures = probe_move_agreement(server, spec['tests'])
    except Exception as exc:  # a probe crash is a failed check, never a crashed build
        failures = [f'move agreement probes could not run: {exc}']
    return {'passed': not failures, 'details': failures}


def localization(code, server, spec, rules):
    from game_platform.declarative_ui import embedded_spec, localization_errors
    declarative = embedded_spec(code)
    errors = (localization_errors(declarative, server) if declarative is not None
              else ['A declarative UI package is required'])
    return {'passed': not errors, 'details': errors}


def random_walks(code, server, spec, rules):
    from game_platform.game_testing import format_report
    test_schemas = spec['tests']
    game_schemas = {
        'state': test_schemas['state_schema'],
        'move': test_schemas['move_schema'],
        'view': test_schemas['view_schema'],
    }
    report = test_server_code(
        server,
        game_schemas=game_schemas,
        rules=rules,
        contract=test_schemas,
        public_rules_state=spec.get('public_rules_state', False),
        build_regressions=spec.get('build_regressions'),
        # Keep ordinary verification at 8s. A long first complete board game
        # may use the same bounded allowance as the authoring server check. Further
        # walks retain the 8s deadline and all existing failure assertions.
        budget_seconds=8,
        first_walk_budget_seconds=FIRST_WALK_BUDGET_SECONDS,
        max_walks=1000,
    )
    return {'passed': report.passed, 'details': format_report(report)}


CHECKS = (('approved_examples', examples), ('settlement_probes', settlement_probes), ('move_agreement', move_agreement), ('localization', localization), ('random_walks', random_walks))


def run_checks(code, server, spec, rules, progress=lambda name: None, *, skip=()):
    results = {}
    for name, check in CHECKS:
        if name in skip: continue
        progress(name)
        results[name] = check(code, server, spec, rules)
    return results
