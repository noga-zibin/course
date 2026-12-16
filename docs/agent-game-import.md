# Complete game imports for agents

For writing a game, start with [GAME_DEVELOPMENT_GUIDE.md](../GAME_DEVELOPMENT_GUIDE.md);
this document is the endpoint reference.

For new authoring, follow [Declarative play tests](#declarative-play-tests).
The final passing `POST /game-test/play` publishes the staged package.
`POST /games` and its alias `POST /games/declarative` remain available for
complete packages that already satisfy the recorded verification requirements.
Both POST routes create games only. Use `PATCH /games/{game_id}` to update an
existing game; reusing an existing submission secret in a POST is rejected with
guidance to use PATCH. The API does not call a paid model or claim human approval.
Imported source is checked but not visually reviewed by this API. Retain the
original payload for comparison.

For [declarative games](declarative-games.md), supply `declarative_ui` instead
of `client_code`. `POST /games/declarative` is the same publication path with
the declarative package required. It keeps all existing artifact, translation,
server-rule and recorded-test checks. The schema is at
`GET /games/declarative/schema`; `POST /games/declarative/validate` is a
non-persisting QuickJS presentation probe, not a publication/test-flow bypass.

New submissions include a `category` from `GET /v2/games/carousels` and a numeric
`popularity_score` from 0 through 100. Choose a standing category and score the
game relative to others in that category. New Games and Popular Games are
automatic rows. Either field can be edited later through the games PATCH API.

## Platform games and authorization

All games belong to the platform. Creating a game requires no user ID or account
credentials, and no creator or owner user ID is stored or returned. Each new
game requires a private submission secret. Keep that secret to authorize future
updates. Deletion and unpublishing require `X-Game-Secret` with that secret, or
HTTP Basic authentication with the configured master password. Game-content
updates require the game secret or master password in the PATCH JSON body, as
described below. User account credentials do not authorize game changes.

This game-content capability is separate from administration. Admin pages use
Google sign-in with the fixed `admin_google_emails` list in VM config;
unattended admin APIs use the configured master password through HTTP Basic.
Neither admin sign-in nor that API key replaces the game secret or master
password required for game-content writes.

Use HTTPS except on loopback. Never put passwords in URLs, payload files or
source control. Unknown fields, including `id`, owner, publication and approval
flags, are rejected. Updates name their target in the PATCH URL.

## Request

Content-Type: `application/json`. The machine-readable schema is available through
an unauthenticated `GET /games/schema`.

Required fields:

- `name`, `description`, `allowed_player_counts` (unique integers 1–10).
- `alternative_names` is a required array of up to 16 distinct names, each
  1–80 characters. Include established alternate titles, spellings and
  names in other languages for the same game. For example, Chess can include
  `["Ajedrez", "Échecs", "Schach"]`. Supply `[]` when there are no known
  alternatives. Portal search uses these names alongside the display title.
- `declarative_ui`: a portable package following
  `schemas/declarative-ui.schema.json`. Omit `client_code`; the platform generates
  its compatibility host. HTML game submissions are rejected.
- `server_code`: deterministic QuickJS JavaScript implementing the platform game API.
- `rules`, `ui_instructions`: substantive specifications.
- `tutorial`: `{text, html}`, with a responsive viewport; interactive tutorials
  must meet the existing localization contract.
- `images` contains 4–6 `{caption, svg}` entries. Lead with an original 16:9
  text-free catalog cover, then include 3–5 supporting images. The cover should
  show objects or a moment that players will recognize at phone-thumbnail size.
  See the [cover artwork guide](../GAME_DEVELOPMENT_GUIDE.md#catalog-cover-artwork).
- `unit_tests`: `state_schema`, `view_schema`, `move_schema`, and 3–10 `cases`.
  Include initial, intermediate and terminal examples, complete expected player
  and spectator views, fixed context/seed and terminal payouts. Each case includes
  four `{caption, svg}` view illustrations.
- `translations`: the game's texts translated into every language but the one it
  is written in (7 entries when the game is written in English: `es`, `fr`, `de`,
  `pt`, `zh`, `hi`, `ar`). Each entry has `display_name`, `short_description`,
  `game_logic_rules`, `game_ui_rules`, `tutorial_strings` (every tutorial string
  mapped to its translation) and `client_strings` (every key of the game's
  declarative `strings` map mapped to its translation). Translations must keep every
  `{placeholder}`. The source language's entry is synthesized server-side, so the
  published game carries translations for all 8 languages. The supplied
  translations are also stored as the portal bundle's translations, so the game's
  name, description and in-game strings show translated from the first request
  instead of waiting for a machine translation.

Runtime `game_schemas` are derived from the three unit-test schemas and persisted
with the game; agents do not submit a second potentially inconsistent copy.

Every new game requires a `walkthrough` that demonstrates a complete match.
Explain the objective and the first three moves. Omit `text` on routine middle
moves for autoplay. Give the last move a caption explaining the impending
result. Next plays that move and must end the match. Translate each supplied
caption. See the [walkthrough contract](declarative-games.md#guided-walkthroughs).

The optional `hidden_alternative_names` field follows the same limits as `alternative_names`
and defaults to `[]`. The catalog returns these aliases for search matching.
The Portal displays the title for a hidden alias match.

Set `category` to the ID of the most specific permanent Portal row, such as
`race`, `word-puzzles` or `rummy-matching`. The permitted IDs are in
[`GET /v2/games/carousels`](https://buildplay.fun/v2/games/carousels) and
`GET /games/schema`. New Games (`new`) is automatic. An explicitly
categorized game can appear in both New Games and its category. If omitted
on creation, the catalog uses its curated placement or Miscellaneous.

Optional: `language` (default `en`), `allows_join_mid_match` and
`allows_leave_mid_match` (both default false). Do not enable unsupported handlers.
`all_state_public` is a Boolean, default false. Set it to true only when every
player can see all game state, as in chess or backgammon. Games with private
hands, boards or identities must keep it false. Public-state games skip the
device handoff between turns in local pass-and-play. Hidden-state games can set
`pass_and_play_handoff: false` when everyone can see the same board and the
rules conceal information from every seat. Set it to true for private hands,
boards or choices. Omitting it defaults to showing the handoff for hidden-state
games. Omit it for public-state games. Both flags are versioned and exposed in
catalog summaries and game details. New public-state packages and
changed public server code may omit `viewFor` or return the rules state
directly. See the [shared state contract](server-side-game-api.md#public-rules-state-and-private-projections).
`game_addition_request_id_and_secret` (required, 16–200 characters) is a long
random secret the agent picks when creating the game. Keep it for future PATCH
updates. Only its SHA-256 hash is stored on the game; API responses never return
the secret. Reusing a secret in either POST route is rejected, so a retry cannot
silently create a duplicate or change an existing game. The configured master
password authorizes updates only; it cannot be used to create a game. Do not
send `game_id` in a creation request.

See [the server API](server-side-game-api.md), [translation contract](game-translation.md)
and `game_artifacts.validate_artifact` for the authoritative detailed contracts.
`examples/agent-game.json` is a runnable counter-game request example.
Its test images are schematic illustrations, not captured gameplay screenshots.

## Updating a game

`PATCH /games/{game_id}` is the single API for changing game content. The URL
must identify an existing game. The JSON body must include
`game_addition_request_id_and_secret`, containing either that game's original
submission secret or the configured master password. A different game's
secret is rejected. An optional body `game_id` must match the URL; it is useful
when sending an already tested complete payload. User account credentials do
not authorize a patch; use the game secret or master password.
A master-password update preserves the game's original secret.

Every content field accepted by the complete import is optional in PATCH:
`name`, `description`, `alternative_names`, `hidden_alternative_names`, `category`,
`allowed_player_counts`, `allows_leave_mid_match`,
`allows_join_mid_match`, `all_state_public`, `pass_and_play_handoff`, `match_display`,
`declarative_ui`, `client_code`, `server_code`,
`language`, `rules`, `ui_instructions`, `tutorial`, `walkthrough`, `images`, `unit_tests`,
and `translations`. Omitted fields retain their current values. Supplied
objects and lists replace that field, so send a complete replacement object
for `declarative_ui`, `unit_tests`, `tutorial`, `walkthrough`, or `translations`. Explicit
`null` and unknown fields are rejected. To replace just the carousel cover, send
`cover` as one `{caption, svg}` object and omit `images`. Runtime state/move/view schemas are
derived from `unit_tests`; change those schemas through that field.
A category-only update changes the catalog assignment without recording a
new play test or incrementing the game version. The PATCH request schema is
in `/openapi.json` and `/docs`.

The server combines the supplied fields with the current version, compares
actual values, and validates the fields and dependencies that changed:

| Actual change | Validation |
|---|---|
| `server_code`, `unit_tests`, allowed player counts or join/leave behavior | Validate test artifacts, schemas and rosters; run approved examples, settlement and move checks, and random walks against the resulting server logic. A fresh recorded presentation test flow is not required when the presentation is unchanged. |
| `declarative_ui` or its generated `client_code` | Validate the resulting presentation and localization, including its examples, and require the complete recorded `/game-test/*` flow for the resulting full payload. |
| Walkthrough | Validate translated captions and replay at least one legal move against the resulting rules. |
| Name, description, textual `rules`, `ui_instructions`, tutorial, images, language or translations | Validate the relevant text, translation, tutorial or image contracts and size limits. Do not run random walks or require a recorded presentation test flow for these edits alone. |
| `all_state_public` | Validate the flag and size limits. Setting it to true requires identical state and view schemas and an omitted or identity `viewFor`. It also clears the stored handoff flag. |
| `pass_and_play_handoff` | Validate that the resulting game has hidden state. This field needs no server-logic checks or recorded presentation flow. |
| `match_display` | Validate the platform layout and display options. Apply them across the game’s versions without changing pinned rules, reducers or walkthroughs. |
| Supplied values equal the current values | No new game version or heavy validation. |

Changing textual `rules` documents the game; changing `allowed_player_counts`
or join/leave flags changes runtime behavior and requires server verification.
If several categories change, their validations all apply. Existing fields
remain available to validate dependencies: for example, changed unit tests run
against the retained server code, and changed server code uses retained tests.
A patch cannot remove required code or leave the stored package and runtime
schemas inconsistent. Matches retain their pinned code and presentation. A
metadata edit is visible on matches pinned to the version being edited.

### Match display options

Set optional `match_display` fields on creation or PATCH. The live
`GET /games/schema` documents the accepted keys. A PATCH replaces the entire
settings object. Send `{}` to restore platform defaults. A downloaded match
keeps using the saved settings while offline and refreshes them when it next
loads its package online. Use `GET /games/{game_id}/match-display` to read
the settings without downloading the game’s executable package.

- Use `compact_landscape`, `fixed_frame`, and `landscape_max_aspect` for
  match framing. Use `fit_board` to fit the visible boards and playable
  objects within the match frame. Use `camera_enabled` to override the game’s
  camera setting in matches, including existing matches. Use
  `controls_below_board` to place the controls underneath.
- Use `animate_own_paths` to play the scene’s authored paths on your own moves.
  Use `move_pulse` to mark newly added or changed piece types on specified boards.
- Use `show_destinations` to expose the selected piece’s available destinations,
  with piece outlines hidden during a drag. Use `instructions_piece` to
  suppress a redundant help piece when the match
  menu already provides instructions.
- Scene filters and style overrides refer to the game’s declared IDs and string
  keys. `conditional_labels` tests your audience’s projected view.
  `grid_move_identity` can associate a previous and current piece by authored
  row and column paths when IDs are position-based. Prefer stable piece IDs
  when authoring a new reducer.
- Private pass-and-play feedback is configured with `turn_feedback`. See the
  [rules API](server-side-game-api.md#local-turn-feedback).


For a presentation update, construct the complete resulting import payload,
record the full test flow for it under the credential used by PATCH, and then
send the changed fields to PATCH. Trace matching uses that merged payload,
not the small patch body. When using the master password, record the flow under
the master password; the target game ID is excluded from trace identity.
If PATCH reports that the merged payload differs from a recorded test, compare
the listed fields against the complete tested package. PATCH retains the latest
published value for every omitted field. Include the tested values for those
fields, or record a new test for the exact result of merging your changes into
the current version. A successful test status applies to that submission.

For example, renaming a game requires no gameplay validation:

```python
response = httpx.patch(
    base + '/games/' + published['id'],
    json={
        'game_addition_request_id_and_secret': os.environ['BUILDPLAY_GAME_SECRET'],
        'name': 'A clearer game name',
    },
    timeout=35,
)
response.raise_for_status()
updated = response.json()
```

A successful PATCH returns 200 with `GameOut`. Metadata-only changes update the
latest version in place. Changes to the playable package (code, presentation,
test contract, runtime rules, or state visibility) create a new version, so
matches and offline clients can keep their pinned gameplay behavior. Before this change, both POST routes could update by secret and
PATCH accepted owner credentials. Migrate existing update clients to PATCH,
retain the published game ID, and include the game secret or master password
in every update.

To edit search names, send `alternative_names` or `hidden_alternative_names` with
the complete replacement array for each changed field. Send `[]` to clear a
field or omit it to keep its current names.

## What creation validates

Every check below runs before any write: a failure returns 422 and nothing
is inserted. The checks, in order:

1. **Request shape.** `Content-Type: application/json`, no content encoding,
   `Content-Length` ≤ 900,000 bytes, 15 s upload deadline, at most 2
   concurrent validations (429 + `Retry-After: 15` when busy).
2. **Payload schema.** Strict pydantic model (`extra='forbid'`): `name`
   1–200 chars, `description` 1–2000, `rules`/`ui_instructions` 1–20000,
   `language` one of the 8 supported locales, `allowed_player_counts`
   unique integers 1–10, each code field 1–200,000 chars, 4–6 images,
   `game_addition_request_id_and_secret` 16–200 chars, required.
2a. **Recorded test flow.** Stage the exact candidate with
   `POST /game-test/submissions`, run the server check, and complete the
   [declarative play tests](#declarative-play-tests). New games cannot be imported before completing their declarative scenarios.
   Older submissions and existing-game automation can still use the trace
   endpoints. The Portal builder uses declarative play for gameplay edits.
3. **Translations — all 8 languages.** `translations` must cover exactly the
   7 languages other than the game's own language. Each entry is checked for
   exact key coverage of the client string table and the tutorial vocabulary
   (the tutorial page's strings plus every walkthrough caption),
   non-empty values, and exact `{placeholder}` preservation for
   `display_name`, `short_description`, `game_logic_rules`,
   `game_ui_rules`, tutorial strings and client strings. The source
   language's entry is synthesized server-side, so the published game
   carries translations for all 8 languages (en, es, fr, de, pt, zh, hi,
   ar). The supplied translations are seeded into the portal bundle, so the
   game shows translated from the first request.
4. **Artifact validation (all 7 steps).** The understanding, identity, logic,
   UI, tutorial, images and tests artifacts are validated against the game
   artifact contract: schemas are real Draft 2020-12 JSON Schemas, unit tests
   have 3–10 cases with initial/intermediate/terminal coverage, images meet
   the size/format rules.
   For new games, report the [match outcome](server-side-game-api.md#match-outcomes)
   on terminal moves and record the same value as `expected_outcome` in
   terminal examples. Include a free match example so the result is checked
   with a zero-token pot.
5. **Test-case rosters.** Every unit test's `ctx.players` length must be one
   of `allowed_player_counts` (a human plus a computer is two seats).
6. **Declarative localization.** The package declares its finite `strings` map
   (≤ 400 keys); translations must cover those keys and preserve placeholders.
   Every text the server writes (including `InvalidMove` reasons, log lines and
   state labels) must match a `server_…` template. Render UI text from the
   viewer's `message.strings`, using whole translated templates rather than
   building sentences from fragments. The host supplies locale and direction.
7. **Size caps.** Each SVG ≤ 120,000 bytes, combined workflow ≤ 400,000
   bytes, stored package ≤ 900,000 bytes.
8. **Deterministic verification suite** (`run_checks`, all five checks):
   - **Approved examples.** Every unit test case runs `newMatch`, `viewFor`
     (mover and other/spectator, before and after), `applyMove` (or
     `playerLeft`) and checks the exact expected state, turn, payouts and
     views. It also checks `expected_outcome` when the example supplies it.
     Every call runs twice for determinism.
   - **Settlement probes.** Non-seat leave rejected; forfeit with 2 humans /
     solo / human-vs-computer (pot to the departing human only, never a
     computer); post-end leaves return recorded state/payouts unchanged;
     continuing leave excludes the leaver from the turn; duplicate leave is
     a no-op.
   - **Move agreement.** `randomMove` (24 samples) and `computerMove`
     (every difficulty) on every approved before-state plus a played-out
     mid-game position: every returned move must be accepted by `applyMove`;
     generators deterministic, ≤ 100 ms, never null on a live position.
   - **Localization.** The declared strings and server-text checks from (6).
   - **Random walks.** The server code is loaded in QuickJS (a load error
     fails the import) and played: up to 1000 walks of up to 1000 moves,
     each from a fresh random seed, a random player count from
     `allowed_player_counts`, each player randomly human or computer with a
     random stake. Each step picks a player from the turn, gets a move from
     `computerMove` or `randomMove` (each half the time), applies it with
     `applyMove`, and calls `viewFor` for every player and for a spectator.
     On ~2% of steps a player joins (`playerJoined`) or leaves
     (`playerLeft`). Malformed moves are fuzzed at every step (they must be
     rejected with `InvalidMove` or return a valid result, never crash).
     Every result is checked against its JSON Schema (state, move, view),
     and every function is called twice with identical arguments and seed —
     the results must be identical (determinism). Each call is limited to
     100 ms and 64 MB (`playerLeft` gets 2 s, for `ctx.estimateWinChance`).
     Exceeding a limit, throwing anything other than `InvalidMove`, or
     returning an invalid result (empty turn, turn naming a non-player,
     payouts not summing to the pot or paying a computer, a leaver's payout
     outside 0..pot) is a game bug and fails the import. Reaching 1000
     moves without the game ending is not an error. The whole suite runs
     in a 200 s subprocess; if no walk finishes in the budget the game is
     reported too slow.
   - **Walkthrough replay.** Every new game must supply a walkthrough. Its
     steps are replayed from a fresh `newMatch` (smallest allowed player
     count, all seats human, deterministic seeds and context): every scripted move
     must be accepted by `applyMove` in sequence, played by the seat whose
     turn it is, and every resulting state must satisfy the game's schemas
     (the engine validates each call's result). A move scripted after the
     game has ended, or one the rules reject, fails the import with an error
     naming the step.
9. **Failure reporting.** When verification fails, the 422 response names
   the failing checks and, for each failure, gives the exact reproduction:
   the function and error message (with the JavaScript stack), the walk's
   seed (replaying it reproduces the walk), the player count and move
   number, the `ctx` (players, pot, move count), the exact arguments passed
   to the function, the result it returned (when it returned one), how long
   the call took and how much memory it used against their limits, and the
   last few moves before the failure. The game is not inserted.

## Limits and responses

Limits count UTF-8 bytes: entire request 900,000; each code field 200,000; each
SVG 120,000; combined import package 400,000 (the translations count toward it).
Existing tutorial/artifact limits also apply. The smaller combined limit leaves
room under Firestore's document limit for both code fields and package metadata.
The complete stored package, including the derived runtime-schema copy, is also
capped at 900,000 serialized bytes. Compressed uploads are rejected.
Chunked requests have the same cumulative limit. Uploads have a 15-second deadline.

- 201: complete `GameOut` for the newly published game, version 1; save its `id`.
- 400: malformed Content-Length.
- 408: upload deadline exceeded.
- 413: request too large.
- 415: unsupported media type or content encoding.
- 422: malformed payload, missing or incomplete translations, artifact validation or code checks failed/timed out.
- 429: both per-process import/validation slots occupied; retry after 15 seconds.
- 5xx: infrastructure/storage failure; do not assume success.

Validation runs before any storage write, reusing the game artifact validators,
example tests, localization checks, random walks and the existing QuickJS limits.
An isolated validator process has a 200-second wall deadline, including schema
validation. Errors never echo the full submitted source. Persistence creates the
published game with its import package (including translations), and seeds the
portal bundle with the supplied translations.

If a creation response is lost, inspect the published games and compare name
and source before retrying. Reusing the same submission secret will be rejected
if the first request succeeded. Save the game ID and use PATCH for subsequent
changes. Validation concurrency is bounded per server process; there are no
distributed user quotas.

## Declarative play tests

Before submission, `POST /game-test/javascript` can evaluate a standalone
QuickJS snippet. Send `secret`, `source`, and optionally `profile` (`scratch`,
`server`, or `ui`). This uses the same game credential format as the other
test calls and does not require a submission ID. The final expression must be
JSON-compatible. A successful run returns `{"ok":true,"result":...}`. A
JavaScript failure returns `{"ok":false,"error":"..."}`. Source and serialized
result are bounded to 64 KiB each. See the
[development guide](../GAME_DEVELOPMENT_GUIDE.md) for the sandbox limits.

1. Read `GET /games/schema` and `GET /v2/games/carousels`. Prepare the game
   package and generate a private game secret. For a gameplay edit, stage the
   complete merged package with its existing `game_id`.
2. Send `POST /game-test/submissions` with `secret`, `game_name` and `body`.
   The body's `game_addition_request_id_and_secret` must match `secret`. Keep
   the returned `submission_id`.
3. Send `POST /game-test/server-check` with `secret` and `submission_id`.
   Continue once it returns `passed: true`.
4. Send `POST /game-test/play` with those same two fields. Read the returned
   `scene`, `view`, `player_index`, `configuration`, `goal` and `revision`.
   Repeat the endpoint with the current revision and up to 16 UI events from
   the scene. Each event is applied in order. For example:

   ```json
   {
     "secret": "<private credential>",
     "submission_id": "<submission ID>",
     "revision": 0,
     "events": [
       {"type": "tap", "id": "piece-4"},
       {"type": "drop", "id": "piece-4", "piece_id": "piece-4", "target_id": "square-8"}
     ]
   }
   ```

Set `suggest: true` to get a preview of the next batch in `suggested_events`.
Suggestions use the candidate's move selectors and actual reducer. The preview
does not count as play. Submit the returned events with the current revision to
advance the scenario.

The server owns the match seed, rules state and each seat's local interaction
state. It runs the game's reducer and applies any emitted move through the
authoritative rules. Use target IDs in the scene for drags. Use the supported
piece actions for rotations, flips and scaling. Use `change` for controls
accepting values. The response reports how many events it applied. A sequence
stops when a scenario ends, so refresh IDs before sending the next sequence.

Competitive pass-and-play requires a terminal win for each seat at each allowed
player count. Use explicit terminal outcomes in the package examples. Games
whose examples establish a cooperative or noncompetitive completion can use a
finish goal instead. Computer scenarios advance the bots on the server and
check that the configured human seat can make a move. Multiplayer scenarios
run to a terminal state. The plan covers the five viewport profiles and both
orientations. The reducer receives the dimensions in
`state_changed.test_viewport`. This checks declarative scenes and action
semantics. Browser rendering and physical gesture behavior have separate
platform coverage.

When the outcome misses a goal, the response is `restart_required`. Send the
current revision and `"restart": true` to retry that scenario with a fresh seed.
Sending only the secret and submission ID reads the current scene. A stale
revision returns the current state with `stale_revision: true`, so a retry
cannot play the same event twice. If you change the candidate, stage it and
run the server check again.

The final passing call publishes the stored package and returns
`status: published`, `game_id` and `version`. Read the published game with
`GET /games/{game_id}` and verify the chosen carousel. Updates use the existing
game and version rules.

## Instructions for a game-writing agent

Use steps 1–6 below for an authorized new-game task. For an explicitly authorized
edit to an existing game, use the update workflow afterward. Keep unrelated games
and production settings outside the task's scope.

1. Read the agreed spreadsheet row and instruction document, if supplied. State
   variants and supported player counts. Do not copy or edit an existing game.
2. Read the contracts linked above. Design rules, legal moves, hidden-information
   filtering, deterministic randomness, terminal conditions and exact pot payouts.
3. Implement server rules and a declarative presentation. Supply a tutorial, cover,
   supporting illustrations and a complete walkthrough with an explained opening and finish. Use translation tables, accessible controls and
   player/spectator views. Never expose secret state through `viewFor`.
4. Write independent rule assertions and illegal-move tests. Supply the
   initial, intermediate and terminal examples and run random walks to
   completion. Drive the complete candidate with the declarative play tests
   above and report which scenarios passed.
5. Submit only to the agreed isolated test instance with your assigned account.
   Record the validation results and the game ID from the final
   `status: published` response. A 201 from staging inputs is a submission receipt.
6. Obtain deployment/publication authorization where needed before submitting to
   production. Do not alter production settings, existing games or other users' games.

For an authorized existing-game edit:

1. Read the current game and identify its exact game ID. Read its submission secret
   or the configured master password privately; never paste it into prompts, logs,
   source control or saved payload artifacts.
2. Prepare only the changed content fields for `PATCH /games/{game_id}`. Inject
   `game_addition_request_id_and_secret` when sending the request. Omit unchanged
   fields instead of sending `null`; schemas are part of `unit_tests`, not a
   separate `game_schemas` field. Account credentials or HTTP Basic alone do not
   authorize this endpoint.
3. For server code, unit tests or mechanical rules, run their relevant correctness,
   schema, example, determinism and random-walk checks. For declarative presentation
   changes, test the complete merged package and record the required REST flow
   with the same update credential. For names, descriptions, textual rules, images
   and other metadata, use the relevant artifact/translation checks. Keep any
   broader audit coverage explicitly required by the task; the API does not require
   random walks or test-page evidence for every metadata patch.
4. Send the PATCH, expect HTTP 200, and verify the returned game ID/version and
   requested changes. Preserve its original secret and historical versions. If the
   response is lost, inspect that same game before retrying. Both POST game routes
   create new games only and must not be used to update an existing game.

For a batch, assign one game per agent only when delegation is explicitly
requested. Keep credentials out of agent prompts and payload artifacts. Track
successes and failures individually; do not silently substitute duplicate games.
