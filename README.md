# BuildPlay

BuildPlay runs one [Portal](frontends/portal) on web, Android and iOS.
FastAPI serves the web build and APIs. Production reads and writes bounded
queries through [Firestore](docs/scaling-storage.md). Local development uses
a JSON file by default.

## Where to start

- [Run the server](#running) and [develop the shared app](docs/mobile-development-on-vm.md).
- [Install the web app](docs/pwa-install-validation.md) and understand
  [offline play](docs/offline-practice.md) and [cloud saves](docs/match-kinds.md).
- [Prepare App Store and Google Play submissions](store/README.md).
- [Author a game](GAME_DEVELOPMENT_GUIDE.md) using the
  [declarative UI](docs/declarative-games.md) and [server API](docs/server-side-game-api.md).
  The [Tic-tac-toe starter](games/declarative/tictactoe.json) is the offline example.
  Published games live in Firestore.
- [Operate the service](#vm-loopback-listener), [review reports](docs/bug-reports.md)
  and [apply production configuration changes](#production-configuration-changes).

## Layout

| File         | Contents                                                        |
|--------------|-----------------------------------------------------------------|
| `models.py`  | Immutable domain records                                        |
| `store.py`   | `Store` protocol and `InMemoryStore`                            |
| `saving_store.py` | `SavingStore`: an `InMemoryStore` saved in the background (base of the stores below) |
| `json_file_store.py` | `JsonFileStore`: `InMemoryStore` saved to a JSON file   |
| `query_store.py` | `QueryStore`: on-demand Firestore storage — paginated reads, transactional writes |
| `read_cache.py` | The stale-while-revalidate cache in front of `QueryStore`'s non-transactional reads |
| `scaling_service.py`, `scaling_api.py` | The platform layer and `/v2` routes on top of `QueryStore` |
| `scaling_tools.py` | Offline maintenance CLI for a query-store namespace (init, export, merges, reports) |
| `config.py`  | Server config, read from a JSON file                            |
| `config.example.json` | Example config with every field at its default         |
| `requirements.txt` | pip packages needed to run the server                      |
| `requirements-dev.txt` | pip packages also needed to run the tests              |
| `service.py` | `GamePlatform`: all business rules, independent of HTTP         |
| `schemas.py` | Pydantic request/response bodies                                |
| `schemas/declarative-ui.schema.json`, `declarative_ui.py` | Portable UI schema, bounded QuickJS reducer and validation API |
| `api.py`     | FastAPI routes and `create_app`                                 |
| `main.py`    | Server binary (`game_platform_server`)                          |
| `static/`    | Portal assets, legal pages, avatar metadata, backgrounds and shared scripts                 |
| `frontends/portal/` | Shared React Native + web portal and its small native modules; Expo generates the Android/iOS projects |
| `docs/ab-experiments.md` | Advertisement campaign experiment framework and workflow |
| `games/` | Offline starter only. The live catalog and its search aliases are in Firestore. |
| `data.example.json` | Example data: 8 users, Tic-tac-toe and six matches        |
| `example_data.py`, `example_data/` | How `data.example.json` is generated     |
| `tests/`    | Pytest suite, fixtures and shared helpers in `tests/helpers.py` |
| `tests/web/` | JavaScript regression tests for Portal and games            |

## API

### Authentication

Use `X-User-Id` and `X-User-Password` together for authenticated requests.
Account creation and verified login issue credentials. `GET /auth/me`
returns the authenticated account and linked logins. Never log those responses.

`GET /users/{id}` and `GET /users?ids=...` expose display names and visible
cosmetics. Only the authenticated owner gets account settings, timestamps,
merge history, user code, wallet and deletion information. The same rules
apply to reads inside `GET /batch`.

Published game packages, covers and translations are public. The Portal uses
[viewer-specific projections](docs/public-state-review.md) for spectators.
Only the owner receives a portable single-player save.

#### Token wallets

A completed Google login or successful email/phone code verification grants
1,000 tokens once per user, including when a guest links their first verified
login. Repeat logins and additional linked methods do not grant another bonus.
Existing verified accounts receive the bonus on their next verified login.
Guest login and entering or completing matches grant no tokens; paid matches
use the player's existing wallet. Account merges preserve balances and bonus
eligibility history.

#### How passwords are generated

Users don't choose passwords. The server generates each one with Python's
`secrets.token_urlsafe(16)`: 16 bytes (128 bits) from the operating system's
cryptographically secure random generator, encoded as a 22-character URL-safe string.
Treat each value as a bearer credential.

#### How passwords are stored

The server keeps each password as is (field `password` of the user), in memory and in
the data file, so it survives restarts. On every authenticated request it compares the
`X-User-Password` header with the stored password using `hmac.compare_digest`, which
takes the same time however many leading characters match, so response times don't
leak how close a guess was.

Because passwords are stored in plain text, anyone who can read the data file (or a
backup or copy of it) can act as any user. Keep the file readable only by the server's
account. Storing a one-way hash instead (for example SHA-256, which suits random
server-generated passwords like these) would make a leaked file useless for
authenticating, at the cost of no longer being able to read passwords back from the file.

#### Failures and transport

- A missing `X-User-Id`, an unknown id, a missing password and a wrong password all get
  the same 401 (`missing or invalid X-User-Id / X-User-Password headers`), so the API
  can't be used to find out which user ids exist.
- Changing another user (`PATCH /users/{id}` with someone else's id) is a 403.
- Headers are sent in plain text over HTTP, so anyone who can see the traffic can copy
  the password. That's fine for local development; anywhere else, serve the API over
  HTTPS (for example behind a reverse proxy).
- Anyone can call `POST /users`, so this is guest access rather than real login: it
  proves a request comes from whoever created the account, not who that person is.

### Third-party login

The login dialog offers the providers enabled in the [config file](#config-file).
A successful sign-in returns the same credential pair (`user_id` and `password`)
as `POST /users`. The account screen lists each linked identity separately.
For example, Google and an email code are separate logins even when they use
the same email address.

| Endpoint | Auth | Description |
|----------|------|-------------|
| `GET /auth/config` |  | Which login methods are enabled, and the Google app id |
| `GET /auth/me` | yes | Your own profile, including linked logins |
| `POST /auth/google` |  | Log in with a Google ID token `{id_token}` |
| `POST /auth/phone/start` |  | Text a login code to `{phone_number}` |
| `POST /auth/phone/verify` |  | Log in with `{verification_id, code}` |
| `POST /auth/email/start` |  | Email a login code to `{email}` |
| `POST /auth/email/verify` |  | Log in with `{verification_id, code}` |
| `POST /auth/link/browser` | yes | Link a verified app browser session with `{user_id, password}` |
| `POST /auth/link/resolve` | yes | Resolve a pending choice with `{ticket, action}` |
| `POST /auth/unlink` | yes | Remove the exact `{kind, identifier}` from your account |

When linking, pass the current account’s `X-User-Id` and `X-User-Password` headers.
A new login links directly. An existing account with zero tokens and no matches
merges immediately. If the verified account has any tokens or matches, verification
returns `merge_ticket`, `display_name` and `token_balance` without changing either
account. Keep the ticket in memory. It is single-use, expires after ten minutes
and becomes invalid on server restart. Send it as `ticket` from the same account
with one of these actions.

- `keep` discards the request and leaves the current login selected.
- `switch` returns the other account’s credentials. Sign out the previous account
  on this device and keep its saved matches separate.
- `merge` permanently combines token balances, matches and logins. The response
  identifies the surviving account and the `merged_from_user_id`.

Unlinking leaves the current session, tokens and matches in place. Signing in
with the removed login creates a new account unless the player first links it
again from the account screen. Removing a login cannot reverse a merge.

Codes are 6 digits, expire after 10 minutes, die after 5 wrong guesses, and can be
re-requested at most 5 times an hour per phone number or address. One client (IP
address) may request at most 10 codes an hour in all, and the server sends at most
1000 an hour, so a script can't loop over numbers to run up a texting bill
(over a limit: 409 `too many codes requested; try again later`). Sending needs a
provider: Twilio for texts, the shared Resend outbox for email, configured under `auth` in the
config file. With the default `log` provider the code is only written to the server log,
which is fine for development and useless for real users.

#### Merging accounts

The explicit `POST /users/{id}/merge` endpoint requires the URL account’s
credentials and the other account’s `{into_user_id, into_password}`. It performs
the merge immediately. Use the verification and choice flow above for account
linking. The stronger login method determines which account survives. On a tie,
the requested target survives. The other account becomes an alias, so its
existing credentials still work. Match ownership, seats, hidden flags and move
authors follow the survivor. Shared unfinished matches block merging.

#### Invite links (referrals)

Every cloud match has a permanent URL such as `https://buildplay.fun/match/wxyz`.
Share it from the match menu or the finished board. A regular multiplayer lobby
can seat an eligible visitor. Computer, pass-and-play and random-opponent links
let visitors watch. Paid rematches require explicit acceptance.

Opening a shared match or invitation records the match owner as the viewer's
`invited_by_user_id` when the viewer has no inviter. This works for new signups
and existing accounts, including spectators who do not join. The first valid owner
wins: later links do not replace an existing inviter. The server resolves merged
accounts and rejects self-attribution and relationships that would form a cycle.
Unknown, expired or private match links cannot assign an inviter. Opening a link
while logged out retains the match context through login or guest signup.

Inviter relationships survive account merges: references to an old inviter resolve
to the surviving account. The survivor keeps its inviter, or inherits the merged
account's inviter if it has none and the relationship remains cycle-free. Deleting
a user preserves their historical recruitment node and the original inviter
relationships of the people they invited.

### Notifications

Web, Android and iOS share a private in-app notification inbox with unread counts.
It records turns, match endings, players joining or leaving, and rematch requests. A timeout uses the ordinary match-ended notification; there is
no separate timer alert. Opening an invitation joins when a seat is available; opening a
rematch request joins the reserved rematch through the existing rematch API.

Push is optional and controlled in the account profile. Turning it off stops push
on every device while keeping the in-app inbox available. Device/browser permission
is separate: enabling push registers this device only after permission is granted.
The app offers permission once after the account's first confirmed multiplayer move
that passes its turn to another human opponent. Local practice, computer-only
opponents, failed moves and retaining the turn never trigger this prompt. The choice
is retained on the account, including after reinstalling or merging accounts.

Match invite links are shared through the device's usual sharing flow. The legacy
`POST /matches/{id}/invites` endpoint returns the match's existing link; targeted
recipient options are no longer supported. Sharing sends no platform notification.
`GET /users/me/notifications?limit=20&cursor=...` returns the newest entries, an exact
unread count and the next cursor; `POST /users/me/notifications/{id}/read` marks one
read along with older updates for the same match, chat or feedback report.
`POST /users/me/notifications/{id}/clear` dismisses that entry and all older entries
across pages. Newer arrivals stay unread. Feedback updates appear under the bell
without opening a foreground banner. The inbox retains the latest 100 entries per account and works independently of
push subscription and permission. Requests are authenticated and scoped to the caller.

The pieces:

- **VAPID keys** identify the server to the browsers' push services. Generate a pair
  with `python -m game_platform.main --generate-vapid-keys`, put the private key in
  `push.vapid_private_key` (or the `GAME_PLATFORM_VAPID_PRIVATE_KEY` environment
  variable), set `push.provider` to `"webpush"` and `push.vapid_subject` to a
  `mailto:` or `https:` contact. Rotating the pair invalidates existing
  subscriptions; browsers heal by re-subscribing on their next visit.
- **Subscriptions**: `POST /push/subscriptions` registers the browser's
  PushSubscription (upserted by endpoint: re-subscribing, or a different login on the
  same browser, updates the existing record), `GET /push/subscriptions` lists the
  caller's, and `DELETE` removes one — by id, or by `?endpoint=` (idempotent), which
  is what a browser knows. A user keeps at most `push.max_subscriptions_per_user`.
  Merging accounts moves subscriptions to the survivor; deleting a user drops theirs;
  a push service answering 404 or 410 drops the dead subscription automatically.
- **Payloads** are composed server-side and localized into the recipient's language
  (the `notify.*` catalog keys); they carry only a title, a body and the portal match
  or invitation link, recipient ID and inbox entry ID — no account credentials.
  A click focuses the portal (or opens it) at the match or request.
- **Delivery** is best-effort and off the request path: the service queues
  notifications and a worker thread sends them, so a slow push service never stalls
  requests, and a lost notification is annoying, not corrupting. `push.ttl_seconds`
  bounds how long a push service keeps an undeliverable message. With the default
  `"log"` provider, browser notifications are written to the server log instead — handy for
  development. `POST /push/test` queues a test notification to the caller, and
  `GET /push/config` tells a frontend whether browser/native push is enabled and
  which VAPID public key to subscribe with. Delivery rechecks the current account
  preference and endpoint ownership, so queued messages stop after opt-out or an
  account change.

Native apps use `expo-notifications` and the Expo Push Service. They register their
token with `POST /push/native-subscriptions`; native and browser subscriptions share
the same authenticated list/delete APIs. `push.native_enabled` enables server-side
native delivery independently of VAPID, and `GAME_PLATFORM_EXPO_ACCESS_TOKEN` supplies
an optional gateway token when enhanced push security is enabled in Expo. Delivery
tickets are checked after 15 minutes; dead device tokens are removed. Production
query mode persists these receipts and retries transient delivery failures.

Native push requires an Expo/EAS project with Android FCM and Apple APNs credentials
and a rebuilt app. The optional CI variables and secrets, CLI setup and credential
requirements are documented in [the shared app guide](frontends/portal/README.md#native-push-setup).
No Expo project or push credential is created by installing the dependency or by a
normal build; unconfigured builds keep in-app notifications and display the device's
push availability in the profile.

Browsers require a secure context: serve the site over HTTPS (localhost works
without). On iOS, push works only when the portal is installed to the home screen
(iOS 16.4+).

### Endpoints

| Endpoint | Auth | Description |
|----------|------|-------------|
| `GET /health` |  | 200 `{"status": "ok"}` when the server is up and saving data; 503 `"degraded"` when the data file can't be written. For uptime checks and load balancers |
| `POST /users` |  | Create a guest user `{display_name, locale?, invite_token?, invite_match_id?}` from an optional shared multiplayer link; returns its `password` |
| `GET /users/{id}` | optional | Get a user |
| `PATCH /users/{id}` | yes | Change your own `display_name` and/or `locale` (403 for other users) |
| `GET /i18n/locales` |  | The supported languages (see [Languages](#languages)) |
| `GET /i18n/{locale}` |  | Every text in one language: UI labels, status labels, error messages |
| `POST /users/{id}/merge` | yes | Merge this account into `into_user_id` (authenticate as this user and send `into_password`, the target's password) |
| `POST /games` | loopback | Create and publish a complete game (see GAME_DEVELOPMENT_GUIDE.md) |
| `POST /games/declarative` | loopback | Alias for creating a complete native-ready game with `declarative_ui` |
| `GET /games/declarative/schema` | | Declarative package and scene JSON Schema |
| `POST /games/declarative/validate` | optional | Execute one presentation message in bounded QuickJS, validate its scene, and return JSON without storing a game |
| `GET /games?q=` |  | List platform-owned published games that aren't deleted. `q` searches names and descriptions (every word must match, ignoring case). The list never includes code, which is most of each game; load one game in full from `GET /games/{id}` |
| `GET /games/{id}` |  | Get the latest version of a game |
| `GET /games/{id}/versions/{version}` |  | Get a specific version of a game |
| `PATCH /games/{id}` | loopback | Single game-content update API. Content fields are optional; only changed fields and their dependencies are validated |
| `DELETE /games/{id}` | loopback + master password | Delete a game |
| `POST /games/{id}/unpublish` | loopback + master password | Hide a game from the public catalog |
| `POST /bug-reports` | optional | Send a screenshot, bug or feature description and recent app diagnostics; see [Bug reports](#bug-reports) |
| `POST /feedback` | yes | Legacy feedback API `{kind, target_type, target_id?, text, page?}`; see [Feedback](#feedback) |
| `POST /matches` | yes | Create a human-only multiplayer match `{game_id, match_kind?: "multiplayer", client_match_id?, max_loss?, turn_seconds?}` (`turn_seconds`: 60, 180 or 600 for a [speed match](#speed-matches)); the caller is player 0 |
| `GET /matches?status=&game_id=` | yes | List the caller's matches (owned or seated, minus hidden ones) |
| `GET /matches/{id}` | optional | Get a match with `match_kind` and `cloud_revision`. Spectators receive the public board. Only the owner receives the portable save. Speed matches include `turn_deadline` and `server_time` |
| `POST /matches/single-player-sync` | yes | Save a private computer/pass-and-play snapshot `{match, expected_revision}`; idempotent retry, 409 on a competing cloud revision; returns owner-only `single_player_state` |
| `POST /matches/{id}/join` | yes | Take a multiplayer seat. Filling the lobby starts the match with the joiner in seat zero. |
| `POST /matches/{id}/start` | yes | Start the match (owner only); the server calls the game's `newMatch` |
| `POST /matches/{id}/leave` | yes | Leave the match |
| `POST /matches/{id}/moves` | yes | Make a move `{move, expected_move_count?}`; the server runs the game's `applyMove` |
| `DELETE /matches/{id}/players/{user_id}` | yes | Owner removes a player before the match starts (like them leaving; the stake is refunded); they can't join it again. |
| `GET /matches/{id}/moves` | optional | Projected move history. Private device history is owner-only |
| `DELETE /matches/{id}` | yes | A seated player may cancel a waiting or free match, or hide an ended match from their own list. Ongoing matches holding tokens must use the normal leave/settlement flow |
| `GET /users/me/saved-games` | yes | The caller's saved games, most recently saved first |
| `PUT /users/me/saved-games/{game_id}` | yes | Save a game (idempotent); returns the library |
| `DELETE /users/me/saved-games/{game_id}` | yes | Unsave a game (idempotent); returns the library |
| `POST /matches/{id}/invites` | yes | Return the lobby's automatically assigned invite URL (compatibility endpoint) |
| `GET /users/me/invites?match_id=` | yes | The caller's match invites, with views and who accepted |
| `GET /invites/{token}` |  | What an invite opens: the match, game and inviter, and whether it's still usable (counts a view) |
| `POST /invites/{token}/accept` | yes | Join an available seat, or return the full lobby as a spectator |
| `POST /invites/{token}/revoke` | yes | Revoke a legacy invitation. Permanent match codes stay active |
| `GET /users/me/referrals` | yes | The caller's referral stats: invites, views, acceptances, sign-ups and referred users |
| `GET /push/config` |  | Whether web push is set up, and the VAPID public key to subscribe with |
| `POST /push/subscriptions` | yes | Register (201) or refresh (200) the caller's browser subscription `{endpoint, keys, expiration_time?}`, keyed by endpoint |
| `GET /push/subscriptions` | yes | List the caller's subscriptions |
| `DELETE /push/subscriptions/{id}` | yes | Delete one of the caller's subscriptions (403 for others') |
| `DELETE /push/subscriptions?endpoint=` | yes | Unsubscribe a browser by endpoint (idempotent) |
| `POST /push/test` | yes | Queue a test notification to the caller (404 when they have no subscription) |

Game fields: `name`, `description`, `allowed_player_counts` (non-empty, distinct, each in
1..10), `allows_leave_mid_match`, `allows_join_mid_match`, `code`, and `server_code`
(required — the JavaScript the server runs for the game; see
`docs/server-side-game-api.md`).

### Game versions and deletion

- A game starts at `version` 1, and every update that changes something increments it.
  All versions are kept.
- Deleting a game sets `deleted: true` and removes it from `GET /games`, but keeps it and
  all its versions in memory because matches may use them. A deleted game can't be updated
  or used for new matches (409).

### Match rules

- Status goes `waiting_for_players` -> `ongoing` -> `over`. A match records the
  `game_version` it was created with, and that version's rules apply for the whole match,
  even if the game is later updated or deleted. Clients load that version's `code` from
  `GET /games/{game_id}/versions/{game_version}`.
- Every match has `match_kind`: `computer`, `pass_and_play`, or `multiplayer`.
  Computer matches have one human owner seat and computer opponents;
  pass-and-play matches have only human seats controlled by one owner account.
  Both support spectators. Only the owner controls the seats and portable save.
  Multiplayer contains only human accounts and uses invitations and notifications.
  All three save locally first and then to the cloud. Downloaded single-player
  games keep accepting turns offline and sync their full progress on reconnect.
  See [match kinds and cloud saves](docs/match-kinds.md) for the ownership,
  synchronization, migration and development contract.
- A move is accepted from any player whose turn it is. The client sends the game's
  own move object; the server runs `applyMove`, whose result names the set of seats
  that may move next (`turn_of_player_indices`), and a `null` turn ends the match
  (`end_reason: "finished"`).
  `expected_move_count` optionally guards against two clients submitting the same move.
- **Token stakes.** Every human's stake is taken when they join and held in the
  match's pot. The server code decides the split: the move that ends the match
  returns `payouts` totaling the pot, and the server pays them out at once. A match
  that ends any other way — the last human leaving — refunds the stakes. A speed
  match whose turn deadline passes is ended by a server timer, and its pot goes
  to the players who did not hold the turn, split evenly (refunded evenly to
  everyone only when every player held the turn).
- Leaving a waiting match frees the seat (the owner must delete the match instead). Leaving
  an ongoing match calls the game's `playerLeft` when `allows_leave_mid_match`; the
  departed seat stays inactive. Otherwise leaving ends it (`end_reason: "player_left"`).
  The match also ends if its last human leaves.
- Joining an ongoing match requires `allows_join_mid_match`; the joiner takes over the
  next available seat if the game's maximum player count allows it.
  In a paid match the joiner stakes `bet_per_player` like everyone else (it is added to
  `token_pot`); a joiner who can't afford it is turned away (409).
- Joining a paid match that hasn't started checks that the joiner can afford the stake
  (counting today's grant); it is taken when the match starts. The owner can remove a
  waiting player (the portal shows a Remove button), who then can't rejoin that match.
- A rematch (`POST /matches/{id}/rematch`) is public, holds a seat
  for each original player until they come back (others get 409 while only held seats are
  free), and starts with no stake.

### Analytics

Trusted reviewers can open **Analytics** at the bottom of the menu.
See [Portal analytics](docs/portal-analytics.md) for metric definitions,
breakdowns, time ranges and storage.

### Bug reports

Players can send evidence and follow replies in the Portal. See
[report handling and approvals](docs/bug-reports.md) for privacy, storage
and the VM review process.

### Feedback

`POST /feedback` remains available to signed-in clients. Historical feedback
and review status are available to authenticated VM automation.

### Speed matches

A match is *regular* (no time limit, the default) or a *speed* match, chosen when it's
created with `turn_seconds`: 60, 180 or 600 seconds per move (other values get a 400).
Rematches keep the setting.

- The clock starts when the match starts and restarts after every accepted move, also
  when the same player moves again (a raise and its answer, chained jumps), and when a
  person takes over a seat that has the turn. It doesn't run while the match waits for
  players or once it's over.
- A human seat that has the turn and hasn't moved by the deadline times out (every such
  seat, when several have the turn). The match ends with `end_reason: "timed_out"`;
  its pot goes to the players who did not hold the turn, split evenly (refunded
  evenly to everyone only when every player held the turn). Timeouts never create bots.
- A server timer checks the deadline; reads and moves also check the clock, inside
  the same lock as moves, so a timeout happens exactly once. A move after the deadline
  is rejected with 409 `your time to move ran out` (code `turn_time_ran_out`), also when
  it comes later from an offline queue.
- Matches return `turn_seconds`, `turn_deadline` (when the human seats with the turn run
  out of time, or `null`), `server_time` (to show a countdown even if the device's clock
  is off) and `timeouts` (`[{player_index, user_id, at}]`, the seats that ran out of time).
- Push notifications tell the human players that the match ended because time ran out.
- Games see a timed-out ending as `end_reason: "player_left"` in `state_changed` (see
  [Game API](#game-api)), so the Game API is unchanged.

### Match links and invites

Every match can be opened through its share link. Computer and pass-and-play
matches let visitors watch and reserve control of the seats for the owner. The portal lists all three kinds from
your account, including cloud-saved single-player games.
Existing matches remain available to their permitted viewers if the game is
later unpublished or deleted; `GET /matches/{id}/game` uses the same access rule
and supplies the pinned rendering package. The
[data migration](docs/match-data-cleanup.md) backfills kinds and removes invalid
legacy rosters.

- **Permanent match codes** use `<public_base_url>/match/abcd`. Every cloud
  match reserves its code transactionally. After five collisions at a given
  length, allocation tries codes one letter longer. Retired codes stay reserved.
- **Recruitment tracking**: opening a shared multiplayer match or invitation
  attributes its owner to an authenticated account with no recorded inviter.
  Signup and login carry the shared match context so this also works for new
  visitors. Existing inviter relationships are never overwritten; self-links and
  cycles are excluded. The persisted attribution includes the inviter and whether
  the link was for a chat or match. Match invitation `views` count opens, while `acceptances`
  record users who actually took seats (with `signed_up` when applicable); these
  engagement counters are separate from recruitment attribution.
  `GET /users/me/referrals` summarizes a user's own invitations and referred
  users. Merging accounts carries invitations and acceptances to the survivor.
  [Permanent recruitment and conversion history](docs/recruitment-history.md)
  preserves allocation/event evidence and inviter ancestry after account or match
  deletion. `GET /users/me/recruitment` returns your inviter chain; protected
  `/admin/recruitment/{user_id}` reports retained ancestry, with
  `/admin/conversion-funnel/events` for paginated events and
  `/admin/conversion-funnel/invites` for archived invitation allocations.

### Languages

The backend serves eight languages from Firestore. To edit the left menu,
game rows, interface text or avatars, see [live app settings](docs/app-content.md).
`GET /i18n/{locale}` returns the public catalog with an ETag. The server chooses
a language from `lang`, the authenticated account, `Accept-Language`, then English.
See [the language guide](docs/i18n.md) for the API and translation checks.

### Errors

Errors have a JSON body `{"detail": ..., "code": ...}`, plus `"params"` when the message
mentions values. `detail` is in the request's language (see [Languages](#languages)); `code`
is the same in every language. Other fields can be added later, so clients should ignore
the ones they don't know:

| Status | Meaning                                                                 |
|--------|-------------------------------------------------------------------------|
| 400    | The values don't fit the target (e.g. a player index that isn't a seat) |
| 401    | Missing or invalid `X-User-Id` / `X-User-Password`                      |
| 403    | Not allowed (e.g. not the owner, not a player)                          |
| 404    | No such user, game or match                                             |
| 409    | Invalid state transition (e.g. not your turn, match full or over)       |
| 422    | Malformed request body or query                                         |

## Running

### Requirements

Use Python 3.12 and Node.js 22 for the development setup below. GitHub CI
also checks the backend on Python 3.14. The web application must be built
before FastAPI can serve it.

### Install

The code is a single Python package that imports itself as `game_platform`, so the
directory holding it must be named `game_platform`, and you run commands from the
directory *above* it. For example:

```bash
mkdir games && cd games
git clone <repository-url> game_platform    # the directory name matters

python3 --version
python3 -m venv .venv                       # an isolated environment for the packages
source .venv/bin/activate                   # on Windows: .venv\Scripts\activate
pip install -r game_platform/requirements.txt
npm --prefix game_platform/frontends/portal ci
npm --prefix game_platform run build:portal
```

The virtual environment (`.venv`) keeps these packages separate from the rest of your
system; activate it again in each new shell before running the server. When
upgrading an existing environment from the old `quickjs` package, run
`pip uninstall quickjs` before installing these requirements.

### Runtime dependencies

The three installations have separate purposes. A server serving an existing
web bundle needs only the first one for normal play, chat and cloud saves.

| Environment | Install | Purpose |
|---|---|---|
| Core | `requirements.txt` | API, storage, game rules, login, push and metrics |
| Agent | `requirements-agent.txt` | Process private images and PDFs for Build and feedback |
| Operations | `requirements-ops.txt` | Optional video and screenshot diagnostics for device benchmarks |

For local agent attachments, run these commands from the directory containing
`game_platform`. Use the absolute interpreter path so the server can start the
worker from any directory.

```bash
python3 -m venv .agent-venv
.agent-venv/bin/python -m pip install -r game_platform/requirements-agent.txt
export BUILDPLAY_AGENT_PYTHON="$PWD/.agent-venv/bin/python"
```

The server passes one attachment per process over private pipes. It handles
plain text directly. The worker loads Pillow and PDFium without the server
environment or credentials. The development test environment also installs
the agent dependencies and defaults to its own interpreter. Codex and Git
are external programs for authoring. Visual reviews run Node, Playwright
and Chromium in the separate audit installation. Leave the builder account
unconfigured on a core-only host.

Install `requirements-ops.txt` in a separate diagnostics environment only
when analyzing recordings. Server monitoring and maintenance scripts use
system tools such as `gcloud` and `gh` separately. Profilers are optional
operator tools.

On the production VM, `deploy/sync-runtime.sh` prepares a fresh core environment
when the manifest or installed packages change. It prepares the agent
environment only when the builder account file is populated. Each staged
server gets its own copies so an update cannot change an active worker's
imports. Keep local operator tools out of these managed environments.

### Run

Still in the directory above `game_platform`, with the virtual environment active:

```bash
cp game_platform/config.example.json config.json   # then edit config.json as needed
python -m game_platform.main --config config.json
```

The server logs `Uvicorn running on http://127.0.0.1:8000`; open
<http://127.0.0.1:8000/portal> to play (see [Pages](#pages)). Stop it with Ctrl+C,
which also saves any pending changes to the data file.

The server starts with no data. To start with the [example data](#example-data)
instead (8 users, Tic-tac-toe and six matches), copy it to the data file before starting:

```bash
cp game_platform/data.example.json ~/.local/share/game-platform/data.json
```

- Without `--config`, every setting takes its default (see [Config file](#config-file)).
- `--print-config` prints the effective config with the master password blank and data file path resolved, and
  exits; use it to check what a config file means.
- `python -m game_platform.main --help` lists the options.

### Config file

The config file is JSON. Start from `config.example.json`, which lists every field at its
default; any field can be left out to keep its default. Unknown fields and invalid values
stop the server at startup with an error naming the field.

| Field                             | Default                                  | Meaning |
|-----------------------------------|------------------------------------------|---------|
| `server.host`                     | `"127.0.0.1"`                            | Interface to listen on; use `"0.0.0.0"` to accept connections from other machines |
| `server.port`                     | `8000`                                   | Port to listen on |
| `server.keep_alive_timeout_seconds` | `3600`                                 | How long an idle connection is kept open; see below |
| `server.cors_allow_origins`       | `["*"]`                                  | Origins whose pages may call the API from a browser. Use `[]` when a reverse proxy (Caddy, nginx) already adds CORS headers: if both do, responses carry two `Access-Control-Allow-Origin` headers and browsers reject them |
| `server.public_base_url`          | `""`                                     | The site's public address (e.g. `"https://buildplay.fun"`) that invite links point to. Empty uses the address each request came to, which behind a load balancer (e.g. Google Cloud) or reverse proxy may be `http://` or an internal host, so set it in production |
| `data_file.path`                  | `"~/.local/share/game-platform/data.json"` | Where all data is saved. `~` is expanded, and a relative path is relative to the config file's directory |
| `data_file.save_interval_seconds` | `1.0`                                    | After a change, the data file is rewritten at most once per this many seconds. `0` writes after every change |
| `data_file.backup_interval_seconds` | `3600.0`                               | Copy the data file to `<path>.backups/data-<UTC time>.json` at most this often (checked when the file is written). `0` turns backups off |
| `data_file.backup_keep`           | `48`                                     | How many of the newest backups to keep |
| `firestore.enabled`               | `false`                                  | Save the data in Firestore instead of the data file; see [Firestore](#firestore) |
| `firestore.project_id`            | `""`                                     | Google Cloud project; empty uses the project of the server's credentials |
| `firestore.database`              | `"(default)"`                            | Firestore database id |
| `firestore.namespace`             | `""`                                     | The query schema's namespace inside the database; required when Firestore is enabled |
| `firestore.allow_default_database_query` | `false`                             | Explicit opt-in to run the query schema in the `(default)` database |
| `debug_tools` | `true` | Serve the portal, static assets and operational tools (see [Pages](#pages)) |
| `log_level`                       | `"INFO"`                                 | `"DEBUG"`, `"INFO"`, `"WARNING"` or `"ERROR"` |
| `translation.*`                   | `"provider": "off"`                      | Translate games' own texts with Google Translate, on first use (see [docs/game-translation.md](docs/game-translation.md)); `google_api_key`, `daily_character_limit` |
| `monitoring.*`                    | see `config.example.json`                | JSON logs, a log file for the Ops Agent, and the thresholds for alerts (slow requests, sign-up floods, memory...); see [docs/monitoring.md](docs/monitoring.md) |
| `auth.google.client_id`           | `""`                                     | Google OAuth client ID for the website (empty disables Google login). Create one in Google Cloud Console > APIs & Services > Credentials, type "Web application", with the site's origin as an authorized JavaScript origin |
| `auth.sms.provider`               | `"log"`                                  | `"log"` writes codes to the server log; `"twilio"` texts them |
| `auth.sms.twilio_account_sid`     | `""`                                     | Twilio account SID |
| `auth.sms.twilio_auth_token`      | `""`                                     | Twilio auth token |
| `auth.sms.twilio_from_number`     | `""`                                     | Twilio number texts come from, E.164 (e.g. `"+15551234567"`) |
| `auth.email.provider`             | `"log"`                                  | `"log"` writes codes to the server log; `"resend"` queues mail in the [shared outbox](docs/outbound-mail.md) |
| `push.provider`                   | `"log"`                                  | `"log"` writes browser notifications to the server log; `"webpush"` delivers real Web Push messages (see [Notifications](#notifications)) |
| `push.native_enabled`             | `true`                                   | Deliver registered native tokens through Expo; app builds also need FCM/APNs credentials |
| `push.expo_access_token`           | `""`                                     | Optional Expo gateway token; prefer `GAME_PLATFORM_EXPO_ACCESS_TOKEN` |
| `push.vapid_private_key`          | `""`                                     | VAPID private key, from `--generate-vapid-keys`; needed for `"webpush"`. Prefer the `GAME_PLATFORM_VAPID_PRIVATE_KEY` environment variable over storing it in this file |
| `push.vapid_subject`              | `""`                                     | Operator contact push services require with VAPID: a `mailto:` or `https:` URL; needed for `"webpush"` |
| `push.ttl_seconds`                | `86400`                                  | A push service drops a notification it couldn't deliver after this many seconds |
| `push.max_subscriptions_per_user` | `10`                                     | Each user keeps at most this many subscriptions; extra ones replace the oldest |

For example, to serve other machines on port 45123 and keep the data next to the config:

```json
{
  "server": {"host": "0.0.0.0", "port": 45123},
  "data_file": {"path": "data.json"}
}
```

`server.keep_alive_timeout_seconds` matters behind proxies. A browser or proxy keeps a
connection open between requests and reuses it. uvicorn's own default closes idle
connections after 5 seconds, which is shorter than a person's pause between clicks, and a
proxy that doesn't notice the close and doesn't retry then fails the next request, often
with an error like `Connection closed by remote host`. The default of an hour outlives
any idle connection a browser keeps.

### Data file

The data file holds everything: users (including their passwords), every
version of every game, which games are deleted, all matches with their moves, and
web push subscriptions, invites (with their referral records), and each user's saved
games and referrer. Its layout is
`{"format_version": 1, "data": {"users": [...], "game_versions": [...], "deleted_game_ids": [...], "matches": [...]}}`.
`format_version` is for incompatible layout changes after launch.

- At startup the server reads the whole file into memory. If the file doesn't exist, the
  server starts empty and creates it (and its directory) on the first change. If the file
  exists but can't be parsed or has another `format_version`, the server refuses to start
  rather than overwrite it.
- While running, requests are served from memory. After a change, a background thread
  rewrites the whole file, at most once per `data_file.save_interval_seconds`, so a burst
  of changes costs one write. Reads never write, except `GET /invites/{token}`, which
  counts a view for the inviter's referral stats.
- Each write goes to `<path>.tmp`, which is then renamed over the file, so the file is
  never left half-written. A failed write is logged and retried.
- A clean shutdown (Ctrl+C or SIGTERM) writes any pending changes. A crash or `kill -9`
  can lose the changes from the last `save_interval_seconds`.
- To start from scratch, stop the server and delete the file. Don't edit the file while
  the server is running: it will be overwritten on the next change.

### Firestore

Instead of the data file, the server can keep its data in
[Firestore](https://cloud.google.com/firestore), Google Cloud's managed database:
the data then doesn't depend on one machine's disk, and Firestore's scheduled backups
replace the file backups. The Firestore store is the query store (`query_store.py`):
nothing is loaded wholesale at startup — every read is a bounded, paginated query
and every change is written transactionally as it happens. Non-transactional reads
are served from a stale-while-revalidate cache (`read_cache.py`): entries refresh
in the background at most once a second, so data is never more than about a second
stale across server processes, and the cache is LRU-evicted at half the machine's
RAM.

**Layout.** One namespace per deployment keeps everything apart inside a shared
database: collections are named `<namespace>_<kind>` (`production_v3_users`,
`production_v3_matches`, ...), and `<namespace>_meta/schema` holds the schema
version. Each document holds its record as JSON; an oversized game body is split
into a `body` subcollection so no document nears Firestore's 1 MiB limit, and a
match's moves are separate documents the server reads in bounded chunks, only
when a history is actually viewed.

**Setting it up on Google Cloud** (once):

1. Create the database: Firestore → Create database, Standard edition, Native mode,
   **Restrictive** security rules (the server isn't subject to them; "Open" would let
   anyone read every password), a region next to the server, and scheduled backups
   (e.g. daily, kept 7 days).
2. Grant the server's service account the **Cloud Datastore User** role (IAM & Admin →
   IAM). On a Compute Engine VM that's the VM's service account, and the VM's access
   scopes must also enable **Cloud Datastore** (changing scopes requires stopping the
   VM; make its external IP static first if it's ephemeral, or it changes).
3. Initialize an empty namespace, with the server stopped:

   ```bash
   python -m game_platform.scaling_tools init --project <project> \
       --database "(default)" --namespace <namespace>
   ```

   Then set `"firestore": {"enabled": true, "namespace": "<namespace>",
   "allow_default_database_query": true}` in the config file (the opt-in is
   required for the `(default)` database) and start the server.

To copy a namespace back out, use the maintenance CLI's streaming export, again
with writers stopped:

```bash
python -m game_platform.scaling_tools export --project <project> \
    --database "(default)" --namespace <namespace> --output <directory>
```

The same CLI carries the other offline jobs (counts, validation, account merges
and deletions, library normalization, dashboard reports); see
`python -m game_platform.scaling_tools --help`.

**Costs.** Reads and writes are per request: a page costs at most 100 document
reads, and a change writes only the records it touched. A class-sized deployment
stays within Firestore's free tier (50,000 reads and 20,000 writes a day, 1 GiB
stored); backups are billed for their storage.

**Tests.** `tests/test_query_store.py` runs against the Firestore emulator and is
skipped without it. Start the emulator (Java and Node.js needed) and point the tests at it:

```bash
npx firebase-tools emulators:start --only firestore --project demo-game-platform
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 python -m pytest game_platform/tests/test_query_store.py
```

### Staged HTTP benchmark

`scale_benchmark.py` sends the same weighted HTTP request mix at increasing concurrency
and reports requests per second, latency percentiles, status codes, and errors. Run it
from a separate machine with Python 3.10 or newer so the load generator does not
consume the server's CPU. The runner uses only the Python standard library.

Create a dedicated benchmark user and save its credentials in a local JSON file that is
not committed, such as `/tmp/benchmark-headers.json`:

```json
{
  "X-User-Id": "BENCHMARK_USER_ID",
  "X-User-Password": "BENCHMARK_USER_PASSWORD"
}
```

Run the same dataset, request mix, and stages first against one VM, then against the
load balancer:

```bash
python course/scale_benchmark.py \
  --base-url http://SINGLE_VM_ADDRESS:8000 \
  --requests course/benchmark.requests.example.json \
  --headers-file /tmp/benchmark-headers.json \
  --stages 1,2,4,8,16 \
  --duration-seconds 60 \
  --report /tmp/one-vm.json

python course/scale_benchmark.py \
  --base-url https://LOAD_BALANCER_ADDRESS \
  --requests course/benchmark.requests.example.json \
  --headers-file /tmp/benchmark-headers.json \
  --stages 1,2,4,8,16 \
  --duration-seconds 60 \
  --report /tmp/two-vm.json
```

The sample weights are placeholders; edit them to match your expected request mix. The
highest sustained stage that meets your latency and error objectives is the measured
peak for that dataset and mix. `/health` alone measures health-check overhead, not
application capacity. The runner is read-only by default; other methods require
`--allow-write` and an isolated benchmark database.

**Historical limitation (resolved Oct 30, 2026):** the original Firestore store
loaded the whole dataset into memory and was single-process only, with several
unpaginated list routes. Production runs the query store with paginated routes
(see [docs/scaling-storage.md](docs/scaling-storage.md)), and the snapshot store
was removed entirely on Nov 9, 2026; unconfigured local runs use the JSON data
file instead.

### Pages

`/` and `/portal` load the shared app. Game, match, invitation, user and
sign-in links open the appropriate app flow. The public resources at
`/support`, `/terms`, `/privacy`, `/delete-account`, `/child-safety` and
`/game-index` serve players and store reviewers.

### Administration

These operations require the [VM loopback listener](#vm-loopback-listener)
and master password. There is no browser admin session or API console.

| Endpoint | Description |
|----------|-------------|
| `GET /admin/stats` | Platform statistics |
| `GET /admin/feedback?kind=&target_type=&target_id=&status=` | Users' [feedback](#feedback), newest first (up to 200), and the 20 targets with the most "problem" reports |
| `GET /admin/bug-reports?status=open&limit=50&cursor=` | Private report headers and next cursor; `status=all` includes handled and escalated reports |
| `GET /admin/bug-reports/{id}` | Complete report with screenshot and diagnostic evidence |
| `POST /admin/bug-reports/{id}/status` | Set `open`, `handling`, `escalated` or `handled`, with resolution notes, fix commit and optional concurrency expectations |
| `POST /admin/feedback/{id}/status {status}` | Mark one [feedback](#feedback) `"reviewed"` or `"dismissed"`, or reopen it (`"open"`), recording the automation name and time |
| `DELETE /admin/users/{id}` | Delete a user and the matches they own; platform games are retained, and they leave the matches they're seated in |
| `DELETE /admin/games/{id}` | Delete a game and all of its matches (held pots are refunded, invites deleted); versions are kept |
| `DELETE /admin/matches/{id}` | Delete a match |

### Operating a public server

- **Remove the example data.** The example users' passwords are their names, so on a
  public server anyone can act as them. Stop the server, then run
  `python -m game_platform.main --config config.json --purge-example-data`: it deletes
  those users (passwords equal to ids; real users' are random) with their games and
  matches, and exits. The local file store warns about example credentials at startup.
- **Restrict admin access.**
  Restrict shell access and never forward the automation listener.
- **CORS behind a proxy.** If Caddy adds `Access-Control-Allow-Origin`, set
  `"server": {"cors_allow_origins": []}`; otherwise remove the proxy's header. Check with
  `curl -si -H 'Origin: https://x.github.io' https://<host>/games | grep -i allow-origin`:
  it must print exactly one line.
- **Email login.** `/auth/config` reports `email_login_enabled` only when
  `auth.email.provider` is `resend`; with `log`, codes only reach the server log.
- **Backups.** The data file is copied hourly to `<path>.backups/` (see the config
  table). To restore, stop the server and copy a backup over the data file. Also copy
  that directory off the VM (e.g. `gsutil rsync` to a bucket) in case the disk is lost.

### Translating games

Game submissions include localized strings. The Portal loads translations
through `GET /i18n/bundle/{locale}` and can request an individual version
through `GET /games/{id}/versions/{v}/strings`. See the
[translation guide](docs/game-translation.md) for authoring and configuration.

### Monitoring and alerts

The server logs every unexpected situation as a structured line (a slow or stuck request with
its arguments, a 5xx or crash with its stack trace, a game function that timed out or ran out of
memory with its inputs, a rejected move, a flood of sign-ups, too much memory) with a request id
that ties the lines of one request together. Problems carry an `alert` field: **minor** ones
become an email and **major** ones also text or page (PagerDuty), through Google Cloud Monitoring.
`docs/monitoring.md` lists every alert and how to set it up, test it (`tools/alert_drill`) and investigate from the logs (`tools/log_digest.py`,
`ops/monitoring/investigate.sh`). Every response has an `X-Request-Id` header.

### VM loopback listener

The active production slot binds `127.0.0.1:8003` for VM automation. Caddy
forwards public traffic and the legacy port 8000 only to the active public
slot (8001 or 8002). Keep port 8003 out of reverse proxies and tunnels.
Game creation, content updates and testing need no password. Deleting or
unpublishing games, maintenance, private report review, proposal review and
other admin API operations require authenticated automation. Set a random
`master_password` in the private VM configuration. Leaving it empty disables
admin automation. Send it as a Bearer token in the Authorization header only
to the direct listener. Disable proxies and redirects. Keep it out of command
arguments, URLs, logs, player data and agent prompts.

The maintenance worker reads the root-only configuration. The production
reload hook gives trusted review jobs a private, temporary copy of just
`master_password` at `/run/buildplay-review/admin.json`. The builder cannot
read either file. For a read-only maintenance check on the VM, run

```bash
cd /opt/game-platform
sudo .venv/bin/python -m game_platform.account_deletion_worker --config /opt/game-platform/config.json --check-config
```

Direct requests need a loopback peer, local destination and local Host.
Browser and proxy headers disqualify a request from automation access. In
standalone development, connect directly to the configured server port on
loopback.

## Game API

See the [import contract](docs/agent-game-import.md), [server rules API](docs/server-side-game-api.md),
[declarative renderer](docs/declarative-games.md) and [translation guide](docs/game-translation.md).
Use `GET /games/schema` and `GET /games/declarative/schema` for machine-readable
game contracts. Historical HTML packages remain in the [read-only archive](docs/html-game-retirement.md).

## Example data

`data.example.json` contains eight test users (`user1` through `user8`, with
matching passwords), Tic-tac-toe, and six waiting, ongoing, won and drawn matches. Keep these fixtures confined to local test databases.

The matches are listed in `tests/test_example_data.py`. To change them, edit
`example_data/operations.json`. The moves use Tic-tac-toe's `{cell}` format.
Regenerate from the directory above `game_platform`:

```bash
python -m game_platform.example_data                  # applies them; writes data.example.json
```

Every operation runs through `GamePlatform` and the games' real server logic, so
an illegal move fails the build instead of producing a state the game cannot
continue from; human players' moves, ids, passwords and timestamps are fixed,
so the output is the same on every run.

## Testing

GitHub Actions runs Python, Portal unit, browser and production import checks.
The Firestore workflow runs storage checks against an emulator. Use GitHub
for tests and native builds on the shared VM. If CI logs cannot explain a
failure, reproduce only that case through `scripts/run-local-check.sh`.

Backend tests live in `tests/`, web helper checks in `tests/web/` and shared
app unit and browser tests in `frontends/portal/tests/` and
`frontends/portal/e2e/`. Browser tests use a disposable local server.
Tic-tac-toe is the routine game fixture. The approved native interaction
exceptions are documented in [the measurement guide](scripts/native-interactions/README.md).

### Preview local UI against the live server

Install `requirements-dev.txt`, then run `python preview.py` from this directory
and open http://127.0.0.1:8001/portal. This serves your local HTML/CSS/JavaScript
while forwarding product API calls to https://buildplay.fun.
**This uses live BuildPlay accounts and saves games/matches on buildplay.fun.**
The separate port keeps preview accounts separate from an offline local server.
Google sign-in requires the BuildPlay OAuth app to allow the local origin; guest
login remains available. Use the deployed site for final
Google-login verification. The preview binds only to loopback and does not proxy
admin/debug endpoints.
The local preview disables the portal service worker and sends static assets with
`Cache-Control: no-store`, so ordinary reloads show edited files without repeated
hard refreshes. Restart `preview.py` after changing Python preview behavior; a page
already controlled by an older worker is cleaned up when opened through `/portal`.

### CI/CD

`.github/workflows/ci.yml` runs the pytest suite and the UI tests on pushes to `main` and pull
requests. On a push to `main`, once those and the production-runtime check pass, it SSHes into the Google Cloud VM and runs a
staged deployment using the VM host, SSH user and deploy key configured in GitHub Actions.
Both VM workflows then queue **Post-release visual checks** for the deployed commit.
Screenshot warnings and artifacts are available in that separate run. Neither
deployment nor subsequent CI runs wait for the screenshots.

Both deployment workflows hard-link the outgoing release's hashed Expo scripts
and PNGs into `/opt/game-platform/portal-assets` before switching releases. Keep
this directory on the same filesystem as `web-builds` and preserve it when
cleaning up releases. Each deployment removes archive links for assets that
left the active web build at least seven days ago. The archive tracks the
replacement time in `last-active.json` because the original build can be much
older. The two recent versions in `previous-entry.json` keep release checks
small without extending retention. Release directories used for rollback
are independent of this cleanup.

On startup the web service worker prefers the network for a cached home page
at least seven days old and keeps the installed page available offline. If a
startup script fails, the page checks the uncached `/portal-entry.json` and
reloads once if the live build replaced that script. A successful startup
clears the retry guard. Native app bundles are unaffected.

Both deployment workflows check the public match shell for the expected web revision.
They fetch its external startup scripts and the retained Portal bundles from the
serving stack, requiring HTTP 200 and a JavaScript content type. A failed startup
check triggers the deployment rollback.

### Production configuration changes

To apply configuration to the running production game service, run the following on the VM.
If you edited a systemd unit or drop-in, run `sudo systemctl daemon-reload` first.

```bash
cd /opt/game-platform/game_platform &&
  sudo bash deploy/prepare-startup.sh "$(git rev-parse HEAD)" &&
  sudo systemctl reload game-platform.service &&
  curl --fail --silent --show-error https://buildplay.fun/auth/config --output /dev/null
```

The reload warms a replacement worker while the current worker continues serving players.
The proxy switches to the ready worker before the previous worker drains. If preparation or
reload fails, check the service journal and the public endpoint before taking further action.

Production uses delegated cgroup v2 slot directories below
`/sys/fs/cgroup/system.slice/game-platform.service`. Each live worker and its
children share a hard limit of 90% of CPU capacity and physical RAM. Memory
reclaim starts at 80%. Cache preparation, file staging and standby startup run
sequentially, each capped at 9% of CPU and RAM with swap disabled. The standby
loads current headers, indexes and prepared responses. It reads game code and
historical versions on demand. Only after the previous writer exits does the
new worker receive its full budget.

Check the preparation output and service journal for each phase's peak bytes,
throttled CPU periods and memory limit events. CPU throttling during warm-up
is expected and reported once per phase. A warm-up memory limit hit or less
than the warm-up budget plus 256 MiB available before staging blocks the switch.
Other services and the OS also need RAM. Keep spare capacity or use another
host for deployments when the VM is already under pressure. Follow the
[queue recovery procedure](docs/queue-recovery.md) before moving hosts.

### Phone login country code

Players can choose a country for local phone numbers or enter a number with
`+` and its international country code. Phone login does not use IP geolocation.

## Portal game builder

**Build** handles bug reports, platform suggestions and game work in one
conversation list. [Report routing and approvals](docs/bug-reports.md#feedback-handling-on-the-review-vm)
cover the trusted worker and proposal handoff. The isolated Build worker
uses the VM's authenticated Codex CLI. Every isolated session requests
GPT-6.2 Sol with provider fallback disabled. The worker rejects a different
model at startup. Catalog checks, authoring and test specialists use medium
reasoning. The independent publication reviewer and the author's first
repair turn after each rejection use high reasoning.
Put the existing feedback job's Linux username in a
`builder-codex-user` file beside the server config. Use the staged reload above
to apply that setting. Game creation requires the configured account's existing
Codex login. Existing conversations remain readable while the runner is disabled.

Builder workers on the VM share one Git mirror and one read-only `catalog.jsonl`
per database namespace under the service account’s `~/.cache/buildplay/`. Startup
seeds the in-memory game list. Committed changes update it without another
database read. Workers replace the file atomically only when the exported
metadata changes. Each active build keeps its original file mapping and Git
commit so its game references and source files stay consistent.
The first line lists Portal categories and marks which ones a game can use.
Each subsequent line contains a title, public and hidden aliases, a short
description, category and popularity score. An absent score is stored as null.

The [shared agent reference](docs/agent-reference.md) describes the additional
read-only files for published games, covers, translations and live app settings,
including direct VM access for trusted feedback agents.

The reviewer gets direct name and alias matches up front. Both review and
authoring can use `search_catalog` to look up titles or mechanics and compare
scores within a category. Results omit hidden aliases. The agent reads pinned
Git objects through `list_core_directory` and `read_core_file`. Only the worker
refreshes the mirror and catalog. The agent's writable scratch files live in a
separate per-build directory.

Each turn runs under a temporary Linux identity in a restricted systemd
unit. The isolated CLI has half a CPU core, 800 MiB of memory without swap,
64 tasks, a 128 MiB temporary workspace with 4,096 inodes, 16 MiB of shared
memory and a 32 MiB file limit. For larger checklists or translation batches,
two isolated specialists can work concurrently. Each gets half the specialist CPU,
memory, tasks, workspace, inodes and shared memory. The host runs their
checks serially and replays the combined suite. Catalog checks have 15 minutes. After the
catalog check, a new game has one hour for authoring, specialist calls,
visual review, play and automatic repairs combined. A replacement session
inherits the same deadline. An edit keeps its 30-minute session budget and
one three-minute visual review allowance. Individual testers have seven
minutes and other specialists have five. All agents retain the four-minute
idle timeout. During active generation the creation lead checks ownership
and renews the job lease every two minutes. Other sessions retain a
six-minute continuous generation limit. The new-game lead's
systemd unit expires after 61 minutes to allow cleanup. Other units retain
their 45-minute ceiling. The host
separately bounds scratch storage to 16 files of 850,000 bytes each. Git and
catalog caches, platform validation and public web access are outside the CLI
storage quota. Shared previews run in the network-isolated audit slice.

The agent can check literal JSON with `check_json` and run standalone snippets
with `test_javascript` in an embedded QuickJS context. Both accept up to 64 KiB
of UTF-8 input. JavaScript scratch checks allow one second and 64 MiB of heap.
The server and UI profiles use the regular game runtime limits. Neither tool
exposes a shell, a filesystem path argument or a network client.

During authoring, the lead can inspect JSON, preview and undo an exact
draft edit, and simulate one or more synthetic matches. A single-seed probe
can request a screenshot at the final position of its script. Only a
precomputed scene and renderer metadata reach the isolated preview browser.
The lead and its specialists can find literal text or filenames with
`search_core` in the pinned Git tree. Diagnostic calls never confer approval
or produce the required publication evidence.

On the Ubuntu 24.04 amd64 host with Node 22 installed at `/usr/bin/node`,
provision draft computation once with `sudo deploy/install-build-sandbox.sh`.
This installs Bubblewrap, libseccomp, Pillow, SVG and PDF tools and a named
AppArmor profile used by the transient unit. Keep the default system-wide
user namespace restrictions. The existing `buildplay-audits.slice` must
already be installed. Use the [operator readiness check](docs/build-once.md)
after provisioning. There is no unsandboxed fallback.

The lead can run Python or Node on a serialized copy of its own draft
with selected scratch files. Consulted mechanics, server, client and testing
specialists may compute on their own provided fields up to three times each,
within the same request budget and without access to the lead's scratch
files. Independent reviewers and acceptance testers have no such runtime. SVG and image conversion and PDF text extraction
use the same isolation. Each call receives a new dynamic identity, private
namespaces, a fresh 32 MiB tmpfs with 512 inodes and a read-only runtime.
The sandbox has no host checkout, home, credentials, process filesystem
or network connectivity. Its syscall allowlist permits threads and blocks
new processes and sockets. Each service has half a CPU, a five-second
CPU limit, a 12-second service deadline, 256 MiB of memory without swap,
16 tasks, and an 8 MiB file limit. The host bounds pipe output to 64 KiB
of text or 1 MiB for images. Only explicitly saved text returns to private
scratch. Limits per authoring request are 40 code runs, 12 conversions,
32 simulations including up to six screenshots, 40 shared searches,
100 inspections and 60 patch operations. Agent session recovery retains
these counters.

The host handles the Codex login and
mediates a fixed set of game API calls. The runner cannot access the login
owner's home, the VM config or the review credentials. The builder reads the
authoring contracts, validates its draft and plays the returned declarative
scenes through the game API. Publication also requires a fresh independent
review of the exact package. The lead can continue after compaction. A
compacted review is discarded and must restart with the complete evidence.

Each conversation is bound to at most one game. Check the catalog for
duplicates. Beneficial UI changes and small corrections to server logic,
descriptions and rules can proceed after review. The host bounds the edited
region and preserves identity, player counts, schemas, tests and visibility.
The reviewer compares both versions for changes to core mechanics and
regressions. Escalate uncertain requests to Approvals. Approval cannot
override these limits. Keep shared APIs general. The worker uses the VM
listener and stores the published game ID in the conversation.

Use the [manual one-request check](docs/build-once.md) to exercise game creation
with a local S-expression store, a synthetic account and the real isolated agent.
The check has no CI job and does not use Firebase.

To diagnose a build, filter the backend journal for `game_build_trace` and
the `build_id` from the Portal URL fragment. Group events by `turn`. They
record worker stages, authoring sessions, stage output sizes, rejected
corrections, tool errors and elapsed time. Walkthrough failures can include
the move number, reducer input type and measured response size. These events
omit prompts, code, tool arguments, raw errors and credentials. A rejected
presentation stays in worker memory so the next attempt can replace just the
affected fields. The worker validates the entire result again before review.
Each request allows up to six candidate tests, ten automatic repairs and
twenty sandboxed specialists, including up to six independent review rounds.
Repairs share the elapsed time limit of the current session.

## Agent game imports

Agents submit a complete game through `POST /games` on loopback.
Both `POST /games` and its `POST /games/declarative` alias create games only.
To update a game, use `PATCH /games/{id}`. All content fields are optional; omitted fields are retained. Changes to
server logic, unit tests or mechanical rules run server checks and random walks;
presentation changes require recorded test-flow evidence for the merged payload.
Name, rules text, images and other metadata changes use relevant lightweight
validation. Playable package changes create a new version. Metadata edits update the latest version in place. See [GAME_DEVELOPMENT_GUIDE.md](GAME_DEVELOPMENT_GUIDE.md) and
[API usage and agent instructions](docs/agent-game-import.md).
