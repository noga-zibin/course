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

Require exit status zero and a final `passed` event. The `result` line reports
peak context as a percentage of the smaller of the configured compaction
threshold and the model window. The runner stops at 90%. Catalog review and
authoring must each complete in one session. A correction means the worker asked
for a revised artifact within the request. An interruption means the session
stopped early. Report both separately from player follow-ups. Treat timeouts,
missing previews, extra sessions and near-limit runs as signals to investigate.

Use the last stage and diagnostic to fix a shared failure, then try the same short
request with a new store. Keep validation, resource and conversation limits in
force. Do not add game-specific branches, commit generated content or publish
these local games. Passing shows the authoring path worked for that run. It
does not establish rule accuracy for every situation or usability on every device.
