# Portal analytics

Open **Analytics** at the bottom of the menu with a trusted reviewer account.
The same permission as Approvals is checked on every report request. A shared
link to `/portal#analytics` opens a fresh seven-day live-user graph.

Choose one metric and at most one breakdown. Actions and Page views start
grouped by action and page respectively. Choose an individual action or page
to see it by platform, country or trust. Country is the region in the device
locale. It can differ from the user's location. Older apps can have unknown
dimensions and do not report page views.

Time presets follow the current minute. The date fields set a fixed range
in local time, including both selected minutes. Any ordered dates work.
The arrows move by a whole range. Times before collection started and
future minutes have no samples. Drag on the plot to read a point. The buttons zoom around
the selected point. Lines are ranked by the table total over the whole range.

Tap a line or its legend button to isolate it. Tap other legend buttons to
add lines, or tap a selected line or button to remove it. Removing the last
selection shows all lines again. The vertical scale follows the visible
lines. Selections survive zoom and refresh while the series remain in the
top ten. Changing metric or breakdown clears the selection. The table
always includes every group.

- **Live users** counts accounts with a green dot at each minute sample.
  Multiple sessions count once, with the latest heartbeat's dimensions.
  Wide graph intervals show the highest sample. The table sums minute
  counts in user-minutes and also estimates distinct accounts.
- **Unique users** estimates distinct accounts per graph interval and
  across the entire table range. An account that changes platforms can
  appear in both platform rows. Choose No breakdown for the overall union.
- **Actions** counts accepted chat messages, audio and video call starts,
  multiplayer games going into play, and the first cloud save of a pass
  and play or computer game. Offline starts appear when synced. Match
  starts use the account and client that triggered the start.
- **Page views** counts signed-in page visits in updated clients. Navigations
  shorter than 250 ms are skipped. Only the screen type goes to analytics.

The current minute is provisional. There is no historical log backfill.
A missing minute has no sample. A measured minute with no activity counts
as zero. The server groups samples into at most 360 intervals starting at the selected
minute. A few days use hourly points, a month uses 24-hour points, and more
than 360 days use multiples of 24 hours. Tables use the full range regardless
of graph resolution.

## New users

Both views include two additional tables for the selected minutes, independent
of the graph metric and breakdown. They count surviving accounts created in
that range, including guests. Shared store review accounts, deleted accounts
and merged aliases are excluded. The surviving account keeps its creation date.

- **User acquisition** assigns each account to one source using the original
  signup event. Direct means no valid invitation was recorded at signup on
  web or in the app. Opening an invitation later leaves that source unchanged.
  Missing or reconstructed signup records are shown as Unknown.
- **Verified logins of new users** shows the methods those accounts have
  linked now. Multiple identities with the same provider count once. A user
  with both Apple and Google counts in each row, so percentages can add up
  to more than 100%. Both tables use total new users as the denominator.

A separate background worker pages through recent recruitment nodes by
creation date and batch reads their signup and account records. The in-memory
projection holds only hashed account keys, signup minutes, sources and method
names. Committed account changes update it without additional database writes.
The tables appear once this worker has finished loading. For earlier dates,
a bounded query reads older signups through the minute before the cache
begins. Signup records can predate the first graph samples.

## Storage and operations

The active server owns the analytics collection. A worker loads the last
week newest first and writes completed minutes off the gameplay thread.
The private Firestore collection `<namespace>_portal_analytics` packs 15
minutes per compressed block, splitting large blocks across documents.
Each minute contains group totals and a 64-byte HyperLogLog sketch per
nonempty group. The server merges registers by maximum for each interval
and again over the full range. A single account can only raise a register
once across repeat visits. The estimate is bounded by observed live peaks
and user-minutes. The nominal relative standard error is about 13% for
large groups. Live samples and action counts use ordinary counters.
During a server handoff, the higher live count per group represents the
split minute and both partial sketches contribute to the union.

The worker converts older per-account samples to summaries as it warms.
The transient heartbeat window deduplicates online accounts in memory.
Persistent summaries omit account keys, connection times and individual
dimension tuples. Sketches are sensitive and stay server-side. The server
uses a separate random HMAC key in a mode-0600 `.analytics.key` file next
to the configuration file or local data file. Preserve it privately across
host moves to avoid counting returning accounts twice.

Local JSON deployments use a sibling `.analytics.sqlite3` database.
Shutdown saves the partial minute for the next process. A crash can lose
the unflushed interval.

Each counter stores independent totals for each breakdown. No chat content,
call media or page parameters are recorded. The report endpoint `GET /users/me/analytics` returns
aggregates. Recent reports read from RAM. Historical reads page through
the selected older blocks on up to two background threads. Long requests
return `warming` while the client polls for completion. The optional `start` and `end` are inclusive Unix
minutes. The graph receives points for at most ten series.
