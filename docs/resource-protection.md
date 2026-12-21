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
   inactive worktrees and job outputs with their owners. Isolate workspace and
   media volumes and give each a filesystem quota. Monitor bytes and inodes.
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
   and the service had no explicit MemoryMax or CPUQuota at inspection. Move
   privileged agent launch and rollout work behind a narrowly scoped broker
   before dropping privileges. Measure peak startup and handoff memory before
   imposing service-wide caps. Configure upstream connection, slow-client,
   bandwidth and request limits. The application gate runs after HTTP parsing
   and cannot defend a saturated network. Keep direct VM automation off the
   public proxy. Add aggregated rejection and queue-age metrics without
   credentials, bodies, or per-user labels.

## Controls and limitations

| Area | Enforced behavior |
| --- | --- |
| Public admission | 15 logical operations/s with a 50-operation burst per recognized account or anonymous visitor on a network. IPv6 addresses share a /64. Guests share 35/s per network and 100/s across the process. Guest creation additionally allows 10 per network initially and one more per 10 s, with a global burst of 20 and refill of 5/s. Static files and game covers have separate budgets. |
| Priority | Up to 24 active outer requests, 12 guest slots, four per account or anonymous visitor. Two lines of up to 48 waiting requests with at most eight per identity. Eligible linked accounts go first. Busy requests expire after one second with HTTP 429. Running handlers have separate deadlines. |
| Identity | A successful authentication records a credential digest, canonical ID and linked status for up to 60 s. New sessions and cache misses initially share guest capacity. Endpoint authorization always runs. Both maps are bounded. Limits reset on process restart. Multiple active workers would need coordinated accounting. |
| Portal | When the Firestore query backend advertises pacing, the shared web/native PortalApi sends a first request immediately and spaces subsequent sends by at least 100 ms. Up to ten adjacent compatible reads can share one batch. Each write travels separately. Busy responses get one delayed retry. The local JSON backend and direct asset, localization, media and third-party transports are separate. |
| Batch | Up to 50 GETs, charged individually, two active subrequests per batch, four concurrent batches and 4 MiB aggregate raw response budget per batch. Oversized reads can be requested separately. Batch dispatch cannot inherit VM automation privileges. |
| Bodies | 2 MiB general limit, 9 MiB for save and feedback routes, 32 MiB streaming chat uploads. Smaller endpoint limits still apply. JSON upload deadline 15 s, media 60 s. Validation responses omit raw inputs and include up to 32 errors. |
| Media | A sender has at most 4,096 unique content files. A new upload needs 5 GiB of free space plus headroom for four uploads and 50,000 available inodes on filesystems reporting inode capacity. Files use generated names, private recipient checks, attachment disposition, MIME restrictions, sandboxing and nosniff. |
| Working memory | The evictable RAM write-back cache defaults to 1 GiB with a 64 MiB pending write budget. Each read cache can refresh 256 keys at once. Resident catalog data, lookup indexes, Python allocations and in-flight responses still need monitoring. Signaling allows 128 calls, three per account, 512 KiB of data per peer and 32 MiB across peers. |
| Agents | Host scratch allows 16 files and 6 MiB per Build or 512 KiB per personal turn, counting UTF-8 bytes and replacements. Runner workspaces use size-limited tmpfs. Draft execution has 32 MiB temporary space with 512 inodes, a private network and CPU, memory, output and runtime caps. These limits do not apply to independent operator worktrees. |

## Storage lifecycle

Chat files live on the VM. Build and Feedback files are Firestore chunks.
The repository rules deny direct client reads and writes. Production rule
deployment and cloud IAM were outside this review. No Firebase Storage bucket
upload path was identified in these app flows.

At 500,000,000 accounted bytes, further growth receives HTTP 413. The query
store charges stored portable save JSON, reporter text, diagnostics and
encoded attachments, authored inbox and thread entries and deduplicated chat
file bytes. A sender's directory is inventoried on upload. Firestore accounting
commits with the write. Duplicate message receipts and save replacements avoid
a second charge. Purging accounts removes quota counters and candidate records.

At 300,000,000 bytes a successful write schedules a bounded cleanup pass.
It first reclaims older sender files by modification time, protecting the
just-uploaded file. Expired media becomes unavailable to all recipients.
Next it considers an older closed report's media, up to four private archived
chat pages and up to four finished solo saves for lossless compression. Active
report attachments and unread thread pages are deferred. Other members' feed
pages remain intact. Ordering is oldest first within each queue, with protected
items moved to the back. Cleanup can require multiple writes. Protected content
alone can exceed the soft threshold.

Filesystem operations and Firestore cannot share one transaction. A crash or
failed commit can leave an unreferenced file or stale byte count. Reconcile
against the directory on the next upload. Investigate repeated storage cleanup
warnings. Do not treat a missing parent document as evidence that its child
data has been removed. See the [Firestore deletion guide](https://firebase.google.com/docs/firestore/manage-data/delete-data)
and [OWASP resource consumption guidance](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/).

## Verification

GitHub CI exercises admission, cancellation, batch accounting, private media
access, rollback, quota cleanup, pagination after eviction, compact save
round trips, scratch replacement, call signaling, login policy and the Portal
request clock. Check both backend and Firestore workflows, and verify the
TestFlight publish step separately. Before adding another worker or expanding
the budgets, run isolated capacity checks on non-production infrastructure
with approved spending limits.
