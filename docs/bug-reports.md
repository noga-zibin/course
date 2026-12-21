# Player bug reports and feature requests

Use the bug icon in the BuildPlay header or the required login window to
report a bug or request a feature. Opening a menu, profile or other dialog
keeps the icon out of the way. Each match starts with a top row containing
the bug icon, Full screen, match menu and history controls. The row reserves space
above the board. Its status shows whose turn it is, when the match is finished,
or the move number during replay. End returns to the live position, and history
controls are disabled when they have no effect. The header stays fixed. Tap
Full screen to free that space for the board. The bug and Exit full screen
buttons appear in the upper-left corner. Drag either icon to move both together.
The closable menu dialog contains the game name, players, current turn,
instructions, navigation and leaving controls. Opening it preserves the
board's size and position.

The bug icon captures the current screen before opening the reporting dialog.
The dialog previews the
attachment and accepts one description of a bug or feature request.
Native draft editing stays inside the displayed form, without relaying every
controlled input value through the modal overlay. The report adjusts around
the keyboard, and an unsent draft survives closing and reopening the dialog.
A successful submission clears only its submitted text, preserving newer edits
made before the response arrives.

Standalone pages with a top bar use the same glyph in that header.
Embedded pages share their parent's control and forward unexpected errors only
to a same-origin parent. Once the Portal mounts, its existing reporter takes
over from the early web recorder.

On supported browsers, the bug icon opens the browser's screen-sharing picker.
Choose the current BuildPlay tab to capture one frame of the visible page.
BuildPlay verifies the selected tab with Capture Handle and stops the stream
after taking the screenshot. The picker stays open until the user responds.
When the browser cannot verify or capture the tab, the user cancels or denies
permission, or the page contains password inputs or elements marked
`data-private`, BuildPlay falls back to `html-to-image`. This method clones
the visible viewport, preserves nested scroll positions in the copy, omits
private elements and report dialogs, and rasterizes the result.

Native builds use `react-native-view-shot` to capture the current window or
the active app modal's native view. Both platforms compress screenshots to
JPEG and limit them to 500,000 data-URL characters. Capture work times out
after eight seconds per attempt. If all attempts fail, the dialog explains
the failure and still accepts a report with text and diagnostics. The dialog
previews the screenshot before the user sends it.

## Diagnostic evidence and privacy

The recorder starts at web document entry and in the Portal, keeping bounded
recent history in memory:

| Evidence | Maximum recent entries |
| --- | ---: |
| Console messages and runtime errors | 100 |
| API calls, results and durations | 70 |
| UI and application events | 70 |
| Page and game/match navigation | 30 |

The report includes capture time, app/platform version, native build number,
loaded web script identifiers (to identify stale cached clients), viewport, network
state, current game/version and match, recent pages, device/browser context and
the reporting account identity when available. Console messages, unhandled
errors and the shared visible error component enter the recorder. API evidence
contains method, path, status and timing; request and response bodies,
authorization headers, cookies, typed form values and URL query/fragment
contents are excluded. Known account secrets and credential-shaped fields and
strings are redacted. The server applies another credential-redaction pass to
diagnostics. The app and standalone web reporter cap the entire diagnostics
object at 100 KB (100,000 UTF-8 JSON bytes), including any automatic error stack.
When the history exceeds the budget, the newest entries across logs, calls,
events and pages take priority.
API metadata can also contain request/response size, request IDs and server
timing. The history lasts only for the current page or app diagnostic session;
it is not stored in browser local storage. A manual report uploads a snapshot
when the user selects Send. The first reportable error triggers a separate
permission prompt. Until the user agrees, neither the automatic report nor
client-error telemetry is sent. The app remembers either answer per account
across devices. Signed-out automatic reporting has a separate local choice.
Turning reporting off clears local automatic reports and invalidates pending
automatic reports on other devices, even after a later opt-in.

Account lets players withdraw manual report, Build and personal agent sharing
independently. Each approval covers future sends until withdrawn. Canceling
a send leaves the draft intact. Signed-out and offline manual approvals apply
only to the submitted report. Already submitted manual requests stay queued.
The private /me/consents endpoint follows merged logins. For each purpose a
grant on either account wins, otherwise a recorded refusal is preserved.
Old device-only permissions do not grant account-wide access.

Triggers include uncaught exceptions, unhandled rejections and unexpected
HTTP 4xx and 5xx responses, excluding 404. Timeouts and temporary gateway
or service failures (408, 502, 503 and 504), common fetch connection failures,
and script errors with no usable source position stay local. They do not
prompt for consent, send telemetry or use a report slot. A positive browser
line number can supply a location when the exception lacks a stack.
An HTTP 429 with `X-BuildPlay-Busy: 1` also stays local. The server rejected
the request before it reached the endpoint. Other 429 responses still go
through the usual endpoint checks.

When a Portal startup script fails, the page checks the live entry manifest
before reporting. A replaced script triggers at most one reload and no consent
prompt, telemetry or queued report. A failure of the current script remains
reportable. The server also ignores automatic resource errors from older
clients when the failed entry URL or the browser's saved bundle hash identifies
a superseded build. Manual reports are unaffected.

Portal web reports include the loaded bundle hash when available. Automatic
reports contain technical
details such as the error type, source offsets and response timings. The
server can associate them with the signed-in account. Screenshots, raw error
messages, console text, navigation history and interaction labels are omitted.
The client suppresses repeated errors and caps automatic submissions at five
distinct errors per page load or diagnostic session. Reporting failures stay
silent and do not recursively create reports.
Recoverable cache failures enter these logs without cached values or raw storage
error text. Repeated failures are limited per operation and diagnostic session.
Old cache entries are reclaimed automatically; a failed cache write leaves the
download usable in memory without showing a storage error to the player.
Completed or interrupted Portal drags of the floating controls and game pieces
add one timing summary to recent events. On iOS and Android, the floating
controls move on the UI thread and report gaps between gesture updates and the
time to deliver the final position to JavaScript. Board and browser drags
record JavaScript scheduling and update timing. The summaries contain no touch
path or piece identity. They measure gesture work, rather than display frame rate.
The screenshot retains its original capture timestamp; diagnostics refresh on
submission, so retrying a failed send includes its API failure and visible error.

The screenshot and the description are the user's submitted evidence and can
contain private information. Reports are private to their reporters and the review service. Trusted reviewers can see the original submission and conversation while a proposal awaits their decision. Their bodies do
not enter ordinary HTTP request/response logs, and the feedback worker logs
counts and delivery status only. Private automation snapshots are written with
mode 600 inside a mode-700 state directory. Do not commit them, copy them into
public issues or print complete records into service journals.

The footer's Privacy button opens the policy in a closable dialog using the
app's shared theme. The policy remains available at `/static/privacy.html` for
direct links. The report form keeps the screenshot preview and description
field concise; the policy explains which diagnostics are included.

The backend derives account context from the authenticated caller rather than
trusting a client-supplied identity. It records ID, display name, email, locale,
guest/link-provider state, account timestamps and token balance, with no account
passwords or provider credentials. Reports can also be submitted while signed
out. Manual submissions share a per-client rolling-day limit;
signed-in submissions also have a per-account limit. Both limits are 20 reports
per 24 hours and commit atomically with the report. Automatic reports use
separate counters with the same limits, so they do not consume manual slots.
The server also suppresses matching automatic reports for five minutes using a
fingerprint scoped to the authenticated reporter, or the client IP when signed
out. Fingerprints omit transient logs and timestamps; duplicates consume no slot.
The optional private server setting `bug_reports.unlimited_user_ids` exempts
operator-verified canonical account IDs from both quota counters.
These authenticated submissions neither read nor consume account/shared-client
slots, even if existing counters are exhausted. This exemption applies only to
manual reports; automatic reports always retain their separate bounded limits.
Payload and screenshot bounds still apply. Unlisted accounts and signed-out
submissions retain the ordinary limits. Keep actual IDs out of source, examples
and documentation.

## HTTP API and storage

`POST /bug-reports` accepts:

```json
{
  "text": "Describe what happened or the requested feature.",
  "screenshot": "data:image/jpeg;base64,...",
  "diagnostics": {"version": 1},
  "automatic": false
}
```

The trimmed description must be 5–10,000 characters. `screenshot` can be null;
otherwise it must be a valid PNG or JPEG data URL, at most 500,000 characters.
The backend enforces the 100 KB stored diagnostics limit after redaction. It
accepts up to 180,000 incoming diagnostic bytes from older clients and trims
their oldest history before saving. The entire streamed body is
limited to 760,000 bytes, including requests without `Content-Length`. Incomplete
uploads time out after 15 seconds without storing evidence or consuming a quota slot.
Success is HTTP 201 with `{id,status,created_at}`. Invalid or excessive data
receives 422 or 413 without echoing its private input; rate limiting returns 429.
`automatic` is an optional strict boolean, defaulting to `false`; strings and
numbers are rejected. With `true`, the server filters the generated error text
for credentials and discards any screenshot. A recent automatic duplicate
returns HTTP 200 with `{"status":"duplicate"}` instead of creating a report.
The server also acknowledges filtered automatic reports from older apps with
HTTP 200 and `{"status":"ignored"}`. Manual reports remain available.
New reports persist the source flag; historical reports default to manual.

The query store keeps report headers in `bug_reports` and immutable screenshot
and diagnostic payloads separately. Queue listings read bounded pages of
headers and do not download screenshots. In-memory storage uses the same
contract for tests and local development. Existing feedback records and legacy
feedback endpoints remain available for historical compatibility.

Production disables browser admin sign-in. The app still submits reports
with `POST /bug-reports`. Review automation connects directly to
`http://127.0.0.1:8003` on the VM with the master password. The trusted
review helper reads the private configuration for each request so rotations
take effect without updating the job. Keep credentials out of prompts and logs.

| Endpoint | Purpose |
| --- | --- |
| `GET /admin/bug-reports?status=open&limit=50&cursor=...` | Headers and `next_cursor`; maximum limit 100. Status defaults to `open`; use `all` for every status. |
| `GET /admin/bug-reports/{id}` | Complete private report and evidence. |
| `POST /admin/bug-reports/{id}/authorization` | Record Yoav's per-report decision from trusted automation. Requires authenticated VM automation and both optimistic guards. |
| `POST /admin/bug-reports/{id}/assessment` | Save an investigated report's score and rationale without changing its status. |
| `POST /admin/bug-reports/{id}/status` | Update review status, notes and fixing commit. |

Status updates accept `status`, `resolution`, optional `commit`, optional
`expected_status` and optional `expected_updated_at`. Status is `open`,
`handling`, `escalated` or `handled`. Resolution notes are at most 20,000
characters and required for `escalated` and `handled`. Optimistic expectations
are checked transactionally; a stale update returns 409. The backend records
the reviewer and change time. Handling a report preserves its evidence.
Status updates also accept `changes_summary`, up to 2,000 trimmed characters,
describing the actual code or game-logic changes in a few sentences. Omitting
this field preserves the previous summary.

New reports start open
(unhandled). An explicit approval is visible while the report waits for work.
Handling without a fixing commit is in progress. Recording a verified push to
`main` while handling saves the release commit and timestamp; the report stays
in the queue. After checking production, a status update with
`rollout_verified: true`, `status: handled`, and the verified commit saves the
rollout timestamp. A closure without a rollout, such as a no-change decision,
stays labeled Handled. Older records keep their existing status without
backdating rollout verification.

Reports have three admin review fields: `score` (an integer from 0 through 10,
or null until assessed), `score_rationale` and `changes_summary`. New and legacy
unassessed reports are not assigned a zero. Public submissions cannot supply
these fields. The private API returns the assessment and actual changes
separately from the resolution and evidence.

Assessment requests require `score`, a nonempty `score_rationale` of at most
2,000 characters, and both `expected_status` and `expected_updated_at`. Boolean,
fractional and string scores are rejected. The transaction checks both guards
and preserves status, resolution, commit and submitted evidence. Assessment
updates the review timestamp, so fetch the report again before a later status
change. Recording an assessment does not authorize implementation.

## Feedback handling on the review VM

Open **Build** at the bottom of the Portal menu to submit a bug, suggestion or game proposal. The report button links here after submission. Signed-in players and guest accounts can browse their own reports by submission date, open the original screenshot, read state changes and reply. Reviewer messages and state changes also appear in the player's notification inbox and link to the conversation. Signed-out legacy submissions have no account history.

All Build conversations use the report queue and its existing ownership,
attachment, notification and deletion checks. The worker rechecks identity
and trust on every turn. Only authenticated trusted manual requests go directly
to a full-access agent. When that agent recognizes a game creation or edit it
returns `delegate_game` before doing the work. The worker records the authenticated
reporter and version in its private queue and passes the conversation to the
same isolated builder. A manual trusted handoff automatically authorizes
requested changes to one game, including major rule changes and necessary
reusable platform support. The platform reviewer still verifies the bounded
proposal independently. After verified deployment the worker resumes the game.
The service checks current trust at admission and again during publication.
The handoff gives the builder no additional tools or account access.

All other requests use the isolated game builder through
the admin-only versioned build job. Its tools provide read-only tracked source,
the public catalog, search and scoped game APIs. It receives only its own report
and conversation. An approval never upgrades an account or resumes an old agent.

Without trusted delegation, the restricted agent may publish a nonduplicate new game or a beneficial UI edit.
It can also make [small reviewed corrections](build-mechanics.md#reviewing-changes-to-an-existing-game)
to server code, descriptions, rules and translations. Uncertain requests pause for a trusted decision. Game work stays
bound to one game. Missing APIs must be reusable. The trusted platform reviewer
receives a separate proposal.txt containing kind (bug or feature), major and
summary. Both workers enforce a 1,024-byte UTF-8 limit for the whole file.
Verify improvements independently and seek approval for major or uncertain work.
Direct reviews for trusted manual requests allow automatic context compaction.
They retain the complete paginated conversation in the private evidence file,
including corrections beyond turn 128. A fresh trusted review can continue
after an earlier limit notice. The hourly audit snapshot remains bounded.

After verification, a waiting game can resume in isolation. All conversations can
continue after compaction or an old limit notice. A fresh isolated session sees
the initial request and up to 32 recent turns, with omissions marked. The
host retains the game binding separately. A security review must read its full
input in one context. Discard and retry a compacted review.

Before adding an approval, the review worker checks all pages of pending
proposals. Matching requests share one review. It closes the duplicate with
a private reference to the original and keeps each report's evidence separate.
Automatic bug proposals can match despite wording differences. Independent
game changes and builds waiting to resume keep their own decisions. No
approval or decline transfers from one report to another.

Trusted accounts see **Approvals** in the Portal menu, with a red count of pending proposals. Each proposal includes a summary and a link to its report, screenshot, attachments and conversation. Reviewers can approve or decline from either view. A decision resumes the report's agent and removes the proposal from the queue. The review worker sends Yoav one email per proposal still pending after 72 hours.

The hourly evaluator checks operational metadata for all runs. For manual reports
from signed-in, currently trusted accounts (including the verified owner), it
can also compare the original text, investigation and status with up to 128
recent conversation turns. The private automation endpoint
`GET /admin/bug-reports/{identifier}/audit` checks the reporter's identity and
current trust for each batch. Approval of a proposal grants no report access.
Automatic, deleted, guest and untrusted reports stay metadata-only, as do
failed lookups. The audit never receives account details, attachments,
screenshots or diagnostic bundles through this endpoint. The worker removes
the read-only text snapshots with the temporary checkout after each batch.

In the hourly activity packet, event IDs and creation times give the event order. Attempt totals, due times, priorities, and finish and delivery timestamps describe the job at the packet snapshot. A scheduled run with a future due time is waiting by design. Eligible background work can wait for another background run because dispatch reserves capacity for live arrivals. A review-start event marks worker processing, which can include API polling or resuming a prepared result.

When the Build poll returns HTTP 404, the worker records the first short retry in that episode and labels the later transition to capped backoff if the failure persists. The short retries are spaced 30 seconds apart. The activity identifies the failing worker operation. Establishing why the endpoint returned 404 requires separate operational evidence.

Manage account trust with `python3 ops/bug-reports/reporter_trust.py USER_UUID on` or `off`. The private backend settings `bug_reports.feedback_owner_id` and `feedback_approval_thread` still identify the verified owner account and the worker's authorization scope. Open the queue at `/portal#approvals` or a pending proposal at `/portal#approvals=REPORT_ID`.
