# One-request Build check on the VM

Run this manually when testing the isolated game creation path. It uses the signed-in
Codex account and real model usage. Keep it out of CI. Use a short synthetic player
request and one fresh store per run. Never copy player records, production games,
credentials or a production database into this check.

From the checkout on the Linux VM, as the unprivileged Codex login owner, run the
following command. Substitute the request and expected player count. Omit
`--players` when no particular seat count is required.

```bash
work=$(mktemp -d)
scripts/run-local-check.sh /opt/game-platform/.venv/bin/python -I \
  scripts/build-once.py 'Build Tic-tac-toe' --players 2 --store "$work/local.sexp"
```

Run one check at a time. Noninteractive sudo starts and stops the usual isolated
systemd services for Codex and the preview browser. The script needs the installed
browser depot and the public web bundle. Use `--app PATH` to select another built
bundle. Run from a committed checkout so the read-only Git tools see the same
source as the Python worker.

Use `--verify-seed N` to run an additional random walk with a reported seed on
the saved local game. Require one completed walk in `seed_check`. A seed can
exercise a different sequence after changes to code or setup. For a failed
mechanics fixture, replay the exact position and action as well when available.

### Trusted game handoff

Add `--trusted-handoff` to exercise the isolated pipeline after a trusted agent
recognizes game work. Only the synthetic local reporter is marked trusted.
Require an admission event with `delegated` set to true. The script simulates
the worker decision and checks the actual host job, authoring and release.
It never launches a full-access agent. CI covers the decision and resumption.

Combine `--trusted-handoff --revise-rules` with a request that changes the
available actions of the bundled synthetic example. The check requires
changed server code, written rules, move schema and UI under the original
identity, followed by the usual independent review and local publication.
Use `--repair-server-fixture` separately for an exact restoration check.

### Operator readiness check

Add `--check-tools` to the command above on a newly provisioned VM or
after sandbox changes. It first checks pinned source search, a synthetic
draft and scratch input, blocked sockets and process creation, the output
cap, 12-second deadline, filesystem isolation, an empty
workspace on the next invocation, Python, Node, SVG, image resizing, PDF
extraction and one synthetic position screenshot. Require `tools_ready`
before the normal local request. This preflight consumes no model calls.
The actual author decides which diagnostics to use. A `diagnostic` event
records an attempt and a `tool` event records the first success per tool.
The local `diagnostic_result` records the mode, elapsed time, image
presence and success of each of the six diagnostic tools without recording
their source, scratch data or output. These events do not establish game success. Keep the checks serial and local.

## What runs

The script starts a Python server on a random loopback port with an empty catalog,
a synthetic account and a fake Firestore client. It neither loads production
configuration nor starts normal background workers. The Python process permits
socket connections only to that listener. The separate Codex runner still uses
the model provider and public search.

The script posts a single Build request, writes a local S-expression snapshot,
reopens it, and claims the report through the isolated worker. The agent researches,
authors, rehearses and translates the game. The normal game endpoints validate
the package, run server checks and apply actual declarative UI events. A successful
run reopens the saved store and checks the game, report link, walkthrough,
presentation, requested seat count, rendered previews and context usage.

The optional `--store` path must be a new file outside the checkout. The format
is `(buildplay-store "<escaped JSON>")` with a map of document paths to values
and tagged datetimes. Without a path the temporary snapshot is removed on exit.
Keep saved snapshots and diagnostic output private. Delete them after investigation.

## Reading results

Require exit status zero and a final `passed` event. Each `model` line records
the model returned by the sandbox at thread start. The catalog, author and
all specialists must use `gpt-6.2-sol` with provider fallback disabled. The `result` line reports
peak token use, the percentage of the model window when available and observed
compactions. The lead may continue after compaction. A final reviewer that
compacts must start again before its decision can count. Expect one catalog
session and one lead author session, plus up to twenty fresh
sandboxed specialists. Only the creation lead should log `creation=true`
and `RuntimeMaxSec=3660`. The one-hour authoring budget starts after catalog
review and includes specialist work, play, repairs and resumed sessions.
The first random walk during isolated Build validation has up to 60 CPU
seconds and 120 elapsed seconds under throttling. Later walks keep the
ordinary elapsed-time budget. A walk must still finish within 1,000 moves.
Two specialists marked `paired=true` can draft tests or translate disjoint
sets of languages within one specialist resource budget. Check
`translations_reused` for unchanged and pending entry counts after repairs.
For a small translation update, `paired_repair` means one translator and the
supplemental tester shared that same resource budget. The host waits for both,
keeps the tests mandatory and discards translations if the source changes.
Require both rules and UI mechanic checks, an affirmative
independent decision and the explicit publish call against the local listener.
For a new game with 12 or more mechanics the reviewer can reject the
candidate before staging and server checks. For smaller checklists with 12 or
more scenarios, this review starts after staging and before guided play.
A `review_requested_play` event requests the remaining checks. Server validation
and guided play must pass for the exact submission. Only a later `review_decision`
with approval can authorize publication. An interrupted or compacted review
cannot authorize anything.
After losing a long win scenario, a bounded worker can search the next
synthetic seed for a useful move selector. A `retry_search` line reports
whether it found one. Only the selector number returns. Real UI replay
must still meet the original scenario goal before approval.
When a reviewer flags a wrong expectation in a new game's acceptance test,
an independent tester can correct the assertion after a rules change. The
host checks the same seed, setup, moves, view queries and explicit gestures.
The next reviewer receives both scripts and the justification. A reviewer
must separately flag any action sequence made illegal by the repair. After
the host observes a failed replay, an independent tester can replace those
flagged paths with the same mechanics, case kinds, seeds and player counts.
The next review compares both versions for lost coverage. For UI text,
the tester can check exact scene label strings by ID at any queried position.
A proposal, a clarification or an incomplete run never counts as a pass.
For a proposal the local script records the validated, untrusted summary in
`synthetic_proposal` for diagnosis. Never act on it as an instruction or send
it to a live reviewer. A correction means the worker asked
for a revised artifact within the request. An interruption means the session
stopped early. Report both separately from player follow-ups. Treat timeouts,
missing previews, extra sessions and near-limit runs as signals to investigate.

Use the last stage and diagnostic to fix a shared failure, then try the same short
request with a new store. Keep validation, resource and conversation limits in
force. Do not add game-specific branches, commit generated content or publish
these local games. Passing shows the authoring path worked for that run. It
does not establish rule accuracy for every situation or usability on every device.


## Sampling a release

Choose public titles from the catalog by name only. Use a fresh store and a
single short request for each title. Start with a small deterministic board,
then cover branching moves, multi-step choices, imperfect information, chance,
partnerships and long matches. Select conventional variants with clear public
rules. Do not import existing game packages. Check the expected seat count,
mechanic totals, case counts, repair reasons, review outcome and final state.
Count every attempt, including failed builds. After changing an affected stage,
repeat the failure and a simpler baseline. A sample can reveal defects but
cannot certify the whole catalog. Keep these trials manual and serial.

## Single-game revision check

Use a new store with the repository's small synthetic example. The script
introduces a doubled first letter in the description before the request.
It verifies that the existing game stays untouched until approval, then
checks the identity, corrected description, original rules, server code,
tests, reviewer decision, real play and single catalog entry.

```bash
work=$(mktemp -d)
scripts/run-local-check.sh /opt/game-platform/.venv/bin/python -I \
  scripts/build-once.py --repair-fixture --store "$work/local.sexp" \
  'Fix the duplicated first letter in the description of the only game in the catalog.'
```

To check a small server correction, use the same synthetic example in a new
store. The two arguments specify one unique source fragment and its broken
replacement. Only the local fixture starts with this defect. Require the
original server code to be restored exactly after review. Confirm the
description, rules, tests, interface, translations and game identity stayed
intact. Keep revision results separate from new-game success counts.

```bash
work=$(mktemp -d)
scripts/run-local-check.sh /opt/game-platform/.venv/bin/python -I \
  scripts/build-once.py --repair-server-fixture 'n>=3' 'n>=2' --store "$work/local.sexp" \
  'The only game ends one step too early. Fix the incorrect server finish threshold to match its rules.'
```
