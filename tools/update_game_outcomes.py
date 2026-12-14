"""Prepare and publish the versioned catalog's rules-reported match outcomes.

Each entry names the exact public source reviewed for this change. Run 'check'
on CI to exercise the candidate rules before publishing its server_code PATCH.
Browser chaos audits are an optional development check.
"""

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MARKER = "// Report the game's outcome independently of its token settlement."

# Each expression selects winning players from the game's terminal rules state.
# Passing several leaders to tied() reports a competitive tie. Calling win()
# directly supports team or cooperative victories.
RULES = {
    "winner": "return single(state.winner);",
    "solo-winner": "return roster.length === 1 && state.winner === 1 ? {kind: 'loss'} : single(state.winner);",
    "solo-leaders": "return roster.length === 1 && state.winners.length === 1 && state.winners[0] === 1 ? {kind: 'loss'} : tied(state.winners);",
    "tied-leaders": "return tied(state.winners);",
    "team-winners": "return win(state.winners);",
    "alternating-team": "return team(state.winnerTeam);",
    "alternating-team-winner": "return team(state.winner == null ? null : state.winner % 2);",
    "winners-function": "return tied(winnersOf(state));",
    "battleship": "return single(state.winnerIdx);",
    "beacon": "return state.result === 'caught' ? win(roster.map(p => p.id)) : {kind: 'loss'};",
    "blackjack": "return tied(leaders(state.chips, Math.max));",
    "bulls-and-cows": "return state.winner === -1 && roster.length === 1 ? {kind: 'loss'} : single(state.winner);",
    "casino-war": "return single(state.playerWins === state.dealerWins ? null : state.playerWins > state.dealerWins ? 0 : 1);",
    "clue": "return state.winKind === 'rounds' ? tied(state.winners) : win(state.winners);",
    "codenames": "return win(roster.flatMap((_, i) => teamOf(i, roster.length) === state.winner ? [i] : []));",
    "elder-sign": "return state.result === 'won' ? win(roster.map(p => p.id)) : {kind: 'loss'};",
    "finished": "return {kind: 'finished'};",
    "hearts": "return tied(leaders(state.taken, Math.min));",
    "landlord": "return win(roster.flatMap((_, i) => (i === state.landlord) === (state.winner === state.landlord) ? [i] : []));",
    "nine-stars": "return single(game.winnerOf(state.cells));",
    "old-maid": "return state.loser == null ? {kind: 'finished'} : win(roster.flatMap((_, i) => i !== state.loser ? [i] : []));",
    "pedro": "return state.winners.length === roster.length ? {kind: 'draw'} : win(state.winners);",
    "rummy": "return single(state.matchWinner);",
    "spades": "return tied(leaders(state.tricksWon, Math.max));",
    "spirit-island": "return totalInvaders(state) === 0 ? win(roster.map(p => p.id)) : {kind: 'loss'};",
    "texas-42": "return win(roster.filter(p => teamOf(ctx, p.id) === teamOf(ctx, state.winner)).map(p => p.id));",
    "the-crew": "return state.success ? win(roster.map(p => p.id)) : {kind: 'loss'};",
    "ticket-to-ride": "return tied(winnersOfScores(finalScores(state)));",
}

HELPERS = {
    "win": """    const win = winners => {
      const ids = winners.map(winner => {
        const player = Number.isInteger(winner) ? roster[winner] : roster.find(p => p.id === winner);
        if (!player) throw new Error('Match winner must be a roster player');
        return player.id;
      });
      return ids.length ? {kind: 'win', winner_ids: ids} : {kind: 'draw'};
    };""",
    "single": """    const single = winner => winner == null || winner === -1 || winner === 'draw'
      ? {kind: 'draw'} : win([winner]);""",
    "tied": """    const tied = winners => winners.length === 1 ? win(winners) : {kind: 'draw'};""",
    "team": """    const team = winner => winner == null ? {kind: 'draw'}
      : win(roster.flatMap((_, i) => i % 2 === winner ? [i] : []));""",
    "leaders": """    const leaders = (scores, best) => {
      const target = best(...scores);
      return scores.flatMap((score, i) => score === target ? [i] : []);
    };""",
}

class RequestError(ValueError):
    def __init__(self, status, detail):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


def report_outcome(code, recipe):
    rule = RULES[recipe]
    required = [name for name in HELPERS if f"{name}(" in rule]
    if any(name in required for name in ("single", "tied", "team")) and "win" not in required:
        required.insert(0, "win")
    helpers = "\n".join(HELPERS[name] for name in required)
    roster = "    const roster = ctx.players;\n" if helpers else ""
    return code.rstrip() + f"""

{MARKER}
{{
  function matchOutcomeFromRules(state, ctx) {{
{roster}{helpers + chr(10) if helpers else ''}    {rule}
  }}
  const applyMove = game.applyMove;
  game.applyMove = function (state, playerId, move, ctx) {{
    const result = applyMove.call(this, state, playerId, move, ctx);
    if (result.turn !== null || result.outcome !== undefined) return result;
    return {{ ...result, outcome: matchOutcomeFromRules(result.state, ctx) }};
  }};
}}
"""


def request(base, path, method="GET", body=None):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    query = Request(base + path, method=method, headers=headers,
                    data=json.dumps(body).encode() if body is not None else None)
    try:
        with urlopen(query, timeout=180) as response:
            return json.load(response)
    except HTTPError as error:
        # Keep credentials out of messages, including validation details.
        detail = json.load(error).get("detail")
        credential = body.get("game_addition_request_id_and_secret") if body else None
        if isinstance(detail, str) and credential:
            detail = detail.replace(credential, "[credential]")
        if not isinstance(detail, str):
            detail = "Request rejected"
        raise RequestError(error.code, detail) from None


def candidate(base, entry):
    path = f"/games/{entry['id']}"
    game = request(base, path + f"/versions/{entry['version']}")
    digest = hashlib.sha256(game["server_code"].encode()).hexdigest()
    if digest != entry["sha256"]:
        raise ValueError("pinned game source changed")
    code = game["server_code"]
    return game, code if MARKER in code else report_outcome(code, entry["recipe"])


def release(base, entry, *, credential):
    game, code = candidate(base, entry)
    path = f"/games/{entry['id']}"
    current = request(base, path)
    if current["server_code"] == code:
        return {"state": "published", "version": current["version"]}
    if current["server_code"] != game["server_code"]:
        raise ValueError(f"current version {current['version']} has different server rules; review its source before updating")
    body = {"game_addition_request_id_and_secret": credential, "server_code": code}
    reply = request(base, path, "PATCH", body)
    if reply["id"] != entry["id"] or reply["server_code"] != code:
        raise ValueError("published source did not match the candidate")
    return {"state": "published", "version": reply["version"]}


def release_summary(result):
    state = result["state"]
    return f"published v{result['version']}" if state == "published" else state


def publish_approved(base, entry, credential):
    try:
        return release(base, entry, credential=credential)
    except RequestError as error:
        # Retry once against current metadata. release() still rejects a
        # changed rules source rather than overwriting a concurrent rules edit.
        if error.status != 409:
            raise
        return release(base, entry, credential=credential)


def rollout(base, entries, credential):
    failed = 0
    for entry in entries:
        try:
            result = publish_approved(base, entry, credential)
            print(f"{entry['name']}: {release_summary(result)}", flush=True)
        except (OSError, ValueError) as error:
            failed += 1
            print(f"{entry['name']}: {error}", flush=True)
    return int(failed > 0)


def check(base, entry):
    from game_platform.game_testing import test_server_code
    from game_platform.models import GameRules

    game, code = candidate(base, entry)

    def observe(function, args, result):
        if function == "applyMove" and result["turn"] is None and "outcome" not in result:
            raise ValueError("terminal move did not report an outcome")

    report = test_server_code(
        code, game_schemas=game["game_schemas"], game_id=game["id"],
        rules=GameRules(allowed_player_counts=tuple(game["allowed_player_counts"]),
                        allows_join_mid_match=False, allows_leave_mid_match=False),
        # Slow catalog games such as Go 19×19 need time to reach an outcome
        # on a shared runner. Further walks still use the ordinary budget.
        max_walks=6, max_moves_per_walk=1100, budget_seconds=12, first_walk_budget_seconds=60, run_seed=271828,
        sample_observer=observe,
    )
    if not report.passed:
        raise ValueError("; ".join(f"{failure.function}: {failure.message}" for failure in report.failures))
    if not report.terminal_states:
        raise ValueError("validation walks did not reach a finished state")
    return f"{report.walks_completed} walks, {report.terminal_states} finished states"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "publish", "rollout"))
    parser.add_argument("--base-url", default="https://buildplay.fun")
    parser.add_argument("--catalog", type=Path, required=True, help="Reviewed versioned game manifest")
    parser.add_argument("--secret-file", type=Path)
    parser.add_argument("--game", action="append", help="Only process the named game or ID")
    parser.add_argument("--shard", default=0, type=int)
    parser.add_argument("--shards", default=1, type=int)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error("shard must be between zero and shards minus one")
    # The walk report captures failures. Per-call schema metrics would log
    # thousands of intentional rejection probes and obscure that summary.
    logging.getLogger("game_platform.game_input_metrics").setLevel(logging.ERROR)
    credential = None
    if args.mode != "check":
        if args.secret_file is None:
            parser.error("publication modes require --secret-file")
        credential = json.loads(args.secret_file.read_text()).get("master_password")
        if not credential:
            parser.error("secret file must contain a nonempty master_password")
    catalog = json.loads(args.catalog.read_text())
    entries = [e for e in catalog if not args.game or e["name"] in args.game or e["id"] in args.game]
    if not entries:
        parser.error("no games matched")
    entries = entries[args.shard::args.shards]
    if args.mode == "rollout":
        return rollout(args.base_url, entries, credential)
    failed = 0
    for entry in entries:
        try:
            result = (check(args.base_url, entry) if args.mode == "check"
                      else release_summary(release(args.base_url, entry, credential=credential)))
        except (OSError, ValueError) as error:
            failed += 1
            result = str(error)
        print(f"{entry['name']}: {result}", flush=True)
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
