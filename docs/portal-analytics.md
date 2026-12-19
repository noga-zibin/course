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
in local time. Drag on the plot to read a point. The buttons zoom around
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
  counts in user-minutes and also shows distinct accounts.
- **Unique users** counts each sampled account once per graph interval and
  once for the entire table range. An account that changes platforms can
  appear in both platform rows. Choose No breakdown for the overall union.
- **Actions** counts accepted chat messages, audio and video call starts,
  multiplayer games going into play, and the first cloud save of a pass
  and play or computer game. Offline starts appear when synced. Match
  starts use the account and client that triggered the start.
- **Page views** counts signed-in page visits in updated clients. Navigations
  shorter than 250 ms are skipped. Only the screen type goes to analytics.

The current minute is provisional. There is no historical log backfill.
A missing minute has no sample. A measured minute with no activity counts
as zero. The graph combines minutes into up to 360 intervals.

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
The tables appear once this worker has finished loading.

## Storage and operations

The active server owns the analytics collection. A worker loads the last
week newest first and writes completed minutes off the gameplay thread.
The private Firestore collection `<namespace>_portal_analytics` packs 15
minutes per compressed block, splitting large blocks across documents.
Expired blocks are removed after all their minutes leave the window.
Local JSON deployments use a sibling `.analytics.sqlite3` database.
Shutdown saves the partial minute for the next process. A crash can lose
the unflushed interval.

Each counter stores independent totals for each breakdown. Only live
presence samples keep pseudonymous account keys, last-seen seconds and the
three dimension values. No chat content, call media or page parameters
are recorded. The report endpoint `GET /users/me/analytics` returns
aggregates from RAM. Its optional `start` and `end` are inclusive Unix
minutes. The graph receives points for at most ten series.
