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
in local time. Tap or drag on the plot to read a point. The buttons zoom
around the selected point. Lines are ranked by the table total over the
whole range. The table includes every group.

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
