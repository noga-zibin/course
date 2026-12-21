# Match kinds, ownership and cloud saves

Every match has a persisted `match_kind` field. Use this field for permissions,
sharing, notifications and UI labels; internet availability is not a match kind.

| `match_kind` | People and seats | Access | Sharing and alerts |
| --- | --- | --- | --- |
| `computer` | Exactly one human seat belonging to the owner, plus one or more computer seats | Owner controls all moves | Public spectator link, no opponent alerts |
| `pass_and_play` | One or more human seats controlled through the owner's account; no computers | Owner controls all moves | Public spectator link, no opponent alerts |
| `multiplayer` | Human accounts only; no computer opponents or timeout substitution | Shared human multiplayer match | Share the invite to bring players into the lobby; normal multiplayer notifications and alerts apply |

Computer and pass-and-play matches are also called **single player** because
only one account owns and controls the match. Passing a device to another person
does not add another account or turn the match into multiplayer. A one-seat solo
game uses `pass_and_play`. Guest accounts are accounts too; create or select an
account before starting any match.

## Save and reconnect contract

Save every accepted action durably on the device before submitting its cloud
write. A successful local save lets a single-player match continue through any
number of turns, computer replies, device handoffs and restarts without internet,
provided its pinned rules were downloaded. Offline state is pending cloud data,
not a separate permanent device-only match category.

On native, single-player input updates the in-memory match as soon as the rules
accept it. While the device writes the new turn to a compact local journal, the
save status is **Saving on this device…**. Once that write succeeds, the turn
can survive a restart. A background transaction folds journaled turns into the
account snapshot. Startup replays any journal left by an interrupted transaction.
If the journal write fails, the app keeps the moves in memory, shows a storage
error and retries. Quitting before the device confirms a save can lose those moves.

On reconnect and later app starts, automatically upload pending single-player
snapshots, including finished matches and pre-existing local saves. The snapshot
contains the pinned game version, initial position, full rules state, random seed,
player identities and move history so the owner can continue from another device.
The sync endpoint bounds the expanded snapshot to 8 MB and its compressed stored
representation to 600 KB; a rejected upload preserves local work and reports the
error. Device storage is finite too. There is no single-turn
offline restriction for these matches. Retries keep the same match ID and use `cloud_revision` to avoid overwriting a
newer version saved by another device. A conflict preserves the unsynced branch
for review instead of discarding it. Show **Saved locally · waiting to sync** until
the cloud acknowledges the saved revision, then **Saved in the cloud**.

Multiplayer keeps its existing authoritative move protocol: persist the outgoing
move and its idempotency key locally, submit the owner's legal turn, and reconcile
with server history after a missing acknowledgement. A queued multiplayer move
cannot authorize turns for other accounts. Notifications and alerts apply only
to multiplayer.

Downloaded rules and cached cloud matches can be fetched again. Pending actions,
unsynced single-player history and conflict branches must not be evicted to make
room for those recoverable caches. Clearing app or browser data before sync can
lose pending work; acknowledged cloud saves can be downloaded again.

Cache writes automatically reclaim older recoverable downloads under quota
pressure. Optional downloads, navigation and access-time updates must not evict
the exact rules or history required by pending saves. If caching still fails,
keep the downloaded response usable in memory and record a bounded diagnostic
error instead of interrupting navigation or online play with a cache warning.
This fallback does not acknowledge a failed durable game or move write.

On web, if cache reclamation cannot make room for a required account save,
the Portal can commit the account snapshot to IndexedDB. It switches the
localStorage reference only after that transaction succeeds. Later reads and
writes use the same IndexedDB snapshot, including after a restart.

An owner can explicitly remove a pending or conflicted single-player copy after
confirming the action. Remove the local branch and pending intents, retaining only its ID
to keep the cloud copy hidden on this device. After a complete online match
listing, discard cached boards and histories for matches the account no longer
has. Pending offline saves and moves remain available to sync.

## API fields

`POST /matches` creates multiplayer lobbies. Its `match_kind` is `multiplayer`;
`client_match_id` lets a durable local creation outbox retry without creating a
second lobby. Save that intent before the network call. An offline-created lobby
has no usable invitation until the server acknowledges it and returns its code.
The host chooses a supported `target_player_count` of at least two. When it is
omitted, the lobby uses the pinned game's maximum. The join that fills the
target starts the match and returns its initial position. The final joiner takes
seat zero when joining on their own, and the remaining players keep their
relative order. Adding a previous opponent to an untimed, zero-token lobby
seats them immediately and keeps the host in seat zero. Direct invitations to
timed or staked matches only add a seat once the recipient explicitly joins.
The game's `newMatch` determines the opening turn. The host can start early once
the current roster is a size the game supports. If the game permits joins
after start, they can fill seats up to the chosen limit.

The random-opponent page reads the signed-in player's inclusive rating range
from `GET /matches/random-opponent/bracket?game_id=…`. The server uses the same
range when matching players. Starting computer practice or browsing another
game leaves the random-opponent lobby active. Players who were waiting receive
an in-app notification when the final player joins and the match starts.

Every cloud match has a permanent `/match/<code>` address. Share from the match
menu or the finished board. The code shown in the lobby and match menu is
the same code as in that address. On **Matches**, type it (case insensitive)
or paste the link into **Match code or link** and choose **Join match**.
Both use the normal link flow. Regular multiplayer lobbies can seat eligible
visitors. Other visitors watch the public board. A match created offline gets
its permanent address when the server first acknowledges it.

The first Play again request creates a rematch with the same rules version and
saves its ID on the finished match. Later requests from that match open the
same rematch. Use Play again on the rematch itself to start the next round.
A free multiplayer rematch starts with the original players and keeps the turn
clock setting. Random-opponent rematches keep their original seats. A
paid rematch keeps the original stake and starts only after every original
player accepts it. Opening the rematch notification or URL only shows the
request. Declining before the match starts returns any stakes already paid.

`POST /matches/single-player-sync` accepts an authenticated body
`{match: snapshot, expected_revision: number}`. New snapshots use revision zero;
subsequent writes use the last acknowledged `cloud_revision`. The snapshot's
`id` remains stable through retries. Responses and owner `GET /matches/{id}`
include `single_player_state`, which contains the complete portable snapshot.
Other accounts and anonymous callers cannot read it. List/detail responses expose
`match_kind`. `GET /matches` returns compact summaries without portable histories;
`GET /v2/matches` retains detailed owner responses for existing paginated clients.

During a rollout, a native app may precede the matching server. A missing sync
route or rejection of newly introduced creation fields keeps the durable outbox
pending and retries after backoff. These compatibility responses must not turn
valid unsent work into a permanent conflict.

The client snapshot includes `game_id`, `game_version`, `owner_user_id`,
`match_kind`, `players`, `status`, `state` (the displayed view), `logicState`
(full rules state), `practiceSeed`, `initialState`, `initialTurn`, `moves`,
`move_count`, `turn_of_player_indices`, `created_at` and the device handoff flag.
Finished snapshots can also include the game-reported `outcome`.
Only the owner seat carries the account ID; other pass-and-play seats have stable
local player IDs. These private snapshots have no competitive or token authority.

## Development and migration

- Include `match_kind` in model serialization, API detail and list responses,
  snapshots, client types and admin inspection. Keep `localMode` only as an
  internal compatibility/runtime detail, never as the privacy or save policy.
- Enforce owner-only writes and portable saves for both single-player kinds.
  Spectators receive the public board projection.
- Do not mix computers with several human accounts. Do not replace multiplayer
  players with computers on leave or timeout. Test validation walks may still
  construct computer/human combinations to exercise game logic; those are not
  live multiplayer matches.
- Single-player matches have no stake, pot or payout. Their offline snapshots
  cannot create token rewards or be promoted into a multiplayer/token match.
- Run the bounded dry-run/apply/verify commands in [match data cleanup](match-data-cleanup.md).
  Classify existing valid cloud records and persist their kind. Delete invalid
  mixed-account/computer records through the migration's normal deletion/refund
  path. Preserve a private backup and an auditable count of each outcome.
- Device-only saves can only be uploaded when that installation opens with the
  new client and its owning account. A backend migration cannot read another
  device's storage.

Authoritative behavior is implemented by the match API and Portal core. Historical
offline-practice or deployment reports describing permanent device-only matches
refer to behavior before this contract.

## Match kinds supported by a game version

A declarative game package can declare `supported_match_kinds` as a
nonempty list of distinct values from the table above. For example,
`["multiplayer"]` enables invite and random-opponent play and excludes both
private modes. A roster with one seat requires pass-and-play. Computer and
multiplayer modes require a roster of at least two seats. Omission preserves
legacy behavior. Game summaries and version details return an explicit list
when the author declares one.

Launch and save checks use the rules of the game version involved. This
preserves existing matches and pending offline saves pinned to earlier
versions when an author publishes a new policy. Multiplayer games can return
several eligible players in `turn`. Each eligible account can submit its
own move. Clients send `expected_move_count` to reject a submission from a
board that has already advanced. Computer and pass-and-play authoring
scenarios continue to require one eligible seat at a time.

## Live updates and recovery

When the server advertises `live_updates`, the foreground Portal requests a
single-use ticket with its normal HTTP credentials and optional public
`match_id` at `POST /v2/live-ticket`. The ticket expires after 30 seconds and
is sent as the first text frame on `/v2/live`. Credentials stay out of URLs.
A `ready` frame confirms that listeners are registered. Subsequent frames
contain only comma-separated change categories. Clients refetch through the
same API that enforces player and spectator views. Move submission, local
journaling and idempotency are unchanged.

The VM publishes changes after a successful transaction and cache updates.
Deadline jobs continue to use the existing VM wake timer and durable job
queue, including after a restart. A timeout wakes viewers like any other
committed board change. Read-time enforcement remains a second safeguard.

Subscriptions are local to one serving process. A deployment, network change
or backgrounded application may interrupt delivery. Clients reconcile when
the subscription becomes ready, refresh active views after ten quiet seconds,
and use their original polling intervals while disconnected. After twelve
seconds without a frame (including five-second idle heartbeats) they close
and reconnect with backoff. An old server without the capability keeps its
normal HTTP behavior. If serving from multiple independent processes, add a
shared change feed for immediate cross-process delivery.

### Conditional HTTP refreshes

The Portal sends `X-BuildPlay-Version: 0` for a first read and echoes the
response version on subsequent reads of the same resource. An unchanged
authorized view returns HTTP 204 with no body. A changed view returns 200
and its new version. The Portal keeps bounded, in-memory snapshots keyed by
server, account, locale, method, URL and request body. Missing snapshots and
older servers use full responses. In a batch the version headers are
comma-separated in request order, with `-` for unversioned positions. A
mixed batch carries a 204 row for each unchanged item. A wholly unchanged
batch has no body.

Match versions omit the platform clock sample. `X-BuildPlay-Clock` keeps
countdowns synchronized even with a bodyless response. Game state, reactions,
ratings, seats and deadlines still participate in the version. Account match
lists use the existing `/messenger/match-changes?after=…` cursor to return
only changed and removed matches. Chat and Build event cursors also remain
in use. The server still authenticates, applies deadlines and runs heartbeat
side effects before comparing the rendered JSON. This saves transfer without
bypassing permission checks or requiring a server-side response cache.
