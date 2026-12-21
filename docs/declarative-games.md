# Authoring declarative games

Read the [declarative game requirements](declarative-game-requirements.md)
for the mandatory interaction, layout, sizing, shared-element and animation
acceptance criteria. This guide describes the current format and host behavior;
the requirements also identify targets that remain to implement.

A declarative game has authoritative pure JavaScript rules, a JSON UI package,
pure JavaScript presentation logic, and optional PNG, JPEG or SVG assets. The
same presentation code can run in QuickJS inside an iOS or Android app. The
native host renders ordinary boards, pieces and controls from its JSON output;
the game supplies no HTML, DOM operations or WebView UI.

The shared React Native client in `frontends/portal` renders this contract on
web, Android and iOS. It uses the same SVG scene components and an isolated,
bounded QuickJS module on native platforms. Existing HTML games remain only in
the read-only [legacy archive](html-game-retirement.md).

The authoritative contract is
[`schemas/declarative-ui.schema.json`](../schemas/declarative-ui.schema.json),
also served by `GET /games/declarative/schema`. It is Draft 2020-12 JSON Schema.
The root validates the package; `$defs.scene` validates each scene and
`$defs.response` validates each reducer response. `$defs.message` describes
the `state_changed` and `ui_event` inputs; `$defs.event` defines local event
payloads. The server also checks IDs,
references, image data, topology and byte limits that JSON Schema cannot fully
express.

## Catalog placement

Include the permanent carousel ID in the submission's `category` field.
The list of IDs is at `GET /v2/games/carousels`. See the [import reference](agent-game-import.md#request)
for fallback placement and category updates.

## Separate rules from presentation

`server_code` keeps the existing
[server-side Game API](server-side-game-api.md): `game.newMatch`,
`game.applyMove`, `game.viewFor`, `game.computerMove`, `game.randomMove`, and
optional join/leave handlers. It validates moves, produces state, filters each
viewer's information, decides whose turn it is, and settles the game. Its
schemas, tests and deterministic execution requirements still apply.

For public-state games, follow the [shared state contract](server-side-game-api.md#public-rules-state-and-private-projections).
The reducer receives the full rules state in `view` and `state`. Derive legal
highlights and orientation using `my_player_index` and the roster inside
`gameUI.reduce`. Apply the same presentation to nested `ui_event.state_changed`
and use each historical frame’s own move count for replay data.

After regenerating a reviewed public package whose generator still uses a
server projection, run `node tools/migrate_public_views.mjs <package.json>`.
Check player and spectator scenes before submitting the new package.

Return an [outcome](server-side-game-api.md#match-outcomes) from the rules
when a move ends a match. Portal uses it to display the result beside the board
and in the match list, including in offline play and when the pot is empty.
Report team wins with all winning player IDs and use `finished` for games
that end without a winner or tie.

Declarative games are the portal's playable `Game` records. They appear in the
`/games` catalog, paginated lists, search, invitations and version-pinned matches.
`renderer_type: "declarative"` identifies their presentation package. The portal
shows the stored localized name. Their create/join/start/move/history APIs retain
server validation. Sending a forged scene, local state, dice or illegal move
cannot replace authoritative multiplayer state. Private computer/pass-and-play
matches run the same deterministic rules locally, persist actions before input
continues and synchronize complete snapshots to their owner’s cloud account.
Multiplayer remains server authoritative and contains human accounts only.
See [match kinds and cloud saves](match-kinds.md).

The live catalog is stored in Firestore. Keep authored packages, aliases, game-specific code and catalog exports out of this repository. Search aliases are for matching only. Use the current display title on every player-facing surface.

`declarative_ui.ui_code` defines a separate global object:

```js
var gameUI = {
  reduce: function (message, localState) {
    // Return { scene, timeline?, local_state?, make_move? } using only JSON data.
  },
  getLastMoveAnimations: function (view, scene) {
    // Optional: return ordered paths for the last accepted move, or null.
  }
};
```

### Planning compound gestures during authoring

When several taps or drops are needed for one move, define an optional
top-level `function planUiEvents(move, frame, localState)` in `ui_code`.
The authoring worker gives it the desired move, the acting player's
`state_changed` message and the current local selection. Return an array
of 1–16 normal UI events up to 8,192 UTF-8 bytes in total. Include every
intermediate selection and confirmation. Return `null` for actions that
should use automatic search.

The planner runs in a separate bounded QuickJS context. The worker checks
each event against the current scene, runs the real reducer and requires
the final event alone to emit the exact requested move. The reducer receives
only ordinary event data. The planner cannot set a scene, change the state
or authorize a move. Keep the same controls available to human players.
The planner is optional for clients and has no role during live play.

### Reducer inputs

There are two inputs. A platform `state_changed` contains the viewer's filtered
`view`, players, turn, status, move count, translation strings, locale and
direction, just as the existing Game API does. `state` is the compatibility
alias for that filtered view. A local interaction wraps the latest message:

```json
{
  "type": "ui_event",
  "event": {"type": "tap", "id": "play-card-7"},
  "state_changed": {
    "type": "state_changed",
    "view": {"hand": [7, 12], "discard": 3},
    "status": "ongoing",
    "move_count": 4,
    "my_player_index": 0,
    "acting_for_player_index": 0,
    "turn_of_player_indices": [0]
  }
}
```

An optional `state_changed.presentation_history` supplies up to 12 recent
viewer-filtered snapshots for rebuilding presentation memory after a reload or
missed update. Each entry is exactly `{view, move_count, last_move_player_index?}`:
`view` is filtered JSON, `move_count` is a nonnegative integer, and the optional
actor is an index from 0 through 9 or `null`. Entries never include authoritative
hidden state or acting permissions. Hosts and reducers must use ordered entries
at or before the current message's move count; the schema checks their shape and
size, while consumers enforce this temporal relationship. Fold them only into
presentation memory, such as the original dice pair, without emitting moves or
changing the current message's permissions. Omitting history remains valid.

For a private pass-and-play game, `viewFor` may include a public
`handoff_notice: {key, values}`. The host displays the game's translated
string for `key` on the device handoff screen while keeping the next board
covered. Values are public strings or numbers. Numeric `from` and `to` values
identify player indices. The notice must be identical for every viewer and
must exclude private cards and other hidden information.

The reducer always returns a **complete scene snapshot**, even on the first
frame, a selection change, an ignored event or a move submission. Put the
opening brace on the same line as `return`. A return inside a `forEach`
callback exits only that callback. A missing result causes a “no JSON”
error that names the input type. An oversized result reports its UTF-8 byte
count. Reuse the same pieces for alternative choices, such as selecting a
subset of dice, and keep input frames and move lists out of local state.

Optional
`local_state` is JSON interaction state, such as a selected piece ID or an
unfinished bid. It is passed back on the next call; if omitted, the browser
resets it to `null`. This state is not authoritative match state. Clear stale
selections when a new move count or state makes them invalid.

Only a current player's `ui_event` may return `make_move`. Its value is the
move object itself, for example `{"make_move":{"card":7}}`. The host sends the
existing `{"type":"make_move","move":{"card":7}}` message through the
platform's normal move flow. It includes the expected move count when calling
`POST /matches/{id}/moves`; the server validates and applies the move, then a
fresh `state_changed` drives the display. Do not return new match state or
optimistically commit a move in presentation. Emit at most one move until the
next state message. Spectators, replay and waiting/out-of-turn viewers cannot
submit moves.

Each reduction runs in a fresh execution context. Globals are not persistent
state. Use ordinary synchronous ES2020 JavaScript supported by QuickJS, with
no imports, DOM, network, timers, promises, clock reads or randomness.
`Math.random` throws and `Date` is unavailable. All inputs and outputs must be
finite JSON data. The server presentation probe limits each call to 50 ms,
16 MiB of memory and a 256 KiB stack; the response and local state each fit
within 256,000 UTF-8 bytes. The package fits within 350,000 bytes and messages
within 900,000 bytes. Keep the presentation comfortably below those limits.

## Describe the board and piece vocabulary

The package has these top-level fields:

| Field | Purpose |
| --- | --- |
| `format`, `version` | Exactly `"buildplay-ui"` and `1`. Reject unsupported versions rather than guessing. |
| `viewport` | Positive logical `width` and `height`; renderers scale this coordinate system to available space. Optional boolean `camera_enabled` defaults to `true`. Set it to `false` to keep the fitted board fixed during regular play. Portal web fullscreen lets players zoom and fits the visible board and playable objects within the available space. Set `camera_controls` to `true` to show zoom and reset buttons for dense boards; it defaults to `false` and has no effect when the camera is disabled. |
| `motion` | Optional bounded opponent movement/roll/announcement timing policy. |
| `font` | Optional opt-in typeface for scene text: `{"family":"rounded"}` or `{"family":"sans"}`. Absent keeps the platform default. |
| `boards` | One or more positioned surfaces: `grid`, `hex`, `graph`, `track`, `free` or `zone`. |
| `piece_types` | Reusable shapes include `circle`, `rect`, `hex`, `image`, `text`, `group`, `card`, `card_pile`, `dice` and `counter`. Each type can set dimensions, colors and artwork. |
| `assets` | Optional map of asset IDs to image descriptors. |
| `strings` | Source-language string table; use translated `state_changed.strings` when rendering labels. |
| `ui_code` | The source defining `gameUI.reduce`. |

Coordinates have x increasing rightward and y increasing downward. Board x/y
locate its top-left corner in the viewport. Piece and target positions are
relative to their board and specify their center. Labels use viewport x/y at
their top-left; paths use viewport coordinates. Rotation is clockwise degrees
around the piece center. Uniform `scale` multiplies its dimensions.

Keep the same piece ID when that physical piece moves. Without an explicit
`motion` policy, for multiplayer and computer matches, the portal animates opponent and computer moves over 1,440 ms.
Without an explicit `timeline` or `animations`, the viewer's own moves update immediately,
including pieces captured by that move. The host uses `state_changed.last_move_player_index`, rather than the next
turn, to identify the actor. Unknown actors update immediately. If a snapshot
combines an own move with computer replies, the portal first applies the last
own position immediately using viewer-filtered history, then animates the
opponent changes. Missing history or large gaps update immediately. Initial
rendering and reduced-motion preferences use immediate updates. Pass-and-play
also updates immediately. `motion.animate_own` is accepted for compatibility
and ignored during live play. Coalesced accepted updates play individually in order
instead of combining checker movement into one scene.
Adjacent history snapshots animate read-only changes, including recorded own
moves. Nonadjacent jumps settle immediately. A scene is
still a complete snapshot; animation timing and transforms belong to the host.
For games whose server stores counts rather than individual pieces,
presentation `local_state` can reconcile identities between moves.

### Shared game pieces

| Appearance or layout | What the game supplies |
| --- | --- |
| Playing card | A `card` piece with `text: "Q♥"` draws a suited face. `face: "back"` draws the shared back. Custom artwork can represent a special deck. |
| Deck, discard or reserve | A `card_pile` piece requires a public integer `count` from 0 to 1,000,000. Zero draws an empty slot, one draws a single card, and larger counts progressively add layers. Occupied piles show the exact count. Supply face text or artwork for a face-up discard. |
| Die | A `dice` piece accepts `die_value` from 0 (blank) to 6. The rules determine the result. A keyed `roll` effect animates it. |
| Counter | A `counter` piece displays its `count` or a supplied `text` label. |
| Hand | Each card keeps its own ID and actions. Use one board position as the first row's center and set `hand: {index, count, spacing}` on each card. Optional `columns` and `row_spacing` wrap additional centered rows. |

Give the renderer only the card identities and counts the current viewer may
see. A face-down card uses covered artwork and a generic accessibility label.

Size the **exposed area** of each selectable object after fitting the viewport.
For example, a 60-unit card on a 900-unit board fitted to 360 pixels is at
most 24 pixels wide. Use multiple centered rows with enough spacing to read
the faces. Check that tapping a visible edge selects the intended card.
For a multi-card action, toggle the chosen IDs in `local_state`, highlight
possible extensions and submit one matching legal move on confirmation.
Reset that selection on a new position or a change of viewer.

### Groups, pivots and mirrors

Any piece can be a parent. Use the invisible `group` shape for a parent that
needs no artwork. A root position locates its pivot on its board. A child sets
`parent` to a same-board piece ID and specifies local `position: {x,y}`
relative to that parent's artwork center. A `pivot: {x,y}` is an offset from
the piece center, in unscaled units. Its default is the center. Parents pass
rotation, scale, opacity, reflection and visibility down through up to eight
levels. Use `mirror_x` to reflect left/right and `mirror_y` for top/bottom.
A card's `face` controls the information shown independently of its orientation.
The root owns selection, drag destinations and action events for the whole
group. A child follows its parent around the pivot throughout the turn.

### Animate your own turn and local interactions

Return the complete final scene on every call. Supply a `timeline` on an
accepted move or a local UI event to choreograph the change. The following
example turns the plate and its attached marble, then fades in a marker while
a captured piece from the preceding scene fades out.

```js
return {
  scene: {pieces: [
    {id: 'plate', type: 'plate', board: 'main', position: {x: 105, y: 105}, rotation: 90},
    {id: 'marble', type: 'marble', board: 'main', parent: 'plate', position: {x: 70, y: 0}},
    {id: 'marker', type: 'ring', board: 'main', position: {x: 105, y: 175}}
  ]},
  timeline: {key: 'turn:7', steps: [
    [{piece_id: 'plate', from: {rotation: 0}, duration_ms: 600}],
    [{piece_id: 'marker', from: {opacity: 0}, duration_ms: 160},
     {piece_id: 'captured', exit: true, duration_ms: 160}]
  ]}
};
```

Each inner array starts together. The next step waits for the longest delay
plus duration in the current step. Repeat a piece in later steps for keyframes.
An intermediate `to` overrides the resting pose. The next clip starts there
unless it supplies `from`. The first clip defaults to the scene pose. Omit `to`
on a surviving piece's last clip so it lands exactly where the scene puts it.
An exit draws the artwork visible to the same viewer in the preceding scene, is noninteractive and
defaults to opacity zero at its end. An exit with no previous artwork is skipped.
Use a new key for each visual event. A timeline supports up to 128 clips
and 30 seconds. Adjacent history uses the later snapshot's choreography in
either direction. Initial loads, history jumps and reduced motion settle immediately.

For a single parallel step, the host also accepts `animations` with a key on
each entry. Supply either `timeline` or `animations` in a response. Both take
precedence over last-move paths and inferred movement.

Entries run in parallel. Optional `delay_ms` staggers their starts. Each entry
requires `piece_id`, an event `key`, and `from` containing at least one of
`position`, `rotation`, `scale` or `opacity`. The final values come from the
referenced scene piece. Unspecified starting transforms equal those final
values; the host does not infer them from a previous scene. Rotation uses clockwise degrees around the piece's pivot. Position is board-relative; an optional `from.board`
is allowed only with `from.position` and otherwise defaults to the piece's final
board. Positions accept `{x,y}` or `{cell}`. Starting opacity is 0–1, scale is
greater than 0 and at most 100, and rotation is between -100,000 and 100,000.

There may be at most 128 entries, referencing distinct visible final scene
pieces. Keys use the normal 1–80 character identifier alphabet. Keep each
piece's key stable for the same visual event and change it for a new animation;
a repeated key does not replay. `duration_ms` and `delay_ms` are integers from
0 to 5,000. Duration defaults to `motion.move_ms` or 1,440 ms, and delay defaults
to 0.

Animation entries accept optional numeric `z` from -1,000,000 to 1,000,000.
During playback, pieces default to a raised layer at 100,001, above stationary
pieces, targets and labels. Values through 100,000 draw inline with the normal
piece stack; larger values draw in the animation overlay, ordered by `z`.
The piece's resting `z` returns when playback finishes. A held drag stays above
the animation overlay. The same override is supported by a piece's `animation`
object and by last-move paths. Reduced motion, repeated keys and suppressed
animations do not leave artwork raised.
Only the currently playing path segment is raised; queued and completed paths
use their resting layers. Repeated path entries for one piece retain each
entry's own `z`. A delayed scene animation changes layers only when its delay
has elapsed and returns to its resting layer at its own end.

This field is supported on `ui_event` and `state_changed` responses. A current
player's local interactions can animate without submitting a move. Accepted
own and opponent moves may animate on consecutive forward updates. Initial
rendering, reloads, reduced-motion settings and skipped
history settle immediately and consume their event keys, preventing delayed
replay of an old event. Animations never authorize moves or replace validation.

If `animations` is present, it replaces automatic movement and
`last_move_animations` for that response. Return `animations: []` for an
immediate scene update. Omit `animations` to retain normal opponent-only
movement behavior, including the last-move hook below. A static
`motion.animate_own` flag remains ignored; opt in explicitly on the reducer
responses that should animate.

### Describe the last move's paths

For game-specific movement, implement the optional pure function
`gameUI.getLastMoveAnimations(view, scene)`. Store the last accepted move in
authoritative state and include its safe, viewer-visible details in
`game.viewFor`'s returned view. Keep enough information to reconstruct the
source, intermediate stops and destination from that view alone, including
captures and stack positions when relevant. Replace or clear this record on
every accepted action, including rolls, undo and round resets, so an old move
cannot play again. Filter any private details using the same rules as the rest
of the view. Presentation `local_state` alone is insufficient after a reload.

The host calls the function after `reduce` for a `state_changed`, passing only
the filtered view and the complete final scene. It attaches the returned JSON
as `last_move_animations` in the presentation response. Local UI events do not
call this function. Do not update match state or emit `make_move` from it.

Return an array of entries `{piece_id, path, duration_ms?, z?}`. Entries run in
order; each path visits its waypoints in order. Each waypoint is
`{board, position}`, using the same board-relative `{x,y}` or `{cell}` positions
as pieces. A duration applies to the whole entry, divided equally among its
path segments. It defaults to `motion.move_ms` or 1,440 ms. For example:

```js
getLastMoveAnimations(view, scene) {
  if (!Object.prototype.hasOwnProperty.call(view, 'last_move')) return null;
  const move = view.last_move;
  if (!move || move.kind !== 'checker') return [];
  return [
    {piece_id: move.first_piece, duration_ms: 800,
      path: [move.first_source, move.first_destination]},
    {piece_id: move.second_piece, duration_ms: 1200,
      path: [move.second_source, move.via_a, move.via_b, move.second_destination]}
  ];
}
```

The host draws the final scene and temporarily places each animated
piece at its declared source until its path runs. This also supports a newly
placed piece absent from the previous scene.

Each referenced piece must exist and be visible in the final scene. Paths have
2–64 waypoints, the array has at most 128 entries, each duration is an integer
from 0–5,000 ms, and the complete sequence must finish within 30,000 ms. Paths
for the same piece must join, and its last path must end at its final scene
position. All boards and cells must exist.

Omit the function or return `null`/`undefined` to keep the host's existing
position-difference animations, including for older pinned rules that do not
retain last-move data. Return `[]` to explicitly request no positional motion
for an action. During live play, with both `timeline` and `animations`
omitted, paths animate a known opponent's consecutive move. Own moves, initial
loads, reconnects, history jumps and reduced motion settle immediately.
Adjacent history plays the path forward or backward, including own turns.
Paths address roots in board coordinates. Use a timeline to animate a child's
local position within a group.

The shared React Native host fits the complete declared viewport, boards,
visible piece bodies and legal destinations at **100%**. In the focused match
view, its canvas fills the actual space left below game controls and inside the
device's safe area, with no horizontal or vertical page scrolling. Dense boards
can show smaller pieces in this initial overview; the host does not grow or crop
the canvas to enforce a minimum artwork size. Players can intentionally zoom in
for precise play. Menu/details pages remain scrollable so instructions and
match controls stay reachable.
Scene coordinates and label left edges stay independent of the account's text
direction. Full player names wrap without truncating identity.

The host provides optional zoom/reset controls, two-finger pinch/spread and
**25%–600%** camera zoom. Hold Ctrl or Meta while using the wheel to zoom on the
web. A fitted or zoomed-out overview stays centered; background dragging pans
the bounded camera only after zooming in. Keyboard users can focus the board
and use `+`/`-` to zoom, `0` or Home to restore the fitted view, and arrow keys
to pan a magnified board.
Rotation or a real window/host geometry change resets the camera and any
unfinished drag to the full-board fitted view. Scene changes, replay and
language changes retain an intentional camera position when the geometry
has not changed. Opening a different match or viewer also starts fitted.
Camera gestures stay in the host and never emit `make_move`; two fingers cancel
an unfinished piece gesture. Audit actual object sizes, clipping, complete reach
and input guards at every required viewport and zoom level.

For compact boards that already fit well, declare
`"viewport": {"width": 800, "height": 600, "camera_enabled": false}`.
This disables pinch/spread, mouse-wheel zoom, background pan and keyboard
camera shortcuts. Automatic fitting and responsive resizing still apply, and
ordinary piece taps and drags continue to work. Multiple fingers cancel an
unfinished piece gesture without zooming, panning or submitting a move.

A grid supplies `rows` and `columns`. Its implicit cell IDs are row-major
decimal strings, starting at `"0"`; an 8-by-8 grid ends at `"63"`. Pieces and
targets use `"position":{"cell":"17"}`. Hex, graph and track boards supply
explicit `cells` of `{id,x,y,label?,color?}` and optional `links` of
`{from,to}`; the reducer chooses which graph edges and destinations are legal.
Free surfaces and zones support `"position":{"x":80,"y":120}`. A position
uses either a cell or an x/y pair. IDs use letters, numbers, `_`, `.`, `:` and
`-` and must resolve to their declared objects.

Use several boards/zones for a player's hand, shared market, draw pile,
discard pile, score area or separate playing boards. A board can reference an
image `background_asset`, allowing a map or illustrated playmat beneath its
explicit interaction anchors. Multiple pieces can share an anchor; offsets and
z-order can expose a stack. There is no assumption that each cell holds only
one object.

## Return scenes and handle interactions

Every scene can contain `pieces`, `targets`, `labels`, `controls` and `paths`;
omitted arrays are empty. All element IDs must be unique across the scene.

| Desired operation | Snapshot representation |
| --- | --- |
| Create or remove a piece | Add its stable ID to, or omit it from, `scene.pieces`. |
| Move a piece | Change its board/position. |
| Rotate, resize, fade or reorder | Change `rotation`, positive `scale`, `opacity` or `z`. Larger z values render later. |
| Select or turn over | Set `selected`, or `face` to `front`/`back`. |
| Offer movement | Emit destination `targets`, then reference their IDs in that piece's `move_targets`. |
| Offer a click, rotation, flip or resize | Set the piece's `actions` to the currently available operations; the host supplies persistent hints and action controls. |
| Change a die, score or card text | Change the piece's `text` or the relevant label. A `dice` appearance does not generate random results. |
| Group a polyomino or composite token | Give the root its actions and each member a stable ID, a parent and a local offset. |

Each piece requires `id`, `type`, `board` and `position`. It can override its
type's front artwork with an `asset` ID. A piece type can declare `back_asset`
for its reverse side. With `face:"back"`, the renderer shows only that back
asset or a generic back when none is supplied; it suppresses front artwork,
front text and front-derived accessibility labels. Destinations require `id`, `board` and
`position`, and can have a visible label. `move_targets` is a UI affordance,
not server permission; `applyMove` must independently reject illegal moves.

Piece types can declare `action_outline:"ellipse"` for round counters or
`action_outline:"none"` for artwork already styled as a button. The default is
`rect`; accessible roles and declared actions stay available in every case.

Targets may declare an `asset` for an inert destination marker. Hosts fit it
inside `hit_area` when supplied, otherwise the ordinary marker bounds. The
plain-text label remains the accessible name. Missing asset references are rejected.

Targets may declare `hit_area:{x,y,width,height}` in logical units relative to
their center. Both offsets and positive dimensions are required; coordinates
use the same ±100000 bounds as positions and dimensions are at most 100000.
The rectangle changes tap and legal-drop hit testing while the target's visible
marker stays at its declared position. This lets a triangular space accept a
checker anywhere along its triangle. It does not make an unavailable target
legal or change a piece's movement permissions. Omit it for the default marker
hit area; it is not a piece property.

Targets that are really lines or regions can declare `hit_shape` instead of a
rectangle. Coordinates are logical units relative to the target position, with
the same ±100000 bounds as `hit_area`:

- `{kind:"line", from:{x,y}, to:{x,y}, width}` is a segment with rounded ends.
  A tap within `width/2` of the segment hits it, so a diagonal edge is tapped
  along its length rather than at a midpoint. `width` is the line's thickness
  (the 32/44 px touch guidance applies to it).
- `{kind:"polygon", points:[{x,y}, ...]}` is a filled region of 3 to 32 corners.
  A tap inside it hits it.

The host draws the shape itself as the target marker, tinted by `color`; it
never draws the bounding rectangle. `hit_shape` replaces `hit_area`, so a target
declaring both is rejected. Drag-and-drop adds the same small margin around a
shape as around a rectangle, and where zones overlap the nearest one wins (a
line by its distance to the segment). Like `hit_area` it grants no move and is
not a piece property. Zones should still not overlap each other: leave gaps
where lines meet, for example by shortening each line a little at its ends.

Pieces can attach `animation:{kind:"roll",key:"turn-12"}` to identify a visual
roll event. Both fields are required when the object is present. Optional
`duration_ms` and `delay_ms` are integer milliseconds from 0 to 5000.
`kind:"move"` can provide those timings for a physical position transition.
`kind:"notice"` shows a temporary text or artwork announcement for its duration
after its delay; it blocks the next action until it finishes. Notices stay hidden
on initial mounting and when reduced motion is enabled. The key uses the same 1–80 character identifier alphabet
as piece IDs. Keep it stable while showing the same roll, including subsequent
spent-die shading, so polling does not restart the effect. A new accepted roll
gets a new key. The host chooses the brief visual effect and can suppress it
for initial mounting, history or reduced-motion settings. This metadata neither
changes the final die value nor grants an action, changes the board camera, or
controls authoritative randomness. It carries no executable code.

`kind:"pulse"` briefly grows and shrinks an object at its already-updated final
position. It is useful for pointing out a newly placed piece and never delays or
blocks the next action. Pulses stay hidden on initial mounting, in history and
when reduced motion is enabled. Keep the key stable while the same placement is
shown so polling does not restart the animation; give each new placement a new
key.

Packages may set `motion:{move_ms,roll_ms,roll_settle_ms,turn_pause_ms,animate_own,scene_transitions,easing}`.
Each timing is an integer from 0 to 5000 milliseconds; `easing` is `ease-out` or
`ease-in-out-quad`. Omitted timings retain host defaults. `animate_own` remains
accepted for compatibility and is ignored during live play. Without explicit
response `animations`, moves made on this device, including pass and play,
update immediately. `roll_settle_ms` keeps an opponent's roll
readable before accepting another action. `turn_pause_ms` adds a pause after a
turn change. Reduced motion and initial/reconnect snapshots bypass these delays.
Hosts preserve each viewer-filtered accepted action when a computer finishes
several steps between updates, and wait for its animations before drawing the
next. Per-piece `kind:"move"` duration/delay can stagger a capture or shorten
bearing off. `scene_transitions:true` also fades visible pieces entering,
changing or leaving during inferred opponent moves; it is off by default.
These options never change server move legality or randomness.

### Scene typeface

By default scene text uses the platform's default face, which on the web is
usually a serif. A package may opt in to a host-owned family instead:

```json
"font": {"family": "rounded"}
```

`rounded` is a playful rounded face where the platform ships one — a rounded
system stack on the web (`ui-rounded`, SF Pro Rounded, Quicksand, Nunito,
Arial Rounded MT Bold and friends, ending in the system sans), Arial Rounded
MT Bold on iOS, and the system sans on Android, which ships no rounded face.
`sans` is the platform sans everywhere. The choice applies to everything the
renderer draws for the game: scene labels (countdowns included), piece, card,
dice, counter, board-cell, target and preview text, and the controls —
buttons, choices and fields. Host chrome around the board keeps its own type,
and text baked into your SVG assets is still yours.

A game never names a real typeface, so nothing is downloaded or licensed and
an unknown font can never reach a renderer; anything but `rounded` or `sans`
is refused at submission. Opting in is per game and the default never moves,
because existing geometry was estimated against a narrow default face:
rounded faces run noticeably wider, so leave room, prefer centred text
pieces for headlines, and check your longest names and captions in every
locale before publishing. Weights stay as they were — piece text is drawn
bold, labels regular — and on iOS the rounded face ships bold only, so labels
there come out chunky too.

Pieces and destinations can supply `aria_label` independently of their visible
`text` or `label`. Use a descriptive localized name containing the owner and
location where appropriate, such as “Alice’s counter at A1”, while keeping the
drawn counter text short. The field is plain text of 1–4000 Unicode characters;
it never draws text into the scene or changes an event ID. Render it from the
current `state_changed.strings` just like other translated content. Without it,
the host keeps the existing visible-text/ID fallback. A face-down piece always
uses the host's generic covered-piece name, ignoring both front text and
`aria_label`; omit hidden pieces and never put private facts into public scenes.
Accessible names remain available in waiting, spectator and history views even
when gameplay inputs are disabled. They also name host-owned manipulation tools.

### Always show available actions

Hosts must keep the next available actions visible. An active piece is
highlighted and its action indicators identify whether it can be tapped,
moved, rotated, flipped or scaled; enabled scene controls and placement targets remain
visibly actionable. A cursor that changes only on hover is insufficient for
touch devices. Selection or the start of a drag adds a stronger source hint
and highlights that piece's legal destination IDs. Unrelated destinations
must not appear as legal drop locations for the selected piece. Clear these
gesture hints after a drop, cancellation, a new state message or a turn change.

Declare these capabilities on each piece:

```json
{
  "id": "tile-4",
  "type": "tile",
  "board": "rack",
  "position": {"x": 80, "y": 120},
  "actions": ["tap", "move", "rotate", "scale"],
  "move_targets": ["square-7", "square-8"]
}
```

`actions` is a unique subset of `tap`, `move`, `rotate`, `flip` and `scale`. Declaring
`move` requires at least one `move_targets` destination, and every referenced
destination must exist in the scene. Nonempty `move_targets` always implies
movement, even when the action list does not explicitly name `move`.
`actions:[]` disables tap/rotate/flip/scale; combine it with no movement targets for
a fully passive piece. Omitted `actions` preserves the original renderer's
legacy tap behavior. New games should declare the field explicitly, including
`[]` on decorative pieces, so hints cannot suggest a click that does nothing.

Static `rotation`, `scale`, shape, artwork or `draggable` fields do not grant
rotation or scaling actions. Emit those capabilities only when the current
view and phase permit them. Hosts show the affordances only while the viewer
can act, and suppress them for spectators, replay, ended matches and a pending
move. Hidden pieces stay hidden, including their action indicators. The hint
metadata is part of the viewer-specific scene and must not reveal another
player's secret pieces or available private decisions.

The renderer sends these JSON events:

```json
{"type":"tap","id":"piece-or-target-or-button-id"}
{"type":"drop","id":"piece-id","piece_id":"piece-id","target_id":"destination-id"}
{"type":"change","id":"control-id","value":"new value"}
{"type":"rotate","id":"piece-id","delta":90}
{"type":"flip","id":"piece-id"}
{"type":"scale","id":"piece-id","factor":1.1}
```

Movement supports drag/drop and tap-a-piece, then tap a destination. Handle
`drop` to translate the selected piece and destination into the game's move
shape. Handle `tap` for placements, selection and buttons. Targets are explicit
so touch and keyboard clients can offer equivalent actions.

For `rotate`, `delta` requests a relative clockwise angle in degrees; it must
be nonzero and between -360 and 360. The standard rotate controls request 90
(clockwise) and -90 (counterclockwise) degrees. `flip` requests a mirror image
of the piece and has no parameters; the reducer decides the mirror axis. For `scale`, `factor` is a relative multiplier greater than zero and
at most 100; standard grow/shrink controls request `1.1` and `1/1.1`.
These parameters belong only to their corresponding event types. A rotation,
flip or scale control sends a request to the reducer, and never edits match state
or the rendered piece optimistically. The reducer can keep a preview in
`local_state`, emit a new scene, or submit the game's own move shape. Server
rules remain authoritative when the operation affects gameplay. A game that
does not support an operation must omit its action rather than show an inert
control.

Controls have `id`, `label`, `kind` and optional `disabled`/`value`. Kinds are
`button`, `number`, `choice` and `text`. Numbers can set `min`, `max`, `step`;
choices supply `options` of `{value,label}`. Prefer string choice values for
portable controls when possible; a choice event preserves the selected
option's original string, number or Boolean type. Number controls emit
numbers aligned to `min + n × step` (the base defaults to zero). Text controls emit up to 4,000 Unicode characters. Parse/validate those values in the
reducer, and validate the final move again on the server. Text inputs send
their value on change rather than on every keystroke.

Place the button that uses a number immediately after the number in
`scene.controls`. Portal disables that button while the editable field is
empty, out of range or off step. When pressed, the button sends any pending
valid change before its tap. Later buttons remain independent. This pairing
excludes local-only controls and buttons with a clock deadline.

### Local-only controls and skippable auto-play

A control may declare `"local_only": true`. It is presentation only, so the
host keeps it usable whenever the scene is rendered and idle — off-turn,
while spectating, in replay or a walkthrough, and after the game ends — and
disables it only while motion plays, a submission is in flight, or the scene
is stale. The host refuses the whole response if a local-only event returns
`make_move`, on the player's own turn included, so such a control can never
affect the match. Ordinary pieces, targets and controls keep the usual move
gate exactly. Use local-only controls for anything a viewer should always be
able to do: step through a round tally, flip a reference card, sort a hand.

A response may also ask the host to tap one of those buttons after a delay,
so a recap plays itself while staying skippable:

```json
{
  "scene": {"controls": [
    {"id": "back", "kind": "button", "label": "Back", "local_only": true, "disabled": true},
    {"id": "next", "kind": "button", "label": "Next", "local_only": true},
    {"id": "skip", "kind": "button", "label": "Skip", "local_only": true}]},
  "local_state": {"step": 0},
  "auto_advance": {"key": "recap:round-3:0", "delay_ms": 1400, "event_id": "next"}
}
```

`event_id` must name an enabled local-only **button** of the returned scene
(not a move button, a form field, a disabled control or a clock-gated one;
a disabled Back beside it is fine), `delay_ms` is an integer from 300 to
10,000, and `key` is a non-empty string of at most 128 characters naming this
step. When the timer fires the host dispatches `{"type":"tap","id":event_id}`
through the same local-only path as a finger, so **a timer can never move**:
the response is refused if it carries `make_move`.

The host, never the game, owns the clock:

- One timer per renderer. The same key and event redelivered in the same
  state keep the running timer; a different step replaces it; a response
  without `auto_advance` cancels it. Motion the response itself started
  delays the step until that motion ends, so a timeline and a recap compose.
- Any player interaction — Skip, Back, another control, a board gesture —
  cancels the pending step first. Skip and Back are ordinary local controls
  and need no special case; return no `auto_advance` from a paused or
  finished step and the recap stays where the player left it.
- A genuine state change (a new revision, move count or status) kills the old
  timer before the new scene is applied, so nothing fires into a stale board.
  The newly rendered response is then considered fresh: if it declares
  `auto_advance` again, even under the same key, it schedules again. A tally
  a waiting viewer is watching therefore survives opponents moving on.
- A sequence is capped at **64 advances and 90 seconds** of auto-play within
  one state, motion included, keyed by the host's own state identity rather
  than anything the game returns. Changing keys or buttons every step, or
  alternating offers with empty responses, cannot reset it; only the server
  really moving the match on, or the player interacting, starts a fresh
  sequence. After a cap the timer simply stops and the manual controls stay.
- Replay and walkthroughs step at the reader's pace: local-only controls
  work if the scene declares them (suppress them if they would confuse a
  review), but `auto_advance` never schedules there. Reduced motion likewise
  drops the timer and keeps the controls. Backgrounding freezes the remaining
  delay and resumes with the time the step had left, never in a burst.

Design the recap so the manual path is complete on its own — every step
reachable with Next, Back and Skip, the summary holding with no
`auto_advance` — and auto-play is only the same path taken for the viewer.
Keep a sequence comfortably inside the caps and pace it for reading, not for
the 300 ms floor.

`paths` draw polylines from their `points` array, with optional `color` and
`width`. They can show routes, winning lines or laser rays. V1 has no freehand
stroke-input event, trusted reaction clock, 3D scene or physics engine. Explicit
cells/targets can implement discrete line-drawing games; a faithful freehand or
physical game needs an extension or a documented adaptation.

### Rotation, flipping and placement previews

Tiles, dominoes and polyominoes use the same building blocks:

- **Rotate and flip.** Add `rotate` and/or `flip` to the piece's `actions`.
  When the viewer selects the piece, the host shows ↺ (counterclockwise, -90),
  ↻ (clockwise, 90) and ⇋ (flip) buttons of at least 44×44 pixels. Keyboard
  users press R, Shift+R and F on the selected piece. Each sends the event
  above; the reducer keeps the orientation in `local_state` and redraws.
- **Composite pieces.** Attach each cell to one root piece. Set `actions` and
  `move_targets` on the root and use `rotation` and `mirror_x` on that root
  to change the whole footprint.
- **Legal placements.** For the current orientation, emit one target per legal
  placement, usually at the cell under the shape's anchor, and list those IDs
  in the pieces' `move_targets`. Illegal placements are simply absent.
- **Placement previews.** A target may carry `preview`: up to 64 ghost cells on
  the target's board, each with a `position` and optional `color`, `asset`,
  `rotation` and short `text`. The host draws them translucently while the
  destination is hovered, keyboard-focused or dragged over. On touch screens,
  which have no hover, the first tap on a destination with a preview shows the
  ghost and the second tap on the same spot places the piece; a drag places it
  on release. Previews are presentation only; `applyMove` still validates.

```json
{
  "id": "place-r3-c4",
  "board": "board",
  "position": {"cell": "28"},
  "preview": [{"position": {"cell": "28"}, "color": "#4f8cff"},
              {"position": {"cell": "29"}, "color": "#4f8cff"},
              {"position": {"cell": "36"}, "color": "#4f8cff"}]
}
```

A move that needs several choices, such as placing a marble and then twisting
a board quadrant, uses ordinary targets for each step and keeps the earlier
choices in `local_state` until the final event emits `make_move`.

## Assets and hidden information

In a structured Portal build, `svg_assets_json` encodes an object mapping
asset IDs to original inert SVG strings. The worker encodes and validates
them as the inline assets below. Use a board's `background_asset` for fixed
art and a piece type's `asset` for distinctive objects. Keep interactive
pieces, changing values and translated labels separate from the background.
`motion_json` encodes the package's `motion` object. Use short transitions
to explain a change in state. Supply `{}` for each unused field.

An asset descriptor looks like:

```json
{
  "pawn": {
    "uri": "data:image/png;base64,...",
    "media_type": "image/png",
    "width": 80,
    "height": 80,
    "alt": "Blue pawn"
  }
}
```

PNG uses `image/png`; JPG/JPEG uses `image/jpeg`; SVG uses `image/svg+xml`.
Inline assets use a matching base64 data URI, such as
`data:image/png;base64,...`. Each decoded inline image is at most 120,000
bytes; SVG must meet the platform's inert SVG image rules. External image URLs
are rejected: selecting remote artwork based on a private hand would disclose
that hand through image requests. Existing external artwork is not loaded by
the renderer; embed the image bytes in the package to restore it. The reducer
refers to asset IDs, never loads a URL itself. Hosts decode the included images
for native and offline play. Asset dimensions are metadata; piece dimensions
control display.

For an illustrated card, reference both asset IDs from its piece type:

```json
{"shape":"card","width":70,"height":100,"asset":"card-front","back_asset":"card-back"}
```

`viewFor` is the secrecy boundary. Do not include an opponent's hand, identity
or hidden board arrangement in their state message, local state, labels or
asset names. `hidden` and `face:"back"` only control appearance; they cannot
protect information already sent to the device. Render only the viewer's
filtered state, including when building spectator scenes and replay.

## Lines, points and shapes as flexible targets

A target is any destination the reducer offers, so it need not be a grid
square. Five packages use targets for geometry that is not a cell, and show the
patterns to copy:

| Game | Target is | Pattern |
| --- | --- | --- |
| `sim` | one of fifteen lines between six dots | Each legal line is a `hit_shape` line target, trimmed at both ends so lines meeting at a dot do not overlap. Where two diagonals cross, the nearer line wins the tap. Claimed lines are `paths`. |
| `paper_soccer` | a reachable point on a graph board | Legal destinations are the free neighbours of the ball; the move adds a drawn line, so repeated lines and the pitch's walls are simply absent. The ball's trail is drawn as `paths`. |
| `hackenbush` | one branch of your own colour | Each of your branches is a `hit_shape` line target. A cut removes everything no longer attached to the ground, so the next scene omits those branches. |
| `dots_boxes` | one of forty sides between a five by five grid of dots | Each undrawn side is a `hit_shape` line target, and closing a box fills it with a piece and keeps the turn. Drawn sides are `paths`. |
| `cartographers` | the anchor cell of a shape placement | Rotate/flip is a button that keeps the orientation in `local_state`; every legal anchor for that orientation is a target carrying a `preview` of the covered cells. |

Keep target IDs distinct from path and piece IDs (a line's path and its target
cannot both be `edge_3`). Give crowded markers an explicit `hit_area` no larger
than the spacing between them. A turn-based adaptation of a drawing game is a
documented change: these packages offer only predefined lines, points and
placements, never freehand strokes.

## A small presentation example

This package displays the Count to three example's `{n}` view and submits its
`{add:1}` move. It is a **UI package**, not a complete publish request:

```json
{
  "format": "buildplay-ui",
  "version": 1,
  "viewport": {"width": 320, "height": 240},
  "boards": [
    {"id":"table","kind":"zone","x":10,"y":10,"width":300,"height":200}
  ],
  "piece_types": {"counter":{"shape":"circle","width":80,"height":80}},
  "strings": {"add":"Add one"},
  "ui_code": "var gameUI={reduce:function(m,l){var s=m.type==='ui_event'?m.state_changed:m;var v=s.view||{n:0};var r={scene:{pieces:[{id:'count',type:'counter',board:'table',position:{x:150,y:90},text:String(v.n)}],controls:[{id:'add',kind:'button',label:(s.strings||{}).add||'Add one',disabled:s.acting_for_player_index==null||s.status!=='ongoing'}]}};if(m.type==='ui_event'&&m.event.type==='tap'&&m.event.id==='add'&&s.status==='ongoing'&&s.acting_for_player_index!=null)r.make_move={add:1};return r;}};"
}
```

The package deliberately contains no authoritative state and performs no
random operation. A state update reconstructs the counter; a button event
requests a move; only the rules server increments n.

For real games, keep readable JavaScript in a `.ui.js` file and insert its
contents as `ui_code` when assembling the JSON request. The same applies to
`server_code`; authors do not need to maintain escaped JavaScript manually.

## Validate, playtest and publish

Follow the [rendered draft review](../GAME_DEVELOPMENT_GUIDE.md#review-the-rendered-draft-before-translation)
before localization. Check fit on the busiest turn, then play the proposed
controls. Validate a second legal path, a canceled selection, a forced action
where applicable and the visible result. Keep the public position readable
throughout replay and hide any private information from other viewers.

To inspect a reducer response in isolation, call the server probe:

```text
POST /games/declarative/validate
Content-Type: application/json

{"declarative_ui": <package>, "message": <state_changed-or-ui_event>, "local_state": null}
```

It returns `{scene,local_state?,make_move?}` after bounded QuickJS execution and
schema/reference checks. It persists nothing, creates no match and does not
count as the recorded publication test flow. Invalid packages or reducer
responses return 422; a full validation queue returns 429 with `Retry-After`.
`POST /games/declarative/client` accepts the package itself and returns a
platform-generated `client_code` compatibility host for existing test tools.
Native clients use the package directly and do not need this HTML.

Use the [declarative play-test API](agent-game-import.md#declarative-play-tests)
to play and publish the exact candidate. The submission package has this shape:

```text
{
  "name": "...",
  "description": "...",
  "allowed_player_counts": [2],
  "declarative_ui": <package>,
  "server_code": "...",
  "rules": "...",
  "ui_instructions": "...",
  "tutorial": {"text":"...", "html":"..."},
  "images": [...],
  "unit_tests": {...},
  "translations": {...}
}
```

Omit `client_code`: the platform derives it. `/games/declarative` requires the
declarative package; `/games` accepts the same declarative form; HTML submissions
are rejected. Platform ownership, loopback authorization, translations in all
supported languages,
tutorials, cover/supporting images, JSON schemas, approved examples,
determinism/random-walk checks and recorded test gates are the same as for
other imported games. See [the import API reference](agent-game-import.md) for
every required field and limit. Tutorial HTML remains a platform artifact;
game detail also returns its accompanying plain text as `tutorial_text` so a
native client can present instructions without an HTML viewer.

Use `strings` for source-language UI vocabulary and the incoming translated
table for scene text. Preserve placeholders, provide the required translations,
and keep the usual `server_...` templates for server-generated text. The
generated compatibility host exposes the string table to the existing
localization/test machinery. A native host should pass `strings`, `locale`
and `direction` from the same pinned game version and language bundle.

Successful publication returns the ordinary game detail with
`renderer_type:"declarative"` and `declarative_ui`. The catalog returns the
renderer type without the large package; obtain detail from `GET /games/{id}`.
Matches pin a game version, so load
`GET /games/{id}/versions/{version}` when opening an existing match. Do not
substitute the latest presentation for a match pinned to older rules. The
portal selects its declarative renderer automatically when the full game
contains the package; ordinary online play and the existing move APIs are
shared with other games.

Update game content through `PATCH /games/{id}` on the VM’s direct
`http://127.0.0.1:8003` listener. All content fields are
optional, and omitted fields retain their current values. Presentation changes require recorded tests
for the complete resulting package; server-code, unit-test and mechanical-rule
changes run server checks and random walks. Text, images and other metadata
edits use the relevant lightweight checks. The resulting presentation, tests
and runtime schemas are stored together as a new version when content changes.
The two POST publication routes create games only.
See [the partial-update contract](agent-game-import.md#updating-a-game).

## Guided walkthroughs

Every new game must include a `walkthrough` in its import request. Write a short scripted
lesson the portal plays on the game's real board, one step at a time, next to
the static How to play page. It is a top-level field of the import request,
beside `tutorial` — not part of the `declarative_ui` package, because its steps
carry moves, which are rules-domain data:

```json
"walkthrough": {
  "steps": [
    {"text": "Line up three marks to win. X goes first.", "move": null},
    {"text": "X takes the center because four winning lines cross it.", "move": {"cell": 4}},
    {"text": "O takes the top left. A corner belongs to a row, a column and a diagonal.", "move": {"cell": 0}},
    {"text": "X takes the top middle. O must block the bottom middle to stop a win.", "move": {"cell": 1}},
    {"move": {"cell": 3}},
    {"text": "X can take the bottom middle to finish the center column and win.", "move": {"cell": 7}}
  ]
}
```

- Start with the game's real initial state and smallest legal player count, or select another
  supported seat count with `walkthrough.player_count`. Introduce
  the goal and explain the decisions behind the first three actual moves, or every
  move if the match ends sooner. A narration-only step has text and leaves the board
  in place. A match that ends on its first, second or third move uses one caption
  for that move, explaining both the decision and why it finishes the match.
- Choose a short legal route to game over. For routine middle moves, supply just
  `{"move": ...}`. Consecutive moves without text autoplay with match-history
  animations. The remote can pause, resume, step one move or jump to either
  end of the sequence. Playback stops at the next explanation.
- End the script with the actual finishing move and a caption explaining why it
  will end this particular match. The reader sees that caption on the position
  before the move. Next plays the move and shows the finished match.
- Translate every supplied caption in each locale's `tutorial_strings`, using
  the source sentence as its key. Silent moves have no translation entry.
- Publication replays the entire script against `newMatch` and `applyMove`,
  checking legality, views, and that the last move returns a terminal result.
  The limit is 4,096 steps, including narration. Keep the example as short
  as the rules and the lesson allow. Back restores the previous position
  even in games involving dice or hidden cards.
- A game that needs distinct rolls or draws on successive turns can set
  `walkthrough.vary_seed` to `true`. Setup and view projection use
  `walkthrough.seed` (an unsigned 32-bit integer, default 0). Each move
  then adds its one-based move number to that seed, wrapping at 2³².
  Without `vary_seed`, every call uses the starting seed.

The published game record stores the walkthrough alongside the game package.
The portal reads it from the same versioned game detail as the board and rules.
The Tic-tac-toe fixture includes a complete example for local development.

## Native host checklist

1. Fetch the pinned game detail and reject unsupported format/version. Validate
   the package, image types, IDs, scene references and resource limits.
2. Load the UI source into a bounded QuickJS context without platform bindings.
   Recreate the context for each reduction and pass only message/local-state
   JSON. Keep match rules on the authoritative server for online play.
3. On `state_changed`, call `gameUI.reduce(message, localState)` and render its
   complete scene with native views/layers. Save only the returned local state.
   If present, call `gameUI.getLastMoveAnimations(view, scene)` in the same
   bounded context and validate its ordered paths against the final scene.
   Animate declared paths only for known opponent moves, as described above.
4. Translate taps, destination selections, drags, control changes and the
   rotate/flip tools (R, Shift+R and F on the keyboard) to the event shapes
   above. Draw target `preview` cells while a destination is hovered, focused
   or dragged over; on touch, arm a previewed destination on the first tap and
   place on the second. Call the reducer with the current filtered state message.
5. Accept a move only from a current-seat UI event, at most once per state
   update; submit it through the existing move API with its expected move count.
   Render the server's next view after success or rejection.
6. Clear pending gestures when the match/revision changes; block spectator and
   replay moves; honor locale/direction, accessible labels and touch targets.
7. Keep available action hints visible and expose the same operations for
   touch, pointer and keyboard users. During movement, emphasize only the
   selected piece's declared legal destinations; do not infer permissions from
   the piece's displayed rotation or scale.

Use the server probe and the checked-in examples as cross-renderer fixtures.
Native rendering should preserve cell positions, piece centers, rotation,
scale, ordering, face state and event payloads even if its animation style
differs. Local practice may additionally run the existing server-side Game API
in a separate QuickJS rules context; it must retain its deterministic random,
clock and view-filtering semantics.

## Offline starter

The [offline starter](../games/declarative/tictactoe.json) is the complete example import. Use synthetic fixtures for shared platform features.
