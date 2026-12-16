# Historical web portal offline behavior

For current offline play and synchronization, see the [match contract](match-kinds.md).

## Offline behavior

- The service worker saves only the portal shell and its explicitly listed assets.
  It does not intercept backend/auth responses, builder pages, or other frontends.
- `/portal` redirects to `/static/portal.html` after the worker is installed.
  This URL is within the existing `/static/` worker scope, requiring no new server
  endpoint or `Service-Worker-Allowed` header. Use this address for offline reopening.
- Match lists, individual matches, exact game versions, and names are saved per
  account on this device. The existing Auth component retains login credentials;
  neither game JavaScript nor the worker receives credentials.
- Computer and pass-and-play matches belong privately to their signed-in owner.
  Each action saves locally first; reconnect uploads the complete match snapshot
  and history to the cloud, including matches finished offline.
- Real match moves normally are persisted before submission, with `expected_move_count`.
  Only the user's current turn, or a computer turn they can act for, is available.
  Other remote humans' turns cannot be played offline.
- If a new move cannot be saved because storage is full, the portal can submit it
  directly while online only if the match has no saved queue or conflict. A lost
  acknowledgement is reported as an unknown outcome; refresh the match before
  trying again. A move made offline still needs durable storage and is rejected
  if it cannot be saved. Existing unsynced work is never evicted to make room.
- Reconnection checks authoritative state and move history. A lost acknowledgement
  is matched against the same author's state and turn set, avoiding duplicate moves.
  Conflicts preserve the local branch and require explicit resolution. Download
  queued moves before choosing **Use server version**; an archive also remains
  in device storage.
- Web Locks serialize portal mutations between tabs. Network requests time out
  and queued moves retry with backoff.
- Open **Device storage** in the sidebar for per-account byte sizes
  (UTF-8, not characters), cached-response, queue, practice and archive
  sizes, the five largest cached responses, the eviction order and next
  entry to evict, queued moves and practice broken down per match, totals
  for every account on this device, other saved data on this origin
  (accounts, language), the service-worker shell cache size, and
  the browser's estimated total origin usage and quota when available.
  **Clear recoverable cache** removes only that account's refetchable
  responses; queued-match snapshots, local practice game code, queues and
  archives remain. It does not clear other accounts, service worker assets,
  or other site data. One recoverable response can also be removed
  programmatically (`PortalOffline.deleteCached`); the panel itself has no
  per-entry delete button yet.
- Each account's data is stored per key instead of one JSON value
  (`game-platform.portal.v1.<id>.meta` manifest,
  `.recency` for the single least-recently-used order, `.r.<path>` per
  cached response, `.q.<id>` per queued-match list, `.c.<id>` per conflict,
  `.l.<id>` per local practice match, plus archives, archived matches and
  the selected match). A legacy single-JSON blob migrates once on first
  read and is kept untouched as a backup; a corrupt or missing piece only
  loses that piece, and a manifest whose own write failed is rebuilt by
  scanning the pieces. Unchanged pieces are not rewritten. A failed write
  never deletes durable pieces the manifest still lists, and a response
  dropped to free quota is deleted before the response writes that need
  the room.
- Recoverable responses are evicted least-recently-used first at a
  one-MiB (UTF-8 byte) budget or on quota failure; entries never touched
  evict first. Recency is one ordered record (oldest first, at most 1,000
  entries, monotonic clock), touched on read and merged on write, so
  concurrent tabs no longer keep separate orders. The protected data
  can exceed this limit. The service worker retains at most 50 recently
  used avatars (a hit moves the entry to the newest end) and will return
  successful network responses even if caching fails. Its install now
  installs each shell asset individually, so one failed asset leaves a
  partial shell and a warning instead of no offline shell at all.
- Browsers that deny localStorage entirely no longer brick the portal:
  the boot probe falls back to an in-memory store (and Auth keeps the
  login in memory for the page load), reads return empty state with a
  "Device storage unavailable; online play still works" notice, and
  caching failures never fail the page. If a new move cannot be saved
  because storage is full, the portal submits it directly while online
  only if the match has no saved queue or conflict. Writes that the
  server operation has already survived (recording a conflict, resolving
  one, archiving a deleted match, ending practice) report instead of
  throwing. Browser eviction or clearing site data can still remove all
  local work; offline durability cannot be guaranteed in those
  circumstances. A login kept only in memory does not survive a reload,
  and a corrupt legacy blob cannot be salvaged (its backup is kept for
  inspection). Real Safari private-mode behaviour is still untested.
- The portal alone accepts legacy null end-turn messages, fixing the old
  TicTacToe end-move compatibility issue without altering shared GameFrame code.

Storage is browser-local and finite. Clearing website data removes cached games,
local practice, and unsynced moves. External network dependencies inside third-party
games are not automatically mirrored..
Offline readiness of arbitrary catalog games must be verified individually.
