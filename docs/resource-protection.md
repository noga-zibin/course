# BuildPlay resource protection review

Reviewed on December 21, 2026. Scope covers the public API process, shared
Portal transport, Firestore query store, local attachments and agent scratch.
The review used source, deployment configuration and aggregate VM measurements.
It did not send attack traffic, scan private user content, or run a production
load test. Enforcement starts when the corresponding server revision is active.

## Decisions for operators

1. **VM disk pressure is the immediate concern.** The 193 GiB root filesystem
   reached 91% usage with about 19 GiB free. The Codex workspace tree accounted
   for 85 GiB, temporary files for 13 GiB and chat media for 6.7 MiB. Review
   inactive worktrees and job outputs with their owners. Isolate workspaces on a volume with a filesystem quota. Monitor bytes and inodes.
   Application reserves cannot constrain jobs writing elsewhere on this volume.
2. **A complete historical account cap needs reconciliation.** The new ledger
   measures specified payloads as they are written. Older untouched Firestore
   documents, historical aliases, incoming copies, competitive match histories,
   receipts, indexes, ledger records and backups are outside this figure. Agree on
   ownership for shared records before charging them. Reconcile legacy records
   using a paginated inventory, per-document accounting markers and a restartable
   checkpoint. Compare totals in a private export before enabling historical
   reclamation. Preserve deletion fences and the single active writer.
3. **Keep permanent match links.** Automatic cleanup can compress a completed
   private save without altering its state. Expiring a match requires a product
   decision about its shared URL, replays, stakes, rankings, device recovery and
   data retention. Never remove a shared match to satisfy a single participant's
   budget. A quota refusal must leave a pending device save recoverable.
4. **Protect the network edge and separate privileges.** The API runs as root
   and now has per-worker CPU and memory limits. Move privileged agent launch
   and rollout work behind a narrowly scoped broker before dropping privileges.
   Configure upstream connection, slow-client,
   bandwidth and request limits. The application gate runs after HTTP parsing
   and cannot defend a saturated network. Keep direct VM automation off the
   public proxy. Track queue age alongside the resource limit counts.

5. **Treat database and backup readers as privileged.** The application stores
   profile emails, linked phone numbers and reusable server-issued credentials
   in user JSON. Google-managed encryption at rest transparently decrypts reads
   by authorized identities. Restrict export and backup access. Plan a migration
   to revocable session credentials with server-side digests and a recovery path
   for existing guest sessions before retiring the existing credentials.

## Controls and limitations

| Area | Enforced behavior |
| --- | --- |
| Public admission | 15 logical operations/s with a 50-operation burst per recognized account or anonymous visitor on a network. IPv6 addresses share a /64. Guests share 35/s per network and 100/s across the process. Guest creation additionally allows 10 per network initially and one more per 10 s, with a global burst of 20 and refill of 5/s. Static files and game covers have separate budgets. |
| Priority | Up to 24 active outer requests, 12 guest slots, four per account or anonymous visitor. Two lines of up to 48 waiting requests with at most eight per identity. Eligible linked accounts go first. Busy requests expire after one second with HTTP 429. Running handlers have separate deadlines. |
| Identity | A successful authentication records a credential digest, canonical ID and linked status for up to 60 s. New sessions and cache misses initially share guest capacity. Endpoint authorization always runs. Both maps are bounded. Limits reset on process restart. Multiple active workers would need coordinated accounting. |
| Portal | When the Firestore query backend advertises pacing, the shared web/native PortalApi sends a first request immediately and spaces subsequent sends by at least 100 ms. Up to ten adjacent compatible reads can share one batch. Each write travels separately. Busy responses get one delayed retry. The local JSON backend and direct asset, localization, media and third-party transports are separate. |
| Batch | Up to 50 GETs, charged individually, two active subrequests per batch, four concurrent batches and 4 MiB aggregate raw response budget per batch. Oversized reads can be requested separately. Batch dispatch cannot inherit VM automation privileges. |
| Bodies | 2 MiB general limit, 9 MiB for save and feedback routes, 32 MiB chat uploads in bounded RAM buffers. Smaller endpoint limits still apply. JSON upload deadline 15 s, media 60 s. Validation responses omit raw inputs and include up to 32 errors. |
| Media | A sender has at most 4,096 unique content files. A new upload needs 5 GiB of free space plus headroom for four uploads and 50,000 available inodes on filesystems reporting inode capacity. There are four upload and four download slots. Files use generated names, private recipient checks, attachment disposition, MIME restrictions, sandboxing and nosniff. |
| Production rollout | The active worker and its children share 90% CPU and memory ceilings. Memory pressure starts at 80%. Cache preparation, slot copying and the standby run sequentially with separate 9% caps. Insufficient available memory blocks staging. See [configuration changes](../README.md#production-configuration-changes). |
| Working memory | The evictable RAM write-back cache defaults to 1 GiB with a 64 MiB pending write budget. Each read cache can refresh 256 keys at once. Resident catalog data, lookup indexes, Python allocations and in-flight responses still need monitoring. Signaling allows 128 calls, three per account, 512 KiB of data per peer and 32 MiB across peers. |
| Agents | Host scratch allows 16 files and 6 MiB per Build or 512 KiB per personal turn, counting UTF-8 bytes and replacements. Runner workspaces use size-limited tmpfs. Draft execution has 32 MiB temporary space with 512 inodes, a private network and CPU, memory, output and runtime caps. These limits do not apply to independent operator worktrees. |

## Storage lifecycle

Chat, Build and Feedback attachments live in the production Firestore
namespace. Chat uses 640 KiB binary chunks in `chat_media`. The sender's
bounded inventory controls visibility and the existing receipt controls
recipient access. Neither uploads nor downloads require a local file.
Range requests read the requested chunks. Full downloads verify SHA-256.
The repository rules deny direct client reads and writes. Production rule
deployment and a comprehensive cloud IAM review were outside this audit.

At 500,000,000 accounted bytes, further growth receives HTTP 413. The query
store charges stored portable save JSON, reporter text, diagnostics and
encoded attachments, authored inbox and thread entries and deduplicated chat
file bytes. A migrated inventory replaces the legacy disk counter on the next
accounted write. The final transaction publishes the file, receipt, message
and charge together. Duplicate message receipts and save replacements avoid
a second charge. Purging accounts removes quota counters and candidate records.

At 300,000,000 bytes a successful write schedules a bounded cleanup pass.
It first reclaims older sender files in upload order, protecting the
just-uploaded file. Expired media becomes unavailable to all recipients.
Next it considers an older closed report's media, up to four private archived
chat pages and up to four finished solo saves for lossless compression. Active
report attachments and unread thread pages are deferred. Other members' feed
pages remain intact. Ordering is oldest first within each queue, with protected
items moved to the back. Cleanup can require multiple writes. Protected content
alone can exceed the soft threshold.

Large uploads use groups of eight chunks below the
[Firestore transaction limit](https://firebase.google.com/docs/firestore/manage-data/transactions).
At most one incomplete upload per sender can be staged. Failed uploads discard
their stage. A worker crash can leave an invisible stage until the next upload
after its five-minute lease expires or until account deletion. Deletion walks
all owner records in bounded groups. A partially deleted file cannot be served.
Keep the [Firestore deletion guide](https://firebase.google.com/docs/firestore/manage-data/delete-data)
and [OWASP resource consumption guidance](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/)
in mind when adding new resource types.

## Cutover and recovery

Use `scripts/migrate-chat-media.py --config /opt/game-platform/config.json --apply`
only before cutover, against the legacy service directory. It validates each
owner, receipt, file type, length and digest, writes the new collection only,
and compares every byte against Firestore. This one-time import accepts files
up to 5 MiB, covering the measured legacy inventory. Repeat verification
without `--apply` after the service switches. If a file is missing, investigate
before retiring anything. Use `--retire-after-cutover` only after confirming
the active revision. It verifies the complete inventory before removing matching
source files. Do not roll back to a filesystem-only reader after switching.

The production writer waits for Firestore confirmation before returning
success on writes. An RPC timeout can still leave an uncertain result.
Use idempotent retries. The in-memory adapter, signup limits, scheduling and
call signaling still rely on one active writer. Multiple independent active
VMs require coordinated admission and a distributed transaction strategy.
A second VM can read durable content without the old filesystem.

The local JSON backend is for development. Production uses Firestore for
player data, analytics minutes, games, feedback and translation memory.
Startup archives and caches are rebuildable. Scratch files, live call
signaling and pending login exchanges are transient. Cloud Logging receives
structured API errors. See [delivery queue recovery](queue-recovery.md) for
the verified snapshots of the local mail and feedback workers. Operator
worktrees, VM settings, private keys and service credentials are outside
the application data backup. Keep separate recovery arrangements for them.

## Verification

GitHub CI exercises admission, cancellation, batch accounting, private media
access, rollback, quota cleanup, pagination after eviction, compact save
round trips, scratch replacement, call signaling, login policy and the Portal
request clock. Check both backend and Firestore workflows, and verify the
TestFlight publish step separately. Before adding another worker or expanding
the budgets, run isolated capacity checks on non-production infrastructure
with approved spending limits.
