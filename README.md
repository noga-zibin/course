# game-platform

**BuildPlay web, Android and iOS use one application:** the React Native + web
source lives in [frontends/portal](frontends/portal). Start with the
[course VM and cloud-build guide](docs/mobile-development-on-vm.md) for local
development, native storage, builds and cloud artifacts.

An in-memory REST backend for a multiplayer turn-based games platform, built with FastAPI.

> Historical note (Nov 7, 2026): the Builder was deleted — games are now created only
> through `POST /games` (see `docs/agent-game-import.md`). The builder sections below
> (game builder, `/builder`, builder tests, builder emulator) are stale and describe
> removed code; they are kept for history until the README is rewritten.

Games belong to the platform and have no creator or owner user ID. Players
create and participate in matches; game publication is managed by the platform.

> Writing a game for the platform: see [GAME_DEVELOPMENT_GUIDE.md](GAME_DEVELOPMENT_GUIDE.md)
> — the complete guide to the `POST /games` import API, the server and client
> contracts, and the checks every game must pass.

**Native-ready declarative games:** [requirements](docs/declarative-game-requirements.md),
[authoring guide](docs/declarative-games.md),
[JSON schema](schemas/declarative-ui.schema.json), and
[the complete Tic-tac-toe example](games/declarative/tictactoe.json). Submit a `declarative_ui` package
instead of game HTML; pure QuickJS presentation turns state messages into JSON
boards, pieces, images and controls, then requests moves through the existing
API. The shared React Native scene renderer runs on web, Android and iOS.
Native apps execute presentation JavaScript in isolated QuickJS contexts and
render platform controls without a game WebView.

The renderer keeps action hints visible: games declare each piece's available
`actions` and `move_targets`, and selecting or dragging a piece highlights its
legal destinations. The [authoring guide](docs/declarative-games.md#always-show-available-actions)
also describes click, rotation and resize hints for browser and native hosts.
Declarative games use the regular catalog and match APIs and are labeled
**(Declarative)** in the portal. Their board supports pinch zoom and panning;
multiplayer matches animate opponent moves between server updates.
Your own moves update immediately.

- **Game**: a playable rules package with authoritative QuickJS `server_code`
  and a declarative UI package.
- **Match**: playing a game with human players online, or practicing locally with computers.
- **Move**: a turn that replaces the match's opaque JSON state and either passes the turn
  to a set of players (any of whom may move next) or ends the match.

All data lives in process memory behind the `Store` interface (`store.py`), so it can later
be swapped for a database. The in-memory store maintains secondary indexes for
user-linked login accounts, match participants, and match status, avoiding full user or
match scans on common login and match-history requests. These indexes are
process-local and do not make the file-backed persistence safe across multiple server processes. With no Firestore configured, the server binary uses `JsonFileStore`
(`json_file_store.py`), which also saves everything to a JSON file; see
[Data file](#data-file). The production deployment instead runs the Firestore
query store (`query_store.py`), which keeps the data in Firestore and reads it
in bounded, paginated queries.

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
| `static/`    | Web pages: portal, API console and data browser                 |
| `frontends/portal/` | Shared React Native + web portal and its small native modules; Expo generates the Android/iOS projects |
| `docs/ab-experiments.md` | Advertisement campaign experiment framework and workflow |
| `games/` | Offline starter only. The live catalog and its search aliases are in Firestore. |
| `data.example.json` | Example data: 8 users, Tic-tac-toe and six matches        |
| `example_data.py`, `example_data/` | How `data.example.json` is generated     |
| `tests/`    | Pytest suite, fixtures and shared helpers in `tests/helpers.py` |
| `tests/web/` | JavaScript regression tests for Portal and games            |

## Architecture

The server is built from three public libraries, one per layer:

- **uvicorn** is the web server. It's an ASGI server (the async successor of WSGI, which
  Flask and Django use): it listens on a port, parses HTTP, and hands each request to the
  app as a Python call. It knows nothing about routes or JSON. Only `main.py` uses it, via
  `uvicorn.run(create_app(), host=..., port=...)`.
- **FastAPI** is the web framework, used in `api.py`. Decorators like
  `@router.post("/matches/{match_id}/join")` map methods and paths to functions, and the
  functions' type hints say where each argument comes from: the path (`match_id: str`),
  the query (`status: MatchStatus | None = None`), a header (`x_user_id`), or the JSON
  body (`body: MoveCreate`). `Depends(...)` injects shared pieces: the `GamePlatform`, and
  the caller's id once `X-User-Id` and `X-User-Password` check out (or a 401). The same type hints generate
  `/openapi.json`, which the API console reads. `TestClient` lets tests call
  the app in-process. FastAPI is built on Starlette, which provides `StaticFiles`,
  `FileResponse` and the exception handlers.
- **pydantic** validates data, used in `schemas.py`. Request and response bodies are
  classes with typed fields, and pydantic parses untrusted JSON into them, checking
  constraints such as `Field(ge=2, le=10)`, `min_length=1`, custom validators (no duplicate
  player counts, no explicit nulls in a PATCH) and `extra="forbid"`. FastAPI turns
  validation failures into 422 responses. `JsonValue` types the opaque match state, and
  each request model's example goes into its JSON Schema, which FastAPI copies into
  `/openapi.json`.

For example, a move goes through the layers like this:

```
HTTP request
  -> uvicorn: parses HTTP, calls the ASGI app
  -> FastAPI: matches POST /matches/{match_id}/moves, resolves X-User-Id via Depends
  -> pydantic: validates the JSON body into MoveCreate (or FastAPI returns 422)
  -> GamePlatform.make_move: business rules, plain Python
  -> Store: reads and writes the match
  -> pydantic: MatchOut serializes the result
  -> FastAPI builds the JSON response; uvicorn sends it
```

Only `api.py`, `schemas.py` and `main.py` know about the web. `service.py` raises
`PlatformError` subclasses that `api.py` maps to HTTP status codes, and `service.py`,
`store.py` and `models.py` are plain Python (they use only pydantic's `JsonValue` type
hint). So the rules can be tested or reused without HTTP, and a database-backed `Store` can
replace `InMemoryStore` without changing the service or the API.

## API

### Authentication

There is no login or session: every authenticated request carries the user's
credentials. `POST /users` returns the new user's `id` and a server-generated
`password`, and endpoints marked Auth need both, in headers:

```
X-User-Id: <id>
X-User-Password: <password>
```

For example:

```
$ curl -X POST localhost:8000/users -H 'Content-Type: application/json' \
    -d '{"display_name": "alice"}'
{"id": "34ae6a77-...", "display_name": "alice", "password": "zIRhbMKQDDdEjC_IR_6LQg", ...}

$ curl -X PATCH localhost:8000/users/34ae6a77-... \
    -H 'X-User-Id: 34ae6a77-...' -H 'X-User-Password: zIRhbMKQDDdEjC_IR_6LQg' \
    -H 'Content-Type: application/json' -d '{"display_name": "Alice"}'
```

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
With 2^128 possible values, guessing one is hopeless, and every user's password is
different.

In the product API, the password appears in exactly one place: the `POST /users`
response. `GET /users/{id}` never returns it and it can't be reset, so clients must keep
it; a lost password means a lost account. The private admin user
collection also contains user passwords. Restrict access to this collection.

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

### Bug reports

The persistent bug icon captures the current screen before opening a screenshot
preview and description field. It floats at the top left outside matches and
shares a draggable capsule with the history remote and menu in the match view.
The menu opens match details and navigation in a closable dialog. The icon also
remains available over dialogs. Reports include recent console logs, visible
errors, API timings, UI events, page history and account/device context, with
credentials removed from diagnostics. The private **Bug reports** admin tab
shows evidence and tracks handling, escalation, resolution notes and fix commits.
An hourly job queues pending repairs in the authorized Codex conversation;
unclear or unsuitable requests wait for the owner's decision before changes.
See [the report API, storage and hourly workflow](docs/bug-reports.md).

### Feedback

The old category-based feedback UI has been replaced by the bug reporter above.
These endpoints and the **Legacy feedback** admin tab remain for older clients
and historical records.

Any logged-in user (guests included) can send feedback in their own words:
`POST /feedback {kind, target_type, target_id?, text, page?}`.

- `kind` is `"bug"` (in a game or the platform), `"suggestion"` (an idea or a feature
  request) or `"problem"` (problematic content, like a bad game or an offensive name).
  Feedback saved before kinds existed counts as `"problem"`.
- `target_type` is `"user"`, `"game"` or `"match"` with its `target_id`, or `"platform"`
  (the website itself, with no `target_id`).
- `text` is 5 to 1000 characters after trimming (400 otherwise). The target must exist and
  be visible to the sender, and nobody can send feedback about themselves (merged
  accounts included). All games belong to the platform.
- At most 20 messages per person in a rolling 24 hours (429 `feedback_daily_limit`).
  Sending the same kind of feedback on the same target again within 24 hours replaces that
  message's text (200) instead of adding one (201), and doesn't count again.
- Each message keeps its sender, its `status` (`"open"`, `"reviewed"` or `"dismissed"`),
  when it was sent and last updated, the target's and sender's names at that time, and
  context: a game's version, a match's game, version and move count, and the page it came
  from.
- Admins mark feedback reviewed or dismissed, or reopen it, with the buttons in the
  standalone `/feedback` tool (`POST /admin/feedback/{id}/status {status}`). Each change records who and
  when (`status_changed_by`, `status_changed_at`). For legacy feedback, "who" is
  the API automation's audit username, or `"admin"` for browser updates. The
  feedback tool shows open feedback by default. A repeat of the same feedback (above) is
  new text, so it reopens a reviewed or dismissed message.
- Feedback is private. Admins can list it through `GET /admin/feedback` or
  the standalone feedback tool.
- With the Firestore query store, sending feedback reads Firestore twice (the login check,
  then one batch with the sender, their daily-limit document, the target and its
  counters) and writes once; the admin listing is two queries; changing a status is one
  query (the feedback by id) and one write, and keeps the message's place in the list.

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

The backend serves its texts in English, Spanish, French, German, Portuguese, Chinese
(Simplified), Hindi and Arabic, so every frontend shows the same translations. A request
is answered in the first of: the `lang` query parameter, the language saved on the user
named by `X-User-Id` (set with `locale` on `POST /users` or `PATCH /users/{id}`), the
`Accept-Language` header, and English. Error messages are translated; `GET /i18n/{locale}`
returns the catalog of UI labels and status labels (cacheable, with an `ETag`). The
catalogs live in `locales/*.json`. The portal has a language picker in the top
bar (`static/i18n.js`) that remembers the choice in the browser and on the account. See
[docs/i18n.md](docs/i18n.md) for how frontends use them and how to add a language or a text.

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

- **Python 3.10 or newer.** The code uses 3.10 features (`X | Y` type unions evaluated at
  runtime, `dataclass(kw_only=True)`), so 3.9 and older won't work. It is tested with
  3.12 and 3.14.
- **The server packages** are listed in `requirements.txt`: `fastapi`, `pydantic`
  (v2) and `uvicorn`, plus
  `pywebpush` (with `cryptography`) for web push notifications. They pull in their
  own dependencies (such as `starlette`) automatically.
- **Two more for the tests**, in `requirements-dev.txt`: `pytest`, and `httpx`, which
  FastAPI's `TestClient` needs.
- Nothing else: no database in the default configuration (data is kept in a JSON
  file; Firestore is the production store), no build step, and no
  JavaScript toolchain (the web pages are plain HTML/JS files that the server serves).

### Install

The code is a single Python package that imports itself as `game_platform`, so the
directory holding it must be named `game_platform`, and you run commands from the
directory *above* it. For example:

```bash
mkdir games && cd games
git clone <repository-url> game_platform    # the directory name matters

python3 --version                           # must be 3.10 or newer
python3 -m venv .venv                       # an isolated environment for the packages
source .venv/bin/activate                   # on Windows: .venv\Scripts\activate
pip install -r game_platform/requirements.txt
```

The virtual environment (`.venv`) keeps these packages separate from the rest of your
system; activate it again in each new shell before running the server. When
upgrading an existing environment from the old `quickjs` package, run
`pip uninstall quickjs` before installing these requirements.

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
instead (8 users, 3 games and 23 matches), copy it to the data file before starting:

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

| `admin_google_emails` | `[]` | Optional Google email allowlist for browser administration. Production keeps it empty. |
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

### Synthetic target-scale traffic and resource data

`scale_traffic_simulation.py` generates 720 hourly records for a 30-day scenario using
the 10M-user / 1B-match / 100K-game inventory. It writes
`reports/scaling-traffic-30d.csv` and `reports/scaling-traffic-30d-summary.json`.
Regenerate the deterministic sample with:

```bash
python course/scale_traffic_simulation.py
```

The current scenario assumes 20% monthly active users, 20% of those active daily, and
40 HTTP requests per daily active user per day (480M requests/month). The hourly mix
includes authentication/profile, catalog, match history/details, matchmaking, match
creation/join, moves, invites, and health. CPU, memory, autoscaled instance count,
latency, network, and Firestore document operations are model estimates, not measured
benchmarks or GCE telemetry. The summary records the assumptions and warns that the
original snapshot-based service could not load the full target inventory into one VM.
Generating the files makes no cloud calls; this model is not a capacity claim.

Generate charts from the CSV with the standard-library-only renderer:

```bash
python course/reports/generate_graphs.py
```

Open `reports/graphs/index.html` for the dashboard or view the individual SVGs there.
The images retain synthetic-data labels when viewed separately.

### Pages

Once the server is running, open these pages in a browser:

- `/portal` (also `/`): play games with others. Log in at the top right — with Google,
  a texted or emailed code, or as a guest — and switch between accounts, log
  out, or link more logins to your account from the account menu (see [Third-party
  login](#third-party-login)). The left side lists your matches (your move, ongoing,
  waiting for players, over). Create a match for friends on
  a game's page, or play a private cloud-saved match against computers. The selected match shows
  its players and the actions you can take (join and start if you own it,
  leave, delete or hide), and renders its declarative scene with platform-owned
  boards, pieces and controls. The page polls for other players' moves. Links like
  `/match/<code>` open a match directly, also for people who aren't playing in it.
  Use the [recorded REST test flow](docs/agent-game-import.md) to verify complete
  matches and publish the tested package.

Production has no browser admin sign-in. The API schema is available at
`/openapi.json`. The interactive API docs, data browser and bug-report review
pages have been removed. The app still sends reports to `POST /bug-reports`.

### Administration

Backoffice endpoints are hidden from `/openapi.json`. Production automation
uses the [VM loopback listener](#vm-loopback-listener) with the master password.

| Endpoint | Description |
|----------|-------------|
| `GET /admin/stats` | Platform statistics |
| `GET /admin/feedback?kind=&target_type=&target_id=&status=` | Users' [feedback](#feedback), newest first (up to 200), and the 20 targets with the most "problem" reports |
| `GET /admin/bug-reports?status=open&limit=50&cursor=` | Private report headers and next cursor; `status=all` includes handled and escalated reports |
| `GET /admin/bug-reports/{id}` | Complete report with screenshot and diagnostic evidence |
| `POST /admin/bug-reports/{id}/status` | Set `open`, `handling`, `escalated` or `handled`, with resolution notes, fix commit and optional concurrency expectations |
| `POST /admin/feedback/{id}/status {status}` | Mark one [feedback](#feedback) `"reviewed"` or `"dismissed"`, or reopen it (`"open"`), recording an API audit username or the browser default `admin`, and when; returns it as listed |
| `DELETE /admin/users/{id}` | Delete a user and the matches they own; platform games are retained, and they leave the matches they're seated in |
| `DELETE /admin/games/{id}` | Delete a game and all of its matches (held pots are refunded, invites deleted); versions are kept |
| `DELETE /admin/matches/{id}` | Delete a match |

### Operating a public server

- **Remove the example data.** The example users' passwords are their names, so on a
  public server anyone can act as them. Stop the server, then run
  `python -m game_platform.main --config config.json --purge-example-data`: it deletes
  those users (passwords equal to ids; real users' are random) with their games and
  matches, and exits. At startup the server warns when such users exist or when the
  debug tools lack Google sign-in.
- **Restrict admin access.** Keep `admin_google_emails` empty in production.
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

A game lists every text it shows in one JSON block in its HTML; the server translates the block
(and the game's name and description) into the player's language the first time it is asked for, with
Google Translate, remembers each text, and the portal passes the translations to the game in its
`state_changed` message (`strings`, `locale`, `direction`). `GET /games/{id}/versions/{v}/strings` and
`GET /i18n/games/{locale}` return them, and `GET /i18n/bundle/{locale}` returns the catalog, the game
names and every published game's strings in one cacheable response (the translations of a language are one
Firestore document, kept in memory). The game-building agent is told how to write such games.
Off until `translation.provider` is set. See [docs/game-translation.md](docs/game-translation.md).

### Monitoring and alerts

The server logs every unexpected situation as a structured line (a slow or stuck request with
its arguments, a 5xx or crash with its stack trace, a game function that timed out or ran out of
memory with its inputs, a rejected move, a flood of sign-ups, too much memory) with a request id
that ties the lines of one request together. Problems carry an `alert` field: **minor** ones
become an email and **major** ones also text or page (PagerDuty), through Google Cloud Monitoring.
`docs/monitoring.md` lists every alert and how to set it up, test it (`tools/alert_drill`, or the
fake users in `tools/fake_users`) and investigate from the logs (`tools/log_digest.py`,
`ops/monitoring/investigate.sh`). Every response has an `X-Request-Id` header.

### Admin access

Production disables browser administration. An omitted or empty
`admin_google_emails` disables the login page, admin session endpoints and
protected HTML, including static copies. The server ignores the retired
`admin-access.pending.json` file. This setting does not affect player sign-in.
On a development server with an explicit allowlist, Google sign-in can grant
access to `/console`, `/stats` and `/feedback`.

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
loopback. Browser administration, when enabled, uses Google sign-in and the
configured email allowlist. Game authoring and maintenance require direct
local access even for a signed-in admin.

## Game API

Games use a [declarative UI package](docs/declarative-games.md): a portable
JSON scene vocabulary and pure JavaScript presentation reducer. The shared
portal renders these games with React Native boards, pieces and controls on
all three platforms. Its native QuickJS module executes the same reducer in an
isolated context on Android and iOS.
Its JSON `make_move` output uses the normal authoritative move API.

HTML games are retained as a read-only migration archive. `GET /legacy/games`
returns `{items,next_cursor}`; follow the cursor even after an empty page.
`GET /legacy/games/{id}` returns the complete retained HTML source, rules,
schemas, import artifacts and HTML version history, excluding submission secrets.
Ordinary game APIs and the portal return declarative games only. HTML matches,
move histories and invitations are removed at startup; held stakes are refunded.
New HTML submissions, matches and rematches are rejected. See
[the retirement notes](docs/html-game-retirement.md).

Every game has `server_code` (the server-side Game API, specified in
`docs/server-side-game-api.md`): plain JavaScript the server runs authoritatively —
it holds the state and the rules and validates every online move. The client
then only renders the view the server sends it. A game cannot be created without
server code.

### `state_changed`: platform to game

Sent when the game loads and whenever the match changes (a move by anyone, a player
joining or leaving, the match ending), and again if a move the game sent was rejected.

```json
{
  "type": "state_changed",
  "state": {"board": ["X", "", "", "", "O", "", "", "", ""]},
  "view": {"board": ["X", "", "", "", "O", "", "", "", ""], "line": null},
  "players": [
    {"player_index": 0, "player_id": "user1", "kind": "human", "name": "user1"},
    {"player_index": 1, "player_id": "computer-1", "kind": "computer", "name": "Computer 2"}
  ],
  "turn_of_player_indices": [0],
  "status": "ongoing",
  "end_reason": null,
  "move_count": 2,
  "my_player_index": 0,
  "acting_for_player_index": 0,
  "token_pot": 0
}
```

| Field | Meaning |
|-------|---------|
| `state` | Shared rules state for public versions or the viewer's filtered `viewFor` output for hidden-information games. A private single-player snapshot also contains full rules state, returned only to its owner for offline play |
| `view` | The same view as `state`, carried under its own name: a client renders this and keeps no state of its own |
| `players` | Every seat, in order. Multiplayer seats are human accounts. Private computer matches have one human owner and computer seats; pass-and-play seats are controlled by their single owner. Departed multiplayer seats keep their index and become inactive |
| `turn_of_player_indices` | The seats that may move next; `null` once the match is over |
| `status` | `"ongoing"` or `"over"` (games aren't loaded while a match waits for players) |
| `end_reason` | When over: `"finished"` (a move ended it) or `"player_left"` |
| `move_count` | How many moves were made |
| `token_pot` | The match's token pot (see [Match rules](#match-rules)) |
| `my_player_index` | The viewer's seat, to decide what to show (e.g. whose cards). `null` for spectators |
| `acting_for_player_index` | The seat this game should make the next move for, or `null` if it must wait. Multiplayer allows only the viewer's own seat; the single-player owner controls their match's human seats |

### `make_move`: game to platform

Sent by the game to make the move for `acting_for_player_index`. The game sends
only the move itself — the server validates and applies it:

```json
{"type": "make_move", "move": {"cell": 4}}
```

The portal submits it with `POST /matches/{id}/moves` (with `expected_move_count`,
so a stale move is rejected) and then sends a fresh `state_changed`. Moves the
server rejects (not your turn, an illegal move) are shown to the player and followed
by `state_changed` with the unchanged match. Send at most one `make_move` per
`state_changed`.

### `game_ready`: game to platform

Sent once by the game as soon as it has installed its `message` listener:

```json
{"type": "game_ready"}
```

The platform holds the first `state_changed` until `game_ready` arrives, so a game
cannot miss state posted before its listener was up. Games that never send it are
sent their first `state_changed` after a 2-second timeout instead, so the handshake
is recommended but not required. (Some older games send `{"type": "ready"}`; both
spellings open the gate.)

For compatibility, `state_changed` still carries the legacy `turn_of_player_index`
(the first seat in the turn), which new games should ignore.

### Rules for games

The server code holds the rules: see `docs/server-side-game-api.md` for the
contract (deterministic logic, `viewFor` views so secrets never leave the server,
and token payouts).

- **Online players are human.** The game's `computerMove` is used by local
  computer practice and server-side validation walks.
- **Randomness comes from `ctx.random`.** The server seeds it per call, so every
  call is reproducible and a match replays exactly.
- **Hidden state stays on the server.** Only filtered `viewFor` views leave the server for those games, so hidden
  information (like private hands) stays hidden.
- **Handle seat changes.** Games that allow leaving or joining mid-match implement
  `playerLeft` / `playerJoined`; a player who leaves keeps their seat index and
  becomes inactive.

### Example games

The local authoring playground ships a Tic-tac-toe package with rules,
presentation, schemas, translations, tutorial and examples. Published games
load their own versioned packages from storage.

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

After [installing](#install), add the test packages and run pytest from the directory
above `game_platform`:

```bash
pip install -r game_platform/requirements-dev.txt
python -m pytest game_platform/tests
```

The tests start the app in-process (no server or network needed) and use temporary
directories for data files, so they don't touch your data.

GitHub Actions runs these tests on pushes to `main` and on pull requests
(`.github/workflows/ci.yml`, Python 3.14), together with JavaScript and
Playwright checks and a production-only Python 3.12 import check. The separate
`.github/workflows/scaling.yml` runs Firestore emulator tests. Its result does
not gate the deployment job in `ci.yml`.

### Web regression checks

All backend tests and their fixtures/helpers live in `tests/`; web checks live in
`tests/web/`. Pytest defaults to `tests/` when run from this package directory.

Run the complete web suite with `node --test tests/web/*.test.cjs` (CI uses Node.js 22) from this
package directory. Each script can also run directly with
`node tests/web/<name>.test.cjs`.

### Preview local UI against the live server

Install `requirements-dev.txt`, then run `python preview.py` from this directory
and open http://127.0.0.1:8001/portal. This serves your local HTML/CSS/JavaScript
while forwarding product API calls to https://buildplay.fun.
**This uses live BuildPlay accounts and saves games/matches on buildplay.fun.**
The separate port keeps preview accounts separate from an offline local server.
Google sign-in requires the BuildPlay OAuth app to allow the local origin; guest
login remains available. Use the deployed site for final
Google-login verification. The preview binds only to loopback and does not proxy
admin/debug endpoints. Run `python -m pytest tests/test_preview.py` for its routing check.
The local preview disables the portal service worker and sends static assets with
`Cache-Control: no-store`, so ordinary reloads show edited files without repeated
hard refreshes. Restart `preview.py` after changing Python preview behavior; a page
already controlled by an older worker is cleaned up when opened through `/portal`.
automatically. The builder autosaves its working copy and restores the last workspace and conversation on this device after reload.

The waiting panel distinguishes sending the request from waiting for an accepted
preview job. Its elapsed timer and indeterminate indicator do not represent model
progress. **Stop waiting** aborts the browser request/polling and restores the
prompt; it cannot cancel computation already running on the course server.

**New game** opens a focused description prompt. When Muse returns complete code,
the builder applies it, autosaves it, and opens the playable workspace automatically.
Follow-up prompts use the current game code and conversation.

### Builder generation latency

The builder now requests Muse with `reasoning_effort="low"`, temperature 1.0,
and `stream=True`. Streaming is collected on the server, preserving the existing
`/agent/chat` response format while avoiding Meta's non-streaming generation limit.
The SDK's automatic retries are disabled; the agent owns retries under one
120-second budget. Timeouts and truncated/interrupted streams do not trigger
another hidden paid call. The HTTP endpoint also returns 504 after 120 seconds.
Attempt timings are logged without game code, credentials, or model reasoning.

These changes must be deployed on the course backend to change live generation
behavior. Running the local connected preview alone cannot change the remote
server's reasoning effort or retry policy. Verify after deployment with an actual
generation and the server's `Builder generation` timing logs. Tests with simulated
model responses check request options and failure handling; they do not measure
live Muse latency.

References: https://dev.meta.ai/docs/reasoning and
https://dev.meta.ai/docs/protocols/chat-completions (reasoning effort, sampling,
and the non-streaming time limit).

### Building and publishing versions

The web builder is a single playable workspace. **New game** starts with a prompt;
complete AI responses open the game immediately. The AI assistant becomes a floating
panel that can be dragged by its header, moved with arrow keys while that header is
focused, closed, and reopened with **Ask AI**. Closing it does not cancel a request.
There are no numbered editing tabs, player-settings form, or manual source editor.

The AI infers player counts (1..10) and join/leave rules from prompts and keeps them
with the matching code. Ask for solo, a specific number of players, or changes to
mid-match joining/leaving directly. The runtime still validates this metadata.
Solo games use one human seat; multiplayer previews offer computers or pass and play.

Edits autosave to an authenticated working-copy endpoint after a short debounce.
A local recovery copy and conversation are also kept per account and game on this
device. Saves are serialized, use revision checks, and preserve changes made while a
write is in flight. A failed autosave is visible with **Retry autosave** and blocks
publication. Account switching clears the old preview and rejects stale responses.

**Publish** is the single release action: it waits for autosave, then creates the
next public game version. Autosaving an intermediate change does not replace the
released version or create a version on every keystroke. There is no public/private
visibility switch, Save draft button, or Unpublish control in the web UI. Version
history can load an earlier version for further editing; Publish releases those
changes as the next version. Existing matches remain pinned to their original version.
**Undo AI change** restores code and game rules together and autosaves that change.

The existing working-copy, publication-state and legacy API routes remain compatible
with other clients and stored data. This UI change does not publish, delete or
rewrite previously stored records automatically.
Keep compatible backups when deploying backend changes.

### Navigation

New game also offers **Start from an existing game**: browse the full public catalog
or search names and descriptions, then **Use as starting point**. This opens a
playable independent copy and autosaves it under your account without requesting
AI generation or changing the original. Ask AI to customize it; Publish releases
your copy as a new public game.

Builder and Portal retain the shared global top bar, including the account menu
and links to Portal, Builder, API console, Browse data, Statistics and OpenAPI docs.
Only the Builder's former three-step tab strip is removed. Portal offline status
and Retry sync are in its sidebar footer. Existing diagnostic authentication stays
unchanged. The service-worker shell cache must be bumped with its asset list
whenever the Portal shell changes.

### Portal

The portal uses the builder's navy, lime, cyan and pink palette below the shared
top bar. New match is a large central card with a searchable game combobox,
game details and a direct solo start button. Type a name to filter the catalog;
use arrow keys/Enter or click a result. The sidebar contains collapsible Your turn, Ongoing, Waiting,
Finished and Open matches sections. Native disclosure nodes and unchanged list
buttons stay stable while polling, preserving collapse state and keyboard focus.
Creating or selecting a match folds the creator to leave room for the game;
the sidebar New match button opens it again. Player counts normally follow prompts;
manual generation overrides remain in the builder's collapsed advanced settings.
Your turn appears only when the signed-in human has a turn to take.


### Match replay and builder emulator

The Portal's Previous move / Next move controls browse recorded move states.
Replay disables game moves; Return to live restores the current match, including
updates received while browsing. Newly started matches retain their initial state and turn, so replay reaches move
zero. Older matches without that snapshot start at the first recorded move. Local practice records
moves on this device; older local sessions can only replay newly recorded moves.
Online history is cached after opening it for later offline browsing.

The Builder supports Pause / Resume and Step (one accepted move, then pause),
Undo / Redo, responsive/phone/tablet preview widths, and an expandable JSON state
inspector. Undo pauses playback so computers cannot immediately overwrite it.
Making a new move after undo clears the redo branch. Restart resets the session.

### Declarative authoring and recorded tests

Stage the candidate with `POST /game-test/submissions`, run the server check
and drive the returned board scenes with `POST /game-test/play`. The final
passing scenario publishes the game by default. Build defers publication
until independent review. See the
[authoring API](docs/agent-game-import.md#declarative-play-tests) for requests
and responses.

## UI tests and CI/CD

Playwright UI tests live in `e2e/` (separate from the Python `tests/`). They start a
throwaway server with an empty data file (`e2e/start-server.py`) and drive the real pages
in Chromium (desktop and phone). Use `page.route()` to mock API responses.

### Running the UI tests

Prerequisites: Node.js 18+ and a Python venv with the server's packages. One-time setup,
from this folder:

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
npm install && npx playwright install chromium
```

The config uses `.venv/bin/python` automatically (CI uses the `python` on PATH). To use a
different Python, set `E2E_PYTHON` to its real path, e.g. `E2E_PYTHON=/Users/me/venv/bin/python`.

```
npx playwright test                       # headless, all tests
npx playwright test --ui                  # interactive, shows each step
npx playwright test --headed              # visible browser window
SLOWMO=800 npx playwright test --headed --workers=1 --project=chromium   # watch it slowly
npx playwright test e2e/portal.spec.ts    # one file
npx playwright test -g "Log in"           # tests whose name matches
npx playwright show-report                # HTML report after a run
```

Every test runs twice: on desktop Chrome and on a phone profile (Pixel 7), except `responsive.spec.ts`, which sets its own screen sizes and runs once. Add new tests as
`e2e/*.spec.ts`; prefer role/text locators (`getByRole`, `getByText`) and auto-waiting
`expect(...)` over fixed sleeps. Record/UI mode does not work in remote VS Code or Codespaces.

### What the UI tests cover

| File | Checks |
|------|--------|
| `e2e/portal.spec.ts` | Title and "Game platform" heading; logged-out visitors see a "Log in" button; match groups (Your turn, Ongoing, Waiting, Finished) start at 0; the page survives a mocked 500 from `/games` with no JS errors; a mocked game appears under "Browse all games" |
| `e2e/pages.spec.ts` | `portal`, `browse`, `invites` and `stats` pages each return HTTP 200 and load without JS errors (one parameterized test) |
| `e2e/login.spec.ts` | Real guest login through the dialog; the name appears in the menu; log out; login survives a reload; the dialog closes with ×; an error shows when account creation fails (mocked 500) |
| `e2e/play.spec.ts` | Search for a game, open it and play a practice match against the computer (click a square, see X); create an online match |
| `e2e/multiplayer.spec.ts` | Two players in two separate browsers join one match; a move by one appears for the other |
| `e2e/responsive.spec.ts` | Desktop-Chrome only: no horizontal scrolling for portal and browse at 360x640, 390x844, 844x390, 820x1180, 1366x768 and 1920x1080; the sidebar drawer opens/closes on phone and laptop; the game frame stays usable and keeps its state when the screen is rotated |

Shared helpers are in `e2e/helpers.ts`: `createUser` and `createGame` call the real API, and
`loginAs` fakes a logged-in browser through `localStorage`. Tests share one server, so give
them unique names (`uniqueName`) and mock the API (`page.route`) when you need a known state.

Not covered yet: Google/phone/email login, joining someone else's open match from the lobby,
the in-builder AI conversation with a real model, publishing/deleting games, and the admin,
console and privacy pages. `tests/web/match-layout.browser.cjs` has more layout checks.

### UI audit: report what doesn't look right

```
npm run audit
```

Unlike the tests, the audit never fails. It opens 8 pages (logged out and logged in) at 6
screen sizes, from a 360px phone to a 1920px desktop, and writes `audit-report/report.md`
(also printed in the terminal), plus a full-page screenshot of each in `audit-report/screenshots/`.
It reports: page-level horizontal scrolling and elements sticking out of the screen (errors),
wide tables/panels that need sideways scrolling, controls with no accessible name, broken
images, JavaScript errors, failed HTTP requests (4xx/5xx except 401), tap targets under 40px on
touch screens, text under 11px, clipped text, and missing `<title>`/`lang`. Identical findings
are grouped across sizes. The audit is in `audit/audit.spec.ts`; add checks to `inspect()`.

### CI/CD

`.github/workflows/ci.yml` runs the pytest suite and the UI tests on pushes to `main` and pull
requests. On a push to `main`, once those and the production-runtime check pass, it SSHes into the Google Cloud VM and runs a
staged deployment using the VM host, SSH user and deploy key configured in GitHub Actions.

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

### Phone login country code

Players can choose a country for local phone numbers or enter a number with
`+` and its international country code. Phone login does not use IP geolocation.

## Portal game builder

**Build** handles bug reports, platform suggestions and game work in one
conversation list. [Report routing and approvals](docs/bug-reports.md#feedback-handling-on-the-review-vm)
cover the trusted worker and proposal handoff. The isolated Build worker
uses the VM's authenticated Codex CLI with GPT-6 Luna. Catalog checks
use medium reasoning and authoring uses high reasoning. Put the existing feedback job's Linux username in a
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

The reviewer gets direct name and alias matches up front. Both review and
authoring can use `search_catalog` to look up titles or mechanics and compare
scores within a category. Results omit hidden aliases. The agent reads pinned
Git objects through `list_core_directory` and `read_core_file`. Only the worker
refreshes the mirror and catalog. The agent's writable scratch files live in a
separate per-build directory.

Each turn runs under a temporary Linux identity in a restricted systemd
unit. The isolated CLI has half a CPU core, 800 MiB of memory without swap,
64 tasks, a 128 MiB temporary workspace with 4,096 inodes, 16 MiB of shared
memory and a 32 MiB file limit. Catalog checks have 15 minutes. Authoring
has 30 minutes plus a single three-minute visual review allowance. The
four-minute idle timeout and six-minute continuous generation limit still
apply. Each unit expires after 45 minutes. The host
separately bounds scratch storage to 16 files of 850,000 bytes each. Git and
catalog caches, platform validation and public web access are outside the CLI
storage quota. Shared previews run in the network-isolated audit slice.

The agent can check literal JSON with `check_json` and run standalone snippets
with `test_javascript` in an embedded QuickJS context. Both accept up to 64 KiB
of UTF-8 input. JavaScript scratch checks allow one second and 64 MiB of heap.
The server and UI profiles use the regular game runtime limits. Neither tool
exposes a shell, a filesystem path argument or a network client.

The host handles the Codex login and
mediates a fixed set of game API calls. The runner cannot access the login
owner's home, the VM config or the review credentials. The builder reads the
authoring contracts, validates its draft and plays the returned declarative
scenes through the game API. The server publishes when the scenarios pass.
Each conversation is bound to at most one game. Check the catalog for
duplicates. A clearly beneficial client-side change can proceed, while
other edits and uncertain requests go to Approvals. A substantially
different game needs a separate conversation. Keep shared APIs general. The worker
uses the VM listener and stores the published game ID in the conversation.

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
affected fields. The worker validates the entire result again before review. Rules and presentation
each allow up to five attempts per structured stage. A request has four candidate
tests. The same context and elapsed time limits apply across repairs in a session.

## Agent game imports

Agents submit a complete game through `POST /games` on loopback.
Both `POST /games` and its `POST /games/declarative` alias create games only.
To update a game, use `PATCH /games/{id}`. All content fields are optional; omitted fields are retained. Changes to
server logic, unit tests or mechanical rules run server checks and random walks;
presentation changes require recorded test-flow evidence for the merged payload.
Name, rules text, images and other metadata changes use relevant lightweight
validation. Playable package changes create a new version. Metadata edits update the latest version in place. See [GAME_DEVELOPMENT_GUIDE.md](GAME_DEVELOPMENT_GUIDE.md) and
[API usage and agent instructions](docs/agent-game-import.md).
