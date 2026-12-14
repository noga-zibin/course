# Twist Five (based on Pentago)

A declarative edition of Pentago, the 6×6 game of four turning 3×3 plates,
with original name, artwork and text. Built by `tools/build_declarative_twistfive.py`
from `twistfive.server.js` (rules), `twistfive.ui.js` (presentation) and
the state, move and view contracts kept in the builder.

## Rules

Sources: the [Mindtwister Pentago guide](https://www.leisurelearning.com.au/assets/brochures/LL7004.pdf)
and the [Kosmos rulebook](https://www.spiele4us.de/wp-content/uploads/2022/10/pentago-gebraucht-g002404150.pdf).

- Players alternate; Gold (seat 1) moves first. A turn places one marble in an
  empty hole, then turns any one plate 90° clockwise or counterclockwise.
- Five of a player's marbles in a row, column or diagonal win. A five made by
  the placement wins at once and the turn has no twist (`{cell}` move);
  otherwise the twist is required (`{cell, quadrant, direction}` move).
- If a twist completes five for both players, the game is a draw. A full board
  without five is a draw. A twist that completes only the opponent's five makes
  the opponent win.
- The Mindtwister guide allows skipping a twist when a neutral plate exists.
  Twist Five requires an explicit twist after each placement that does not win
  immediately. Turning a rotationally symmetric plate leaves the layout intact.

The server rejects every other move: out of turn, taken or invalid holes,
invalid plates or directions, a twist after a placement five, a missing twist,
and any move after the end.

## Computer player

`computerMove` takes an immediate win, then scores every move by line
potential. For the best 48 it counts threats with a fast exact test: placing
then turning equals turning then placing on the matching empty hole, so a
player can win next turn exactly when, on the board as it is or after one of the
eight turns, a line holds four of their marbles and one empty hole. It never
leaves the opponent such a win when it can avoid it, prefers moves that create
two or more threats, and blocks open threes. Worst case about 20 ms (limit
100 ms). It beats random play in every test game.

## Presentation

Reference for look and feel: [perfect-pentago.net](https://perfect-pentago.net/),
Geoffrey Irving's interactive Pentago solver. Ideas taken, in our own design:
one-tap turn arrows around the board's outer corners, and plates that turn as
rigid units with their marbles. (The other sites found were offline or bare.)

- Place: every empty hole is a highlighted target. A winning hole submits at once.
- Turn: eight 76-unit arrow targets (↻ beyond the top/bottom edge, ↺ beside
  it). The heading identifies the acting seat and the selected hole. Each
  arrow previews its destination marbles or marks the corners of an empty
  plate, so touch players can preview and confirm every twist the same way.
  Each plate also offers the host rotate tools (↺ ↻, R / Shift+R);
  every arrow stays a legal destination while a plate is selected.
- Rigid turns: marbles are children of the plate, so its animation carries
  every marble in its own slot.
- A dashed ring marks the last marble placed. The result names the winner and
  identifies whether the line came from placement or a twist. A draw shows
  both lines when both colors align, or explains that the board is full.
  The rules report the explicit match outcome independently of token payouts.
- Every SVG gradient id is unique across the pictures: the host inlines them
  into one page, where a repeated id makes the first definition win.
- No object is smaller than the holes: the host enlarges the canvas until its
  smallest object reaches 32 px, so a tiny decoration would force scrolling.

## Tests

- `tests/test_declarative_twistfive.py`: full import validation, 200 seeded
  random walks with fuzzed inputs, rule cases, rejected moves, computer
  strength and speed, presentation (targets, previews, tools, rigid-turn
  mapping, spectators, end screen) and all eight languages.
- `tests/test_game_ui_driver.py`: a full match through offered UI
  events and authoritative replay.
- `frontends/portal/e2e/twistfive.spec.ts`: a full practice match against the
  computer in the real portal, on desktop and phone, including a plate turned
  with the rotate tool and the turn arrows.
