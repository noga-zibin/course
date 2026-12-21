# Executable Build acceptance cases

The Build host locks an ordered checklist of 1–30 essential mechanics during planning. A separate specialist writes small deterministic tests against the game package. The mechanic names, tests and run evidence belong to the build. Keep them out of shared game logic, catalogs and source control.

For new games the research plan includes a `match_scope` with the scoring
boundary and the calculation in `format_and_estimate`. A standalone game
has one unit. Multiple units require an explicit series request or rounds
that need each other for a meaningful result. The host multiplies
`moves_per_unit` across all seats by `units_per_match`. Both must be positive
integers. If the product exceeds 1,000, the author has to revise the plan before
the checklist can lock. The estimate helps catch overlong series early.
Rehearsal, server walks and review still check the actual game. Follow the
[match format guidance](../GAME_DEVELOPMENT_GUIDE.md) and keep the requested
decisions and scoring intact.

The move budget applies to the validation walks. It does not require proving a
bound on every possible human game. If the author proposes a platform dependency
after planning and before saving a new draft, the host requests one isolated
contract check within the existing specialist budget. The author verifies the
advice and can submit a confirmed dependency for independent platform review.
This check does not apply to bug reports or to revisions of an existing game.

For longer rules, write separate paragraphs for setup, choices, scoring and
other topics. During creation the host reuses translations within the same
request for paragraphs with the same source, language and position. It keeps
translated entries separate in memory and rejoins them for the normal game
package. After a rules or interface repair, a requested regression check
includes the reviewer's original finding. Recreate the condition that exposed
the defect and show why the old behavior would fail the check.

## Case format

For a private case or probe, copy the current synthetic state and swap
only information the viewer cannot know. Preserve who owns each resource,
applicable counts and public history. Explain why the alternate is possible.
`yield {view_for:seat, same_view_with:alternate}` checks the alternate state
schema and compares both complete projections at the same ply and seed,
including offered moves. It costs two steps. The report names the changed
state fields in `same_view_checked`. Only the original state continues in
play. Exercise the actual decision and its consequence separately. Consider
whether public events, private inspection or mixing changed what was known.

The suite contains 3–60 cases. Every checklist entry needs at least one successful positive or edge case. The suite must include all three kinds.

| Field | Meaning |
| --- | --- |
| `mechanic` | One-based index into the locked checklist |
| `kind` | `positive` for a normal action, `edge` for a boundary condition, `negative` for a forbidden action |
| `players` | An integer supported by the draft |
| `seed` | An unsigned 32-bit integer for the initial deal |
| `script` | A JavaScript generator body, up to 8,192 UTF-8 bytes |

The host creates a new match for each case. The generator receives a JSON copy of the initial observation as `start`. Each `yield` sends one request to the host and receives another observation. The host executes the actual game rules using a separate VM. Assigning values to an observation cannot change the host's position.

An observation contains the synthetic rules `state`, `players` roster, `turn` (array of player IDs or null), the first acting `player` ID, zero-based `seat`, projected `view`, `moves` (the view's legal move list if present), `ply` (accepted move count), and `outcome`. For a public game the view is the rules state. A game can derive its move list in the UI, in which case supply the desired move directly. At a terminal position there is no active player.

A test can request a move using `yield {move: action}` or use `yield {bot: 'randomMove'}` or `yield {bot: 'computerMove'}` for setup. The host uses the initial seed plus the one-based action number, modulo 2³², for selection and execution. Prefer short paths. The host limits each match to 1,000 moves and the suite to 2,000 steps plus up to 2,000 repeated plain moves.

Repeated moves must share a seed, player count and the full sequence of requests
and actions from the opening through that move. Synthetic fixture paths, view
queries, rejection checks, explicit UI gestures and exploratory probes receive
no extra allowance. Every case runs again, including all repeated moves.
The verifier keeps only a set of fingerprints for accounting. The `steps`
total includes `repeated_steps`. CPU, memory and elapsed time limits still apply.

For example, the offline starter can test that the player taking the center gains that square and passes the turn.

```js
const after = yield {move: {cell: 4}};
return after.state.board[4] === start.seat && after.seat !== start.seat;
```

An edge case can check the outcome on the first possible winning turn.

```js
let r = start;
for (const cell of [0, 3, 1, 4, 2]) r = yield {move: {cell}};
return r.turn === null && r.outcome.winner_ids.includes(start.player);
```

A negative case must end with `yield {reject: action}`. A schema error, timeout or unrelated exception fails the test. The game itself must reject the action with `InvalidMove`. For an out-of-turn test, include the zero-based seat in the rejection request. A successful rejection returns the unchanged observation.

```js
const before = yield {move: {cell: 4}};
const after = yield {reject: {cell: 4}};
return after.ply === before.ply && after.state.board[4] === start.seat;
```

## Controlled boundary tests

An edge case can start with a single synthetic position. The tester copies the initial state, arranges the preconditions for a rare decision and supplies a short explanation. The first request has the form `yield {fixture:{state,seat,ply,reason}}`. The host checks the state schema, roster index, move count and reason. It constructs the turn from the roster and obtains the actual player view. An offered move must pass the real rules and UI replay. The test must check the consequence of that action.

For ordered histories, prefer an earlier fixture and a short sequence of legal moves.
When constructing a position directly, derive the actor, move count, sequence IDs
and placements from the same timeline. Check when each owner could have acted.
Explain the order in the fixture rationale before reusing the setup.

The reviewer receives the test, the fixture label, setup excerpt and rationale. Review conservation, plausible turn order, legal choices and the independence of the assertion. A schema alone cannot establish that a position is possible. Report this evidence as a check of a transition under stated assumptions. Only forward play from an opening demonstrates reachability. Fixtures cannot replace normal positive cases, illegal-move rejection, walkthroughs, random play or guided scenarios. They stay in the isolated test subprocess and never change a match or the game package.

## UI verification and repairs

The host checks each local navigation step against the current scene. Off-turn,
spectator and finished views can use only enabled `local_only` controls. Use
these controls for paging and inspection that must remain available to viewers.
Even on turn, a local-only event cannot submit a move in either automatic path
search or explicit replay.

Positive and edge tests must finish with an explicit move and return boolean true. The host repeats the suite on the presentation candidate and exercises the final move through the acting player's real UI. It searches offered events for a path that emits the exact move, then replays the path. For complex interactions any submitted move can include `events`, an array of 1–32 UI events. The UI pass replays each explicit path from its own position, even during setup. A manual fixture choice outside a list of suggestions needs such a path and must pass the actual server rules. A separate case-level path is also checked for the final move.

A failed case reports its index, mechanic, seed, move count and a bounded excerpt of the simulated position. A failed UI search also includes a sample of offered events. Keep this evidence inside the isolated Build process. A successful run records counts and the tested move and UI path for each case. A reviewer checks whether that evidence actually supports the requirement. Passing a test alone cannot establish that its assertion is meaningful or that every variation works.

The verifier runs in a subprocess with a 70-second wall deadline, CPU and address-space limits. Each generator has a separate 32 MiB QuickJS heap, 256 KiB stack and 100 ms per invocation. It has no host callbacks, game functions, clock or independent random source. Rules and UI calls retain their usual VM budgets.

## Reproducing a decision

The tester receives compact examples from the three rehearsal seeds. Each example identifies the player count, selector, opening move, a few key actions indexed from zero and the result. To reach a late decision, replay the recorded opening, advance with the same selector up to that action, then explicitly play it. Derive expected changes from the prior position and the rules. Comparing two fields computed from the same returned value cannot establish correctness.

When the example includes move indices, start the case or single-seed probe with `const {before, move, after} = yield* replayTo(n)`. Use the same player count and seed. The helper plays through zero-based action `n` inclusive, or the last action if omitted. The worker saves the original choice indices in the test. Every move still goes through the game and counts against the action budget. The test must independently check the result.

If a case fails while the tester is writing the suite, the host requests a correction for that specific case. The tester can instead report a rules defect to the author. Once accepted, the suite stays in place. A reviewer can request additional tests.
If a reviewer identifies an invalid synthetic setup, the host checks the case
number against its own execution records. Only a confirmed fixture can be
replaced. Each replacement requires a distinct new edge case for the same
mechanic. The tester sees the original intent and the reviewer verifies it
again. Array sums beside bounded state excerpts help both agents check counts.
Ordinary opening and rejection tests cannot be removed. Before rebuilding paths
identified in review, the host replays the retained cases. For a new game, if
a required change to the move schema also breaks one of those cases, a fresh
reviewer must verify the specific dependency against both versions. Only the
failed, previously recorded path can be added to this repair. At least one
case must remain untouched. Replacements preserve the mechanic, kind, roster
size and seed. The final reviewer sees the originals and replacements.
The combined suite must pass rules and UI verification and receive independent
approval. A change in the candidate or the evidence invalidates the previous
review decision.

The host starts at most twenty specialists per authoring request. It reserves room for tests, additional evidence and up to six independent reviews. Optional specialists provide research, mechanics, rules, presentation, testing or translation help. They work serially, have no publishing tools or delegation rights and get at most five minutes each within the overall request deadline.
Each acceptance tester has up to seven minutes for its suite and audit.
During review of pending private rules, a consulted mechanics specialist
can examine the structured rule fields before the host assembles the game.
It can check visibility and forced transitions on a disposable copy. It has
no publication authority. The independent review still runs on the completed candidate.
Testers can apply a common literal correction to multiple setups flagged by the
reviewer. The reviewer receives the originals. For a disputed expectation the
host accepts only exact edits with the same recorded requests. One exception
applies when a reviewer disputes a rejected edge action and the host sees that
the repaired rules now accept it. The prior rejection, the failed replay and
the new final move must match on all preceding requests, actor, move number
and action. An independent tester checks the effect. The UI must play the move
and the final reviewer compares the original and replacement cases. Existing
game revisions cannot use this exception. A late test repair
can be checked from the failing case onward to diagnose the next error.
Only a successful complete replay supplies acceptance evidence.
For 12 or more mechanics, up to two isolated testers can draft separate sections
concurrently within one specialist resource allowance. The host serializes rule
execution and then runs the combined suite. Before its first successful combined
pass, a case from an older version of the rules may need a correction. A fresh
tester must justify any script change and preserve the seed, player count, case
kind and mechanic. The host keeps the original until the replacement itself
passes replay. The same tester can correct a failed replacement twice within
its existing deadline. If a later case fails, the host checks that the replay
recorded evidence for the replacement before moving on. The reviewer receives
both scripts and the justification.
A specialist interruption can retry the identical draft with a fresh tester.
If the suite already passed, the next tester receives those cases to finish the audit.
The final reviewer always runs separately at high reasoning effort. The host binds approval to the exact candidate before requesting publication.

The specialist input limit is 400,000 UTF-8 bytes. For independent review the
host allows up to 320,000 additional bytes for replay evidence only. The
candidate, player messages and test scripts still share the original budget.
The reviewer receives the full packet in one session. An oversized packet
stops the review. A compacted review must restart from the full evidence
within the existing time and review limits.

Only the acceptance tester can use `explore_position`. It runs a generator against a synthetic match in the same constrained interpreter. It can inspect up to 200 actions across 1–32 consecutive seeds per probe with a 12-second subprocess deadline. Each tester may request up to six probes within its seven minutes. The host returns a bounded observation. Probes supply no coverage or authorization. The formal suite always runs separately.

For a long match, use `start_ply` to start a single-seed probe immediately before a recorded walkthrough action. The host supplies the position from its rehearsal of the same rules, seed and player count. Formal cases cannot resume a checkpoint. Probes can separately try the fixture interface.

In a probe, `yield {rewind: 1}` returns the observation before the last action, including after a finish. The host keeps up to eight recent positions. A rewind costs one action and discards the abandoned branch. Acceptance cases must play forward from the start. If a tester cannot demonstrate a required choice, one fresh tester may try the unchanged draft within the existing repair and specialist limits. Unused review slots stay reserved until used.

For a rare finish use `yield* findBranch(position, depth, matches)` in a single-seed probe. Start from a rehearsal prefix. The helper tries listed choices up to eight moves ahead and calls `matches(before, move, after)` on each transition. It returns the first matching path as choice indices, or null if the search found no example within its budget. Replay those choices explicitly in the formal test.

The author has a shared budget of ten automatic repairs, with at most eight rules rehearsals and six candidate submissions. These limits do not extend the session deadline. Two additional resubmissions are available only when an exact edit failed to match and the entire batch was discarded. They cannot change the draft or pass validation. The host supplies the unmodified fields for correction. The first successful edit must still pass all checks.

Guided play allows three restarts per scenario. Unused restarts can carry forward, up to twelve on one scenario, within the same total budget. For retries with a specified winning seat, the host can preview up to six continuations, limited to 200 moves total, 80 moves per continuation and a 1.5-second planning budget. Only actual accepted UI events count. Simulated results are discarded.

## Reviewing changes to an existing game

Without a trusted handoff a player may request a beneficial presentation edit, a small server fix or a
minor correction to the description, rules or their translations. The host
compares the complete original and proposed packages, preserves the existing
tests, schemas, identity, player counts and visibility, and checks the scope
again at publication. The affected region of server code, including unchanged
bytes between edits, can span at most 20% of original UTF-8 bytes and at most
2,048 bytes. For each rules or description field the allowance is 25% with a
48-byte minimum and 1,024-byte maximum. Larger changes need trusted authoring.
A different objective or core mechanic belongs in a separate game.

In a trusted manual handoff, the same isolated builder can revise the rules,
server, tests and play settings together beyond those limits. The host checks
the reporter's current trust and binds the change to the same game. The
reviewer checks the requested scope, updated tests and unaffected play.
No human approval is needed for that request or its verified platform needs.
A rules or server change in a trusted handoff gets an independent suite for
the revision. It checks legal actions, rejected moves, boundary conditions
and real UI paths. The reviewer can require more executable checks for any
edit. A fresh decision sees those results alongside the original comparison
and the same completed play scenarios. An optional rehearsal may take
different moves from the submitted walkthrough, which is replayed separately.

Server checks and actual UI play must pass. A fresh independent reviewer
inspects the original, requested scope, proposed changes and results. Even
a one-byte edit must preserve the game and unaffected play. Reject uncertainty
and hidden behavior. A compacted review cannot authorize a save. The host
binds review to both versions, one active conversation and its current lease.
