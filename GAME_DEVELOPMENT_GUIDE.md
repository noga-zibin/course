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
an empty draft. The Portal builder rehearses public-state rules to produce a
walkthrough and replay examples. It previews the exact draft in Playwright,
records the required match traces, and publishes the candidate after it passes
those checks.

1. Write deterministic rules implementing the [server game API](docs/server-side-game-api.md).
   When a move ends the match, return `turn: null` and report the
   [outcome](docs/server-side-game-api.md#match-outcomes) from your rules,
   including in free and offline matches. Use `win` with the winning
   player IDs, `draw` for a tie, `loss` for a solo or cooperative defeat, or
   `finished` for a game that ends without a competitive result.
2. Define state, move and view schemas and complete initial, intermediate and terminal examples.
   For public games, omit `viewFor` or follow the [identity view contract](docs/server-side-game-api.md#public-rules-state-and-private-projections)
   and derive player-specific display data inside the presentation reducer.
   For hidden-state games, compare `viewFor` for every seat at the same position
   in each phase. Set `pass_and_play_handoff: false` when the board and gameplay
   information are shared and the rules conceal secrets from all seats. Keep
   the handoff for private hands, roles, clues or choices shown to one seat.
   Seat labels, orientation and legal-action controls can vary on a shared
   board. See the [handoff contract](docs/server-side-game-api.md#pass-and-play-handoff).
   Include `expected_outcome` in the terminal examples. Cover a zero-token
   ending and any ties or other distinct endings supported by the game.
3. Build a `declarative_ui` package conforming to [the schema](schemas/declarative-ui.schema.json).
   Keep the last accepted move in authoritative state and its filtered view,
   including the source, intermediate stops and destination needed for replay.
   Implement optional `gameUI.getLastMoveAnimations(view, scene)` to return
   ordered piece paths; see [the move-animation contract](docs/declarative-games.md#describe-the-last-moves-paths).
   The portal animates opponent moves and applies your own moves immediately
   by default. Return optional `animations` alongside `scene` to animate a
   local interaction or your own accepted move, such as turning a Twist Five
   plate; see [explicit scene animations](docs/declarative-games.md#animate-your-own-turn-and-local-interactions).
   Games without this function keep the existing default animations.
4. Review scenes in `/static/declarative-test.html`; validate them with
   `POST /games/declarative/validate`. Include phone/tablet, spectators, covered
   pieces, available actions and complete matches in the review.
   In a live web match, open the match menu to enable **Sound on** and check the
   shared move feedback: placements pulse, cards flip, dice roll, moving pieces lift,
   and captured pieces shrink away. Sounds default off, save per browser, and play
   only for newly accepted moves. Check with reduced motion enabled as well.
   In the published **Battleship** game, start a match from the Portal game
   page. During setup, tap an arrow once to lay the selected ship in that
   direction. **Next ship** changes the ship and **Rotate ship** changes its
   direction. Check that unavailable starting squares prevent overlaps and
   touching ships, including diagonal contact. Review all five placements,
   then select **Confirm fleet**. **Undo last ship** also works after placing
   the fifth ship. **Deploy random fleet** replaces the entire draft and
   submits it immediately. In battle, tap an untried square on the large
   target grid. The small grid shows incoming shots on your fleet. Check the
   shot coordinate, hit or miss, sunk hulls and final winner in both seats.
5. Write a [guided walkthrough](docs/declarative-games.md#guided-walkthroughs) that
   teaches someone who has never read the rules. Introduce the goal, play a
   complete match, and explain the decisions behind the first three moves.
   Omit text on routine middle moves. Explain why the final move will end
   this match and let the reader play it with Next.
   Include rules, UI instructions, tutorial, supporting SVG illustrations, all
   translations and an `alternative_names` array. Research established names,
   regional spellings and names in other languages for the same game. Portal
   search uses these names regardless of the player's selected language. Use
   an empty array when you cannot confirm an alternative. Record the complete REST test flow described in the
   [import guide](docs/agent-game-import.md). The trace endpoints retain their
   `/game-test/*` names; the old HTML submission page is removed.
6. Set `category` to the closest permanent Portal category ID from
   `GET /v2/games/carousels` (`new` is managed automatically). Include it in
   the package submitted to `POST /games/declarative`. Keep its submission
   secret private, save the returned game ID and verify placement in the chosen
   carousel after the catalog refreshes.

Before submitting a new game or a gameplay edit, we recommend running the
Playwright chaos audit against the complete candidate package. It exercises
random browser interactions on desktop and mobile for every supported player
count and saves reproducible failure replays. This is a development recommendation;
the create, edit and recorded-test APIs do not enqueue it or require its verdict.

On a development machine or an isolated CI runner with the Python requirements
installed, prepare the browser tooling and run:

```sh
npm ci
npm --prefix frontends/portal ci
npm run build:portal
npx playwright install --with-deps chromium
PYTHONPATH=.. python audit/submission-browser.py candidate --game-package /path/to/game.json
```

Use the complete merged package for an edit. The command creates a disposable
local game, writes `test-results/development-chaos.json` with seeds and failure
replays, and exits unsuccessfully if an issue is found. It does not publish the
candidate or save its submission credential in the report. Inspect the replay,
fix the issue, and rerun before submitting. Keep these browser runs off the
shared production VM.

The separately scheduled weekly Codex audit runs the published catalog on GitHub
runners, investigates failures, and validates repairs. See
[the weekly audit procedure](audit/weekly-chaos-codex.md).

Update an existing game only through `PATCH /games/{game_id}`, including its
submission secret or the configured master password in
`game_addition_request_id_and_secret`. Send only the content fields that should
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

[The catalog packages](games/declarative) and
[the standalone import example](examples/agent-game.json) show the payload.
`tools/publish_declarative_games.py` runs the recorded publication flow.
Regenerate the converted packages with
`node tools/build_html_declarative_conversions.mjs`; this writes local examples
only. When regenerating a package, keep its authored walkthrough and caption translations,
and revise the example if the rules or controls change. The [declarative game guide](docs/declarative-games.md) has the exact
portal publication command and game names.

Legacy HTML games remain in the database for [future migration](docs/html-game-retirement.md).
Their source and original artifacts are available from the legacy read API.
The portal, authoring API and match API support declarative games only.
