"""Shared contract for the isolated Build runner and the standalone review service."""
import json

# Pin the CLI threshold below both configured models' effective windows. Use
# the latest request's context size, never cumulative billing across requests.
COMPACT_AT = 240_000
STOP_PERCENT = 90
TOO_LONG = "This conversation is too long. Start a new Build conversation to continue."
ONE_GAME = "This conversation already has a game. Start a new conversation for another game."
GENERAL_API = """Work on at most one game in this conversation. Ask for a new conversation
for another game. Never put game-specific code, identifiers, rules or branches into
the shared platform. Keep game content in the game API. Any missing capability must
be a general, documented platform or authoring API usable by future games."""
PROPOSAL_FIELDS = {
    "kind": {"type": "string", "enum": ["bug", "feature"]},
    "major": {"type": "boolean"},
    "summary": {"type": "string"},
}


class ConversationLimit(Exception):
    pass


def check_context(method, params):
    if method == "thread/tokenUsage/updated":
        usage = params["tokenUsage"]
        limit = min(COMPACT_AT, usage.get("modelContextWindow") or COMPACT_AT)
        if 100 * usage["last"]["totalTokens"] >= STOP_PERCENT * limit:
            raise ConversationLimit(TOO_LONG)
    if method == "thread/compacted" or (method in ("item/started", "item/completed")
                                       and params["item"]["type"] == "contextCompaction"):
        raise ConversationLimit(TOO_LONG)


def proposal_bytes(value):
    """Validate twice across the worker boundary. Count the entire on-disk file."""
    if (not isinstance(value, dict) or value.keys() != PROPOSAL_FIELDS.keys()
            or value["kind"] not in ("bug", "feature") or type(value["major"]) is not bool
            or not isinstance(value["summary"], str) or not value["summary"].strip()
            or not value["summary"].isprintable()):
        raise ValueError("Expected bug or feature, a major flag and one plain-text summary.")
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > 1024:
        raise ValueError("Shorten the proposal to fit 1024 UTF-8 bytes including metadata.")
    return data
