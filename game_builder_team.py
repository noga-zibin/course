"""Per-request Build specialists and evidence. Only the host can advance a gate."""
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from threading import Lock

from game_platform.agent_content import prompt as agent_text
from game_platform.agent_import import LOGIC_FIELDS, PRESENTATION_FIELDS
from game_platform import game_builder_mechanics as checks
from game_platform.build_policy import BuildError, CompactedReview, DELEGATED_FIELDS, REVISION_FIELDS, TransientBuildError, verify_revision

MAX_SPECIALISTS = 20
MAX_REVIEWS = 6
MAX_REPAIRS = 10
SPECIALIST_INPUT_BYTES = 400_000
REVIEW_EVIDENCE_BYTES = 320_000
SPECIALIST_SECONDS = 300
TESTER_SECONDS = 420
REVISION_MECHANIC_FIELDS = LOGIC_FIELDS | PRESENTATION_FIELDS | {"all_state_public"}

CASE_INSTRUCTIONS = agent_text("mechanics/cases")
PRIVATE_DECISIONS = agent_text("team/private-decisions")


def record(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


TEXT = {"type": "string"}
CASE = record(mechanic={"type": "integer", "minimum": 1, "maximum": checks.MAX_MECHANICS},
              kind={"type": "string", "enum": ["positive", "negative", "edge"]},
              seed={"type": "integer", "minimum": 0, "maximum": 4294967295},
              players={"type": "integer", "minimum": 1, "maximum": 10}, script=TEXT)
SUITE = record(cases={"type": "array", "items": CASE}, defect=TEXT, missing_evidence=TEXT)
SETUP_PATCH = record(setups={"type": "array", "items": {"type": "integer", "minimum": 1},
                              "minItems": 1, "maxItems": checks.MAX_CASES}, find=TEXT, replace=TEXT)
REPAIR_SETUPS = record(**SUITE["properties"],
                       patches={"type": "array", "items": SETUP_PATCH, "maxItems": checks.MAX_CASES})
FIX_CASE = record(replacement=CASE, defect=TEXT, missing_evidence=TEXT)
PATH_CHECK = record(invalidated={"type": "boolean"}, reason=TEXT)
RULES_AUDIT = record(defect=TEXT)
SERIES_INTENT = record(requested={"type": "boolean"})
EXPECTATION_CHECK = record(stale={"type": "boolean"}, reason=TEXT)
AUDIT_CASE = record(
    decision={"type": "string", "enum": ["current_game_defect", "stale_test", "uncertain"]},
    justification=TEXT,
    replacement=CASE,
)
AUDIT_ASSERTION = record(
    decision=AUDIT_CASE["properties"]["decision"], justification=TEXT,
    edits={"type": "array", "items": record(find=TEXT, replace=TEXT), "maxItems": 8},
)
VERDICT = record(evidence={"type": "array", "items": TEXT},
                 optional_polish={"type": "array", "items": TEXT},
                 findings={"type": "array", "items": TEXT, "description":
                           "Blocking failures only. Cite the violated requirement, observed and expected behavior."},
                 invalid_fixtures={"type": "array", "items": {"type": "integer", "minimum": 1,
                                                               "maximum": checks.MAX_CASES}},
                 wrong_expectations={"type": "array", "items": {"type": "integer", "minimum": 1,
                                                                 "maximum": checks.MAX_CASES}},
                 invalid_paths={"type": "array", "items": {"type": "integer", "minimum": 1,
                                                         "maximum": checks.MAX_CASES}},
                 additional_tests=TEXT,
                 repair={"type": "string", "enum": ["none", "rules", "presentation", "tests"]},
                 approved={"type": "boolean"})
PRECHECK = record(**{k: v for k, v in VERDICT["properties"].items() if k != "approved"},
                  request_play={"type": "boolean", "description":
                                "True to run scenarios when no blockers remain. False requires a repair."})
ADVICE = record(answer=TEXT)
EXPLORE = {"type": "function", "name": "explore_position",
           "description": "Try a case generator on a synthetic seeded match. Return compact JSON observations.",
           "inputSchema": {**record(players={"type": "integer"}, seed={"type": "integer"}, script=TEXT,
                                     start_ply={"type": "integer", "minimum": 0, "maximum": 999},
                                     seeds={"type": "integer", "minimum": 1, "maximum": 32}),
                           "required": ["players", "seed", "script"]}}

REVIEW = agent_text("team/review")

TESTS = agent_text("team/tests")


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def diagnostic(report):
    # Keep the actual failing step ahead of the potentially large history.
    return encode({k: v for k, v in report.items() if k not in ("coverage", "evidence")})[:5000]


def logic_fields(draft):
    return {k: v for k, v in draft.items() if k in
            ("name", "rules", "allowed_player_counts", "all_state_public", "server_code", "unit_tests", "supported_match_kinds")}


def patch_setups(flagged, patches):
    """Expand exact edits only against the reviewer's disqualified fixtures."""
    if not isinstance(patches, list) or len(patches) > checks.MAX_CASES:
        raise ValueError("Supply a list of at most 60 setup patches.")
    edited = {}
    for patch in patches:
        targets, find, replacement = patch["setups"], patch["find"], patch["replace"]
        if (not isinstance(targets, list) or not 1 <= len(targets) <= len(flagged)
                or not isinstance(find, str) or not find or not isinstance(replacement, str)
                or len(replacement.encode()) > 8192):
            raise ValueError("Supply setup indices, exact nonempty find and a bounded replacement.")
        for index in targets:
            if type(index) is not int or not 1 <= index <= len(flagged) or index in edited:
                raise ValueError("Use each 1-based invalid_setups index once at most.")
            case = flagged[index - 1]
            text = case["script"]
            at = text.find(find)
            if at < 0 or text.find(find, at + 1) >= 0:
                raise ValueError(f"Select one unique match in invalid_setups item {index}.")
            edited[index] = {**case, "script": text.replace(find, replacement, 1)}
    return [edited[i] for i in sorted(edited)]


def edit_assertion(case, edits):
    if not isinstance(edits, list) or not 1 <= len(edits) <= 8:
        raise ValueError("Supply 1–8 exact edits of the disputed expectation.")
    text = case["script"]
    for edit in edits:
        find, replace = edit["find"], edit["replace"]
        if not isinstance(find, str) or not find or not isinstance(replace, str):
            raise ValueError("Use a nonempty literal and replacement text.")
        at = text.find(find)
        if at < 0 or text.find(find, at + 1) >= 0:
            raise ValueError("Select exactly one occurrence of the disputed expectation.")
        text = text.replace(find, replace, 1)
        if len(text.encode()) > 8192:
            raise ValueError("The corrected test exceeds 8192 bytes.")
    return {**case, "script": text}


def bind_replay(case, example):
    """Freeze a recorded path in the test so later changes cannot replace its setup."""
    script = case.get("script")
    if not isinstance(script, str) or "replayTo" not in script or "function* replayTo(" in script:
        return case
    for replay in (example or {}).get("replays", []):
        indices = replay.get("move_indices")
        if (replay["seed"] == case.get("seed") and replay["players"] == case.get("players")
                and isinstance(indices, list) and 1 <= len(indices) <= 200
                and all(type(i) is int and 0 <= i < 2**31 for i in indices)):
            helper = """
function* replayTo(end) {
    const path = PATH_INDICES;
    if (end === undefined) end = path.length - 1;
    if (!Number.isInteger(end) || end < 0 || end >= path.length) throw Error("Invalid replay ply");
    let before, move, after = start;
    for (let i = 0; i <= end; i++) {
        before = after;
        move = before.moves?.[path[i]];
        if (move === undefined) throw Error("Missing recorded choice at ply " + i);
        after = yield {move};
    }
    return {before, move, after};
}"""
            return {**case, "script": script + helper.replace("PATH_INDICES", encode(indices))}
    raise ValueError("replayTo needs the exact player count and seed of a replay with move_indices.")


class SuiteFailure(Exception):
    """Keep a test failure distinct from the session's transport errors."""


class EvidenceGap(Exception):
    """A failed test construction does not establish a defect in the draft."""


def _test_groups(count):
    return (count + 7) // 8 if count >= 12 else 1


def changed_artwork(original, proposed):
    """Give the reviewer actual changed assets, even if a replay never showed them."""
    before = original["declarative_ui"].get("assets", {})
    after = proposed["declarative_ui"].get("assets", {})
    images = []

    def evidence(asset):
        if asset is None:
            return None
        # Only inline content from the validated package may become a model input.
        kind, uri = asset["media_type"], asset["uri"]
        prefix = f"data:{kind};base64,"
        if kind not in ("image/png", "image/jpeg", "image/svg+xml") or not uri.startswith(prefix):
            raise ValueError("Changed artwork requires an inline game image.")
        data = base64.b64decode(uri[len(prefix):], validate=True)
        if kind == "image/svg+xml":
            return {"svg": data.decode("utf-8")}
        images.append({"type": "image", "url": uri})
        return {"image_number": len(images)}

    changes = {name: {"before": evidence(before.get(name)), "after": evidence(after.get(name))}
               for name in sorted(before.keys() | after.keys()) if before.get(name) != after.get(name)}
    return changes, images


def practice_impact(original, proposed):
    """Compare the one-based move bindings used by the portal's tutorialSession."""
    def replay(package):
        walk = package.get("walkthrough") or {}
        players = walk.get("player_count") or min(package.get("allowed_player_counts", []), default=None)
        seed = (walk.get("seed", 0), walk.get("vary_seed", False))
        # Narration does not count. Silent moves still establish the practice position.
        moves = [(digest(step["move"]), step.get("text")) for step in walk.get("steps", [])
                 if step.get("move") is not None]
        return players, seed, moves

    def fallback(moves):
        return [n for n, (_, text) in enumerate(moves[:6], 1) if text][:3]

    players, seed, before = replay(original)
    lesson = original.get("interactive_tutorial")
    examples = fallback(before) if lesson is None else lesson.get("examples")
    if not before or not examples:
        return None
    new_players, new_seed, after = replay(proposed)
    first_change = next((n for n, (a, b) in enumerate(zip(before, after), 1) if a[0] != b[0]),
                        min(len(before), len(after)) + 1)
    shared = [n for n in examples if n <= min(len(before), len(after))]
    impact = {
        "original_examples": examples,
        "player_count_changed": players != new_players,
        "seed_changed": seed != new_seed,
        "prior_moves_changed": [n for n in examples if n > first_change],
        "move_changed": [n for n in shared if before[n - 1][0] != after[n - 1][0]],
        "caption_changed": [n for n in shared if before[n - 1][1] != after[n - 1][1]],
        "missing_move": [n for n in examples if n > len(after)],
        "missing_caption": [n for n in examples if n <= len(after) and not after[n - 1][1]],
    }
    if lesson is None:
        impact["candidate_fallback_examples"] = fallback(after)
    return impact


class BuildTeam:
    def __init__(self, respond, isolation, messages, trace, refresh):
        self.respond = respond
        self.isolation = isolation
        self.messages = messages
        self.trace = trace
        self._refresh = refresh
        self._state_lock = Lock()
        self._validation_lock = Lock()
        self.repair_translation = None
        self.shared_reads = {}
        self.compute = None
        self.count = self.reviews = self.repairs = 0
        self.plan = None
        self.cases = []
        self.test_sections = {}
        self.provisional_sources = {}
        self.example = None
        self.rehearsal = None
        self.results = {}
        self.authorized = None
        self.frames = None
        self.revision = None
        self.revision_images = []
        self.rejected = {}
        self.prior_findings = []
        self.caption_evidence = []
        self.repair_request = None
        self.pending_tests = ""
        self.invalid_fixtures = set()
        self.wrong_expectations = {}
        self.invalid_paths = {}
        self.path_baseline = None
        self.declined_dependencies = set()
        self.expectation_checked = False
        self.rules_audited = False
        self.series_requested = None

    def refresh(self):
        with self._state_lock:
            self._refresh()

    def specialist(self, role, instructions, context, schema, *, advance=None, inputs=(), search=False,
                   probe=None, paired_specialist=False):
        prompt = encode(context)
        size = len(prompt.encode())
        allowance = 0
        if role == "review":
            # A long verified suite can produce more evidence than the source
            # and test scripts combined. Send it intact to the same reviewer.
            # The user, candidate and scripts still share the original limit.
            records = context.get("coverage", {}).get("evidence", [])
            evidence_size = len(encode(records).encode()) - len("[]") if records else 0
            allowance = min(evidence_size, REVIEW_EVIDENCE_BYTES)
            self.trace("review_input", input_bytes=size, evidence_bytes=evidence_size)
        if size > SPECIALIST_INPUT_BYTES + allowance:
            raise ValueError("The specialist input is too large. Shorten the source or test scripts.")
        with self._state_lock:
            if self.count >= MAX_SPECIALISTS or (
                    paired_specialist and self.count >= MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews)):
                raise ValueError("The sandboxed specialist limit was reached.")
            self.count += 1
            self.trace("specialist", role=role, number=self.count)
            self._refresh()
        capabilities = agent_text("team/specialist")
        tools = [spec for spec, _ in self.shared_reads.values()]
        if tools:
            capabilities += "You may consult the shared read-only catalog and tracked core/ source where offered. "
        compute = self.compute if role in {"mechanics", "server", "client", "testing"} else None
        computations = 0
        if compute:
            tools.append({"type": "function", "name": "run_draft_code",
                          "description": "Run disposable Python 3 or Node CommonJS on the supplied draft copy. "
                                         "Print up to 64 KiB. No host, network or persistent storage.",
                          "inputSchema": record(runtime={"type": "string", "enum": ["python", "node"]},
                                                source=TEXT)})
            capabilities += agent_text("team/draft-code")
        if probe:
            tools.append(EXPLORE)
            capabilities += "Use explore_position only for the synthetic draft. "
        if search:
            capabilities += "Public web search is enabled."

        def read(name, args):
            nonlocal computations
            if name == "run_draft_code" and compute:
                if computations >= 3 or not isinstance(args, dict) or args.keys() != {"runtime", "source"}:
                    return {"error": "At most three computations with only runtime and source."}
                computations += 1
                fields = dict(context.get("draft", {}))
                if context.get("presentation") is not None:
                    fields["declarative_ui"] = context["presentation"]
                try:
                    self.trace("diagnostic", tool=name, role=role)
                    return compute(args, fields)
                except (TypeError, ValueError, RecursionError):
                    return {"error": "Check diagnostic input and request budget."}
            if name == "explore_position" and probe:
                return probe(name, args)
            if name not in self.shared_reads:
                return {"error": "Unavailable tool."}
            return self.shared_reads[name][1](name, args)

        try:
            raw = self.respond(self.isolation + "\n" + capabilities + "\n" + instructions, prompt,
                               schema=schema, inputs=inputs, security_review=role == "review",
                               tools=tools, call_tool=read if tools else None, web_search=search,
                               effort="high" if role == "review" else "medium",
                               **({"paired_specialist": True} if paired_specialist else {}),
                               advance=advance, timeout_seconds=TESTER_SECONDS if role == "tests" else SPECIALIST_SECONDS)
        except CompactedReview as exc:
            if role != "review" or self.reviews >= MAX_REVIEWS:
                raise ValueError("Could not review the full evidence in a fresh context.") from exc
            self.reviews += 1
            self.trace("review_restarted", round=self.reviews)
            return self.specialist(role, instructions, context, schema, advance=advance, inputs=inputs, search=search)
        self.refresh()
        return json.loads(raw)

    def _translate_group(self, source, language, title, schema, group):
        fields = schema["properties"]
        rows = self.specialist("localization", agent_text("team/translate"), {"source_language": language, "title": title, "locales": group, "text": source},
                               record(**{key: fields[key] for key in group}), paired_specialist=True)
        if not isinstance(rows, dict) or rows.keys() != set(group):
            raise ValueError("Incorrect locale set.")
        return rows

    def _check_retained_ui(self, draft):
        """Find regressions before assigning extra cases to an append-only tester."""
        if not draft.get("declarative_ui") or not self.cases:
            return
        # A reviewer may have rejected a fixture itself. Keep those cases
        # for checklist validation but skip them during this diagnostic.
        retained = [i for i in range(1, len(self.cases) + 1) if i not in self.invalid_fixtures]
        if not retained:
            return
        order = sorted(self.invalid_fixtures) + retained
        first = len(self.invalid_fixtures) + 1
        failure = checks.diagnose_repair(draft, self.plan["mechanics"], [self.cases[i-1] for i in order],
                                         first, ui=True)
        if failure is None:
            return
        index = failure.get("case")
        if type(index) is not int or not first <= index <= len(order):
            raise ValueError("Retained UI check failed. " + diagnostic(failure))
        number = order[index-1]
        self.trace("retained_ui_failed", case=number)
        detail = diagnostic({**failure, "case": number})
        raise ValueError(f"Retained UI case {number} failed. Inspect read_mechanic_case({number}). " + detail)

    def prepare_repair(self, draft, source, language, title, schema, *, batch_key):
        """Run one small translation alongside the required supplemental tests."""
        self.repair_translation = None
        if (not self.pending_tests or not self.cases or self.revision or not any(source.values())
                or len(encode(source).encode()) > 4000
                or self.count + 3 > MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews)):
            return
        self._check_retained_ui(draft)
        # One slot each and one recovery slot. Join before touching the draft.
        self.trace("paired_repair")
        with ThreadPoolExecutor(max_workers=1) as pool:
            translated = pool.submit(self._translate_group, source, language, title, schema, list(schema["properties"]))
            self._write_tests(draft, additions=self.pending_tests, paired=True)
            self.pending_tests = ""
            try:
                rows = translated.result()
            except (BuildError, ValueError):
                self.trace("localization_fallback")
                return
        self.repair_translation = (digest([batch_key, source, language, title, schema]), rows)

    def translate(self, source, language, title, schema, *, batch_key=None):
        """Split long output across two disjoint locale sets, retaining the review reserve."""
        prepared, self.repair_translation = self.repair_translation, None
        if prepared and prepared[0] == digest([batch_key, source, language, title, schema]):
            return prepared[1]
        # A reviewed revision with a complete UI suite has already paid for
        # supplemental evidence. Keep one more tester and every remaining review.
        testers = 1 if self.reviews and True in self.results and not self.pending_tests else 2
        if (len(encode(source).encode()) < 3000
                or self.count + 2 > MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews) - testers):
            return None
        locales = list(schema["properties"])

        def translate_group(group):
            return self._translate_group(source, language, title, schema, group)

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.map(translate_group, [locales[::2], locales[1::2]])
            return {**first, **second}
        except (BuildError, ValueError):
            self.trace("localization_fallback")
            return None

    def consult(self, role, task, draft, *, pending_rules=None):
        if role not in {"research", "mechanics", "server", "client", "testing", "localization"}:
            raise ValueError("Unknown specialist.")
        # Keep room for every outstanding section, a retry and independent review.
        needed = _test_groups(len((self.plan or {}).get("mechanics", []))) - len(self.test_sections)
        if self.count >= MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews) - (0 if self.cases else needed) - 1:
            raise ValueError("Remaining specialist slots reserved for validation.")
        if not isinstance(task, str) or not 1 <= len(task) <= 12000:
            raise ValueError("Supply a focused specialist task of up to 12000 characters.")
        context = {"task": task, "plan": self.plan}
        guidance = PRIVATE_DECISIONS if role in ("server", "mechanics") else ""
        if role != "research":
            context["draft"] = logic_fields(draft)
            if role == "mechanics" and pending_rules is not None:
                context["draft"] = pending_rules
                guidance += agent_text("team/pending-rules")
            if role in ("client", "testing", "localization"):
                context["presentation"] = draft.get("declarative_ui")
        instructions = agent_text("team/role", role=role, guidance=guidance)
        answer = self.specialist(role, instructions, context, ADVICE, search=role == "research")
        return {"answer": answer["answer"][:16000]}

    def lock(self, plan):
        if self.plan is not None:
            raise ValueError("The research checklist is already locked.")
        checks.validate_mechanics(plan["mechanics"])
        self.plan = json.loads(encode(plan))
        self.trace("mechanics_locked", count=len(plan["mechanics"]))

    def check_series_intent(self, scope):
        if scope["format"] != "requested_series":
            return
        if self.series_requested is None:
            result = self.specialist("scope", agent_text("team/series-intent"), {
                "untrusted_conversation": self.messages, "untrusted_scope": scope,
            }, SERIES_INTENT)
            self.series_requested = result.get("requested") is True
            self.trace("series_intent_checked", requested=self.series_requested)
        if not self.series_requested:
            raise ValueError("The requested series has no support in the conversation. "
                             "Use a complete scored unit if it has a genuine result, or explain "
                             "why the rounds cannot be separated.")

    def audit_creation_rules(self, draft):
        """Raise early counterexamples without granting publication authority."""
        if (self.rules_audited or len(self.plan["mechanics"]) < 12 or draft.get("all_state_public")
                or self.count + 2 > MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews)):
            return ""
        self.rules_audited = True
        try:
            result = self.specialist("review", agent_text("team/rules-audit"), {
                "research": self.plan, "rules": logic_fields(draft),
            }, RULES_AUDIT, search=True)
        except (BuildError, ValueError):
            self.trace("early_rules_audit_unavailable")
            return ""
        defect = result["defect"].strip()[:1800]
        self.trace("early_rules_audit", finding=bool(defect))
        if defect:
            self.prior_findings.append({"area": "rules", "issue": defect})
        return defect

    def repair(self):
        with self._state_lock:
            if self.repairs >= MAX_REPAIRS:
                raise ValueError(f"{MAX_REPAIRS} automatic repairs did not resolve the validation errors.")
            self.repairs += 1

    def _initial_tests(self, draft):
        mechanics = self.plan["mechanics"]
        groups = _test_groups(len(mechanics))
        if groups == 1:
            return self._write_tests(draft)
        # Each specialist gets a compact local checklist and the complete rules.
        # Section results are provisional. Only a full rerun can populate results.
        sections = [(i * len(mechanics) // groups, (i+1) * len(mechanics) // groups) for i in range(groups)]
        missing = [(first, end) for first, end in sections if first not in self.test_sections]
        # Overlap model latency only. Join both workers before changing the
        # candidate or advancing the job. Preserve successful siblings on error.
        for offset in range(0, len(missing), 2):
            errors = []
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = {}
                for first, end in missing[offset:offset+2]:
                    self.trace("test_section", first=first + 1, last=end)
                    pending[first] = pool.submit(self._write_tests, draft, section=(first, end, groups))
                for first, future in pending.items():
                    try:
                        self.test_sections[first] = (self.rules_key(draft), future.result())
                    except ValueError as exc:
                        errors.append(str(exc))
            if errors:
                raise ValueError("\n".join(errors))
        combined = []
        for first, _ in sections:
            source, section_cases = self.test_sections[first]
            for case in section_cases:
                combined.append({**case, "mechanic": first + case["mechanic"]})
                self.provisional_sources[len(combined)] = source
        # Keep every accepted test across rule repairs. Always run them against
        # the final source and check the combined case, step and coverage limits.
        self.cases = combined
        self.test_sections.clear()
        self.results.clear()

    def _write_tests(self, draft, *, additions="", previous_gap="", resume=None, section=None, rebuild=None,
                     paired=False):
        attempts = 0
        probes = 0
        failures = {}
        original = previous = self.cases
        plan = self.plan
        completed = None
        max_cases = checks.MAX_CASES
        if section:
            first, end, groups = section
            plan = {**self.plan, "mechanics": self.plan["mechanics"][first:end]}
            max_cases = (checks.MAX_CASES - 12) // groups
        trusted_revision = self.revision and self.revision.get("delegated")
        presentation = draft.get("declarative_ui") if additions or trusted_revision else None
        uncertainties = []
        replacing = []
        if rebuild:
            replacing = [case for i, case in enumerate(original, 1) if i in rebuild]
            previous = [case for i, case in enumerate(original, 1) if i not in rebuild]
        elif additions and self.invalid_fixtures:
            replacing = [case for i, case in enumerate(original, 1) if i in self.invalid_fixtures]
            previous = [case for i, case in enumerate(original, 1) if i not in self.invalid_fixtures]
        suite_schema = REPAIR_SETUPS if not rebuild and len(replacing) > 1 else SUITE
        cases, failed, audited = [], None, False
        if resume:
            # This is work in progress, never evidence. A fresh tester can fix
            # one broken case. The host still reruns every case from scratch.
            previous, cases, failed, audited, uncertainties = resume

        def probe(name, args):
            nonlocal probes
            if name != "explore_position" or probes >= 6:
                return {"error": "No more explorations available. Submit the suite."}
            probes += 1
            self.trace("test_exploration", number=probes)
            self.refresh()
            offset = args.get("start_ply", 0)
            checkpoint = None
            if type(offset) is not int or offset < 0:
                return {"error": "start_ply must be a nonnegative integer."}
            if offset:
                if (not self.rehearsal or not self.example or self.rehearsal[0] != self.rules_key(draft)
                        or args.get("seeds", 1) != 1 or offset >= len(self.rehearsal[1])
                        or args.get("seed") != self.example["seed"] or args.get("players") != self.example["players"]
                        or "replayTo" in str(args.get("script"))):
                    return {"error": "Use a sample_play action number, its seed and player count, without replayTo."}
                turn = self.rehearsal[1][offset]
                checkpoint = {"ctx": turn["ctx"], "result": turn["before"]}
            try:
                bound = bind_replay(args, self.example if args.get("seeds", 1) == 1 else None)
            except ValueError as exc:
                return {"error": str(exc)}
            with self._validation_lock:
                return checks.explore_position(draft, players=args.get("players"), seed=args.get("seed"),
                                               script=bound.get("script"), seeds=args.get("seeds", 1),
                                               checkpoint=checkpoint, ui=bool(presentation))

        def run(raw):
            nonlocal attempts, cases, failed, previous, audited, completed
            self.refresh()
            attempts += 1
            result = json.loads(raw)
            if result["defect"].strip():
                raise SuiteFailure("Mechanics specialist found a rules defect: " + result["defect"][:1400])
            if gap := result.get("missing_evidence", "").strip():
                if not (result.get("cases") or result.get("patches") or (failed and result.get("replacement"))
                        or (audited and previous)):
                    raise EvidenceGap("Missing acceptance evidence: " + gap[:1400])
                # Replay proposed evidence and keep unresolved concerns visible
                # to the fresh reviewer. Never bypass a missing checklist item.
                uncertainties.append(gap[:1400])
            try:
                corrected_case = failed
                if failed is not None:
                    cases[failed - 1] = bind_replay(result["replacement"], self.example)
                    failed = None
                else:
                    if audited and attempts == 1 and not result["cases"]:
                        completed = previous
                        return None
                    patched = patch_setups(replacing, result.get("patches", [])) if suite_schema is REPAIR_SETUPS else []
                    cases = previous + [bind_replay(case, self.example) for case in patched + result["cases"]]
                if len(cases) > max_cases:
                    raise ValueError(f"Use at most {max_cases} cases including retained cases. "
                                     f"Room for {max_cases - len(previous)} new cases.")
                if len(cases) == len(previous) or any(case in previous for case in cases[len(previous):]):
                    raise ValueError("Provide new executable cases.")
                if rebuild:
                    extra = cases[len(previous):]
                    if (len(extra) != len(replacing) or any(case in replacing for case in extra)
                            or len({digest(case) for case in extra}) != len(extra)
                            or any(any(a[key] != b[key] for key in ("mechanic", "players", "seed", "kind"))
                                   for a, b in zip(replacing, extra))):
                        raise ValueError("Replace each invalid path in order, preserving mechanic, players, seed and kind.")
                elif replacing:
                    extra = cases[len(previous):]
                    needed = Counter(case["mechanic"] for case in replacing)
                    supplied = Counter(case["mechanic"] for case in extra if case["kind"] == "edge")
                    if (needed - supplied or any(case in replacing for case in extra)
                            or len({digest(case) for case in extra}) < len(extra)):
                        raise ValueError("Replace each disqualified fixture with a distinct new edge case "
                                         "for the same mechanic. Retain the original test intent.")
                with self._validation_lock:
                    report = None
                    if corrected_case and corrected_case > 4:
                        # On long suites, don't replay the same prefix on every failed edit.
                        # The UI execution also applies and checks each server action.
                        report = checks.diagnose_repair(draft, plan["mechanics"], cases, corrected_case,
                                                        ui=bool(presentation))
                        self.trace("repair_probe", first=corrected_case, failed=report is not None)
                    if report is None:
                        logic_report = report = checks.verify(draft, plan["mechanics"], cases)
                        if report["ok"] and presentation:
                            report = checks.verify(draft, plan["mechanics"], cases, ui=True)
                if report["ok"]:
                    if section and max(report["steps"] - report.get("repeated_steps", 0),
                                       report.get("repeated_steps", 0)) > checks.MAX_STEPS // groups:
                        raise ValueError("Shorten fixture setup or use fewer replay steps in this section.")
                    if not section:
                        self.results.clear()
                        self.results[False] = (digest(logic_fields(draft)), logic_report)
                        if presentation:
                            self.results[True] = (digest({**logic_fields(draft), "declarative_ui": presentation}), report)
                    if not additions and not audited and len(cases) < max_cases:
                        previous, audited, attempts = cases, True, 0
                        return (agent_text("team/audit-suite", remaining=max_cases - len(cases))
                                + encode(report)[:8000], SUITE)
                    completed = cases
                    return None
                detail = diagnostic(report)
                index = report.get("case")
                if type(index) is int and len(previous) < index <= len(cases):
                    failed = index
            except (ValueError, KeyError, TypeError) as exc:
                detail = str(exc)[:1200]
            # A previous correction can uncover a different failing case. Preserve
            # all preceding successes and let the same tester address the new one.
            self.trace("case_rejected", case=failed, attempt=attempts)
            failures[failed] = failures.get(failed, 0) + 1
            if failures[failed] >= 3 or attempts >= 8:
                raise EvidenceGap("Acceptance suite failed: " + detail)
            self.refresh()
            if failed:
                return ("Correct only this failing case or explain a real rules defect. Preserve its intent. "
                        + detail + "\nCase: " + encode(cases[failed - 1]), FIX_CASE)
            return ("Test failure. Correct test mistakes or explain a real rules defect. " + detail, suite_schema)

        instructions = TESTS + "\n" + CASE_INSTRUCTIONS
        context = {"plan": plan, "rules": logic_fields(draft), "sample_play": self.example}
        if self.revision:
            instructions += agent_text("team/revision")
            context.update(player_messages=self.messages, original_rules=self.revision.get("original_rules"),
                           changed_fields=self.revision["changed_fields"], walkthrough=draft.get("walkthrough"))
        if section:
            instructions += agent_text("team/section", count=end - first, max_cases=max_cases,
                                       steps=checks.MAX_STEPS // groups)
        if previous_gap:
            instructions += ("\nAn earlier tester could not complete the suite. Review the untrusted "
                             "diagnostic independently. Try a different path or strategy with the same rules.")
            context["earlier_diagnostic"] = previous_gap
        if presentation:
            context["presentation"] = {k: v for k, v in presentation.items() if k != "assets"}
            instructions += agent_text("team/ui-evidence")
        if additions:
            instructions += agent_text("team/supplemental")
            context.update(existing_cases=previous, review=additions)
            if rebuild:
                instructions += agent_text("team/invalid-paths")
                context["invalid_paths"] = replacing
            elif replacing:
                instructions += agent_text("team/synthetic-setups")
                context["invalid_setups"] = replacing
                if suite_schema is REPAIR_SETUPS:
                    instructions += agent_text("team/setup-patches")
        if audited and not failed:
            instructions += agent_text("team/initial-audit")
            context["existing_cases"] = previous
        if failed:
            instructions += agent_text("team/replacement")
            context.update(failing_case=cases[failed - 1], case_number=failed)
        try:
            self.specialist("tests", instructions, context, FIX_CASE if failed else suite_schema,
                            advance=run, probe=probe, paired_specialist=paired or bool(section))
        except (EvidenceGap, TransientBuildError) as exc:
            if isinstance(exc, TransientBuildError):
                self.trace("tester_interrupted", audited=audited, case=failed)
            if (previous_gap or self.repairs >= MAX_REPAIRS
                    or self.count >= MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews)):
                raise ValueError(str(exc)) from exc
            self.repair()
            progress = (previous, cases, failed, audited, uncertainties) if failed or audited else None
            return self._write_tests(draft, additions=additions, previous_gap=str(exc), resume=progress,
                                     section=section, rebuild=rebuild, paired=paired)
        except SuiteFailure as exc:
            if additions and presentation:
                # A tester can discover missing server data while checking a UI
                # repair. Keep the outstanding cases for the revised candidate.
                self.repair_request = ("rules", str(exc))
            raise ValueError(str(exc)) from exc
        if not completed:
            raise ValueError("No executable acceptance tests were completed.")
        if uncertainties:
            with self._state_lock:
                self.prior_findings.append({"area": "tests", "tester_uncertainties": uncertainties,
                                            "mechanics": plan["mechanics"]})
        if section:
            return completed
        if rebuild:
            self.prior_findings.append({"area": "tests", "invalid_paths": replacing,
                                        "replacements": completed[len(previous):]})
            retained = [i for i in range(1, len(original) + 1) if i not in rebuild]
            self.invalid_fixtures = {i for i, old in enumerate(retained, 1) if old in self.invalid_fixtures}
        else:
            if replacing:
                self.prior_findings.append({"area": "tests", "invalid_setups": replacing,
                                            "replacement_cases_start": len(previous) + 1})
            self.invalid_fixtures.clear()
        self.cases = completed

    def _preflight_paths(self, draft, reason):
        """Check untouched cases before asking a tester to rewrite a set of paths."""
        paths = set(self.invalid_paths)
        if not self.path_baseline or self.revision:
            return paths, reason
        original, case_hash, recorded, _ = self.path_baseline
        if case_hash != digest(self.cases):
            raise ValueError("The reviewed suite changed before the path repair.")
        retained = [i for i in range(1, len(self.cases) + 1) if i not in paths]
        # Keep the full checklist for validation. Diagnostic replay skips only
        # the known invalid prefix and can never supply acceptance evidence.
        order = sorted(paths) + retained
        report = checks.diagnose_repair(draft, self.plan["mechanics"], [self.cases[i-1] for i in order],
                                        len(paths) + 1, ui=False)
        if report is None:
            return paths, reason
        failed = report.get("case")
        if type(failed) is not int or not len(paths) < failed <= len(order):
            raise ValueError("Retained case check failed. " + diagnostic(report))
        number = order[failed - 1]
        failure = {**report, "case": number}
        detail = diagnostic(failure)
        error = f"Retained case {number} failed. Inspect read_mechanic_case({number}). " + detail
        self.trace("retained_case_failed", case=number)
        if number in self.wrong_expectations or self._missed_expectation(draft, failure, number):
            # A disputed assertion can follow a broken path in suite order.
            # Audit it separately, then check the entire retained set again.
            if self._audit_failure(draft, failure, retained=True) is not None:
                return self._preflight_paths(draft, reason)
            raise ValueError(error)
        before = (original.get("unit_tests") or {}).get("move_schema")
        after = (draft.get("unit_tests") or {}).get("move_schema")
        dependency = (case_hash, self.rules_key(draft), digest(after), number)
        if (len(retained) < 2 or number not in recorded
                or number in self.invalid_fixtures or self.reviews + 1 >= MAX_REVIEWS
                or not before or not after or digest(before) == digest(after)
                or dependency in self.declined_dependencies):
            raise ValueError(error)
        # Only an independent, uncompacted reviewer may identify a missed
        # dependency of this schema change. The grant lasts for this replay.
        self.reviews += 1
        decision = self.specialist("review", agent_text("team/retained"), {
            "original": {key: value for key, value in original.items() if key != "hidden_alternative_names"},
            "candidate": {key: value for key, value in draft.items() if key != "hidden_alternative_names"},
            "research": self.plan, "finding": reason, "case": self.cases[number - 1], "failure": detail,
        }, PATH_CHECK)
        explanation = decision.get("reason", "").strip()[:1200]
        if decision.get("invalidated") is not True or not explanation:
            self.declined_dependencies.add(dependency)
            raise ValueError(error + " " + explanation)
        self.prior_findings.append({"area": "tests", "retained_case": number,
                                    "schema_dependency": explanation})
        return paths | {number}, reason + "\n" + explanation

    def _missed_expectation(self, draft, report, index):
        if (not self.path_baseline or self.expectation_checked or index in self.invalid_fixtures
                or self.reviews + 1 >= MAX_REVIEWS
                or self.count + 2 > MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews - 1)):
            return None
        original, case_hash, recorded, finding = self.path_baseline
        trace = recorded.get(index)
        if (case_hash != digest(self.cases) or self.rules_key(original) == self.rules_key(draft)
                or report.get("assertion_failed") is not True
                or not trace or report.get("failed_requests_hash") != trace
                or report.get("accepted_rejection_key")):
            return None
        case = self.cases[index - 1]
        self.expectation_checked = True
        self.reviews += 1
        decision = self.specialist("review", agent_text("team/missed-expectation"), {
            "original": original, "candidate": logic_fields(draft), "research": self.plan,
            "case": case, "finding": finding, "failure": diagnostic(report),
        }, EXPECTATION_CHECK)
        reason = decision["reason"].strip()[:1200]
        if decision["stale"] is not True or not reason:
            return None
        self.trace("missed_expectation_confirmed", case=index)
        authorization = {"case": digest(case), "rules": self.rules_key(original),
                         "trace": trace, "reason": finding + "\n" + reason}
        self.wrong_expectations[index] = authorization
        return authorization

    def _audit_failure(self, draft, report, *, retained=False):
        """Audit stale provisional cases or a specific expectation disputed in review."""
        index = report.get("case")
        if (type(index) is not int or not 1 <= index <= len(self.cases) or self.revision
                or self.count >= MAX_SPECIALISTS - (MAX_REVIEWS - self.reviews)):
            return None
        case = self.cases[index - 1]
        disputed = self.wrong_expectations.get(index)
        rules = self.rules_key(draft)
        if index in self.invalid_paths:
            if any(item["rules"] == rules or item["case"] != digest(self.cases[i - 1])
                   for i, item in self.invalid_paths.items()):
                return None
            self.repair()
            paths, reason = self._preflight_paths(draft, self.invalid_paths[index]["reason"])
            self.trace("audit_invalid_paths", case=index, count=len(paths))
            self._write_tests(draft, additions=reason + "\n" + diagnostic(report), rebuild=paths)
            self.invalid_paths.clear()
            self.wrong_expectations.clear()
            self.path_baseline = None
            return self.results[False][1]
        if not disputed:
            disputed = self._missed_expectation(draft, report, index)
        newly_legal = None
        if disputed:
            if disputed["rules"] == rules or disputed["case"] != digest(case):
                return None
            key = report.get("accepted_rejection_key")
            if key and case["kind"] == "edge" and key in disputed.get("rejection_keys", ()):
                newly_legal = key
                task = agent_text("team/edge-case")
            else:
                task = agent_text("team/disputed")
        elif index in self.provisional_sources and self.provisional_sources[index] != rules:
            task = "Audit one failing provisional case written before another section led to a rules repair."
        else:
            return None
        if self.path_baseline and self.path_baseline[1] != digest(self.cases):
            raise ValueError("The reviewed suite changed before the assertion repair.")
        self.repair()
        assertion_only = bool(disputed and not newly_legal)
        self.trace("audit_rejection" if newly_legal else "audit_expectation" if disputed else "audit_provisional",
                   case=index)

        # A retained case must run before the known broken paths. Its evidence
        # is diagnostic only. _write_tests requires a full replay afterwards.
        replay_index = 1 if retained else index

        def first_case(suite):
            return [suite[index - 1], *suite[:index - 1], *suite[index:]]

        def replay_replacement(result):
            replacement = edit_assertion(case, result["edits"]) if assertion_only else dict(result["replacement"])
            if "events" in case:
                replacement["events"] = case["events"]
            if (not result["justification"].strip() or replacement.get("script") == case["script"]
                    or {**case, "script": replacement.get("script")} != replacement):
                raise ValueError("A case repair must explain the change and preserve case identity.")
            revised = list(self.cases)
            revised[index - 1] = replacement
            checks.validate_cases(self.plan["mechanics"], revised)
            replay = checks.verify(draft, self.plan["mechanics"], first_case(revised) if retained else revised)
            if newly_legal:
                if not any(item.get("case") == replay_index and item.get("target_key") == newly_legal
                           for item in replay.get("evidence", [])):
                    raise ValueError("Replay the identical prefix and exact newly legal action. " + diagnostic(replay))
            elif not disputed and not replay["ok"]:
                # Only a completed case can replace a provisional one. The
                # next failure may belong to a different stale section.
                if not any(item.get("case") == index for item in replay.get("evidence", [])):
                    raise ValueError("Replacement did not pass replay. " + diagnostic(replay))
            return revised, replay

        accepted = None
        attempts = 0

        def correct(raw):
            nonlocal accepted, attempts
            result = json.loads(raw)
            if result.get("decision") != "stale_test":
                return None
            attempts += 1
            try:
                accepted = (result, replay_replacement(result))
            except ValueError as exc:
                self.trace("audit_case_rejected", case=index, attempt=attempts)
                if attempts >= 3:
                    raise
                self.refresh()
                return (agent_text("team/replacement-failure") + str(exc)[:5000], AUDIT_CASE)
            return None

        output = (agent_text("team/stale-test") if assertion_only else
                  "Only for stale_test provide a corrected script in replacement. Otherwise copy the original.")
        result = self.specialist("tests", CASE_INSTRUCTIONS + "\n" + task + "\n" + output + agent_text("team/intent"), {"plan": self.plan, "rules": logic_fields(draft), "original": case,
      "finding": disputed["reason"] if disputed else "", "failure": diagnostic(report)},
                                 AUDIT_ASSERTION if assertion_only else AUDIT_CASE,
                                 advance=None if assertion_only else correct)
        if result.get("decision") != "stale_test":
            problem = ("Independent tester found a rules defect" if result.get("decision") == "current_game_defect"
                       else "Independent tester could not verify the expectation")
            raise ValueError(problem + ": " + result["justification"][:1400])
        revised, replay = accepted[1] if accepted and accepted[0] == result else replay_replacement(result)
        replacement = revised[index - 1]
        comparison = {}
        if assertion_only:
            trace = next((item.get("requests_hash") for item in replay.get("evidence", [])
                          if item.get("case") == replay_index), None)
            if trace != disputed["trace"]:
                # An observation-driven script can take a different path after
                # the rule fix. Require identical requests *within each ruleset*
                # and opposite boolean results on both, including the old bug.
                same = bool(trace and trace == report.get("failed_requests_hash"))
                if same and report.get("assertion_failed") is True and self.path_baseline:
                    original = self.path_baseline[0]
                    reverse = checks.verify(original, self.plan["mechanics"], first_case(revised))
                    if (reverse.get("ok") is False and reverse.get("case") == 1
                            and reverse.get("assertion_failed") is True
                            and reverse.get("failed_requests_hash") == disputed["trace"]):
                        comparison = {"assertion_replay": {
                            "original_requests": disputed["trace"], "repaired_requests": trace}}
                        self.trace("assertion_replay_verified", case=index)
                if not comparison:
                    if trace:
                        self.trace("assertion_path_changed", case=index, matches_failed_attempt=same)
                        detail = ("The original test already generated different requests under the revised rules."
                                  if same else "Check the setup, view queries, actions and gestures.")
                    else:
                        detail = diagnostic(replay)
                    raise ValueError(f"Case {index} must pass on the identical sequence of case requests. " + detail)
        self.prior_findings.append({"area": "tests", "case": index, "original": case, "replacement": replacement,
                                    "justification": result["justification"][:1200], **comparison})
        self.provisional_sources.pop(index, None)
        self.wrong_expectations.pop(index, None)
        self.cases = revised
        if self.path_baseline:
            original, _, recorded, finding = self.path_baseline
            self.path_baseline = (original, digest(revised), recorded, finding)
        self.results.clear()
        return replay

    def validate(self, draft, *, ui=False):
        if not self.plan:
            raise ValueError("Complete the research stage and lock essential mechanics before testing.")
        if not self.cases:
            self._initial_tests(draft)
        # Review may require a specific UI path even after a rule repair.
        # Wait for the revised renderer so the tester can replay the real controls.
        if self.pending_tests and ui:
            self._check_retained_ui(draft)
            self._write_tests(draft, additions=self.pending_tests)
            self.pending_tests = ""
        inputs = logic_fields(draft)
        if ui:
            inputs["declarative_ui"] = draft["declarative_ui"]
        key = digest(inputs)
        if ui not in self.results or self.results[ui][0] != key:
            report = checks.verify(inputs, self.plan["mechanics"], self.cases, ui=ui)
            while not report["ok"] and not ui:
                replay = self._audit_failure(inputs, report)
                if replay is None:
                    break
                report = replay
            if not report["ok"]:
                path_hint = " Use set_mechanic_path for complex gestures." if ui else ""
                if report.get("case"):
                    path_hint += f" Inspect read_mechanic_case({report['case']}) before editing."
                raise ValueError("Mechanic verification failed." + path_hint + " " + diagnostic(report))
            self.provisional_sources.clear()
            self.wrong_expectations.clear()
            self.invalid_paths.clear()
            self.path_baseline = None
            self.results[ui] = (key, report)
        verified = self.results[ui][1]
        self.trace("mechanics_passed", ui=ui, cases=len(self.cases),
                   steps=verified.get("steps", 0), repeated_steps=verified.get("repeated_steps", 0),
                   fixtures=sum("fixture" in item for item in verified.get("evidence", [])
                                if isinstance(item, dict)))
        return self.results[ui][1]

    def set_path(self, case, events):
        if type(case) is not int or not 1 <= case <= len(self.cases):
            raise ValueError("Choose a case from the verified suite.")
        target = self.cases[case - 1]
        if target["kind"] == "negative" or len(encode(events).encode()) > 8192:
            raise ValueError("Use a positive or edge case and at most 8192 bytes of UI events.")
        updated = list(self.cases)
        updated[case - 1] = {**target, "events": events}
        checks.validate_cases(self.plan["mechanics"], updated)
        self.cases = updated
        self.results.pop(True, None)
        return {"case": case, "events": len(events)}

    @staticmethod
    def rules_key(fields):
        return digest([fields.get(k) for k in ("server_code", "allowed_player_counts", "all_state_public", "supported_match_kinds")])

    @staticmethod
    def visual_key(fields):
        # Opening scene requirements depend on the draft's catalog category.
        return digest([fields.get("category"), fields.get("declarative_ui")])

    def check_candidate(self, candidate, draft, call_tool, rehearsed_key, visual_key, preview):
        if rehearsed_key != self.rules_key(candidate):
            result = call_tool("rehearse_game_draft", {})
            if "error" in result:
                raise ValueError(result["error"])
        self.validate(candidate, ui=True)
        if visual_key != self.visual_key(draft) or draft.get("category") != candidate.get("category"):
            raise ValueError("Recreate the walkthrough and preview with make_game_materials for this UI.")
        if not self.frames:
            self.frames = preview()

    def set_revision(self, original, proposed, *, delegated=False):
        def presentation(package):
            return {key: value for key, value in package["declarative_ui"].items() if key != "assets"}

        self.authorized = None
        self.revision = None
        artwork, self.revision_images = changed_artwork(original, proposed)
        self.revision = {"original_hash": digest(original),
                         "spans": verify_revision(original, proposed, delegated=delegated),
                         "changed_artwork": artwork,
                         "original_ui": presentation(original),
                         "original_instructions": original.get("ui_instructions"),
                         "changed_fields": sorted(k for k in proposed if original.get(k) != proposed[k]),
                         "candidate_hash": digest(proposed)}
        if {"walkthrough", "allowed_player_counts"}.intersection(self.revision["changed_fields"]):
            impact = practice_impact(original, proposed)
            if impact:
                self.revision["practice_impact"] = impact
        if delegated:
            self.revision["delegated"] = True
            self.revision["rules_contract"] = {
                k: ({"original": original.get(k), "candidate": proposed.get(k)}
                    if k in self.revision["changed_fields"] else {"unchanged": proposed.get(k)})
                for k in sorted(DELEGATED_FIELDS - REVISION_FIELDS)}
        # Changed translations are already shown in full below. Repeating them
        # can crowd the actual rules comparison out of the fresh review.
        if ("translations" not in self.revision["changed_fields"]
                and {"description", "rules", "ui_instructions"}.intersection(self.revision["changed_fields"])):
            self.revision["localized_text"] = {
                locale: {k: value for k, value in text.items() if k in ("short_description", "game_logic_rules", "game_ui_rules")}
                for locale, text in proposed.get("translations", {}).items()}
        for field in ("server_code", "description", "rules", "translations", "walkthrough", "tutorial", "images"):
            if field in self.revision["changed_fields"]:
                self.revision["original_" + field] = original.get(field)
                if field in ("translations", "tutorial", "images"):
                    self.revision[field] = proposed[field]

    def require_revision_checklist(self):
        if (self.revision.get("delegated") and not self.plan
                and REVISION_MECHANIC_FIELDS.intersection(self.revision["changed_fields"])):
            raise ValueError("Use lock_revision_mechanics to list the intended mechanics before testing this revision.")

    def require_repair(self, candidate):
        key = (digest(candidate), digest(self.cases))
        if key in self.rejected:
            raise ValueError("Repair the rejected candidate before requesting review again. "
                             "Prior finding (untrusted evidence): " + self.rejected[key])
        return key

    def review(self, draft, play, *, revision=False, finish_play=None):
        fingerprint = digest(draft)
        if revision and (not self.revision or self.revision["candidate_hash"] != fingerprint):
            raise ValueError("A revision requires the original package and exact candidate.")
        self.authorized = None
        if self.reviews >= MAX_REVIEWS:
            raise ValueError("Independent review limit reached. No game was published.")
        revision_suite = False
        if revision:
            self.require_revision_checklist()
            revision_suite = self.revision.get("delegated") is True and self.plan is not None
            if revision_suite:
                self.validate(draft)
            report = self.validate(draft, ui=True) if self.plan else {}
        else:
            report = self.validate(draft, ui=True)
        evidence_key = self.require_repair(draft)
        package = {k: draft[k] for k in ("name", "category", "rules", "description", "server_code", "allowed_player_counts",
                                         "all_state_public", "supported_match_kinds", "ui_instructions", "declarative_ui", "walkthrough", "puzzles")
                   if k in draft}
        if isinstance(draft.get("unit_tests"), dict):
            package["move_schema"] = draft["unit_tests"].get("move_schema")
        # The reviewer receives rendered frames. Keep silent moves between captions.
        if package.get("declarative_ui"):
            package["declarative_ui"] = {k: v for k, v in package["declarative_ui"].items() if k != "assets"}
        frames, images = self.frames or ([], [])
        self.reviews += 1
        expected = 1 if revision and not revision_suite else len(self.plan["mechanics"])
        instructions = REVIEW + f" Provide exactly {expected} evidence entries."
        if finish_play:
            instructions += agent_text("team/review-order")
        if revision:
            images = [*self.revision_images, *images]
            delegated = self.revision.get("delegated") is True
            instructions += agent_text("team/compare")
            if delegated:
                instructions += agent_text("team/trusted-change")
            else:
                instructions += agent_text("team/limited-change")
            instructions += agent_text("team/inspect-change")
            if self.revision and "practice_impact" in self.revision:
                instructions += ("\nCheck practice_impact against the requested edit. Each existing example "
                                 "practices the numbered walkthrough move (1-based, skipping narration). "
                                 "Fallback examples use the first three captioned moves among the first six. "
                                 "Verify the replayed position, answer and caption still teach the intended lesson. "
                                 "A deliberate change can be valid.")

        clarified = False
        evidence_round = final_decision = None

        def clean(verdict, flag="approved"):
            return (verdict.get(flag) is True and verdict.get("findings") == []
                    and not verdict.get("invalid_fixtures") and not verdict.get("wrong_expectations")
                    and not verdict.get("invalid_paths")
                    and verdict.get("repair") == "none"
                    and not verdict.get("additional_tests", "").strip()
                    and len(verdict.get("evidence", [])) == expected
                    and all(item.strip() for item in verdict["evidence"]))

        def clarify(raw):
            # Never drop a finding or send a contradictory decision straight
            # back to the author as if it were a presentation defect.
            nonlocal clarified, evidence_round, final_decision
            verdict = json.loads(raw)
            preliminary = finish_play and evidence_round != self.reviews
            flag = "request_play" if preliminary else "approved"
            if (not clarified and not clean(verdict, flag) and
                    (verdict.get(flag) is True or (preliminary and verdict.get("repair") == "none"))):
                clarified = True
                return (agent_text("team/decision", expected=expected) + (" To request scenarios use request_play=true."
                        if preliminary else ""), PRECHECK if preliminary else VERDICT)
            if preliminary and clean(verdict, flag):
                self.trace("review_requested_play", round=self.reviews)
                completed = finish_play()
                if not completed:
                    raise ValueError("Missing completed play scenarios.")
                evidence_round = self.reviews
                clarified = False
                return (agent_text("team/scenarios") + encode(completed), VERDICT)
            if evidence_round == self.reviews:
                final_decision = verdict
            return None

        decision = self.specialist("review", instructions, {
            "player_messages": self.messages, "revision": revision, "comparison": self.revision,
            "research": {k: v for k, v in (self.plan or {}).items() if k not in
                         ("interaction_plan", "visual_direction", "cover_direction")},
            "prior_findings": self.prior_findings, "caption_observations": [] if revision else self.caption_evidence,
            "candidate": package, "cases": self.cases, "coverage": report,
            "completed_scenarios": play.get("completed", []), "frames": frames,
        }, PRECHECK if finish_play else VERDICT, inputs=images, search=not revision, advance=clarify)
        more = decision.get("additional_tests", "").strip()[:2000]
        flagged = decision.get("invalid_fixtures", [])
        approved = clean(decision) and (not finish_play or (
            evidence_round == self.reviews and final_decision == decision))
        self.trace("review_decision", approved=approved, round=self.reviews)
        self.wrong_expectations.clear()
        self.invalid_paths.clear()
        self.path_baseline = None
        self.expectation_checked = False
        if not approved:
            reason = " ".join(decision["findings"])[:3000] or more or "Incomplete evidence for the checklist."
            self.rejected[evidence_key] = reason
            disputed = decision.get("wrong_expectations", [])
            paths = decision.get("invalid_paths", [])
            if not revision and decision["repair"] == "rules" and decision["findings"]:
                traces = {e["case"]: e["requests_hash"] for e in report.get("evidence", [])
                          if e.get("requests_hash")}
                rejection_keys = {e["case"]: e["rejection_keys"] for e in report.get("evidence", [])
                                  if e.get("rejection_keys")}
                if (all(type(i) is int and i in traces and 1 <= i <= len(self.cases) for i in disputed + paths)
                        and not set(disputed).intersection(paths) and len(paths) < len(self.cases)):
                    authorized = {
                        i: {"case": digest(self.cases[i - 1]), "rules": self.rules_key(draft),
                            "trace": traces[i], "reason": reason} for i in disputed + paths}
                    self.wrong_expectations = {i: {**authorized[i], "rejection_keys": rejection_keys.get(i, [])}
                                               for i in disputed}
                    self.invalid_paths = {i: authorized[i] for i in paths}
                    self.path_baseline = (json.loads(encode(logic_fields(draft))), digest(self.cases), traces, reason)
            if flagged and not revision:
                actual = {item["case"] for item in report.get("evidence", []) if "fixture" in item}
                if all(type(i) is int and i in actual for i in flagged):
                    self.invalid_fixtures = set(flagged)
                    more = more or reason
            self.prior_findings.append({"area": decision["repair"], "issue": reason, "tests": more})
            request = reason + (" " + more if more and more != reason else "")
            if decision["repair"] == "tests" and self.reviews < MAX_REVIEWS:
                self.repair()
                if revision and not self.plan:
                    self.lock({"mechanics": ["Verify the requested revision and preserve unaffected play."]})
                try:
                    self._write_tests(draft, additions=request)
                except ValueError as exc:
                    self.pending_tests = request
                    self.repair_request = ("rules", reason + " " + str(exc)[:1400])
                    raise
                return self.review(draft, play, revision=revision, finish_play=finish_play)
            if not revision:
                # The request for a regression often refers to a counterexample
                # in findings. Keep it when testing after a rules or UI repair.
                self.pending_tests = request if more else ""
                self.repair_request = (decision["repair"], reason)
            raise ValueError("Independent review requires a repair. " + reason)
        self.authorized = fingerprint
        if revision_suite:
            return {
                "original_hash": self.revision["original_hash"],
                "mechanics": self.plan["mechanics"],
                "cases": self.cases,
                "server": self.results[False][1],
                "presentation": report,
                "review": decision["evidence"],
            }
