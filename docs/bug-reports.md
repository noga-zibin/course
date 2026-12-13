# Player bug reports and feature requests

The bug icon is available on every BuildPlay web HTML page, including admin and
sign-in pages, and in the native Portal. It opens a manual bug or feature report.
The Portal's persistent icon replaces the old feedback category picker and
its game, match, user and footer entry points. The icon floats at the top left
outside matches. Each match starts with a top row containing the bug control,
full screen, match menu and history controls. The row reserves its own space
above the board. Its status shows whose turn it is, when the match is finished,
or the move number during replay. End returns to the live position, and history
controls are disabled when they have no effect. Drag the row or use Full screen
to free that space for the board. The floating control then shows the bug and
Exit full screen buttons and can be dragged clear of other controls. The
closable menu dialog contains the game name, players, current turn,
instructions, navigation and leaving controls. Opening it preserves the
board's size and position.
Its position stays within the visible screen and follows the user across app
screens and dialogs during the session. The bug icon captures the
current screen before opening the reporting dialog. The dialog previews the
attachment and accepts one description of a bug or feature request.
Native draft editing stays inside the displayed form, without relaying every
controlled input value through the modal overlay. The report adjusts around
the keyboard, and an unsent draft survives closing and reopening the dialog.
A successful submission clears only its submitted text, preserving newer edits
made before the response arrives.

Other web pages use the same glyph in a draggable bottom-right control.
Embedded pages share their parent's control and forward unexpected errors only
to a same-origin parent. Once the Portal mounts, its existing reporter takes
over from the early web recorder, keeping one visible icon.

Web screenshots use `html-to-image` to rasterize the visible viewport and
preserve nested scroll positions in the rasterized copy. Password
inputs and elements marked `data-private` are excluded, along with the bug
control. Native builds use `react-native-view-shot` to capture the current
window. Images are compressed to JPEG and limited to 500,000 data-URL characters.
Some browser or native rendering surfaces can prevent capture. Capture times
out after eight seconds; the dialog
explains the failure and still permits a text-and-diagnostics report. Users
review the preview before sending; visible non-password content can appear in
the screenshot.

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
when the user selects Send. Unexpected client errors, including uncaught errors
and unhandled promise rejections, automatically submit recent diagnostics and
the authenticated account identity when available. Native Fetch and
XMLHttpRequest also report HTTP 4xx and 5xx responses. The web service worker
reports same-origin Fetch and XMLHttpRequest failures from controlled pages.
Both web and native reporting skip HTTP 404 responses.
The page recorder covers requests made before the worker takes control and
cross-origin responses whose status is accessible to JavaScript. These HTTP
reports include the method, sanitized URL path and status. Browser navigations,
opaque responses and connection failures without an HTTP status are excluded.
Automatic reports never
capture a screenshot, open a dialog or require an action from the user.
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
contain private information. Reports are private admin data. Their bodies do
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
operator-verified canonical owner/student account IDs from both quota counters.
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
New reports persist the source flag; historical reports default to manual.
The admin review page labels and filters manual versus automatic reports.

The query store keeps report headers in `bug_reports` and immutable screenshot
and diagnostic payloads separately. Queue listings read bounded pages of
headers and do not download screenshots. In-memory storage uses the same
contract for tests and local development. Existing feedback records and legacy
feedback endpoints remain available for historical compatibility.

Admin endpoints accept an authorized course Google session. Unattended API
automation uses the configured master password through HTTP Basic. The
following endpoints are available to admins.

| Endpoint | Purpose |
| --- | --- |
| `GET /admin/bug-reports?status=open&limit=50&cursor=...` | Headers and `next_cursor`; maximum limit 100. Status defaults to `open`; use `all` for every status. |
| `GET /admin/bug-reports/{id}` | Complete private report and evidence. |
| `POST /admin/bug-reports/{id}/authorization` | Record Yoav's per-report decision from trusted automation. Requires the master password through HTTP Basic and both optimistic guards. |
| `POST /admin/bug-reports/{id}/assessment` | Save an investigated report's score and rationale without changing its status. |
| `POST /admin/bug-reports/{id}/status` | Update review status, notes and fixing commit. |

Admin HTML documents require Google sign-in only at
`/admin/login`, including direct static admin pages and API documentation pages.
The verified Google subject identifies the platform account, and its verified
email must exactly match the fixed `admin_google_emails` list in the VM's
server configuration. This list was extracted from the instructor, institutional
and personal emails in the course roster. Authorization never fetches or
refreshes the spreadsheet. Names never authorize access; an empty list denies
all browser admin access.
The email is saved with that identity. A remembered Portal account or matching
display name does not satisfy this browser gate. The opaque admin session uses
a Secure, HttpOnly, SameSite=Strict cookie, expires after eight hours and is
invalidated by server restart. Signing out calls `DELETE /auth/admin-session`.
The admin interface has no master-password prompt. Browser API requests require
the course Google session as well; cached Basic credentials do not substitute
for it. API automation uses `master_password` from the server configuration.

Status updates accept `status`, `resolution`, optional `commit`, optional
`expected_status` and optional `expected_updated_at`. Status is `open`,
`handling`, `escalated` or `handled`. Resolution notes are at most 20,000
characters and required for `escalated` and `handled`. Optimistic expectations
are checked transactionally; a stale update returns 409. The backend records
the reviewer and change time. Handling a report preserves its evidence.
Status updates also accept `changes_summary`, up to 2,000 trimmed characters,
describing the actual code or game-logic changes in a few sentences. Omitting
this field preserves the previous summary.

The admin page shows the report's workflow stage. New reports start open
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
these fields. The private admin page displays the assessment and actual changes
separately from the resolution and evidence.

Assessment requests require `score`, a nonempty `score_rationale` of at most
2,000 characters, and both `expected_status` and `expected_updated_at`. Boolean,
fractional and string scores are rejected. The transaction checks both guards
and preserves status, resolution, commit and submitted evidence. Assessment
updates the review timestamp, so fetch the report again before a later status
change. Recording an assessment does not authorize implementation.

## Feedback handling on the review VM

The Python worker in `ops/bug-reports/feedback_worker.py` dispatches a fresh GPT-6.2 Astra session with medium reasoning for each report and each relevant reply. The API wakes its private long poll when a submission commits. A five-minute reconciliation and a scan on cursor loss recover missed arrivals. The mailbox watcher checks new All Mail UIDs every three seconds and spam every 45 seconds. Independent private SQLite cursors and unique event keys survive restarts. New submissions and replies get priority over historical and verification work.

Each invocation gets its own checkout of current main, the report ID, authenticated reporter ID (null for anonymous reports), trust policy, private evidence and the stable [instructions URL](https://github.com/yoav-zibin/course/blob/main/ops/bug-reports/report-instructions.md). Edit that file on main to change subsequent sessions. Agents have noninteractive tool approval. Product decisions use the recorded per-reporter policy. The dispatcher runs up to two report agents and reserves a slot for incoming feedback during catch-up. Each has a ten-minute deadline, a 1,200 MiB memory ceiling, no swap and 75% of one CPU. All feedback agents, including the evaluator, share a 3 GiB and 1.5 CPU ceiling.

Python validates the result, saves it privately before applying it, and compares the expected report version when writing its assessment, investigation, next steps and changes summary. A stored run UUID makes recovery after an interrupted write idempotent. The report's feedback state distinguishes pending work, pending reporter reply, pending owner decision, pending production verification, closed without a code change, and fixed and verified. Existing reports retain their original status and approval records. A reply can reopen a closed report. The first follow-up for pending work or verification is due in ten minutes. Consecutive pending checks double the delay up to one day. Verification checks use the same backoff while the published commit stays the same.

The acceptance email includes the submitted report and any original screenshot. After the receipt, investigation and rollout progress stay on the private report. If the team can complete the fix independently, the reporter gets one follow-up in that thread after live website verification. It summarizes the fix and what was verified. If work requires information from the reporter, the worker emails the specific question. A verified release can attach fresh evidence of the fix. Each contactable reporter receives an individual closure message. Verified email addresses come from the report service. Anonymous or automatic reports without a correspondence address retain the explanation on the report. Receipts, decisions and outcome messages use the [shared Gmail outbox](outbound-mail.md). The durable outbox retries independently of investigation. Incoming owner decisions require verified signed mail bound to the original proposal. Unclear owner answers prompt a clarification.

Install or update from a persistent checkout with the original private state and credential source:

```sh
python3 ops/bug-reports/install.py --server-config /path/to/private/report-service-config.json
systemctl --user status buildplay-feedback.service
systemctl --user list-timers buildplay-feedback-evaluation.timer
```

The installer preserves the authorization scope and owner/student identity pins for the same repository and API. It disables the old hourly intake timer. The separate hourly evaluator compares submissions, replies, outcomes and delivery records, checks failed attempts, and can publish process corrections and queue reports for another review. Completed audit packets advance a durable cursor. Private evidence stays in the worker state directory. Review instructions take effect on the next fresh checkout. Reinstall and restart the service for changes to its Python implementation.

When pending reviews repeat every ten minutes, compare their run UUIDs, inputs and attempt counts. Distinct completed runs with zero failed attempts and a queued successor indicate scheduled follow-ups. If consecutive inputs contain only the report version, inspect the installed worker with `systemctl --user show buildplay-feedback.service -p ExecStart -p ExecMainStartTimestamp`. Check the file named by `ExecStart` for `pending_delay` and compare its checkout revision with the backoff change in `4c7f22c6`. Record any required worker rollout separately from the report's verification blocker. A queued successor already owns the next check.

After updating the persistent checkout and restarting the service, use new scheduling records to verify the rollout. An already queued job keeps its original input. If it contains only the version and returns pending again, its successor should carry `pending_delay` of 600 seconds. A further consecutive pending result should schedule 1,200 seconds, doubling up to one day.

Use `python3 ops/bug-reports/reporter_mail.py trust USER_UUID on` or `off` on the review VM to change a canonical account's standing approval.
