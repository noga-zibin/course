# Carioca (declarative edition)

The declarative version of the reference Carioca implementation, the Chilean and
Argentine contract rummy for 2 to 5 players (rules from
www.pagat.com/rummy/carioca.html). Built by `tools/build_declarative_carioca.py`
from `carioca.server.js` (rules) and `carioca.ui.js` (presentation). Carioca
is a traditional game with no owner, so it keeps its name.

## Rules (unchanged from the sample)

Two decks and 4 jokers. Seven rounds, each with a contract of trios (three of
a rank) and escaleras (four in a suit) to put down all at once: two trios; an
escalera and a trio; two escaleras; three trios; two trios and an escalera;
two escaleras and a trio; three escaleras. A turn: draw from the stock or the
discard, put cards down, discard. Once down, on later turns you may add cards
to any trio or escalera on the table, or swap a joker for the card it stands
for. Going out ends the round; the others score the cards in their hands
(joker 50, ace 20, J Q K 10, others face value). Lowest total after seven
rounds wins (ties share).

The rules and the computer player are the sample server's code, copied
unchanged (a test checks this). The game object is the sample's plus a
player-count check, an unknown-player check and the match outcome.

## Computer player (unchanged)

Takes the discard when it helps, puts its contract down as soon as it can,
then adds cards to the table and discards its least useful card.

## Presentation

Reference for look and feel (from memory, not studied live this time): Carioca
as played in free single-player card apps on the App Store / Google Play: the
round's contract always shown, every group on the table with its owner, and a
hand with multi-select below.

- Status in the player's colour, a hint (what to do now, or how the last round
  ended), the round and its contract, and everyone's total.
- The other players' names, card counts and ✓ once their contract is down;
  what the last player did.
- Stock (count) and discard (top card) — tap one to draw.
- Every trio and escalera on the table, with a dot in its owner's colour;
  they shrink to fit when there are many.
- Your hand: tap cards to select them. Before your contract is down: "Make
  group" for each trio or escalera (only valid groups), then "Put down" ("Clear
  groups" undoes). On later turns, select cards and tap a group on the table to
  add them; a single card that stands for a joker in an escalera swaps for it.
  To end the turn, select one card and "Discard".
- **💡 Suggest** makes the groups the computer player would (the sample's own
  `findContract`). Besides helping, it lets the publish tool replay the
  contract, which by card taps alone would take too many steps.
- End: the lowest total wins (or a shared win).

## Tests

- `tests/test_declarative_carioca.py`: import validation, the rules being the
  sample's, the deal, drawing, taking the discard, discarding, the exact
  contract, adding only on a later turn, going out and scoring, the final
  winner, refusals, hidden hands and stock, random walks with 2 and 5 players,
  computer games ending and its speed, the presentation (draw buttons, contract
  label, groups by hand, Suggest matching the computer's move, adding, swapping
  a joker, discarding, waiting player, end screen) and all eight languages.
- `frontends/portal/e2e/carioca.spec.ts`: a full match against the computer on
  desktop and phone.
