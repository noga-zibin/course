# Developing games

All playable games use a declarative presentation package and authoritative
JavaScript rules. Start with [Authoring declarative games](docs/declarative-games.md)
and the [interaction requirements](docs/declarative-game-requirements.md).

Read [match kinds, ownership and cloud saves](docs/match-kinds.md) before changing
match logic or Portal flows. Every match is cloud-backed. Private `computer` and
`pass_and_play` matches belong to one account and use deterministic downloaded
rules for unlimited offline turns, with cloud sync on reconnect. Shared
`multiplayer` matches contain humans only and use the authoritative server move,
invite and notification APIs. Game rules must work with stable seat identities
in all supported kinds; pass-and-play does not create additional accounts.

Use the numbered steps to create a new game. For an authorized edit to an existing
game, follow the partial-update instructions below.

For a named traditional game, check the BuildPlay catalog, verify the standard
rules against public references, and write original rules and presentation from
an empty draft. The Portal builder fetches the category list, rehearses the
rules to produce a walkthrough and replay examples, and plays the candidate
through the declarative scene API. Build requires independent approval of the tested
package before publication.
It has public web search, scoped BuildPlay API tools and optional temporary
scratch files. Use `write_scratch_file` and `read_scratch_file` with plain
filenames. The scratch directory is deleted when the request ends.

## Plan a game a player can recognize

Describe the first meaningful decision before designing the screen. Identify
the objects in play, what each seat knows, which choices are legal and how
the player selects, changes and commits one. Repeat for the busiest turn.
For a traditional game, check the physical layout and conventions as well as
the written rules. For an original game, choose a consistent visual theme and
make its central mechanic clear from the opening position.

Give the play area the most space. Group each player's pieces and resources,
keep scores near their owners and use a consistent color, outline and shape
language for selection and legal destinations. Make the last change easy to
follow. A new player should see what to do without opening the rules.

## Verify essential mechanics

During research, list observable, reachable decisions in the mechanics checklist.
Include special moves, multi-object choices, legal responses to shortages, scoring
and endings. The host locks this list before implementation. A separate isolated
tester writes [executable acceptance cases](docs/build-mechanics.md). Each case
starts at a real deal or position. Show how to reach each important action and
what changes when it succeeds. Preserve valid alternatives when repairing a
defect. Never simplify away a requirement to make a simulation finish.

For a focused question or piece of work, use `consult_specialist`. Check the
answer before incorporating it. A specialist has no publishing or delegation
tool. Only public research roles have web search. Keep private details out of
research tasks. On a failed UI search use `set_mechanic_path` to supply the
numbered case's real sequence of gestures. The host still requires the original
move and replays the events.

## Implementation

The builder also has a shared read-only `core/` directory containing the
tracked GitHub repository. The worker refreshes `main` before authoring
and pins that commit for the build. Use `list_core_directory` to find files
and `read_core_file` to page through UTF-8 source when a contract needs
clarification. Write new game code in the draft or scratch files.

Use `test_javascript` to run a self-contained snippet before submitting the
game. This calls `POST /game-test/javascript` with `source`, an optional
`profile`, and the game credential supplied by the worker. Put a JSON-compatible
value in the final expression. The API returns `{"ok":true,"result":...}` or
`{"ok":false,"error":"..."}`. The default `scratch` profile allows one second
and 64 MiB of QuickJS heap. Use `server` for the 100 ms and 64 MiB rules
budget, or `ui` for the 50 ms and 16 MiB presentation budget. All profiles
use a fresh, isolated QuickJS context with a 256 KiB stack and no filesystem,
network, DOM, or game-specific globals. For example, evaluate board setup and
starting inventories for every supported player count. Continue through the
normal submission, server checks, and scene play tests afterward.

Before locking mechanics, estimate the number of server moves in a long match
across all seats, including setup and repeated phases. Each random walk must
finish within 1,000 moves. Resolve automatic steps together when no decision
intervenes. Keep every player decision and never end play on an artificial timer
or move count to pass validation.

For a series of scored units, default to a complete deal or round when it has a
meaningful outcome. Keep all scoring, bonuses and progression, including effects
on the next starting position. Explain the format in the description, rules and
reply. Show the earned result on the final board. Preserve multiple rounds when
the player requests them or the game needs them for strategic decisions or a
meaningful outcome. If the required format cannot fit, propose reusable platform
support and report the limitation.

For an action that commits someone to a later choice, establish the decision
window from the rules. Record what the player knows then, what they must
demonstrate, which replies are binding and how the rules resolve failure.
Keep strategy advice separate from move legality. Check any claimed guarantee
about unseen outcomes against the source. When the requested format allows it,
prefer an established digital convention with observable prerequisites. Document
it and preserve all decisions, including risky ones allowed by the rules.

1. Write deterministic rules implementing the [server game API](docs/server-side-game-api.md).
   In a structured Portal build, supply callback bodies only. The worker gives
   `new_match` just `ctx`. The `apply_move`, `computer_move`, `random_move` and
   `view_for` bodies receive `state`, `ctx`, a numeric `playerSeat` and a string
   `id`. Only `apply_move` receives `move`. For a player,
   `ctx.players[playerSeat].id === id`. A spectator has `playerSeat === -1`
   and `id === null`. Pass these values explicitly to shared helpers.
   Return seat indexes in structured `turn` arrays. The worker converts them
   to player IDs. Always use string IDs in `winner_ids` and as payout keys.
   Standalone server code uses the server API directly and derives seat
   indexes from the roster when needed.
   When a move ends the match, return `turn: null` and report the
   [outcome](docs/server-side-game-api.md#match-outcomes) from your rules,
   including in free and offline matches. Use `win` with the winning
   player IDs, `draw` for a tie, `loss` for a solo or cooperative defeat, or
   `finished` for a game that ends without a competitive result.
   On irregular boards, derive setup and legal movement from one coordinate system.
   Check point and region sizes and starting inventories for each supported roster.
   Check where neighboring regions connect. A straight jump uses the same direction
   from source to midpoint and midpoint to landing. A chain may change direction
   only after completing a jump.
   For races with several pieces, the computer should advance the whole side toward
   distinct goal slots and clear starting areas so other seats can finish. Rehearse a
   complete game to catch bots that undo moves or get stuck at a goal entrance.
   For auction games, exercise a bid through the end of play and check what
   happens if everyone passes. Rehearsal can choose a legal opening bid to
   reach the later phases. In trick-taking games, check the opening lead,
   following suit, and the lead after each completed trick.
   Give the computer a strategy grounded in what its seat can see. Check a
   position with an immediate win, one with an obvious threat, and a choice
   between short-term points and progress. Use random play to explore other
   branches. Preserve the player's decisions even when a bot would always
   choose one option.
2. Define state, move and view schemas and complete initial, intermediate and terminal examples.
   For public games, omit `viewFor` or follow the [identity view contract](docs/server-side-game-api.md#public-rules-state-and-private-projections)
   and derive player-specific display data inside the presentation reducer.
   For hidden-state games, compare the full `viewFor` result for every seat
   and a null spectator. For each reveal, test the positions immediately before
   and after the accepted action that makes the information public, even when
   both positions share a phase. In Bridge, dummy's cards stay private when
   bidding ends and become public only after the opening lead. Check that the
   reveal persists after the first trick is cleared. Check nested fields,
   legal moves and history for hidden identities. The renderer receives the
   projection, so hiding a piece visually does not protect its data.
   When indistinguishable pieces can pass through private hands, swap two
   identical copies and compare the public projections after each returns
   to play. Expose a public placement ID independent of the physical copy.
   Keep private move handles and internal history out of public records.
   Set `pass_and_play_handoff: false` when the board and gameplay
   information are shared and the rules conceal secrets from all seats. Keep
   the handoff for private hands, roles, clues or choices shown to one seat.
   Seat labels, orientation and legal-action controls can vary on a shared
   board. See the [handoff contract](docs/server-side-game-api.md#pass-and-play-handoff).
   Include `expected_outcome` in the terminal examples. Cover a zero-token
   ending and any ties or other distinct endings supported by the game.
3. Build a `declarative_ui` package conforming to [the schema](schemas/declarative-ui.schema.json)
   and the [tabletop interaction requirements](docs/declarative-game-requirements.md#2-model-the-physical-game).
   Use the [shared piece types](docs/declarative-games.md#shared-game-pieces) for
   cards, piles, dice and counters. A card's piece text supplies its face, such
   as `Q♥`, so the same renderer draws its rank, suit and back across devices.
   Keep the last accepted move in authoritative state and its filtered view,
   including the source, intermediate stops and destination needed for replay.
   Implement optional `gameUI.getLastMoveAnimations(view, scene)` to return
   ordered piece paths; see [the move-animation contract](docs/declarative-games.md#describe-the-last-moves-paths).
   The portal animates opponent moves and applies your own moves immediately
   by default. Return optional `animations` alongside `scene` to animate a
   local interaction or your own accepted move, such as rotating a tile.
   See [explicit scene animations](docs/declarative-games.md#animate-your-own-turn-and-local-interactions).
   Use [match display options](docs/agent-game-import.md#match-display-options)
   when the match host should change framing, show destinations, or animate
   confirmed moves for the person who made them.
   In a structured build use `{}` for `match_display_json` by default.
   Supply only the settings object, for example `{"controls_below_board":true}`.
   The rules stage already saved the name, description, category and rules.
4. Inspect the reducer with `POST /games/declarative/validate` as needed. Use
   the [declarative play tests](docs/agent-game-import.md#declarative-play-tests)
   to exercise the actual controls and their effect on game state. Review
   enabled actions, piece visibility, spectator views and complete matches.
   Inspect the opening and finish in the walkthrough and check a live turn
   and a waiting turn at phone size. Measure primary touch targets after the
   host fits the board. Aim for at least 44×44 logical units at the default fit.
   Check that labels and faces remain readable and each object can be tapped.
   When the Builder cannot infer a long interaction from a legal move,
   provide `action_paths` to `make_game_materials`, keyed by the 1-based
   rehearsal move number. The server checks each event against the scene
   and verifies that the final event plays the rehearsed move.
5. Write a [guided walkthrough](docs/declarative-games.md#guided-walkthroughs) that
   teaches someone who has never read the rules. Introduce the goal, play a
   complete match, and explain the decisions behind up to the first three moves.
   Omit text on routine middle moves. Explain why the final move will end
   this match and let the reader play it with Next.
   Include rules, UI instructions, tutorial, a catalog cover, supporting SVG
   illustrations, all translations and an `alternative_names` array. Research established names,
   regional spellings and names in other languages for the same game. Portal
   search uses these names regardless of the player's selected language. Use
   an empty array when you cannot confirm an alternative.
6. Read the standing categories from `GET /v2/games/carousels`. Set the
   closest `category` and a `popularity_score` from 0 to 100. Stage the complete
   package with `POST /game-test/submissions` and run
   `POST /game-test/server-check`.
7. Call `POST /game-test/play` to get the scene and goal. Send events from that
   scene for each goal. The server supplies each
   scenario, including the winning seats, play modes and viewport profiles.
   Save the returned game ID and verify the game in its Portal category.
   In the Portal builder, `test_game_draft` starts the checks and `play_game`
   continues the same submission. The final scenario returns `status: review`
   for a deferred Build. The host alone calls `POST /game-test/publish` after
   approval of this exact candidate. Ordinary manual submissions still receive
   `status: published` from the final scenario.
   For a long scenario, `play_suggested` previews bot-selected UI events and submits
   them in bounded batches through the same play API. The server still checks each
   submitted event and the scenario outcome.

## Review the rendered draft before translation

In a staged new build the Portal returns the cover at 256×144 and samples
from the shared web renderer. Review the opening, a busy live turn in portrait
and landscape, a waiting seat when applicable, and the walkthrough through
the final choice and result. The pictures use synthetic play and English
strings. They show the game panel, excluding the surrounding Portal.

- Trace a move from the visible board. Check that someone can find an alternate
  legal choice and change a partial selection. Fix tiny faces, overlapping
  hit areas, duplicate controls and any menu of internal move IDs.
- Compare the active and waiting views. Preserve the visible game when input
  is disabled. Check that the walkthrough captions match the visible pieces
  and the final score and winner are apparent.
- Check the smallest reported SVG button bounds alongside the image. Bounds
  alone cannot detect occlusion or guarantee a usable touch target. Reflow
  cramped content and remove wasted margins before reducing sizes.
- Submit complete replacements for changed presentation fields. The worker
  repeats validation and review for up to two rounds of edits. Translate the
  accepted version. Check that longer translations and RTL text still fit.

If rendering is unavailable, use the scene counts, source and fitted-size
estimates and state that limitation. Static previews complement the recorded
interaction tests. They cannot verify gestures, timing or native device layout.

## Catalog cover artwork

Make original cover art that helps players recognize the game and want to try
it. Show distinctive equipment, pieces or a representative moment in play.
Search for public photos or illustrations of the game when references can help.
Look at which objects, angles and lighting make the game clear, then compose
your own artwork. Use translucent offset shapes for shadows. The renderer
accepts inert SVG shapes and gradients and rejects filters and CSS.

Use a full-bleed, text-free 16:9 SVG with a strong focal point, clear silhouettes
and enough contrast to read in a phone carousel. Check the cover at thumbnail
size before submitting it. Keep the gameplay diagrams as separate supporting
images. Supply the cover artwork as `cover_svg` when you call
`make_game_materials`. See the [image requirements](docs/agent-game-import.md#request).

## Updating an existing game

On the VM use `http://127.0.0.1:8003` for authoring and testing.
Use `PATCH /games/{game_id}` for updates. Send only the content fields that should
change; omit unchanged fields instead of sending `null`. Both visibility flags
are accepted on creation and edits. Only hidden-state games accept
`pass_and_play_handoff`, and publishing as public clears that option.
PATCH returns HTTP 200;
the POST routes create new games only (HTTP 201). Server logic, unit-test and
mechanical-rule changes run server checks and random walks;
presentation changes require the recorded test flow for the complete resulting
payload. Name, textual rules, images and other metadata edits need only the
relevant artifact/translation checks. See [partial updates](docs/agent-game-import.md#updating-a-game)
for the authentication, merge and validation contracts.

The [Tic-tac-toe package](games/declarative/tictactoe.json) and the
[standalone import example](examples/agent-game.json) show the submission format.
Build and test new games through the development flow above. Fetch an existing
game’s current package from the API before editing it. See the [declarative
game guide](docs/declarative-games.md) for the renderer contract.

Legacy HTML games remain in the database for [future migration](docs/html-game-retirement.md).
Their source and original artifacts are available from the legacy read API.
The portal, authoring API and match API support declarative games only.

## Shared platform changes

Build or revise one game per conversation. Check the catalog for equivalent
games before creating one. Keep game-specific logic, UI and assets in the game
package. Never add a special case for a game in the platform. If an API is
missing, describe a reusable capability for any future game. In isolated Build,
use propose_platform_change, then resume game work after verification.
