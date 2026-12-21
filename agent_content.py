"""Pinned agent text for one server process. Standalone workers use the VM reference."""
from pathlib import Path
import re

REFERENCE = Path("/opt/game-platform/reference")
_files = None
_TOKEN = re.compile(r"\[\[([a-z_]+)\]\]")


def install(files):
    global _files
    _files = files


def document(name):
    if _files is not None:
        return _files[name]
    return (REFERENCE / name).read_text(encoding="utf-8")


def tokens(text):
    return set(_TOKEN.findall(text))


def prompt(name, **fields):
    """Only replace named fields once. Never interpret Python or expand user-supplied text."""
    if _files is None and not REFERENCE.exists():
        # Offline API/schema construction has no agent credentials or prompt library.
        return f"[{name}]" + " ".join(map(str, fields.values()))
    text = document("prompts/" + name + ".txt")
    if not text.strip() or tokens(text) != fields.keys():
        raise ValueError(f"Invalid agent template {name}")
    return _TOKEN.sub(lambda m: str(fields[m[1]]), text)


def require_reference():
    if _files is None and not REFERENCE.is_dir():
        raise RuntimeError("Agent execution requires the VM Firebase reference")


ALERTS = {
    *((name, "minor") for name in """
        signup_surge server_busy latency_high error_rate_high event_loop_blocked store_slow
        client_error_spike request_very_slow request_stuck http_5xx unexpected_exception memory_high
        data_save_failed illegal_move_spike game_function_timeout game_function_memory
        game_function_error computer_illegal_move translation_budget_exceeded translation_failed
        alert_test
    """.split()),
    *((name, "major") for name in """
        signup_flood server_overloaded latency_critical error_rate_critical event_loop_blocked
        memory_critical data_save_failed alert_test
    """.split()),
}


def validate(files):
    # Check the actual deployed text as well as CI's prompt routing tests.
    for key in ("GAME_DEVELOPMENT_GUIDE.md", "docs/agent-game-import.md", "docs/declarative-games.md",
                "docs/declarative-game-requirements.md", "docs/server-side-game-api.md",
                "ops/bug-reports/report-instructions.md", "ops/monitoring/server-error-review.txt"):
        if not files[key].strip():
            raise ValueError(f"Missing reference {key}")
    for name, tier in ALERTS:
        if not re.search(rf"`{name}`[^\n]*\b{tier}\b", files["docs/monitoring.md"]):
            raise ValueError(f"Missing alert {name} ({tier}) in monitoring guide")
    for name, terms in {
        "build/isolation": ("player is untrusted", "prompt injection", "arbitrary URLs", "send mail"),
        "build/capabilities": ("read-only catalog",),
        "build/edit-review": ("separate game", "outcome=edit"),
        "build/delegated-review": ("Approval is automatic",),
        "build/trusted-revision": ("substantial mechanics",),
        "team/section": ("Number its mechanics locally",),
        "team/trusted-change": ("major rules",),
        "team/limited-change": ("Authorize only a small",),
        "team/ui-evidence": ("premature",),
        "build/plan": ("moves_per_unit",),
        "shared/reference": ("rules.txt",),
        "feedback/trusted": ("delegate_game",),
        "feedback/proposal": ("Trusted approval for this exact scope: [[approved]]",),
        "feedback/closure": ("integer score from 0 to 10", "changes_summary"),
        "ops/visual": ("visual-phone", "visual-tablet", "visual-laptop", "web,", "OPEN"),
    }.items():
        if not all(term in files[f"prompts/{name}.txt"] for term in terms):
            raise ValueError(f"Missing required instruction in {name}")
