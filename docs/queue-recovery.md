# Delivery queue recovery

Chat and application records are served from Firestore. Two independent
services keep SQLite state for mail delivery and feedback processing.
The system timer `buildplay-queue-backup.timer` checks both every minute on the active queue host. A VM failure can lose work since the
last successful snapshot. Run only one active queue worker and backup
timer for a namespace.

The backup reads consistent SQLite snapshots in memory, removes time-limited
authentication mail and its attempts, vacuums the copy, checks integrity,
compresses and encrypts it. The worker has a public key. Recovery uses
version 1 of `buildplay-recovery-queues-v1` in Google Secret Manager.
The service never requires access to that secret. Preserve the secret
independently of the VM. Restrict access to recovery operators.

Firestore stores two alternating sets of encrypted chunks under
`<namespace>_queue_recovery` in the default database. Each new snapshot
gets a fresh data key. The worker verifies every chunk by decrypting and
comparing the full snapshot before switching the manifest. Unchanged
snapshots are skipped during regular timer runs. The current database size ceiling is 64 MiB per
queue. Check the journal for process failures and Cloud Logging for
`resource_limit` with rule `queue_backup_failed`. Independently monitor
the timer because a stopped VM cannot report its own failure.

## Releases and planned VM transfers

The production reload waits for `buildplay-queue-flush.service` to write
and verify fresh copies of both queues before routing traffic. A failed
flush aborts the switch. The release refreshes the snapshots again after
activation to include work accepted while the old API drained. A flush
preserves pending entries and never triggers delivery.

The timer also arms `buildplay-queue-shutdown.service`. On orderly shutdown
it runs a final flush after the API, mail worker and feedback user manager
stop, before networking stops. A shutdown timeout, network loss or sudden
VM failure can still leave a gap.

For a planned move, stop producers and delivery workers on the retiring
host, then run the following and require success before retiring the VM.

```sh
sudo systemctl disable --now buildplay-queue-backup.timer
sudo systemctl stop buildplay-queue-shutdown.service
sudo systemctl start buildplay-queue-flush.service
```

Keep the old host fenced. Firestore records a hash of the queue host's
machine ID. Use a distinct machine ID on each VM. A replacement cannot
publish snapshots until it explicitly claims ownership. This guard assumes
a single active host and a stopped old timer during transfer.

## Recovering on a replacement VM

Run the following from the repository as a recovery operator with Firestore
and Secret Manager access. Set PROJECT and NAMESPACE to the same values
as the running application. Choose a new private output directory.

```sh
/opt/game-platform/.venv/bin/python -I ops/backup_queues.py verify --project "$PROJECT" --namespace "$NAMESPACE"
/opt/game-platform/.venv/bin/python -I ops/backup_queues.py restore --project "$PROJECT" --namespace "$NAMESPACE" --output "$NEW_DIRECTORY"
```

Keep both workers stopped while restoring. Compare outstanding deliveries
with provider receipts and Firestore before resuming to avoid duplicate
messages. Install the recovered databases with mode 0600 and their original
service owner. Preserve a separate copy of any newer local state. Request
fresh login codes for interrupted challenges.

Install `ops/backup_queues.py`, `ops/report_resource.py` and the existing
public PEM (`queues-public.pem`) under `/usr/local/lib/buildplay/`. Recover the public key from
the escrowed private key in a trusted environment if needed. The provision
command is for a new deployment only. Set PROJECT and NAMESPACE in
`/etc/buildplay/queue-backup.env`, install the four queue units from `deploy/`,
then reload systemd. With workers still stopped, install the restored files
without stale WAL or shared-memory files. Run the following as the queue
backup user with access to both databases. Claim checks both installed
files against the Firestore manifests before changing owners.

```sh
/opt/game-platform/.venv/bin/python -I ops/backup_queues.py claim --project "$PROJECT" --namespace "$NAMESPACE"
sudo systemctl enable --now buildplay-queue-backup.timer
```

Resume delivery only after reconciliation. Verify recovery again after the
first snapshot. Never provision a replacement key over the original.
